"""LLM fallback: the last step, used only when nothing else understood the question.

Order of answering (app/chat.py): flows and quiz -> QA engine (answer_guides) -> waste
FAQ and waste items (RAG) -> matching by meaning -> **this** -> the "Did you mean" question.

Rules (see README, "LLM fallback"):
  * Off unless LLM_ENABLED=true, LLM_WRITE_ANSWERS=true and LLM_PROVIDER, LLM_API_KEY and LLM_MODEL are set.
    Off, the chatbot behaves exactly as before.
  * Grounded: the model sees only the few waste FAQ entries, waste items and categories
    closest to the question, and a few passages of our waste PDFs (app/docs.py, marked as
    background), and must answer from them or say NO_ANSWER.
  * No documents close to the question: the model is not called at all.
  * Waste management only. Complaints, registrations and live data never come here.
  * 4-bin scheme only: an answer naming another bin colour, or a bin the documents it
    used do not give, is thrown away.
  * No sources, document names or rule numbers in the answer (shown only with ?debug=1).
  * Long numbers and e-mail addresses are masked before sending; the profile is never sent.
  * Any failure (no key, timeout, error, refusal, unreadable reply) returns None, and the
    citizen gets today's "Did you mean" question instead.
"""
import asyncio
import json
import logging
import os
import re
import time
from collections import OrderedDict
from pathlib import Path

import httpx
from dotenv import dotenv_values

from . import docs, embed, faq, iec
from .i18n import get_lang, tr

ROOT = Path(__file__).resolve().parent.parent
GUIDE = "llm_fallback"
# Replies the LLM may replace: nothing else understood the question. An off-topic question
# ("cricket") has no waste documents close to it, so the model is never asked about it.
FALLBACK_FOR = {"not_understood", "out_of_scope"}
NO_ANSWER = "NO_ANSWER"
NOTE = "This answer was written automatically from our waste guidance and is not yet approved by the department."
PROVIDERS = {"anthropic", "openai", "azure"}
LANG_NAMES = {"en": "English", "bn": "Bengali", "hi": "Hindi"}

MAX_DOCS = 6          # documents sent with one question
MAX_ITEMS = 3
MAX_FAQ = 3
MAX_PASSAGES = 3      # PDF passages sent as background, on top of MAX_DOCS
FAQ_MIN = 0.25        # weakest FAQ match still sent as context
ITEM_MIN = 0.5        # share of an item's name words the question must contain
MAX_QUESTION = 500    # characters of the citizen's question sent
MAX_ANSWER = 1200     # longer replies are thrown away
CACHE_SIZE = 256

_BIN_TOKENS = set(iec.BIN_WORDS) | {"bin", "bins", "container"}
_OTHER_COLOURS = {"black", "white", "grey", "gray", "brown", "orange", "purple", "pink", "kalo", "kala", "kaala",
                  "safed", "কালো", "সাদা", "ধূসর", "বাদামি", "কমলা", "काला", "काले", "सफ़ेद", "सफेद", "भूरा", "नारंगी"}
_LEAK = re.compile(r"\bD\d+\b|\brule\s*\d|\bSWM\b|\bSBM|MoHUA|NITI|guidebook|\bsource\b", re.I)

_cache: "OrderedDict[tuple[str, str], dict | None]" = OrderedDict()


# ---------- settings ----------

def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_mtime() -> float:
    try:
        return ENV_PATH.stat().st_mtime
    except OSError:
        return 0.0


# The on/off switch works without a restart: "value" is LLM_ENABLED from .env once the file was saved
# after the server started, None before that (then the value read at the start counts).
ENV_PATH = ROOT / ".env"
_switch = {"mtime": _env_mtime(), "value": None}


