"""Answer layer: understands the question, then reframes API data into the answer.

Pipeline for one question:
  1. understand() – match the question against every guide's example questions
                    and pick the closest. This decides both which API to call
                    and how to answer. It copes with other wordings, synonyms
                    and spelling mistakes (see "How matching works" below).
  2. prepare      – optional step named by the guide: filter, sort, group or
                    clean the records (e.g. sort toilets by distance).
  3. render()     – drop hidden fields, then fill the guide's templates.

The knowledge lives in data/rag/:
  answer_guides.json  example questions + how each answer should read
  synonyms.json       other words citizens use for the same thing
Editing those files changes behaviour without touching code or restarting.

How matching works: each word is lower-cased, plurals are dropped, synonyms
are mapped to one word ("grievance" -> "complaint"), and a misspelled word is
corrected to the closest known word ("avaliable" -> "available"). The question
is then compared with every example question, giving rarer words more weight
(TF-IDF cosine). No model is involved, so the same question always gives the
same answer.
"""
import difflib
import html
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from string import Formatter
from typing import Any, Callable

from . import scope, test_data
from .i18n import localize_record, tr, trf

RAG_DIR = Path(__file__).resolve().parent.parent / "data" / "rag"
GUIDES_PATH = RAG_DIR / "answer_guides.json"
SYNONYMS_PATH = RAG_DIR / "synonyms.json"

NO_DATA = "No information was found."
# Below this match score the chatbot says it is not sure and suggests questions.
MIN_SCORE = 0.3
# Words too broad to carry a match alone when the rest of the question is unknown.
BROAD = {"garbage", "waste"}
# Asking how to reach the city: "how do I reach Kolkata from Nepal" is about the app.
TRAVEL = {"reach", "train", "air", "road"}
# "Who can donate blood?" asks who is eligible, not to register.
ELIGIBILITY = re.compile(r"\b(who|eligible|eligibility|age|old|often|limit|minimum|maximum|criteria|kaun|kon|"
                         # "can a diabetic person donate blood", "after a tattoo": whether someone may donate
                         r"diabetic|diabetes|sugar|bp|pressure|tattoo|tattooed|piercing|pregnant|pregnancy|weight|"
                         r"underweight|fever|cold|covid|sick|ill|illness|disease|medicine|medicines|tablets|smoker|smoking|"
                         r"alcohol|drinking|period|periods|menstruation|surgery|operation|anaemia|anemia|anemic|hemoglobin|"
                         r"haemoglobin|thyroid|hepatitis|hiv|cancer|vaccine|vaccinated|vaccination|allowed|safe)\b"
                         r"|কে |কারা|যোগ্য|বয়স|কত দিন|ডায়াবেটিস|সুগার|প্রেশার|ট্যাটু|গর্ভবতী|ওজন|জ্বর|অসুস্থ|ওষুধ"
                         r"|कौन|योग्य|उम्र|कितने दिन|डायबिटीज|शुगर|बीपी|टैटू|गर्भवती|वजन|बुखार|बीमार|दवा", re.IGNORECASE)
# The clear signs of an eligibility question, without "who" ("list of people who donate blood" asks for donors).
ELIGIBILITY_SURE = re.compile(r"\b(eligible|eligibility|age|limit|minimum|maximum|criteria|"
                              r"diabetic|diabetes|sugar|bp|pressure|tattoo|tattooed|piercing|pregnant|pregnancy|weight|"
                              r"underweight|fever|covid|sick|illness|disease|medicine|medicines|tablets|smoker|smoking|"
                              r"alcohol|periods|menstruation|surgery|operation|anaemia|anemia|anemic|hemoglobin|"
                              r"haemoglobin|thyroid|hepatitis|hiv|cancer|vaccine|vaccinated|vaccination)\b"
                              r"|যোগ্য|বয়স|ডায়াবেটিস|সুগার|প্রেশার|ট্যাটু|গর্ভবতী|ওজন|জ্বর|অসুস্থ|ওষুধ"
                              r"|योग्य|उम्र|डायबिटीज|शुगर|बीपी|टैटू|गर्भवती|वजन|बुखार|बीमार|दवा", re.IGNORECASE)
NEAR_ME = re.compile(r"\b(near|nearest|nearby|closest|close|around|paas)\b", re.IGNORECASE)
# "When will the van come?", "kab aayegi", "কখন আসবে": the API has no timetable, only where each van is now,
# so these get how far the nearest van is (garbage_vehicles_nearest).
# Asking about a collection that is over ("when was it collected last time", "kab uthaya tha"): the
# collection history answers that, not where a van is now.
PAST = re.compile(r"\b(last\s+time|last|previous|previously|ago|yesterday|was|were|tha|thi|gaya|gayi|gaye|liya|uthaya|"
                  r"uthayi|aaya\s+tha|aayi\s+thi|chilo|chhilo|niyechilo|niye\s+gechilo|esechilo|asechilo)\b"
                  r"|গত|শেষ বার|শেষবার|গতকাল|নিয়েছিল|এসেছিল|ছিল|पिछली|पिछले|था|थी|गया|गई|लिया|उठाया", re.IGNORECASE)
TIMING = re.compile(r"\b(when|what\s+time|which\s+time|timing|timings|time|how\s+far|how\s+long|how\s+soon|kab|kabhi|"
                    r"kitne\s+baje|kitni\s+(?:der|door|dur)|kokhon|kokhn|koto\s+(?:door|dur|khon|khhon)|kotodur)\b"
                    r"|কখন|কটায়|কটার|কতক্ষণ|কতদূর|কত দূর|কত দূরে|कब|कितने बजे|कितनी देर|कितनी दूर|कितना दूर",
                    re.IGNORECASE)
# The citizen asks about something of their own ("my van", "mera gadi").
# Words: English letters, Bengali and Devanagari (Hindi) script, including vowel signs.
WORD_RE = re.compile(r"[a-z\u0900-\u097F\u0980-\u09FF]+")
_NOT_IN_WORD_BEFORE = r"(?<![0-9a-z_\u0900-\u097F\u0980-\u09FF])"
_NOT_IN_WORD_AFTER = r"(?![0-9a-z_\u0900-\u097F\u0980-\u09FF])"
PERSONAL_WORDS = {"my", "mine", "mera", "meri", "mere", "amar", "our", "filed", "lodged", "raised", "submitted",
                  "আমার", "আমাদের", "মোর", "मेरा", "मेरी", "मेरे", "हमारा", "हमारी", "हमारे"}
PERSONAL = re.compile(r"(?:^|(?<=\s))(" + "|".join(sorted(PERSONAL_WORDS, key=len, reverse=True)) + r")(?=\s|$)",
                      re.IGNORECASE)
