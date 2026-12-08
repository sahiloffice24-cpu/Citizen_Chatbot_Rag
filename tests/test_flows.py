"""Registration conversations: register a complaint, register as a blood donor.

A made-up logged-in citizen and a fake submit API (tests/fake_api.py) throughout, except
where no login or submitting switched off is the point of the test. No test ever reaches
a real submit API: that would file a real complaint.
"""
import asyncio
import time
from datetime import date, timedelta

import pytest

from app import chat, flows
from tests import fake_api

PHOTO = ("problem.jpg", b"\xff\xd8\xff fake jpeg", "image/jpeg")


@pytest.fixture(autouse=True)
def citizen_and_submit(logged_in, fake_submit):
    flows._submitted.clear()


def say(message, state=None, photo=None):
    return asyncio.run(chat.process_chat(message, state=state, photo=photo))


def conversation(*messages, photo_on=None):
    """Send messages in order, passing the state along. Returns every reply."""
    replies, state = [], None
    for message in messages:
        reply = say(message, state, PHOTO if message == photo_on else None)
        replies.append(reply)
        state = reply.get("state")
    return replies


# ---------- complaint ----------

def test_problem_answer_offers_to_register_it():
    result = say("garbage not collected from my street")
    assert result["suggestions"] == ["Register a complaint: garbage not collected from my street"]


def test_complaint_from_a_described_problem_skips_to_landmark():
    first = say("Register a complaint: garbage not collected from my street")
    assert first["answer_guide"] == "flow:grievance:landmark"
    assert "Waste not collected" in first["answer"]
    assert first["input"]["options"] == ["Skip", "Cancel"]


def test_full_complaint_with_photo():
    *_, confirm, done = conversation(
        "Register a complaint: garbage not collected from my street", "near the temple",
        "Submit with photo", photo_on="Submit with photo")
    assert "Complaint number: SWM" in done["answer"] and "photo was attached" in done["answer"]
    assert "state" not in done
    form = fake_api.SENT[-1]["form"]
    assert form["ComplaintTypeId"] == 101           # the API document's "Waste not collected"
    assert form["Landmark"] == "near the temple"
    assert form["MobileNo"] == "9000000001"         # from the profile, not from the chat
    assert form["FirstName"] == "Demo" and form["LastName"] == "Citizen"


def test_complaint_chosen_step_by_step_without_photo():
    replies = conversation("I want to register a complaint", "Drainage", "Blocked drain",
                           "Skip", "Submit without photo")
    assert replies[0]["input"]["type"] == "choice" and "Drainage" in replies[0]["input"]["options"]
    assert replies[1]["input"]["options"][:2] == ["Blocked drain", "Sewage overflow"]
    assert replies[2]["answer_guide"] == "flow:grievance:description"
    # "Skip" is not a description: it asks again
    assert replies[3]["answer_guide"] == "flow:grievance:description"


def test_description_then_landmark_then_submit():
    replies = conversation("register a complaint", "Drainage", "Blocked drain",
                           "water everywhere on the road", "Skip", "Submit without photo")
    done = replies[-1]
    assert fake_api.SENT[-1]["form"]["Description"] == "water everywhere on the road"
    assert fake_api.SENT[-1]["form"]["ComplaintTypeId"] == 401
    assert fake_api.SENT[-1]["form"]["Landmark"] == ""


def test_submit_with_photo_but_no_photo_asks_again():
    replies = conversation("Register a complaint: the drain is blocked", "Skip", "Submit with photo")
    assert replies[-1]["answer_guide"] == "flow:grievance:confirm"
    assert "attach the photo" in replies[-1]["answer"]


def test_cancel_at_any_step():
    replies = conversation("register a complaint", "Drainage", "cancel")
    assert replies[-1]["answer"] == "Okay, cancelled. Nothing was submitted."
    assert "state" not in replies[-1]


def test_same_submit_sent_twice_files_once():
    replies = conversation("Register a complaint: the drain is blocked", "Skip")
    state = replies[-1]["state"]
    first = say("Submit without photo", state)
    again = say("Submit without photo", state)  # e.g. the app retried
    assert first["answer"] == again["answer"]
    assert len(flows._submitted) == 1


def test_edited_state_is_rejected():
    state = say("register a complaint")["state"]
    payload, signature = state.rsplit(".", 1)
    tampered = payload[:-2] + ("AA" if payload[-2:] != "AA" else "BB") + "." + signature
    result = say("Submit without photo", tampered)
    assert result["answer_guide"] == "flow:expired" and "nothing was submitted" in result["answer"]


