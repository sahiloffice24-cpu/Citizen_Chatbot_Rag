"""Waste FAQ from official documents (app/faq.py, data/iec/faq_draft.json)."""
import asyncio
import os
from pathlib import Path

import pytest

from app import chat, faq
from app.questions import QUESTIONS
from tests.benchmark_cases import CASES


def say(message, lang=None):
    return asyncio.run(chat.process_chat(message, lang=lang))


def _anchored_examples():
    kb = faq.knowledge()
    return [(q, e["id"]) for e in kb["entries"] for q in e["questions"] if set(faq._words(q)) & kb["anchors"]]


@pytest.mark.parametrize("message, entry", _anchored_examples())
def test_every_example_with_an_anchor_word_reaches_its_entry(message, entry):
    assert say(message)["answer_guide"] == f"faq:{entry}"


@pytest.mark.parametrize("message, entry", [
    ("compost is smelling very bad", "compost_smell"),
    ("compst smels bad", "compost_smell"),
    ("কম্পোস্টে গন্ধ", "compost_smell"),
    ("how to stop flies on my compost bin", "compost_fruit_flies"),
    ("lots of maggots in compost what to do", "compost_maggots"),
    ("can i put chicken bones in compost", "compost_meat_dairy"),
    ("is white mould on compost ok", "compost_fungus"),
    ("how to compost on balcony", "compost_small_flat"),
    ("how many days for compost to get ready", "compost_ready"),
    ("can i add orange peel to compost", "compost_citrus"),
    ("kenchua khad", "vermicomposting_basics"),
    ("is plastic straw banned", "plastic_banned_items"),
    ("plastic ban", "plastic_banned_items"),
    ("how thick should plastic bags be", "plastic_carry_bag_thickness"),
])
def test_new_wordings_reach_the_right_entry(message, entry):
    assert say(message)["answer_guide"] == f"faq:{entry}"


def test_answer_is_the_stored_text_with_its_source_and_draft_note():
    reply = say("my compost smells bad")
    entry = faq.knowledge()["by_id"]["compost_smell"]
    assert reply["answer"].startswith(entry["answer"]["en"])
    assert "Source" not in reply["answer"]  # not shown to citizens, kept for review:
    assert "PDF page 56" in reply["source"]
    assert reply["sample_content"] is True and "not yet approved" in reply["note"]
    assert reply["faq_sources"] == entry["sources"]
    assert reply["suggestions"]  # related questions on the same topic


@pytest.mark.parametrize("entry, bin_line", [
    ("iec_038", "🗑️ Your bin: 🔴 Red bin (hazardous waste)"),
    ("iec_009", "🗑️ Your bin: 🔵 Blue bin (dry waste), wrapped separately"),
    ("iec_004", "🗑️ Your bin: 🟢 Green bin (wet waste)"),
])
def test_waste_type_answers_name_one_of_the_four_bins(entry, bin_line):
    assert bin_line in faq.entry_answer(faq.knowledge()["by_id"][entry])["answer"]


def test_every_waste_category_named_in_the_faq_exists():
    from app import iec
    categories = iec.catalogue()["categories"]
    assert [e["id"] for e in faq.knowledge()["entries"] if e.get("waste_category", "wet") not in categories] == []


def test_answer_in_another_language_says_english_only():
    reply = say("কম্পোস্টে গন্ধ", lang="bn")
    assert reply["answer_guide"] == "faq:compost_smell"
    assert reply["sample_content"] is True


# ---------- the rest of the chatbot is untouched ----------

def test_existing_questions_never_reach_the_faq_first():
    messages = [m for m, _ in CASES] + [q["question"] for q in QUESTIONS]
    assert not [m for m in messages if faq.answer(m, anchored=True)]


@pytest.mark.parametrize("message, guide", [
    ("garbage not collected", "report_problem"),
    ("where is the garbage van", "garbage_vehicles"),
    ("where do i throw banana peel", "iec:item:banana_peel"),
    ("i want to register a complaint", "flow:grievance:category"),
    ("nearest toilet", "toilets_nearest"),
    ("weather in kolkata", "out_of_scope"),
    ("tell me a joke", "out_of_scope"),
])
def test_other_questions_keep_their_answers(message, guide):
    assert say(message)["answer_guide"] == guide


@pytest.mark.parametrize("message", [
    "tell medry waste managemen ttips", "tell me dry waste management tips", "waste management tips",
])
def test_one_broad_word_does_not_show_garbage_vans(message):
    # Only "waste" was known, and the vehicle guide's one-word example "Garbage" won.
    assert say(message)["answer_guide"] != "garbage_vehicles"


def test_dry_waste_tips_reach_the_dry_waste_answer():
    assert say("tell me dry waste management tips")["answer_guide"] == "faq:iec_006"


def test_out_of_scope_questions_never_get_a_faq_answer():
    assert not [m for m, want in CASES if want is None and str(say(m).get("answer_guide")).startswith("faq:")]


# ---------- the data ----------

def test_every_entry_has_an_answer_questions_and_a_quoted_source():
    data = faq.knowledge()
    for entry in data["entries"]:
        assert entry["answer"]["en"] and entry["questions"], entry["id"]
        assert entry["sources"], entry["id"]
        for src in entry["sources"]:
            assert src["doc"] in data["documents"], entry["id"]
            if entry.get("verification") == "page_reference":
                assert src["pages"], entry["id"]  # dataset records: page reference, quotes still to be added
            else:
                assert src["pdf_page"] >= 1 and src["quotes"], entry["id"]


def test_entry_ids_are_unique():
    entries = faq.knowledge()["entries"]
    assert len({e["id"] for e in entries}) == len(entries)


PDF_DIR = Path(os.getenv("IEC_PDF_DIR", r"D:\IEC"))


@pytest.mark.skipif(not PDF_DIR.exists(), reason="source PDFs not on this computer (set IEC_PDF_DIR)")
def test_every_quote_is_on_its_cited_pdf_page():
    pytest.importorskip("pypdf")
    from tools import verify_faq_sources
    assert verify_faq_sources.main(PDF_DIR) == 0
