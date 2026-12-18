"""AI check (app/ai_check.py): only unclear questions, and only our own stored answers.

No real model is called: `ai` replaces llm._call and records what was sent."""
import asyncio
import re

import pytest

from app import ai_check, chat, faq, llm


def say(message, **kwargs):
    return asyncio.run(chat.process_chat(message, **kwargs))


@pytest.fixture
def ai(monkeypatch):
    """ai.pick = "OFF", "NONE", any raw text, an exception, or a target ("faq:iec_041") to choose its number."""
    for name, value in (("LLM_ENABLED", "true"), ("LLM_PROVIDER", "openai"), ("LLM_API_KEY", "test-key"),
                        ("LLM_MODEL", "test-model"), ("LLM_WRITE_ANSWERS", ""), ("LLM_DAILY_LIMIT", "")):
        monkeypatch.setenv(name, value)

    class Fake:
        pick: object = "NONE"
        prompts: list = []

    async def call(system, user):
        Fake.prompts.append(user)
        if isinstance(Fake.pick, BaseException):
            raise Fake.pick
        label = chat.target_label(Fake.pick) if ":" in Fake.pick else None
        if label:
            return re.search(rf"^(\d+)\. {re.escape(label)}$", user, re.M).group(1)
        return Fake.pick

    Fake.prompts = []
    monkeypatch.setattr(llm, "_call", call)
    ai_check._cache.clear()
    ai_check._sent.update(day="", count=0)
    yield Fake
    ai_check._cache.clear()


@pytest.mark.parametrize("message", [
    "Where are the garbage vehicles?", "kachra gadi kab aayegi", "garbage not collected from my lane",
    "where do I throw a banana peel", "can i throw garbage in drain", "what is wet waste", "hello", "thanks",
    "I want to register a complaint", "toilet for ladies near bus stand", "Play waste quiz",
    "can i throw my wife in drain", "i want to kill myself",            # emergencies
    "what is the weather today", "tell me a joke", "why is the sky blue", "asdfgh", "drain",  # already known
    "accha mobile kaun sa hai", "पैसे कैसे कमाएं", "আমার মন খারাপ", "ghar kaise banaye", "is it ok to lie",  # names nothing of ours
])
def test_clear_questions_cost_nothing(ai, logged_in, message):
    say(message)
    assert ai.prompts == []


APP_QUESTIONS = [
    "our lane is in darkness since monday", "my complaint is not resolved yet", "i filed complaint last month what happened",
    "reset password", "my name is Rina Das and my house id is WB12", "blood pressure high what to do", "i want to buy a truck",
    "sulabh shauchalay kahan hai", "kachra gadi kahan hai", "waste collection vehicle", "what happens to the stuff after the truck takes it",
    "garbage tax bill kitna hai", "my garbage collection details", "o+ chahiye", "parks and lakes in the city",
    "my neighbour throws garbage in front of my gate every night", "rats everywhere because of dump", "book a hall",
    "রক্ত দিতে চাই", "অভিযোগের ধরন", "खून देना चाहता हूँ", "how do I update my profile", "plastic waste complaint status batao",
]


@pytest.mark.parametrize("message", APP_QUESTIONS)
@pytest.mark.parametrize("section", [None, "app", "waste"])
def test_nothing_about_the_app_goes_to_the_ai(ai, logged_in, message, section):
    say(message, section=section)
    assert ai.prompts == []


WASTE_QUESTIONS = ["is it ok to burn plastic at home", "recycle my old thoughts"]


@pytest.mark.parametrize("message", WASTE_QUESTIONS)
def test_the_ai_sees_only_the_question_and_our_waste_questions(ai, logged_in, message):
    say(message)
    assert len(ai.prompts) == 1 and message in ai.prompts[0]
    assert all(chat.section_of(target) == "waste" for target, _ in ai_check.options(message))
    guides = [chat.target_label(g["id"]) for g in chat.rag.load_guides()]
    assert not [g for g in guides if g and f". {g}\n" in ai.prompts[0]]