def test_expired_state_is_rejected(monkeypatch):
    state = say("register a complaint")["state"]
    monkeypatch.setattr(time, "time", lambda: 10 ** 10)
    assert say("Drainage", state)["answer_guide"] == "flow:expired"


def test_live_mode_without_login_submits_nothing(monkeypatch):
    """No login: the complaint buttons still work, but Submit asks for login and sends nothing."""

    async def must_not_call(*args, **kwargs):
        raise AssertionError("no API may be called")

    async def types():
        from tests.fake_api import response as mock_response
        return mock_response("grievance_types"), False

    monkeypatch.setattr(chat, "citizen_profile", lambda: None)  # not logged in
    monkeypatch.setattr(chat, "submit_api", must_not_call)
    monkeypatch.setattr(chat, "call_api", must_not_call)
    monkeypatch.setattr(chat, "_grievance_types", types)
    *steps, done = conversation("register a complaint", "Drainage", "Blocked drain",
                                "water on the road", "Skip", "Submit without photo")
    assert steps[0]["input"]["type"] == "choice"
    assert steps[-1]["answer_guide"] == "flow:grievance:confirm"
    assert done["answer_guide"] == "flow:needs_login"
    assert say("I want to register as a blood donor")["answer_guide"] == "flow:needs_login"


def test_complaint_buttons_use_the_api_document_types_when_live_api_fails(monkeypatch):
    """No Grievance API key yet (HTTP 401): the types from the API document are offered."""
    import httpx

    async def unauthorized(*args, **kwargs):
        request = httpx.Request("GET", "https://example.test")
        raise httpx.HTTPStatusError("401", request=request, response=httpx.Response(401, request=request))

    monkeypatch.setattr(chat, "call_api", unauthorized)
    first, second = conversation("I want to complain", "Door-to-Door Waste Collection")
    assert first["input"]["options"] == ["Door-to-Door Waste Collection", "Cancel"]
    assert "API document" in first["note"]
    assert second["input"]["options"][0] == "Waste not collected"


def test_live_submit_is_off_unless_allowed(monkeypatch):
    """Even with a logged-in citizen, nothing is submitted without ALLOW_LIVE_SUBMIT."""
    monkeypatch.setenv("ALLOW_LIVE_SUBMIT", "false")
    replies = conversation("Register a complaint: the drain is blocked", "Skip")
    state = replies[-1]["state"]
    monkeypatch.setattr(chat, "citizen_profile", lambda: {"name": "Test User", "mobile": "9000000002"})

    async def types():
        from tests.fake_api import response as mock_response
        return mock_response("grievance_types"), False

    async def must_not_call(*args, **kwargs):
        raise AssertionError("submit must not be called")

    monkeypatch.setattr(chat, "_grievance_types", types)
    monkeypatch.setattr(chat, "submit_api", must_not_call)
    result = say("Submit without photo", state)
    assert "switched off" in result["answer"]
    assert result["request_preview"]["Description"]  # what would have been sent, for checking


# ---------- blood donor ----------

def test_blood_donor_registration():
    *_, done = conversation("I want to register as a blood donor", "O+", "Never donated", "Register")
    body = fake_api.SENT[-1]["json"]
    assert body["BD_BGType"] == "O+" and body["BD_LastBD_Date"] == ""
    assert body["BD_Gender"] == "Male" and body["BD_Mobile_No"] == "9000000001"
    assert body["walletId"]
    assert "registered as a blood donor" in done["answer"]


def test_blood_group_in_the_first_message_is_used():
    first = say("register me as an AB- blood donor")
    assert first["answer_guide"] == "flow:blood_donor:last_date"


@pytest.mark.parametrize("when", [
    (date.today() - timedelta(days=200)).isoformat(),
    (date.today() - timedelta(days=200)).strftime("%d-%m-%Y"),
    (date.today() - timedelta(days=200)).strftime("%d/%m/%Y"),
])
def test_last_donation_date_formats(when):
    replies = conversation("register as blood donor", "B+", when)
    assert replies[-1]["answer_guide"] == "flow:blood_donor:confirm"


def test_recent_donor_is_told_to_wait():
    recent = (date.today() - timedelta(days=10)).isoformat()
    replies = conversation("register as blood donor", "B+", recent)
    assert "gap of at least 90 days" in replies[-1]["answer"] and "state" not in replies[-1]


