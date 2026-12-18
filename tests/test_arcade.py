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


def test_tapping_one_bin_all_the_time_does_not_win():
    cards = arcade.start("truck")["arcade"]["cards"]
    assert len(cards) >= 40 and max(sum(c["bin"] == b for c in cards) for b in quiz.catalogue()["bins"]) < len(cards) / 2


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
    assert len(found) > 50
    for text in found:
        assert text["en"] and text["bn"] and text["hi"] and text["bn"] != text["en"] != text["hi"]
        for gap in ("{n}", "{total}", "{bin}"):
            assert (gap in text["en"]) == (gap in text["bn"]) == (gap in text["hi"]), text["en"]
