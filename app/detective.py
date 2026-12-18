"""Bin Detective (IEC): a garbage bag was dumped somewhere. Sort what is in it and find whose it is.

    Intro:    the place and 3 people who were nearby                [Open the bag]
    Bag:      4 things, one at a time: "Which bin does it go in?"
              Right: the thing becomes a clue. Wrong: the clue is lost (the right bin is still told).
    Accuse:   "Whose things are these?" Tap one of the 3 people. Two tries.
    End:      a confession, 0 to 3 stars and the things to remember.

Every game is different: a place (10), 3 people (of 14) and 4 of the culprit's things are picked at random.
Each thing belongs to one person only, so all the clues point to the same person.

The text is in data/iec/detective.json. Items, pictures, bins and reasons are those of the quiz
(app/quiz.py), which this game does not change: it has its own start words, button and reply object (`game`).

Like the quiz it keeps everything in the signed `state`, so the server remembers nothing. An app that
ignores `game` can be played with `answer` and `input` alone.
"""
import json
import random
from functools import lru_cache
from pathlib import Path

from . import flows, quiz
from .i18n import tr, trf
from .questions import other_games

FLOW = "detective"
DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "iec" / "detective.json"
SUSPECTS = 3       # people shown in a game
THINGS = 4         # things in the bag
START_MESSAGE = "Play bin detective"
OPEN, STOP = "Open the bag", "Stop game"
CLUE_LOST = "❓ Wrong bin, so this clue is lost."

START_WORDS = {"detective", "detectiv", "ditective", "goyenda", "jasoos", "jasus", "গোয়েন্দা", "ডিটেকটিভ", "जासूस", "डिटेक्टिव"}

_rng = random.Random()  # tests replace this with a seeded one


@lru_cache(maxsize=2)
def _load(mtime: float) -> dict:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return {**data, "by_id": {s["id"]: s for s in data["suspects"]}, "place_of": {p["id"]: p for p in data["places"]}}


def content() -> dict:
    return _load(DATA_PATH.stat().st_mtime)


def is_start(message: str) -> bool:
    """"play bin detective", "গোয়েন্দা খেলা"; not "who is the best detective in movies"."""
    words = set(quiz.WORD.findall(message.lower()))
    return bool(words & START_WORDS) and not (
        words - START_WORDS - quiz.QUIZ_WORDS - quiz.GAME_WORDS - quiz.WASTE_WORDS - quiz.PLAY_WORDS)


# ---------- a new case ----------

def _things(culprit: dict) -> list[str]:
    """THINGS of the culprit's items, as many different bins as possible, so the sorting is not one colour."""
    by_id = quiz.catalogue()["by_id"]
    items = _rng.sample([i for i in culprit["items"] if i in by_id], k=sum(1 for i in culprit["items"] if i in by_id))
    chosen, bins = [], set()
    for item in items:  # first one of every bin, then the rest
        if by_id[item]["bin"] not in bins:
            chosen.append(item)
            bins.add(by_id[item]["bin"])
    chosen += [i for i in items if i not in chosen]
    chosen = chosen[:THINGS]
    _rng.shuffle(chosen)
    # Each under its own name or one of its lines in the department's list ("Envelopes"), with that line's picture.
    versions = quiz.catalogue()["versions"]
    return [_rng.choice(versions.get(i, [i])) for i in chosen]


def start() -> dict:
    data = content()
    people = _rng.sample(data["suspects"], SUSPECTS)
    culprit = _rng.choice(people)
    state = {"flow": FLOW, "step": "intro", "place": _rng.choice(data["places"])["id"], "who": culprit["id"],
             "sus": [s["id"] for s in people], "items": _things(culprit), "i": 0, "got": [], "tries": []}
    return _ask(state)


# ---------- asking ----------

def _suspect(sid: str) -> dict:
    s = content()["by_id"][sid]
    return {"id": sid, "name": quiz._text(s["name"]), "habit": quiz._text(s["job"]), "emoji": s["emoji"],
            "image": quiz.picture("suspects", sid)}


def _clues(state: dict) -> list[dict]:
    """The things sorted so far: `found` when sorted right (a clue), else lost."""
    by_id = quiz.catalogue()["by_id"]
    return [{**quiz._item_card(by_id[item]), "found": bool(got)} for item, got in zip(state["items"], state["got"])]