@pytest.mark.parametrize("pick", ["OFF", "NONE", "1", "2", "3", "7", "20"])
def test_no_choice_of_the_ai_calls_our_api(ai, monkeypatch, pick):
    async def forbidden(*args, **kwargs):
        raise AssertionError("the API was called")
    monkeypatch.setattr(chat, "call_api", forbidden)
    ai.pick = pick
    for message in WASTE_QUESTIONS:
        reply = say(message)
        assert "api_used" not in reply and not str(reply["answer_guide"]).startswith(("flow:grievance", "flow:blood"))


def test_our_own_words_with_another_meaning_are_refused_without_the_ai(ai, logged_in):
    for message in ("blood pressure high what to do", "i want to buy a truck", "how to burn fat"):
        assert say(message)["answer_guide"] == "out_of_scope"


@pytest.mark.parametrize("message", ["our lane is in darkness since monday", "sadak par andhera hai", "রাস্তা অন্ধকার", "मच्छर बहुत हो गए हैं"])
def test_dark_streets_and_mosquitoes_reach_the_complaint_answer(message):
    assert say(message)["answer_guide"] == "report_problem"


def test_off_topic_is_said_by_us(ai):
    ai.pick = "OFF"
    reply = say("recycle my old thoughts")
    assert reply["answer_guide"] == "out_of_scope" and "state" not in reply


def test_the_answer_is_ours_word_for_word(ai):
    ai.pick = "faq:iec_041"
    reply = say("is it ok to burn plastic at home")
    assert reply["matched_by"] == "ai_check"
    assert reply["answer"] == faq.entry_answer(faq.knowledge()["by_id"]["iec_041"])["answer"]


def test_our_answer_comes_in_the_citizens_language(ai):
    ai.pick = "faq:iec_041"
    assert re.search("[ঀ-৿]", say("is it ok to burn plastic at home", lang="bn")["answer"])


@pytest.mark.parametrize("bad", [
    "Yes, you can burn plastic safely.", "999", "0", "", "28 because it fits", None, TimeoutError(), RuntimeError("HTTP 429"),
])
def test_text_from_the_ai_is_never_shown(ai, monkeypatch, bad):
    question = "is it ok to burn plastic at home"
    ai.pick = bad if bad is not None else ""
    on = say(question)
    monkeypatch.setenv("LLM_ENABLED", "false")
    off = say(question)
    assert (on["answer"], on["answer_guide"]) == (off["answer"], off["answer_guide"])


def test_the_same_question_is_paid_for_once(ai):
    ai.pick = "OFF"
    for message in ("recycle my old thoughts", "recycle my old thoughts?", "recycle my old thoughts"):
        say(message)
    assert len(ai.prompts) == 1


def test_daily_limit(ai, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_LIMIT", "1")
    for message in WASTE_QUESTIONS:
        say(message)
    assert len(ai.prompts) == 1


@pytest.mark.parametrize("extra", ["call 9876543210", "me@example.com", "987 654 3210", "my address is 12 Lake Road"])
def test_a_message_with_personal_details_is_not_sent(ai, extra):
    say(f"is it ok to burn plastic at home {extra}")
    assert ai.prompts == []


def test_writing_answers_is_off_unless_switched_on(ai, monkeypatch):
    assert llm.enabled() and not llm.writes_answers()
    monkeypatch.setenv("LLM_WRITE_ANSWERS", "true")
    assert llm.writes_answers()


def test_the_switch_works_without_a_restart(ai, monkeypatch, tmp_path):
    """LLM_ENABLED changed in .env while the server runs; the rest of the chatbot is not touched."""
    import os
    env = tmp_path / ".env"
    monkeypatch.setattr(llm, "ENV_PATH", env)
    monkeypatch.setattr(llm, "_switch", {"mtime": 0.0, "value": None})
    assert llm.enabled()  # no change yet: the value from the start counts
    for n, (text, on) in enumerate([("LLM_ENABLED=false", False), ("LLM_ENABLED=true", True), ("OTHER=1", True), ("LLM_ENABLED=", False)], 1):
        env.write_text(text, encoding="utf-8")
        os.utime(env, (n, n))
        assert llm.enabled() is on, text
    assert say("is it ok to burn plastic at home")["answer"] and not ai.prompts
    assert say("battery kis bin me")["answer_guide"] == "iec:item:battery"
