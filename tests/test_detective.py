"""Bin Detective (app/detective.py): a different case every game, simple to play, next to the unchanged quiz."""
import asyncio
import random

import pytest

from app import chat, detective, flows, quiz


def say(message, state=None, lang="en"):
    return asyncio.run(chat.process_chat(message, state=state, lang=lang))


def play(seed, right=lambda n: True, lang="en", wrong_first=0):
    """One whole game. right(n): whether thing n is sorted correctly; wrong_first: wrong people accused first."""
    detective._rng = random.Random(seed)
    reply, n = say("Play bin detective", lang=lang), 0
    replies = [reply]
    while "state" in reply:
        state, game = flows.read_state(reply["state"]), reply["game"]
        if game["type"] == "intro":
            send = game["options"][0]["value"]
        elif game["type"] == "accuse":
            others = [s for s in state["sus"] if s != state["who"] and s not in state["tries"]]
            wanted = others[0] if len(state["tries"]) < wrong_first else state["who"]
            send = next(o["value"] for o in game["options"] if o["id"] == wanted)
        else:
            item_bin = quiz.catalogue()["by_id"][state["items"][state["i"]]]["bin"]
            send = next(o["value"] for o in game["options"] if (o["id"] == item_bin) == right(n))
            n += 1
        reply = say(send, reply["state"], lang)
        assert reply["game"], send
        replies.append(reply)
    return replies


@pytest.mark.parametrize("message", ["Play bin detective", "bin detective", "detective game", "গোয়েন্দা খেলা", "जासूस खेल"])
def test_it_starts(message):
    assert say(message)["answer_guide"] == "flow:detective:intro"


@pytest.mark.parametrize("message", ["who is the best detective in movies", "detective movie", "waste"])
def test_it_does_not_start(message):
    assert not str(say(message)["answer_guide"]).startswith("flow:detective")


def test_the_old_quiz_still_starts_as_before():
    for message in ("Play waste quiz", "waste sorting game", "quiz"):
        assert say(message)["answer_guide"] == "flow:quiz:question"


def test_every_game_is_a_different_case():
    cases = set()
    for seed in range(200):
        detective._rng = random.Random(seed)
        state = flows.read_state(detective.start()["state"])
        cases.add((state["place"], tuple(sorted(state["sus"])), state["who"]))
    places = {c[0] for c in cases}
    people = {s for c in cases for s in c[1]}
    assert len(cases) > 180 and places == set(detective.content()["place_of"]) and people == set(detective.content()["by_id"])


def test_the_clues_point_to_one_person_and_mix_the_bins():
    data, by_id = detective.content(), quiz.catalogue()["by_id"]
    for seed in range(300):
        detective._rng = random.Random(seed)
        state = flows.read_state(detective.start()["state"])
        assert len(state["sus"]) == detective.SUSPECTS == len(set(state["sus"])) and state["who"] in state["sus"]
        assert len(state["items"]) == detective.THINGS == len({i.partition("#")[0] for i in state["items"]})
        owners = {s for s in state["sus"] for i in state["items"] if i.partition("#")[0] in data["by_id"][s]["items"]}
        assert owners == {state["who"]}
        assert len({by_id[i]["bin"] for i in state["items"]}) >= 2  # not all one colour
        assert len(detective.start()["state"]) < 3000  # the app sends back at most 4000


def test_a_thing_belongs_to_one_person_only():
    items = [i for s in detective.content()["suspects"] for i in s["items"]]
    assert len(items) == len(set(items))


def test_the_screens_are_simple():
    replies = play(1)
    assert [r["game"]["type"] for r in replies] == ["intro", "sort", "sort", "sort", "sort", "accuse", "finished"]
    intro = replies[0]["game"]
    assert len(intro["suspects"]) == 3 and all(s["name"] and s["habit"] for s in intro["suspects"])
    assert [o["id"] for o in replies[1]["game"]["options"]] == list(quiz.catalogue()["bins"])
    assert len(replies[5]["game"]["options"]) == 3


def test_a_perfect_game():
    replies = play(1)
    assert all("🔍" in r["answer"] for r in replies[2:6])
    end = replies[-1]
    assert end["answer_guide"] == "flow:detective:finished" and end["game"]["stars"] == 3
    assert end["game"]["caught"] and "missed" not in end["game"]


def test_wrong_bins_lose_the_clue_and_are_shown_at_the_end():
    replies = play(2, right=lambda n: n > 1)
    assert [c["found"] for c in replies[5]["game"]["clues"]] == [False, False, True, True]
    assert "❓" in replies[2]["answer"]
    end = replies[-1]["game"]
    assert len(end["missed"]) == 2 and end["stars"] == 2
    assert all(m["where"] for m in end["missed"])


def test_no_clue_at_all_still_lets_you_guess():
    replies = play(3, right=lambda n: False)
    assert replies[5]["game"]["clues_title"] == "No clues found. Take a guess!"


def test_accusing_the_wrong_people():
    second = play(4, wrong_first=1)
    assert "One more try" in second[-2]["answer"] and second[-1]["game"]["caught"] and second[-1]["game"]["stars"] == 2
    lost = play(4, wrong_first=2)
    assert "Wrong again" in lost[-1]["answer"] and not lost[-1]["game"]["caught"] and lost[-1]["game"]["stars"] == 1


def test_a_person_already_cleared_cannot_be_picked_again():
    replies = play(5, wrong_first=1)
    accuse = replies[-2]
    out = [o for o in accuse["game"]["options"] if o["out"]]
    assert len(out) == 1
    again = say(out[0]["value"], accuse["state"])
    assert "not them" in again["answer"] and again["game"]["type"] == "accuse"


def test_stopping_expiry_and_another_question():
    first = say("Play bin detective")
    assert say("Stop game", first["state"])["answer_guide"] == "flow:detective:stopped"
    assert say("hello", first["state"])["answer_guide"] == "flow:detective:intro"  # asked again
    assert say("where is the nearest public toilet", first["state"])["answer_guide"] == "toilets_nearest"
    assert say("Open the bag", first["state"][:-3] + "abc")["answer_guide"] == "flow:detective:expired"


@pytest.mark.parametrize("lang", ["bn", "hi"])
def test_everything_is_translated(lang):
    from app import i18n
    for seed, right, wrong in ((1, lambda n: True, 0), (2, lambda n: n % 2 == 0, 1), (3, lambda n: False, 2)):
        for reply in play(seed, right, lang=lang, wrong_first=wrong):
            for line in (reply["answer"] + "\n" + "\n".join(reply.get("input", {}).get("labels", []))).splitlines():
                assert not any(w.isascii() and w.isalpha() and w.lower() in {"the", "is", "you", "bag", "case", "clue", "lost", "stop", "which", "who"}
                               for w in line.split()), line
    data = detective.content()
    texts = [s[k] for s in data["suspects"] for k in ("name", "job", "alibi", "confession")] + [p[k] for p in data["places"] for k in ("title", "text")]
    assert all(t.get(lang) and t[lang] != t["en"] for t in texts)
    assert i18n.tr("New case", lang) != "New case"


def test_every_thing_is_a_known_item():
    data, known = detective.content(), quiz.catalogue()["by_id"]
    for suspect in data["suspects"]:
        assert len(suspect["items"]) >= detective.THINGS
        assert all(i in known for i in suspect["items"]), suspect["id"]
