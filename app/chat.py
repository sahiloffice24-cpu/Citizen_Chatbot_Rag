"""Chat flow: question -> API -> live data -> RAG answer layer.

  detect_api()        which API answers the question
  api_client          calls the live API
  rag.render()        how the data is reframed into the displayed answer
"""
import asyncio
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from . import ai_check, arcade, detective, embed, faq, flows, i18n, iec, learn, llm, quiz, rag, scope, test_login
from .i18n import tr, trf
from .api_client import call_api, submit_api
from .api_registry import APIS
from .questions import QUESTION_LOOKUP, QUESTIONS, is_button, normalize

load_dotenv()

__all__ = ["QUESTIONS", "detect_api", "process_chat"]


def understand(message: str) -> tuple[str, dict] | None:
    """Work out which API and answer guide fit the question, or None if unsure."""
    known = QUESTION_LOOKUP.get(normalize(message))
    if known:
        return known["api"], rag.retrieve(known["api"], message)
    if rag.out_of_scope(message):
        return None
    ranked = rag.understand(message)
    if ranked and ranked[0][0] >= rag.MIN_SCORE:
        guide = ranked[0][1]
        return guide["api"], guide
    return None


def detect_api(message: str) -> str | None:
    match = understand(message)
    return match[0] if match else None


def _first_question_per_topic(limit: int = 4) -> list[str]:
    seen, out = set(), []
    for q in QUESTIONS:
        if q["topic"] not in seen:
            seen.add(q["topic"])
            out.append(q["question"])
    return out[:limit]


OUT_OF_SCOPE = (
    "I'm the Citizen App help assistant, so I can only answer questions about this app and its services: "
    "complaints, garbage vehicles and collection, public toilets, blood donors, your city, "
    "how to reach the city, districts and zones, and which bin your waste goes in.\n\n"
    "Please ask about one of these, tap Topics, or try:"
)


def with_suggestions(reply: dict, values: list[str], labels: list[str] | None = None) -> dict:
    """Chips: `suggestions` are sent back when tapped (English, what the bot matches on);
    `suggestion_labels` are what the citizen sees, in their language."""
    reply["suggestions"] = values
    reply["suggestion_labels"] = labels or [tr(v) for v in values]
    return reply


# Guides that list complaint categories: an advice question goes to the waste FAQ before these.
COMPLAINT_LISTS = {"report_problem", "cleanliness_issues", "complaint_types"}

# Offered when an unclear question is about waste but names nothing more specific.
WASTE_STARTERS = ["How do I segregate my waste?", "How to make compost at home?"]


# Words naming a topic this chatbot covers. A question that names one but that nothing
# understood ("what is legacy waste", "tell me about landfill") is asked back with the
# closest questions we can answer, instead of "I can only answer questions about this app".
# Off-topic questions ("what is my bank balance") name none, so meaning (whose scores for
# off-topic questions overlap with related ones) is never used for them.
TOPIC_WORDS = {
    "waste", "garbage", "trash", "rubbish", "litter", "littering", "kachra", "kachara", "kooda", "kuda", "compost",
    "composting", "vermicompost", "vermicomposting", "biogas", "landfill", "dump", "dumping", "dumpsite", "recycle",
    "recycling", "recyclable", "recycler", "rdf", "plastic", "polythene", "segregate", "segregation", "segregating",
    "bin", "bins", "dustbin", "collection", "collector", "sanitation", "sweeping", "sweeper", "drain", "nala",
    "nallah", "sewer", "ewaste", "hazardous", "biomedical", "sanitary", "diaper", "toilet", "toilets", "washroom",
    "donor", "donors", "blood", "complaint", "complaints", "grievance", "vehicle", "van", "truck", "zone", "zones",
    "district", "districts", "ward", "municipality", "cleanliness", "dirty", "mosquito", "safaimitra", "kabadiwala",
    "raddi", "raddiwala", "scrap", "incineration", "leachate", "manure", "fertiliser", "fertilizer", "organic",
    "debris", "rubble", "swachh", "swachhata",
    "ময়লা", "আবর্জনা", "বর্জ্য", "কম্পোস্ট", "ডাস্টবিন", "শৌচালয়", "নর্দমা", "অভিযোগ", "রক্তদাতা",
    "कचरा", "कूड़ा", "कूड़े", "खाद", "शौचालय", "डस्टबिन", "नाली", "शिकायत", "रक्तदाता",
}
RELATED_MIN = 0.84  # meaning score for a related question offered back (only with a topic word)


def names_topic(message: str) -> bool:
    words = set(re.findall(r"[a-z0-9\u0900-\u097f\u0980-\u09ff]+", message.lower().replace("-", "")))
    words |= {w[:-1] for w in words if len(w) > 3 and w.endswith("s")}
    return bool(words & TOPIC_WORDS)


# Asking why or whether, not telling about a problem: "why do landfills catch fire", "is it okay to
# keep wet waste for two days". Anything about the citizen's own place or a missed service
# ("why is my drain blocked", "why is garbage not collected") stays a problem report.
EXPLAIN = re.compile(r"^\s*(why\s+(is|are|do|does|should|can)|is\s+it\s+(ok|okay|safe|bad|harmful|dangerous)|how\s+(does|do))\b",
                     re.IGNORECASE)
OWN_PROBLEM = re.compile(r"\b(my|our|here|near|nearby|this|these|there|not|no|never|nobody|\w+n'?t|street|road|lane|area|ward|"
                         r"colony|drains?|toilets?|dustbins?|dirty|overflow\w*|block\w*|complain\w*|report\w*|register\w*|someone|people|neighbou?rs?)\b",
                         re.IGNORECASE)
