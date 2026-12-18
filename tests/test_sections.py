"""The welcome buttons (app/questions.py SECTIONS) and the section hint (app/chat.py)."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import chat, embed, i18n, iec
from app.main import app
from app.questions import SECTIONS


def say(message, section=None, lang=None):
    return asyncio.run(chat.process_chat(message, section=section, lang=lang))


def test_sections_in_order():
    data = TestClient(app).get("/sections").json()
    assert [s["id"] for s in data] == ["app", "waste", "games"]
    assert all(4 <= len(s["questions"]) <= 6 for s in data)


def test_every_game_button_starts_its_game():
    started = [say(q)["answer_guide"] for q in SECTIONS[2]["questions"]]
    assert started == ["flow:quiz:question", "flow:detective:intro", "arcade:monster", "arcade:truck", "arcade:imposter", "arcade:rewind"]


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_sections_are_translated(lang):
    texts = [t for s in SECTIONS for t in (s["label"], s["hint"], s.get("intro"), *s.get("questions", [])) if t]
    assert not [t for t in texts if t not in i18n.catalog(lang)]


def test_unknown_section_is_refused():
    assert TestClient(app).post("/chat", json={"message": "hello", "section": "x"}).status_code == 422


@pytest.mark.parametrize("section", [None, "app", "waste"])
@pytest.mark.parametrize("message,guide", [
    ("How do I segregate my waste?", "iec:segregation"), ("Where do I throw leftover food?", "iec:item:leftover_food"),
    ("Where do I throw a used battery?", "iec:item:battery"), ("How do I do pot composting?", "faq:pot_composting_steps"),
    ("Which single-use plastic items are banned?", "faq:plastic_banned_items"),
    ("Where is the nearest public toilet?", "toilets_nearest"), ("Play waste quiz", "flow:quiz:question"),
    ("garbage not collected in my area", "report_problem"), ("dustbin is overflowing", "report_problem"),
])
def test_clear_questions_get_the_same_answer_in_every_section(message, guide, section):
    assert say(message, section)["answer_guide"] == guide


@pytest.mark.parametrize("message", [
    "which bin for yoga mat", "toilet freshener block kis dustbin me",
])
def test_which_bin_for_an_unknown_item_asks_what_it_is_made_of(message):
    assert say(message)["answer_guide"] == "flow:iec_material:material"


@pytest.mark.parametrize("message", [
    "which bin is near me", "which dustbin is broken", "which bin is overflowing", "which bin", "my dustbin is full",
])
def test_questions_about_the_bin_itself_are_not_item_questions(message):
    assert not (iec.asks_bin(message) and iec.unknown_item(message))


def test_geela_kachra_kya_hota_hai():
    assert say("geela kachra kya hota hai")["answer_guide"] == "iec:category:wet"


def test_section_decides_between_close_meanings(monkeypatch):
    ranked = [(0.950, "faq:pot_composting_steps", "q"), (0.945, "toilets_list", "q"), (0.90, "faq:compost_smell", "q")]
    monkeypatch.setattr(embed, "rank", lambda message, limit=None: ranked)

    def ask(section):
        unsure = {"answer": "?", "answer_guide": "not_understood"}
        return asyncio.run(chat._with_meaning("zzz", unsure, None, None, section))["answer_guide"]

    assert ask("waste") == "faq:pot_composting_steps"  # clear within the waste section
    assert ask(None) == ask("app") == "did_you_mean"


# ---------- buttons: games are offered under "Play games" and after a game, and always start ----------

GAMES = next(s["questions"] for s in SECTIONS if s["id"] == "games")


@pytest.mark.parametrize("lang", ["en", "bn", "hi"])
@pytest.mark.parametrize("running", ["Play waste quiz", "Play bin detective"])
def test_any_button_works_during_a_game(running, lang):
    state = asyncio.run(chat.process_chat(running, lang=lang))["state"]
    for button in [g for g in GAMES if g != running] + ["How do I segregate my waste?", "I want to register a complaint"]:
        reply = asyncio.run(chat.process_chat(button, state=state, lang=lang))
        alone = asyncio.run(chat.process_chat(button, lang=lang))
        assert reply["answer_guide"] == alone["answer_guide"], button


@pytest.mark.parametrize("running,stop", [("Play waste quiz", "Stop quiz"), ("Play bin detective", "Stop game")])
def test_a_finished_game_offers_the_other_games(running, stop):
    state = say(running)["state"]
    reply = asyncio.run(chat.process_chat(stop, state=state))
    assert reply["suggestions"] == [running] + [g for g in GAMES if g != running]
    assert len(reply["suggestion_labels"]) == len(GAMES)


@pytest.mark.parametrize("question", ["Where do I throw a used battery?", "How do I segregate my waste?", "what goes in the red bin"])
def test_answers_do_not_offer_a_game(question):
    assert not set(say(question, section="waste").get("suggestions", [])) & set(GAMES)
