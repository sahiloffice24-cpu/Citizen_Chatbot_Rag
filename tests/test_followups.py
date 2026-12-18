"""Several items in one message, "when will the van come", follow-up questions, and hiding app-testing entries."""
import asyncio

import pytest

from app import chat, test_data


def say(message, lang=None, **kwargs):
    return asyncio.run(chat.process_chat(message, lang=lang, **kwargs))


# ---------- several items in one message ----------

@pytest.mark.parametrize("message, lang, items", [
    ("where do I throw battery and banana peel", "en", ["battery", "banana_peel"]),
    ("battery, glass bottle, diaper", "en", ["battery", "glass_bottle", "diaper"]),
    ("I have a battery and a broken glass which bin", "en", ["battery", "broken_glass"]),
    ("ব্যাটারি আর কলার খোসা কোথায় ফেলব", "bn", ["battery", "banana_peel"]),
    ("बैटरी और केले का छिलका कहाँ डालें", "hi", ["battery", "banana_peel"]),
])
def test_every_item_named_is_answered(message, lang, items):
    reply = say(message, lang)
    assert reply["answer_guide"] == "iec:items" and reply["iec_items"] == items
    assert reply["answer"].count("→") == len(items)


@pytest.mark.parametrize("message, item", [("where do I throw old pots and pans", "steel_utensil"),
                                           ("where do I throw a plastic bottle", "plastic_bottle")])
def test_one_thing_stays_one_answer(message, item):
    assert say(message)["answer_guide"] == f"iec:item:{item}"


# ---------- "when will the van come": how far the nearest one is ----------

@pytest.mark.parametrize("message, lang", [
    ("When does the garbage van come to my area?", "en"), ("What time is garbage collection?", "en"),
    ("ময়লার গাড়ি কখন আসবে", "bn"), ("कचरा गाड़ी कब आएगी", "hi"), ("kachra gadi kitni door hai", "hi"),
])
def test_when_will_the_van_come_shows_how_far(message, lang):
    reply = say(message, lang, latitude=22.57, longitude=88.40)
    assert reply["answer_guide"] == "garbage_vehicles_nearest"
    assert ("km" in reply["answer"]) or ("কিমি" in reply["answer"]) or ("किमी" in reply["answer"])
    assert reply["note"] == chat.tr("I can't tell exactly when a garbage vehicle will reach you. "
                                    "This is how far the nearest one is right now.", lang)


def test_all_vans_and_the_clock_are_unchanged():
    assert say("Where are the garbage vehicles?")["answer_guide"] == "garbage_vehicles"
    assert say("what time is it")["answer_guide"] != "garbage_vehicles_nearest"


# ---------- follow-up questions ----------

def conversation(messages, lang=None):
    context, guides = None, []
    for m in messages:
        reply = say(m, lang, context=context)
        context = reply.get("context")
        guides.append(reply["answer_guide"])
    return guides


def test_an_item_answer_gives_its_context_and_others_none():
    assert say("used battery")["context"] == "battery"
    assert "context" not in say("where is the nearest toilet")


BROKEN_GLASS = {"iec:item:broken_glass", "faq:iec_085"}  # the item, or the FAQ "How do I throw away broken glass?"
GLASS = BROKEN_GLASS | {"iec:item:glass_bottle"}


@pytest.mark.parametrize("messages, lang, last", [
    (["what about glass?", "and a broken one?"], "en", BROKEN_GLASS),
    (["what about glass?", "and a broken one?", "can I recycle it?"], "en", GLASS),
    (["used battery", "and a phone?"], "en", {"iec:item:mobile_phone"}),
    (["बैटरी कहाँ डालें", "और टूटा हुआ कांच?"], "hi", BROKEN_GLASS),
])
def test_follow_ups_about_the_last_item(messages, lang, last):
    assert conversation(messages, lang)[-1] in last


@pytest.mark.parametrize("message, guide", [("where is the nearest toilet", "toilets_nearest"),
                                            ("What complaint types are available?", "complaint_types")])
def test_a_clear_new_question_is_never_changed(message, guide):
    assert say(message, context="battery")["answer_guide"] == guide


def test_an_unknown_context_is_ignored():
    assert say("and a broken one?", context="no_such_item")["answer_guide"] == say("and a broken one?")["answer_guide"]


# ---------- app-testing entries in the live data ----------

@pytest.fixture(autouse=True)
def hiding_on(monkeypatch):
    monkeypatch.setenv("HIDE_TEST_DATA", "true")  # off for the other tests (tests/conftest.py)


@pytest.mark.parametrize("api, record", [
    ("zone_list", {"zoneName": "Test Zone"}), ("zone_list", {"zoneName": "abc"}), ("zone_list", {"zoneName": "T1"}),
    ("toilets", {"toiletName": "Bishwajit"}),
    ("blood_donors", {"bD_Name": "Hshshs"}), ("blood_donors", {"bD_Name": "Bb Hc Nug"}),
    ("blood_donors", {"bD_Name": "Sample Donor"}), ("blood_donors", {"bD_Name": "Ddddd"}),
    ("blood_donors", {"bD_Name": "Android Dev", "bD_Emailid": "appynitty.dev@gmail.com"}),
    ("blood_donors", {"bD_Name": "Rakesh", "bD_Address": "bznznznn"}),
])
def test_testing_entries_are_hidden(api, record):
    assert test_data.is_test(api, record)


@pytest.mark.parametrize("api, record", [
    ("zone_list", {"zoneName": "Kolkata"}), ("zone_list", {"zoneName": "North 24 Parganas"}),
    ("toilets", {"toiletName": "Bengal SBM"}), ("toilets", {"toiletName": "KMC Toilet, Esplanade"}),
    ("blood_donors", {"bD_Name": "Md Rahim Sk", "bD_Address": "12, Park Street, Kolkata"}),
    ("blood_donors", {"bD_Name": "Shyam Krishna"}), ("blood_donors", {"bD_Name": "সুমিত্রা দাস"}),
])
def test_real_entries_are_kept(api, record):
    assert not test_data.is_test(api, record)


def test_hiding_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("HIDE_TEST_DATA", "false")
    assert not test_data.is_test("zone_list", {"zoneName": "Test Zone"})