# Bengali word endings ("টয়লেটটা", "অভিযোগের", "গাড়িগুলো"): tried off when the word is not known.
BENGALI_ENDINGS = ("গুলো", "গুলি", "দের", "টা", "টি", "টার", "টির", "ের", "রা", "র", "কে", "তে", "য়", "ে")
PERSONAL_TIE_BREAK = 0.02
# Small words a phrase may skip: "register a complaint" = "register the complaint" = "register complaint".
PHRASE_FILLERS = {"a", "an", "the", "my", "this", "our", "new", "one"}
MAX_CACHED_CORRECTIONS = 50_000
# Letters that sound alike, merged before comparing how words sound (see _sound).
SOUND_ALIKE = (
    ("ph", "f"), ("gh", "g"), ("kh", "k"), ("bh", "b"), ("dh", "d"), ("th", "t"), ("sh", "s"),
    ("ck", "k"), ("ch", "k"), ("q", "k"), ("c", "k"), ("z", "s"), ("w", "v"), ("y", "i"), ("x", "ks"),
)
# Matches A+, B-, AB+, O-, "O positive", "AB negative" ...
BLOOD_GROUP = re.compile(r"(?<![a-z])(ab|a|b|o)\s*(\+|-|positive\b|negative\b|pos\b|neg\b)", re.IGNORECASE)
RESOLVED = {"resolved", "closed", "completed"}
# Closed without being resolved: not pending, but not "resolved" either.
REJECTED = {"rejected", "cancelled", "canceled"}
STOPWORDS = {
    "a", "an", "the", "is", "are", "am", "was", "were", "be", "i", "me", "my", "mine", "we", "our",
    "you", "your", "it", "its", "can", "could", "do", "does", "did", "will", "would", "should",
    "show", "what", "whats", "where", "which", "who", "how", "there", "any", "some", "all", "of",
    "to", "for", "in", "on", "at", "by", "with", "about", "please", "pls", "plz", "give", "tell",
    "find", "this", "that", "these", "those", "right", "now", "and", "or", "if", "so", "want",
    "need", "know", "see", "get", "has", "have", "been", "still", "yet", "hai", "kya", "ka", "ki",
    "ke", "mera", "meri", "mere", "batao", "dikhao", "hi", "hello", "sir", "madam",
    "anyone", "someone", "somebody", "anybody", "here", "up", "s", "t", "wheres", "whereis", "today", "kothay", "kothae", "kidhar",
    "chahiye", "chahie", "chaiye", "chahiya", "lagbe", "dorkar", "chai",
    # Everyday Hindi and Bengali words typed in English letters. Unknown, they were "corrected" into a topic:
    # "kahan" (where) became vehicle ("vahan"), "ekhon" (now) became blood.
    "kahan", "kahaan", "kaha", "kaahan", "kahin", "abhi", "abi", "abhee", "aaj", "aj", "ekhon", "ekhun", "ekhuni",
    "akhon", "ekhane", "okhane", "aajke", "ajke", "koi", "kuch", "kaise", "kaisa", "kaisi", "kyun", "kyu", "kyon",
    "wala", "wali", "wale", "walla", "mein", "pe", "par", "se", "ko", "ho", "hain", "tha", "thi", "ami", "apni",
    "apnar", "tumi", "ache", "achhe", "ase", "hobe", "bolo", "bolun", "dao", "ekta", "ta", "ti", "theke", "jonno",
    "diye", "niye", "aar", "ebong", "bhai", "bhaiya", "ji",
}

# The same filler words in Bengali and Hindi script.
STOPWORDS |= {
    "আমি", "আমার", "আমাদের", "আমাকে", "তুমি", "আপনি", "আপনার", "কোথায়", "কোথা", "কি", "কী", "কেমন", "কিভাবে",
    "কীভাবে", "কেন", "আছে", "আছেন", "হবে", "হয়", "হল", "হলো", "এই", "ওই", "সেই", "এর", "একটা", "একটি", "চাই",
    "দিন", "দাও", "বলুন", "বলো", "বল", "দেখাও", "দেখান", "করুন", "করো", "করতে", "করব", "আর", "ও", "এবং", "যে",
    "কোন", "কোনো", "প্লিজ", "দয়া", "করে", "এখন", "এখানে", "সব", "সমস্ত", "জন্য", "থেকে", "দিয়ে", "নিয়ে", "টা",
    "মैं", "मैं", "मेरा", "मेरी", "मेरे", "हमारा", "मुझे", "आप", "आपका", "कहाँ", "कहां", "क्या", "कैसे", "क्यों", "है",
    "हैं", "हो", "था", "थी", "का", "की", "के", "में", "को", "से", "पर", "यह", "वह", "ये", "वो", "एक", "चाहिए",
    "बताओ", "बताइए", "बताएं", "दिखाओ", "दिखाइए", "करें", "करो", "करना", "करनी", "करने", "कृपया", "और", "भी",
    "तो", "अभी", "यहाँ", "यहां", "सब", "सभी", "लिए", "वाला", "वाली", "वाले",
}

STOPWORD_LIST = sorted(w for w in STOPWORDS if len(w) > 3)

# Where each API keeps its records in the response.
RECORDS_FIELD = {
    "grievance_types": "grievanceTypeList",
    "grievance_status": "grievanceList",
    "garbage_vehicles": "data",
    "collection_history": "collectionList",
    "toilets": "toiletLocDetails",
    "blood_donors": "bloodDonorDetails",
    "city_info": "cityInfoDetails",
    "how_to_reach": "howToReachData",
    "district_list": "districtList",
}


# ---------- knowledge base ----------

def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@lru_cache(maxsize=4)
def _load(guides_mtime: float, synonyms_mtime: float) -> dict:
    """Build the index once per version of the knowledge files."""
    raw_guides = json.loads(GUIDES_PATH.read_text(encoding="utf-8"))
    guides = raw_guides["guides"]
    raw = json.loads(SYNONYMS_PATH.read_text(encoding="utf-8")) if SYNONYMS_PATH.exists() else {}
    synonyms, phrases = {}, {}
    for canonical, variants in raw.items():
        if canonical.startswith("_"):
            continue
        synonyms[canonical] = canonical
        for variant in variants:
            variant = variant.lower().strip()
            # A variant with a space is a phrase: "not resolved" means pending.
            (phrases if " " in variant else synonyms)[variant] = canonical

    kb = {"guides": guides, "synonyms": synonyms, "vocab": set(synonyms)}
    kb["phrases"] = sorted(phrases.items(), key=lambda p: -len(p[0]))
    # Words too common to carry a match alone ("what time is it" is not about garbage).
    kb["weak"] = {w.lower() for w in raw.get("_weak_words", [])}
    kb["not_typos"] = {w.lower() for w in [*raw.get("_not_typos", []), *raw.get("_other_places", [])]}
    # Subjects outside the app ("weather", "cricket", "movie"), and the app's own core
    # subjects ("garbage", "toilet", "complaint"): see out_of_scope().
    kb["off_topic"] = {w.lower() for w in raw.get("_off_topic_words", [])}
    kb["places"] = {w.lower() for w in raw.get("_other_places", [])}
    kb["core"] = {w.lower() for w in raw.get("_core_words", [])}
    kb["small_talk"] = [
        {**entry, "words": {w.lower() for w in entry.get("words", [])}}
        for entry in raw_guides.get("small_talk", [])
    ]
    # First pass collects the vocabulary, so the second can fix typos against it.
    for guide in guides:
        for example in guide.get("examples", []):
            kb["vocab"].update(_tokens(example, kb, fuzzy=False))
    kb["vocab_list"] = sorted(kb["vocab"])
    # The same phrases by meaning, so typos and other wordings still match:
    # "regeester the comaplin" -> (report, complaint) -> registercomplaint.
    kb["meaning_phrases"] = {}
    for phrase, target in phrases.items():
        seq = [_canonical(w, kb, False) for w in WORD_RE.findall(phrase) if w not in PHRASE_FILLERS]
        if len(seq) >= 2 and all(seq):
            kb["meaning_phrases"].setdefault(tuple(seq), target)
    kb["sounds"] = {}
    for word in kb["vocab_list"]:
        if len(word) >= 5 and word.isalpha() and word not in STOPWORDS:
            kb["sounds"].setdefault(_sound(word), []).append(word)

    docs = [(g, [_tokens(e, kb) for e in g.get("examples", [])]) for g in guides]
    df: dict[str, int] = {}
    for _, examples in docs:
        for word in set().union(*examples) if examples else set():
            df[word] = df.get(word, 0) + 1
    kb["idf"] = {w: math.log(1 + len(docs) / c) for w, c in df.items()}
    kb["docs"] = docs
    # Whether each example asks about the citizen's own things ("my complaints").
    kb["personal"] = [[bool(PERSONAL.search(e)) for e in g.get("examples", [])] for g in guides]
    return kb


