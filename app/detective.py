"""Bin Detective (IEC): a mystery game. Someone dumped a garbage bag in the lane; what is in it says who.

    Intro:    four suspects and their habits                        [Open the bag]
    Bag:      7 things fall out. Each is one small puzzle:
                sort      "Which bin?"
                liar      the thing says where it belongs: is it lying?
                imposter  four things in one bin, one does not belong there
              Right: the thing becomes a clue. Wrong: the clue is smudged (the right bin is still told).
    Accuse:   who fits ALL the clues? Two tries.
    Chase:    the culprit runs: sort 6 things in 30 seconds (played on the page, can be skipped).
    End:      a confession, 0 to 3 stars and the things to remember.

Every clue fits two or three suspects and only the culprit fits all of them, so it is worked out, not guessed.
The text is in data/iec/detective.json. Items, pictures, bins and reasons are those of the quiz
(app/quiz.py), which this game does not change: it has its own start words, button and reply object (`game`).

Like the quiz it keeps everything in the signed `state`, so the server remembers nothing. An app that
ignores `game` can be played with `answer` and `input` alone.
"""
import json
import random
import re
from functools import lru_cache
from pathlib import Path

from . import flows, quiz
from .i18n import tr, trf
from .questions import other_games

FLOW = "detective"
DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "iec" / "detective.json"
KINDS = ("sort", "liar", "imposter", "sort", "liar", "imposter", "sort")
CHASE_SECONDS, CHASE_NEED, CHASE_CARDS = 30, 6, 30
GOOD_EVIDENCE = 5   # clues found for the first star
START_MESSAGE = "Play bin detective"
OPEN, LIE, TRUTH = "Open the bag", "It is lying!", "It is telling the truth"
SKIP, STOP = "Skip the chase", "Stop game"
CHASE_RESULT = re.compile(r"chase result (\d{1,2})", re.IGNORECASE)

START_WORDS = {"detective", "detectiv", "ditective", "goyenda", "jasoos", "jasus", "গোয়েন্দা", "ডিটেকটিভ", "जासूस", "डिटेक्टिव"}

_rng = random.Random()  # tests replace this with a seeded one


@lru_cache(maxsize=2)
def _load(mtime: float) -> dict:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return {**data, "by_id": {s["id"]: s for s in data["suspects"]}, "clue_of": {c["item"]: c for c in data["clues"]}}


def content() -> dict:
    return _load(DATA_PATH.stat().st_mtime)


def is_start(message: str) -> bool:
    """"play bin detective", "গোয়েন্দা খেলা"; not "who is the best detective in movies"."""
    words = set(quiz.WORD.findall(message.lower()))
    return bool(words & START_WORDS) and not (
        words - START_WORDS - quiz.QUIZ_WORDS - quiz.GAME_WORDS - quiz.WASTE_WORDS - quiz.PLAY_WORDS)


# ---------- a new case ----------

def _bins_items() -> dict[str, list[str]]:
    """Items by bin, without the ones wrapped separately (pads, diapers): nothing to joke about."""
    cat, out = quiz.catalogue(), {}
    for item in cat["items"]:
        if not cat["categories"].get(item["category"], {}).get("wrapped"):
            out.setdefault(item["bin"], []).append(item["id"])
    return out


def _bag(culprit: str) -> list[str]:
    """7 items: 5 clues that all fit the culprit, and 2 things every home has. The two clues that clear
    the last two other suspects come at the end, so the answer is open until then."""
    data, known = content(), quiz.catalogue()["by_id"]
    others = _rng.sample([s["id"] for s in data["suspects"] if s["id"] != culprit], 3)
    fits = {}
    for clue in data["clues"]:
        if culprit in clue["fits"] and clue["item"] in known:
            fits.setdefault(frozenset(clue["fits"]) - {culprit}, []).append(clue["item"])
    three = _rng.choice([i for rest, items in fits.items() if len(rest) == 2 and others[0] in rest for i in items])
    same = _rng.sample(fits[frozenset({others[0]})], 2)
    early = [three, *same, *_rng.sample([i for i in data["everyday"] if i in known], 2)]
    _rng.shuffle(early)
    return early + [_rng.choice(fits[frozenset({o})]) for o in others[1:]]


