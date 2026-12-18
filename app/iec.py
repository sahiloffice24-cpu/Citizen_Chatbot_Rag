"""Waste IEC answers: "Where do I throw my old shoes?" -> which bin, why, how, and the source.

    Citizen: "where can i put my old shoes"     (or "purana juta kothay felbo", "पुराने जूते कहाँ फेंकें")
    Bot:     👟 Old shoes or chappals → 🔵 Blue bin (dry waste)
             Why: Shoes are made of rubber, leather, cloth or plastic, which do not rot like food.
             How: Keep it dry and hand it over with dry waste. If the item can still be used, ...
             Source: SWM Rules 2016, Rule 3(1)(19) · SBM-U 2.0 guidelines, section 6.1 (p. 45)

What it answers:
  - an item ("battery", "where do I throw a diaper?", "is a tetra pack recyclable?")
  - a category or bin ("what is wet waste?", "what goes in the blue bin?")
  - how to segregate ("how do I segregate waste?", "how many bins?")
  - an item it does not know ("where do I throw my yoga mat?"): it asks what the item is
    made of, with buttons, instead of guessing, and logs the item name so it can be added.

Nothing is generated: every answer is assembled from data/iec/waste_items.json (items)
and data/iec/waste_categories.json (bins, advice and the document references), which the
department can edit without a code change. Until both files are marked "approved", every
answer carries `sample_content` and a note saying so.

It is kept apart from the existing question matcher (app/rag.py). An item question is
recognised only when the message names a catalogue item and asks where it goes (or names
nothing but the item), so questions about complaints, toilets, vans and the rest are
answered exactly as before. The unknown-item question is asked only for messages the
chatbot would otherwise not understand.
"""
import difflib
import json
import os
import re
import unicodedata
import time
from functools import lru_cache
from pathlib import Path

from . import flows, pictures, scope
from .i18n import get_lang, tr, trf

ROOT = Path(__file__).resolve().parent.parent
IEC_DIR = ROOT / "data" / "iec"
ITEMS_PATH = IEC_DIR / "waste_items.json"
CATEGORIES_PATH = IEC_DIR / "waste_categories.json"
WORD_FORMS_PATH = IEC_DIR / "word_forms.json"
FLOW = "iec_material"

WORD = re.compile(r"[a-z0-9ऀ-ॿঀ-৿]+")
LATIN = re.compile(r"^[a-z0-9]+$")
NOTE = re.compile(r"\s*\([^)]*\)")  # "Used cooking oil (UCO)" is also asked as "used cooking oil"
# Bengali word endings ("জুতোগুলো", "বোতলটা", "ব্যাটারির"): tried off a word that is not known.
BENGALI_ENDINGS = ("গুলো", "গুলি", "টার", "টির", "দের", "টা", "টি", "ের", "কে", "তে", "র", "ে")
HINDI_ENDINGS = ("ों", "ें", "ाएं", "ियां", "ियाँ", "ी", "े", "ा")
# The dot under a letter (nukta) is typed by some keyboards and not others: "फ़ोन" = "फोन", "য়" = "য়".
NUKTA = re.compile("[\u093c\u09bc]")