def knowledge() -> dict:
    """Rebuilds automatically when either knowledge file is edited."""
    return _load(_mtime(GUIDES_PATH), _mtime(SYNONYMS_PATH))


def load_guides() -> list[dict]:
    return knowledge()["guides"]


def _canonical(word: str, kb: dict, fuzzy: bool) -> str | None:
    if word in STOPWORDS:
        return None
    synonyms, vocab = kb["synonyms"], kb["vocab"]
    # A word known as it is wins over a shortened form ("registered" is not "register").
    if word in synonyms:
        return synonyms[word]
    if word in vocab:
        return word
    candidates = [word]
    if len(word) > 3 and word.endswith("es"):
        candidates.append(word[:-2])
    if len(word) > 3 and word.endswith("s"):
        candidates.append(word[:-1])
    # Simple word endings: "visited" -> visit, "cleaned" -> clean, "sweeping" -> sweep,
    # "raising" -> raise. Only used when the shorter word is known.
    if len(word) > 4 and word.endswith("ed"):
        candidates += [word[:-2], word[:-1]]
    if len(word) > 5 and word.endswith("ing"):
        candidates += [word[:-3], word[:-3] + "e"]
    if word and "\u0980" <= word[0] <= "\u09FF":
        candidates += [word[: -len(e)] for e in BENGALI_ENDINGS if word.endswith(e) and len(word) > len(e) + 1]
    for c in candidates:
        if c in synonyms:
            return synonyms[c]
    for c in candidates:
        if c in vocab:
            return c
    if fuzzy:
        found, corrected = _correct(word, kb)
        if found:
            return corrected
    return word


def _sound(word: str) -> str:
    """How a word sounds, roughly: its consonants after merging letters that sound alike.

    Misspellings usually keep the consonants and get the vowels wrong:
    "gravince", "grievence" and "grievance" all become "grvnk".
    """
    w = word.lower()
    for a, b in SOUND_ALIKE:
        w = w.replace(a, b)
    if not w:
        return ""
    head = "a" if w[0] in "aeiou" else w[0]
    key = head + re.sub(r"[aeiou]", "", w[1:])
    return re.sub(r"(.)\1+", r"\1", key)


def _correct(word: str, kb: dict) -> tuple[bool, str | None]:
    """Fix a misspelled word. Returns (corrected?, meaning); meaning None is a filler word.

    Cached per knowledge version: fuzzy search over the vocabulary is the slow part.
    """
    cache = kb.setdefault("corrections", {})
    if len(cache) > MAX_CACHED_CORRECTIONS:
        cache.clear()  # citizens type endless new words: keep memory bounded
    if word not in cache:
        cache[word] = _find_correction(word, kb)
    return cache[word]


def _find_correction(word: str, kb: dict) -> tuple[bool, str | None]:
    # Ordinary words that look like a typo of a known word but are not one:
    # "every" is not "never", "story" is not "stray", "rain" is not "train".
    # Any real English word is meant as it is: "police" is not "place" (app/scope.py).
    if len(word) < 4 or word in kb["not_typos"] or scope.real_word(word):
        return False, word
    synonyms = kb["synonyms"]
    # 1. One letter off. A typo changes at most about one letter's worth of length
    #    ("toilit", "garbge"), so "weather" is not corrected to "water". A 4-letter
    #    word may gain a letter ("trck" -> track) but not lose one ("play" is not "pay").
    for match in difflib.get_close_matches(word, kb["vocab_list"], n=3, cutoff=0.8):
        change = len(match) - len(word)
        if (0 <= change <= 1) if len(word) == 4 else abs(change) <= 1:
            return True, synonyms.get(match, match)
    # 2. A misspelled filler word ("whcih", "wehre") is dropped like the word itself.
    if difflib.get_close_matches(word, STOPWORD_LIST, n=1, cutoff=0.8):
        return True, None
    # 3. Sounds the same with the vowels wrong ("gravince" -> grievance). Only for
    #    longer words, whose consonants are distinctive enough to identify them.
    if len(word) >= 5:
        best, best_ratio = None, 0.6
        for match in kb["sounds"].get(_sound(word), ()):
            if abs(len(match) - len(word)) > 1:
                continue
            ratio = difflib.SequenceMatcher(None, word, match).ratio()
            if ratio > best_ratio:
                best, best_ratio = match, ratio
        if best:
            return True, synonyms.get(best, best)
    return False, word


def _known(word: str, kb: dict) -> bool:
    """A word the chatbot recognises as is (also after dropping a plural, -ed or -ing ending)."""
    if word in STOPWORDS or word in kb["synonyms"] or word in kb["vocab"]:
        return True
    if len(word) > 3 and word.endswith("s") and _known(word[:-1], kb):
        return True
    stems = []
    if len(word) > 4 and word.endswith("ed"):
        stems += [word[:-2], word[:-1]]
    if len(word) > 5 and word.endswith("ing"):
        stems += [word[:-3], word[:-3] + "e"]
    return any(s in kb["synonyms"] or s in kb["vocab"] for s in stems)


def _split(word: str, kb: dict, depth: int = 0) -> list[str] | None:
    """Split run-together words ("myvan" -> my van, "howtoreach" -> how to reach).

    Only used for a word that is not known on its own, and only when every
    piece is a known word, so real words are never broken up.
    """
    if depth and _known(word, kb) and (len(word) > 1 or word in {"i", "a"}):
        return [word]
    if depth > 3 or len(word) < 2:
        return None
    for i in range(len(word) - 1, 0, -1):
        left, right = word[:i], word[i:]
        if len(left) == 1 and left not in {"i", "a"}:
            continue
        if not _known(left, kb):
            continue
        rest = _split(right, kb, depth + 1)
        if rest:
            return [left] + rest
    return None


