"""Waste-sorting quiz (IEC): show an item, the citizen picks its bin, score at the end.

    Citizen: "play waste quiz"
    Bot:     Question 1 of 10: 🍌 Banana peel      [🟢 Green] [🔵 Blue] [🔴 Red] [🟡 Yellow] [Stop quiz]
    Citizen: taps Green
    Bot:     ✅ Correct! ... why ...  Question 2 of 10: ...
    ...
    Bot:     Question 4 of 10: Which of these goes in the 🔵 Blue bin?   [4 items to pick from]
    ...
    Bot:     🎉 Quiz finished! Your score: 8 / 10

The items and bins live in data/iec/waste_items.json (names and reasons in en, bn, hi);
each item's bin comes from its category in data/iec/waste_categories.json. The department
can add or correct items, or change a category's bin, without a code change. `"quiz": false`
keeps an item out of the quiz (a typed question about it is still answered). In English an item is
asked under its own name or one of its lines in the department's list ("Mango peels"). That file is SAMPLE
content until the department approves it; every quiz reply says so (`sample_content`).

Every reply also has a `quiz` object for drawing a game card: pictures, progress, streak and the
result of the last answer (README, "Waste-sorting quiz"). An app that ignores it still works with
`answer` and `input` alone. Pictures are files in app/static/quiz/: bins/<bin>.webp and
items/<item id>.svg (or .webp, .png, .jpg); an item without a file shows its emoji.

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
from .questions import other_games

FLOW = "quiz"
IEC_DIR = Path(__file__).resolve().parent.parent / "data" / "iec"
ITEMS_PATH = IEC_DIR / "waste_items.json"
CATEGORIES_PATH = IEC_DIR / "waste_categories.json"
QUIZ_LENGTH = 10
PICK_AT = (3, 7)    # questions 4 and 8 are the other way round: "Which of these goes in the blue bin?"
PICK_OPTIONS = 4
MOST_PER_BIN = {"yellow": 1}  # few homes have medical waste: at most one such item in a game
STREAK_FROM = 3     # "3 in a row!" from here
PICTURES_DIR = Path(__file__).resolve().parent / "static" / "quiz"
PICTURE_TYPES = (".webp", ".png", ".jpg", ".svg")  # the first one found wins: a photo replaces the drawing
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

BADGES = (  # (lowest share of correct answers, emoji, name), best first
    (0.9, "🏆", "Swachh Champion"),
    (0.5, "♻️", "Bin Hero"),
    (0.0, "🌱", "Beginner"),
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
    by_id = {i["id"]: i for i in items}
    # "fruit_peels#3": the same item under one line of the department's list ("Mango peels"), for variety.
    # The list is in English only, so Bengali and Hindi show the item's own name.
    versions = {}
    for i in items:
        lines = dict.fromkeys(re.sub(r"\s*\([^)]*\)", "", line).strip() for line in i.get("department", []))
        versions[i["id"]] = [i["id"]] + [f"{i['id']}#{n}" for n in range(len(lines))]
        for n, line in enumerate(lines):
            by_id[f"{i['id']}#{n}"] = {**i, "id": f"{i['id']}#{n}", "name": {**i["name"], "en": line[0].upper() + line[1:]}}
    return {"bins": bins, "items": items, "by_id": by_id, "versions": versions,
            "categories": categories.get("categories", {}),
            "sample": data.get("status") != "approved" or categories.get("status") != "approved"}


def catalogue() -> dict:
    return _load(ITEMS_PATH.stat().st_mtime, CATEGORIES_PATH.stat().st_mtime)


def _text(value: dict | str | None) -> str:
    """A {en, bn, hi} text in the reply language (English if missing)."""
    if isinstance(value, dict):
        return value.get(get_lang()) or value.get("en") or ""
    return value or ""


@lru_cache(maxsize=4)
def _pictures(kind: str, mtime: float) -> dict[str, str]:
    files = sorted((PICTURES_DIR / kind).glob("*"), key=lambda p: -PICTURE_TYPES.index(p.suffix.lower())
                   if p.suffix.lower() in PICTURE_TYPES else 0)
    return {p.stem: f"/static/quiz/{kind}/{p.name}" for p in files if p.suffix.lower() in PICTURE_TYPES}


def picture(kind: str, key: str) -> str | None:
    """The address of a picture ("bins" or "items"), or None when there is no file for it.
    A new file is picked up without a restart."""
    key = key.partition("#")[0]  # "fruit_peels#3" has the picture of "fruit_peels"
    folder = PICTURES_DIR / kind
    return _pictures(kind, folder.stat().st_mtime).get(key) if folder.is_dir() else None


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
    bin does not score well: 3 green, 3 blue, 3 red and 1 yellow."""
    by_bin: dict[str, list[dict]] = {}
    for item in items:
        by_bin.setdefault(item["bin"], []).append(item)
    pools = [_rng.sample(group, len(group)) for group in by_bin.values()]
    pools = [pool[-MOST_PER_BIN.get(pool[0]["bin"], QUIZ_LENGTH):] for pool in pools]
    chosen: list[dict] = []
    while len(chosen) < QUIZ_LENGTH and any(pools):
        _rng.shuffle(pools)
        for pool in pools:
            if pool and len(chosen) < QUIZ_LENGTH:
                chosen.append(pool.pop())
    _rng.shuffle(chosen)
    return [_version(i) for i in chosen]