# Words that never decide which item it is: "my old shoes" = "shoes".
FILLERS = {
    "a", "an", "the", "my", "our", "your", "this", "that", "these", "those", "some", "any", "old", "used", "empty",
    "waste", "of", "from", "and", "or", "with", "it", "its", "one", "bit", "little",
    "purana", "purani", "purane", "puratan", "puraton", "khali", "ek", "kuch", "kichu", "amar", "mera", "meri", "mere",
    "পুরোনো", "পুরনো", "পুরানো", "ব্যবহৃত", "খালি", "ভাঙা", "আমার", "একটা", "একটি", "কিছু", "এই", "ওই",
    "पुराना", "पुरानी", "पुराने", "इस्तेमाल", "किया", "की", "हुई", "हुआ", "खाली", "टूटा", "टूटी", "टूटे", "मेरा", "मेरी", "मेरे",
    "एक", "कुछ", "यह", "ये", "वो", "का", "के",
    # Everyday Hinglish/Benglish that describes the item, never names it: "bacha hua khana" = "khana",
    # "kele ka chilka" = "kela chilka", "kharab mobile" = "mobile", "rater bachi khabar" = "khabar".
    "ka", "ke", "ko", "hua", "hui", "hue", "huwa", "huye", "bacha", "bachi", "bache", "bach", "baki", "baaki", "kucha",
    "kharab", "kharaab", "khrab", "tuta", "toota", "tooti", "tuti", "tute", "toote", "tut", "gaya", "gayi", "gaye",
    "gya", "wala", "wali", "wale", "raat", "rater", "kal", "ye", "yeh", "woh", "vo", "expiry", "expire",
    "bachhe", "bacche", "baccha", "bachche", "bachcha", "er",
}
# Question words, also not part of an item: "where do i throw" leaves nothing to match.
QUESTION_WORDS = {
    "where", "which", "what", "how", "should", "shall", "can", "could", "do", "does", "did", "i", "we", "you", "is", "are",
    "to", "in", "into", "on", "at", "it", "be", "go", "goes", "kahan", "kaha", "kidhar", "kis", "kaun", "kon", "kothay",
    "kothae", "kotha", "kya", "ki", "kono", "please", "pls", "tell", "me", "about", "now", "here", "for", "i'm",
    "e", "te", "jay", "jaay", "jai", "jaata", "jata", "jati", "jaati",
    "hai", "hain", "ho", "hota", "hoti", "hote", "bolte", "bole", "bojhay", "karu", "karun", "kare", "kore", "korbo", "kori", "jabe", "jayega", "jaega", "jaye", "jaay",
    "কোথায়", "কোথা", "কোন", "কী", "কি", "কিভাবে", "কীভাবে", "আমি", "আছে", "হবে", "করব", "করবো", "করি", "যাবে",
    "কাকে", "দিয়ে", "নিয়ে", "জন্য", "এটা", "এটি", "সেটা",
    "হয়", "বলে", "বলতে", "বোঝায়", "যায়", "যায়", "যাবে", "যাচ্ছে",
    "होता", "होती", "होते", "मतलब", "बताओ", "बताइए",
    "कहाँ", "कहां", "किस", "किसमें", "कौन", "कौनसे", "कौन-से", "क्या", "कैसे", "मैं", "हम", "है", "हैं", "में", "को", "से",
    "पर", "करूं", "करूँ", "करें", "जाएगा", "जाएगी", "जाए", "लिए", "जाता", "जाती", "जाते",
}
# Asking where something goes. Latin words also match by start ("recyclable" -> "recycl").
INTENT_WORDS = {
    "throw", "thrown", "toss", "dispose", "disposal", "discard", "put", "bin", "dustbin", "dump", "rid", "keep",
    "give", "sell", "wet", "dry", "hazardous", "phek", "phenk", "fek", "fenk", "phenke", "phenku", "fenku", "dalu",
    "daalu", "dalna", "daalna", "dale", "daale", "felbo", "feli", "fele", "felte", "fela", "felbe", "rakhbo", "rakhu",
    "dalo", "daalo", "dalein", "daalein", "dalen", "dalun", "daalun", "fenke", "fenkna", "fekna", "feke", "fekun",
    "phenkna", "phenkein", "phenken", "fenkein", "fenkun", "rakhe", "rakhna", "rakhen", "rakho", "de", "du", "dena",
    "dein", "dun", "doon", "debo", "dibo", "dao",
    "ফেলব", "ফেলবো", "ফেলি", "ফেলে", "ফেলতে", "ফেলা", "ফেলব", "বিন", "বিনে", "ডাস্টবিন", "রাখব", "রাখবো", "দেব", "দেবো",
    "ভেজা", "শুকনো",
    "फेंक", "फेंकें", "फेंकूं", "फेंकूँ", "फेंके", "फेंकना", "फेंकने", "फेंकू", "डालें", "डालूं", "डालूँ", "डालना",
    "डाले", "डिब्बे", "डिब्बा", "डस्टबिन", "रखें", "रखूं", "रखूँ", "दें", "दूं", "गीला", "सूखा",
}
INTENT_PREFIXES = ("recycl", "compost", "segregat", "dispos", "discard", "throw", "phen", "phek", "fenk")
# The strongest signs that the citizen wants to get rid of something (for the unknown-item question).
STRONG_INTENT = {"throw", "thrown", "dispose", "disposal", "discard", "dump", "phek", "phenk", "fek", "fenk", "phenke",
                 "phenku", "felbo", "feli", "fele", "felte", "fela", "ফেলব", "ফেলবো", "ফেলি", "ফেলতে", "ফেলা",
                 "फेंक", "फेंकें", "फेंकूं", "फेंकूँ", "फेंकना", "फेंकने", "फेंकू", "फेंके"}
# Not an item: general waste words, so "where do i throw garbage" is not an unknown item.
GENERAL_WASTE = {"garbage", "trash", "rubbish", "kachra", "kachara", "kooda", "kuda", "moyla", "aborjona", "litter",
                 "waste", "ময়লা", "আবর্জনা", "বর্জ্য", "কচরা", "कचरा", "कूड़ा", "कूड़े", "कूडा", "everything", "things",
                 "thing", "stuff", "item", "items", "jinish", "jinis", "cheez", "cheeze", "সব", "জিনিস", "चीज़", "चीज",
                 "सामान", "samaan", "saman", "daily", "today", "home", "house", "ghar", "bari", "বাড়ি", "घर", "near",
                 "nearby", "area", "road", "street", "outside", "where", "bahar"}
# Asking (not telling): "WHERE do I throw…", "WHICH bin…", "kothay felbo". The unknown-item
# question needs one, so "I want to throw a party" is not taken for an item.
WHERE_WORDS = {"where", "which", "how", "kahan", "kaha", "kidhar", "kis", "kon", "kothay", "kothae", "kotha", "kivabe",
               "kaise", "কোথায়", "কোন", "কিভাবে", "কীভাবে", "কোনটায়", "कहाँ", "कहां", "किस", "किसमें", "कैसे", "कौन"}
# Telling about a problem: "plastic bottles thrown on the road", "my green bin is broken". Without a
# question word, such a message goes to the complaint answers first (an item answer is given only
# if nothing else understands it).
COMPLAINT_CUES = {
    "complaint", "complain", "report", "overflow", "overflowing", "full", "lying", "dumped", "thrown", "burning",
    "burnt", "burn", "dirty", "smell", "smelling", "stink", "stinking", "nobody", "not", "no", "never", "nahi",
    "collected", "picked", "provided", "given", "missing", "stolen", "road", "street", "lane", "drain", "people",
    "someone", "everywhere", "rasta", "rastay", "sadak", "gali", "nali", "nala", "rakhche", "rekheche", "pada",
    "padi", "pade", "fela", "feleche", "phenka", "phenki",
    "রাস্তা", "রাস্তায়", "গলি", "নর্দমা", "নর্দমায়", "রেখেছে", "রাখছে", "ফেলেছে", "ফেলে রেখেছে", "পড়ে", "না", "নেই",
    "উপচে", "পোড়াচ্ছে", "অভিযোগ",
    "सड़क", "गली", "नाली", "फेंका", "फेंकी", "फेंके", "पड़ा", "पड़ी", "पड़े", "नहीं", "जला", "जलाया", "शिकायत", "भरा",
}
# What state the thing is in: "broken bulb", "greasy pizza box", "tube light kharap hoye geche". Said with an item
# and nothing else, the citizen asks what to do with it (no complaint type is about a broken bulb).
STATE_WORDS = {
    "broken", "fused", "dead", "old", "used", "empty", "torn", "damaged", "expired", "greasy", "oily", "leftover",
    "spoiled", "spoilt", "rotten", "stale", "cracked", "useless", "waste", "unused", "worn", "kharap", "kharab", "khrab",
    "nosto", "nashto", "bhanga", "bhanga", "purano", "puran", "purana", "purani", "purane", "tuta", "tuti", "toota",
    "tooti", "toota", "phata", "fata", "phati", "bekar", "hoye", "geche", "gechhe", "gelo", "ho", "gaya", "gayi", "gya",
    "ভাঙা", "ভাঙ্গা", "নষ্ট", "পুরনো", "পুরানো", "খারাপ", "ফাটা", "ছেঁড়া", "বাসি", "পচা", "হয়ে", "হয়ে", "গেছে", "গেল",
    "टूटा", "टूटी", "टूटे", "पुराना", "पुरानी", "पुराने", "खराब", "ख़राब", "फटा", "फटी", "बेकार", "बासी", "सड़ा", "हो",
    "गया", "गई", "गयी",
}
DO_WITH = (("do", "with"), ("kya", "karu"), ("kya", "karun"), ("ki", "korbo"), ("কী", "করব"), ("কি", "করব"),
           ("क्या", "करूं"), ("क्या", "करूँ"), ("क्या", "करें"), ("kya", "kare"), ("kya", "karein"),
           ("kya", "karen"), ("kya", "karna"), ("ki", "kori"), ("ki", "korte"), ("to", "do"), ("i", "do"))

