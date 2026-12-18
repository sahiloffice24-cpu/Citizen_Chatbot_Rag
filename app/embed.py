"""Matching by meaning (embeddings), as a helper to the keyword matcher.

A small multilingual model (intfloat/multilingual-e5-small, MIT licence) runs on this
server: no API key, no cost per question, and questions never leave the server. It turns
every stored question (app guides, waste FAQ, waste items and categories) into a vector
once; each citizen question is compared with them by meaning, so "chicken leftovers"
finds the meat answer and "washroom nearby" finds toilets.

Keyword matching stays in charge (app/chat.py decides). This module only ranks.
If the model or torch is missing, or EMBED_ENABLED=false, everything still works:
available() is False and the chatbot uses keyword matching alone.

Safety: the model is read only from the local folder, never downloaded here (the
Hugging Face libraries are put in offline mode, telemetry off). It is loaded only if
every file matches the SHA-256 pinned in data/embed_model.json, only in the
safetensors format (numbers only, cannot run code), and never with remote code.
Any check failing: the model is not used, and the reason is logged.
"""
import asyncio
import hashlib
import json
import logging
import os
import threading
from functools import lru_cache
from pathlib import Path

# Before transformers or huggingface_hub is imported: never contact the internet at runtime.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = ROOT / "models" / "multilingual-e5-small"
CACHE_DIR = ROOT / "models" / "cache"
MANIFEST = ROOT / "data" / "embed_model.json"

log = logging.getLogger(__name__)
_lock = threading.Lock()
_model = None  # (tokenizer, model) once loaded; False if it cannot be loaded
problem = ""   # why the model is not used, if it is not


def enabled() -> bool:
    return os.getenv("EMBED_ENABLED", "true").strip().lower() not in ("false", "0", "no", "off")


def model_dir() -> Path:
    return Path(os.getenv("EMBED_MODEL_DIR", str(DEFAULT_MODEL)))


def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path: Path) -> list[str]:
    """Problems with the model files in this folder (empty = every file is the pinned one)."""
    problems = []
    for name, expected in manifest()["files"].items():
        file = path / name
        if not file.is_file():
            problems.append(f"{name} is missing")
        elif sha256(file) != expected:
            problems.append(f"{name} does not match the pinned checksum")
    return problems


def _load_model():
    global _model, problem
    with _lock:
        if _model is None:
            path = model_dir()
            try:
                problems = verify(path)
                if problems:
                    raise ValueError("; ".join(problems))
                import torch  # noqa: F401
                from transformers import AutoModel, AutoTokenizer
                tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
                model = AutoModel.from_pretrained(path, local_files_only=True, use_safetensors=True,
                                                  trust_remote_code=False)
                model.eval()
                _model = (tokenizer, model)
            except Exception as error:  # no torch, missing or changed files: keyword matching alone
                problem = f"{type(error).__name__}: {error}"
                log.warning("Matching by meaning is off (keyword matching only). Model %s: %s", path, problem)
                _model = False
    return _model


def available() -> bool:
    return enabled() and bool(_load_model())


def encode(texts: list[str], prefix: str = "query: ", max_length: int = 64):
    """Unit vectors for these texts. e5: a question or short text is a "query: ...";
    a document passage is a "passage: ..." (app/docs.py), with room for more words."""
    import torch
    tokenizer, model = _load_model()
    out = []
    with torch.inference_mode():
        for start in range(0, len(texts), 64):
            batch = tokenizer([prefix + t for t in texts[start:start + 64]], padding=True,
                              truncation=True, max_length=max_length, return_tensors="pt")
            hidden = model(**batch).last_hidden_state
            mask = batch["attention_mask"].unsqueeze(-1).float()
            vectors = (hidden * mask).sum(1) / mask.sum(1)  # mean of the word vectors
            out.append(torch.nn.functional.normalize(vectors, dim=-1))
    return torch.cat(out)


# ---------- what can be matched ----------

def targets() -> list[tuple[str, str]]:
    """(text, target) for every stored question. A target is an answer_guide value:
    a guide id, "faq:<id>", "iec:item:<id>", "iec:category:<key>" or "iec:segregation"."""
    from . import faq, iec, rag
    pairs = []
    for guide in rag.load_guides():
        pairs += [(ex, guide["id"]) for ex in guide.get("examples", [])]
    kb = faq.knowledge()
    for entry in kb.get("entries", []):
        pairs += [(q, f"faq:{entry['id']}") for q in entry["questions"]]
    cat = iec.catalogue()
    for item in cat["items"]:
        names = [item["name"]["en"]] + list(item.get("aliases", []))
        pairs += [(f"Where do I throw {n}?", f"iec:item:{item['id']}") for n in names]
    for key, category in cat["categories"].items():
        title = category["title"]["en"]
        pairs += [(f"What is {title.lower()}?", f"iec:category:{key}"), (f"Which waste is {title.lower()}?", f"iec:category:{key}")]
    pairs += [(q, "iec:segregation") for q in (
        "How do I segregate my waste?", "How should I separate waste at home?", "How many bins do I need?")]
    return pairs