def _phrases(text: str, kb: dict) -> str:
    """Known phrases ("want to complain") replaced by their meaning word."""
    for phrase, canonical in kb.get("phrases", ()):
        if phrase in text:
            # Not \b: Python does not count Hindi/Bengali vowel signs (the "ी" of "करनी")
            # as word characters, so \b never matched a phrase ending in one.
            text = re.sub(_NOT_IN_WORD_BEFORE + re.escape(phrase) + _NOT_IN_WORD_AFTER, canonical, text)
    return text


def words(text: str, kb: dict | None = None) -> list[str]:
    """The message's words, with run-together words split apart."""
    kb = kb or knowledge()
    # Bengali writes "did not come" as one word: "আসেনি" = "আসে না".
    text = re.sub(r"আসেনি|\b(?:asheni|aseni|ashe ni|ase ni)\b", "আসে না", text.lower())
    text = _phrases(text, kb)
    # A phrase with a misspelled word ("i want to comaplin"): correct the spelling and
    # look for phrases again, so it means the same as "i want to complain".
    fixed = []
    for word in WORD_RE.findall(text):
        ok, correction = (False, None) if _known(word, kb) or len(word) < 4 else _correct(word, kb)
        if not ok and not _known(word, kb) and len(word) >= 4 and not scope.real_word(word):
            # Phrase words are often filler words, which spelling correction skips ("wnat" -> want).
            # Two letters swapped is the commonest typo: prefer a word with the same letters.
            close = [w for w in STOPWORD_LIST if len(w) == len(word) and sorted(w) == sorted(word)]
            close = close or difflib.get_close_matches(word, STOPWORD_LIST, n=1, cutoff=0.75)
            ok, correction = bool(close), (close[0] if close else None)
        fixed.append(correction if ok and correction else word)
    retried = _phrases(" ".join(fixed), kb)
    if retried != " ".join(fixed):
        text = retried
    out = []
    for word in WORD_RE.findall(text):
        # A misspelled word is corrected, not split: "knowlodge" is not "know lodge".
        if _known(word, kb) or len(word) < 5 or _correct(word, kb)[0]:
            out.append(word)
        else:
            out.extend(_split(word, kb) or [word])
    return out


def _meanings(text: str, kb: dict, fuzzy: bool = True) -> list[tuple[str | None, str | None]]:
    """The text's words in order, each with its meaning (None for a filler word).

    Phrases are matched by meaning, after typos are fixed: "i want to regeester the
    comaplin" reads as (report, complaint) = registercomplaint. Words of a merged phrase
    come back as one pair whose word is None. Other filler words ("can", "i") still
    separate words, so "what complaints can i raise" is not a registration.
    """
    raw = words(text, kb) if fuzzy else WORD_RE.findall(text.lower())
    pairs = [(w, _canonical(w, kb, fuzzy)) for w in raw]
    phrases = kb.get("meaning_phrases") or {}
    if not phrases:
        return pairs
    longest = max(len(k) for k in phrases)
    out, i = [], 0
    while i < len(pairs):
        merged = False
        for size in range(longest, 1, -1):
            picked, j = [], i
            while j < len(pairs) and len(picked) < size:
                word, meaning = pairs[j]
                if word in PHRASE_FILLERS and picked:
                    j += 1
                    continue
                if not meaning or meaning in STOPWORDS:
                    break
                picked.append(meaning)
                j += 1
            if len(picked) == size and tuple(picked) in phrases:
                out.append((None, phrases[tuple(picked)]))
                i, merged = j, True
                break
        if not merged:
            out.append(pairs[i])
            i += 1
    return out


def _tokens(text: str, kb: dict, fuzzy: bool = True) -> set[str]:
    return {m for _, m in _meanings(text, kb, fuzzy) if m and m not in STOPWORDS}


def _analyze(text: str, kb: dict) -> dict:
    """The question's meaning words, and how much each can be trusted.

    strong:  a word the chatbot knows (or a long word with a clear typo) that is
             specific enough to answer on: "toilet", "garbage", "toliet".
    guessed: a short word corrected by guessing ("rain" -> train, "story" -> stray).
    unknown: a word the chatbot does not know at all ("weather", "youtube").
    Weak words ("time", "open", "send") are known but never strong.
    """
    tokens, strong, guessed, unknown = set(), set(), set(), set()
    for word, canonical in _meanings(text, kb):
        if not canonical or canonical in STOPWORDS:
            continue
        tokens.add(canonical)
        if word is None:  # a recognised phrase
            strong.add(canonical)
        elif _known(word, kb):
            if word not in kb["weak"] and canonical not in kb["weak"]:
                strong.add(canonical)
        elif canonical != word:
            (strong if len(word) >= 6 else guessed).add(canonical)
        else:
            unknown.add(canonical)
    return {"tokens": tokens, "strong": strong, "guessed": guessed - strong, "unknown": unknown}


def _trusted(shared: set[str], q: dict) -> bool:
    """A match must rest on at least one strong word, or on two guessed words with
    nothing unexplained ("blod donar" yes; "tell me a story" -> stray, no)."""
    strong = shared & q["strong"]
    if strong:
        # "waste" alone cannot carry a match when another word is
        # unexplained ("tell me dry waste management tips" is not "Garbage" vans).
        return not (strong <= BROAD and q["unknown"])
    return len(shared & q["guessed"]) >= 2 and not q["unknown"]


# The app's services: naming one is enough, whatever else is said ("toilet for ladies").
SERVICES = {"garbage", "vehicle", "toilet", "blood", "donor", "donate", "complaint", "registercomplaint", "district",
            "zone", "dustbin", "drain", "overflow", "pothole", "swept", "scanned", "notification", "tax",
            "light", "cleanliness", "dirty", "idea", "feedback", "blocked", "ticket"}


def _on_topic(guide: dict, shared: set[str], q: dict) -> bool:
    """The match names what the guide is about ("needs" in answer_guides.json), and unless that is
    one of the app's services, the question does not name as many other things: "accident on road"
    is not about reaching the city, "old is gold" not about old complaints (app/scope.py)."""
    needs = guide.get("needs")
    if needs and not shared & set(needs):
        return False
    if guide["id"] == "report_problem" and shared == {"water"}:
        return False  # "water", "glass of water"
    if guide["id"] == "report_problem" and len(shared) >= 2:
        return True  # "plastic bottles thrown on the road": a description names all sorts of things
    if guide["id"] == "report_problem" and "burning" in shared:
        return True  # "dry leaves burning in my area": anything may burn
    return bool(shared & SERVICES) or len(scope.foreign(q["unknown"])) < len(shared)


def blood_group(message: str) -> str | None:
    match = BLOOD_GROUP.search(message)
    if not match:
        return None
    sign = "+" if match.group(2).lower() in ("+", "positive", "pos") else "-"
    return match.group(1).upper() + sign