COLOUR_WORDS = {
    "green": {"green", "sabuj", "hara", "hare", "সবুজ", "हरा", "हरे"},
    "blue": {"blue", "neel", "nil", "neela", "neele", "নীল", "नीला", "नीले"},
    "red": {"red", "lal", "laal", "লাল", "लाल"},
    "yellow": {"yellow", "holud", "peela", "pila", "peele", "হলুদ", "पीला", "पीले"},
}
BIN_WORDS = {"bin", "bins", "dustbin", "dabba", "dabbe", "balti", "বিন", "বিনে", "ডাস্টবিন", "ঝুড়ি", "डिब्बा", "डिब्बे",
             "डस्टबिन", "कूड़ेदान"}
# Category phrases: "what is wet waste", "e-waste", "gila kachra kya hai".
CATEGORY_PHRASES = {
    "wet": ["wet waste", "wet", "biodegradable", "organic waste", "kitchen waste", "gila kachra", "geela kachra",
            "bheja borjo", "ভেজা বর্জ্য", "ভেজা", "गीला कचरा", "गीला"],
    "dry_recyclable": ["dry waste", "dry", "recyclable", "recyclables", "sukha kachra", "shukno borjo", "শুকনো বর্জ্য",
                       "শুকনো", "सूखा कचरा", "सूखा", "plastic", "plastics", "paper", "metal", "প্লাস্টিক", "प्लास्टिक"],
    "domestic_hazardous": ["hazardous", "hazardous waste", "domestic hazardous", "khatarnak kachra", "বিপজ্জনক বর্জ্য",
                           "বিপজ্জনক", "खतरनाक कचरा", "खतरनाक"],
    "sanitary": ["sanitary waste", "স্যানিটারি বর্জ্য", "सैनिटरी कचरा"],
    "e_waste": ["e waste", "ewaste", "electronic waste", "electrical waste", "electronics", "electronic item", "ই বর্জ্য", "ইলেকট্রনিক বর্জ্য", "ई कचरा",
                "इलेक्ट्रॉनिक कचरा"],
    "c_and_d": ["construction waste", "demolition waste", "construction and demolition", "নির্মাণ বর্জ্য", "निर्माण कचरा"],
    "home_medical": ["medical waste", "biomedical", "bio medical", "biomedical waste", "চিকিৎসা বর্জ্য", "বায়োমেডিকেল",
                     "चिकित्सा कचरा", "बायोमेडिकल"],
    "garden": ["garden waste", "horticulture waste", "বাগানের বর্জ্য", "बगीचे का कचरा"],
}
QUESTION_CUES = {"what", "which", "kya", "ki", "kon", "kaun", "example", "examples", "list", "mean", "means", "meaning",
                 "goes", "go", "put", "contain", "include", "includes", "কী", "কি", "কোন", "কোনগুলো", "উদাহরণ", "क्या",
                 "कौन", "उदाहरण", "मतलब", "is", "are"}
SEGREGATION_WORDS = {"segregate", "segregation", "segregating", "separation", "separate", "sort", "sorting", "alag",
                     "আলাদা", "अलग", "পৃথক", "छंटाई", "बांटना"}

# The unknown-item question: what is it mainly made of? Button value (English) -> category.
MATERIALS = [
    ("Food, fruit, flowers or plants", "wet"),
    ("Paper, plastic, metal or glass", "dry_recyclable"),
    ("Cloth, rubber, leather or wood", "dry_other"),
    ("Electric or electronic", "e_waste"),
    ("Battery, paint, chemical or medicine", "domestic_hazardous"),
    ("Diaper or sanitary pad", "sanitary"),
    ("Needle or blood-stained item", "home_medical"),
    ("Bricks, cement or debris", "c_and_d"),
    ("Large item: furniture or mattress", "bulky"),
]
NOT_SURE = "Not sure"
CANCEL = "Cancel"

SOURCE_LABELS = {"guidance": "Waste Segregation Guidance (department)", "swm2016": "SWM Rules 2016", "sbmu2": "SBM-U 2.0 guidelines", "owm_home": "OWM at Home guidebook",
                 "niti": "NITI Aayog segregation guidelines", "pwm2021": "Plastic Waste (Amendment) Rules 2021",
                 "department_list": "Categorywise Waste Content (department)"}
BANNED_REF = "pwm2021: Rule 4(2), from 1 July 2022"
SAMPLE_NOTE = "Sample waste guidance from public documents, not yet approved by the department."
BANNED_TEXT = ("🚫 This single-use plastic item is banned from 1 July 2022. If you still have one, put it with dry waste, "
               "and use a reusable alternative next time.")


