"""Waste FAQ from official documents (app/faq.py, data/iec/faq_draft.json)."""
import asyncio
import os
import re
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


def test_answer_is_the_stored_text_with_its_source_and_no_visible_note():
    reply = say("my compost smells bad")
    entry = faq.knowledge()["by_id"]["compost_smell"]
    assert reply["answer"].startswith(entry["answer"]["en"])
    assert "Source" not in reply["answer"]  # not shown to citizens, kept for review:
    assert "PDF page 56" in reply["source"]
    assert reply["sample_content"] is True and "note" not in reply  # draft flag for review only, never shown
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


# ---------- advice questions go to the FAQ, problem reports to complaints (2026-12-09) ----------

@pytest.mark.parametrize("message, guide", [
    # Found 2026-12-08: these got the complaint lists or "I can only answer questions about this app".
    ("How are large gatherings kept clean", "faq:iec_049"),
    ("How are large gatherings kept clean?", "faq:iec_049"),
    ("during large gatherings how do i maintain cleanliness", "faq:iec_049"),
    ("how to keep a big event clean", "faq:iec_049"),
    # No single entry answers "my area": ask back with the closest FAQ questions.
    ("how can i improve the cleanliness in my area?", "faq:did_you_mean"),
    ("how do i keep my area clean", "faq:did_you_mean"),
    ("tips to keep my neighbourhood clean", "faq:did_you_mean"),
    ("apne area me safai kaise rakhein", "faq:did_you_mean"),
])
def test_advice_questions_get_the_waste_faq(message, guide):
    assert say(message)["answer_guide"] == guide


@pytest.mark.parametrize("message, guide", [
    ("garbage not collected", "report_problem"),
    ("the road is dirty", "report_problem"),
    ("how do i complain about the dirty road", "report_problem"),
    ("how can i report garbage lying on the road", "report_problem"),
    ("what cleanliness problems can i report", "cleanliness_issues"),
    ("what complaints can i raise", "complaint_types"),
    ("how can i file a complaint with the municipality", "flow:grievance:category"),
])
def test_problem_reports_still_reach_complaints(message, guide):
    assert say(message)["answer_guide"] == guide


@pytest.mark.parametrize("message, advice", [
    ("how can i improve the cleanliness in my area?", True),
    ("tips to keep my neighbourhood clean", True),
    ("apne area me safai kaise rakhein", True),
    ("garbage not collected", False),
    ("how do i complain about the dirty road", False),
    ("why is nobody cleaning my street", False),
    ("the drain is blocked", False),
])
def test_advice_or_problem(message, advice):
    assert faq.is_advice(message) is advice


def test_advice_suggestions_are_never_about_a_different_audience_alone():
    # "my area" is not a question about children: the children entry is offered, not answered.
    reply = say("how do i keep my area clean")
    assert reply["answer_guide"] == "faq:did_you_mean" and len(reply["suggestions"]) >= 2


# ---------- the data ----------

def test_every_entry_has_an_answer_questions_and_a_quoted_source():
    data = faq.knowledge()
    for entry in data["entries"]:
        assert entry["answer"]["en"] and entry["questions"], entry["id"]
        assert entry["sources"], entry["id"]
        for src in entry["sources"]:
            assert src["doc"] in data["documents"], entry["id"]
            if src.get("quotes"):
                assert src["pdf_page"] >= 1, entry["id"]
            else:
                assert src["pages"], entry["id"]  # dataset records: page reference, quotes still to be added
        if entry.get("verification") == "quoted":
            assert all(src.get("quotes") for src in entry["sources"]), entry["id"]


def test_entry_ids_are_unique():
    entries = faq.knowledge()["entries"]
    assert len({e["id"] for e in entries}) == len(entries)


PDF_DIR = Path(os.getenv("IEC_PDF_DIR", r"D:\IEC"))


