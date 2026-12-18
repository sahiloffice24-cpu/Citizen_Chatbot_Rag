"""Citizens type the same question in many ways: typos, Banglish, Hinglish, Bengali and Hindi script, one word,
a state word ("broken bulb"). Each case here was answered wrongly once (checked on 2026-12-18)."""
import asyncio

import pytest

from app import chat, faq, iec, rag


def guide(message, lang="en"):
    return asyncio.run(chat.process_chat(message, lang=lang)).get("answer_guide")


@pytest.mark.parametrize("message,item", [
    ("broken bulb", "led_bulb"), ("fused bulb", "led_bulb"), ("tube light kharap hoye geche", "cfl_bulb"),
    ("greasy pizza box", "pizza_box"), ("chips wrapper", "chips_packet"), ("juice tetra pack", "tetra_pack"),
    ("medicine expired what to do", "expired_medicine"), ("old phone", "mobile_phone"),
])
def test_an_item_with_its_state_or_more_of_its_name(message, item):
    assert guide(message) == f"iec:item:{item}"


@pytest.mark.parametrize("message", ["broken glass on the road", "plastic bottles thrown on road", "my green bin is broken"])
def test_a_described_problem_is_still_not_an_item_answer(message):
    assert iec.answer(message) is None


@pytest.mark.parametrize("message,colour", [("হলুদ বিনে কী যায়", "yellow"), ("blue dustbin e ki ki dibo", "blue")])
def test_what_goes_in_a_bin_in_bengali_and_banglish(message, colour):
    assert guide(message) == f"iec:bin:{colour}"


def test_word_lists_are_read_like_messages_without_the_nukta():
    """"যায়" in a list matches "যায়" typed: both lose the nukta dot the same way."""
    assert iec._stem("যায়") in iec._QUESTION_STEMS and iec._stem("যায়") == iec._tokens("যায়")[0]


@pytest.mark.parametrize("word", ["kahan", "ekhon", "abhi", "kaise", "wala"])
def test_everyday_words_are_not_corrected_into_a_topic(word):
    """"kahan" (where) was read as "vahan" (vehicle), "ekhon" (now) as blood."""
    q = rag._analyze(f"toilet {word}", rag.knowledge())
    assert q["tokens"] == {"toilet"} and not q["guessed"]


@pytest.mark.parametrize("message,expected", [
    ("complain korbo", "flow:grievance"), ("can diabetic person donate blood", "blood_donor_eligibility"),
    ("kachra kab uthaya tha last time", "collection_"), ("sauchalay kidhar hai", "toilets_"),
    ("sulabh shauchalay kahan hai", "toilets_"), ("blod doner", "blood_donors_"), ("gaari kothay", "garbage_vehicles"),
    ("ময়লা নেওয়ার গাড়ি কোথায় আছে", "garbage_vehicles"), ("trade license fee pay", "payments"),
    ("single use plastic ban", "faq:plastic_banned_items"),
])
def test_varied_wording_reaches_the_right_answer(message, expected):
    assert str(guide(message)).startswith(expected)


@pytest.mark.parametrize("message", ["love problem solution", "share market tips", "stock market news"])
def test_other_meanings_are_out_of_scope(message):
    assert guide(message) == "out_of_scope"


def test_toilet_feedback_needs_a_feedback_word():
    assert rag.understand("sauchalay kidhar hai")[0][1]["id"] == "toilets_list"
    assert rag.understand("how was my complaint handled")[0][1]["id"] == "complaint_status"
    assert rag.understand("rate the public toilet")[0][1]["id"] == "toilet_feedback"


def test_an_faq_answer_that_says_complain_offers_the_complaint():
    reply = asyncio.run(chat.process_chat("ময়লা নিতে কেউ আসেনি", lang="bn"))
    assert reply["answer_guide"] == "faq:iec_053" and reply["suggestions"][0] == faq.COMPLAINT_BUTTON


def test_doubled_letters_in_the_faq_stemmer():
    assert [faq._stem(w) for w in ("banned", "stopped", "spilled", "dumping")] == ["ban", "stop", "spill", "dump"]


@pytest.mark.parametrize("message,expected", [("show complaints i filed", "complaint_status"),
                                              ("আমি রক্ত দিতে চাই", "blood_donor_register")])
def test_varied_wording_of_answers_that_need_a_login(message, expected):
    """Answered only after logging in: the matched answer is checked."""
    assert chat.understand(message)[1]["id"] == expected


@pytest.mark.parametrize("message", ["प्लास्टिक के खिलौने", "প্লাস্টিকের খেলনা", "রাবারের খেলনা"])
def test_material_words_in_bengali_and_hindi_belong_to_the_item(message):
    from app import iec
    assert iec.answer(message)["answer_guide"] == "iec:item:toys"


def test_a_material_the_item_is_not_made_of_does_not_match():
    from app import iec
    assert iec.answer("plastic battery") is None