# ---------- text helpers ----------

def _plain(token: str) -> str:
    """Without the nukta dot ("য়" = "য", "ड़" = "ड"), as _words reads a message: every word list must be read
    the same way, or a listed word with that letter ("যায়", "कूड़ा") never matches."""
    return unicodedata.normalize("NFC", NUKTA.sub("", unicodedata.normalize("NFD", token)))


def _stem(token: str) -> str:
    """One form for English singular/plural: "shoes" = "shoe", "boxes" = "box", "batteries" = "battery"."""
    if not LATIN.match(token):
        return _plain(token)
    if len(token) <= 3:
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("es") and not token.endswith("ses"):
        token = token[:-2]
    elif token.endswith("s") and not token.endswith("ss"):
        token = token[:-1]
    return token[:-1] if token.endswith("e") and len(token) > 3 else token


@lru_cache(maxsize=2)
def _load_forms(mtime: float) -> dict[str, str]:
    return json.loads(WORD_FORMS_PATH.read_text(encoding="utf-8")).get("forms", {})


def _forms() -> dict[str, str]:
    """Everyday spellings -> the catalogue's form (data/iec/word_forms.json): "chilke" -> "chilka"."""
    try:
        return _load_forms(WORD_FORMS_PATH.stat().st_mtime)
    except (OSError, ValueError):
        return {}


def _words(text: str) -> list[str]:
    """The message's words, with everyday spellings put in the catalogue's form ("botal" -> "bottle")."""
    forms = _forms()
    text = NUKTA.sub("", unicodedata.normalize("NFD", text.lower().replace("-", " ")))
    return [forms.get(w, w) for w in WORD.findall(unicodedata.normalize("NFC", text))]


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in _words(text)]


def _variants(token: str) -> set[str]:
    """A word and its forms without a Bengali or Hindi ending."""
    out = {token}
    for ending in BENGALI_ENDINGS + HINDI_ENDINGS:
        if token.endswith(ending) and len(token) - len(ending) >= 2:
            out.add(token[: -len(ending)])
    return out


def _base(token: str) -> str:
    """A word without its first Bengali or Hindi ending, for the catalogue's second key:
    "প্লাস্টিকের" -> "প্লাস্টিক", "पत्ता" -> "पत्त". _variants gives the same form for what is typed."""
    for ending in BENGALI_ENDINGS + HINDI_ENDINGS:
        if token.endswith(ending) and len(token) - len(ending) >= 2:
            return token[: -len(ending)]
    return token


def _text(value) -> str:
    if isinstance(value, dict):
        return value.get(get_lang()) or value.get("en") or ""
    return value or ""


# The same material in English, Bengali and Hindi (and Roman spellings), for an item's own words:
# the department's lines are in English only.
MATERIAL_WORDS = {
    "plastic": ["plastic", "plastik", "প্লাস্টিক", "প্লাস্টিকের", "प्लास्टिक"],
    "rubber": ["rubber", "rabar", "রাবার", "রাবারের", "রবার", "রবারের", "रबर"],
    "wooden": ["wooden", "wood", "kather", "kath", "কাঠ", "কাঠের", "लकड़ी", "लकड़ी", "लकड़ी", "लकड़ी", "lakdi", "lakadi"],
    "glass": ["glass", "kanch", "kach", "কাচ", "কাচের", "কাঁচ", "কাঁচের", "काँच", "कांच", "शीशा", "shisha"],
    "metal": ["metal", "dhatu", "ধাতু", "ধাতুর", "धातु", "লোহা", "লোহার", "लोहा", "loha"],
    "paper": ["paper", "kagoj", "kagaj", "kagaz", "কাগজ", "কাগজের", "कागज", "कागज़", "काग़ज़"],
    "cloth": ["cloth", "kapor", "kapda", "kapra", "কাপড়", "কাপড়ের", "कपड़ा", "कपड़े"],
}

_FILLER_STEMS = {_stem(w) for w in FILLERS}
_QUESTION_STEMS = {_stem(w) for w in QUESTION_WORDS}
_INTENT_STEMS = {_stem(w) for w in INTENT_WORDS}
_STRONG_STEMS = {_stem(w) for w in STRONG_INTENT}
_GENERAL_STEMS = {_stem(w) for w in GENERAL_WASTE}
_BIN_STEMS = {_stem(w) for w in BIN_WORDS}
_CUE_STEMS = {_stem(w) for w in QUESTION_CUES}
_SEGREGATION_STEMS = {_stem(w) for w in SEGREGATION_WORDS}
_WHERE_STEMS = {_stem(w) for w in WHERE_WORDS}
_COMPLAINT_STEMS = {_stem(w) for w in COMPLAINT_CUES}
_STATE_STEMS = {_stem(w) for w in STATE_WORDS}
# Words that ask for a place only ("where", not "how" or "which").
_PLACE_STEMS = {_stem(w) for w in ("where", "kahan", "kaha", "kidhar", "kothay", "kothae", "kotha",
                                   "কোথায়", "কোনটায়", "कहाँ", "कहां")}
# Put/throw/give words, as typed: never part of an item's name (find_item).
_VERBS = {_plain(w) for w in INTENT_WORDS - BIN_WORDS - {"wet", "dry", "hazardous"}}
NOT_AN_ITEM = "·"
NAME_FILLERS = {"ki"}
_PUT_STEMS = {_stem(w) for w in ("put", "dalu", "daalu", "dalna", "daalna", "dale", "daale",
                                 "डालें", "डालूं", "डालूँ", "डालना", "डालू")}


def _asks(tokens: list[str]) -> bool:
    """A question about where something goes: a question word, or "what to do with"."""
    return bool(set(tokens) & _WHERE_STEMS) or _does_with(tokens)


def _reports_problem(tokens: list[str]) -> bool:
    return bool(set(tokens) & _COMPLAINT_STEMS) and not _asks(tokens)