def test_future_date_is_refused():
    future = (date.today() + timedelta(days=5)).isoformat()
    replies = conversation("register as blood donor", "B+", future)
    assert replies[-1]["answer_guide"] == "flow:blood_donor:last_date"
    assert "not in the future" in replies[-1]["answer"]


def test_age_is_asked_when_the_profile_has_no_birth_date(monkeypatch):
    monkeypatch.setattr(chat, "citizen_profile", lambda: {"name": "Test", "mobile": "9000000003"})
    replies = conversation("register as blood donor", "16")
    assert replies[0]["answer_guide"] == "flow:blood_donor:age"
    assert "18 to 65" in replies[-1]["answer"]


@pytest.mark.parametrize("message", ["i want to regeester the comaplin", "registr complant", "lodge my grievence"])
def test_misspelled_registration_request_starts_registration(message):
    first = say(message)
    assert first["answer_guide"] == "flow:grievance:category"
    assert "Drainage" in first["input"]["options"]


def test_question_about_complaint_types_does_not_start_registration():
    assert "state" not in say("what complaints can I raise")


# ---------- confirm needs the button itself; ordinary words do not cancel ----------

@pytest.mark.parametrize("reply", ["I do not want to register", "don't register me", "is", "re", "e", "registered?"])
def test_blood_donor_confirm_needs_the_register_button(reply):
    *_, last = conversation("I want to register as a blood donor", "O+", "Never donated", reply)
    assert last["answer_guide"] == "flow:blood_donor:confirm"  # asked again, nothing registered
    assert not fake_api.SENT and not flows._submitted


@pytest.mark.parametrize("reply", ["register", "  REGISTER ", "1", "নিবন্ধন করুন", "पंजीकरण करें"])
def test_blood_donor_confirm_accepts_the_button(reply):
    *_, done = conversation("I want to register as a blood donor", "O+", "Never donated", reply)
    assert done["answer_guide"] == "flow:blood_donor:submitted"


@pytest.mark.parametrize("reply", ["out", "photo", "submit", "don't submit without photo"])
def test_complaint_confirm_needs_a_submit_button(reply):
    *_, last = conversation("Register a complaint: the drain is blocked", "Skip", reply)
    assert last["answer_guide"] == "flow:grievance:confirm"
    assert not flows._submitted


@pytest.mark.parametrize("landmark", ["band stand", "stop near school", "Band Box market", "exit gate of the park"])
def test_landmark_words_do_not_cancel(landmark):
    *_, last = conversation("Register a complaint: the drain is blocked", landmark)
    assert last["answer_guide"] == "flow:grievance:confirm"
    assert landmark in last["answer"]


@pytest.mark.parametrize("reply", ["na", "no", "none", "Skip", "নেই", "বাদ দিন", "नहीं"])
def test_no_landmark_counts_as_skip(reply):
    *_, last = conversation("Register a complaint: the drain is blocked", reply)
    assert last["answer_guide"] == "flow:grievance:confirm"
    assert flows.read_state(last["state"])["landmark"] == ""


@pytest.mark.parametrize("word", ["cancel", "Cancel", "বাতিল", "रद्द"])
def test_clear_cancel_still_works_while_typing(word):
    *_, last = conversation("Register a complaint: the drain is blocked", word)
    assert last["answer_guide"] == "flow:cancelled"


def test_soft_cancel_words_still_work_on_buttons():
    *_, last = conversation("register a complaint", "stop")
    assert last["answer_guide"] == "flow:cancelled"


# ---------- My City - My Idea ----------

def test_city_idea_submits_category_and_description():
    replies = conversation("I want to give my idea", "New innovation idea",
                           "Put solar lights in every park", "Submit")
    assert [r["answer_guide"] for r in replies[:3]] == [
        "flow:city_idea:category", "flow:city_idea:description", "flow:city_idea:confirm"]
    sent = fake_api.SENT[-1]
    assert sent["api"] == "city_idea_submit"
    body = sent["json"]
    assert body["Category"] == "New innovation idea" and body["Remark"] == "Put solar lights in every park"
    assert body["MobileNo"] == "9000000001" and body["Name"]
    assert "idea has been submitted" in replies[-1]["answer"]


def test_city_idea_offers_the_three_categories():
    first = say("My city my idea")
    assert first["input"]["options"] == flows.IDEA_CATEGORIES + [flows.CANCEL]