@lru_cache(maxsize=1)
def _index(fingerprint: str):
    """Vectors for all stored questions, cached on disk until a question changes."""
    import torch
    pairs = targets()
    cache = CACHE_DIR / f"index-{fingerprint}.pt"
    if cache.exists():
        vectors = torch.load(cache, weights_only=True)  # plain numbers only
    else:
        vectors = encode([t for t, _ in pairs])
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for old in CACHE_DIR.glob("index-*.pt"):
            old.unlink(missing_ok=True)
        torch.save(vectors, cache)
    return pairs, vectors


def _fingerprint() -> str:
    data = json.dumps([targets(), str(model_dir())], ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()[:16]


_last_fingerprint: tuple[tuple, str] | None = None


def _current() -> str:
    """The fingerprint, recomputed only when a knowledge file changed."""
    global _last_fingerprint
    from . import faq, iec, rag
    stamp = (id(rag.knowledge()), id(faq.knowledge()), id(iec.catalogue()))
    if _last_fingerprint is None or _last_fingerprint[0] != stamp:
        _last_fingerprint = (stamp, _fingerprint())
    return _last_fingerprint[1]


_warm = False


def warm_up() -> None:
    """Load the model and the stored-question vectors (at server start, in the background)."""
    global _warm
    if available():
        _index(_current())
        _warm = True
        from . import docs
        docs.warm_up()  # the PDF passages, for the LLM fallback


def ready() -> bool:
    """Loaded and on. Until then questions are answered by keyword matching alone,
    so nobody waits while the model loads."""
    return _warm and enabled()


def rank(message: str, limit: int | None = 5) -> list[tuple[float, str, str]]:
    """Best matches by meaning: (similarity, target, closest stored question), one per target."""
    if not available() or not message.strip():
        return []
    ranked = _ranked(message, _current())
    return list(ranked[:limit] if limit else ranked)


async def rank_async(message: str, limit: int | None = 5) -> list[tuple[float, str, str]]:
    """rank() in a worker thread: the model takes CPU time, and meanwhile this server
    process goes on answering other people (measured: at 50 people at once, the slowest
    reply fell from about 6 s, when the model ran on the request loop)."""
    return await asyncio.to_thread(rank, message, limit)


@lru_cache(maxsize=256)
def _ranked(message: str, fingerprint: str) -> tuple[tuple[float, str, str], ...]:
    """The full ranking, kept for recent messages: one question can be ranked more than once
    (meaning check, then "did you mean"), and the model then runs only once."""
    pairs, vectors = _index(fingerprint)
    scores = (vectors @ encode([message])[0]).tolist()
    best: dict[str, tuple[float, str]] = {}
    for score, (text, target) in zip(scores, pairs):
        if score > best.get(target, (-1.0, ""))[0]:
            best[target] = (score, text)
    return tuple(sorted(((s, t, txt) for t, (s, txt) in best.items()), reverse=True))


# ---------- deciding (keyword matching stays in charge) ----------
# Tuned on tests/eval_questions.py DEV for multilingual-e5-small (its similarities sit
# between about 0.8 and 1.0). A different model needs new values: run tools/eval_matching.
ANSWER_MIN = 0.92    # keyword unsure: answer by meaning from here...
ANSWER_GAP = 0.02    # ...if the best is this far ahead of the second
ASK_MIN = 0.91       # below this, meaning is ignored (off-topic questions score about 0.80-0.88)
KEEP_WITHIN = 0.01   # keyword answer kept when meaning rates it about as high as its own best
OVERRIDE_MIN = 0.93  # replace a keyword answer only from here...
OVERRIDE_GAP = 0.01  # ...and this far ahead of the second
UNSURE = {"not_understood", "faq:did_you_mean", "did_you_mean", "out_of_scope"}
PROTECTED = {"report_problem", "register_complaint"}  # a complaint is never replaced, only asked about


def decide(keyword: str | None, ranked: list[tuple[float, str, str]]) -> tuple[str, list[str]]:
    """What to do with the keyword answer, given the meaning ranking (best first):
    ("keep", []), ("answer", [target]) or ("ask", [targets to offer])."""
    if len(ranked) < 2:
        return "keep", []
    best, top = ranked[0][0], ranked[0][1]
    gap = best - ranked[1][0]
    scores = {t: s for s, t, _ in ranked}
    offer = [t for s, t, _ in ranked[:3] if s >= ASK_MIN]
    if keyword in UNSURE or keyword is None:
        if best >= ANSWER_MIN and gap >= ANSWER_GAP:
            return "answer", [top]
        return ("ask", offer) if best >= ASK_MIN else ("keep", [])
    if keyword == top or keyword not in scores or best - scores[keyword] <= KEEP_WITHIN:
        return "keep", []
    if best >= OVERRIDE_MIN and gap >= OVERRIDE_GAP and keyword not in PROTECTED:
        return "answer", [top]
    if best >= ASK_MIN:
        return "ask", [top, keyword] + [t for t in offer if t not in (top, keyword)][:1]
    return "keep", []
