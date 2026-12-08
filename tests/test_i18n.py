"""Language support: English, Bengali and Hindi."""
import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import chat, flows, i18n, rag
from app.main import app

BENGALI = re.compile(r"[ঀ-৿]")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
ROOT = Path(__file__).resolve().parent.parent


def say(message, lang=None, state=None):
    return asyncio.run(chat.process_chat(message, state=state, lang=lang))


def test_bengali_question_gets_a_bengali_answer():
    result = say("শৌচালয় কোথায়")
    assert result["lang"] == "bn" and result["answer_guide"] == "toilets_list"
    assert BENGALI.search(result["answer"])


def test_hindi_question_gets_a_hindi_answer(logged_in):
    result = say("मेरी शिकायत की स्थिति")
    assert result["lang"] == "hi" and result["answer_guide"] == "complaint_status"
    assert DEVANAGARI.search(result["answer"])


def test_app_language_wins_over_english_text():
    result = say("Where can I find public toilets?", lang="hi")
    assert result["lang"] == "hi" and DEVANAGARI.search(result["answer"])


def test_english_stays_english():
    result = say("Where can I find public toilets?")
    assert result["lang"] == "en" and not BENGALI.search(result["answer"])


def test_api_bengali_names_are_used_in_bengali():
    """The API sends categoryNameMr / issueNameMr: Bengali replies use them."""
    answer = say("What complaint types are available?", lang="bn")["answer"]
    assert "বাড়ি বাড়ি বর্জ্য সংগ্রহ" in answer and "Door-to-Door" not in answer


def test_off_topic_reply_in_bengali():
    result = say("আজকের আবহাওয়া কেমন")
    assert result["answer_guide"] == "out_of_scope"
    assert result["answer"] == i18n.tr(chat.OUT_OF_SCOPE, "bn")
    assert all(BENGALI.search(label) for label in result["suggestion_labels"])


def test_registration_buttons_show_bengali_but_send_english():
    first = say("আমি অভিযোগ দায়ের করতে চাই", lang="bn")
    spec = first["input"]
    assert "Drainage" in spec["options"] and "নিকাশি" in spec["labels"]
    assert spec["options"][-1] == "Cancel" and spec["labels"][-1] == "বাতিল"
    # Typing the Bengali label works as well as tapping the button
    second = say("নিকাশি", lang="bn", state=first["state"])
    assert second["answer_guide"] == "flow:grievance:issue"


def test_whole_blood_registration_in_hindi(logged_in, fake_submit):
    state, last = None, None
    for message in ("I want to register as a blood donor", "O+", "कभी नहीं", "Register"):
        last = say(message, lang="hi", state=state)
        state = last.get("state")
    assert last["answer_guide"] == "flow:blood_donor:submitted"
    assert DEVANAGARI.search(last["answer"])


def test_cancel_in_bengali():
    first = say("register a complaint", lang="bn")
    result = say("বাতিল", lang="bn", state=first["state"])
    assert result["answer_guide"] == "flow:cancelled" and "state" not in result


def test_questions_endpoint_gives_labels():
    client = TestClient(app)
    items = client.get("/questions?lang=bn").json()
    toilet = next(q for q in items if q["question"] == "Where can I find public toilets?")
    assert toilet["label"] == "পাবলিক টয়লেট কোথায় পাব?" and toilet["topic_label"] == "টয়লেট"
    assert client.post("/chat", json={"message": "toilets", "lang": "xx"}).status_code == 422


def _needs_translation(text: str) -> bool:
    return bool(re.sub(r"\{[^}]*\}", "", text).strip(" –:(),."))


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_every_answer_template_is_translated(lang):
    catalog = i18n.catalog(lang)
    guides = json.loads((ROOT / "data/rag/answer_guides.json").read_text(encoding="utf-8"))
    texts = []
    for g in guides["guides"]:
        for field in ("intro", "tip", "empty", "reply", "item_fallback", "no_location", "no_coords",
                      "limit_intro", "place_intro", "place_not_found"):
            if g.get(field):
                texts.append(g[field])
        texts += g.get("item", []) + list((g.get("notes_when") or {}).values())
    texts += [e["reply"] for e in guides["small_talk"]]
    texts += [flows.SUBMIT_PHOTO, flows.SUBMIT_PLAIN, flows.REGISTER, flows.CANCEL, flows.SKIP, flows.NEVER, chat.OUT_OF_SCOPE]
    missing = [t for t in texts if _needs_translation(t) and t not in catalog]
    assert not missing, f"{lang}: {len(missing)} untranslated, e.g. {missing[:3]}"


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_translations_keep_every_placeholder(lang):
    for english, translated in i18n.catalog(lang).items():
        assert set(re.findall(r"\{[^}]*\}", english)) == set(re.findall(r"\{[^}]*\}", translated)), english
