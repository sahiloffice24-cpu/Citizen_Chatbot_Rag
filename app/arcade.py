"""Small waste games, on trial: Garbage Monster, Truck Rush, Imposter, What happens next.

They are fast, so they are played on the page itself (app/static/index.html, "small games"): the server
sends a shuffled deck once, with the right bin and reason of every item, in the reply's `arcade` object.
There is no `state`: nothing has to be sent back, and typing a question simply ends the game. An app that
does not draw `arcade` shows the text and the button of the normal quiz.

Items, bins and reasons are the quiz's (app/quiz.py, not changed); the jokes are in data/iec/arcade.json.
"""
import json
import random
import re
from functools import lru_cache
from pathlib import Path

from . import quiz
from .i18n import tr

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "iec" / "arcade.json"
START = {"monster": "Play garbage monster", "truck": "Play truck rush", "imposter": "Play imposter",
         "rewind": "Play what happens next"}
NAMES = re.compile(r"(?:(?:play|start)\s+)?(?:the\s+)?(garbage monster|truck rush|imposter|what happens next)(?:\s+game)?")
KIND = {START[k][5:]: k for k in START}
DECK = 60             # monster and truck: more than one game can use
SUSPECTS = (4, 4, 6, 6, 9)   # imposter: things shown in each round
SCENES = ("green", "blue", "red", "yellow")   # what happens next: one item of every bin

_rng = random.Random()  # tests replace this with a seeded one


@lru_cache(maxsize=2)
def _load(mtime: float) -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def content() -> dict:
    return _load(DATA_PATH.stat().st_mtime)


def game_asked(message: str) -> str | None:
    """"Play garbage monster" -> "monster". Only the game's own name starts it."""
    found = NAMES.fullmatch(re.sub(r"[^a-z ]", "", message.lower()).strip())
    return KIND[found.group(1)] if found else None


# "Play games", "খেলা খেলুন", "game khelna hai": the games menu (the "Play games" welcome button, typed).
MENU_WORDS = {"game", "games", "gaming", "play", "khel", "khela", "khelbo", "khelna", "khelte", "khelun", "kheli",
              "খেলা", "খেলব", "খেলি", "খেলতে", "খেলুন", "খেলবো", "গেম", "গেমস", "খেলার",
              "खेल", "खेलना", "खेलें", "खेलो", "खेलने", "गेम", "गेम्स"}
MENU_EXTRA = {"show", "list", "which", "what", "all", "your", "any", "some", "games", "kon", "kaun", "kya", "konsa", "kaunsa",
              "dekhao", "dikhao", "for", "with", "you", "kheli", "ke", "liye", "jonno", "ache", "acche", "hain", "kono",
              "কী", "কি", "কোন", "কোনো", "দেখান", "দেখাও", "জন্য", "আছে", "সব",
              "कौन", "कौनसा", "कौन-सा", "क्या", "दिखाओ", "दिखाएं", "लिए", "के", "हैं", "सब", "कोई"}


def menu_asked(message: str) -> bool:
    """Only game words and words such a request uses: "play games", "খেলা খেলুন", "कौन से गेम हैं"."""
    words = set(quiz.WORD.findall(message.lower()))
    return bool(words & MENU_WORDS) and not (words - MENU_WORDS - MENU_EXTRA - quiz.PLAY_WORDS)


def menu() -> dict:
    """The games, as chips: what the "Play games" button shows."""
    from .questions import GAMES
    return {"answer": tr("Which game do you want to play?"), "answer_guide": "games_menu",
            "suggestions": list(GAMES), "suggestion_labels": [tr(g) for g in GAMES]}


def _texts(block: dict) -> dict:
    """A block of texts in the reply language."""
    return {k: [quiz._text(t) for t in v] if isinstance(v, list) else quiz._text(v) for k, v in block.items()}


def _pools() -> dict[str, list[dict]]:
    """Items by bin, without the ones wrapped separately (pads, diapers): nothing to joke about."""
    cat, out = quiz.catalogue(), {}
    for item in cat["items"]:
        if not cat["categories"].get(item["category"], {}).get("wrapped"):
            out.setdefault(item["bin"], []).append(item)
    return out


def _card(item: dict) -> dict:
    return {**quiz._item_card(item), "bin": item["bin"], "where": quiz._where(item), "why": quiz._text(quiz.why_of(item))}


def _deck() -> list[dict]:
    """The bins mixed evenly, so tapping one colour all the time does not win; the few yellow items less often."""
    pools = {b: _rng.sample(items, len(items)) for b, items in _pools().items()}
    chosen: list[dict] = []
    while len(chosen) < DECK and sum(1 for p in pools.values() if p) > 1:
        four = [b for b in pools if pools[b] and (b != "yellow" or len(chosen) % 6 < 3)]
        _rng.shuffle(four)
        chosen += [pools[b].pop() for b in four]
    return [_card(i) for i in chosen[:DECK]]


def _imposter_rounds() -> list[dict]:
    pools, rounds, used = _pools(), [], set()
    for size in SUSPECTS:
        home = _rng.choice([b for b in pools if b != "yellow"])
        liar = _rng.choice([i for b, items in pools.items() if b != home for i in items if i["id"] not in used])
        honest = _rng.sample([i for i in pools[home] if i["id"] not in used], size - 1)
        used |= {i["id"] for i in (liar, *honest)}
        shown = [liar, *honest]
        _rng.shuffle(shown)
        rounds.append({"bin": quiz._bin_card(home), "liar": liar["id"], "cards": [_card(i) for i in shown]})
    return rounds


def start(kind: str) -> dict:
    data = content()
    texts = {**_texts(data["shared"]), **_texts(data[kind])}
    game: dict = {"kind": kind, "t": texts, "again": START[kind], "bins": [quiz._bin_card(b) for b in quiz.catalogue()["bins"]],
                  "image": quiz.picture("games", kind)}
    if kind == "imposter":
        game["rounds"] = _imposter_rounds()
    elif kind == "rewind":
        pools = _pools()
        scenes = [_rng.choice(pools[b]) for b in SCENES]
        _rng.shuffle(scenes)
        game["scenes"] = [{**_card(i), "endings": {b: {"pics": e["pics"], "text": quiz._text(e["text"])}
                                                  for b, e in data["stories"][i["bin"]].items()}} for i in scenes]
    else:
        game["cards"] = _deck()
    return quiz._tag({"answer": texts["title"] + "\n\n" + texts["how"], "answer_guide": f"arcade:{kind}", "arcade": game,
                      "suggestions": [quiz.START_MESSAGE], "suggestion_labels": [tr("Play quiz")]}, note=True)
