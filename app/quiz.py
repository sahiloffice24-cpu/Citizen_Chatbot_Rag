"""Waste-sorting quiz (IEC): show an item, the citizen picks its bin, score at the end.

    Citizen: "play waste quiz"
    Bot:     Question 1 of 10: 🍌 Banana peel      [🟢 Green] [🔵 Blue] [🔴 Red] [🟡 Yellow] [Stop quiz]
    Citizen: taps Green
    Bot:     ✅ Correct! ... why ...  Question 2 of 10: ...
    ...
    Bot:     🎉 Quiz finished! Your score: 8 / 10

The items and bins live in data/iec/waste_items.json (names and reasons in en, bn, hi);
each item's bin comes from its category in data/iec/waste_categories.json. The department
can add or correct items, or change a category's bin, without a code change. That file is SAMPLE
content until the department approves it; every quiz reply says so (`sample_content`).

The quiz uses the same signed `state` as the registrations (app/flows.py), so the
server keeps no memory and the score cannot be edited by the app or the citizen. It is
kept apart from the question matcher: it starts only on quiz words, and it never
changes how other questions are answered.
"""
import base64
import json
import random
import re
from functools import lru_cache
from pathlib import Path

from . import flows
from .i18n import get_lang, tr, trf

FLOW = "quiz"
IEC_DIR = Path(__file__).resolve().parent.parent / "data" / "iec"
ITEMS_PATH = IEC_DIR / "waste_items.json"
CATEGORIES_PATH = IEC_DIR / "waste_categories.json"
QUIZ_LENGTH = 10
START_MESSAGE = "Play waste quiz"   # what "Play again" sends
STOP = "Stop quiz"

WORD = re.compile(r"[a-z0-9ऀ-ॿঀ-৿]+")
# "quiz" in any language starts it; "game"/"play" only together with a waste word, so
# "play cricket game" stays an off-topic question.
QUIZ_WORDS = {"quiz", "quizz", "kuiz", "kwiz", "কুইজ", "क्विज", "क्विज़"}
GAME_WORDS = {"game", "games", "play", "khela", "khelbo", "khelna", "খেলা", "খেলব", "খেলি", "খেলতে",
              "खेल", "खेलना", "खेलें", "खेलो"}
WASTE_WORDS = {"waste", "garbage", "trash", "bin", "bins", "dustbin", "kachra", "segregation", "segregate",
               "sorting", "sort", "recycle", "recycling", "বর্জ্য", "ময়লা", "আবর্জনা", "ডাস্টবিন",
               "कचरा", "कूड़ा", "कूड़े", "डस्टबिन"}

SAMPLE_NOTE = "Sample waste-sorting content, not yet approved by the department."
RATINGS = (  # (lowest share of correct answers, message), best first
    (1.0, "🏆 Perfect! You are a waste-sorting champion."),
    (0.7, "🌟 Great job! You know your bins well."),
    (0.4, "👍 Good try! A little more practice and you will be an expert."),
    (0.0, "🌱 Keep learning! Every item sorted correctly helps keep the city clean."),
)

_rng = random.Random()  # tests replace this with a seeded one


# ---------- catalogue ----------

@lru_cache(maxsize=2)
def _load(items_mtime: float, categories_mtime: float) -> dict:
    data = json.loads(ITEMS_PATH.read_text(encoding="utf-8"))
    categories = json.loads(CATEGORIES_PATH.read_text(encoding="utf-8"))
    bins = data.get("bins", {})
    # An item's bin comes from its category, so changing a category's bin moves all its items.
    bin_of = {key: c.get("bin") for key, c in categories.get("categories", {}).items()}
    items = []
    for i in data.get("items", []):
        if i.get("id") and i.get("name") and i.get("quiz", True) and bin_of.get(i.get("category")) in bins:
            items.append({**i, "bin": bin_of[i["category"]]})
    return {"bins": bins, "items": items, "by_id": {i["id"]: i for i in items},
            "categories": categories.get("categories", {}),
            "sample": data.get("status") != "approved" or categories.get("status") != "approved"}


