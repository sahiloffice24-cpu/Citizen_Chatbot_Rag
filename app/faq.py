"""Waste-management FAQ answers from official documents (the document RAG, no AI model).

data/iec/faq_draft.json holds question–answer entries drafted from official PDFs. Each
entry has example questions (English, Hinglish, Bengali), a short answer and its
source (document, PDF page, exact quote; check with tools/verify_faq_sources.py).

A message is matched against every example question (TF-IDF cosine over meaning words,
the same idea as app/rag.py) and answered only when:
  - the best entry scores at least MIN_SCORE and shares a specific word with it
    (not only "waste" or "home"), and
  - it is clearly ahead of the next entry; when two entries are close, the citizen
    gets "Did you mean" buttons instead of a guess.
The answer is the stored text, shown word for word with its source. Nothing is generated.

Only messages the rest of the chatbot did not understand reach this module (see
app/chat.py), so complaints, the APIs and the waste item guide answer exactly as before.
"""
import difflib
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from . import rag, scope
from .i18n import get_lang, tr

IEC_DIR = Path(__file__).resolve().parent.parent / "data" / "iec"
FAQ_PATH = IEC_DIR / "faq_draft.json"  # entries with exact quotes (tools/verify_faq_sources.py)
# Every FAQ file the chatbot reads. faq_iec_dataset.json: converted from Datasets/ by
# tools/convert_iec_dataset.py (page references, quotes still to be added). faq_guidance.json:
# written from the approved guidance docx for questions its own FAQ does not word.
FAQ_FILES = (FAQ_PATH, IEC_DIR / "faq_iec_dataset.json", IEC_DIR / "faq_guidance.json")

MIN_SCORE = 0.5
# The best entry must beat the next one by this much to be answered outright.
MARGIN = 0.08
# A FAQ entry replaces the chatbot's matched guide only when it scores at least this much
# and beats the guide's score by OVERRIDE_MARGIN (see better_than).
OVERRIDE_MIN = 0.6
OVERRIDE_MARGIN = 0.15
ENGLISH_ONLY_NOTE = "This answer is available in English only for now."

# Hinglish and Benglish filler words, on top of the chatbot's own filler words.
FILLERS = {
    "se", "aa", "raha", "rahi", "rahe", "ho", "gaya", "gayi", "karein", "kare", "karu", "karna", "kaise", "kab",
    "me", "mein", "pe", "par", "kar", "sakte", "sakta", "sakti", "hain", "tha", "thi", "ko", "bhi", "ab", "toh",
    "to", "ek", "kuch", "koi", "hota", "hoti", "hote", "jata", "jati", "chahiye", "kitna", "kitne", "kitni",
    "dena", "daal", "dalna", "daalna", "kya", "kyun", "kyon", "ki", "ka", "ke", "na", "nahi", "nai",
    "ami", "amar", "ki", "kore", "korbo", "korte", "hobe", "ache", "kibhabe", "keno", "theke", "diye",
    "i", "im", "ive", "dont", "doesnt", "very", "much", "many", "so", "also", "just", "should", "shall",
    "when", "there", "from", "into", "not", "no",
    "কে", "कौन", "kaun", "ke",
}
# Words too general to answer on alone: "waste at home" is not a composting question.
GENERIC = {"used", "old", "new", "broken", "empty",  # "used mask" is not a question about used batteries
           "waste", "garbage", "home", "house", "ghar", "bari", "thing", "item", "help", "information", "info",
           # everyday words: "what day is today" is not a composting question
           "day", "today", "every", "often", "bad", "good", "stop", "check", "step", "before", "after", "without",
           "allow", "count", "build", "white", "safe", "cut", "single", "use", "make", "add", "put", "why",
           # "waste management tips" is too general to pick one answer
           "management", "manage", "tip", "idea", "advice",
           # advice verbs: "how can I improve..." names no topic
           "improve", "maintain"}

# What is done, not what it is done to: "can I SELL my house" is not about selling dry waste. These
# carry a match only when the message also names waste, a waste item or one of the FAQ's topics.
ACTIONS = {_w for _w in """
    affect against already anyway arrange avoid away because become begin benefit best better between big bother bulk
    bury buy care cheap cheapest check collect consequence correct correctly cut day difference different dispos
    disposal dispose domestic everyone everyth exampl fast faster feed fine fin fire follow free get give go good hand handle
    handl happen hard help home instead keep kill large learn left long make manage mean meaning method mix more must need
    ok own part pay people permission place problem process proces properly ready reason reduce reduc reduction
    remove respect respon responsibility rethink reuse right rule run safe safely same say see sell separate separat
    set slow small special start step sure survey system take they thick thin throw time together too turn update
    use volunteer wash want way weather winter women work worth wrap yes lying collected
    aaya baad bahut bech bechna ban banana banaye bane bann banta chahiye dein dene deti dobara farak jaldi kaam kam kar kare karna
    karne karte kaun kaunsi kahan lagta le mainly mana matlab mila milega pura rakhein rakhna sab sabse sahi samay
    se shuru taiyar tarika waqt wajah zaroori lage hona hone judein hum
""".split()}