def _options(state: dict) -> list[dict]:
    """What can be tapped now: `value` is sent back, the rest is for drawing it."""
    step = state["step"]
    if step == "intro":
        return [{"value": OPEN, "id": "open", "name": tr(OPEN), "emoji": "🛍️"}]
    if step == "accuse":
        return [{"value": content()["by_id"][sid]["name"]["en"], **_suspect(sid), "out": sid in state["tries"]}
                for sid in state["sus"]]
    return [{"value": b["button"]["en"], **quiz._bin_card(key)} for key, b in quiz.catalogue()["bins"].items()]


def _valid(state: dict) -> bool:
    """False when the content files changed under a running game."""
    known, data = quiz.catalogue()["by_id"], content()
    return (state.get("who") in data["by_id"] and all(s in data["by_id"] for s in state.get("sus", []))
            and state.get("place") in data["place_of"] and all(i in known for i in state.get("items", [])))


def _ask(state: dict, before: str = "", last: dict | None = None) -> dict:
    """The next screen, after `before` (the feedback on the last answer)."""
    step, total = state["step"], len(state["items"])
    game: dict = {"type": "sort" if step == "bag" else step, "total": total, "number": min(state["i"] + 1, total),
                  "clues": _clues(state), "suspects": [_suspect(s) for s in state["sus"]],
                  "options": _options(state), "stop": {"value": STOP, "label": tr(STOP)}}
    if step == "intro":
        place = content()["place_of"][state["place"]]
        game["bag"] = quiz.picture("suspects", "_bag")
        game["title"] = quiz._text(place["title"])
        game["text"] = quiz._text(place["text"]) + " " + trf("{n} people were nearby. Who did it?", n=len(state["sus"]))
        game["how"] = tr("How to play: put each thing from the bag in the right bin. Each right answer gives you a clue. "
                         "Then tap the person the clues belong to.")
        lines = ["🕵️ " + game["title"], game["text"],
                 "\n".join(f'{s["emoji"]} {s["name"]}: {s["habit"]}' for s in game["suspects"]), game["how"]]
    elif step == "bag":
        item = quiz.catalogue()["by_id"][state["items"][state["i"]]]
        game["item"] = quiz._item_card(item)
        game["count"] = trf("Thing {n} of {total} from the bag", n=game["number"], total=total)
        game["text"] = tr("Which bin does it go in?")
        lines = [f'{game["count"]}: {quiz._named(item)}', game["text"]]
    else:  # accuse
        found = [c for c in game["clues"] if c["found"]]
        game["clues_title"] = tr("Your clues:") if found else tr("No clues found. Take a guess!")
        game["text"] = tr("Whose things are these? Tap the person.")
        lines = [game["clues_title"] + ("\n" + "\n".join(f'🔍 {c["emoji"]} {c["name"]}' for c in found) if found else ""),
                 game["text"]]
    if last:
        game["last"] = last
    options = game["options"]
    reply = flows._reply("\n\n".join(p for p in (before, *lines) if p), state, {
        "type": "choice", "options": [o["value"] for o in options if not o.get("out")] + [STOP],
        "display": {o["value"]: f'{o["emoji"]} {o["name"]}'.strip() for o in options}})
    reply["game"] = game
    return quiz._tag(reply, note=step == "intro")


# ---------- answering ----------

def _picked(message: str, state: dict) -> str | None:
    """The id of the option chosen: a tapped button, its name in any language, or its number."""
    text = message.strip().lower()
    options = _options(state)
    for option in options:
        names = {option["value"].lower(), option["name"].lower(), f'{option["emoji"]} {option["name"]}'.lower()}
        if option.get("id") in content()["by_id"]:
            names |= {n.lower() for n in content()["by_id"][option["id"]]["name"].values()}
        if text in names:
            return option["id"]
    if state["step"] == "bag":
        return quiz._picked_bin(message)  # "blue", "neel", "2"
    if text.isdigit() and 1 <= int(text) <= len(options):
        return options[int(text) - 1]["id"]
    return None


def _sort(state: dict, picked: str) -> dict:
    """One thing from the bag: right, it becomes a clue; wrong, the clue is lost."""
    item = quiz.catalogue()["by_id"][state["items"][state["i"]]]
    correct = picked == item["bin"]
    text = quiz._feedback(item, item["bin"] if correct else "").strip()
    clue = trf("🔍 Clue found: {item}", item=quiz._named(item)) if correct else tr(CLUE_LOST)
    state["got"].append(int(correct))
    state["i"] += 1
    if state["i"] >= len(state["items"]):
        state["step"] = "accuse"
    return _ask(state, f"{text}\n\n{clue}", {"correct": correct, "chosen": picked, "right": item["bin"], "text": text, "clue": clue})