# "Can I kill mosquitoes?", "can I pee in the drain": asks permission, tells no problem. Asking to
# have something done ("can you get the drain cleaned") is one.
MAY_I = re.compile(r"^\s*(can|could|may|should|is\s+it\s+(ok|okay)\s+to)\s+(i|we)?\b", re.IGNORECASE)
WANTS_DONE = re.compile(r"\b(not|no|complain\w*|report\w*|register\w*|grievance|someone|you|get|fix\w*|clean\w*|repair\w*|"
                        r"remove\w*|collect\w*|pick\w*|clear\w*|lift\w*|tell|inform|overflow\w*|block\w*|dirty|broken)\b",
                        re.IGNORECASE)
CITY_GUIDES = {"city_info", "how_to_reach"}


def _wrong_guide(message: str, guide_id: str) -> bool:
    """The matched guide shares words with the question but cannot answer it."""
    if guide_id == "report_problem" and MAY_I.search(message) and not WANTS_DONE.search(message):
        return True
    if guide_id in COMPLAINT_LISTS:
        return bool(EXPLAIN.search(message)) and not OWN_PROBLEM.search(message)
    # "How does waste affect the river?" is about waste, not about the city's sights.
    return guide_id in CITY_GUIDES and bool(rag._tokens(message, rag.knowledge()) & {"garbage", "leftover"})


def _waste_fits(message: str) -> bool:
    """The waste FAQ has an answer for this message."""
    return bool(faq.answer(message))


def _names_a_thing(message: str) -> bool:
    """One to three words that name something, not a question or a topic: "matchbox", "clay tea cup"."""
    words = re.findall(r"[a-z\u0900-\u097f\u0980-\u09ff]{2,}", message.lower())
    return 1 <= len(words) <= 3 and not faq.QUESTION.search(message) and not rag.out_of_scope(message) \
        and not names_topic(message) and (not words[0].isascii() or bool(re.search("[aeiouy]", words[0]))) \
        and not set(words) & {"yes", "no", "ok", "okay", "please", "test", "asdfgh"}


def section_of(target: str) -> str:
    """The help section an answer belongs to: "waste" (bins, composting, plastic) or "app" (services)."""
    return "waste" if target.startswith(("faq:", "iec:")) else "app"


def names_service(message: str) -> bool:
    """Names one of our topics or services, also misspelled ("toilt")."""
    return names_topic(message) or bool(rag._tokens(message, rag.knowledge()) & rag.SERVICES)


def off_topic(message: str) -> bool:
    """Names an off-topic subject and nothing this chatbot covers: "how do I cook biryani".
    ("Is cleaning the city only the government's job?" is about cleanliness, not jobs.)"""
    if rag.OTHER_MEANING.search(message):  # "blood pressure" is not about blood donors
        return True
    return rag.out_of_scope(message) and not names_topic(message) and not re.search(r"\bclean", message.lower())


def related_questions(message: str, limit: int = 3) -> list[tuple[str | None, str]]:
    """The closest questions we can answer, as (target, label): waste FAQ entries sharing
    a specific word first, then the closest by meaning when the model is loaded."""
    out: list[tuple[str | None, str]] = [(f"faq:{e['id']}", e["questions"][0]) for _, e in faq.rank(message)[:2]]
    if embed.ready():
        guides = {g["id"]: g for g in rag.load_guides()}
        for score, target, _ in embed.rank(message, limit=12):
            label = target_label(target)
            if score >= RELATED_MIN and label and _usable(target, message, guides):
                out.append((target, label))
    if not out:
        out = [(None, q) for q in rag.suggestions(message)]
    seen, picked = set(), []
    for target, label in out:
        if label not in seen:
            seen.add(label)
            picked.append((target, label))
    return picked[:limit]


def _ask_related(message: str) -> dict | None:
    """ "Did you mean" with the closest questions on the same topic, or None."""
    options = related_questions(message)
    if not options:
        return None
    shown = [shown_label(target, label) for target, label in options]
    reply = with_suggestions({
        "answer": tr("I'm not sure I understood. Did you mean:") + "\n"
        + "\n".join(f"{i}. {q}" for i, q in enumerate(shown, 1)),
        "answer_guide": "did_you_mean",
        "matched_by": "related",
    }, [label for _, label in options], shown)
    targets = [t for t, _ in options]
    return learn.ask(message, reply, targets if all(targets) else None)


def _not_understood(message: str) -> dict:
    # Close to something the app does, but not clear: offer the closest questions.
    # Naming none of our topics, it is told so directly, not offered questions it did not ask.
    ideas = [] if rag.out_of_scope(message) or not names_service(message) else rag.suggestions(message)
    if ideas:
        # Close waste FAQ questions first ("meat compost"), then the app's own questions.
        close = [e["questions"][0] for _, e in faq.rank(message)[:2]]
        if not close and "garbage" in rag._tokens(message, rag.knowledge()):
            close = WASTE_STARTERS  # "waste management tips": awareness answers, not only van services
        ideas = list(dict.fromkeys(close + ideas))[:4]
    if ideas:
        shown = [tr(q) for q in ideas]
        return with_suggestions({
            "answer": tr("Sorry, I didn't understand that. Did you mean:") + "\n"
            + "\n".join(f"{i}. {q}" for i, q in enumerate(shown, 1)),
            "answer_guide": "not_understood",
        }, ideas, shown)
    # Not about the app at all (or not words): say what this chatbot is for.
    return _out_of_scope()


