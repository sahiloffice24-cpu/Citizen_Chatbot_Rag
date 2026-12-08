"""Waste IEC answers (app/iec.py, data/iec/): "where do I throw X?", categories, unknown items."""
import asyncio
import json

import pytest

from app import chat, i18n, iec, quiz
from app.questions import QUESTIONS
from tests.benchmark_cases import CASES


def say(message, state=None, lang=None):
    return asyncio.run(chat.process_chat(message, state=state, lang=lang))


# ---------- items ----------

@pytest.mark.parametrize("message", [
    "where can i put my shoes", "where do I throw old chappal", "purana juta kothay felbo",
    "পুরোনো জুতো কোথায় ফেলব", "पुराने जूते कहाँ फेंकें", "old shoes",
])
def test_shoes_in_every_language(message):
    reply = say(message)
    assert reply["answer_guide"] == "iec:item:old_shoes"
    assert "🔵" in reply["answer"]


@pytest.mark.parametrize("message,item", [
    ("battery", "battery"),
    ("where do i throw batery", "battery"),                 # spelling mistake
    ("is tetra pack recyclable", "tetra_pack"),
    ("used diaper", "diaper"),
    ("what to do with old phone", "mobile_phone"),
    ("which bin for pizza box", "pizza_box"),
    ("where to throw broken glass", "broken_glass"),
    ("glass bottle kothay felbo", "glass_bottle"),
    ("sanitary pad kothay felbo", "sanitary_pad"),
    ("পুরনো মোবাইল কী করব", "mobile_phone"),
    ("दवाई कहाँ फेंकें", "expired_medicine"),
    ("where do i throw bricks", "bricks"),
    ("kela chilka kahan dalu", "banana_peel"),
])
def test_item_is_recognised(message, item):
    assert iec.answer(message)["answer_guide"] == f"iec:item:{item}"


def test_item_answer_has_bin_why_how_and_source():
    reply = say("where do i throw a battery")
    lines = reply["answer"].splitlines()
    assert lines[0] == "🔋 Used battery → 🔴 Red bin (hazardous waste)"
    assert any(l.startswith("Why: ") for l in lines) and any(l.startswith("How: ") for l in lines)
    assert "Source" not in reply["answer"]  # not shown to citizens, kept for review:
    assert reply["source"].startswith("Source: SWM Rules 2016, Rule 3(1)(17)")
    assert reply["sample_content"] is True and "not yet approved" in reply["note"]
    assert reply["suggestions"] == [iec.QUIZ_START]


def test_e_waste_goes_in_the_red_bin():
    answer = iec.answer("where do i throw my old charger")["answer"]
    assert answer.splitlines()[0].endswith("→ 🔴 Red bin (hazardous waste)")
    assert "household bin" not in answer


def test_rubble_goes_in_the_blue_bin():
    assert iec.answer("where do i throw bricks")["answer"].splitlines()[0].endswith("→ 🔵 Blue bin (dry waste)")


def test_every_category_uses_one_of_the_four_bins():
    cat = iec.catalogue()
    assert set(cat["bins"]) == {"green", "blue", "red", "yellow"}
    assert {k: c.get("bin") for k, c in cat["categories"].items() if c.get("bin") not in cat["bins"]} == {}


def test_sanitary_waste_is_wrapped():
    assert "wrapped separately" in iec.answer("where do i throw a diaper")["answer"].splitlines()[0]


def test_banned_plastic_says_so_with_its_rule():
    reply = iec.answer("where do i throw a plastic straw")
    assert "banned from 1 July 2022" in reply["answer"]
    assert "Plastic Waste (Amendment) Rules 2021, Rule 4(2)" in reply["source"]


def test_item_tip_is_shown():
    assert "Take the batteries out first" in iec.answer("where do i throw an old remote")["answer"]


def test_answer_in_bengali():
    reply = say("পুরোনো জুতো কোথায় ফেলব")
    assert reply["lang"] == "bn"
    assert "পুরোনো জুতো বা চপ্পল" in reply["answer"] and "কেন:" in reply["answer"]


def test_item_bin_follows_its_category(monkeypatch):
    """Changing a category's bin moves its items: the department edits one line."""
    cat = iec.catalogue()
    monkeypatch.setitem(cat["categories"]["home_medical"], "bin", "red")
    assert iec.answer("where do i throw a used syringe")["answer"].splitlines()[0].endswith("🔴 Red bin (hazardous waste)")


# ---------- categories, bins, segregation ----------

@pytest.mark.parametrize("message,guide", [
    ("what is wet waste", "iec:category:wet"),
    ("gila kachra kya hai", "iec:category:wet"),
    ("e-waste", "iec:category:e_waste"),
    ("what is hazardous waste", "iec:category:domestic_hazardous"),
    ("what goes in the blue bin", "iec:bin:blue"),
    ("সবুজ বিনে কী ফেলব", "iec:bin:green"),
    ("how to segregate waste", "iec:segregation"),
    ("how many bins", "iec:segregation"),
])
def test_category_bin_and_segregation_questions(message, guide):
    assert iec.answer(message)["answer_guide"] == guide


def test_category_answer_lists_examples():
    answer = iec.answer("what is wet waste")["answer"]
    assert "Wet waste → 🟢 Green bin (wet waste)" in answer and "Examples: " in answer