def _condition_met(condition: str | None, message: str) -> bool:
    if condition == "blood_group":
        return blood_group(message) is not None
    if condition == "near_me":
        # Any word synonyms.json lists for "near" counts too ("kache", "nazdeek").
        return bool(NEAR_ME.search(" ".join(words(message)))) or "near" in _tokens(message, knowledge())
    if condition == "near_or_mine":
        # "my garbage van": vehicles are not assigned to houses, so the nearest one is the answer.
        # "when will the van come": no timetable, so how far the nearest one is.
        return _condition_met("near_me", message) or _condition_met("personal", message) or _condition_met("timing", message)
    if condition == "timing":
        return bool(TIMING.search(message)) and not PAST.search(message)
    if condition == "eligibility":
        return bool(ELIGIBILITY.search(message.lower() + " "))
    if condition == "personal":
        return bool(PERSONAL.search(" ".join(words(message))))
    return True


def _similarity(question: set[str], example: set[str], idf: dict[str, float], described: bool = False) -> float:
    """described: a problem or a service with details we need not know ("dry leaves burning", "toilet in salt lake")."""
    if not question or not example:
        return 0.0

    def weight(word: str) -> float:
        # Words no guide uses still count against the match, real words the most (app/scope.py).
        return (idf.get(word, 1.0) if described else scope.weight(word, idf)) ** 2

    shared = sum(weight(w) for w in question & example)
    return shared / math.sqrt(sum(map(weight, question)) * sum(map(weight, example)))


def understand(message: str, api_name: str | None = None, trusted_only: bool = True) -> list[tuple[float, dict]]:
    """Rank guides for this question, best first. Limit to one API if given.

    A guide with a "when" condition (e.g. the message names a blood group) is
    only considered when the condition holds, and then gets a small boost.
    """
    kb = knowledge()
    q = _analyze(message, kb)
    question = q["tokens"]
    personal = bool(PERSONAL.search(" ".join(words(message, kb))))
    described = bool(question & SERVICES)
    ranked = []
    for (guide, examples), example_personal in zip(kb["docs"], kb["personal"]):
        if api_name and guide["api"] != api_name:
            continue
        if not _condition_met(guide.get("when"), message):
            continue
        # "my" is a filler word for matching, but it still separates "my complaints"
        # (status) from "complaints" (types): a tiny tie-break, never a full point.
        score = max(
            (
                _similarity(question, ex, kb["idf"], described or guide["id"] == "report_problem") + (PERSONAL_TIE_BREAK if mine == personal else 0.0)
                for ex, mine in zip(examples, example_personal)
                if (_trusted(question & ex, q) and _on_topic(guide, question & ex, q) if trusted_only
                    else question & ex & (q["strong"] | q["guessed"]))
            ),
            default=0.0,
        )
        if score <= PERSONAL_TIE_BREAK:
            score = 0.0
        # A strict condition (a blood group named, "near me" said) earns a small boost;
        # "near_or_mine" only widens who may answer, since "my" is in many questions.
        if guide.get("when") and guide["when"] != "near_or_mine" and score > 0:
            score += 0.1
        ranked.append((score, guide))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return ranked


# Fixed phrases built on one of our words that mean something else.
OTHER_MEANING = re.compile(
    r"\bblood\s+(pressure|sugar|test|report|cancer|clot)\b|\bburn(ing)?\s+(belly\s+)?(fat|calories|cd|dvd)\b|"
    r"\b(buy|sell|rent|hire|purchase)(ing)?\s+(a|an|my|the)?\s*(new|old|used)?\s*(truck|van|car|vehicle|bike|lorry|tractor)\b|"
    r"\b(eat|eating|drink|drinking)\s+(the\s+|my\s+)?(waste|garbage|trash|rubbish|compost|plastic)\b|"
    r"\b(bites?|sting)\s+(treatment|cream|medicine|remedy|cure)\b|\b(old|bad|good|childhood)\s+memories\b|"
    r"\b(love|marriage|relationship|family|husband|wife|money|financial|job|career|exam|study|studies|health|skin|hair|"
    r"stomach|back|knee|tooth|teeth|sleep|mental|personal|business|visa|loan)\s+(problems?|issues?|solutions?)\b|"
    r"\b(share|stock|stocks|equity)\s+market\b|\b(sensex|nifty|mutual\s+funds?|crypto|bitcoin|forex|intraday)\b|"
    r"\b(buy|order|shop)\b(?!.*\b(bins?|dustbins?|compost\w*)\b).*\bonline\b|"
    r"\b(boss|husband|wife|friend|boyfriend|girlfriend|teacher|neighbou?r|brother|sister|life|job|phone|team)\s+is\s+(a\s+|such\s+|total\s+)*(garbage|trash|rubbish)\W*$|"
    r"^\W*how\s+(to|do\s+i|can\s+i|do\s+plants)\s+(wash\s+(my\s+)?clothes|charge\s+(a\s+|my\s+|the\s+)?\w*\s?(battery|phone|mobile|laptop)|make\s+(their\s+)?food)\W*$|"
    # National programmes: not about sorting waste ("swachh bharat toilet near me" is still a toilet question).
    r"^\W*((what\s+is|what's|about|tell\s+me\s+about)\s+)?(the\s+)?(swachh?\s+bharat(\s+(mission|abhiyan))?(\s+urban)?|"
    r"swachh?\s+s[au]rvekshan|sbm)(\s+(kya\s+hai|ki|kee))?\W*$|"
    r"^\W*(স্বচ্ছ (ভারত( মিশন)?|সর্বেক্ষণ)( কী| কি)?|स्वच्छ (भारत( मिशन)?|सर्वेक्षण)( क्या है)?)\W*$", re.IGNORECASE)


def out_of_scope(message: str) -> bool:
    """A question about something other than the app: "weather in kolkata tomorrow",
    "latest cricket news", "where can i buy a phone". It names an off-topic subject
    and none of the app's core subjects ("toilet near the cricket ground" is in scope)."""
    if OTHER_MEANING.search(message):
        return True
    kb = knowledge()
    said = {w for w in words(message, kb)}
    said |= {w[:-1] for w in said if len(w) > 3 and w.endswith("s")}
    tokens = _tokens(message, kb)
    # Another country ("capital of France"), unless asking how to travel from there.
    elsewhere = said & kb["places"] and not tokens & TRAVEL
    if not said & kb["off_topic"] and not elsewhere:
        return False
    return not (tokens & kb["core"])


def small_talk(message: str) -> dict | None:
    """Greetings, thanks and "help": answered when every word of the message is one of an entry's words."""
    words = WORD_RE.findall(message.lower())
    if not words:
        return None
    for entry in knowledge()["small_talk"]:
        if all(w in entry["words"] for w in words):
            return entry
    return None


def retrieve(api_name: str, message: str) -> dict | None:
    """Best guide within one API (used when the API is already known)."""
    ranked = understand(message, api_name)
    return ranked[0][1] if ranked else None


def suggestions(message: str, limit: int = 3) -> list[str]:
    """Example questions from the closest guides, for "did you mean" replies."""
    seen, out = set(), []
    # Guessed typos may suggest ("toilt" -> "Did you mean ... toilets?"), never answer.
    for score, guide in understand(message, trusted_only=False):
        if score <= 0 or not guide.get("api") or guide["api"] in seen:
            continue
        seen.add(guide["api"])
        out.append(guide["examples"][0])
        if len(out) == limit:
            break
    return out