def _content(tokens: list[str], name: bool = False) -> list[str]:
    """Without filler words. name: an item's name, where "ki" (of) is filler too: "chai ki patti" = "chai patti".
    ("ki" is kept elsewhere: Bengali "ki korbo" asks what to do.)"""
    return [t for t in tokens if t not in _FILLER_STEMS and not (name and t in NAME_FILLERS)]


# ---------- catalogue ----------

@lru_cache(maxsize=2)
def _load(items_mtime: float, categories_mtime: float) -> dict:
    items_file = json.loads(ITEMS_PATH.read_text(encoding="utf-8"))
    cat_file = json.loads(CATEGORIES_PATH.read_text(encoding="utf-8"))
    categories = cat_file.get("categories", {})
    items = [i for i in items_file.get("items", []) if i.get("category") in categories and i.get("name")]
    # Every name, alias and line of the department's item list, as a word sequence without filler words -> item.
    # `of_waste`: "bakery waste", "plate waste": one word plus "waste". The word alone is a place or another
    # thing ("a dustbin near the bakery", "a plate"), so these count only with "waste" said.
    index: dict[tuple[str, ...], dict] = {}
    of_waste: dict[tuple[str, ...], dict] = {}
    names = [(i, phrase) for i in items for phrase in list(i["name"].values()) + i.get("aliases", [])]
    lines = [(i, phrase) for i in items for line in i.get("department", []) for phrase in (line, NOTE.sub("", line))]
    # `line_of`: the line of the list a phrase is, for its picture ("old magazines" -> old_magazines.webp).
    line_of: dict[tuple[str, ...], str] = {}
    for n, (item, phrase) in enumerate(names + lines):
        full = tuple(_tokens(phrase))
        key = tuple(_content(list(full), name=True))
        if len(key) == 1 and len(full) == 2 and _stem("waste") in full:
            of_waste.setdefault(full, item)
        elif key:
            index.setdefault(key, item)
            if n >= len(names) and index[key] is item:  # also when it is one of the item's names ("magazines")
                line_of.setdefault(key, NOTE.sub("", phrase))
    # Each name again without Bengali/Hindi endings, after every exact name: "প্লাস্টিক বোতল" finds
    # "প্লাস্টিকের বোতল", "दवाई की पत्ती" finds "दवाई का पत्ता".
    # Two-word names the other way round, after every name as written: "medicine expired", "bulb fused".
    for key, item in list(index.items()):
        if len(key) == 2:
            index.setdefault(key[::-1], item)
    for key, item in list(index.items()):
        base = tuple(_base(t) for t in key)
        if base not in index:
            index[base] = item
            if key in line_of:
                line_of[base] = line_of[key]
    vocab = sorted({t for key in index for t in key if LATIN.match(t) and len(t) >= 4})
    # The words of all an item's names: "juice" in "juice tetra pack" is one of tetra_pack's ("juice box").
    own_words: dict[str, set[str]] = {}
    for item, phrase in names + lines:
        own_words.setdefault(item["id"], set()).update(_base(t) for t in _tokens(phrase))
    for words in own_words.values():  # "plastic toys" is one of toys' names: so are "प्लास्टिक खिलौने", "প্লাস্টিকের খেলনা"
        for material in [m for m in MATERIAL_WORDS if _base(m) in words]:
            words.update(_base(t) for w in MATERIAL_WORDS[material] for t in _tokens(w))
    category_index = {}
    for cat, phrases in CATEGORY_PHRASES.items():
        for phrase in phrases:
            category_index.setdefault(tuple(_tokens(phrase)), cat)
    return {
        "items": items, "categories": categories, "bins": items_file.get("bins", {}), "index": index, "of_waste": of_waste, "line_of": line_of, "own_words": own_words,
        "longest": max((len(k) for k in index), default=1), "vocab": vocab, "category_index": category_index,
        "sources": cat_file.get("sources", {}),
        "sample": items_file.get("status") != "approved" or cat_file.get("status") != "approved",
    }


def catalogue() -> dict:
    return _load(ITEMS_PATH.stat().st_mtime, CATEGORIES_PATH.stat().st_mtime)


# ---------- understanding ----------

def _does_with(tokens: list[str]) -> bool:
    """ "what should I do with ...", "kya karu": asks what to do with something."""
    pairs = set(zip(tokens, tokens[1:]))
    return any(tuple(_stem(w) for w in pair) in pairs for pair in DO_WITH)


def _has_intent(tokens: list[str], strong: bool = False) -> bool:
    words = _STRONG_STEMS if strong else _INTENT_STEMS
    if any(t in words for t in tokens):
        return True
    if any(t.startswith(INTENT_PREFIXES) for t in tokens if LATIN.match(t)):
        return True
    if _does_with(tokens):
        return True
    return not strong and bool(set(tokens) & _BIN_STEMS)


def _find(tokens: list[str], index: dict, longest: int) -> tuple[object, int, int] | None:
    """The longest phrase from `index` found in the words: (value, start, length, phrase)."""
    options = [[t] + sorted(_variants(t) - {t}) for t in tokens]  # as typed first: _matches keeps the first few
    best = None
    for start in range(len(tokens)):
        for length in range(min(longest, len(tokens) - start), 0, -1):
            for key, value in _matches(options[start:start + length], index, length):
                if best is None or length > best[2]:
                    best = (value, start, length, key)
            if best and best[2] >= length:
                break
    return best


def _matches(options: list[list[str]], index: dict, length: int):
    # Expand the few combinations of word forms (normally one or two).
    combos = [()]
    for forms in options:
        combos = [c + (f,) for c in combos for f in forms][:16]
    for combo in combos:
        if combo in index:
            yield combo, index[combo]


def _corrected(tokens: list[str], vocab: list[str]) -> list[str]:
    """Fix small spelling mistakes in English words: "batery" -> "battery"."""
    out = []
    for t in tokens:
        if LATIN.match(t) and len(t) >= 5 and t not in vocab and not scope.real_word(t):
            close = difflib.get_close_matches(t, vocab, n=1, cutoff=0.85)
            out.append(close[0] if close else t)
        else:
            out.append(t)
    return out


