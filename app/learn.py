"""Learning new wordings by asking back.

When the chatbot is not sure what a question means, it asks the citizen to choose
("Did you mean: ...", plus "None of these"). The choice is remembered for that
wording in a log (logs/learning.jsonl). Staff review the log with
`python -m tools.review_learning`; an approved wording is stored in
data/learned/approved_wordings.json and from then on is answered as the question the
citizens chose.

The chatbot learns only new WORDINGS for answers it already has. It never learns new
answers: "None of these" questions are logged so staff can add approved content.
Nothing is learned without staff approval, so many people choosing a wrong option
cannot change the chatbot.
"""
import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path

from . import flows
from .i18n import get_lang, tr
from .questions import normalize

ROOT = Path(__file__).resolve().parent.parent
APPROVED_PATH = ROOT / "data" / "learned" / "approved_wordings.json"
FLOW = "clarify"
NONE_OF_THESE = "None of these"
MAX_SAVED = 200  # characters of the citizen's question kept


def log_path() -> str:
    """LEARN_LOG_PATH; empty = logging off."""
    return os.getenv("LEARN_LOG_PATH", str(ROOT / "logs" / "learning.jsonl")).strip()


def _mask(text: str) -> str:
    # Phone, Aadhaar and account numbers are never kept.
    return re.sub(r"\d{4,}", "#", text.strip())[:MAX_SAVED]


def _log(event: dict) -> None:
    path = log_path()
    if not path:
        return
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "lang": get_lang(), **event}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # logging must never break an answer


# ---------- asking back ----------

def ask(message: str, reply: dict, targets: list[str] | None = None) -> dict:
    """Turn an unsure reply with suggestions into a question back: the same chips plus
    "None of these", and a state that remembers what was asked. `targets`, when given,
    are the answers the chips stand for (answer_guide values), in the same order."""
    options = list(reply.get("suggestions") or [])
    if not options:
        return reply
    labels = list(reply.get("suggestion_labels") or [tr(o) for o in options])
    asked = _mask(message)
    _log({"event": "asked", "asked": asked, "options": options, "guide": reply.get("answer_guide")})
    state = {"flow": FLOW, "step": "choose", "asked": asked, "options": options,
             "exp": int(time.time()) + flows.STATE_TTL_SECONDS}
    if targets:
        state["targets"] = targets
    reply["state"] = flows.sign(state)
    reply["suggestions"] = options + [NONE_OF_THESE]
    reply["suggestion_labels"] = labels + [tr(NONE_OF_THESE)]
    return reply


def _chosen(message: str, options: list[str]) -> str | None:
    """Only a tapped chip (or its number, or its exact text) counts as a choice."""
    text = normalize(message)
    for option in options:
        if text in (normalize(option), normalize(str(tr(option)))):
            return option
    if text.isdigit() and 1 <= int(text) <= len(options):
        return options[int(text) - 1]
    return None


def continue_choice(message: str, state: dict) -> tuple[str | None, dict | None, str | None]:
    """After a question back. Returns (message to answer, direct reply, target):
    a chosen option is answered as usual, or by its target (then with the citizen's own
    question, so details such as the problem named are kept); "None of these" gets a
    thank-you; anything else is a new question and is answered as usual."""
    options = state.get("options") or []
    asked = state.get("asked", "")
    if _chosen(message, [NONE_OF_THESE]):
        _log({"event": "none", "asked": asked, "options": options})
        return None, with_topics({
            "answer": tr("Thank you. I have noted your question so the team can add an answer for it. "
                         "Meanwhile, you can ask in other words or choose a topic:"),
            "answer_guide": f"flow:{FLOW}:none",
        }), None
    choice = _chosen(message, options)
    if choice:
        targets = state.get("targets") or []
        target = targets[options.index(choice)] if len(targets) == len(options) else None
        _log({"event": "chose", "asked": asked, "chose": choice, **({"target": target} if target else {})})
        return (asked or choice, None, target) if target else (choice, None, None)
    return message, None, None


def with_topics(reply: dict) -> dict:
    from .chat import _first_question_per_topic, with_suggestions  # late import: chat imports this module
    return with_suggestions(reply, _first_question_per_topic())


# ---------- approved wordings ----------

@lru_cache(maxsize=2)
def _approved(mtime: float) -> dict[str, dict]:
    if not mtime:
        return {}
    data = json.loads(APPROVED_PATH.read_text(encoding="utf-8"))
    return {normalize(w["wording"]): w for w in data.get("wordings", [])}


def approved() -> dict[str, dict]:
    return _approved(APPROVED_PATH.stat().st_mtime if APPROVED_PATH.exists() else 0.0)


def known_wording(message: str) -> str:
    """The question staff approved for this wording, or the message itself."""
    found = approved().get(normalize(message))
    return found["same_as"] if found else message


def known_target(message: str) -> str | None:
    """The answer (answer_guide value) staff approved for this wording, if it was stored."""
    found = approved().get(normalize(message))
    return found.get("target") if found else None