# ---------- prepare steps ----------

def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle (haversine) distance in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _plain_text(value: Any) -> str:
    """Strip HTML tags (city info is returned as HTML) and tidy whitespace."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


def _cleanliness_only(records, ctx):
    clean = [r for r in records if "clean" in str(r.get("categoryNameEn", "")).lower()]
    return clean or records


def _slash_variants(name: str) -> list[str]:
    """"visit lane/house" -> ["visit lane", "visit house"]; a name without "/" is itself."""
    match = re.search(r"(\w+)\s*/\s*(\w+)", name)
    if not match:
        return [name]
    out = []
    for choice in (match.group(1), match.group(2)):
        out += _slash_variants(name[:match.start()] + choice + name[match.end():])
    return out


def issue_list(category: dict) -> list[dict]:
    """A category's issues, safely: the live API may send none, null, or odd entries."""
    issues = category.get("issues") if isinstance(category, dict) else None
    return [i for i in issues if isinstance(i, dict)] if isinstance(issues, list) else []


# Everyday wordings of an issue whose API name uses other words: every group needs one of its
# words in the question. Used only when the live list has that issue, so nothing is filed under
# a complaint type the app does not have.
_NOT_COME = {"reach", "aayi", "aaya", "ayi", "aya", "ashe", "asheni", "aseni", "asche", "আসেনি", "আসে", "আসছে", "आई", "आयी", "आया", "आती"}
ISSUE_HINTS = [
    ([{"dead"}, {"animal"}], "Dead animal lifting issue"),
    ([{"vehicle"}, {"not", "আসেনি", "asheni", "aseni"}, _NOT_COME], "Waste not collected"),
    ([{"street", "road"}, {"not"}, {"swept", "sweep", "sweeping", "clean", "cleaned"}], "Street not cleaned"),
    ([{"garbage"}, {"street", "road"}, {"lying", "piled", "scattered", "पड़ा", "পড়ে", "pada", "pore"}], "Litter accumulation"),
]


def find_issue(records: list, message: str) -> tuple[dict | None, dict | None]:
    """The complaint issue and category that fit the problem described.

    Returns (issue, category): both when one issue fits, (None, category) when only
    the category is clear, (None, None) otherwise. Used to answer "how do I report
    this" and to pre-fill ComplaintTypeId when registering a complaint.
    """
    kb = knowledge()
    question = _tokens(message, kb)

    # An issue fits only if the question has every word of its name ("not" may be
    # left out, as in "nobody picked up the garbage"). Sharing "street" and "not"
    # does not make "street light not working" a "Street not swept" issue.
    fits = []
    for r in records:
        for issue in issue_list(r):
            name = issue.get("issueNameEn")
            if not name:
                continue
            # "/" means "or" in issue names: "Collector did not visit lane/house" fits a
            # question about the lane or about the house, so it does not need both words.
            for variant in _slash_variants(name):
                words = _tokens(variant, kb) - {"not"}
                if words and words <= question:
                    fits.append((_similarity(question, _tokens(variant, kb), kb["idf"]), issue, r))
                    break
    fits.sort(key=lambda item: item[0], reverse=True)
    if fits and (len(fits) == 1 or fits[0][0] > fits[1][0]):
        return fits[0][1], fits[0][2]
    if not fits:
        for groups, name in ISSUE_HINTS:
            if all(group & question for group in groups):
                for r in records:
                    for issue in issue_list(r):
                        if issue.get("issueNameEn") == name:
                            return issue, r

    # Otherwise a category fits if the question has its main (last) word: "toilet" for "Public Toilet".
    # "waste" is never the main word: every waste message has it ("garbage" is a synonym), so
    # "Bulk Waste / Special Waste" would take "garbage collector did not come". Its main word is "special".
    def main_word(r):
        words = [_canonical(w, kb, fuzzy=False) for w in re.findall(r"[a-z]+", str(r.get("categoryNameEn", "")).lower())]
        words = [w for w in words if w != _canonical("waste", kb, fuzzy=False)]
        return words[-1] if words else None
    candidates = [r for r in records if main_word(r) in question]
    return None, candidates[0] if len(candidates) == 1 else None


UNMATCHED_PROBLEM_INTRO = "Which category fits your problem? The app takes complaints in these {count} categories:"
UNMATCHED_PROBLEM_NOTE = ("If your problem is not one of these, the app cannot take it as a complaint. "
                          "Please contact your municipality office.")


def _match_issue(records, ctx):
    """Name the complaint issue (or category) that fits the problem described, and list it first."""
    issue, best = find_issue(records, ctx["message"])
    shown = localize_record(best) if best is not None else None
    if issue is not None:
        ctx["match_line"] = trf('This sounds like "{issue}" under {category}.', issue=localize_record(issue)["issueNameEn"],
                                category=shown.get("categoryNameEn", "complaints")) + "\n"
    elif best is not None:
        ctx["match_line"] = trf("This fits the {category} category.", category=shown.get("categoryNameEn", "")) + "\n"
    if best is not None:
        records = [best] + [r for r in records if r is not best]
    else:
        # Fits no category (e.g. "street light not working"): say so, rather than suggest
        # filing it under a waste category. Uses the live list, so a new category is picked up.
        ctx["intro_override"] = UNMATCHED_PROBLEM_INTRO
        ctx["extra_note"] = UNMATCHED_PROBLEM_NOTE
        ctx["unmatched_problem"] = True
    return records


def _resolution(records, ctx):
    for r in records:
        status = str(r.get("status", "")).strip()
        if status.lower() in RESOLVED:
            r["resolved_text"] = tr("Yes, resolved")
        elif status.lower() in REJECTED:
            r["resolved_text"] = trf("No, it was closed as {status}", status=tr(status))
        else:
            r["resolved_text"] = trf("Not yet ({status})", status=tr(status) or tr("status unknown"))
    return records


def _pending_only(records, ctx):
    return [r for r in records if str(r.get("status", "")).strip().lower() not in RESOLVED | REJECTED]


def _latest_only(records, ctx):
    # The status API is assumed to return the latest complaint first.
    return records[:1]


# "near Sealdah station", "in Salt Lake", "at Esplanade": the question names a place.
PLACE_WORDS = re.compile(r"\b(near|nearby|at|in|around|beside|opposite|behind|paas|close to|next to)\b", re.IGNORECASE)