NOT_AVAILABLE_YET = (
    "House-wise garbage collection history is not available yet: the API for it has not been "
    "provided. You can ask where the garbage vehicles are right now, or report garbage that was not collected."
)


def _api_label(api_name: str) -> str:
    api = APIS[api_name]
    if not api["path"]:
        return "placeholder (no real API yet)"
    return f"{api['method']} {api['path']}"


# ---------- registration conversations (app/flows.py) ----------

def citizen_profile() -> dict | None:
    """The logged-in citizen's profile, used to fill registration forms.

    None until the app's login token can be verified by this server (the API document
    has no endpoint for that yet); then this should look the citizen up with
    GetCitizenById. Never built from what is typed in chat.
    """
    return None


API_DOC_GRIEVANCE_TYPES = Path(__file__).resolve().parent.parent / "data" / "api_doc" / "grievance_types.json"
API_DOC_TYPES_NOTE = ("The live complaint type list could not be loaded, so the complaint types from "
                      "the API document are shown.")


async def _profile() -> dict | None:
    """citizen_profile(), or in live mode the TEST_CITIZEN_ID citizen (this computer only)."""
    return citizen_profile() or await test_login.profile()


async def first_name() -> str | None:
    """The logged-in citizen's first name, to greet them; None when nobody is logged in."""
    profile = await _profile()
    parts = str((profile or {}).get("name") or "").split()
    return parts[0].title() if parts else None


def greet(text: str, name: str | None) -> str:
    """"Hello! 👋 ..." -> "Hello Sahil! 👋 ...": the name goes before the greeting's "!"."""
    if not name:
        return text
    mark = text.find("!")
    return text[:mark] + f" {name}" + text[mark:] if 0 < mark <= 20 else f"{name}, {text}"


PROFILE_FIELDS = [
    ("name", "Name"), ("mobile", "Mobile"), ("email", "Email"), ("houseId", "House ID"),
    ("address", "Address"), ("areaName", "Area"), ("wardName", "Ward"), ("zoneName", "Zone"),
    ("ulbName", "ULB"),
]


def _profile_answer(profile: dict) -> dict:
    lines = [tr("Your details:")] + [
        f"{tr(label)}: {profile[key]}" for key, label in PROFILE_FIELDS if profile.get(key) not in (None, "")]
    result = {"answer": "\n".join(lines), "answer_guide": "citizen_details",
              "api_used": _api_label("citizen_details")}
    if profile.get("test_login"):
        result["note"] = trf("Test login: shown as citizen ID {id}. For testing only.", id=test_login.citizen_id())
    return result


async def _grievance_types() -> tuple[Any, bool]:
    """The complaint types, and whether they are the API document's list instead of live data.

    When the live API cannot be reached (for example, no Grievance API key yet), the
    complaint flow still shows its buttons, using the types from the API document.
    """
    try:
        return await call_api("grievance_types"), False
    except (httpx.HTTPError, ValueError):
        return json.loads(API_DOC_GRIEVANCE_TYPES.read_text(encoding="utf-8")), True


def _types_tag(reply: dict, from_doc: bool) -> dict:
    # Only while the type buttons are on screen (choosing the category or the issue).
    if from_doc and reply.get("answer_guide") in ("flow:grievance:category", "flow:grievance:issue"):
        reply["note"] = tr(API_DOC_TYPES_NOTE)
    return reply


async def _start_flow(flow: str, message: str) -> dict:
    profile = await _profile()
    if flow == "grievance":
        # Choosing the complaint type needs no login: the profile is needed only to submit.
        types, from_doc = await _grievance_types()
        return _types_tag(flows.start_grievance(message, types), from_doc)
    if profile is None:
        return flows.needs_login()  # the questions and the submit need the citizen's profile
    if flow == "city_idea":
        return flows.start_city_idea(message)
    if flow == "toilet_feedback":
        try:
            toilets = await call_api("toilets")
        except (httpx.HTTPError, ValueError):
            return {"answer": tr("The public toilet list could not be loaded right now. Please try again later."),
                    "answer_guide": "flow:toilet_feedback:unavailable", "api_used": _api_label("toilets")}
        return flows.start_toilet_feedback(message, toilets)
    return flows.start_blood_donor(message, profile)


async def _continue_flow(message: str, state: dict, photo: tuple[str, bytes, str] | None) -> dict:
    profile = await _profile()
    types = None
    if state["flow"] == "grievance":
        types, from_doc = await _grievance_types()
        step = flows.continue_grievance(message, state, types)
        if isinstance(step, dict):
            return _types_tag(step, from_doc)
    else:
        if profile is None:
            return flows.needs_login()
        step = OTHER_FLOWS[state["flow"]](message, state, profile)
        if isinstance(step, dict):
            return step
    if profile is None:
        return flows.needs_login()  # confirmed, but no logged-in citizen: nothing is submitted
    return await _submit(state, profile, photo, types)


OTHER_FLOWS = {
    "blood_donor": flows.continue_blood_donor,
    "city_idea": lambda message, state, profile: flows.continue_city_idea(message, state),
    "toilet_feedback": lambda message, state, profile: flows.continue_toilet_feedback(message, state),
}
# Flows that send a JSON body: (API, body builder, thank-you text).
JSON_SUBMITS = {
    "blood_donor": ("blood_donor_registration", flows.blood_donor_body, flows.blood_donor_done),
    "city_idea": ("city_idea_submit", flows.city_idea_body, flows.city_idea_done),
    "toilet_feedback": ("toilet_feedback_submit", flows.toilet_feedback_body, flows.toilet_feedback_done),
}


