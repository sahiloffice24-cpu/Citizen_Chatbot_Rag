"""Registration conversations: register a complaint, register as a blood donor.

A registration takes several messages ("which issue?", "any landmark?", "submit?").
The server keeps no memory between messages, so the conversation so far travels in a
signed `state` token: every reply carries one, and the app sends it back with the next
message. The signature stops anyone from editing it (for example, the issue), and it
expires after STATE_TTL_SECONDS. Any server behind the load balancer can continue the
conversation, as long as all servers share CHAT_STATE_SECRET.

Safety rules:
- Nothing is submitted until the citizen taps Submit / Register on a summary.
- "cancel" ends the conversation at any step.
- The citizen's identity (name, mobile, house ID...) comes from their login profile,
  never from what is typed in the chat.
- A conversation submits at most once, even if Submit is sent twice.
- Live submission is off unless ALLOW_LIVE_SUBMIT=true: a real submit files a real
  complaint with the municipality.

Each reply may include `input`, telling the app what to show. Buttons have a `value`
(sent back when tapped, always the English option) and, in `labels`, the text to show in
the citizen's language:
  {"type": "choice", "options": [...]}           tappable buttons
  {"type": "text", "placeholder": ..., "options"} free text, with optional buttons ("Skip")
  {"type": "date", "options": [...]}              a date picker, with optional buttons
  {"type": "confirm", "options": [...], "photo_option": "..."}  the final summary;
        tapping photo_option opens the camera and sends the photo with that message.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta
from typing import Any

from . import rag, test_data
from .i18n import localize_record, tr, trf

STATE_TTL_SECONDS = 15 * 60
# Production: set CHAT_STATE_SECRET (the same on every server). Without it a random
# secret is made per process, so a conversation only survives on the process that began it.
_SECRET = os.getenv("CHAT_STATE_SECRET", "").encode() or secrets.token_bytes(32)

# Blood donor eligibility. Common Indian guidance; CONFIRM with the health department
# before going live, then change these numbers only.
DONOR_MIN_AGE = 18
DONOR_MAX_AGE = 65
DONOR_MIN_DAYS_SINCE_LAST = 90

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
# Clear cancel words: they cancel at every step.
CANCEL_WORDS = {"cancel", "abort", "বাতিল", "रद्द"}
# Words that also mean cancel when the citizen is choosing from buttons, but that can be
# ordinary text in a description or landmark ("band stand", "stop near school", "na").
SOFT_CANCEL_WORDS = {"stop", "exit", "quit", "nahi", "na", "band", "থামো", "बंद"}
# Steps where the citizen types their own text.
FREE_TEXT_STEPS = {"description", "landmark", "age", "last_date"}
# "No landmark" typed instead of tapping Skip.
NO_LANDMARK = {"na", "no", "none", "nothing", "nahi", "nil", "-", "না", "নেই", "नहीं", "कोई नहीं"}
WORD = re.compile(r"[a-z\u0900-\u097F\u0980-\u09FF]+")
START_PREFIX = re.compile(r"^\s*register (a |this )?complaint\s*[:\-]\s*", re.IGNORECASE)

SUBMIT_PHOTO = "Submit with photo"
SUBMIT_PLAIN = "Submit without photo"
REGISTER = "Register"
CANCEL = "Cancel"
SKIP = "Skip"
NEVER = "Never donated"

# A conversation submits once: flow id -> the reply it got (kept for STATE_TTL_SECONDS).
_submitted: dict[str, tuple[float, dict]] = {}


# ---------- signed state ----------

def sign(state: dict) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(state, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{signature}"


def read_state(token: str | None) -> dict | None:
    """The conversation state, or None if missing, edited or expired."""
    if not token or "." not in token or len(token) > 4000:
        return None
    payload, signature = token.rsplit(".", 1)
    expected = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        state = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except ValueError:
        return None
    if not isinstance(state, dict) or state.get("exp", 0) < time.time():
        return None
    return state


def _reply(answer: str, state: dict | None = None, input_spec: dict | None = None, **extra) -> dict:
    out: dict[str, Any] = {"answer": answer, **extra}
    if state is not None:
        state["exp"] = int(time.time()) + STATE_TTL_SECONDS
        out["state"] = sign(state)
        out["answer_guide"] = f"flow:{state['flow']}:{state['step']}"
    if input_spec:
        labels = input_spec.pop("display", None) or {}
        input_spec["labels"] = [labels.get(o) or tr(o) for o in input_spec.get("options", [])]
        out["input"] = input_spec
    return out


def _cancelled() -> dict:
    return {"answer": tr("Okay, cancelled. Nothing was submitted."), "answer_guide": "flow:cancelled"}


def _is_cancel(message: str, step: str | None = None) -> bool:
    """At a free-text step only a clear cancel word counts, so a landmark such as
    "band stand" is kept as text instead of cancelling the whole registration."""
    words = WORD.findall(message.lower())
    allowed = CANCEL_WORDS if step in FREE_TEXT_STEPS else CANCEL_WORDS | SOFT_CANCEL_WORDS
    return bool(words) and words[0] in allowed and len(words) <= 3


def _pick(message: str, options: list[str]) -> str | None:
    """Which button the citizen chose: tapped (exact text), its number, or a close match."""
    text = message.strip().lower()
    for option in options:
        if text in (option.lower(), str(tr(option)).lower()):  # tapped, or typed in the citizen's language
            return option
    if text.isdigit() and 1 <= int(text) <= len(options):
        return options[int(text) - 1]
    matches = [o for o in options if text and (text in o.lower() or o.lower() in text)]
    return matches[0] if len(matches) == 1 else None


def _pick_exact(message: str, options: list[str]) -> str | None:
    """For the final Submit / Register step: only the button itself (tapped, or its exact
    text in the citizen's language) or its number. No partial matches, so a reply such as
    "I do not want to register" can never count as Register."""
    text = " ".join(message.strip().lower().split())
    for option in options:
        if text in (option.lower(), str(tr(option)).strip().lower()):
            return option
    if text.isdigit() and 1 <= int(text) <= len(options):
        return options[int(text) - 1]
    return None


def needs_login() -> dict:
    return {
        "answer": tr("This needs you to be logged in, so your name, mobile number and address "
                     "can be filled in safely. Login is not connected to this chat yet, so nothing was submitted. "
                     "You can do this in the Citizen App instead."),
        "answer_guide": "flow:needs_login",
    }


def live_submit_allowed() -> bool:
    return os.getenv("ALLOW_LIVE_SUBMIT", "false").strip().lower() in {"1", "true", "yes"}


def already_submitted(state: dict) -> dict | None:
    now = time.time()
    for key in [k for k, (t, _) in _submitted.items() if t < now - STATE_TTL_SECONDS]:
        _submitted.pop(key, None)
    hit = _submitted.get(state["id"])
    return dict(hit[1]) if hit else None


def remember_submitted(state: dict, reply: dict) -> dict:
    _submitted[state["id"]] = (time.time(), reply)
    return reply


# ---------- complaint ----------

def grievance_categories(types_payload: Any) -> list[dict]:
    """Categories that can be offered: a name and at least one named issue (odd API entries are skipped)."""
    records = types_payload.get("grievanceTypeList", []) if isinstance(types_payload, dict) else []
    out = []
    for r in records if isinstance(records, list) else []:
        if not isinstance(r, dict) or not r.get("categoryNameEn"):
            continue
        issues = [i for i in rag.issue_list(r) if i.get("issueNameEn")]
        if issues:
            out.append({**r, "issues": issues})
    return out


def _find_category(categories: list[dict], category_id: Any) -> dict | None:
    return next((c for c in categories if c.get("categoryId") == category_id), None)


def start_grievance(message: str, types_payload: Any) -> dict:
    categories = grievance_categories(types_payload)
    if not categories:
        return {"answer": tr("Complaint types could not be loaded right now, so a complaint cannot be registered. "
                             "Please try again later."), "answer_guide": "flow:grievance:unavailable"}
    problem = START_PREFIX.sub("", message).strip()
    issue, category = rag.find_issue(categories, problem)
    state = {"flow": "grievance", "id": secrets.token_hex(8), "step": "category"}
    # The citizen's own words describe the problem, unless they only said "register a complaint".
    if issue is not None or category is not None:
        state["desc"] = problem[:500]
    if category is not None:
        state["cat"] = category.get("categoryId")
    if issue is not None:
        state["issue"], state["issue_name"] = issue.get("issueId"), issue.get("issueNameEn")
    return next_grievance_step(state, categories)


def _pick_shown(text: str, records: list[dict], field: str) -> str | None:
    """The English name of the record whose name in the reply language was typed ("নিকাশি" -> Drainage)."""
    typed = text.strip().lower()
    for record in records:
        if typed and typed == str(localize_record(record).get(field, "")).strip().lower():
            return record.get(field)
    return None


def _shown_issue_name(category: dict | None, issue_id: Any, fallback: str) -> str:
    """The issue's name in the reply language (the API's Bengali name, when there is one)."""
    for issue in (category or {}).get("issues", []):
        if issue.get("issueId") == issue_id:
            return localize_record(issue).get("issueNameEn") or fallback
    return fallback


def next_grievance_step(state: dict, categories: list[dict], prefix: str = "") -> dict:
    prefix = tr(prefix.strip()) + "\n" if prefix.strip() else ""
    category = _find_category(categories, state.get("cat"))
    if category is None:
        state["step"] = "category"
        names = [c["categoryNameEn"] for c in categories]
        shown = {c["categoryNameEn"]: localize_record(c)["categoryNameEn"] for c in categories}
        return _reply(prefix + tr("Let's register your complaint. Which kind of problem is it?"), state,
                      {"type": "choice", "options": names + [CANCEL], "display": shown})
    shown_category = localize_record(category)["categoryNameEn"]
    if not state.get("issue"):
        state["step"] = "issue"
        names = [i["issueNameEn"] for i in category["issues"]]
        shown = {i["issueNameEn"]: localize_record(i)["issueNameEn"] for i in category["issues"]}
        return _reply(prefix + trf("{category}: which of these fits best?", category=shown_category), state,
                      {"type": "choice", "options": names + ["Other category", CANCEL], "display": shown})
    issue_name = _shown_issue_name(category, state.get("issue"), state["issue_name"])
    if not state.get("desc"):
        state["step"] = "description"
        return _reply(prefix + trf("Issue: {issue}.", issue=issue_name) + "\n"
                      + tr("Please describe the problem in a few words."), state,
                      {"type": "text", "placeholder": tr("e.g. garbage lying for 3 days"), "options": [CANCEL]})
    if "landmark" not in state:
        state["step"] = "landmark"
        return _reply(prefix + trf("Issue: {issue}.", issue=issue_name) + "\n"
                      + tr("Is there a landmark near the problem? (for example: near the temple)"), state,
                      {"type": "text", "placeholder": tr("Landmark"), "options": [SKIP, CANCEL]})
    state["step"] = "confirm"
    summary = "\n".join([
        tr("Please check your complaint:"),
        trf("Issue: {issue} ({category})", issue=issue_name, category=shown_category),
        trf("Description: {description}", description=state["desc"]),
        trf("Landmark: {landmark}", landmark=state["landmark"] or tr("none")),
        tr("Your name, mobile number and address are taken from your profile."),
        "",
        tr("Add a photo of the problem, or submit without one."),
    ])
    return _reply(prefix + summary, state, {"type": "confirm", "options": [SUBMIT_PHOTO, SUBMIT_PLAIN, CANCEL],
                                            "photo_option": SUBMIT_PHOTO})


def continue_grievance(message: str, state: dict, types_payload: Any) -> tuple[str, dict] | dict:
    """Returns a reply, or ("submit", state) when the citizen confirmed."""
    step = state.get("step")
    if _is_cancel(message, step):
        return _cancelled()
    categories = grievance_categories(types_payload)
    text = message.strip()

    if step == "category":
        chosen = _pick(text, [c["categoryNameEn"] for c in categories]) or _pick_shown(text, categories, "categoryNameEn")
        if chosen:
            state["cat"] = next(c["categoryId"] for c in categories if c["categoryNameEn"] == chosen)
            return next_grievance_step(state, categories)
        issue, category = rag.find_issue(categories, text)  # they described the problem instead
        if category is not None:
            state["cat"], state["desc"] = category.get("categoryId"), text[:500]
            if issue is not None:
                state["issue"], state["issue_name"] = issue.get("issueId"), issue.get("issueNameEn")
            return next_grievance_step(state, categories)
        return next_grievance_step(state, categories, "Please choose one of the options.\n")

    if step == "issue":
        category = _find_category(categories, state.get("cat"))
        if text.lower() == "other category" or category is None:
            state.pop("cat", None)
            return next_grievance_step(state, categories)
        chosen = _pick(text, [i["issueNameEn"] for i in category["issues"]]) or _pick_shown(text, category["issues"], "issueNameEn")
        if not chosen:
            issue, _ = rag.find_issue([category], text)
            chosen = issue["issueNameEn"] if issue else None
        if chosen:
            issue = next(i for i in category["issues"] if i["issueNameEn"] == chosen)
            state["issue"], state["issue_name"] = issue.get("issueId"), chosen
            return next_grievance_step(state, categories)
        return next_grievance_step(state, categories, "Please choose one of the options.\n")

    if step == "description":
        if len(text) < 3 or text.lower() == SKIP.lower():
            return next_grievance_step(state, categories, "Please write a few words.\n")
        state["desc"] = text[:500]
        return next_grievance_step(state, categories)

    if step == "landmark":
        typed = " ".join(text.lower().split())
        skipped = typed in (SKIP.lower(), str(tr(SKIP)).strip().lower()) or typed in NO_LANDMARK
        state["landmark"] = "" if skipped else text[:100]
        return next_grievance_step(state, categories)

    if step == "confirm":
        chosen = _pick_exact(text, [SUBMIT_PHOTO, SUBMIT_PLAIN])
        if chosen:
            state["with_photo"] = chosen == SUBMIT_PHOTO
            return "submit", state
        return next_grievance_step(state, categories, "Please tap Submit or Cancel.\n")

    return _cancelled()


def grievance_form(state: dict, profile: dict) -> dict:
    """The submit form, in the API document's field names (section 4.2)."""
    parts = str(profile.get("name", "")).split()
    first, last = (parts[0], parts[-1]) if len(parts) > 1 else ((parts or [""])[0], "")
    middle = " ".join(parts[1:-1]) if len(parts) > 2 else ""
    return {
        "AppId": 1, "DistrictId": profile.get("districtId", ""),
        "FirstName": first, "MiddleName": middle, "LastName": last,
        "MobileNo": profile.get("mobile", ""), "ComplaintTypeId": state["issue"],
        "Description": state["desc"], "Address": profile.get("address", ""),
        "Pincode": profile.get("pincode", ""), "HouseId": profile.get("houseId", ""),
        "Landmark": state.get("landmark", ""), "Salutation": "",
        "ZoneId": profile.get("zoneId", ""), "EmailId": profile.get("email", ""),
        "WardId": profile.get("wardId", ""), "WardName": profile.get("wardName", ""),
        "ZoneName": profile.get("zoneName", ""),
    }