def _enabled_setting() -> str:
    mtime = _env_mtime()
    if mtime and mtime != _switch["mtime"]:
        try:
            value = dotenv_values(ENV_PATH).get("LLM_ENABLED")
        except (OSError, UnicodeError):
            value = None  # being saved right now: read it at the next question
        else:
            _switch["mtime"] = mtime
        if value is not None and value.strip() != _switch["value"]:
            _switch["value"] = value.strip()
            logging.getLogger("uvicorn.error").info("LLM_ENABLED is now %s", _switch["value"] or "empty (off)")
    return _env("LLM_ENABLED", "false") if _switch["value"] is None else _switch["value"]


def settings() -> dict:
    return {
        "enabled": _enabled_setting().lower() in {"1", "true", "yes", "on"},
        "provider": _env("LLM_PROVIDER").lower(),
        "api_key": _env("LLM_API_KEY"),
        "model": _env("LLM_MODEL"),
        "base_url": _env("LLM_BASE_URL"),
        "temperature": _env("LLM_TEMPERATURE", "0"),
        "max_tokens": int(_env("LLM_MAX_TOKENS", "1024") or 1024),
        "effort": _env("LLM_EFFORT", "low"),
        "timeout": float(_env("LLM_TIMEOUT_SECONDS", "8") or 8),
    }


def enabled() -> bool:
    s = settings()
    return s["enabled"] and s["provider"] in PROVIDERS and bool(s["api_key"]) and bool(s["model"])


def writes_answers() -> bool:
    """LLM_WRITE_ANSWERS: whether the model may also write an answer from our documents (this file).
    Off by default: it then only picks one of our stored answers (app/ai_check.py)."""
    return enabled() and _env("LLM_WRITE_ANSWERS", "false").lower() in {"1", "true", "yes", "on"}


def log_path() -> str:
    """LLM_LOG_PATH; empty = logging off."""
    return _env("LLM_LOG_PATH", str(ROOT / "logs" / "llm_answers.jsonl"))


def _log(event: dict) -> None:
    path = log_path()
    if not path:
        return
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "lang": get_lang(), **event}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # logging must never break an answer


def mask(text: str) -> str:
    """Phone, Aadhaar and account numbers and e-mail addresses are never sent or kept."""
    text = re.sub(r"\S+@\S+", "#", text.strip())
    text = re.sub(r"\d(?:[\s.()-]{0,2}\d){6,}", "#", text)  # a number typed in groups: "987 654 3210"
    return re.sub(r"\d{4,}", "#", text)[:MAX_QUESTION]


# ---------- finding the documents (retrieval) ----------

def _en(value) -> str:
    if isinstance(value, dict):
        return value.get("en", "")
    return value or ""


def _bin_label(category: dict) -> str:
    b = iec.catalogue()["bins"].get(category.get("bin"), {})
    # No household bin (construction waste): where it goes instead.
    label = _en(b.get("name")) or _en(category.get("where")) or category.get("bin") or ""
    return f"{label}, wrapped separately" if category.get("wrapped") else label


def _category_doc(key: str) -> dict | None:
    category = iec.catalogue()["categories"].get(key)
    if not category:
        return None
    lines = [f"Waste category: {_en(category['title'])}", f"Bin: {_bin_label(category)}"]
    lines += [f"{label}: {_en(category[f])}" for f, label in (("what", "What"), ("how", "How"), ("why", "Why"))
              if _en(category.get(f))]
    return {"key": f"iec:category:{key}", "text": "\n".join(lines), "bins": {category.get("bin")}}


def _item_doc(item: dict) -> dict | None:
    category = iec.catalogue()["categories"].get(item.get("category"))
    if not category:
        return None
    lines = [f"Item: {_en(item['name'])}", f"Bin: {_bin_label(category)} ({_en(category['title'])})"]
    if _en(item.get("why")):
        lines.append(f"Why: {_en(item['why'])}")
    if _en(category.get("how")):
        lines.append(f"How: {_en(category['how'])}")
    if item.get("banned"):
        lines.append("This single-use plastic item is banned.")
    return {"key": f"iec:item:{item['id']}", "text": "\n".join(lines), "bins": {category.get("bin")}}