def _accuse(state: dict, sid: str) -> dict:
    if sid == state["who"]:
        text = tr("🚨 Yes! All the clues fit.")
        return _end(state, text, {"correct": True, "chosen": sid, "right": sid, "text": text}, caught=True)
    s = content()["by_id"][sid]
    state["tries"].append(sid)
    text = f'{s["emoji"]} {quiz._text(s["name"])}: "{quiz._text(s["alibi"])}"'
    if len(state["tries"]) < 2:
        text += "\n" + tr("Wrong person! One more try.")
        return _ask(state, text, {"correct": False, "chosen": sid, "right": None, "text": text})
    text += "\n" + tr("Wrong again!")
    return _end(state, text, {"correct": False, "chosen": sid, "right": state["who"], "text": text}, caught=False)


def _end(state: dict, before: str, last: dict | None, caught: bool) -> dict:
    """Stars: one for catching the culprit, one for doing it at the first try, one for finding every clue."""
    by_id = quiz.catalogue()["by_id"]
    who, found, total = content()["by_id"][state["who"]], sum(state["got"]), len(state["items"])
    stars = int(caught) + int(caught and not state["tries"]) + int(found == total)
    name = quiz._text(who["name"])
    if caught:
        title, text = trf("🚔 Case solved! You caught {name}.", name=name), f'{who["emoji"]} "{quiz._text(who["confession"])}"'
    else:
        title = trf("🌙 The case stays open... It was {name}!", name=name)
        text = tr("They are laughing somewhere. Play again and catch the next one!")
    rank = tr(("🌱 New Detective", "🔎 Junior Detective", "🕵️ Detective", "🏆 Super Detective")[stars])
    score = trf("Clues found: {n} of {total}", n=found, total=total)
    game = {"type": "finished", "title": title, "text": text, "stars": stars, "rank": rank, "found": score,
            "caught": caught, "culprit": _suspect(state["who"])}
    lines = [title, text, "⭐" * stars + " " + rank, score]
    missed = [by_id[i] for i, got in zip(state["items"], state["got"]) if not got and i in by_id]
    if missed:
        game["missed_title"] = tr("Remember these:")
        game["missed"] = [{**quiz._item_card(i), "bin": quiz._bin_card(i["bin"]), "where": quiz._where(i)} for i in missed]
        lines.append("\n".join([game["missed_title"]] + [f"{quiz._named(i)} → {quiz._where(i)}" for i in missed]))
    if last:
        game["last"] = last
    return quiz._tag({"answer": "\n\n".join(p.strip() for p in (before, *lines) if p), "answer_guide": f"flow:{FLOW}:finished",
                      "game": game, "suggestions": [START_MESSAGE, *other_games(START_MESSAGE)],
                      "suggestion_labels": [tr("New case"), *map(tr, other_games(START_MESSAGE))]}, note=True)


def _stopped() -> dict:
    text = tr("Game stopped. The case stays open!")
    return {"answer": text, "answer_guide": f"flow:{FLOW}:stopped", "game": {"type": "stopped", "text": text},
            "suggestions": [START_MESSAGE, *other_games(START_MESSAGE)],
            "suggestion_labels": [tr("New case"), *map(tr, other_games(START_MESSAGE))]}


def continue_game(message: str, state: dict) -> dict | None:
    """The next reply, or None when the message is another question (the game ends, it is answered as usual)."""
    if not _valid(state):
        return _stopped()
    picked = _picked(message, state)
    if picked is None:
        if flows._is_cancel(message) or message.strip().lower() in {STOP.lower(), tr(STOP).lower()}:
            return _stopped()
        if len(quiz.WORD.findall(message.lower())) > 3:
            return None
        return _ask(state, tr("Please tap one of the buttons, or tap Stop game."))
    if state["step"] == "intro":
        state["step"] = "bag"
        return _ask(state)
    if state["step"] == "bag":
        return _sort(state, picked)
    if picked in state["tries"]:
        return _ask(state, tr("They already proved it was not them."))
    return _accuse(state, picked)


def expired() -> dict:
    return {"answer": tr("That game expired. Say \"play bin detective\" to start a new case."),
            "answer_guide": f"flow:{FLOW}:expired", "suggestions": [START_MESSAGE], "suggestion_labels": [tr("New case")]}
