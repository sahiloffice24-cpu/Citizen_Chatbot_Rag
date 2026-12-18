"""Small games on trial (app/arcade.py): what the page is given to play with must be right."""
import asyncio
import random

import pytest

from app import arcade, chat, quiz


def say(message, lang="en"):
    return asyncio.run(chat.process_chat(message, lang=lang))


@pytest.mark.parametrize("kind", list(arcade.START))
def test_each_game_starts_by_its_name_only(kind):
    reply = say(arcade.START[kind])
    assert reply["answer_guide"] == f"arcade:{kind}" and reply["arcade"]["kind"] == kind
    assert "state" not in reply and reply["arcade"]["image"]


@pytest.mark.parametrize("message", ["garbage truck", "what happens if waste is mixed", "there is a garbage monster near my house",
                                     "what happens to my garbage after collection"])
def test_questions_do_not_start_a_game(message):
    assert "arcade" not in say(message)


def test_every_card_has_the_bin_of_the_approved_list():
    by_id = quiz.catalogue()["by_id"]
    for seed in range(60):
        arcade._rng = random.Random(seed)
        for kind in arcade.START:
            game = arcade.start(kind)["arcade"]
            cards = game.get("cards", []) + game.get("scenes", []) + [c for r in game.get("rounds", []) for c in r["cards"]]
            assert cards and all(c["bin"] == by_id[c["id"]]["bin"] and c["where"] and c["why"] for c in cards)


def test_one_imposter_in_every_round():
    for seed in range(200):
        arcade._rng = random.Random(seed)
        rounds = arcade.start("imposter")["arcade"]["rounds"]
        assert [len(r["cards"]) for r in rounds] == list(arcade.SUSPECTS)
        for r in rounds:
            assert [c["id"] for c in r["cards"] if c["bin"] != r["bin"]["id"]] == [r["liar"]]
            assert len({c["id"] for c in r["cards"]}) == len(r["cards"])


@pytest.mark.parametrize("message", ["Play garbage monster", "Play truck rush"])
def test_removed_games_do_not_start(message):
    """Removed on 2026-12-18 until the department approves them."""
    assert "arcade" not in say(message)
    assert message not in arcade.START.values()


def test_every_choice_has_an_ending():
    bins = set(quiz.catalogue()["bins"])
    stories = arcade.content()["stories"]
    assert set(stories) == bins and all(set(s) == bins and all(len(e["pics"]) == 3 for e in s.values()) for s in stories.values())


def test_all_texts_are_in_three_languages():
    def texts(node):
        if isinstance(node, dict) and "en" in node:
            yield node
        elif isinstance(node, (dict, list)):
            for child in node.values() if isinstance(node, dict) else node:
                yield from texts(child)
    found = list(texts(arcade.content()))
    assert len(found) > 40
    for text in found:
        assert text["en"] and text["bn"] and text["hi"] and text["bn"] != text["en"] != text["hi"]
        for gap in ("{n}", "{total}", "{bin}"):
            assert (gap in text["en"]) == (gap in text["bn"]) == (gap in text["hi"]), text["en"]


def test_games_use_the_names_of_the_department_list():
    """Not only the item names: over many games the lines of the list come up too ("Mango peels")."""
    by_id, ids = quiz.catalogue()["by_id"], set()
    for seed in range(100):
        arcade._rng = random.Random(seed)
        for kind in arcade.START:
            game = arcade.start(kind)["arcade"]
            for c in game.get("scenes", []) + [c for r in game.get("rounds", []) for c in r["cards"]]:
                assert c["bin"] == by_id[c["id"]]["bin"] and c["name"]
                ids.add(c["id"])
    assert sum("#" in i for i in ids) > 300 and len({i.partition("#")[0] for i in ids}) > 120