def _faq_doc(entry: dict) -> dict | None:
    if entry.get("audience") == "official" or not _en(entry.get("answer")):
        return None
    lines = [f"Question: {entry['questions'][0]}", f"Answer: {_en(entry['answer'])}"]
    if _en(entry.get("citizen_action")):
        lines.append(f"What the citizen can do: {_en(entry['citizen_action'])}")
    bins = set()
    category = iec.catalogue()["categories"].get(entry.get("waste_category") or "")
    if category:
        lines.append(f"Bin: {_bin_label(category)}")
        bins.add(category.get("bin"))
    return {"key": f"faq:{entry['id']}", "text": "\n".join(lines), "bins": bins,
            "question": entry["questions"][0]}


def _passage_doc(passage: dict) -> dict:
    # No bins: a bin named only by a passage is thrown away (the PDFs also describe other
    # cities' 2- and 3-bin schemes). No title: the answer must not name documents.
    title = docs.document(passage["doc"]).get("title", passage["doc"])
    return {"key": f"doc:{passage['id']}", "bins": set(), "label": f"{title}, PDF page {passage['page']}",
            "text": f"Background passage from national waste guidance (not specific to this city):\n{passage['text']}"}


def _items_for(message: str) -> list[dict]:
    cat = iec.catalogue()
    words = set(iec._content(iec._tokens(message)))
    if not words:
        return []
    scored: dict[str, tuple[float, dict]] = {}
    for key, item in cat["index"].items():
        if not key:
            continue
        shared = words & set(key)
        if not any(len(w) >= 4 for w in shared):
            continue  # "can I…" is not a tin can
        share = len(shared) / len(key)
        if share >= ITEM_MIN and share > scored.get(item["id"], (0.0, None))[0]:
            scored[item["id"]] = (share, item)
    return [item for _, item in sorted(scored.values(), key=lambda p: p[0], reverse=True)[:MAX_ITEMS]]


def context(message: str) -> list[dict]:
    """The documents closest to the question, best first. Empty = the model is not asked."""
    kb = faq.knowledge() or {"by_id": {}}
    cat = iec.catalogue()
    picked: dict[str, dict] = {}

    def add(doc: dict | None) -> None:
        if doc and doc["key"] not in picked and len(picked) < MAX_DOCS:
            picked[doc["key"]] = doc

    for score, entry in faq.rank(message)[:MAX_FAQ]:
        if score >= FAQ_MIN:
            add(_faq_doc(entry))
    for item in _items_for(message):
        add(_item_doc(item))
    if embed.ready():
        for score, target, _ in embed.rank(message, 5):
            if score < embed.ASK_MIN:
                continue
            if target.startswith("faq:") and target[4:] in kb["by_id"]:
                add(_faq_doc(kb["by_id"][target[4:]]))
            elif target.startswith("iec:item:"):
                item = next((i for i in cat["items"] if i["id"] == target[9:]), None)
                add(_item_doc(item) if item else None)
            elif target.startswith("iec:category:"):
                add(_category_doc(target[13:]))
    found = iec.find_category(message)
    if found and found[0] == "category":
        add(_category_doc(found[1]))
    # The categories of the items and FAQ entries found, so the bin rules come with them.
    for doc in list(picked.values()):
        if doc["key"].startswith("iec:item:"):
            item = next((i for i in cat["items"] if i["id"] == doc["key"][9:]), None)
            if item:
                add(_category_doc(item["category"]))
    # Nothing else recognised the question: only passages both keyword and meaning agree on.
    found = docs.search(message, MAX_PASSAGES, strict=not picked)
    return list(picked.values()) + [_passage_doc(p) for _, p in found]


# ---------- asking the model ----------