def catalogue() -> dict:
    return _load(ITEMS_PATH.stat().st_mtime, CATEGORIES_PATH.stat().st_mtime)


def _text(value: dict | str | None) -> str:
    """A {en, bn, hi} text in the reply language (English if missing)."""
    if isinstance(value, dict):
        return value.get(get_lang()) or value.get("en") or ""
    return value or ""


# ---------- starting ----------

# Other words a request to play may have: "I want to play the waste quiz", "quiz khelbo", "কুইজ খেলতে চাই".
PLAY_WORDS = {"i", "we", "me", "us", "want", "wanna", "would", "like", "to", "let", "lets", "let's", "s", "start",
              "begin", "take", "do", "can", "a", "an", "the", "new", "again", "one", "more", "please", "pls", "plz",
              "give", "sorting", "segregation", "on", "about", "chai", "chahiye", "karo", "karna", "hai", "ek", "ekta",
              "shuru", "suru", "ami", "amra", "mujhe", "hum",
              "চাই", "আমি", "আমরা", "একটা", "আবার", "শুরু", "করো", "করুন", "দাও", "বর্জ্যের", "নিয়ে",
              "मुझे", "मैं", "हम", "है", "करो", "करें", "शुरू", "फिर", "से", "एक", "चाहिए", "चाहता", "चाहती", "हूँ", "हूं", "का", "की"}


def is_start(message: str) -> bool:
    """A request to play: the quiz/game words plus only words such a request uses.
    "Who won the quiz?" or "quiz show on TV" do not start it."""
    words = set(WORD.findall(message.lower()))
    asked = bool(words & QUIZ_WORDS) or bool(words & GAME_WORDS and words & WASTE_WORDS)
    return asked and not (words - QUIZ_WORDS - GAME_WORDS - WASTE_WORDS - PLAY_WORDS)


def token_flow(token: str | None) -> str | None:
    """Which conversation an expired or unreadable state belonged to, only to choose the
    message. The content is not trusted for anything else."""
    try:
        payload = (token or "").rsplit(".", 1)[0]
        state = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return state.get("flow") if isinstance(state, dict) else None
    except ValueError:
        return None


def is_quiz_token(token: str | None) -> bool:
    return token_flow(token) == FLOW


def _choose_items(items: list[dict]) -> list[str]:
    """QUIZ_LENGTH random items spread evenly over the bins, so always tapping the most common
    bin does not score well: with 4 bins, each bin is asked 2 or 3 times."""
    by_bin: dict[str, list[dict]] = {}
    for item in items:
        by_bin.setdefault(item["bin"], []).append(item)
    pools = [_rng.sample(group, len(group)) for group in by_bin.values()]
    chosen: list[dict] = []
    while len(chosen) < QUIZ_LENGTH and any(pools):
        _rng.shuffle(pools)
        for pool in pools:
            if pool and len(chosen) < QUIZ_LENGTH:
                chosen.append(pool.pop())
    _rng.shuffle(chosen)
    return [i["id"] for i in chosen]


def start() -> dict:
    cat = catalogue()
    ids = _choose_items(cat["items"])
    if not ids:
        return {"answer": tr("The waste quiz is not available right now."), "answer_guide": "flow:quiz:unavailable"}
    state = {"flow": FLOW, "step": "question", "items": ids, "i": 0, "score": 0}
    intro = trf("♻️ Waste Sorting Quiz: {total} items. Which bin does each one go in?", total=len(ids))
    return _question(state, intro, first=True)


# ---------- playing ----------

def _bin_options() -> tuple[list[str], dict[str, str]]:
    """Button values (English, sent back when tapped) and labels in the reply language."""
    bins = catalogue()["bins"]
    values = [b["button"]["en"] for b in bins.values()] + [STOP]
    labels = {b["button"]["en"]: f'{b["emoji"]} {_text(b["button"])}' for b in bins.values()}
    labels[STOP] = tr(STOP)
    return values, labels