def start() -> dict:
    by_id, bins = quiz.catalogue()["by_id"], _bins_items()
    culprit = _rng.choice(content()["suspects"])["id"]
    bag = _bag(culprit)
    rounds = []
    for kind, item in zip(KINDS, bag):
        right = by_id[item]["bin"]
        wrong_bins = [b for b in bins if b != right]
        one = {"k": kind, "item": item}
        if kind == "liar":
            one["says"] = right if _rng.random() < 0.4 else _rng.choice([b for b in wrong_bins if b != "yellow"])
            one["line"] = _rng.randrange(len(content()["claims"]))
        elif kind == "imposter":
            one["in"] = _rng.choice([b for b in wrong_bins if b != "yellow"])
            one["show"] = [item] + _rng.sample([i for i in bins[one["in"]] if i not in bag], 3)
            _rng.shuffle(one["show"])
        rounds.append(one)
    state = {"flow": FLOW, "step": "intro", "who": culprit, "rounds": rounds, "i": 0, "got": [], "wrong": [], "tries": []}
    return _ask(state)


# ---------- asking ----------

def _suspect(sid: str) -> dict:
    s = content()["by_id"][sid]
    return {"id": sid, "name": quiz._text(s["name"]), "habit": quiz._text(s["habit"]), "emoji": s["emoji"],
            "image": quiz.picture("suspects", sid)}


def _clue_text(item: str) -> str:
    clue = content()["clue_of"].get(item)
    return quiz._text(clue["text"] if clue else content()["everyday_text"])


def _notebook(state: dict) -> list[dict]:
    """What the detective has so far: a clue, a thing every home has, or a smudge."""
    by_id, out = quiz.catalogue()["by_id"], []
    for one, got in zip(state["rounds"], state["got"]):
        clue = one["item"] in content()["clue_of"]
        out.append({**quiz._item_card(by_id[one["item"]]), "found": bool(got), "clue": clue,
                    "text": _clue_text(one["item"]) if got else tr("Smudged. This clue is lost.")})
    return out


def _options(state: dict) -> list[dict]:
    """What can be tapped now: `value` is sent back, the rest is for drawing it."""
    cat, step = quiz.catalogue(), state["step"]
    if step == "intro":
        return [{"value": OPEN, "id": "open", "name": tr(OPEN), "emoji": "🛍️"}]
    if step == "accuse":
        return [{"value": content()["by_id"][s["id"]]["name"]["en"], **_suspect(s["id"]), "out": s["id"] in state["tries"]}
                for s in content()["suspects"]]
    if step == "chase":
        return [{"value": SKIP, "id": "skip", "name": tr(SKIP), "emoji": "⏭️"}]
    one = state["rounds"][state["i"]]
    if one["k"] == "liar":
        return [{"value": LIE, "id": "lie", "name": tr(LIE), "emoji": "🤥"},
                {"value": TRUTH, "id": "truth", "name": tr(TRUTH), "emoji": "😇"}]
    if one["k"] == "imposter":
        return [{"value": cat["by_id"][i]["name"]["en"], **quiz._item_card(cat["by_id"][i])} for i in one["show"]]
    return [{"value": b["button"]["en"], **quiz._bin_card(key)} for key, b in cat["bins"].items()]


def _valid(state: dict) -> bool:
    """False when the content files changed under a running game."""
    known, data = quiz.catalogue()["by_id"], content()
    return state.get("who") in data["by_id"] and all(
        i in known for one in state.get("rounds", []) for i in [one["item"], *one.get("show", [])]) and all(
        one.get("line", 0) < len(data["claims"]) for one in state["rounds"])


