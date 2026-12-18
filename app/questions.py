"""Predefined citizen questions shown on the front end.

Each question maps to one existing API in api_registry.APIS.
To add a question, add a line here; no API code changes are needed.

Optional "note": shown with the answer when the API cannot fully answer
that specific wording (so we never pretend it does).
"""

_CITY_LEVEL_ONLY = (
    "I only have general information on how to reach the city by road, train and air, "
    "not directions to specific places or offices."
)


def _section(topic: str, api: str, questions: list[str], note: str | None = None, note_for: set[str] | None = None):
    """Build entries for one section. `note` applies to questions in `note_for` (or all if None)."""
    entries = []
    for question in questions:
        entry = {"topic": topic, "question": question, "api": api}
        if note and (note_for is None or question in note_for):
            entry["note"] = note
        entries.append(entry)
    return entries


QUESTIONS = [
    *_section("Complaints", "grievance_types", [
        "What complaint types are available?",
        "What complaints can I raise?",
        "Show available complaint categories.",
        "What types of cleanliness issues can I report?",
        "Which issues can I report?",
    ]),
    *_section("Complaints", "grievance_status", [
        "What is my complaint status?",
        "Has my complaint been resolved?",
        "Show my complaint status.",
        "Is my complaint still pending?",
        "What is the status of my latest complaint?",
    ]),
    *_section("Garbage", "garbage_vehicles", [
        "Where are the garbage vehicles?",
        "Where are the collection vehicles right now?",
        "Show the current garbage vehicle locations.",
        "Where is my garbage van?",
        "Where is the nearest garbage van?",
        "Which garbage vehicle is near me?",
        "Is there a garbage vehicle near me?",
    ]),  # "my"/"near me" questions are sorted by distance; see garbage_vehicles_nearest
    *_section("Garbage", "collection_history", [
        "When was garbage last collected from my house?",
        "Show my garbage collection history.",
    ]),
    *_section("Toilets", "toilets", [
        "Where can I find public toilets?",
        "Show available public toilet locations.",
        "How can I find a public toilet?",
        "Show public toilets near me.",
        "Where is the nearest public toilet?",
        "Are there any public toilets nearby?",
    ]),
    *_section("Blood Donors", "blood_donors", [
        "Show registered blood donors.",
        "Find blood donors.",
        "Are there registered blood donors?",
        "Show available blood donors.",
        "Find a donor for a particular blood group.",
    ]),
    *_section("My City", "city_info", [
        "Tell me about the city",
        "Tell me about my city.",
        "Show my city information.",
        "What information is available about my city?",
        "Give me details about my city.",
    ]),
    *_section("How To Reach", "how_to_reach", [
        "How can I reach the city?",
        "How can I reach important places?",
        "How do I reach the municipal office?",
        "Show me how to reach important city locations.",
        "How can I reach this city facility?",
    ], note=_CITY_LEVEL_ONLY, note_for={
        "How can I reach important places?",
        "How do I reach the municipal office?",
        "Show me how to reach important city locations.",
        "How can I reach this city facility?",
    }),
    *_section("Areas", "district_list", ["Which districts are covered?"]),
    *_section("Areas", "zone_list", ["Which zones are there?"]),
]


def normalize(text: str) -> str:
    return text.lower().strip().rstrip(".?!").strip()


QUESTION_LOOKUP = {normalize(q["question"]): q for q in QUESTIONS}


# The three buttons the chat opens with. One chatbot answers everything: "app" and "waste" only show
# example questions and give a hint for unclear ones (app/chat.py `section`).
SECTIONS = [
    {"id": "app", "icon": "📱", "label": "App help", "hint": "Complaints, toilets, vans, donors",
     "intro": "What do you need help with? Tap a question or type your own:",
     "questions": ["I want to register a complaint", "What is my complaint status?", "Where is the nearest garbage van?",
                   "Where is the nearest public toilet?", "Find blood donors."]},
    {"id": "waste", "icon": "♻️", "label": "Waste sorting help", "hint": "Which bin, compost, plastic rules",
     "intro": "Ask which bin any waste goes in. Tap a question or type your own:",
     "questions": ["How do I segregate my waste?", "Where do I throw leftover food?", "Where do I throw a used battery?",
                   "How do I do pot composting?", "Which single-use plastic items are banned?"]},
    # On trial: all six games together until the ones to keep are chosen (README, "To decide: which games to keep").
    {"id": "games", "icon": "🎮", "label": "Play games", "hint": "Quiz, Bin Detective, Monster...",
     "intro": "Which game do you want to play?",
     "questions": ["Play waste quiz", "Play bin detective", "Play garbage monster", "Play truck rush", "Play imposter", "Play what happens next"]},
]

GAMES = next(s["questions"] for s in SECTIONS if s["id"] == "games")


def other_games(played: str) -> list[str]:
    """The games to offer after one is over."""
    return [g for g in GAMES if g != played]


def is_button(message: str) -> bool:
    """A question or game the app itself offers as a button, word for word."""
    text = normalize(message)
    return text in QUESTION_LOOKUP or any(text == normalize(q) for s in SECTIONS for q in s["questions"])
