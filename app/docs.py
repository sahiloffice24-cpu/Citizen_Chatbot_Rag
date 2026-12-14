"""Search the waste PDFs (data/rag/doc_passages.json, built by tools/build_doc_index.py).

Two rankings, merged: BM25 keywords over short page passages (with the waste FAQ's word
handling, app/faq.py: filler words, synonyms, endings), and, when the meaning model is
loaded (app/embed.py), similarity by meaning, so "bury banana peel" also finds passages
about composting kitchen waste in a pit. Used only by the LLM fallback
(app/llm.py), to give the model background next to the FAQ entries and waste items.
Passages are never shown to citizens as they are.

A passage is returned only when it shares enough of the question's topic words or is
close enough in meaning, so a question about something else ("cricket score") finds
nothing and the model is not asked.

The passage vectors are made once (about a minute on a CPU, at server start in the
background) and kept in models/cache/ until the passages change.
"""
import hashlib
import json
import logging
import math
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import embed, faq

log = logging.getLogger(__name__)
PATH = Path(__file__).resolve().parent.parent / "data" / "rag" / "doc_passages.json"

K1, B = 1.5, 0.75   # BM25
MIN_COVERAGE = 0.6  # share of the question's topic words (weighted by rarity) a passage must contain
MIN_SHARED = 2      # topic words a passage must share, when the question has two or more
PER_DOCUMENT = 2    # passages from one document, so one long document does not crowd out the rest
# By meaning (multilingual-e5-small, query against passage). Similarity alone cannot tell
# topics apart (on 2026-12-14: "price of petrol" 0.88, "bury banana peel" 0.84), so a
# passage found by meaning must also share a topic word with the question.
MEANING_MIN = 0.84
RRF_K = 60          # reciprocal rank fusion of the two rankings
CANDIDATES = 20     # from each ranking
PASSAGE_TOKENS = 256


def _topic(words: list[str]) -> list[str]:
    """The question's topic words: "waste", "home" and other general words cannot pick a passage."""
    return [w for w in dict.fromkeys(words) if w not in faq.GENERIC]


@lru_cache(maxsize=2)
def _load(mtime: float) -> dict:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    rows, df = [], Counter()
    for passage in data["passages"]:
        terms = Counter(faq._words(passage["text"]))
        rows.append((passage, terms, sum(terms.values())))
        df.update(terms.keys())
    n = len(rows) or 1
    idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
    avg = sum(r[2] for r in rows) / n
    return {"rows": rows, "idf": idf, "avg": avg, "documents": data.get("documents", {})}


def index() -> dict | None:
    """The passage index, or None if it has not been built (then the LLM uses the FAQ only)."""
    try:
        return _load(PATH.stat().st_mtime)
    except (OSError, ValueError, KeyError):
        return None


def document(doc_id: str) -> dict:
    idx = index()
    return (idx or {}).get("documents", {}).get(doc_id, {})


def keyword_rank(message: str) -> list[tuple[float, dict]]:
    """Passages sharing enough of the question's topic words, by BM25, best first."""
    idx = index()
    topic = _topic(faq._words(message))
    if not idx or not topic:
        return []
    idf = idx["idf"]
    known = [w for w in topic if w in idf]
    weight_all = sum(idf.get(w, max(idf.values(), default=1.0)) for w in topic)  # unknown words count as rare
    need_shared = min(MIN_SHARED, len(topic))
    scored = []
    for passage, terms, length in idx["rows"]:
        shared = [w for w in known if w in terms]
        if len(shared) < need_shared or sum(idf[w] for w in shared) / weight_all < MIN_COVERAGE:
            continue
        norm = K1 * (1 - B + B * length / idx["avg"])
        score = sum(idf[w] * terms[w] * (K1 + 1) / (terms[w] + norm) for w in shared)
        scored.append((score, passage))
    scored.sort(key=lambda p: p[0], reverse=True)
    return scored[:CANDIDATES]


_vectors = None  # (passages file mtime, tensor) once made


def _cache_file(idx: dict) -> Path:
    texts = json.dumps([p["text"] for p, _, _ in idx["rows"]] + [str(embed.model_dir())], ensure_ascii=False)
    return embed.CACHE_DIR / f"passages-{hashlib.sha256(texts.encode()).hexdigest()[:16]}.pt"


def warm_up() -> None:
    """Vectors for every passage, from models/cache/ or made now (server start, background)."""
    global _vectors
    idx = index()
    if not idx or not embed.available():
        return
    import torch
    try:
        stamp = PATH.stat().st_mtime
        cache = _cache_file(idx)
        if cache.exists():
            vectors = torch.load(cache, weights_only=True)  # plain numbers only
        else:
            log.info("Making vectors for %d document passages (once)...", len(idx["rows"]))
            vectors = embed.encode([p["text"] for p, _, _ in idx["rows"]], prefix="passage: ",
                                   max_length=PASSAGE_TOKENS)
            cache.parent.mkdir(parents=True, exist_ok=True)
            for old in cache.parent.glob("passages-*.pt"):
                old.unlink(missing_ok=True)
            torch.save(vectors, cache)
        _vectors = (stamp, vectors)
    except Exception as error:  # noqa: BLE001 - keyword search alone still works
        log.warning("Document passages by meaning are off: %s: %s", type(error).__name__, error)


def meaning_rank(message: str) -> list[tuple[float, dict]]:
    """Passages close in meaning to the question, best first (empty until warm_up has run)."""
    idx = index()
    if not idx or _vectors is None or not embed.ready() or _vectors[0] != PATH.stat().st_mtime:
        return []
    topic = set(_topic(faq._words(message)))
    if not topic:
        return []
    scores = (_vectors[1] @ embed.encode([message])[0]).tolist()
    ranked = sorted(zip(scores, idx["rows"]), key=lambda p: p[0], reverse=True)
    return [(s, row[0]) for s, row in ranked[:CANDIDATES] if s >= MEANING_MIN and topic & row[1].keys()]


def search(message: str, limit: int = 3, strict: bool = False) -> list[tuple[float, dict]]:
    """The passages closest to the question, best first, as (fused score, passage).

    strict: only passages both rankings found, for a question nothing else in our waste
    knowledge recognised ("who is the prime minister" shares words with a passage that
    names him, but is not close in meaning). Without the meaning model, keywords alone."""
    if not message.strip():
        return []
    rankings = [keyword_rank(message), meaning_rank(message)]
    fused: dict[str, list] = {}
    for ranking in rankings:
        for rank, (_, passage) in enumerate(ranking):
            entry = fused.setdefault(passage["id"], [0.0, passage, 0])
            entry[0] += 1 / (RRF_K + rank + 1)
            entry[2] += 1
    if strict and _vectors is not None and embed.ready():
        fused = {k: e for k, e in fused.items() if e[2] == len(rankings)}
    out, per_doc = [], Counter()
    for score, passage, _ in sorted(fused.values(), key=lambda e: e[0], reverse=True):
        if per_doc[passage["doc"]] < PER_DOCUMENT:
            out.append((score, passage))
            per_doc[passage["doc"]] += 1
        if len(out) == limit:
            break
    return out