async def _submit(state: dict, profile: dict, photo: tuple[str, bytes, str] | None, types: Any) -> dict:
    done = flows.already_submitted(state)
    if done:
        return done  # Submit sent twice: the same answer, nothing filed again
    grievance = state["flow"] == "grievance"
    if grievance and state.get("with_photo") and photo is None:
        state.pop("with_photo", None)
        return flows.next_grievance_step(
            state, flows.grievance_categories(types), "Please attach the photo, or submit without one.")

    api_name, make_body, done_text = (("grievance_submit", None, None) if grievance
                                      else JSON_SUBMITS[state["flow"]])
    form = flows.grievance_form(state, profile) if grievance else None
    body = None if grievance else make_body(state, profile)
    result: dict = {"api_used": _api_label(api_name), "answer_guide": f"flow:{state['flow']}:submitted"}
    if not flows.live_submit_allowed():
        result["answer"] = tr("Submitting is switched off on this server (ALLOW_LIVE_SUBMIT is not set), "
                              "so nothing was submitted.")
        # So the Android and backend teams can check exactly what would be sent.
        result["request_preview"] = form if grievance else body
        return result
    else:
        try:
            files = {"imageFile": photo} if grievance and photo else None
            response = await submit_api(api_name, form=form, files=files, json_body=body)
        except httpx.HTTPStatusError as error:
            result["answer"] = trf("The registration was not accepted (API returned HTTP {code}), so nothing was "
                                   "registered. Please try again later.", code=error.response.status_code)
            return result
        except (httpx.RequestError, ValueError):
            # The request may have reached the server: do not invite a duplicate.
            result["answer"] = (
                tr("The connection failed while submitting, so it is not certain whether it was registered.") + " "
                + tr('Please ask "What is my complaint status?" before trying again.' if grievance
                     else "Please check in the Citizen App before trying again."))
            return result
    result["answer"] = flows.grievance_done(response, bool(photo)) if grievance else done_text(state)
    return flows.remember_submitted(state, result)


async def process_chat(
    message: str,
    latitude: float | None = None,
    longitude: float | None = None,
    state: str | None = None,
    photo: tuple[str, bytes, str] | None = None,
    lang: str | None = None,
    section: str | None = None,
    context: str | None = None,
) -> dict:
    """Answer one message, in the app's language (`lang`: en, bn or hi), or in the
    script the citizen typed in (Bengali or Hindi) when no language is given.

    section: the help the citizen opened ("app" or "waste", app/questions.py SECTIONS). Only a
    hint for unclear questions: a clear question gets the same answer in every section.

    context: the item the previous answer was about (its `context`), for a follow-up such as
    "and a broken one?" or "can I burn it?"."""
    # One spelling for letters keyboards type two ways: Bengali "য়"/"ড়" and Hindi "फ़"/"ज़" as a single
    # character or as letter + dot. Our data is NFC, so without this "পাবলিক টয়লেট কোথায়" was not understood.
    message = unicodedata.normalize("NFC", message)
    reply_lang = i18n.choose(lang, message)
    token = i18n.set_lang(reply_lang)
    try:
        # Someone in danger gets the emergency number first, in every section and unfinished chat;
        # inside a registration the citizen is describing something, so it goes on.
        danger = None if photo or (state and flows.read_state(state)) else scope.safety_reply(message)
        if danger:
            return {**danger, "lang": reply_lang}
        result = await _process_chat(message, latitude, longitude, state, photo, section)
        if context and not state and not photo:
            result, message = await _follow_up(message, context, result, latitude, longitude, section)
        if not state and not photo and embed.ready():
            # Matching by meaning helps where keywords were unsure or clearly off (app/embed.py).
            result = await _with_meaning(message, result, latitude, longitude, section)
        if section == "waste" and not state and not photo and result.get("answer_guide") in embed.UNSURE \
                and _names_a_thing(message):
            result = iec.ask_material(message.strip())  # "matchbox" in the waste section: what is it made of?
        if llm.enabled() and not (state and flows.read_state(state)) and not photo \
                and not QUESTION_LOOKUP.get(normalize(message)) and not learn.known_target(message) \
                and ai_check.needed(message, result.get("answer_guide")):
            # Unclear and about waste: the AI says which of our waste answers fits (never an app answer or API).
            result = await _with_ai_check(message, result, latitude, longitude)
        if not state and not photo and result.get("answer_guide") in llm.FALLBACK_FOR and "state" not in result \
                and not off_topic(message) and not ai_check._private_or_app(message):
            # Last step before asking back: an LLM answer written only from our waste documents.
            # Off (no key in .env), no documents close to the question, or no answer it may
            # give: the reply stays exactly as before (app/llm.py).
            result = await llm.answer(message) or result
        # (A "not understood" reply already offers the keyword suggestions: only meaning adds better ones.)
        if not state and not photo and "state" not in result and names_topic(message) and not off_topic(message) \
                and result.get("matched_by") != "ai_check" and (
                result.get("answer_guide") == "out_of_scope"
                or (result.get("answer_guide") == "not_understood" and embed.ready())):
            # Still not answered, but about one of our topics: ask back with the closest
            # questions on that topic ("what is legacy waste" -> wet, dry, biodegradable waste).
            result = await asyncio.to_thread(_ask_related, message) or result
        if result.get("answer_guide") in ("not_understood", "faq:did_you_mean") and "state" not in result:
            # Not sure: ask back and remember the choice, so staff can teach this wording (app/learn.py).
            result = learn.ask(message, result)
        if result.get("answer_guide", "").startswith("iec:item:"):
            result["context"] = result["answer_guide"].split(":", 2)[2]  # for a follow-up about the same thing
        elif result.get("follow_up_of"):
            result["context"] = result["follow_up_of"]  # a FAQ answer about the same thing: still that thing
        else:
            result.pop("context", None)
    finally:
        i18n.reset(token)
    result["lang"] = reply_lang
    return result