def _question(state: dict, before: str = "", first: bool = False) -> dict:
    item = catalogue()["by_id"][state["items"][state["i"]]]
    line = trf("Question {n} of {total}: {item}", n=state["i"] + 1, total=len(state["items"]),
               item=f'{item.get("emoji", "")} {_text(item["name"])}'.strip())
    values, labels = _bin_options()
    reply = flows._reply("\n\n".join(p for p in (before, line) if p), state,
                         {"type": "choice", "options": values, "display": labels})
    return _tag(reply, note=first)


def _tag(reply: dict, note: bool = False) -> dict:
    if catalogue()["sample"]:
        reply["sample_content"] = True
        if note:
            reply["note"] = tr(SAMPLE_NOTE)
    return reply


def _picked_bin(message: str) -> str | None:
    """Which bin the citizen chose: a tapped button, or a colour/type word or number typed."""
    text = message.strip().lower()
    bins = catalogue()["bins"]
    for key, b in bins.items():
        if text in {v.lower() for v in b["button"].values()} or text == f'{b["emoji"]} {_text(b["button"])}'.lower():
            return key
    words = set(WORD.findall(text))
    hits = [key for key, b in bins.items() if words & {w.lower() for w in b.get("words", [])}]
    return hits[0] if len(hits) == 1 else None


def why_of(item: dict) -> dict | None:
    """The item's own reason, else its category's."""
    return item.get("why") or catalogue()["categories"].get(item.get("category"), {}).get("why")


def _feedback(item: dict, chosen: str) -> str:
    bins = catalogue()["bins"]
    right = bins[item["bin"]]
    name, where = _text(item["name"]), f'{right["emoji"]} {_text(right["name"])}'
    if catalogue()["categories"].get(item.get("category"), {}).get("wrapped"):
        where = trf("{bin}, wrapped separately", bin=where)
    if chosen == item["bin"]:
        head = trf("✅ Correct! {item} goes in the {bin}.", item=name, bin=where)
    else:
        head = trf("❌ Not quite. {item} goes in the {bin}.", item=name, bin=where)
    why = _text(why_of(item))
    return f"{head}\n{why}" if why else head


def _finish(state: dict, before: str = "", stopped: bool = False) -> dict:
    score, asked = state["score"], state["i"]
    if stopped and not asked:
        result = tr("Quiz stopped.")
    elif stopped:
        result = trf("Quiz stopped. Your score: {score} / {total}", score=score, total=asked)
    else:
        share = score / asked if asked else 0
        rating = next(text for low, text in RATINGS if share >= low)
        result = trf("🎉 Quiz finished! Your score: {score} / {total}", score=score, total=asked) + "\n" + tr(rating)
    reply = {"answer": "\n\n".join(p for p in (before, result) if p),
             "answer_guide": f"flow:{FLOW}:{'stopped' if stopped else 'finished'}",
             "quiz_score": {"score": score, "total": asked},
             "suggestions": [START_MESSAGE], "suggestion_labels": [tr("Play again")]}
    return _tag(reply, note=True)


def continue_quiz(message: str, state: dict) -> dict | None:
    """The next quiz reply, or None when the message is not an answer but another
    question (the quiz then ends and the question is answered as usual)."""
    by_id = catalogue()["by_id"]
    if state.get("i", 0) >= len(state.get("items", [])) or state["items"][state["i"]] not in by_id:
        return _finish(state, stopped=True)  # the catalogue changed under a running quiz
    if flows._is_cancel(message) or message.strip().lower() in {STOP.lower(), tr(STOP).lower()}:
        return _finish(state, stopped=True)
    chosen = _picked_bin(message)
    if chosen is None:
        if len(WORD.findall(message.lower())) > 3:
            return None
        return _question(state, tr("Please tap one of the bins, or tap Stop quiz."))
    item = by_id[state["items"][state["i"]]]
    state["score"] += chosen == item["bin"]
    state["i"] += 1
    feedback = _feedback(item, chosen)
    if state["i"] >= len(state["items"]):
        return _finish(state, feedback)
    return _question(state, feedback)


def expired() -> dict:
    return {"answer": tr("That quiz expired. Say \"play waste quiz\" to start a new one."),
            "answer_guide": f"flow:{FLOW}:expired",
            "suggestions": [START_MESSAGE], "suggestion_labels": [tr("Play again")]}