def _version(item: dict) -> str:
    """One of the item's names at random: "Fruit peels...", "Mango peels", "Apple cores"."""
    return _rng.choice(catalogue()["versions"].get(item["id"], [item["id"]]))


def _pick_choices(items: list[dict], right: dict) -> list[str]:
    """The right item and others that all go in a different bin."""
    others = [i for i in items if i["bin"] != right["bin"]]
    chosen = [right["id"]] + [_version(i) for i in _rng.sample(others, min(PICK_OPTIONS - 1, len(others)))]
    _rng.shuffle(chosen)
    return chosen


def start() -> dict:
    cat = catalogue()
    ids = _choose_items(cat["items"])
    if not ids:
        return {"answer": tr("The waste quiz is not available right now."), "answer_guide": "flow:quiz:unavailable"}
    state = {"flow": FLOW, "step": "question", "items": ids, "i": 0, "score": 0, "streak": 0, "best": 0, "wrong": [],
             "picks": {str(n): _pick_choices(cat["items"], cat["by_id"][ids[n]]) for n in PICK_AT if n < len(ids)}}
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


def _choices(state: dict) -> list[dict] | None:
    """The items to pick from, when this question is "Which of these goes in the ... bin?"."""
    ids = (state.get("picks") or {}).get(str(state["i"]))
    by_id = catalogue()["by_id"]
    return [by_id[i] for i in ids if i in by_id] if ids else None


def _item_card(item: dict) -> dict:
    return {"id": item["id"], "name": _text(item["name"]), "emoji": item.get("emoji", ""),
            "image": picture("items", item["id"])}


def _bin_card(key: str) -> dict:
    b = catalogue()["bins"][key]
    return {"id": key, "name": _text(b["name"]), "emoji": b["emoji"], "image": picture("bins", key)}


def _named(item: dict) -> str:
    return f'{item.get("emoji", "")} {_text(item["name"])}'.strip()


def _question(state: dict, before: str = "", first: bool = False, last: dict | None = None) -> dict:
    """The next question, after `before` (the intro, or the feedback on the last answer)."""
    item = catalogue()["by_id"][state["items"][state["i"]]]
    choices = _choices(state)
    card = {"number": state["i"] + 1, "total": len(state["items"]), "score": state["score"],
            "streak": state["streak"], "type": "pick_item" if choices else "pick_bin"}
    if choices:
        b = _bin_card(item["bin"])
        ask = trf("Which of these goes in the {bin}?", bin=f'{b["emoji"]} {b["name"]}')
        values = [c["name"]["en"] for c in choices] + [STOP]
        labels = {c["name"]["en"]: _named(c) for c in choices}
        card["bin"] = b
        card["options"] = [{"value": c["name"]["en"], **_item_card(c)} for c in choices]
    else:
        ask = _named(item)
        values, labels = _bin_options()
        card["item"] = _item_card(item)
        card["options"] = [{"value": v, **_bin_card(key)} for key, v in zip(catalogue()["bins"], values)]
    card["stop"] = {"value": STOP, "label": tr(STOP)}
    if last:
        card["last"] = last
    else:
        card["intro"] = before
    line = trf("Question {n} of {total}: {item}", n=card["number"], total=card["total"], item=ask)
    card["question"] = line
    reply = flows._reply("\n\n".join(p for p in (before, line) if p), state,
                         {"type": "choice", "options": values, "display": labels})
    reply["quiz"] = card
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


def _where(item: dict) -> str:
    b = catalogue()["bins"][item["bin"]]
    where = f'{b["emoji"]} {_text(b["name"])}'
    if catalogue()["categories"].get(item.get("category"), {}).get("wrapped"):
        where = trf("{bin}, wrapped separately", bin=where)
    return where


def _feedback(item: dict, chosen: str) -> str:
    head = "✅ Correct! {item} → {bin}" if chosen == item["bin"] else "❌ Not quite. {item} → {bin}"
    why = _text(why_of(item))
    head = trf(head, item=_text(item["name"]), bin=_where(item))
    return f"{head}\n{why}" if why else head


def _pick_feedback(item: dict, chosen: dict) -> str:
    """After "Which of these goes in the blue bin?": where the chosen item goes, then the right one."""
    if chosen["id"] == item["id"]:
        return _feedback(item, item["bin"])
    return _feedback(chosen, "") + "\n" + trf("The right answer was: {item}.", item=_named(item))