def _filter_place(records, ctx):
    """If the question names a place, keep the records whose name or address mention it.

    Words that the guides for this API use anyway ("public", "toilet", "near",
    "location"...) are not place words, so "nearest public toilet" is not a place
    search but "toilet near Kolkata station" is (it matches "Sealdah Station").
    """
    if not PLACE_WORDS.search(ctx["message"]):
        return records
    kb = knowledge()
    generic = {"city"}
    for guide, examples in kb["docs"]:
        if guide["api"] == ctx["guide"]["api"]:
            for example in examples:
                generic |= example
    place = _tokens(ctx["message"], kb) - generic
    if not place:
        return records

    scored = []
    for r in records:
        words = _tokens(" ".join(str(v) for v in r.values() if isinstance(v, str)), kb, fuzzy=False)
        score = sum(kb["idf"].get(w, 1.0) for w in place & words)
        if score > 0:
            scored.append((score, r))
    if scored:
        scored.sort(key=lambda pair: pair[0], reverse=True)
        ctx["place_found"] = True
        ctx["intro_override"] = ctx["guide"].get("place_intro")
        return [r for _, r in scored]
    ctx["extra_note"] = ctx["guide"].get("place_not_found")
    return records


# Coordinate field names. Toilets use latitude/longitude (API doc section 7). The live
# garbage-vehicle fields are not documented yet, so the common spellings are accepted.
LAT_KEYS = ("latitude", "lat", "currentlatitude", "currentlat", "vehiclelatitude", "vehiclelat")
LON_KEYS = ("longitude", "lng", "lon", "long", "currentlongitude", "currentlong", "currentlng",
            "vehiclelongitude", "vehiclelong", "vehiclelng")
COORD_KEYS = set(LAT_KEYS) | set(LON_KEYS)