async def _process_chat(
    message: str,
    latitude: float | None,
    longitude: float | None,
    state: str | None,
    photo: tuple[str, bytes, str] | None,
    section: str | None = None,
) -> dict:
    flow_state = flows.read_state(state)
    if state and flow_state is None:
        expired_flow = quiz.token_flow(state)
        if expired_flow == quiz.FLOW:
            return quiz.expired()
        if expired_flow == detective.FLOW:
            return detective.expired()
        if expired_flow not in (iec.FLOW, learn.FLOW):  # an expired question back is simply dropped
            return {"answer": tr("That registration expired or could not be continued, so nothing was submitted. "
                                 "Please start again."), "answer_guide": "flow:expired"}
    if flow_state and flow_state.get("flow") in (quiz.FLOW, detective.FLOW) and is_button(message):
        flow_state = None  # another game or question was tapped during a game: the game ends
    if flow_state and flow_state.get("flow") == quiz.FLOW:
        reply = quiz.continue_quiz(message, flow_state)
        if reply is not None:
            return reply
        flow_state = None  # a question instead of an answer: leave the quiz, answer it as usual
    if flow_state and flow_state.get("flow") == detective.FLOW:
        reply = detective.continue_game(message, flow_state)
        if reply is not None:
            return reply
        flow_state = None  # as for the quiz
    if flow_state and flow_state.get("flow") == iec.FLOW:
        reply = iec.continue_material(message, flow_state)
        if reply is not None:
            return reply
        flow_state = None  # not one of the material buttons: answer the message as usual
    if flow_state and flow_state.get("flow") == learn.FLOW:
        message, direct, target = learn.continue_choice(message, flow_state)  # "Did you mean": the chip chosen
        if direct:
            return direct
        if target:
            reply = await answer_target(target, message, latitude, longitude)
            if reply:
                return reply
        flow_state = None
    if flow_state:
        return await _continue_flow(message, flow_state, photo)
    taught = learn.known_target(message)  # a wording staff approved from earlier choices (app/learn.py)
    if taught:
        reply = await answer_target(taught, message, latitude, longitude)
        if reply:
            return reply
    message = learn.known_wording(message)
    if flows.START_PREFIX.match(message):
        return await _start_flow("grievance", message)
    if quiz.is_start(message):
        return quiz.start()  # IEC waste quiz (app/quiz.py): only on quiz words
    if arcade.game_asked(message):
        return arcade.start(arcade.game_asked(message))  # small games played on the page (app/arcade.py)
    if arcade.menu_asked(message):
        return arcade.menu()  # "play games" typed: the games, as the welcome button shows them
    if detective.is_start(message):
        return detective.start()  # IEC mystery game (app/detective.py): only when "detective" is asked for
    faq_reply = faq.answer(message, anchored=True)  # "my compost smells": names a FAQ-only word (app/faq.py)
    if faq_reply:
        return faq_reply
    many = iec.answer_many(message)  # "battery and banana peel": an answer for each (app/iec.py)
    if many:
        return many
    iec_reply = iec.answer(message)  # "where do I throw X?" (app/iec.py): only waste-disposal questions
    if iec_reply and iec_reply["answer_guide"].startswith("iec:item:"):
        return iec_reply  # an item answer always wins: "where do I throw a diaper?"
    # The department's approved waste FAQ, on a strong match: before complaints and the APIs
    # ("Can I burn dry leaves?" is not a burning complaint), and over the guide's category or
    # segregation answer only on a near-exact wording (app/faq.py).
    approved = faq.approved_answer(message, faq.APPROVED_OVER_GUIDE if iec_reply else faq.APPROVED_MIN)
    if approved:
        return approved
    if iec_reply:
        return iec_reply

    chat_reply = rag.small_talk(message)
    if chat_reply:
        answer = tr(chat_reply["reply"])
        if chat_reply["id"] == "greeting":
            answer = greet(answer, await first_name())  # "Hello Sahil! 👋 ..."
        return {"answer": answer, "answer_guide": chat_reply["id"]}
    match = understand(message)
    if match and not QUESTION_LOOKUP.get(normalize(message)) and _wrong_guide(message, match[1]["id"]):
        match = None  # the waste FAQ, the AI or "Did you mean" instead of a confident wrong answer
    if match and not QUESTION_LOOKUP.get(normalize(message)) and iec.asks_bin(message) and iec.unknown_item(message):
        match = None  # "toilet cleaner bottle which bin" is about a bin, not a complaint or a toilet
    if match and section == "waste" and match[1]["id"] in COMPLAINT_LISTS \
            and not QUESTION_LOOKUP.get(normalize(message)) and not OWN_PROBLEM.search(message) and _waste_fits(message):
        match = None  # asked in the waste section, and not a described problem: the waste answers first
    if faq.is_advice(message) and not off_topic(message) and (match is None or match[1]["id"] in COMPLAINT_LISTS):
        # "How can I improve cleanliness in my area?" asks for advice: the waste FAQ answers it,
        # not the complaint lists. A described problem ("garbage not collected") never gets here.
        advice_reply = faq.advice(message)
        if advice_reply:
            return advice_reply
    if not match:
        late = iec.answer(message, allow_report=True)  # an item question worded like a complaint
        if late:
            return late
        thing = None if off_topic(message) else iec.unknown_item(message)  # "where do I throw my yoga mat?": ask what it is made of
        if thing:
            return iec.ask_material(thing)
        if not rag.out_of_scope(message):
            # Waste FAQ from official documents (app/faq.py): composting, plastic rules...
            # Only reached when nothing above understood the message. Off-topic messages
            # skip it: "best movie this year" is not "the best way to reduce waste".
            faq_reply = faq.answer(message)
            if faq_reply:
                return faq_reply
        return _not_understood(message)
    api_name, guide = match
    if not QUESTION_LOOKUP.get(normalize(message)) and not guide.get("flow"):
        # A waste FAQ entry that fits clearly better than a weak guide match
        # ("What is special care waste?" is not about van locations). app/faq.py
        ranked = rag.understand(message)
        override = faq.better_than(message, ranked[0][0] if ranked else 0.0, guide)
        if override:
            return override
    return await _answer_guide(message, api_name, guide, latitude, longitude)