def _ask(state: dict, before: str = "", last: dict | None = None) -> dict:
    """The next screen, after `before` (the feedback on the last answer)."""
    cat, step = quiz.catalogue(), state["step"]
    game: dict = {"type": step, "total": len(state["rounds"]), "number": min(state["i"] + 1, len(state["rounds"])),
                  "clues": _notebook(state), "suspects": [_suspect(s["id"]) for s in content()["suspects"]],
                  "options": _options(state), "stop": {"value": STOP, "label": tr(STOP)}}
    lines = []
    if step == "intro":
        game["bag"] = quiz.picture("suspects", "_bag")
        game["title"] = tr("🕵️ Bin Detective: The Midnight Bag")
        game["text"] = tr("Last night someone dumped a garbage bag in our lane! Who was it? The only evidence is inside the bag.")
        game["how"] = tr("Sort each thing correctly and it becomes a clue. The culprit fits ALL the clues.")
        lines = [game["title"], game["text"], game["how"],
                 "\n".join(f'{s["emoji"]} {s["name"]}: {s["habit"]}' for s in game["suspects"])]
    elif step == "bag":
        one = state["rounds"][state["i"]]
        item = cat["by_id"][one["item"]]
        game["type"] = one["k"]
        if one["k"] == "imposter":
            game["bin"] = quiz._bin_card(one["in"])
            game["text"] = trf("They all say they belong in the {bin}. One is an imposter! Who?",
                               bin=f'{game["bin"]["emoji"]} {game["bin"]["name"]}')
            lines = [game["text"]]
        else:
            game["item"] = quiz._item_card(item)
            if one["k"] == "liar":
                b = quiz._bin_card(one["says"])
                game["claim"] = quiz._text(content()["claims"][one["line"]]).replace("{bin}", f'{b["emoji"]} {b["name"]}')
                game["text"] = tr("Is it lying?")
                lines = [f'{quiz._named(item)}: "{game["claim"]}"', game["text"]]
            else:
                game["text"] = tr("Which bin does it go in?")
                lines = [quiz._named(item), game["text"]]
        lines[0] = trf("From the bag, {n} of {total}: {item}", n=game["number"], total=game["total"], item=lines[0])
    elif step == "accuse":
        game["text"] = tr("The bag is empty. Who fits ALL the clues?")
        lines = [tr("Your notebook:") + "\n" + "\n".join(f'{c["emoji"]} {c["name"]}: {c["text"]}' for c in game["clues"]),
                 game["text"]]
    elif step == "chase":
        pool = _bins_items()
        ids = [i for b, items in pool.items() for i in _rng.sample(items, min(len(items), 4 if b == "yellow" else 9))]
        _rng.shuffle(ids)
        by_id = cat["by_id"]
        game["cards"] = [{**quiz._item_card(by_id[i]), "bin": by_id[i]["bin"]} for i in ids[:CHASE_CARDS]]
        game["bins"] = [quiz._bin_card(key) for key in cat["bins"]]
        game["seconds"], game["need"] = CHASE_SECONDS, CHASE_NEED
        game["culprit"] = _suspect(state["who"])
        game["text"] = trf("{name} is running away! Sort {need} things in {seconds} seconds to catch them.",
                           name=game["culprit"]["name"], need=CHASE_NEED, seconds=CHASE_SECONDS)
        lines = [game["text"]]
    if last:
        game["last"] = last
    options = game["options"]
    reply = flows._reply("\n\n".join(p for p in (before, *lines) if p), state, {
        "type": "choice", "options": [o["value"] for o in options] + [STOP],
        "display": {o["value"]: f'{o["emoji"]} {o["name"]}'.strip() for o in options}})
    reply["game"] = game
    return quiz._tag(reply, note=step == "intro")


# ---------- answering ----------

def _picked(message: str, state: dict) -> str | None:
    """The id of the option chosen: a tapped button, its name in any language, or its number."""
    text = message.strip().lower()
    options = _options(state)
    for option in options:
        if text in {option["value"].lower(), option["name"].lower(), f'{option["emoji"]} {option["name"]}'.lower()}:
            return option["id"]
    if state["step"] == "bag" and state["rounds"][state["i"]]["k"] == "sort":
        return quiz._picked_bin(message)  # "blue", "neel", "2"
    if text.isdigit() and 1 <= int(text) <= len(options):
        return options[int(text) - 1]["id"]
    return None