def _number(value: Any) -> float | None:
    """A coordinate may arrive as a number or as text ("22.57")."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _coords(record: dict) -> tuple[float, float] | None:
    by_lower = {str(k).lower(): v for k, v in record.items()}
    lat = next((n for k in LAT_KEYS if (n := _number(by_lower.get(k))) is not None), None)
    lon = next((n for k in LON_KEYS if (n := _number(by_lower.get(k))) is not None), None)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def _sort_by_distance(records, ctx):
    records = _filter_place(records, ctx)
    if ctx.get("place_found"):
        # The citizen asked about a named place, not where they are now.
        return records
    location = ctx.get("location")
    if not location:
        ctx["extra_note"] = ctx.get("extra_note") or ctx["guide"].get("no_location")
        return records
    with_coords, without = [], []
    for r in records:
        point = _coords(r)
        if point:
            r["distance_km"] = f"{_distance_km(location[0], location[1], *point):.1f}"
            with_coords.append(r)
        else:
            without.append(r)
    if not with_coords:
        ctx["extra_note"] = ctx["guide"].get("no_coords") or tr("The API did not return coordinates, so distance cannot be calculated.")
    with_coords.sort(key=lambda r: float(r["distance_km"]))
    limit = ctx["guide"].get("limit")
    if limit and with_coords:
        # e.g. "where is my van": only the nearest one matters.
        ctx["intro_override"] = ctx["guide"].get("limit_intro")
        return with_coords[:limit]
    return with_coords + without


def _group_by_blood_group(records, ctx):
    groups: dict[str, list[str]] = {}
    for r in records:
        name = r.get("bD_Name") or "Donor"
        label = f"{name} ({r['bD_District']})" if r.get("bD_District") else name
        groups.setdefault(str(r.get("bD_BGType") or tr("Not given")).strip(), []).append(label)
    ctx["total"] = len(records)
    return [{"group": g, "count": len(n), "names": ", ".join(n)} for g, n in sorted(groups.items())]


def _filter_blood_group(records, ctx):
    wanted = blood_group(ctx["message"])
    ctx["group"] = wanted
    return [r for r in records if str(r.get("bD_BGType", "")).strip().upper() == wanted]


# Words that only say "about the city" and do not narrow down which paragraph to show.
CITY_GENERIC = {"city", "information", "fact", "facts",
                # "about", "tell", "my" in Bengali, Hindi and their Roman spellings: "শহর সম্পর্কে বলুন"
                "সম্পর্কে", "বিষয়ে", "ব্যাপারে", "নিয়ে", "বলুন", "বলো", "বল", "জানান", "আমার", "আমাদের",
                "बारे", "में", "बताओ", "बताइए", "बताएं", "बतायें", "मेरे", "मेरा", "हमारे",
                "somporke", "sompork", "bishoye", "niye", "bolo", "bolun", "amar", "amader",
                "baare", "bare", "mein", "me", "batao", "bataiye", "bataye", "mere", "mera", "hamare"}


def _city_text(records, ctx):
    """_html_to_text, with the paragraph titles ("Food", "Heritage") in the reply language when known."""
    return [{**r, "title": tr(str(r["title"]).strip())} for r in _html_to_text(records, ctx)]


def _html_to_text(records, ctx):
    """Turn city info HTML into text, and keep only the paragraphs that answer the question.

    "Capital of West Bengal" shows the paragraph that mentions the capital.
    "Tell me about my city" (no specific words) shows every paragraph.
    """
    for r in records:
        r["text"] = _plain_text(r.get("cityinfo"))
        r.setdefault("title", r.get("cityAttraction") or "City")
    records = [r for r in records if r["text"]]

    kb = knowledge()
    focus = _tokens(ctx["message"], kb) - CITY_GENERIC
    if not focus or not records:
        return records
    # The API groups city information into categories (City Info, Heritage, Tourism,
    # Culture, Food, Nature). A question naming one ("famous food") gets just that one.
    # When several match, the most specific word wins: in "famous food", "famous" fits
    # Heritage and Tourism but "food" fits only Food, so Food is shown.
    by_word: dict[str, list] = {}
    for r in records:
        for w in focus & _tokens(f"{r['title']} {r.get('cityAttraction', '')}", kb, fuzzy=False):
            by_word.setdefault(w, []).append(r)
    if by_word:
        return min(by_word.values(), key=len)
    scored = []
    for r in records:
        words = _tokens(f"{r['title']} {r['text']}", kb, fuzzy=False)
        score = sum(kb["idf"].get(w, 1.0) for w in focus & words)
        scored.append((score, r))
    matching = [r for score, r in sorted(scored, key=lambda p: p[0], reverse=True) if score > 0]
    if matching:
        return matching
    ctx["city_intro"] = tr("I couldn't find that in the city information. Here is what is available:") + "\n"
    return records


def _travel_modes(records, ctx):
    labels = (("byRoad", "By road"), ("byTrain", "By train"), ("byAir", "By air"))
    data = records[0] if records else {}
    return [{"mode": tr(label), "text": data[field]} for field, label in labels if data.get(field)]


PREPARE: dict[str, Callable[[list, dict], list]] = {
    "cleanliness_only": _cleanliness_only,
    "match_issue": _match_issue,
    "resolution": _resolution,
    "pending_only": _pending_only,
    "latest_only": _latest_only,
    "sort_by_distance": _sort_by_distance,
    "filter_place": _filter_place,
    "group_by_blood_group": _group_by_blood_group,
    "filter_blood_group": _filter_blood_group,
    "html_to_text": _city_text,
    "travel_modes": _travel_modes,
}


# ---------- rendering ----------

def _records(api_name: str, payload: Any) -> list[dict]:
    if api_name == "grievance_status" and isinstance(payload, dict) and "grievanceList" not in payload:
        payload = {"grievanceList": payload.get("data")}  # the live API's list is "data"
    if api_name == "zone_list":
        # The JSON wrapper is not documented: accept a bare list or any list inside.
        if isinstance(payload, list):
            data = payload
        elif isinstance(payload, dict):
            data = next((v for v in payload.values() if isinstance(v, list)), [])
        else:
            data = []
    else:
        data = payload.get(RECORDS_FIELD.get(api_name, ""), []) if isinstance(payload, dict) else []
        if isinstance(data, dict):
            data = [data]
    records = [dict(r) for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    records = test_data.without_test(api_name, records)  # "Test Zone", "Sample Donor": app-testing entries

    if api_name == "grievance_types":
        for r in records:
            r["issue_names"] = ", ".join(i["issueNameEn"] for i in issue_list(r) if i.get("issueNameEn"))
    if api_name == "garbage_vehicles":
        for r in records:  # the live API's spelling (checked 2026-12-16)
            if not r.get("vehicleNumber") and r.get("vehcileNumber"):
                r["vehicleNumber"] = r["vehcileNumber"]
    if api_name == "grievance_status":
        # The live API's field names (checked 2026-12-04) differ from the names the answer templates use.
        for r in records:
            for ours, live in (("grievanceId", "complaintNo"), ("issueName", "complaintType"),
                               ("submittedOn", "complaintDate"), ("remark", "remarks")):
                if r.get(ours) in (None, "") and r.get(live) not in (None, ""):
                    r[ours] = r[live]
    return records


def _fill(template: str, fields: dict) -> str | None:
    """Fill a template, or return None if any field it uses is missing or empty."""
    template = tr(template)
    names = [name for _, name, _, _ in Formatter().parse(template) if name]
    if any(fields.get(n) in (None, "") for n in names):
        return None
    return template.format_map(fields)


def _fill_loose(template: str | None, fields: dict) -> str:
    """For intros and notes: unknown fields become blank instead of failing."""
    if not template:
        return ""
    template = tr(template)
    names = [name for _, name, _, _ in Formatter().parse(template) if name]
    return template.format_map({n: fields.get(n, "") for n in names})


def render(
    api_name: str,
    payload: Any,
    message: str = "",
    location: tuple[float, float] | None = None,
    guide: dict | None = None,
) -> dict:
    """Reframe one API response into the displayed answer. Returns answer + guide id."""
    guide = guide or retrieve(api_name, message)
    if not guide:
        return {"answer": tr(NO_DATA), "guide": None}

    ctx: dict[str, Any] = {"message": message, "location": location, "guide": guide}
    records = _records(api_name, payload)

    # Hidden fields are dropped before anything reads the records, except coordinates:
    # the distance step needs them, so they are dropped right after it.
    hidden = {k.lower() for k in guide.get("hide_fields", [])}
    records = [{k: v for k, v in r.items() if k.lower() not in hidden - COORD_KEYS} for r in records]

    if records and guide.get("prepare"):
        records = PREPARE[guide["prepare"]](records, ctx)
    records = [{k: v for k, v in r.items() if k.lower() not in hidden} for r in records]
    # Replying in Bengali: use the Bengali names the API already sends (categoryNameMr...).
    records = [localize_record(r) for r in records]
    if api_name in ("grievance_status", "garbage_vehicles"):  # statuses: data/i18n has the usual ones
        for r in records:
            for field in ("status", "remark", "vehicleStatus"):
                if isinstance(r.get(field), str):
                    r[field] = tr(r[field].strip())
    if api_name == "grievance_types":
        for r in records:
            r["issue_names"] = ", ".join(i["issueNameEn"] for i in issue_list(r) if i.get("issueNameEn"))
    ctx.setdefault("count", len(records))

    if not records:
        return {"answer": _fill_loose(guide.get("empty"), ctx) or tr(NO_DATA), "guide": guide["id"]}

    lines = []
    for r in records:
        line = next((t for t in (_fill(tpl, {**ctx, **r}) for tpl in guide["item"]) if t), None)
        if line:
            lines.append(line)

    if not lines:
        fallback = _fill_loose(guide.get("item_fallback"), ctx) or tr(NO_DATA)
        return {"answer": fallback, "guide": guide["id"]}

    style = guide.get("style", "numbered")
    if style == "paragraphs":
        body = "\n\n".join(lines)
    elif style == "lines":
        body = "\n".join(lines)
    else:
        body = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))

    intro = ctx.get("intro_override") or guide.get("intro")
    parts = [p for p in (_fill_loose(intro, ctx), body) if p]
    answer = "\n".join(parts)
    for extra in (tr(ctx.get("extra_note")), _fill_loose(guide.get("tip"), ctx)):
        if extra:
            answer += "\n\n" + extra
    reply = {"answer": answer, "guide": guide["id"], "note": condition_note(guide, message),
             "unmatched_problem": bool(ctx.get("unmatched_problem"))}
    if images := _images(records):
        reply["images"] = images
    return reply


# Pictures come only from the department's own servers, over https (the city info API sends
# links such as https://wbrewardimages.ictsbmwb.com/Images/CityInfoImages/...).
IMAGE_HOSTS = (".ictsbmwb.com",)
MAX_IMAGES = 8
HIDDEN_PICTURES_PATH = RAG_DIR / "city_pictures_hidden.json"


def _hidden_pictures() -> set[str]:
    """File names of department pictures not to show (data/rag/city_pictures_hidden.json): pictures
    that do not show their section, such as a logo under "Tourism". Re-read when the file changes."""
    try:
        return _hidden_pictures_at(HIDDEN_PICTURES_PATH.stat().st_mtime)
    except OSError:
        return set()


@lru_cache(maxsize=1)
def _hidden_pictures_at(_mtime: float) -> set[str]:
    data = json.loads(HIDDEN_PICTURES_PATH.read_text(encoding="utf-8"))
    return {str(h["file"]).lower() for h in data.get("hidden", []) if h.get("file")}


def _images(records: list[dict]) -> list[dict]:
    """The pictures the API sends with the shown records, as {"src", "caption"}: one per section,
    so each caption is its own section's (the API gives the same picture to "My City" and
    "Heritage"), or all of them when one section is shown. Inactive pictures and links to
    other sites are left out."""
    from urllib.parse import urlparse
    out, seen, hidden = [], set(), _hidden_pictures()
    for r in records:
        for img in r.get("cityImages") or []:
            url = str(img.get("cityImgUrl") or "").strip() if isinstance(img, dict) else ""
            link = urlparse(url)
            if not url or img.get("isActive") is False or url in seen or link.scheme != "https" \
                    or not (link.hostname or "").lower().endswith(IMAGE_HOSTS) \
                    or link.path.rsplit("/", 1)[-1].lower() in hidden:
                continue
            seen.add(url)
            out.append({"src": url, "caption": str(r.get("title") or "")})
            if len(records) > 1:
                break
    return out[:MAX_IMAGES]


def condition_note(guide: dict, message: str) -> str | None:
    """A guide's "notes_when": {"near_me": "...", "personal": "..."}: a caveat said only
    when the question asks for something the API cannot do. First match wins."""
    for condition, text in guide.get("notes_when", {}).items():
        if _condition_met(condition, message):
            return tr(text)
    return None