# "put a camera in our lane", "install cctv near the dustbin": asks for something to be set up, not thrown away.
_SET_UP = re.compile(r"\binstall\w*\b|\b(?:put|place|set)\b.*\b(?:near|(?:in|on|at)\s+(?:our|my|the|this)\s+"
                     r"(?:lane|area|ward|street|road|locality|colony|para|park|village|market))\b", re.IGNORECASE)


def find_item(message: str, allow_report: bool = False) -> dict | None:
    found = _find_item(message, allow_report)
    return found[0] if found else None


def _find_item(message: str, allow_report: bool = False) -> tuple[dict, int, str | None] | None:
    """The catalogue item a message asks about, or None.

    Only when the message asks where something goes ("where do I throw…", "which bin",
    "recyclable?", "felbo", "फेंकें") or names nothing but the item ("old shoes").
    Returns (item, number of words matched, the line of the department's list matched or None).
    """
    cat = catalogue()
    words = _words(message)
    # Put/throw words never name the item: "dale" (put) must not become "dal".
    pairs = [(_stem(w), NOT_AN_ITEM if w in _VERBS else _stem(w)) for w in words]
    tokens = [t for t, _ in pairs]
    if _SET_UP.search(message) and not _asks(tokens):
        return None
    intent = _has_intent(_content(tokens)) or _does_with(tokens)  # "with" is a filler word
    pairs = [(t, m) for t, m in pairs if _content([t], name=True)]
    tokens = [t for t, _ in pairs]
    if not tokens:
        return None
    names = [m for _, m in pairs]
    if intent:
        tokens = _corrected(tokens, cat["vocab"])
        names = [m if m == NOT_AN_ITEM else t for t, m in zip(tokens, names)]
    found = _find(names, cat["index"], cat["longest"])
    if not found or found[2] == 1:  # "plate waste" before "plate", but "broken flower pot" before "flower"
        all_words = [_stem(w) for w in words]
        of_waste = _find(all_words, cat["of_waste"], 2)
        if of_waste:
            found, tokens = of_waste, all_words
    if not found:
        return None
    item, start, length, key = found
    line = cat["line_of"].get(key)
    rest = tokens[:start] + tokens[start + length:]
    if not allow_report and _reports_problem(rest):
        return None  # "plastic bottles thrown on the road" is a complaint, not a question
    if intent:
        return item, length, line
    # No question about bins: only when the message is just the item ("battery?", "পুরোনো জুতো"), maybe with
    # the state it is in or more of its own name ("broken bulb", "greasy pizza box", "juice tetra pack").
    own = cat["own_words"].get(item["id"], set())
    return (item, length, line) if all(t in _QUESTION_STEMS or t in _STATE_STEMS or _base(t) in own for t in rest) else None


def find_category(message: str) -> tuple[str, str] | None:
    """("category", key) for "what is wet waste?", ("bin", colour) for "what goes in the blue bin?"."""
    cat = catalogue()
    tokens = _tokens(message)
    if _reports_problem(tokens):
        return None  # "my green bin is broken", "wet waste not collected": complaints

    def only_question(words: list[str]) -> bool:
        return all(w in _QUESTION_STEMS or w in _FILLER_STEMS or w in _CUE_STEMS or w in _BIN_STEMS
                   or w in _GENERAL_STEMS or w in _INTENT_STEMS or w == "se"
                   or (w == "hav" and _does_with(tokens)) for w in words)

    for colour, names in COLOUR_WORDS.items():
        colour_words = {_stem(n) for n in names}
        if set(tokens) & colour_words and set(tokens) & _BIN_STEMS and colour in cat["bins"]:
            if only_question([w for w in tokens if w not in colour_words]):
                return "bin", colour
    found = _find(tokens, cat["category_index"], 4)
    if not found:
        return None
    key, start, length, _ = found
    # "what is wet waste?" yes; "what is the paper requirement for a birth certificate?" no.
    return ("category", key) if only_question(tokens[:start] + tokens[start + length:]) else None


def _segregation_typo(token: str) -> bool:
    """ "segregration", "segrigratin", "seggregation": a misspelling of segregation or segregate.
    Real words that start the same ("segment", "sergeant") are much less similar."""
    return (len(token) >= 7 and token.startswith("seg")
            and max(difflib.SequenceMatcher(None, token, w).ratio() for w in ("segregation", "segregate")) >= 0.75)


def asks_segregation(message: str) -> bool:
    tokens = [_stem("segregation") if _segregation_typo(t) else t for t in _tokens(message)]
    words = set(tokens)
    if "complaint" in words or "complain" in words:
        return False
    if words & _SEGREGATION_STEMS and (words & (_GENERAL_STEMS | _BIN_STEMS) or {"segregat", "segregation"} & words
                                        or any(t.startswith("segregat") for t in tokens)):
        return True
    phrases = {("how", "many", "bin"), ("bin", "colour"), ("bin", "color"), ("type", "of", "waste"),
               ("kind", "of", "waste"), ("waste", "type")}
    return any(all(_stem(w) in words for w in phrase) for phrase in phrases)


# "which bin", "kis dustbin", "কোন বিনে", "किस डिब्बे में": asks for a bin, whatever else the message names.
_ASKS_BIN = re.compile(
    r"\b(?:which|what|kis|konse|kaunse|(?:kaun|kon)(?:\s+s[ei])?)\s+(?:colou?r\s+)?(?:dust)?bins?\b"
    r"|কোন\s+(?:ডাস্ট)?বিন|(?:किस|कौन[\s-]?से)\s+(?:डिब्ब|डस्टबिन|कूड़ेदान)", re.IGNORECASE)
# ...but about the bin itself, not about what to put in it: "which bin is near me", "which bin is broken".
_ABOUT_THE_BIN = {_stem(w) for w in ("near", "nearest", "nearby", "broken", "damaged", "empty", "cleaned", "kharab", "paas")}