# ---------- answering a known target (an answer_guide value) ----------

def _guide(target: str) -> dict | None:
    return next((g for g in rag.load_guides() if g["id"] == target), None)


def _item(target: str) -> dict | None:
    return next((i for i in iec.catalogue()["items"] if f"iec:item:{i['id']}" == target), None)


def target_label(target: str) -> str | None:
    """A question that stands for this answer, shown on a "Did you mean" chip."""
    if target.startswith("faq:"):
        entry = faq.knowledge().get("by_id", {}).get(target[4:])
        return entry["questions"][0] if entry else None
    if target.startswith("iec:item:"):
        item = _item(target)
        return f"Where do I throw {item['name']['en'].lower()}?" if item else None
    if target.startswith("iec:category:"):
        category = iec.catalogue()["categories"].get(target[13:])
        return f"What is {category['title']['en'].lower()}?" if category else None
    if target == "iec:segregation":
        return "How do I segregate my waste?"
    guide = _guide(target)
    return guide["examples"][0] if guide and guide.get("examples") else None


def shown_label(target: str | None, label: str) -> str:
    """A "Did you mean" question in the reply language. `label` (English) is what the button sends."""
    if i18n.get_lang() != "en" and target:
        if target.startswith("iec:item:") and (item := _item(target)):
            return trf("Where do I throw this: {item}?", item=iec._text(item["name"]))
        if target.startswith("iec:category:") and (category := iec.catalogue()["categories"].get(target[13:])):
            return trf("What is this: {category}?", category=iec._text(category["title"]))
    return tr(label)


def _usable(target: str, message: str, guides: dict | None = None) -> bool:
    """A guide that needs something in the question (a blood group, "near me") only then."""
    guide = (guides or {g["id"]: g for g in rag.load_guides()}).get(target)
    if guide is None:
        return True  # a waste answer: always usable
    return rag._condition_met(guide.get("when"), message)


async def answer_target(target: str, message: str, latitude: float | None = None,
                        longitude: float | None = None) -> dict | None:
    """The answer for a target chosen by meaning, a chip or staff, for this message."""
    if target.startswith("faq:"):
        entry = faq.knowledge().get("by_id", {}).get(target[4:])
        return faq.entry_answer(entry) if entry else None
    if target.startswith("iec:item:"):
        item = _item(target)
        return iec.item_answer(item) if item else None
    if target.startswith("iec:category:"):
        key = target[13:]
        return iec.category_answer(key) if key in iec.catalogue()["categories"] else None
    if target == "iec:segregation":
        return iec.segregation_answer()
    guide = _guide(target)
    if guide and _usable(target, message):
        return await _answer_guide(message, guide["api"], guide, latitude, longitude)
    return None


def _keyword_target(answer_guide: str | None) -> str | None:
    """What the keyword answer stands for: flows by the guide that starts them."""
    if not answer_guide:
        return None
    if answer_guide.startswith("flow:grievance"):
        return "register_complaint"
    if answer_guide.startswith("flow:blood_donor"):
        return "blood_donor_register"
    if answer_guide.startswith(("flow:city_idea", "flow:toilet_feedback")):
        return answer_guide.split(":")[1]  # the guide's id is the flow's name
    if answer_guide.startswith("flow:iec_material"):
        return "not_understood"
    return answer_guide


def _out_of_scope() -> dict:
    return with_suggestions({"answer": tr(OUT_OF_SCOPE), "answer_guide": "out_of_scope"}, _first_question_per_topic())


async def _with_ai_check(message: str, result: dict, latitude: float | None, longitude: float | None) -> dict:
    """The stored answer the AI picked for an unclear question (app/ai_check.py), or `result`."""
    picked = await ai_check.choose(message)
    current = _keyword_target(result.get("answer_guide"))
    if picked is None:
        return result
    if picked == ai_check.OFF:
        reply = _out_of_scope()
    elif picked == ai_check.NONE:
        # Ours, but no answer fits: a doubtful answer becomes a question back, the rest stays.
        reply = None if current in embed.UNSURE else await asyncio.to_thread(_ask_related, message)
    elif picked == current:
        return result
    else:
        reply = await answer_target(picked, message, latitude, longitude)
    if not reply:
        return result
    reply["matched_by"] = "ai_check"
    return reply