# ---------- unknown items ----------

def test_unknown_item_asks_what_it_is_made_of_then_answers():
    first = say("where do I throw my yoga mat")
    assert first["answer"] == 'I don\'t know "yoga mat" yet. What is it mainly made of?'
    assert first["input"]["options"][1] == "Paper, plastic, metal or glass"
    reply = say("Cloth, rubber, leather or wood", first["state"])
    assert reply["answer"].startswith('For "yoga mat" made of Cloth, rubber, leather or wood:')
    assert reply["iec_category"] == "dry_other" and "state" not in reply


def test_unknown_item_not_sure_and_cancel():
    first = say("where do I throw my yoga mat")
    assert "ask your waste collector" in say(iec.NOT_SURE, first["state"])["answer"]
    assert say("Cancel", first["state"])["answer_guide"] == f"flow:{iec.FLOW}:cancelled"


def test_another_question_leaves_the_unknown_item_question():
    first = say("where do I throw my yoga mat")
    reply = say("where is the nearest public toilet", first["state"])
    assert reply["answer_guide"].startswith("toilets")


def test_unknown_item_is_logged_with_numbers_masked(tmp_path, monkeypatch):
    log = tmp_path / "unknown.jsonl"
    monkeypatch.setenv("IEC_LOG_PATH", str(log))
    iec.ask_material("yoga mat 9876543210")
    entry = json.loads(log.read_text(encoding="utf-8"))
    assert entry["item"] == "yoga mat #"


# ---------- existing questions are untouched ----------

def test_existing_questions_never_reach_iec_or_the_quiz():
    messages = [m for m, _ in CASES] + [q["question"] for q in QUESTIONS]
    assert not [m for m in messages if iec.answer(m) or quiz.is_start(m)]


def test_out_of_scope_questions_do_not_ask_about_materials():
    assert not [m for m, want in CASES if want is None and iec.unknown_item(m)]


@pytest.mark.parametrize("message", ["where do i throw garbage", "kachra kahan phenke", "street light not working",
                                     "bulb fused in my street", "plastic ban", "my father needs blood"])
def test_general_and_complaint_messages_are_not_items(message):
    assert iec.answer(message) is None


# ---------- data ----------

def test_no_two_items_share_a_name():
    cat = iec.catalogue()
    clashes = [(item["id"], phrase) for item in cat["items"]
               for phrase in list(item["name"].values()) + item.get("aliases", [])
               if (key := tuple(iec._content(iec._tokens(phrase)))) and cat["index"][key]["id"] != item["id"]]
    assert not clashes


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_iec_texts_are_translated(lang):
    texts = ["{bin}, wrapped separately", "Source:", "Why:", "How:", "Tip:", "Examples:", iec.QUIZ_START,
             iec.SAMPLE_NOTE, iec.BANNED_TEXT, iec.NOT_SURE, "Okay.",
             "I don't know \"{thing}\" yet. What is it mainly made of?", "For \"{thing}\" made of {material}:"]
    texts += [m for m, _ in iec.MATERIALS]
    assert not [t for t in texts if t not in i18n.catalog(lang)]


# ---------- found in the full IEC/quiz test (7 Dec 2026) ----------

@pytest.mark.parametrize("message", [
    "plastic bottles thrown on the road", "dustbin full of plastic bottles", "dry leaves burning in my area",
    "my green bin is broken", "blue bin not provided", "people throw garbage in the drain",
])
def test_littering_and_bin_complaints_go_to_complaints(message):
    assert say(message)["answer_guide"] == "report_problem"


@pytest.mark.parametrize("message", [
    "what is the paper requirement for birth certificate",  # "paper" is not a waste question here
    "i want to throw a party", "throw ball",                 # "throw" without asking where
])
def test_not_waste_questions(message):
    assert iec.answer(message) is None and iec.unknown_item(message) is None


@pytest.mark.parametrize("message,item", [
    ("where do i throw plastic bottles", "plastic_bottle"),
    ("which bin for broken glass", "broken_glass"),
    ("where should batteries be thrown", "battery"),     # "thrown" in a question is still a question
])
def test_questions_with_complaint_words_still_answered(message, item):
    assert iec.answer(message)["answer_guide"] == f"iec:item:{item}"


def test_every_item_name_and_alias_is_recognised():
    """Each name and alias, asked as "where do i throw …", finds its own item."""
    wrong = []
    for item in iec.catalogue()["items"]:
        for phrase in set(list(item["name"].values()) + item.get("aliases", [])):
            reply = iec.answer(f"where do i throw {phrase.lower()}")
            if not reply or reply["answer_guide"] != f"iec:item:{item['id']}":
                wrong.append((item["id"], phrase))
    assert not wrong


# ---------- "where can i put X" (7 Dec 2026) ----------

@pytest.mark.parametrize("message", ["where can i put pendrive", "memory card kothay felbo", "पेनड्राइव कहाँ फेंकें"])
def test_pen_drive_is_e_waste(message):
    assert iec.answer(message)["answer_guide"] == "iec:item:storage_device"


def test_where_can_i_put_an_unknown_item_asks_its_material():
    assert iec.unknown_item("where can i put my yoga mat") == "yoga mat"
    assert iec.unknown_item("where can i keep my documents") is None   # storing, not throwing away