def test_city_idea_needs_submit_and_can_be_cancelled():
    replies = conversation("I want to give my idea", "Citizen Feedback", "More dustbins near the market", "yes")
    assert replies[-1]["answer_guide"] == "flow:city_idea:confirm" and not fake_api.SENT
    cancelled = conversation("I want to give my idea", "Cancel")[-1]
    assert cancelled["answer_guide"] == "flow:cancelled" and not fake_api.SENT


def test_city_idea_needs_login(monkeypatch):
    monkeypatch.setattr(chat, "_profile", lambda: asyncio.sleep(0, None))
    assert say("I want to give my idea")["answer_guide"] != "flow:city_idea:category"


# ---------- toilet feedback ----------

def test_toilet_feedback_submits_the_rating():
    replies = conversation("I want to give feedback on a toilet", "Sealdah Station Toilet", "Poor", "Submit")
    assert [r["answer_guide"] for r in replies[:3]] == [
        "flow:toilet_feedback:toilet", "flow:toilet_feedback:rating", "flow:toilet_feedback:confirm"]
    sent = fake_api.SENT[-1]
    assert sent["api"] == "toilet_feedback_submit"
    assert sent["json"]["ToiletId"] == 2 and sent["json"]["Feedback"] == "Poor" and sent["json"]["WalletId"]
    assert "Sealdah Station Toilet" in replies[-1]["answer"]


def test_toilet_feedback_lists_toilets_from_the_api():
    options = say("Toilet feedback")["input"]["options"]
    assert "Esplanade Public Toilet" in options and options[-1] == flows.CANCEL


def test_toilet_rating_only_accepts_the_buttons():
    replies = conversation("Toilet feedback", "Esplanade Public Toilet", "it was okay I guess")
    assert replies[-1]["answer_guide"] == "flow:toilet_feedback:rating" and not fake_api.SENT


def test_toilet_feedback_submitted_twice_files_once():
    replies = conversation("Toilet feedback", "Esplanade Public Toilet", "Good", "Submit")
    again = say("Submit", replies[-2]["state"])
    assert len(fake_api.SENT) == 1 and again["answer"] == replies[-1]["answer"]


def test_city_idea_accepts_a_short_word_like_good():
    replies = conversation("i  want to give new idea", "Citizen Feedback", "good")
    assert replies[-1]["answer_guide"] == "flow:city_idea:confirm"


def test_city_idea_too_short_asks_again_in_one_line():
    reply = conversation("I want to give my idea", "Citizen Feedback", "?")[-1]
    assert reply["answer_guide"] == "flow:city_idea:description"
    assert reply["answer"] == "That was too short. Please write your idea or feedback in words."


@pytest.mark.parametrize("message", ["toilet feed back", "i want to give feed back on toilet",
                                     "yes i want to give feed back for this"])
def test_feed_back_in_two_words_starts_toilet_feedback(message):
    assert say(message)["answer_guide"] == "flow:toilet_feedback:toilet"


def test_feeding_worms_is_still_the_composting_answer():
    assert say("what to feed earthworms")["answer_guide"].startswith("faq:")


def test_toilet_list_offers_a_feedback_button():
    reply = say("show public toilets")
    assert reply["suggestions"] == ["I want to give feedback on a toilet"]
    assert say(reply["suggestions"][0])["answer_guide"] == "flow:toilet_feedback:toilet"


# ---------- answers point to the chat, with a button ----------

@pytest.mark.parametrize("question", ["What complaint types are available?",
                                      "What types of cleanliness issues can I report?"])
def test_complaint_lists_offer_registering_here(question):
    reply = say(question)
    assert "tap Register a complaint below" in reply["answer"]
    assert reply["suggestions"] == ["I want to register a complaint"]
    assert say(reply["suggestions"][0])["answer_guide"].startswith("flow:grievance")


def test_reported_problem_says_tap_the_button():
    reply = say("Garbage has not been collected")
    assert "tap the button below" in reply["answer"] and reply["suggestions"]
    assert "open Complaints in the app and choose" not in reply["answer"]


def test_blood_donor_list_offers_registering_here():
    reply = say("Show registered blood donors")
    assert reply["suggestions"] == ["I want to register as a blood donor"]
    assert say(reply["suggestions"][0])["answer_guide"].startswith("flow:blood_donor")


def test_no_answer_still_says_the_chatbot_cannot_do_what_it_now_does():
    from pathlib import Path
    text = Path("data/rag/answer_guides.json").read_text(encoding="utf-8")
    for old in ["This chatbot cannot register you", "This chatbot cannot submit it",
                "open Complaints in the app and choose"]:
        assert old not in text