# A keyword match this close to perfect (every meaning word of the question in one example) is not second-guessed
# by meaning: the meaning model does not know words like "sauchalay" and would offer unrelated answers.
SURE_KEYWORD_SCORE = 1.0


def _keyword_sure(message: str, guide: dict) -> bool:
    """The keyword answer stands: a perfect match, or the guide's own condition is met (a blood group named,
    "near me", "can a diabetic donate"): that is evidence the meaning model cannot weigh."""
    when = guide.get("when")
    if when in ("blood_group", "near_me") and rag._condition_met(when, message):
        return True
    if when == "eligibility" and rag.ELIGIBILITY_SURE.search(message):
        return True
    ranked = rag.understand(message)
    return bool(ranked) and ranked[0][1]["id"] == guide["id"] and ranked[0][0] >= SURE_KEYWORD_SCORE


async def _with_meaning(message: str, result: dict, latitude: float | None, longitude: float | None,
                        section: str | None = None) -> dict:
    """Keyword matching stays in charge; meaning answers where it was unsure, and asks
    back where the two disagree (embed.decide)."""
    keyword = _keyword_target(result.get("answer_guide"))
    if QUESTION_LOOKUP.get(normalize(message)) or learn.known_target(message):
        return result  # a listed or staff-approved question: already exact
    if str(result.get("answer_guide", "")).startswith("iec:"):
        # The message names a catalogue item, bin or category by its own name ("পুরোনো জুতো"):
        # exact, so meaning does not second-guess it ("Did you mean ... batteries?").
        return result
    if keyword not in embed.UNSURE and (keyword is None or target_label(keyword) is None):
        return result  # small talk, the quiz, a flow step: not a matching question
    if keyword == "report_problem" and not faq.QUESTION.search(message):
        return result  # the citizen describes a problem ("ময়লা তোলা হয়নি"): a complaint, nothing to ask back
    guides = {g["id"]: g for g in rag.load_guides()}
    if keyword in guides and _keyword_sure(message, guides[keyword]):
        return result
    ranked = [r for r in await embed.rank_async(message, limit=None) if _usable(r[1], message, guides)]
    if off_topic(message):  # "Tell me about Japan" is worded like "Tell me about Kolkata"
        ranked = [r for r in ranked if r[1] != "city_info"]
    action, picked = embed.decide(keyword, ranked)
    if action == "ask" and off_topic(message):
        return result  # "চাকরি কোথায় পাব" (jobs): said directly, no unrelated questions offered
    if section and action == "ask":
        if keyword in embed.UNSURE and section_of(ranked[0][1]) == section:
            # Close between two sections, and the citizen opened this one: compare within it only.
            action, picked = embed.decide(keyword, [r for r in ranked if section_of(r[1]) == section])
        picked = sorted(picked, key=lambda target: section_of(target) != section)  # this section's choices first
    if action == "answer":
        reply = await answer_target(picked[0], message, latitude, longitude)
        if reply:
            reply["matched_by"] = "meaning"
            return reply
    elif action == "ask":
        options = [(t, target_label(t)) for t in picked]
        options = [(t, label) for t, label in options if label]
        if options:
            shown = [shown_label(target, label) for target, label in options]
            reply = with_suggestions({
                "answer": tr("I'm not sure I understood. Did you mean:") + "\n"
                + "\n".join(f"{i}. {q}" for i, q in enumerate(shown, 1)),
                "answer_guide": "did_you_mean",
                "matched_by": "meaning",
            }, [label for _, label in options], shown)
            return learn.ask(message, reply, [t for t, _ in options])
    return result


