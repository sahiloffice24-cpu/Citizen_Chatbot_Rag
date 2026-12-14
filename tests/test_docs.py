"""Document passages (app/docs.py, data/rag/doc_passages.json) and their use by the LLM fallback.

Keyword search only (EMBED_ENABLED=false in conftest); no real model is called.
"""
import asyncio
import json
import re

import pytest

from app import chat, docs, llm
from tests.test_llm import fake_llm, fresh_cache, llm_on  # noqa: F401 - fixtures

# Waste questions nothing but the PDFs know about.
ONLY_IN_PDFS = "what is legacy waste"


def say(message):
    return asyncio.run(chat.process_chat(message))


def test_index_is_built_from_the_used_documents_only():
    idx = docs.index()
    assert idx and len(idx["rows"]) > 500
    used = {k for k, d in idx["documents"].items() if d["use"]}
    left_out = {k for k, d in idx["documents"].items() if not d["use"]}
    passages = [row[0] for row in idx["rows"]]
    assert {p["doc"] for p in passages} == used
    assert left_out and all(idx["documents"][k]["reason"] for k in left_out)
    # The superseded 2016 rules and the Nagpur report are left out; the 2026 rules are in once.
    titles = {d["title"]: d["use"] for d in idx["documents"].values()}
    assert titles["Solid Waste Management Rules, 2016 (as amended)"] is False
    assert titles["Nagpur Solid Waste Management Report (Arcadis, 2017)"] is False
    assert sum(t.startswith("Solid Waste Management Rules, 2026") for t in titles) == 1


def test_passages_are_clean_english():
    for passage, _, _ in docs.index()["rows"]:
        text = passage["text"]
        assert not re.search(r"[\u0900-\u0DFF\uf000-\uf8ff\ufffd]", text), passage["id"]
        assert "GAZETTE OF INDIA : EXTRAORDINARY" not in text, passage["id"]
        assert 25 <= len(text.split()) <= 400, passage["id"]
        assert passage["page"] >= 1


def test_index_file_says_how_it_is_made():
    data = json.loads(docs.PATH.read_text(encoding="utf-8"))
    assert "tools/build_doc_index.py" in data["_about"]


@pytest.mark.parametrize("question, words", [
    ("how to dispose sanitary pads", ["sanitary"]),
    ("what is legacy waste", ["legacy"]),
    ("what is a bulk waste generator", ["bulk waste generator"]),
    ("can I compost in a flat balcony", ["compost"]),
])
def test_search_finds_passages_on_the_topic(question, words):
    found = docs.search(question)
    assert found
    assert all(w in found[0][1]["text"].lower() for w in words)


@pytest.mark.parametrize("question", ["cricket score today", "what is the punishment for murder",
                                      "best biryani in kolkata", "waste", "hello", ""])
def test_search_finds_nothing_off_topic(question):
    assert docs.search(question) == []


def test_search_takes_at_most_two_passages_from_one_document():
    found = docs.search("segregate wet and dry waste at source", limit=6)
    docs_seen = [p["doc"] for _, p in found]
    assert all(docs_seen.count(d) <= docs.PER_DOCUMENT for d in docs_seen)


def test_context_adds_passages_as_background_without_bins():
    ctx = llm.context(ONLY_IN_PDFS)
    passages = [d for d in ctx if d["key"].startswith("doc:")]
    assert 1 <= len(passages) <= llm.MAX_PASSAGES
    assert all(d["bins"] == set() for d in passages)
    assert all(d["text"].startswith("Background passage") for d in passages)
    assert all("PDF page" in d["label"] for d in passages)


def test_off_topic_still_never_reaches_the_model(llm_on, fake_llm):
    say("cricket score today")
    assert fake_llm.prompts == []


def test_question_only_the_pdfs_answer_goes_to_the_model(llm_on, fake_llm):
    fake_llm.reply = {"answer": "Legacy waste is old waste that has piled up at dump sites over the years.",
                      "used": ["D1"], "bins": []}
    reply = say(ONLY_IN_PDFS)
    assert reply["answer_guide"] == llm.GUIDE
    assert reply["answer"].startswith("Legacy waste")
    assert "PDF page" in reply["source"]
    system, user = fake_llm.prompts[0]
    assert "Background passage" in user and "background passage" in system


def test_a_bin_named_only_by_a_passage_is_thrown_away(llm_on, fake_llm):
    fake_llm.reply = {"answer": "Put legacy waste in the blue bin.", "used": ["D1"], "bins": ["blue"]}
    reply = say(ONLY_IN_PDFS)
    assert reply["answer_guide"] != llm.GUIDE


def test_without_the_index_the_llm_uses_the_faq_only(monkeypatch, tmp_path):
    monkeypatch.setattr(docs, "PATH", tmp_path / "missing.json")
    assert docs.search("what is legacy waste") == []
    assert all(not d["key"].startswith("doc:") for d in llm.context("how do I compost at home"))


def test_strict_search_keeps_only_passages_both_rankings_found(monkeypatch):
    first = {}
    for passage, _, _ in docs.index()["rows"]:
        first.setdefault(passage["doc"], passage)
    a, b, c = list(first.values())[:3]  # three documents, so the per-document limit plays no part
    monkeypatch.setattr(docs, "keyword_rank", lambda m: [(9.0, a), (8.0, b)])
    monkeypatch.setattr(docs, "meaning_rank", lambda m: [(0.9, b), (0.88, c)])
    monkeypatch.setattr(docs, "_vectors", (0, None))
    monkeypatch.setattr(docs.embed, "ready", lambda: True)
    assert [p["id"] for _, p in docs.search("anything", strict=True)] == [b["id"]]
    # Not strict: all three, the one both found first.
    assert [p["id"] for _, p in docs.search("anything")][0] == b["id"]
    assert {p["id"] for _, p in docs.search("anything")} == {a["id"], b["id"], c["id"]}
