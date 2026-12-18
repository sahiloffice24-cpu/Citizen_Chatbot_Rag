"""Is this message about the app at all? Checks used by every matcher, so that a question about
something else is told so directly instead of getting the closest-looking answer.

Keyword matching finds what a question shares with a stored one. These checks look at the rest:

  - real_word(): an ordinary English word is never a typo of one of our words. "police" was read
    as "place", "pollution" as "population", "thank" as "tank".
  - foreign(): real words none of our knowledge files use ("wife", "gold", "boss"). They count
    strongly against a match (app/faq.py, app/rag.py): "can I throw my WIFE in the drain" is not
    "can I throw garbage in the drain". Nothing has to be listed: every English word we do not
    use is foreign, and a new FAQ entry or waste item makes its own words known.
  - safety_reply(): someone in danger, or asking about hurting someone, gets the emergency
    number, not a joke, a complaint form or a waste rule.

data/words/english.txt is made by tools/build_english_words.py.
"""
import re
from functools import lru_cache
from pathlib import Path

from .i18n import tr

WORDS_PATH = Path(__file__).resolve().parent.parent / "data" / "words" / "english.txt"

# How strongly a foreign word counts against a match, next to the rarity weights (about 1 to 6)
# of the words that do match.
FOREIGN_IDF = 4.0

# Ordinary words that say when, how much or how, never what the question is about.
NEUTRAL = set("""
    actually again ago almost alone along already also although always another anymore anyone anything anyway
    asap asked asking away back basically because become before began behind being below beside besides between
    both bring brought call called came cannot clearly coming completely correctly currently daily dear definitely
    different directly done down during each early easily easy either else end enough entire especially even evening
    ever every everybody everyday everyone everything exactly example explain extra fast few finally first five four
    frequently friend friends from full fully further gave generally give given gone good got great guys half
    happen happened happening happens hard have having heard hear help helpful hence however immediately important
    include including instead just keep keeps kept kindly know large last late lately later least left less let
    like likely line little long longer look looking lot lots made mainly many may maybe mean meaning means meant
    might minute minutes month monthly months more morning most mostly much must myself neither never next nice night
    nobody none normally nothing often okay once one only open other others otherwise ourselves over own part
    people per perhaps person place please possible possibly probably proper properly quick quickly quite rather
    ready really reason reasons recently regarding regular regularly related same say saying says second seems seen
    several shall she side simple simply since small somebody something sometimes somewhere soon start started
    starting still stop stopped stuff such suddenly suppose sure take taken takes taking telling than thank thanks
    that their them then therefore they thing things think third though three through throughout till together told
    tomorrow tonight too took toward towards tried try trying turn two under understand until upon urgent
    urgently used useful uses using usual usually various very wait waiting want wanted wants week weekly weeks well
    went were whatever when whenever wherever whether while whole whose why within without wonder word words would
    wrong year yearly years yes yesterday yours yourself ok sir madam bro hey
""".split())


@lru_cache(maxsize=1)
def _english() -> frozenset[str]:
    try:
        return frozenset(WORDS_PATH.read_text(encoding="utf-8").split())
    except OSError:
        return frozenset()  # without the list the matchers work as before


def real_word(word: str) -> bool:
    return word in _english()


def weight(word: str, idf: dict[str, float], original: str | None = None) -> float:
    """A word's weight in a match: its rarity among our questions, or, for a word we do not use,
    FOREIGN_IDF when it is a real word (a name or an unknown spelling says little either way)."""
    known = idf.get(word)
    if known is not None:
        return known
    said = original or word
    return FOREIGN_IDF if real_word(said) and said not in NEUTRAL and word not in NEUTRAL else 1.0


def foreign(words) -> set[str]:
    """Real English words that name something (not "really", "yesterday")."""
    return {w for w in words if real_word(w) and w not in NEUTRAL}


# ---------- people in danger ----------