async def _answer_guide(
    message: str, api_name: str | None, guide: dict, latitude: float | None, longitude: float | None
) -> dict:
    """The answer for one guide: start its flow, give its direct reply, or call its API."""
    if guide.get("flow"):
        return await _start_flow(guide["flow"], message)
    if guide["id"] == "citizen_details":
        profile = await _profile()
        if profile:
            return _profile_answer(profile)
    if api_name is None:
        # A guide with a direct reply: something the app cannot answer yet. No API is called.
        return {"answer": tr(guide["reply"]), "answer_guide": guide["id"]}

    result: dict = {"api_used": _api_label(api_name)}
    known = QUESTION_LOOKUP.get(normalize(message))
    if known and known.get("note"):
        result["note"] = known["note"]
    location = (latitude, longitude) if latitude is not None and longitude is not None else None

    if not APIS[api_name]["path"]:
        # Placeholder API: nothing to call until the backend team provides it.
        result["answer"] = tr(NOT_AVAILABLE_YET)
        result["answer_guide"] = guide["id"]
        return result
    params = None
    if api_name == "grievance_status":
        # Citizen-specific: needs the logged-in citizen's registered mobile number,
        # never a number typed in the chat.
        profile = await _profile()
        if not profile or not profile.get("mobile"):
            result["answer"] = tr(
                "Complaint status can only be checked for the logged-in citizen. "
                "This page has no citizen login yet, so the status API was not called.")
            return result
        params = {"mobileNo": profile["mobile"]}
    try:
        payload = await call_api(api_name, params)
    except httpx.HTTPStatusError as error:
        result["answer"] = trf("Unable to retrieve the information right now (API returned HTTP {code}).",
                               code=error.response.status_code)
        return result
    except (httpx.RequestError, ValueError):
        result["answer"] = tr("Unable to retrieve the information right now.")
        return result

    rendered = rag.render(api_name, payload, message, location, guide)
    result["answer"] = rendered["answer"]
    result["answer_guide"] = rendered["guide"]
    if rendered.get("note") and "note" not in result:
        result["note"] = rendered["note"]
    if rendered.get("images"):
        result["images"] = rendered["images"]  # city info pictures; an app may ignore them
    if rendered["guide"] == "report_problem":
        if rendered.get("unmatched_problem"):
            # Fits no category: offer a plain registration (the citizen picks the category),
            # never one pre-filled with a problem the app does not handle.
            with_suggestions(result, ["I want to register a complaint"], [tr("Register a complaint")])
        else:
            # Offer to register it right here: the chip sends the problem back as a registration.
            with_suggestions(result, [f"Register a complaint: {message.strip()[:200]}"], [tr("Register this complaint")])
    if rendered["guide"] in ("complaint_types", "cleanliness_issues"):
        # The tip says "tap Register a complaint below": registering is done in the chat.
        with_suggestions(result, ["I want to register a complaint"], [tr("Register a complaint")])
    if api_name == "blood_donors":
        with_suggestions(result, ["I want to register as a blood donor"], [tr("Register as a blood donor")])
    if api_name == "toilets" and flows.toilet_choices(payload):
        # Feedback is the usual next step after seeing the list ("I want to give feedback for this").
        with_suggestions(result, ["I want to give feedback on a toilet"], [tr("Give feedback on a toilet")])
    return result


# ---------- follow-up questions about the last item ----------

UNCLEAR = {"out_of_scope", "not_understood", "did_you_mean", "faq:did_you_mean"}
# Words that point back at the last thing: "it", "that one", "and…", "what if…"; and in Bengali and Hindi.
FOLLOW_UP = re.compile(r"\b(it|its|it's|one|ones|that|this|those|these|them|they|same|and|also|if|what if|what about|then|"
                       r"ye|yeh|woh|wo|isko|usko|aur|agar|eta|ota|seta|ar|jodi|hole)\b"
                       r"|এটা|ওটা|সেটা|এটি|ওটি|সেটি|এগুলো|ওগুলো|আর|যদি|হলে|তাহলে|"
                       r"यह|ये|वह|वो|इसे|उसे|इसको|उसको|और|अगर|तो", re.IGNORECASE)
POINTER = re.compile(r"\b(it|one|that|this|them|ye|yeh|woh|wo|isko|usko|eta|ota|seta)\b"
                     r"|এটা|ওটা|সেটা|এটি|ওটি|সেটি|यह|ये|वह|वो|इसे|उसे|इसको|उसको", re.IGNORECASE)
MAX_FOLLOW_UP_WORDS = 10
# "and", "what about", "আর", "और" at the start: "আর ভাঙা কাচ হলে?" is "ভাঙা কাচ হলে?".
LEADING_CUE = re.compile(r"^\W*(?:and|also|what about|how about|then|aur|ar|tahole|আর|তাহলে|এবং|और|तो|फिर)(?:\s+|$)",
                         re.IGNORECASE)


def _short_name(item: dict) -> str:
    """The item's first everyday name in the reply language: "glass bottle", not "Empty glass bottle"."""
    lang = i18n.get_lang()
    script = {"bn": i18n.BENGALI, "hi": i18n.DEVANAGARI}.get(lang)
    names = [a for a in item.get("aliases", []) if (script.search(a) if script else re.fullmatch(r"[a-z0-9 ]+", a))]
    return names[0] if names else iec._text(item["name"])


async def _follow_up(message: str, context: str, result: dict, latitude: float | None, longitude: float | None,
                     section: str | None) -> tuple[dict, str]:
    """ "what about glass?" names a new thing and is answered as usual. "and a broken one?", "can I recycle it?",
    "আর ভাঙা কাচ হলে?" are asked again: without the leading "and", then with the last item's name in place of
    "it"/"one" (or after the message). Returns the reply and the message as understood, for the later steps.

    The reply changes only when the message alone was not understood, or when it points back ("it", "এটা",
    "इसे") without naming a thing of its own; and only to a reply that was understood."""
    item = next((i for i in iec.catalogue()["items"] if i["id"] == context), None)
    if item is None or len(rag.WORD_RE.findall(message.lower())) > MAX_FOLLOW_UP_WORDS or not FOLLOW_UP.search(message):
        return result, message
    unclear = _unclear(result)
    points_back = bool(POINTER.search(message)) and iec.find_item(message, allow_report=True) is None
    if not unclear and not points_back:
        return result, message
    name = _short_name(item)
    stripped = LEADING_CUE.sub("", message).strip()
    tries = [stripped] if stripped and stripped != message and not points_back else []
    tries.append(POINTER.sub(name, message, count=1) if POINTER.search(message) else f"{message.rstrip(' ?।')} {name}")
    for asked in tries:
        again = await _process_chat(asked, latitude, longitude, None, None, section)
        if not _unclear(again):
            return {**again, "follow_up_of": context}, asked
    return result, tries[-1] if points_back else message


def _unclear(reply: dict) -> bool:
    guide = str(reply.get("answer_guide", ""))
    return guide in UNCLEAR or guide.startswith("flow:iec_material")