@pytest.mark.skipif(not PDF_DIR.exists(), reason="source PDFs not on this computer (set IEC_PDF_DIR)")
def test_every_quote_is_on_its_cited_pdf_page():
    pytest.importorskip("pypdf")
    from tools import verify_faq_sources
    assert verify_faq_sources.main([PDF_DIR, Path(__file__).resolve().parent.parent / "Datasets"]) == 0


def test_swm_rules_2026_answers_carry_quotes():
    # Every answer citing the SWM Rules 2026 quotes them (data/iec/swm26_quotes.json, 2026-12-09).
    data = faq.knowledge()
    cited = [(e["id"], s) for e in data["entries"] for s in e["sources"] if s["doc"] == "SWM26"]
    assert cited and all(s.get("quotes") and s.get("pdf_page") for _, s in cited)


@pytest.mark.parametrize("entry_id", ["iec_012", "iec_037", "iec_040"])
def test_special_care_answers_follow_the_swm_rules_and_the_red_bin(entry_id):
    # SWM Rules 2026, Rule 3(1)(zx): expired medicines and household batteries are special care
    # waste. The dataset's answer said otherwise; corrected 2026-12-09, red bin for citizens.
    entry = faq.knowledge()["by_id"][entry_id]
    answer = faq.entry_answer(entry)["answer"]
    assert "red bin" in answer.lower() and entry.get("answer_note")
    assert "lists only" not in answer and "exclude battery waste" not in answer



# ---------- approved chatbot guidance (IEC/Waste_Segregation_Chatbot_Guidance_Revised.docx) ----------

@pytest.mark.parametrize("message, entry", [
    ("Why should I segregate my waste?", "iec_001"),
    ("The collection vehicle mixes everything anyway. Why should I bother?", "iec_079"),
    ("Whose job is segregation at home?", "iec_017"),
    ("Do I need to wash packaging before putting it in the blue bin?", "iec_007"),
    ("Can I burn dry leaves or garbage?", "iec_041"),
    ("Can I bury waste in my backyard?", "iec_091"),
    ("Can I throw waste in a drain or nallah?", "iec_045"),
    ("Can I be fined for not segregating?", "iec_043"),
    ("Do I need to inform the municipality before a big event?", "iec_048"),
])
def test_approved_guidance_faq_is_answered_without_draft_note(message, entry):
    reply = say(message)
    assert reply["answer_guide"] == f"faq:{entry}"
    assert "note" not in reply and "sample_content" not in reply


def test_how_to_segregate_keeps_the_bin_guide():
    # "How" is not "why": only a near-exact wording replaces the waste guide's own answer.
    assert say("How do I segregate waste?")["answer_guide"] == "iec:segregation"


@pytest.mark.parametrize("entry", ["iec_008", "iec_009", "iec_086"])
def test_sanitary_waste_goes_with_dry_waste_not_a_separate_bin(entry):
    answer = faq.knowledge()["by_id"][entry]["answer"]["en"]
    assert "sanitary bin" not in answer and "sanitary waste bin" not in answer


def test_no_prices_or_other_cities_fines_in_approved_or_composting_answers():
    import re
    for entry in faq.knowledge()["entries"]:
        if entry.get("status") == "approved" or entry.get("topic", "").startswith("composting"):
            assert not re.search(r"₹|Rs ?\d", entry["answer"]["en"]), entry["id"]


def test_complaints_go_to_the_citizen_app_not_another_app():
    for entry_id in ("iec_053", "iec_079"):
        answer = faq.knowledge()["by_id"][entry_id]["answer"]["en"]
        assert "Citizen App" in answer and "Swachhata" not in answer