def _picked_item(message: str, choices: list[dict]) -> dict | None:
    """The item chosen: a tapped picture, its name in any language, or its number."""
    text = message.strip().lower()
    for item in choices:
        if text in {str(n).lower() for n in item["name"].values()} or text == _named(item).lower():
            return item
    if text.isdigit() and 1 <= int(text) <= len(choices):
        return choices[int(text) - 1]
    return None


def _finish(state: dict, before: str = "", stopped: bool = False, last: dict | None = None) -> dict:
    score, asked = state["score"], state["i"]
    card: dict = {"type": "stopped" if stopped else "finished", "score": score, "total": asked,
                  "best_streak": state["best"]}
    badge_line = missed_lines = ""
    if stopped and not asked:
        result = tr("Quiz stopped.")
    elif stopped:
        result = trf("Quiz stopped. Your score: {score} / {total}", score=score, total=asked)
    else:
        share = score / asked if asked else 0
        rating = next(text for low, text in RATINGS if share >= low)
        result = trf("🎉 Quiz finished! Your score: {score} / {total}", score=score, total=asked) + "\n" + tr(rating)
        emoji, name = next((e, n) for low, e, n in BADGES if share >= low)
        card["badge"] = {"emoji": emoji, "name": tr(name)}
        badge_line = trf("Your badge: {badge}", badge=f"{emoji} {tr(name)}")
        if state["best"] >= STREAK_FROM:
            card["streak_text"] = trf("🔥 Best streak: {n} in a row", n=state["best"])
            badge_line += "\n" + card["streak_text"]
    by_id = catalogue()["by_id"]
    missed = [by_id[i] for i in dict.fromkeys(state["wrong"]) if i in by_id]
    if missed:
        card["missed_title"] = tr("Remember these:")
        card["missed"] = [{**_item_card(i), "bin": _bin_card(i["bin"]), "where": _where(i)} for i in missed]
        missed_lines = "\n".join([card["missed_title"]] + [f"{_named(i)} → {_where(i)}" for i in missed])
    card["text"] = result
    if last:
        card["last"] = last
    reply = {"answer": "\n\n".join(p for p in (before, result, badge_line, missed_lines) if p),
             "answer_guide": f"flow:{FLOW}:{'stopped' if stopped else 'finished'}",
             "quiz_score": {"score": score, "total": asked}, "quiz": card,
             "suggestions": [START_MESSAGE, *other_games(START_MESSAGE)],
             "suggestion_labels": [tr("Play again"), *map(tr, other_games(START_MESSAGE))]}
    return _tag(reply, note=True)


def continue_quiz(message: str, state: dict) -> dict | None:
    """The next quiz reply, or None when the message is not an answer but another
    question (the quiz then ends and the question is answered as usual)."""
    by_id = catalogue()["by_id"]
    for key, empty in (("streak", 0), ("best", 0), ("wrong", [])):
        state.setdefault(key, empty)  # a quiz started before an update of the server
    if state.get("i", 0) >= len(state.get("items", [])) or state["items"][state["i"]] not in by_id:
        return _finish(state, stopped=True)  # the catalogue changed under a running quiz
    item = by_id[state["items"][state["i"]]]
    choices = _choices(state)
    picked = _picked_item(message, choices) if choices else None
    if not picked and (flows._is_cancel(message) or message.strip().lower() in {STOP.lower(), tr(STOP).lower()}):
        return _finish(state, stopped=True)
    chosen = picked["id"] if picked else None if choices else _picked_bin(message)
    if chosen is None:
        if len(WORD.findall(message.lower())) > 3:
            return None
        return _question(state, tr("Please tap one of the pictures, or tap Stop quiz.") if choices
                         else tr("Please tap one of the bins, or tap Stop quiz."))
    right = item["id"] if choices else item["bin"]
    correct = chosen == right
    feedback = _pick_feedback(item, picked) if picked else _feedback(item, chosen)
    state["score"] += correct
    state["streak"] = state["streak"] + 1 if correct else 0
    state["best"] = max(state["best"], state["streak"])
    if not correct:
        state["wrong"].append((picked or item)["id"])  # the item whose bin the citizen did not know
    last = {"correct": correct, "chosen": chosen, "right": right}
    if state["streak"] >= STREAK_FROM:
        last["streak_text"] = trf("🔥 {n} in a row!", n=state["streak"])
        feedback += "\n" + last["streak_text"]
    last["text"] = feedback
    state["i"] += 1
    if state["i"] >= len(state["items"]):
        return _finish(state, feedback, last=last)
    return _question(state, feedback, last=last)


def expired() -> dict:
    return {"answer": tr("That quiz expired. Say \"play waste quiz\" to start a new one."),
            "answer_guide": f"flow:{FLOW}:expired",
            "suggestions": [START_MESSAGE], "suggestion_labels": [tr("Play again")]}