SYSTEM = """You are the waste-management help assistant of a city's Citizen App in West Bengal, India.
You answer one citizen question using ONLY the numbered documents given with it.

Rules:
1. Use only facts written in the documents. Never add facts, numbers, places, phone numbers, dates, fees or rules from your own knowledge.
2. If the documents do not clearly answer the question, reply with the answer NO_ANSWER. Do not guess.
3. Never decide yourself which bin an item goes in. Name a bin only if a document you use gives that bin for that item or category.
4. The city uses exactly four bins: green (wet waste), blue (dry waste), red (hazardous and e-waste), yellow (biomedical). Never mention any other bin colour.
5. Only waste management. For complaints, registrations, vehicle locations, toilets, blood donors, payments or anything else, reply NO_ANSWER.
6. A "background passage" is national guidance or describes other cities. Use it only to explain general practice, never as this city's facts: no fees, fines, schedules, phone numbers, places, figures or deadlines from it. If only a background passage is relevant and the question asks for such a city fact, reply NO_ANSWER.
7. Do not mention the documents, their numbers, document names, rules, sections or sources in the answer.
8. Write for a citizen: short, plain and polite, at most 5 sentences. Reply in {language}.

Reply with JSON only, no other text:
{{"answer": "<your answer, or NO_ANSWER>", "used": ["D1"], "bins": ["green"]}}
"used" lists the documents you took facts from. "bins" lists the bin colours your answer names (empty if none)."""


def _prompt(message: str, docs: list[dict]) -> tuple[str, str]:
    language = LANG_NAMES.get(get_lang(), "English")
    body = "\n\n".join(f"[D{i}]\n{d['text']}" for i, d in enumerate(docs, 1))
    return SYSTEM.format(language=language), f"Documents:\n\n{body}\n\nCitizen question: {mask(message)}"


async def _call_anthropic(s: dict, system: str, user: str) -> str | None:
    try:
        import anthropic  # optional: pip install -r requirements-llm.txt
    except ImportError:
        _log({"event": "error", "error": "anthropic package not installed"})
        return None
    client = anthropic.AsyncAnthropic(api_key=s["api_key"], base_url=s["base_url"] or None,
                                      timeout=s["timeout"], max_retries=1)
    # No temperature: current Claude models reject sampling settings. Same question, same
    # answer comes from the cache below, a low effort and the checks in _check().
    kwargs = {"model": s["model"], "max_tokens": s["max_tokens"], "system": system,
              "messages": [{"role": "user", "content": user}]}
    if s["effort"]:
        kwargs["output_config"] = {"effort": s["effort"]}
    response = await client.messages.create(**kwargs)
    if response.stop_reason in ("refusal", "max_tokens"):
        _log({"event": "error", "error": f"stop_reason {response.stop_reason}"})
        return None
    return "".join(b.text for b in response.content if b.type == "text")