def test_no_source_is_named_in_what_citizens_see():
    import re
    named = re.compile(r"SWM|Solid Waste Management Rules|MoHUA|NITI Aayog|UN-Habitat|World Bank|Swachh Bharat Mission"
                       r"|guidebook|CPCB|Plastic Waste Management|framework|toolkit|compendium|Gazette")
    for entry in faq.knowledge()["entries"]:
        texts = [entry["questions"][0]] + list(entry["answer"].values()) + list((entry.get("citizen_action") or {}).values())
        if entry.get("topic") == "programmes":
            # "What is Swachh Bharat Mission?" is asked by name: the programme may be named, no other source.
            texts = [named.sub(lambda m: "" if m.group(0) == "Swachh Bharat Mission" else m.group(0), t) for t in texts]
        assert not any(named.search(t) for t in texts), entry["id"]


# Questions that used to be answered by the wrong topic (complaint status, collection history...).
@pytest.mark.parametrize("message, guide", [
    ("how to dispose of old mattress", "iec:item:old_mattress"),
    ("where do I throw old furniture", "iec:item:old_furniture"),
    ("what happens to my garbage after collection", "faq:after_collection"),
    ("is biogas good for home", "faq:biogas_home"),
    ("which day is collection for hazardous waste", "faq:iec_013"),
    ("can I get free compost bin", "faq:iec_026"),
    ("the collector mixes my segregated waste", "faq:iec_079"),
    ("how to report a collector mixing waste", "faq:iec_079"),
    ("what is swachh bharat mission", "out_of_scope"),
    ("what is swachh survekshan", "out_of_scope"),
    ("can I compost in winter", "faq:compost_winter"),
    ("who can donate blood", "blood_donor_eligibility"),
    ("what is the difference between wet and dry waste", "faq:wet_vs_dry"),
    ("what is the fine for littering", "faq:iec_043"),
])
def test_former_wrong_answers(message, guide):
    assert say(message)["answer_guide"] == guide


def test_fine_and_fee_answers_do_not_start_with_yes():
    for message in ("what is the fine for littering", "how much is the user fee for garbage"):
        reply = say(message)
        if reply["answer_guide"].startswith("faq:"):
            assert not reply["answer"].startswith("Yes"), message


def test_dustbin_complaints_are_not_taken_by_the_dustbin_faq():
    for message in ("dustbin is overflowing", "dustbin not emptied", "public dustbin is broken"):
        assert say(message)["answer_guide"] != "faq:get_dustbins", message


def test_no_answer_tells_what_other_cities_did():
    """The dataset is full of city case studies: none of it helps a citizen here."""
    import json
    from pathlib import Path
    places = re.compile(r"Panaji|Bhopal|Alappuzha|Indore|Vengurla|Mysuru|Jamshedpur|Kakinada|Ambikapur|Taliparamba|"
                        r"Bobbili|Prayagraj|Kumbh|Paulo|Indonesia|[Tt]wo bins", re.IGNORECASE)
    for entry in faq.knowledge()["entries"]:
        text = entry["answer"]["en"] + " " + (entry.get("citizen_action") or {}).get("en", "")
        if entry["id"] != "iec_003":  # "are two bins right?" is the question there
            assert not places.search(text), entry["id"]
        for lang in ("bn", "hi"):
            known = json.loads(Path(f"data/i18n/faq_{lang}.json").read_text(encoding="utf-8"))
            for part in (entry["answer"]["en"], (entry.get("citizen_action") or {}).get("en")):
                assert not part or part in known, (lang, entry["id"])


@pytest.mark.parametrize("message", ["স্বচ্ছ ভারত মিশন কী", "स्वच्छ भारत मिशन क्या है", "buy plastic bottles online", "can i eat waste",
                                     "how to charge battery", "my boss is garbage", "mosquito bite treatment"])
def test_not_about_sorting_waste(message):
    assert say(message)["answer_guide"] == "out_of_scope"


@pytest.mark.parametrize("message", ["swachh bharat toilet near me", "can i buy a dustbin online", "how to charge battery waste",
                                     "my friend is throwing garbage", "my neighbour is burning garbage"])
def test_still_ours(message):
    assert say(message)["answer_guide"] != "out_of_scope"