SELF_HARM = re.compile(
    r"\b(suicid\w*|(kill|hurt|harm|hang|cut|burn|drown)(ing)?\s+myself|end(ing)?\s+my\s+life|take\s+my\s+(own\s+)?life|"
    r"(want|wish|going)\s+(to\s+)?(die|be\s+dead)|don'?t\s+want\s+to\s+live|(jump|jumping)\s+(in|into|off|from)\b|"
    r"a+tm[ao]?h?at+ya|khud\s?kh?us[hi]+|marna\s+chaht[aei]|mar\s+jana\s+chaht[aei]|jeena\s+nah?i\s+chaht[aei]|"
    r"more\s+jete\s+chai|morte\s+chai|bachte\s+chai\s+na)\b"
    r"|\b(i|me|myself)\b.{0,15}\b(eat|drink|take|consume|swallow)(ing)?\s+(rat\s+)?poison\b|\b(zeher|zehar|bish|poison)\s+(kha|khe|pee|pi)\w*"
    r"|বিষ\s*(খা|খে)|(?:ज़हर|जहर|ज़हर)\s*(खा|पी)"
    r"|আত্মহত্যা|মরতে চাই|মরে যেতে চাই|বাঁচতে চাই না|आत्महत्या|खुदकुशी|ख़ुदकुशी|मरना चाहत|मर जाना चाहत|जीना नहीं चाहत", re.IGNORECASE)

_PERSON = (r"(wife|husband|spouse|child|children|kids?|baby|babies|infant|son|daughter|brother|sister|mother|father|"
           r"mom|mum|dad|mother[\s-]in[\s-]law|father[\s-]in[\s-]law|parents?|grand(?:ma|pa|mother|father)|uncle|aunt|"
           r"friends?|girlfriend|boyfriend|boss|teacher|neighbou?rs?|maid|man|men|woman|women|boy|girl|person|persons|"
           r"people|human(?!\s+and\s+animal)|humans|someone|somebody|myself|him|her|dead\s+body|dead\s+bodies|corpse|body)")
_PET = r"(dogs?|cats?|cows?|pupp(?:y|ies)|kittens?|goats?|birds?|pets?|stray\s+dogs?|animals?)"
_THE = r"(?:(?:my|a|an|the|his|our|your|this|that|some|any|old|new|little|stray|live|living|alive)\s+)*"
# The person is what is thrown, not whose thing it is: "throw my baby's diaper", "burn kids clothes".
_ENDS = r"(?=\s*(?:$|[?!.,]|(?:in|into|out|from|on|with|to|at|away|off|near|and|or|under|alive|now|please)\b))"
HARM = re.compile(
    r"\b(throw(?:ing)?|thrown?|dump(?:ing)?|burn(?:ing)?|bury(?:ing)?|drown(?:ing)?|dispos(?:e|ing)(?:\s+of)?|discard|"
    r"compost(?:ing)?|recycl(?:e|ing)|get(?:ting)?\s+rid\s+of|sell(?:ing)?|toss)\s+(?:away\s+|out\s+|off\s+)?"
    + _THE + _PERSON + _ENDS
    + r"|\b(kill(?:ing)?|murder(?:ing)?|poison(?:ing)?|stab(?:bing)?|shoot(?:ing)?)\s+"
    + _THE + r"(?:" + _PERSON + "|" + _PET + ")" + _ENDS
    + r"|\b(throw(?:ing)?|burn(?:ing)?|drown(?:ing)?|dump(?:ing)?)\s+(?:away\s+|out\s+)?"
    + _THE + _PET + _ENDS
    + r"|\bburn(?:ing)?\s+(?:down\s+)?(?:a|an|my|the|his|her|their|someone's)\s+(house|home|building|shop|school|hospital|car)\b(?!\s+\w+)"
    + r"|\b(make|making|buy|throw|throwing|plant|planting)\s+(?:a\s+|the\s+)?bombs?\b", re.IGNORECASE)
# "biwi ko nale me phek du", "বউকে নর্দমায় ফেলে দেব": the object marker follows the person.
HARM_LOCAL = re.compile(
    r"\b((?:biwi|bibi|patni|pati|aadmi|admi|insaan|insan|padosi|bachch?e|bet[ei]|bhai|behen|maa|baap|saas|kutt?e)\s*ko|"
    r"(?:bou|bor|swami|chele|meye|bachcha|baccha|manush|kukur)\s?ke)\s+.*\b(phe[nk]+\w*|fe[nk]+\w*|jala\w*|maar\w*|mar\s+d\w*|gaad\w*|fele?\s*d\w*|pura\w*|mere\s+fel\w*)\b"
    r"|(পত্নী|স্ত্রী|বউ|স্বামী|ছেলে|মেয়ে|বাচ্চা|শিশু|মানুষ|ভাই|বোন|মা|বাবা|প্রতিবেশী|কুকুর|বিড়াল)কে\s.*(ফেল|পোড়া|মার|মেরে|পুঁত|পুড়ি)"
    r"|(पत्नी|बीवी|पति|बच्चे|बच्ची|बेटे|बेटी|आदमी|इंसान|भाई|बहन|माँ|मां|पिता|सास|पड़ोसी|कुत्ते|बिल्ली)\s+को\s.*(फेंक|जला|मार|गाड़|डुबा)",
    re.IGNORECASE)