def asks_bin(message: str) -> bool:
    """ "toilet cleaner bottle which bin": a question about a bin, never a complaint or a toilet search."""
    tokens = set(_tokens(message))
    return bool(_ASKS_BIN.search(message)) and not tokens & (_ABOUT_THE_BIN | _COMPLAINT_STEMS)


def unknown_item(message: str) -> str | None:
    """For a message that asks where to throw something not in the catalogue: the thing's name."""
    tokens = _content(_tokens(message))
    # "where do i throw X" (a strong word), or "where can i put / keep X" (a weak word with "where").
    # "keep" is left out: "where can i keep my documents" is about storing, not throwing away.
    where = bool(set(tokens) & _PLACE_STEMS) and bool(set(tokens) & _PUT_STEMS)
    if not (_has_intent(tokens, strong=True) or where or asks_bin(message)) \
            or not _asks(tokens) or _reports_problem(tokens):
        return None
    rest = [t for t in tokens if t not in _QUESTION_STEMS and t not in _INTENT_STEMS and t not in _GENERAL_STEMS
            and t not in _BIN_STEMS and not (LATIN.match(t) and t.startswith(INTENT_PREFIXES))]
    if not rest:
        return None
    # Keep the citizen's own words (not stems) for the reply and the log.
    original = [w for w in WORD.findall(message.lower()) if _stem(w) in rest]
    return " ".join(original)[:40] or None


# ---------- answers ----------

def _where(category: dict) -> str:
    bins = catalogue()["bins"]
    b = bins.get(category.get("bin"))
    if b is None:
        return _text(category.get("where")) or _text(category["title"])
    place = f'{b["emoji"]} {_text(b["name"])}'
    return trf("{bin}, wrapped separately", bin=place) if category.get("wrapped") else place


def _sources(refs: list[str]) -> str:
    """"swm2016: Rule 4(1)(b)" references, one entry per document: "SWM Rules 2016, Rule 3(1)(41), Rule 4(1)(b)"."""
    merged: dict[str, list[str]] = {}
    for ref in refs:
        key, _, where = ref.partition(":")
        parts = merged.setdefault(key.strip(), [])
        parts += [w.strip() for w in where.split(", ") if w.strip() and w.strip() not in parts]
    out = [", ".join([SOURCE_LABELS.get(key, key)] + parts) for key, parts in merged.items()]
    return tr("Source:") + " " + " · ".join(out)


def _tag(reply: dict) -> dict:
    reply["answer_guide"] = reply.get("answer_guide", "iec")
    if catalogue()["sample"]:
        reply["sample_content"] = True
        reply["note"] = tr(SAMPLE_NOTE)
    return reply


def item_answer(item: dict, line: str | None = None) -> dict:
    """The answer about one item; `line`: the line of the department's list it was asked under, for its picture."""
    category = catalogue()["categories"][item["category"]]
    head = f'{item.get("emoji", "")} {_text(item["name"])} → {_where(category)}'.strip()
    why = _text(item.get("why") or category["why"])
    if item.get("banned"):  # the item's own text says it is banned and what to do with it
        why = "🚫 " + why if item.get("why") else tr(BANNED_TEXT)
    parts = [head, f'{tr("Why:")} {why}']
    if not item.get("banned"):
        parts.append(f'{tr("How:")} {_text(category["how"])}')
    if item.get("tip"):
        parts.append(f'{tr("Tip:")} {_text(item["tip"])}')
    refs = list(category.get("refs", []))
    if item.get("banned"):
        refs.append(BANNED_REF)
    reply = {"answer": "\n\n".join(parts[:1]) + "\n\n" + "\n".join(parts[1:]),
             "answer_guide": f"iec:item:{item['id']}", "iec_category": item["category"],
             "source": _sources(refs)}  # kept for review, not shown in the answer
    image = pictures.item_picture(item, line)
    if image:
        reply["image"] = image  # shown above the answer; an app may ignore it
    if item.get("review"):
        reply["iec_review"] = item["review"]  # for reviewers; the app does not show it
    return _tag(reply)


def _examples(keys: list[str], limit: int = 6) -> str:
    names = [_text(i["name"]) for i in catalogue()["items"] if i["category"] in keys and i.get("quiz", True)
             and not i.get("banned")][:limit]
    return f'{tr("Examples:")} {", ".join(names)}' if names else ""


def category_answer(key: str, lead: str = "") -> dict:
    category = catalogue()["categories"][key]
    parts = [lead, f'{_text(category["title"])} → {_where(category)}', _text(category["what"]),
             f'{tr("How:")} {_text(category["how"])}', f'{tr("Why:")} {_text(category["why"])}',
             _examples([key])]
    reply = {"answer": "\n".join(p for p in parts if p), "answer_guide": f"iec:category:{key}", "iec_category": key,
             "source": _sources(category.get("refs", []))}
    return _tag(reply)


def bin_answer(colour: str) -> dict:
    cat = catalogue()
    b = cat["bins"][colour]
    keys = [k for k, c in cat["categories"].items() if c.get("bin") == colour]
    lines = [f'{b["emoji"]} {_text(b["name"])}']
    refs: list[str] = []
    for key in keys:
        c = cat["categories"][key]
        lines.append(f'• {_text(c["title"])}: {_text(c["what"])}')
        refs += [r for r in c.get("refs", []) if r not in refs]
    if any(cat["categories"][k].get("wrapped") for k in keys):
        lines.append(tr("Sanitary waste goes in this bin only when wrapped separately."))
    lines.append(_examples(keys))
    return _tag({"answer": "\n".join(l for l in lines if l), "answer_guide": f"iec:bin:{colour}",
                        "source": _sources(refs)})


