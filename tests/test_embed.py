"""Matching by meaning (app/embed.py) as a helper to keyword matching (app/chat.py).

The decision rule is tested without the model. The rest needs the model files in
models/multilingual-e5-small and is skipped without them.
"""
import asyncio
import os

import pytest

from app import chat, embed, flows

# ---------- the decision rule (no model needed) ----------

def ranked(*pairs):
    return [(score, target, target) for target, score in pairs]


def test_unsure_keyword_and_a_clear_meaning_match_answers():
    assert embed.decide("not_understood", ranked(("faq:iec_051", 0.99), ("payments", 0.94))) == ("answer", ["faq:iec_051"])


def test_unsure_keyword_and_a_close_race_asks():
    action, offer = embed.decide("not_understood", ranked(("toilets_list", 0.915), ("faq:iec_006", 0.912)))
    assert action == "ask" and offer[0] == "toilets_list"


def test_off_topic_scores_are_ignored():
    assert embed.decide("out_of_scope", ranked(("city_info", 0.88), ("payments", 0.85))) == ("keep", [])


def test_agreeing_or_close_keyword_answer_is_kept():
    assert embed.decide("toilets_list", ranked(("toilets_list", 0.95), ("toilets_nearest", 0.9)))[0] == "keep"
    assert embed.decide("iec:item:mobile_phone", ranked(("faq:iec_038", 0.968), ("iec:item:mobile_phone", 0.962)))[0] == "keep"


def test_clearly_better_meaning_replaces_a_wrong_keyword_answer():
    assert embed.decide("city_idea", ranked(("city_info", 0.95), ("how_to_reach", 0.9), ("city_idea", 0.89))) == \
        ("answer", ["city_info"])


def test_a_complaint_is_never_replaced_only_asked_about():
    action, offer = embed.decide("report_problem", ranked(("faq:iec_042", 0.99), ("faq:iec_043", 0.95),
                                                          ("report_problem", 0.9)))
    assert action == "ask" and "report_problem" in offer


def test_without_the_model_or_when_turned_off_nothing_changes(monkeypatch):
    monkeypatch.setenv("EMBED_ENABLED", "false")
    assert not embed.available() and embed.rank("where is the garbage van") == []


# ---------- with the model ----------

needs_model = pytest.mark.skipif(not (embed.model_dir() / "config.json").exists(),
                                 reason="embedding model not downloaded (models/multilingual-e5-small)")


@pytest.fixture
def meaning(monkeypatch):
    monkeypatch.setenv("EMBED_ENABLED", "true")
    if not embed.available():
        pytest.skip("torch or transformers not installed")
    embed.warm_up()


def say(message, state=None):
    return asyncio.run(chat.process_chat(message, state=state))


@needs_model
@pytest.mark.parametrize("message, guide", [
    ("i want to give blood", "flow:blood_donor:"),          # keyword said: list donors
    ("tell me something about this town", "city_info"),   # keyword said: city idea
    ("must i pay for garbage collection", "faq:iec_051"),  # keyword said: payments
    ("my compost pit stinks", "faq:compost_smell"),
    ("What do I do with waste after a puja?", "faq:iec_084"),  # keyword said: city culture
])
def test_meaning_fixes_keyword_mistakes(meaning, logged_in, message, guide):
    assert say(message)["answer_guide"].startswith(guide)


@needs_model
@pytest.mark.parametrize("message", ["what is the weather tomorrow", "recommend a good movie", "who won the cricket match"])
def test_off_topic_questions_still_get_no_answer(meaning, message):
    assert say(message)["answer_guide"] in ("out_of_scope", "not_understood")


@needs_model
@pytest.mark.parametrize("message, guide", [
    ("garbage not collected", "report_problem"),
    ("where is the garbage van", "garbage_vehicles"),
    ("where do i throw banana peel", "iec:item:banana_peel"),
    ("nearest toilet", "toilets_nearest"),
    # A catalogue item named in Bengali: meaning rated a battery FAQ higher and asked back.
    ("পুরোনো জুতো কোথায় ফেলব", "iec:item:old_shoes"),
    ("पुराने जूते कहाँ फेंकें", "iec:item:old_shoes"),
])
def test_clear_keyword_answers_are_kept(meaning, message, guide):
    assert say(message)["answer_guide"] == guide


@needs_model
def test_asking_back_by_meaning_answers_the_chosen_chip(meaning, logged_in):
    first = say("where do expired drugs go")
    assert first["answer_guide"] == "did_you_mean" and first["state"]
    targets = flows.read_state(first["state"])["targets"]
    assert len(targets) == len(first["suggestions"]) - 1  # plus "None of these"
    reply = say(first["suggestions"][0], state=first["state"])
    assert reply["answer_guide"] == targets[0]


# ---------- safety ----------

def test_a_changed_model_file_is_refused(tmp_path):
    for name in embed.manifest()["files"]:
        (tmp_path / name).write_text("not the real file")
    assert all("does not match" in p for p in embed.verify(tmp_path))
    (tmp_path / "config.json").unlink()
    assert "config.json is missing" in embed.verify(tmp_path)


def test_the_hugging_face_libraries_are_offline_at_runtime():
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["HF_HUB_DISABLE_TELEMETRY"] == "1"


@needs_model
def test_loading_and_answering_make_no_internet_connection(monkeypatch):
    import socket
    from app import embed as fresh

    def blocked(*args, **kwargs):
        raise AssertionError(f"network connection attempted: {args}")

    monkeypatch.setenv("EMBED_ENABLED", "true")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(fresh, "_model", None)  # load again, with the network blocked
    assert fresh.available(), fresh.problem
    assert fresh.rank("where is the garbage van")


# ---------- not understood, but about one of our topics: ask back with related questions ----------

@needs_model
@pytest.mark.parametrize("message", ["what is legacy waste", "is incineration of waste safe",
                                     "कचरा से बिजली कैसे बनती है"])
def test_unanswered_topic_question_is_asked_back_with_related_questions(meaning, message):
    reply = say(message)
    assert reply["answer_guide"] == "did_you_mean" and reply["matched_by"] == "related"
    assert reply["state"] and reply["suggestions"][-1] == "None of these"
    assert 1 <= len(reply["suggestions"]) - 1 <= 3


@needs_model
def test_related_ask_back_is_in_the_citizens_language(meaning):
    reply = say("ময়লা থেকে বিদ্যুৎ")
    assert reply["lang"] == "bn" and reply["answer"].startswith("ঠিক বুঝতে পারিনি")
    assert reply["suggestion_labels"][-1] == "এগুলোর কোনোটাই নয়"


@needs_model
@pytest.mark.parametrize("message", ["what is my bank balance", "how to cook biryani", "what is the cricket score"])
def test_off_topic_questions_get_no_related_questions(meaning, message):
    assert say(message)["answer_guide"] == "out_of_scope"


def test_names_topic():
    assert chat.names_topic("tell me about landfill") and chat.names_topic("কম্পোস্ট কী")
    assert not chat.names_topic("what is my bank balance")


def test_meaning_ranking_runs_off_the_request_loop(monkeypatch):
    """The model takes CPU time: it runs in a worker thread, so other people's replies are not held up."""
    import threading
    seen = []
    monkeypatch.setattr(embed, "rank", lambda message, limit=5: seen.append(threading.current_thread()) or [])
    assert asyncio.run(embed.rank_async("broken mirror")) == []
    assert seen and seen[0] is not threading.main_thread()