# A message that names only an item, not waste, needs a much closer wording.
ITEM_ONLY = 0.7
ACTIONS_OF_THROWING = {"throw", "dispos", "dispose", "disposal", "recycl", "recycle", "reuse", "sell", "segregate",
                       "segregat", "separate", "phenke", "phenkna", "burning", "bury", "ban", "banned"}

LATIN = re.compile(r"^[a-z]+$")
BENGALI_ENDINGS = ("গুলো", "গুলি", "দের", "টার", "টির", "টা", "টি", "ের", "রা", "কে", "তে", "য়", "র", "ে")


def _stem(word: str) -> str:
    if LATIN.match(word):
        # "cleanliness" is about clean, not "cleanli"
        for ending, keep in (("liness", ""), ("ness", ""),("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
            if word.endswith(ending) and len(word) - len(ending) >= 3:
                stem = word[: -len(ending)] + keep
                # "banned" -> "ban", "stopped" -> "stop" (not "spilled" -> "spil")
                if ending in ("ing", "ed") and stem[-1] == stem[-2] and stem[-1] not in "lsz":
                    stem = stem[:-1]
                return stem
        return word
    for ending in BENGALI_ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 2:
            return word[: -len(ending)]
    return word


def _words(text: str) -> list[str]:
    """Meaning words of a text: lower case, filler words dropped, synonyms mapped, endings removed."""
    kb = rag.knowledge()
    out = []
    # The chatbot's known phrases first: "feed back" is feedback, not feeding worms.
    for word in rag.WORD_RE.findall(rag._phrases(text.lower(), kb)):
        if word in rag.STOPWORDS or word in FILLERS or len(word) < 2:
            continue
        # The chatbot's own synonyms first ("kachra" -> garbage), never its typo correction:
        # its vocabulary is about complaints and vans, not composting.
        word = kb["synonyms"].get(word, word)
        out.append(_stem(word))
    return out


@lru_cache(maxsize=2)
def _load(mtimes: tuple[float, ...]) -> dict:
    entries, documents, anchor_words, draft = [], {}, [], False
    for path in FAQ_FILES:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        documents.update(data.get("documents", {}))
        anchor_words += data.get("anchor_words", [])
        draft = draft or data.get("status") != "approved"
        # Records written for IEC teams or municipalities stay in the file but are not answered.
        entries += [e for e in data.get("entries", []) if e.get("questions") and e.get("answer", {}).get("en")
                    and e.get("audience", "citizen") == "citizen"]
    examples = [(entry, set(_words(q))) for entry in entries for q in entry["questions"]]
    df: dict[str, int] = {}
    for _, words in examples:
        for w in words:
            df[w] = df.get(w, 0) + 1
    n = len(examples) or 1
    anchors = {w for phrase in anchor_words for w in _words(phrase)}
    # Words the rest of the chatbot also uses ("toilet", "time", "garbage") cannot carry a
    # FAQ match alone: "toilt" is a typo of toilet, not a question about pet waste.
    main = rag.knowledge()
    shared_vocab = set(main["vocab"]) | set(main["synonyms"]) | set(main["synonyms"].values())
    return {
        "anchors": anchors,
        "specific": {w for w in df if w not in shared_vocab} | anchors,
        "entries": entries,
        "by_id": {e["id"]: e for e in entries},
        "documents": documents,
        "draft": draft,
        "examples": examples,
        "idf": {w: math.log(1 + n / c) for w, c in df.items()},
        "vocab": sorted(w for w in df if LATIN.match(w) and len(w) >= 4),
    }


def knowledge() -> dict | None:
    """The FAQ index, rebuilt when a file changes; None if there is no FAQ file."""
    if not any(p.exists() for p in FAQ_FILES):
        return None
    return _load(tuple(p.stat().st_mtime if p.exists() else 0.0 for p in FAQ_FILES))


def _correct(words: list[str], kb: dict) -> list[str]:
    """Fix a misspelled word against the FAQ's own words ("compst" -> compost, "magots" -> maggot)."""
    from . import iec
    known = set(iec.catalogue()["vocab"])  # real item words: "sticks" is not a typo of "thick"
    out = []
    for w in words:
        if w not in kb["idf"] and LATIN.match(w) and len(w) >= 5 and w not in known and not scope.real_word(w):
            match = difflib.get_close_matches(w, kb["vocab"], n=1, cutoff=0.8)
            if match and abs(len(match[0]) - len(w)) <= 1:  # "friend" is not a typo of "friendly"
                w = match[0]
        out.append(w)
    return out


def _similarity(question: set[str], example: set[str], idf: dict[str, float]) -> float:
    if not question or not example:
        return 0.0
    app_words = rag.knowledge()["vocab"]  # "pit", "toilet": ours, only not the FAQ's

    def weight(word: str) -> float:
        if word in GENERIC or word in app_words:
            return idf.get(word, 1.0) ** 2
        return scope.weight(word, idf) ** 2  # a word no entry uses counts against the match (app/scope.py)

    shared = sum(weight(w) for w in question & example)
    return shared / math.sqrt(sum(map(weight, question)) * sum(map(weight, example)))


def about_waste(message: str) -> str:
    """"topic": names waste or one of the FAQ's own topics; "item": only an item of the waste
    guide ("how do PLANTS make food"); "" neither."""
    from . import chat, iec
    kb = knowledge()
    words = set(_correct(_words(message), kb)) if kb else set()
    if "garbage" in words or (kb and words & kb["anchors"]) or chat.names_topic(message):
        return "topic"
    cat = iec.catalogue()
    tokens = iec._content(iec._tokens(message), name=True)
    found = iec._find(tokens, cat["index"], cat["longest"]) or iec._find(tokens, cat["category_index"], 4)
    return "item" if found else ""


def _carries(question: set[str], shared: set[str], waste: str, kb: dict) -> bool:
    """The shared words are enough to say the question is about the entry (app/scope.py): not
    when only an action matches ("can I sell my house"), nor when the question names more
    things we do not know than things we do ("school admission")."""
    topic = shared - GENERIC
    if not waste:
        topic -= ACTIONS
    app_words = rag.knowledge()["vocab"]
    # Unknown Hinglish is often just grammar ("apne", "rakhein"): only real English words count there.
    unknown = {w for w in question if w not in kb["idf"] and w not in GENERIC and w not in app_words
               and (scope.foreign([w]) if w.isascii() else True)}
    return bool(topic) and (len(unknown) <= len(topic) if waste else not unknown)


def rank(message: str, anchored: bool = False) -> list[tuple[float, dict]]:
    """FAQ entries for this message, best first, each with its best example's score.
    An example counts only if it shares a specific (not generic) word with the message;
    with `anchored`, only if it shares one of the FAQ's own anchor words ("compost")."""
    kb = knowledge()
    if not kb:
        return []
    question = set(_correct(_words(message), kb))
    if anchored and not question & kb["anchors"]:
        return []
    best: dict[str, float] = {}
    waste = about_waste(message)
    for entry, example in kb["examples"]:
        shared = question & example
        if not (shared - GENERIC) & kb["specific"] or (anchored and not shared & kb["anchors"]) \
                or not _carries(question, shared, waste, kb):
            continue
        score = _similarity(question, example, kb["idf"])
        if waste == "item" and not shared & ACTIONS_OF_THROWING:
            score *= ITEM_ONLY  # names a thing, but asks nothing about throwing it away
        if score > best.get(entry["id"], 0.0):
            best[entry["id"]] = score
    return sorted(((s, kb["by_id"][i]) for i, s in best.items()), key=lambda p: p[0], reverse=True)


def _source_line(entry: dict, documents: dict) -> str:
    # The same document cited for several pages: name it once.
    merged: dict[str, list[str]] = {}
    for src in entry.get("sources", []):
        doc = documents.get(src["doc"], {})
        label = doc.get("title", src["doc"])
        if doc.get("publisher") or doc.get("date"):
            label += " (" + ", ".join(x for x in (doc.get("publisher"), doc.get("date")) if x) + ")"
        # pdf_page: checked page of the PDF file; pages: the reference the dataset gives ("p.84 Rule 5(1)(b)").
        page = f"{tr('PDF page')} {src['pdf_page']}" if src.get("pdf_page") else src.get("pages", "")
        pages = merged.setdefault(label, [])
        if page and page not in pages:
            pages.append(page)
    return "📄 " + tr("Source:") + " " + " · ".join(f"{label}, {', '.join(pages)}" for label, pages in merged.items())


def entry_answer(entry: dict) -> dict:
    kb = knowledge()
    lang = get_lang()
    english = entry["answer"]["en"]
    text = entry["answer"].get(lang) or tr(english)  # translations: data/i18n/faq_<lang>.json
    notes = []
    draft = entry.get("status") != "approved"  # kept in the reply data for review, never shown to citizens
    if lang != "en" and text == english:
        notes.append(tr(ENGLISH_ONLY_NOTE))
    if entry.get("waste_category"):
        # The bin in this project's 4-bin scheme (data/iec/waste_categories.json); the
        # document text above is quoted as it is and names no bin colour.
        from . import iec
        category = iec.catalogue()["categories"].get(entry["waste_category"])
        if category:
            text += "\n\n🗑️ " + tr("Your bin:") + " " + iec._where(category)
    action = entry.get("citizen_action") or {}
    if action.get(lang) or action.get("en"):
        text += "\n\n✅ " + tr("What you can do:") + " " + (action.get(lang) or tr(action["en"]))
    reply = {
        "answer": text,
        "source": _source_line(entry, kb["documents"]),  # kept for review, not shown in the answer
        "answer_guide": f"faq:{entry['id']}",
        "faq_sources": entry.get("sources", []),
    }
    if notes:
        reply["note"] = " ".join(notes)
    if draft:
        reply["sample_content"] = True
    # Two more questions on the same topic, as buttons. An answer that tells the citizen to complain
    # ("lodge a complaint on the Citizen App") offers that first: the complaint can be made right here.
    related = [e["questions"][0] for e in kb["entries"] if e.get("topic") == entry.get("topic") and e is not entry][:2]
    if TELLS_TO_COMPLAIN.search(answer_en(entry)):
        related = [COMPLAINT_BUTTON] + related[:1]
    if related:
        reply["suggestions"] = related
        reply["suggestion_labels"] = [tr(q) for q in related]
    return reply


# "lodge a complaint on the Citizen App", "report the vehicle number on the app": the citizen should complain.
TELLS_TO_COMPLAIN = re.compile(r"\b(lodge|raise|file|register|make)\s+(a\s+)?complaint|\breport\b[^.]*\b(app|helpline)\b", re.IGNORECASE)
COMPLAINT_BUTTON = "Register a complaint"


def answer_en(entry: dict) -> str:
    answer = entry.get("answer")
    return (answer.get("en") or "") if isinstance(answer, dict) else (answer or "")


QUESTION = re.compile(
    r"\?|^\s*(can|could|is|are|am|was|what|whats|why|how|should|do|does|did|where|which|who|when|will|would|"
    r"isn'?t|aren'?t|kya|kaise|kyun|kyon|kab|kitna|kitne|কি|কী|কেন|কীভাবে|কোথায়|क्या|कैसे|क्यों|कहाँ)\b",
    re.IGNORECASE)


def better_than(message: str, guide_score: float, guide: dict | None = None) -> dict | None:
    """A FAQ reply when a FAQ entry clearly fits better than the chatbot's best guide
    ("What is special care waste?" is not a question about van locations), else None.

    Used after app/rag.py has matched a guide: the FAQ must score at least OVERRIDE_MIN
    and beat the guide's score by OVERRIDE_MARGIN, so questions that fit a guide well
    (complaints, vans, toilets) keep their answers. A problem report ("people throw garbage
    in the drain") stays a complaint; only a question ("can I throw waste in drains?") may
    get the rule instead."""
    if guide and guide.get("id") == "report_problem" and not QUESTION.search(message):
        return None
    ranked = rank(message)
    if not ranked:
        return None
    best_score, _ = ranked[0]
    if best_score < OVERRIDE_MIN or best_score < guide_score + OVERRIDE_MARGIN:
        return None
    return answer(message)


# ---------- advice questions ("how can I keep my area clean?") ----------

# Asking how to do something: advice, not a problem report.
ADVICE = re.compile(
    r"\b(how\s+(can|do|should|could|to|are|is|will|we)|what\s+(can|should)\s+(i|we|one)\s+do|ways?\s+to|tips?|"
    r"improve|maintain|kaise|kibhabe)\b|কীভাবে|কিভাবে|কেমন করে|कैसे",
    re.IGNORECASE)
# A described problem, or asking to complain: stays with the complaint lists.
PROBLEM = re.compile(
    r"\b(not|no\s+one|nobody|never|nahi|nai|hasn'?t|haven'?t|isn'?t|didn'?t|dirty|filthy|ganda|gandi|gandagi|"
    r"overflow\w*|burn\w*|block\w*|choke\w*|clog\w*|stink\w*|smell\w*|dump\w*|lying|broken|dead|leak\w*|"
    r"complain\w*|grievance|report\w*|register\w*|shikayat)\b|নেই|নি\b|নোংরা|অভিযোগ|नहीं|गंदा|गंदगी|शिकायत",
    re.IGNORECASE)
# Below MIN_SCORE an advice question still gets the closest FAQ questions as buttons.
ADVICE_MIN = 0.3
# Words of asking for advice, not of a topic.
ADVICE_VERBS = {"keep", "kept", "improve", "maintain", "tip"}


def is_advice(message: str) -> bool:
    """ "How can I improve cleanliness in my area?" asks for advice; "garbage not collected"
    and "how do I complain about the dirty road" describe a problem."""
    return bool(ADVICE.search(message)) and not PROBLEM.search(message)


def _says_key_word(message: str, entry: dict) -> bool:
    """The message names the key word (the rarest one) of the entry's closest example:
    "how do I keep my area clean" does not ask what *children* can do."""
    kb = knowledge()
    question = set(_correct(_words(message), kb))
    example = max((ex for e, ex in kb["examples"] if e is entry),
                  key=lambda ex: _similarity(question, ex, kb["idf"]))
    key = max(example, key=lambda w: kb["idf"].get(w, 0.0))
    return key in question


def advice(message: str) -> dict | None:
    """The FAQ reply for an advice question: the entry when it fits clearly and the
    message names its key word, otherwise "Did you mean" with the closest FAQ
    questions, or None when nothing is close."""
    reply = answer(message)
    ranked = rank(message)
    if reply and (reply["answer_guide"] == "faq:did_you_mean" or _says_key_word(message, ranked[0][1])):
        return reply
    kb = knowledge()
    question = set(_correct(_words(message), kb)) - ADVICE_VERBS
    # Only questions on the same topic: "keep my area clean" is not "what if I keep not segregating".
    options = [e for s, e in ranked if s >= ADVICE_MIN
               and any(question & ex for entry, ex in kb["examples"] if entry is e)][:3]
    return _did_you_mean(options) if options else None


def _did_you_mean(entries: list[dict]) -> dict:
    options = [e["questions"][0] for e in entries]
    shown = [tr(q) for q in options]
    return {
        "answer": tr("Did you mean:") + "\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(shown, 1)),
        "answer_guide": "faq:did_you_mean",
        "suggestions": options,
        "suggestion_labels": shown,
    }


# An approved entry (the department's chatbot guidance) answers before the rest of the
# chatbot only on a strong match: "Can I burn dry leaves?" is its FAQ, not a burning complaint.
APPROVED_MIN = 0.7
# Over the waste guide's own category or segregation answer ("How do I segregate waste?"),
# only a near-exact wording: "Why should I segregate my waste?", "Whose job is segregation?".
APPROVED_OVER_GUIDE = 0.9


def approved_answer(message: str, min_score: float = APPROVED_MIN) -> dict | None:
    """The approved FAQ entry this message clearly asks, or None. The best entry overall
    must be approved, score at least min_score and be clearly ahead of the next approved
    entry (a close draft entry does not stop it: the approved text is the department's)."""
    ranked = rank(message)
    if not ranked or ranked[0][0] < min_score or ranked[0][1].get("status") != "approved":
        return None
    rest = [s for s, e in ranked[1:] if e.get("status") == "approved"]
    if rest and ranked[0][0] - rest[0] < MARGIN:
        return None
    return entry_answer(ranked[0][1])


def answer(message: str, anchored: bool = False) -> dict | None:
    """A FAQ reply for this message, a "did you mean" reply when two entries are close, or None.

    anchored=True is used before the rest of the chatbot: it answers only messages naming
    one of the FAQ's anchor words (data/iec/faq_draft.json "anchor_words"), words no other
    part of the chatbot uses, so "garbage not collected" still reaches complaints."""
    ranked = [(s, e) for s, e in rank(message, anchored) if s >= MIN_SCORE]
    if not ranked:
        return None
    best_score, best = ranked[0]
    close = [e for s, e in ranked[1:3] if best_score - s < MARGIN]
    if not close:
        return entry_answer(best)
    return _did_you_mean([best] + close)