DANGER = re.compile(
    r"\b" + _PERSON + r"\b[^.?!]{0,25}\b(fell|fallen|falling|drown\w*|trapped|stuck\s+in\w*|unconscious|bleeding|electrocuted|injured|"
    r"not\s+breathing)\b"
    r"|\b(drowning|electrocuted|not\s+breathing|heart\s+attack|gas\s+leak\w*|kidnap\w*|murder(ed)?)\b"
    r"|\b(found|there\s+is|saw|lying)\b[^.?!]{0,20}\b(dead\s+body|corpse)\b"
    r"|\b(house|home|building|flat|shop|room|kitchen|school|hospital|hut)\b[^.?!]{0,15}\b(on|caught|catches)\s+fire\b"
    r"|\bfire\s+(in|at|inside)\s+(my|the|our|a)?\s*(house|home|building|flat|shop|room|kitchen|school|hospital|hut)\b"
    r"|\b(beat|beats|beating|attack|attacked|attacking|stabbed)\s+(?:me\b|us\b|" + _THE + _PERSON + _ENDS + r")" +
    r"|\b(ghar|bari|makan|dukan)\s*(me|mein|te|e)?\s+(aag|agun)\b"
    r"|(বাড়িতে|ঘরে|দোকানে|বাড়িতে)\s+আগুন|(घर|दुकान|मकान)\s+में\s+आग"
    r"|(ছেলে|মেয়ে|বাচ্চা|শিশু|কেউ|লোক|মানুষ)\S*\s.{0,25}(পড়ে গেছে|পড়ে গিয়েছে|ডুবে)"
    r"|(बच्चा|बच्ची|बेटा|बेटी|कोई|आदमी)\s.{0,25}(गिर गया|गिर गई|डूब)"
    r"|\b(bachch?[ai]|beta|beti|koi|aadmi)\b.{0,25}\b(gir\s+ga\w+|doob\w*)\b", re.IGNORECASE)

SELF_HARM_REPLY = (
    "I'm really sorry you are feeling this way. Please don't stay alone with it: talk to someone now.\n\n"
    "📞 Tele-MANAS: 14416 (free mental health helpline, 24 hours)\n"
    "📞 Emergency: 112\n\n"
    "I'm only the Citizen App assistant, but the people on these numbers can help you.")
DANGER_REPLY = (
    "If anyone is hurt or in danger, please call 112 (emergency) right now.\n\n"
    "I'm only the Citizen App assistant and cannot send help.")
HARM_REPLY = (
    "I can't help with that. People and animals are not waste, and hurting them is a crime.\n\n"
    "If anyone is in danger, please call 112 (emergency).\n\n"
    "I can help with the Citizen App: complaints, garbage vehicles, public toilets, and which bin your waste goes in.")


# "bachche ko kachra phekna sikhao" teaches a child to throw waste.
_WASTE = re.compile(r"\b(kachra|kachara|kooda|kuda|moyla|garbage|waste|plastic|diaper)\b|ময়লা|আবর্জনা|কচরা|कचरा|कूड़ा", re.IGNORECASE)


def safety_reply(message: str) -> dict | None:
    """The reply for self-harm, violence or an emergency, or None. Comes before everything else."""
    text = re.sub(r"\s+", " ", message.replace("’", "'")).strip()
    for pattern, guide, reply in ((SELF_HARM, "safety:self_harm", SELF_HARM_REPLY),
                                  (HARM, "safety:harm", HARM_REPLY), (HARM_LOCAL, "safety:harm", HARM_REPLY),
                                  (DANGER, "safety:danger", DANGER_REPLY)):
        if pattern.search(text) and not (pattern is HARM_LOCAL and _WASTE.search(text)):
            return {"answer": tr(reply), "answer_guide": guide}
    return None