async def _call_openai(s: dict, system: str, user: str) -> str | None:
    """OpenAI, or any OpenAI-compatible server (LLM_BASE_URL); azure: LLM_BASE_URL is the
    full chat-completions URL of the deployment, with its api-version."""
    if s["provider"] == "azure":
        url, headers = s["base_url"], {"api-key": s["api_key"]}
    else:
        url = (s["base_url"] or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {s['api_key']}"}
    body = {"model": s["model"], "max_tokens": s["max_tokens"],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if s["temperature"]:
        body["temperature"] = float(s["temperature"])
    async with httpx.AsyncClient(timeout=s["timeout"]) as client:
        r = await client.post(url, headers=headers, json=body)
    if r.status_code != 200:
        _log({"event": "error", "error": f"HTTP {r.status_code}"})
        return None
    return r.json()["choices"][0]["message"]["content"]


async def _call(system: str, user: str) -> str | None:
    s = settings()
    call = _call_anthropic if s["provider"] == "anthropic" else _call_openai
    return await asyncio.wait_for(call(s, system, user), timeout=s["timeout"] + 2)


# ---------- checking the reply ----------

def _parse(raw: str | None) -> dict | None:
    if not raw:
        return None
    found = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(found.group(0)) if found else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _bins_named(text: str) -> tuple[set[str], bool]:
    """Bin colours named next to a bin word, and whether any other colour is."""
    tokens = iec._words(text)
    named, other = set(), False
    for i, token in enumerate(tokens):
        near = tokens[max(0, i - 3):i + 4]
        if not any(t in _BIN_TOKENS for t in near):
            continue
        for colour, words in iec.COLOUR_WORDS.items():
            if token in words:
                named.add(colour)
        other = other or token in _OTHER_COLOURS
    return named, other


def check(data: dict | None, docs: list[dict]) -> tuple[str | None, list[dict], str]:
    """(answer, documents used, reason). answer is None when the reply must not be shown."""
    if not data:
        return None, [], "unreadable"
    answer = str(data.get("answer") or "").strip()
    if not answer or NO_ANSWER in answer:
        return None, [], "no_answer"
    if len(answer) > MAX_ANSWER:
        return None, [], "too_long"
    used_ids = data.get("used") if isinstance(data.get("used"), list) else []
    used = []
    for ref in used_ids:
        m = re.fullmatch(r"D(\d+)", str(ref).strip())
        if not m or not 1 <= int(m.group(1)) <= len(docs):
            return None, [], "unknown_document"
        used.append(docs[int(m.group(1)) - 1])
    if not used:
        return None, [], "no_document_used"
    if _LEAK.search(answer):
        return None, [], "mentions_sources"
    named, other = _bins_named(answer)
    declared = {str(b).strip().lower() for b in data.get("bins") or []}
    if other or not declared <= set(iec.COLOUR_WORDS):
        return None, [], "other_bin_colour"
    allowed = set().union(*(d["bins"] for d in used))
    if (named | declared) - allowed:
        return None, [], "bin_not_in_documents"
    return answer, used, "ok"


# ---------- answering ----------

def _reply(answer: str, used: list[dict]) -> dict:
    reply = {
        "answer": answer,
        "answer_guide": GUIDE,
        "note": tr(NOTE),
        "sample_content": True,
        # Kept for review (shown only with ?debug=1), never in the answer itself.
        "source": f"LLM fallback ({settings()['model']}) from: " + "; ".join(d.get("label", d["key"]) for d in used),
        "llm_context": [d["key"] for d in used],
    }
    related = [d["question"] for d in used if d.get("question")][:2]
    if related:
        reply["suggestions"] = related
        reply["suggestion_labels"] = [tr(q) for q in related]
    return reply


async def answer(message: str) -> dict | None:
    """An answer written by the model from our documents, or None (then: "Did you mean")."""
    if not writes_answers() or not message.strip():
        return None
    if iec._reports_problem(iec._tokens(message)) or (faq.PROBLEM.search(message) and not faq.QUESTION.search(message)):
        return None  # a problem report ("garbage not collected") is for complaints, never the LLM
    key =(get_lang(), mask(message).lower())
    if key in _cache:
        _cache.move_to_end(key)
        return dict(_cache[key]) if _cache[key] else None
    docs = context(message)
    if not docs:
        return None  # nothing in our documents is close: never ask the model
    system, user = _prompt(message, docs)
    try:
        raw = await _call(system, user)
    except Exception as exc:  # noqa: BLE001 - any failure falls back to the usual reply
        _log({"event": "error", "asked": mask(message), "error": type(exc).__name__})
        return None
    if raw is None:
        return None
    text, used, reason = check(_parse(raw), docs)
    reply = _reply(text, used) if text else None
    _log({"event": "answered" if reply else "rejected", "reason": reason, "asked": mask(message),
          "context": [d["key"] for d in docs], "answer": text})
    _cache[key] = reply
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return dict(reply) if reply else None