def _solve(state: dict, picked: str) -> tuple[str, dict]:
    """(feedback, result) for one thing from the bag; the notebook gets its clue or a smudge."""
    one = state["rounds"][state["i"]]
    item = quiz.catalogue()["by_id"][one["item"]]
    right = {"sort": item["bin"], "liar": "truth" if one.get("says") == item["bin"] else "lie",
             "imposter": item["id"]}[one["k"]]
    correct = picked == right
    text = quiz._feedback(item, item["bin"] if correct else "")
    if correct:
        text = {"lie": tr("🤥 Caught it lying!"), "truth": tr("😇 Yes, it was honest!")}.get(right, "") + "\n" + text
        if one["k"] == "imposter":
            text = tr("🎭 Imposter found!") + text
        clue = _clue_text(item["id"])
    else:
        clue = tr("Smudged. This clue is lost.")
        state["wrong"].append(item["id"])
    state["got"].append(int(correct))
    state["i"] += 1
    if state["i"] >= len(state["rounds"]):
        state["step"] = "accuse"
    text = text.strip()
    return f'{text}\n\n{"🔍" if correct else "💧"} {clue}', {"correct": correct, "chosen": picked, "right": right,
                                                            "text": text, "clue": clue}


def _accuse(state: dict, sid: str) -> dict:
    s = content()["by_id"][sid]
    said = f'{s["emoji"]} {quiz._text(s["name"])}: "{{}}"'
    if sid == state["who"]:
        state["step"] = "chase"
        text = tr("🚨 Yes! All the clues fit.")
        return _ask(state, text, {"correct": True, "chosen": sid, "right": sid, "text": text})
    state["tries"].append(sid)
    text = said.format(quiz._text(s["alibi"]))
    if len(state["tries"]) < 2:
        text += "\n" + tr("Wrong person! Look at your clues again. One more try.")
        return _ask(state, text, {"correct": False, "chosen": sid, "right": None, "text": text})
    text += "\n" + tr("Wrong again!")
    return _end(state, text, {"correct": False, "chosen": sid, "right": state["who"], "text": text}, caught=None)


def _end(state: dict, before: str, last: dict | None, caught: bool | None) -> dict:
    """caught: True in the chase, False when they got away, None when nobody right was accused."""
    by_id = quiz.catalogue()["by_id"]
    who, found = content()["by_id"][state["who"]], sum(state["got"])
    named = caught is not None
    stars = int(found >= GOOD_EVIDENCE) + int(named) + int(bool(caught))
    name = quiz._text(who["name"])
    if caught:
        title, text = trf("🚔 Case solved! You caught {name}.", name=name), f'"{quiz._text(who["confession"])}"'
    elif named:
        title = trf("🏃 You found the culprit, {name}, but they got away!", name=name)
        text = tr("Only the garbage bag was left behind. At least you sorted it!")
    else:
        title = trf("🌙 The case stays open... It was {name}!", name=name)
        text = tr("They are laughing somewhere. Play again and catch the next one!")
    rank = tr(("🌱 New Detective", "🔎 Junior Detective", "🕵️ Detective", "🏆 Super Detective")[stars])
    score = trf("Clues found: {n} of {total}", n=found, total=len(state["rounds"]))
    game = {"type": "finished", "title": title, "text": text, "stars": stars, "rank": rank, "found": score,
            "caught": bool(caught), "culprit": _suspect(state["who"])}
    lines = [title, text, "⭐" * stars + " " + rank, score]
    missed = [by_id[i] for i in dict.fromkeys(state["wrong"]) if i in by_id]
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
    if state["step"] == "chase":
        result = CHASE_RESULT.fullmatch(message.strip())
        if result:
            return _end(state, "", None, caught=int(result.group(1)) >= CHASE_NEED)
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
        feedback, last = _solve(state, picked)
        return _ask(state, feedback, last)
    if state["step"] == "accuse":
        if picked in state["tries"]:
            return _ask(state, tr("They already proved it was not them."))
        return _accuse(state, picked)
    return _end(state, "", None, caught=False)  # the chase was skipped


def expired() -> dict:
    return {"answer": tr("That game expired. Say \"play bin detective\" to start a new case."),
            "answer_guide": f"flow:{FLOW}:expired", "suggestions": [START_MESSAGE], "suggestion_labels": [tr("New case")]}