def grievance_done(response: dict, with_photo: bool) -> str:
    data = response.get("data") or {}
    number = data.get("complaintNo") or data.get("complaintId") or "(number not returned)"
    due = data.get("dueDate")
    try:
        due_text = datetime.fromisoformat(str(due)).strftime("%d %b %Y, %I:%M %p") if due else None
    except ValueError:
        due_text = str(due)
    lines = [trf("Your complaint is registered. Complaint number: {number}", number=number)]
    if due_text:
        lines.append(trf("Expected to be resolved by {due}.", due=due_text))
    if with_photo:
        lines.append(tr("Your photo was attached."))
    lines.append(tr('Ask "What is my complaint status?" to follow it up.'))
    return "\n".join(lines)


# ---------- blood donor ----------

def _parse_date(text: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _age(dob: str | None) -> int | None:
    born = _parse_date(dob or "")
    if not born:
        return None
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def start_blood_donor(message: str, profile: dict) -> dict:
    state = {"flow": "blood_donor", "id": secrets.token_hex(8), "step": "group"}
    group = rag.blood_group(message)
    if group:
        state["group"] = group
    age = _age(profile.get("dob"))
    if age is not None:
        state["age"] = age
    return _next_blood_step(state, profile)


def _next_blood_step(state: dict, profile: dict, prefix: str = "") -> dict:
    prefix = tr(prefix.strip()) + "\n" if prefix.strip() else ""
    if "age" not in state:
        state["step"] = "age"
        return _reply(prefix + tr("Let's register you as a blood donor. How old are you?"), state,
                      {"type": "text", "placeholder": tr("Age in years"), "options": [CANCEL]})
    if not DONOR_MIN_AGE <= state["age"] <= DONOR_MAX_AGE:
        return {"answer": trf("Blood donors need to be {min_age} to {max_age} years old, so you cannot register "
                              "right now. Nothing was submitted.", min_age=DONOR_MIN_AGE, max_age=DONOR_MAX_AGE),
                "answer_guide": "flow:blood_donor:not_eligible"}
    if not state.get("group"):
        state["step"] = "group"
        return _reply(prefix + tr("Let's register you as a blood donor. What is your blood group?"), state,
                      {"type": "choice", "options": BLOOD_GROUPS + [CANCEL]})
    if "last" not in state:
        state["step"] = "last_date"
        return _reply(prefix + tr("When did you last donate blood?"), state,
                      {"type": "date", "options": [NEVER, CANCEL]})
    if state["last"]:
        days = (date.today() - date.fromisoformat(state["last"])).days
        if days < DONOR_MIN_DAYS_SINCE_LAST:
            return {"answer": trf("You donated {days} days ago. Donors need a gap of at least {gap} days, so please "
                                  "register again in {wait} days. Nothing was submitted.", days=days,
                                  gap=DONOR_MIN_DAYS_SINCE_LAST, wait=DONOR_MIN_DAYS_SINCE_LAST - days),
                    "answer_guide": "flow:blood_donor:not_eligible"}
    state["step"] = "confirm"
    gender = {"M": "Male", "F": "Female"}.get(str(profile.get("gender", "")).upper(), profile.get("gender") or "not set")
    summary = "\n".join([
        tr("Please check your blood donor registration:"),
        trf("Name: {name}", name=profile.get("name", "")),
        trf("Age: {age}", age=state["age"]),
        trf("Gender: {gender}", gender=tr(gender)),
        trf("Blood group: {group}", group=state["group"]),
        trf("Last donated: {last}", last=state["last"] or tr("never")),
        tr("Your mobile number and address are taken from your profile."),
    ])
    return _reply(prefix + summary, state, {"type": "confirm", "options": [REGISTER, CANCEL]})


def continue_blood_donor(message: str, state: dict, profile: dict) -> tuple[str, dict] | dict:
    step = state.get("step")
    if _is_cancel(message, step):
        return _cancelled()
    text = message.strip()

    if step == "age":
        if text.isdigit() and 1 <= int(text) <= 120:
            state["age"] = int(text)
            return _next_blood_step(state, profile)
        return _next_blood_step(state, profile, "Please type your age as a number.\n")

    if step == "group":
        group = rag.blood_group(text) or _pick(text, BLOOD_GROUPS)
        if group in BLOOD_GROUPS:
            state["group"] = group
            return _next_blood_step(state, profile)
        return _next_blood_step(state, profile, "Please choose your blood group.\n")

    if step == "last_date":
        if re.search(r"\b(never|no|not yet|first time)\b", text.lower()) or text.lower() == str(tr(NEVER)).lower() \
                or any(w in text for w in ("কখনও না", "কখনো না", "কখনও দিইনি", "कभी नहीं", "पहली बार")):
            state["last"] = None
            return _next_blood_step(state, profile)
        when = _parse_date(text)
        if when and date(1950, 1, 1) <= when <= date.today():
            state["last"] = when.isoformat()
            return _next_blood_step(state, profile)
        return _next_blood_step(state, profile, "Please pick a date that is not in the future, or tap Never donated.\n")

    if step == "confirm":
        if _pick_exact(text, [REGISTER]):
            return "submit", state
        return _next_blood_step(state, profile, "Please tap Register or Cancel.\n")

    return _cancelled()


def blood_donor_body(state: dict, profile: dict) -> dict:
    """The registration body, in the API document's field names (section 6.1)."""
    gender = {"M": "Male", "F": "Female"}.get(str(profile.get("gender", "")).upper(), profile.get("gender", ""))
    return {
        "BD_Address": profile.get("address", ""), "BD_Age": state["age"], "BD_BGType": state["group"],
        "BD_Email_Id": profile.get("email", ""), "BD_Gender": gender,
        # The document does not say what to send for "never donated"; empty for now.
        "BD_LastBD_Date": state["last"] or "", "BD_Mobile_No": profile.get("mobile", ""),
        "BD_Name": profile.get("name", ""), "walletId": profile.get("walletId", ""),
    }


def blood_donor_done(state: dict) -> str:
    return (trf("You are registered as a blood donor (blood group {group}). Thank you!", group=state["group"]) + "\n"
            + tr('You can see registered donors by asking "Show registered blood donors".'))


# ---------- My City - My Idea ----------
# The categories the team gave (2026-12-08). "Citizen Feedback" is spelt as in the API
# document's example (section 5); the document does not list the other two, so confirm
# their exact texts with the backend team.
IDEA_CATEGORIES = ["Citizen Feedback", "Service related improvement", "New innovation idea"]
SUBMIT = "Submit"
IDEA_MAX_CHARS = 1000


def start_city_idea(message: str) -> dict:
    state = {"flow": "city_idea", "id": secrets.token_hex(8), "step": "category"}
    return _next_idea_step(state)


def _next_idea_step(state: dict, prefix: str = "") -> dict:
    prefix = tr(prefix.strip()) + "\n" if prefix.strip() else ""
    if not state.get("category"):
        state["step"] = "category"
        return _reply(prefix + tr("Let's share your idea for the city. What is it about?"), state,
                      {"type": "choice", "options": IDEA_CATEGORIES + [CANCEL]})
    if not state.get("remark"):
        state["step"] = "description"
        return _reply(prefix + tr("Please describe your idea or feedback."), state,
                      {"type": "text", "placeholder": tr("Your idea"), "options": [CANCEL]})
    state["step"] = "confirm"
    summary = "\n".join([
        tr("Please check your idea:"),
        trf("Category: {category}", category=tr(state["category"])),
        trf("Description: {remark}", remark=state["remark"]),
        tr("Your name, mobile number and address are taken from your profile."),
    ])
    return _reply(prefix + summary, state, {"type": "confirm", "options": [SUBMIT, CANCEL]})


def continue_city_idea(message: str, state: dict) -> tuple[str, dict] | dict:
    step = state.get("step")
    if _is_cancel(message, "description" if step == "description" else step):
        return _cancelled()
    text = message.strip()
    if step == "category":
        chosen = _pick(text, IDEA_CATEGORIES)
        if chosen:
            state["category"] = chosen
            return _next_idea_step(state)
        return _next_idea_step(state, "Please choose what your idea is about.\n")
    if step == "description":
        # Any real text is accepted ("good" is valid feedback); only an empty answer or
        # one character, or no letters at all, is asked again.
        if len(text) >= 2 and any(c.isalpha() for c in text):
            state["remark"] = text[:IDEA_MAX_CHARS]
            return _next_idea_step(state)
        return _reply(tr("That was too short. Please write your idea or feedback in words."), state,
                      {"type": "text", "placeholder": tr("Your idea"), "options": [CANCEL]})
    if step == "confirm":
        if _pick_exact(text, [SUBMIT]):
            return "submit", state
        return _next_idea_step(state, "Please tap Submit or Cancel.\n")
    return _cancelled()


def city_idea_body(state: dict, profile: dict) -> dict:
    """The JSON body for POST /api/SmartCitizen/MyCityMyIdea."""
    return {
        "Address": profile.get("address", ""), "Category": state["category"],
        "EmailId": profile.get("email", ""), "MobileNo": profile.get("mobile", ""),
        "Name": profile.get("name", ""), "Remark": state["remark"],
    }


def city_idea_done(state: dict) -> str:
    return tr("Thank you! Your idea has been submitted to the city.")


# ---------- toilet feedback ----------
TOILET_RATINGS = ["Good", "Average", "Poor"]
MAX_TOILET_BUTTONS = 10


def toilet_choices(toilets_payload: Any) -> list[list]:
    """[toiletId, label] for each toilet in the toilet list API's answer (toiletLocDetails)."""
    records = toilets_payload.get("toiletLocDetails") if isinstance(toilets_payload, dict) else None
    out, seen = [], set()
    for t in records or []:
        if not isinstance(t, dict) or t.get("toiletId") in (None, "") or test_data.is_test("toilets", t):
            continue
        name = str(t.get("toiletName") or "").strip() or trf("Toilet {id}", id=t["toiletId"])
        label = name if name not in seen else f"{name} – {str(t.get('toiletAddress') or '').strip()}"[:80]
        seen.add(name)
        out.append([t["toiletId"], label])
    return out


def start_toilet_feedback(message: str, toilets_payload: Any) -> dict:
    choices = toilet_choices(toilets_payload)
    if not choices:
        return {"answer": tr("No public toilets are listed right now, so feedback cannot be given here."),
                "answer_guide": "flow:toilet_feedback:no_toilets"}
    state = {"flow": "toilet_feedback", "id": secrets.token_hex(8), "step": "toilet",
             "toilets": choices[:MAX_TOILET_BUTTONS]}
    named = _pick_shown(message, [{"label": l} for _, l in choices], "label") if len(message) > 3 else None
    if named:
        state["toilet"] = next([i, l] for i, l in choices if l == named)
    return _next_toilet_step(state)


def _next_toilet_step(state: dict, prefix: str = "") -> dict:
    prefix = tr(prefix.strip()) + "\n" if prefix.strip() else ""
    if not state.get("toilet"):
        state["step"] = "toilet"
        return _reply(prefix + tr("Which public toilet is your feedback about?"), state,
                      {"type": "choice", "options": [l for _, l in state["toilets"]] + [CANCEL],
                       "display": {l: l for _, l in state["toilets"]}})
    if not state.get("rating"):
        state["step"] = "rating"
        return _reply(prefix + trf("How was {toilet}?", toilet=state["toilet"][1]), state,
                      {"type": "choice", "options": TOILET_RATINGS + [CANCEL]})
    state["step"] = "confirm"
    summary = "\n".join([
        tr("Please check your toilet feedback:"),
        trf("Toilet: {toilet}", toilet=state["toilet"][1]),
        trf("Rating: {rating}", rating=tr(state["rating"])),
    ])
    return _reply(prefix + summary, state, {"type": "confirm", "options": [SUBMIT, CANCEL]})


def continue_toilet_feedback(message: str, state: dict) -> tuple[str, dict] | dict:
    step = state.get("step")
    if _is_cancel(message, step):
        return _cancelled()
    text = message.strip()
    if step == "toilet":
        labels = [l for _, l in state["toilets"]]
        chosen = _pick(text, labels)
        if chosen:
            state["toilet"] = next([i, l] for i, l in state["toilets"] if l == chosen)
            return _next_toilet_step(state)
        return _next_toilet_step(state, "Please choose a toilet from the list.\n")
    if step == "rating":
        chosen = _pick_exact(text, TOILET_RATINGS)
        if chosen:
            state["rating"] = chosen
            return _next_toilet_step(state)
        return _next_toilet_step(state, "Please tap Good, Average or Poor.\n")
    if step == "confirm":
        if _pick_exact(text, [SUBMIT]):
            return "submit", state
        return _next_toilet_step(state, "Please tap Submit or Cancel.\n")
    return _cancelled()


def toilet_feedback_body(state: dict, profile: dict) -> dict:
    """The JSON body for POST /api/SmartCitizen/ToiletFeedback."""
    return {"Feedback": state["rating"], "ToiletId": state["toilet"][0], "WalletId": profile.get("walletId", "")}


def toilet_feedback_done(state: dict) -> str:
    return trf("Thank you! Your feedback ({rating}) for {toilet} has been submitted.",
               rating=tr(state["rating"]), toilet=state["toilet"][1])