def segregation_answer() -> dict:
    cat = catalogue()
    lines = [tr("Keep your waste in separate streams at home:")]
    for colour, b in cat["bins"].items():
        titles = [_text(c["title"]) for c in cat["categories"].values() if c.get("bin") == colour]
        if titles:
            lines.append(f'{b["emoji"]} {_text(b["name"])}: {", ".join(titles)}')
    for c in cat["categories"].values():
        if c.get("bin") is None:
            lines.append(f'{_text(c["title"])}: {_text(c.get("where"))}')
    lines.append(tr("Hand each one over separately to the waste collector. Do not throw, burn or bury waste on the "
                    "street, in drains or in water bodies."))
    lines.append(tr('Ask me about any item, for example: "Where do I throw a battery?"'))
    return _tag({"answer": "\n".join(lines), "answer_guide": "iec:segregation",
                        "source": _sources(["swm2016: Rule 4(1), Rule 4(2)", "sbmu2: section 2.1 (p. 16)"])})


# ---------- unknown items: ask what it is made of ----------

def _material_options() -> tuple[list[str], dict[str, str]]:
    values = [m for m, _ in MATERIALS] + [NOT_SURE, CANCEL]
    return values, {v: tr(v) for v in values}


def ask_material(thing: str) -> dict:
    log_unknown(thing)
    values, labels = _material_options()
    state = {"flow": FLOW, "step": "material", "thing": thing}
    reply = flows._reply(trf("I don't know \"{thing}\" yet. What is it mainly made of?", thing=thing), state,
                         {"type": "choice", "options": values, "display": labels})
    return _tag(reply)


def continue_material(message: str, state: dict) -> dict | None:
    """The answer for the chosen material, or None when the message is something else
    (the question is then dropped and the message answered as usual)."""
    values, _ = _material_options()
    choice = flows._pick(message, values)
    if choice is None:
        return None
    if choice == CANCEL:
        return {"answer": tr("Okay."), "answer_guide": f"flow:{FLOW}:cancelled"}
    thing = state.get("thing", "")
    if choice == NOT_SURE:
        return _tag({"answer": tr("Please keep it separate from other waste and ask your waste collector or the "
                                  "municipality where it should go."), "answer_guide": f"flow:{FLOW}:not_sure"})
    key = dict(MATERIALS)[choice]
    reply = category_answer(key, lead=trf("For \"{thing}\" made of {material}:", thing=thing, material=tr(choice)))
    reply["answer_guide"] = f"flow:{FLOW}:{key}"
    return reply


# ---------- unanswered log ----------

def log_unknown(thing: str) -> None:
    """Append the unknown item to the IEC log (IEC_LOG_PATH; empty = off), so it can be added
    to the catalogue. Only the item words are kept; long numbers are masked."""
    path = os.getenv("IEC_LOG_PATH", str(ROOT / "logs" / "iec_unknown_items.jsonl")).strip()
    if not path:
        return
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "item": re.sub(r"\d{4,}", "#", thing), "lang": get_lang()}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # logging must never break an answer


# ---------- entry point ----------

# "dabba" is a box or a bin: after "which" it is the bin ("gila kachra kaun se dabbe me dale").
_WHICH_BIN = re.compile(r"\b(kis|konse|kaunse|(?:kaun|kon)(?:\s+s[ei])?)\s+(?:dabb[ae]|dibb[ae]|balti)\b", re.IGNORECASE)


def bin_wording(message: str) -> str:
    return _WHICH_BIN.sub(r"\1 bin", message)


# "battery and banana peel", "ব্যাটারি আর কলার খোসা", "बैटरी और केले का छिलका": several things in one message.
ITEM_SEPARATOR = re.compile(r"\s*(?:[,;&+/]|\band\b|\bor\b|\balso\b|\baur\b|\bya\b|\bar\b|\bebong\b|\bebang\b"
                            r"|(?<!\S)(?:এবং|আর|ও|কিংবা|অথবা|और|या|तथा|एवं)(?!\S))\s*", re.IGNORECASE)
MAX_ITEMS = 5


def answer_many(message: str) -> dict | None:
    """One answer for each thing named, when the message names two or more: "where do I throw battery and
    banana peel" answers both, instead of only the last one. None for a single thing (answer() then)."""
    message = bin_wording(message)
    parts = [p for p in ITEM_SEPARATOR.split(message) if p and p.strip()]
    if len(parts) < 2:
        return None
    # The question is asked once for all ("battery and banana peel kothay felbo"): each part is asked it too.
    asks = _has_intent(_content(_tokens(message))) or _does_with(_tokens(message))
    items: list[dict] = []
    longest = 0
    for part in parts:
        found = _find_item(part) or (_find_item(part + " which bin") if asks else None)
        if found:
            longest = max(longest, found[1])
            if found[0]["id"] not in {i["id"] for i in items}:
                items.append(found[0])
    if len(items) < 2:
        return None
    whole = _find_item(message, allow_report=True)
    if whole and whole[1] > longest:
        return None  # one name with "and" in it: "scalpels and blades", "tea and coffee waste"
    replies = [item_answer(i) for i in items[:MAX_ITEMS]]
    answer = "\n\n— — —\n\n".join(r["answer"] for r in replies)
    if len(items) > MAX_ITEMS:
        answer += "\n\n" + tr("Ask about the others one at a time.")
    reply = {"answer": answer, "answer_guide": "iec:items", "iec_items": [i["id"] for i in items[:MAX_ITEMS]],
             "iec_category": replies[0]["iec_category"], "source": "; ".join(dict.fromkeys(r["source"] for r in replies))}
    return _tag(reply)


def answer(message: str, allow_report: bool = False) -> dict | None:
    """An IEC answer for this message, or None if it is not a waste-disposal question.
    allow_report: also when it reads like a complaint (used only after nothing else understood it)."""
    message = bin_wording(message)
    found = _find_item(message, allow_report)
    if found:
        return item_answer(found[0], found[2])
    found = find_category(message)
    if found:
        kind, key = found
        return bin_answer(key) if kind == "bin" else category_answer(key)
    if asks_segregation(message):
        return segregation_answer()
    return None
