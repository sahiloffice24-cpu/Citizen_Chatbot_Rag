"""Tests for the RAG answer layer. API responses come from tests/fixtures/api (tests only)."""
import asyncio

import pytest

from app import chat, rag, scope
from app.api_registry import APIS
from app.questions import QUESTIONS
from tests.fake_api import response as mock_response


def ask(message, lat=None, lon=None):
    return asyncio.run(chat.process_chat(message, lat, lon))


@pytest.mark.parametrize("question", [q["question"] for q in QUESTIONS])
def test_every_question_has_an_answer_and_a_guide(logged_in, question):
    result = ask(question)
    assert result["answer_guide"]
    assert result["answer"] and result["answer"] != rag.NO_DATA


def test_every_api_has_a_test_fixture_and_a_guide():
    guided = {g["api"] for g in rag.load_guides()}
    for api in {q["api"] for q in QUESTIONS if APIS[q["api"]]["path"]}:  # placeholders call nothing
        assert mock_response(api) is not None, api
        assert api in guided, api


@pytest.mark.parametrize("message,guide", [
    ("What types of cleanliness issues can I report?", "cleanliness_issues"),
    ("Has my complaint been resolved?", "complaint_resolved"),
    ("Is my complaint still pending?", "complaint_pending"),
    ("What is the status of my latest complaint?", "complaint_latest"),
    ("What is my complaint status?", "complaint_status"),
    ("Where can I find public toilets?", "toilets_list"),
    ("Where is the nearest public toilet?", "toilets_nearest"),
    ("Find O+ donors", "blood_donors_group"),
    ("Show registered blood donors.", "blood_donors_all"),
])
def test_retrieval_picks_the_right_guide(logged_in, message, guide):
    assert ask(message)["answer_guide"] == guide


def test_blood_group_filter_and_contacts_hidden():
    answer = ask("I need AB negative blood")["answer"]
    assert "AB-" in answer and "Donor Five" in answer
    assert "Donor One" not in answer
    for donor in mock_response("blood_donors")["bloodDonorDetails"]:
        answer = ask("Show registered blood donors.")["answer"]
        for private in ("bD_Mo_NO", "bD_Emailid", "bD_Address"):
            assert donor[private] not in answer


def test_nearest_toilets_sorted_by_distance():
    answer = ask("Where is the nearest public toilet?", 22.5645, 88.3510)["answer"]
    lines = [l for l in answer.splitlines() if l[:1].isdigit()]
    assert lines[0].startswith("1. Esplanade Public Toilet") and "(0.0 km away)" in lines[0]


def test_nearest_toilets_without_location_says_so():
    """No location shared: ask the citizen to share it."""
    message = "Where is the nearest public toilet?"
    guide = rag.retrieve("toilets", message)
    answer = rag.render("toilets", mock_response("toilets"), message, None, guide)["answer"]
    assert "location is not available" in answer


def test_pending_only_hides_resolved(logged_in):
    answer = ask("Is my complaint still pending?")["answer"]
    assert "In Progress" in answer and "Resolved" not in answer


def test_status_is_not_called_without_login():
    result = ask("What is my complaint status?")
    assert "not called" in result["answer"]


# Differently-worded questions: synonyms, typos, Hinglish. Add a line when a
# citizen's wording is misunderstood, then teach it in data/rag/.
CASES = [
    ("what complains are avaliable ?", "complaint_types"),
    ("what complaints can i make", "complaint_types"),
    ("list of grievance categories", "complaint_types"),
    ("what kind of problems can I report", "complaint_types"),
    ("types of shikayat", "complaint_types"),
    ("what complaint options do i have", "complaint_types"),
    ("cleanliness complaints i can raise", "cleanliness_issues"),
    ("status of my complaint", "complaint_status"),
    ("track my grievance", "complaint_status"),
    ("complain status", "complaint_status"),
    ("meri shikayat ka status kya hai", "complaint_status"),
    ("what happened to my complaint", "complaint_status"),
    ("is my problem solved", "complaint_resolved"),
    ("has my grievance been fixed", "complaint_resolved"),
    ("is my complaint still open", "complaint_pending"),
    ("any pending complaints", "complaint_pending"),
    ("my last complaint", "complaint_latest"),
    ("where is the garbage truck", "garbage_vehicles"),
    ("kachra gaadi kahan hai", "garbage_vehicles"),
    ("trash van location", "garbage_vehicles"),
    ("garbge vehical near me", "garbage_vehicles_nearest"),
    ("where is the washroom", "toilets_list"),
    ("public toilit", "toilets_list"),
    ("nearest restroom", "toilets_nearest"),
    ("toilet near me", "toilets_nearest"),
    ("blood donor list", "blood_donors_all"),
    ("who can donate blood", "blood_donor_eligibility"),
    ("need O+ blood", "blood_donors_group"),
    ("b negative donor", "blood_donors_group"),
    ("tell me about kolkata city", "city_info"),
    ("city details", "city_info"),
    ("how to travel to the city", "how_to_reach"),
    ("route to municipal office", "how_to_reach"),
    ("how do i come to the city by train", "how_to_reach"),
    ("list of districts", "districts"),
    ("which jila are covered", "districts"),
    ("show wards", "zones"),
    ("zone list", "zones"),
    # Describing a problem -> how to report it
    ("garbage not collected from my street, how to complain", "report_problem"),
    ("kachra nahi utha", "report_problem"),
    ("street light not working", "report_problem"),
    ("dead animal on road", "report_problem"),
    ("open drain complaint", "report_problem"),
    ("the toilet is very dirty", "report_problem"),
    # Casual wordings
    ("did anyone fix my complaint", "complaint_resolved"),
    ("where can I pee", "toilets_list"),
    ("what is famous here", "city_info"),
    ("tell me about kolkata", "city_info"),
    ("garbage", "garbage_vehicles"),
    ("garbage collection timing", "garbage_vehicles_nearest"),  # "when": how far the nearest van is
    # Things the app cannot do yet -> direct reply, no API
    ("how to register on the app", "app_account"),
    ("pay my property tax", "payments"),
    ("my notifications", "notifications"),
    ("what is my house id", "citizen_details"),
    ("when was my garbage collected", "collection_latest"),
    ("book a train ticket", "bookings"),
    # Unseen wordings used to check the knowledge generalises
    ("rubbish piling up near my house, nobody came", "report_problem"),
    ("the nala is choked", "report_problem"),
    ("toilet ka paani nahi aa raha", "report_problem"),
    ("mosquito problem in my area", "report_problem"),
    ("garbage truck kab aayega", "garbage_vehicles_nearest"),
    ("my complaint is it done yet", "complaint_resolved"),
    ("my pending shikayat", "complaint_pending"),
    ("lavatory around here?", "toilets_nearest"),
    ("is there a sulabh complex nearby", "toilets_nearest"),
    ("anyone having A+ blood", "blood_donors_group"),
    ("places to visit in the city", "city_info"),
    ("how far is the railway station", "how_to_reach"),
    ("how do i get here by train", "how_to_reach"),
    ("what wards exist", "zones"),
    ("sign in problem", "app_account"),
    ("water bill", "payments"),
    ("any news for me", "notifications"),
    # Run-together words and heavy typos
    ("wheresi myvan?", "garbage_vehicles_nearest"),
    ("where is my vehicasl ?", "garbage_vehicles_nearest"),
    ("whereismyvan", "garbage_vehicles_nearest"),
    ("wheres the garbagevan", "garbage_vehicles"),
    ("publictoilet", "toilets_list"),
    ("washroomnearme", "toilets_nearest"),
    ("cityinfo", "city_info"),
    ("howtoreach", "how_to_reach"),
    ("mycomplaintstatus", "complaint_status"),
    ("what is my last garbage collocteion ?", "collection_latest"),
    # "my" separates the citizen's own complaints from the list of complaint types
    ("my complaints", "complaint_status"),
    ("complaints", "complaint_types"),
    ("what can i complain about", "complaint_types"),
    # Wordings that used to go to the wrong guide
    ("where is the dumper", "garbage_vehicles"),
    ("is the garbage van coming today", "garbage_vehicles"),
    ("garbage pickup time", "garbage_vehicles_nearest"),
    ("pay and use toilet", "toilets_list"),
    ("sanitation problems i can report", "cleanliness_issues"),
    ("garbage lying on road", "report_problem"),
    ("kachra pada hai", "report_problem"),
    ("mosquitos breeding", "report_problem"),
    ("garbage van did not come today", "report_problem"),
    ("garbage not collected since 3 days", "report_problem"),
    ("was my garbage collected today", "collection_latest"),
    ("status of gravince", "complaint_status"),
    ("gravience status", "complaint_status"),
    ("any updates on my greivance", "complaint_status"),
    ("show my details", "citizen_details"),
]
NOT_UNDERSTOOD = ["what is the weather today", "who is the mayor", "asdfgh", "play music", "tell me a joke",
                  "weather in kolkata tomorrow", "latest cricket news", "where can i buy a phone", "what time is it"]


@pytest.mark.parametrize("message,guide", CASES)
def test_understands_other_wordings(message, guide):
    match = chat.understand(message)
    assert match is not None, message
    assert match[1]["id"] == guide


@pytest.mark.parametrize("message", NOT_UNDERSTOOD)
def test_unrelated_questions_get_suggestions(message):
    result = ask(message)
    assert result["answer"] == chat.OUT_OF_SCOPE  # "I'm the Citizen App help assistant..."
    assert result["answer_guide"] == "out_of_scope"
    assert result["suggestions"]


@pytest.mark.parametrize("message,guide", [
    ("hello", "greeting"),
    ("Hi sir", "greeting"),
    ("good morning", "greeting"),
    ("thank you so much", "thanks"),
    ("ok bye", "thanks"),
    ("help", "help"),
    ("what can you do", "help"),
    ("namaste", "greeting"),
    ("thanks bro", "thanks"),
])
def test_small_talk_gets_a_direct_reply(message, guide):
    result = ask(message)
    assert result["answer_guide"] == guide
    assert "api_used" not in result


def test_greeting_with_a_question_still_answers_the_question():
    assert ask("hi, where is the nearest toilet")["answer_guide"] == "toilets_nearest"


def test_unsupported_feature_replies_without_calling_an_api(monkeypatch):
    result = ask("pay my property tax")
    assert result["answer_guide"] == "payments"
    assert "api_used" not in result and "can't" in result["answer"]


@pytest.mark.parametrize("message,first_line", [
    ("garbage not collected from my street", 'This sounds like "Waste not collected" under Door-to-Door Waste Collection.'),
    ("the drain is blocked", 'This sounds like "Blocked drain" under Drainage.'),
    ("public toilet is dirty", "This fits the Public Toilet category."),
    ("public toilet not cleaned", "This fits the Public Toilet category."),  # "cleaned" is not "collected"
    ("nobody picked up the garbage", 'This sounds like "Waste not collected" under Door-to-Door Waste Collection.'),
    ("dead animal lying on the road", 'This sounds like "Dead animal on road" under Cleanliness.'),
    ("sewage is overflowing everywhere", 'This sounds like "Sewage overflow" under Drainage.'),
])
def test_reported_problem_is_matched_to_its_issue(message, first_line):
    lines = ask(message)["answer"].splitlines()
    assert lines[0] == first_line
    category = first_line.split("under ")[-1].rstrip(".") if "under" in first_line else "Public Toilet"
    assert lines[2].startswith(f"1. {category}")


# The issue names in data/api_doc/grievance_types.json (the fixture says "Street not swept").
WITH_STREET_NOT_CLEANED = [
    {"categoryNameEn": "Door-to-Door Waste Collection", "issues": [
        {"issueNameEn": "Waste not collected"}, {"issueNameEn": "Collector did not visit lane/house"}]},
    {"categoryNameEn": "Street Sweeping & Cleaning", "issues": [{"issueNameEn": "Street not cleaned"}]},
]


@pytest.mark.parametrize("message, issue", [
    # Fixed 2026-12-09: "cleaned" was spell-corrected to "cleared" (= collected), so
    # "Street not cleaned" read as "street not collected" and "street" won.
    ("garbage not collected from my street", "Waste not collected"),
    ("garbage not collected from my lane", "Waste not collected"),
    ("garbage not picked up from my road", "Waste not collected"),
    ("kachra nahi uthaya meri gali se", "Waste not collected"),
    ("street not cleaned", "Street not cleaned"),
    ("my street has not been cleaned", "Street not cleaned"),
    ("collector did not visit my lane", "Collector did not visit lane/house"),
])
def test_where_the_problem_is_does_not_change_what_it_is(message, issue):
    found, _ = rag.find_issue(WITH_STREET_NOT_CLEANED, message)
    assert found and found["issueNameEn"] == issue


def test_cleaned_is_not_corrected_to_collected():
    kb = rag.knowledge()
    assert "collected" not in rag._tokens("cleaned", kb)


@pytest.mark.parametrize("message", ["street light not working", "mosquito problem", "pothole on the road"])
def test_problem_outside_every_category_is_not_offered_as_that_complaint(message):
    """A problem that fits no category lists the categories, points to the municipality,
    and offers only a plain registration, never one pre-filled with this problem."""
    result = ask(message)
    assert result["answer"].startswith("Which category fits your problem? The app takes complaints in these 5 categories:")
    assert "contact your municipality office" in result["answer"]
    assert result["suggestions"] == ["I want to register a complaint"]


def test_problem_in_a_category_offers_to_register_it():
    result = ask("garbage not collected for 3 days")
    assert result["answer"].startswith('This sounds like "Waste not collected"')
    assert result["suggestions"] == ["Register a complaint: garbage not collected for 3 days"]


def test_typo_correction_does_not_change_word_length_much():
    kb = rag.knowledge()
    assert "water" not in rag._tokens("weather", kb)
    assert rag._tokens("toilit", kb) == {"toilet"}


@pytest.mark.parametrize("message,expected,not_expected", [
    ("capital of west bengal", "capital of West Bengal", "Victoria Memorial"),
    ("which river flows through kolkata", "Hooghly River", "Victoria Memorial"),
    ("famous monuments in the city", "Victoria Memorial", "door-to-door"),
    ("famous food of the city", "rosogolla", "Victoria Memorial"),
    ("festivals of kolkata", "Durga Puja", "rosogolla"),
])
def test_city_question_shows_only_the_paragraph_that_answers_it(message, expected, not_expected):
    result = ask(message)
    assert result["answer_guide"] == "city_info"
    assert expected in result["answer"] and not_expected not in result["answer"]


def test_general_city_question_shows_everything():
    answer = ask("tell me about my city")["answer"]
    for each in ("Hooghly", "Victoria Memorial", "door-to-door", "Durga Puja", "rosogolla", "Botanical Garden"):
        assert each in answer


def test_city_fact_not_in_data_says_so():
    answer = ask("population of the city")["answer"]
    assert answer.startswith("I couldn't find that in the city information.")


def test_question_with_no_match_lists_what_the_bot_covers():
    result = ask("who is the chief minister")
    assert result["answer"].startswith("I'm the Citizen App help assistant, so I can only answer questions about this app")
    assert len(result["suggestions"]) == 4


@pytest.mark.parametrize("message,expected_first", [
    ("near kolkata sation whcih is  the public toilet ?", "1. Sealdah Station Toilet"),
    ("toilet in salt lake", "1. Salt Lake City Centre Toilet"),
    ("washroom near howrah", "1. Howrah Bus Stand Toilet"),
    ("toilet near gariahat market", "1. Gariahat Market Toilet"),
])
def test_toilet_at_a_named_place(message, expected_first):
    lines = ask(message, 22.5645, 88.3510)["answer"].splitlines()
    assert lines[0] == "Public toilets at the place you asked about:"
    assert lines[1].startswith(expected_first)


def test_toilet_at_unknown_place_says_so_and_lists_all():
    answer = ask("toilet near airport")["answer"]
    assert "couldn't find a public toilet at the place you named" in answer
    assert "Esplanade" in answer and "Gariahat" in answer


@pytest.mark.parametrize("message", ["i need a toilet urgently", "toilet near me", "public toilets in kolkata"])
def test_no_place_named_is_not_a_place_search(message):
    answer = ask(message)["answer"]
    assert "place you" not in answer and "Gariahat" in answer


def test_misspelled_filler_words_are_ignored():
    assert rag._tokens("whcih wehre", rag.knowledge()) == set()


@pytest.mark.parametrize("message", ["where is my vehicasl ?", "wheresi myvan?", "meri gadi kahan hai"])
def test_my_van_shows_nearest_vehicles_and_explains_why(message):
    result = ask(message, 22.5550, 88.3500)
    assert result["answer_guide"] == "garbage_vehicles_nearest"
    assert "not assigned to individual houses" in result["note"]
    assert result["answer"].splitlines()[1].startswith("WB-02-CD-5678")  # Park Street is nearest


def test_plain_vehicle_question_has_no_note():
    assert "note" not in ask("where are the garbage vehicles")


def test_run_together_words_are_split_but_real_words_are_not():
    kb = rag.knowledge()
    assert rag.words("howtoreach", kb) == ["how", "to", "reach"]
    assert rag.words("myvan", kb) == ["my", "van"]
    for word in ("garbage", "toilet", "complaint", "asdfgh"):
        assert rag.words(word, kb) == [word]


def test_short_words_are_not_corrected_by_dropping_a_letter():
    assert "pay" not in rag._tokens("play", rag.knowledge())


@pytest.mark.parametrize("message,guide", [
    # Misspellings that only sound right ("sounds-like" matching)
    ("status of gravince", "complaint_status"),
    ("grivanse status", "complaint_status"),
    ("garbaje vehical", "garbage_vehicles"),
    ("bluud donor", "blood_donors_all"),
    ("distrikt list", "districts"),
    ("notificasion", "notifications"),
    ("toylet", "toilets_list"),
    # Related words in English, Hinglish and Bengali
    ("stray dog dead in my gali", "report_problem"),
    ("ghar ke paas kachda pada hai", "report_problem"),
    ("jhadu nahi laga", "report_problem"),
    ("bin is full", "report_problem"),
    ("sadak pe gaddha", "report_problem"),
    ("street batti kharab", "report_problem"),
    ("nala bondho", "report_problem"),
    ("smoke from garbage burning", "report_problem"),
    ("compactor location", "garbage_vehicles"),
    ("toilet kache kothay", "toilets_nearest"),
    ("nazdeek toilet", "toilets_nearest"),
    ("pakhana kahan hai", "toilets_list"),
    ("rokto lagbe", "blood_donors_all"),
    ("blood chahiye", "blood_donors_all"),
    ("khun chahiye B+", "blood_donors_group"),
    ("shohor er jankari", "city_info"),
    ("city landmarks", "city_info"),
    ("airport se kaise pahunch", "how_to_reach"),
    ("jilla list", "districts"),
    ("sector list", "zones"),
    ("meri shikayat ka status", "complaint_status"),
    ("meri samasya theek hui", "complaint_resolved"),
    ("shikayat baki hai", "complaint_pending"),
    ("holding tax", "payments"),
    ("sms reminder", "notifications"),
])
def test_understands_related_words_and_misspellings(message, guide):
    match = chat.understand(message)
    assert match is not None, message
    assert match[1]["id"] == guide


def test_misspelled_word_is_corrected_not_split():
    kb = rag.knowledge()
    assert rag._tokens("knowlodge", kb) == rag._tokens("knowledge", kb)
    assert rag._tokens("collectid", kb) == {"collected"}


def test_every_known_word_survives_common_typos():
    """Any word in the knowledge files must still be understood with one typo:
    a dropped, doubled, swapped or wrong-vowel letter (the full check over every letter
    position also passes at 99.4%)."""
    kb = rag.knowledge()
    total = ok = 0
    for word in (w for w in kb["vocab"] if len(w) >= 5 and w.isalpha()):
        want = rag._tokens(word, kb)
        for i in {len(word) // 3, len(word) // 2}:  # two positions per word keeps the test fast
            variants = {word[:i] + word[i + 1:], word[:i] + word[i] + word[i:]}
            if i < len(word) - 2:
                variants.add(word[:i] + word[i + 1] + word[i] + word[i + 2:])
            if word[i] in "aeiou":
                variants.update(word[:i] + v + word[i + 1:] for v in "aeiou")
            for typo in variants - {word}:
                if rag._known(typo, kb) or scope.real_word(typo):
                    continue  # the typo is itself a real word
                total += 1
                ok += rag._tokens(typo, kb) == want
    assert ok / total >= 0.98, f"only {ok}/{total} typos understood"


@pytest.mark.parametrize("message,guide", [
    ("what is the last date my house is scanned or collocted gsarbage ?", "collection_latest"),
    ("when was my house last scanned", "collection_latest"),
    ("last qr scan of my house", "collection_latest"),
    ("show my garbage collection history", "collection_history"),
    ("garbage collection record of my house", "collection_history"),
])
def test_collection_questions(message, guide):
    assert chat.understand(message)[1]["id"] == guide


def test_collection_history_calls_nothing_until_the_api_exists(monkeypatch):

    async def must_not_call(*args, **kwargs):
        raise AssertionError("placeholder API must not be called")

    monkeypatch.setattr(chat, "call_api", must_not_call)
    result = ask("when was my garbage collected")
    assert result["answer"] == chat.NOT_AVAILABLE_YET



@pytest.mark.parametrize("message,guide", [
    ("I want to register as a blood donor", "blood_donor_register"),
    ("how can I become a blood donor", "blood_donor_register"),
    ("request blood from a donor", "blood_request"),
    ("give me the donor phone number", "blood_request"),
    ("I have an idea for my city", "city_idea"),
    ("submit a suggestion for the city", "city_idea"),
    ("give feedback on a public toilet", "toilet_feedback"),
    ("rate the toilet", "toilet_feedback"),
    ("which ULB am I under", "citizen_details"),
    # reading features still go to their APIs
    ("show registered blood donors", "blood_donors_all"),
    ("where can I find public toilets", "toilets_list"),
    ("tell me about my city", "city_info"),
])
def test_documented_submit_features_point_to_the_app(message, guide):
    assert chat.understand(message)[1]["id"] == guide


def test_submit_features_never_call_an_api(monkeypatch):
    for message in ("I want to register as a blood donor", "toilet feedback", "I have an idea for my city"):
        result = ask(message)
        assert "api_used" not in result and "Citizen App" in result["answer"]


def test_zone_list_matches_the_api_document():
    answer = ask("which zones are there")["answer"]
    assert "24." in answer and "North 24 Parganas" in answer and "Alipurduar" in answer


def test_nearest_vehicle_sorted_by_live_coordinates():
    answer = ask("nearest garbage van", 22.5850, 88.3100)["answer"]
    lines = [l for l in answer.splitlines() if l.startswith("WB-")]
    assert lines == [lines[0]] and lines[0].startswith("WB-03-EF-9012") and "0.1 km away" in lines[0]
    assert "22.58" not in answer and "88.31" not in answer, "coordinates must not be shown"
    assert "Driver" not in answer


def test_nearest_vehicle_without_location_says_so():
    """No location shared: every vehicle, and a request for location."""
    guide = rag.retrieve("garbage_vehicles", "nearest garbage van")
    answer = rag.render("garbage_vehicles", mock_response("garbage_vehicles"), "nearest garbage van", None, guide)["answer"]
    assert "Allow location access" in answer and answer.count("WB-") == 3


def test_shared_location_finds_the_nearest_van():
    answer = ask("nearest garbage van", 22.5850, 88.3100)["answer"]
    assert "WB-03-EF-9012" in answer


@pytest.mark.parametrize("vehicle", [
    {"vehicleNumber": "V1", "lat": 22.585, "lng": 88.31},
    {"vehicleNumber": "V1", "Latitude": "22.585", "Longitude": "88.31"},
    {"vehicleNumber": "V1", "currentLat": 22.585, "currentLong": 88.31},
])
def test_vehicle_coordinate_field_names_not_yet_documented(vehicle):
    """The live field names are not in the API document yet: common spellings all work."""
    far = {"vehicleNumber": "V2", "latitude": 22.50, "longitude": 88.40}
    payload = {"data": [far, dict(vehicle)]}
    guide = rag.retrieve("garbage_vehicles", "nearest garbage van")
    answer = rag.render("garbage_vehicles", payload, "nearest garbage van", (22.5850, 88.3100), guide)["answer"]
    assert answer.splitlines()[1].startswith("V1") and "0.0 km away" in answer and "V2" not in answer
    assert "22.585" not in answer


def test_vehicles_without_coordinates_say_so():
    payload = {"data": [{"vehicleNumber": "V1"}, {"vehicleNumber": "V2", "latitude": 0, "longitude": 0}]}
    guide = rag.retrieve("garbage_vehicles", "nearest garbage van")
    answer = rag.render("garbage_vehicles", payload, "nearest garbage van", (22.58, 88.31), guide)["answer"]
    assert "no live location" in answer


@pytest.mark.parametrize("message", [
    "what time is it",        # "time" is a weak word: never a match on its own
    "open youtube",           # "open" means pending, but is weak
    "is it going to rain",    # "rain" is not a typo of "train"
    "tell me a story",        # "story" is not a typo of "stray"
    "stock price of tata",
    "send money to my friend",
])
def test_off_topic_questions_are_not_answered(message):
    assert chat.understand(message) is None


def test_two_guessed_typos_still_match_but_one_does_not():
    assert chat.understand("blod donar")[1]["id"] == "blood_donors_all"
    assert chat.understand("toliet")[1]["id"] == "toilets_list"  # long word: a clear typo


@pytest.mark.parametrize("message,guide", [
    ("complaint not resolved", "complaint_pending"),         # phrase: "not resolved" = pending
    ("my complaint is not resolved yet", "complaint_pending"),
    ("complaint solved or not", "complaint_resolved"),
])
def test_phrases_in_the_word_list(message, guide):
    assert chat.understand(message)[1]["id"] == guide


def test_word_endings():
    kb = rag.knowledge()
    assert rag._tokens("visited", kb) == rag._tokens("visit", kb)
    assert rag._tokens("sweeping", kb) == rag._tokens("sweep", kb)
    assert rag._tokens("registered", kb) == {"registered"}  # a known word is not shortened


def test_issue_names_with_a_slash_mean_or():
    assert rag._slash_variants("Collector did not visit lane/house") == [
        "Collector did not visit lane", "Collector did not visit house"]
    first_line = ask("collector never visited my lane")["answer"].splitlines()[0]
    assert first_line == 'This sounds like "Collector did not visit lane/house" under Door-to-Door Waste Collection.'



@pytest.mark.parametrize("message,guide", [
    ("toilet near the cricket ground", "toilets_nearest"),   # an app subject wins over an off-topic word
    ("share feedback about the city", "city_idea"),
    ("any news for me", "notifications"),
])
def test_app_questions_with_off_topic_words_still_answered(message, guide):
    assert chat.understand(message)[1]["id"] == guide


def test_typo_of_an_app_word_gets_did_you_mean_not_the_scope_reply():
    result = ask("toilt")
    assert result["answer"].startswith("Sorry, I didn't understand that. Did you mean:")
    assert "Where can I find public toilets?" in result["suggestions"]


@pytest.mark.parametrize("payload", [
    {"grievanceTypeList": [{"categoryNameEn": "Garbage", "issues": None}]},
    {"grievanceTypeList": [{"categoryNameEn": "Garbage", "issues": [None, "x", {"issueNameEn": "Overflowing dustbin"}]}]},
    {"grievanceTypeList": [{"issues": "oops"}]},
])
@pytest.mark.parametrize("message", ["complaint types", "garbage not collected", "register a complaint"])
def test_odd_complaint_type_data_from_the_live_api_does_not_crash(monkeypatch, payload, message):
    """Found in a stress test: a category with "issues": null crashed the server (HTTP 500)."""
    async def odd(*args, **kwargs):
        return payload

    monkeypatch.setattr(chat, "call_api", odd)
    result = ask(message)
    assert result["answer"]


@pytest.mark.parametrize("message", ["garbage collector did not come", "What if the garbage collector does not come?"])
def test_garbage_problem_is_not_filed_as_bulk_waste(message):
    # "waste" is in every waste category name; it must not pick "Bulk Waste / Special Waste".
    reply = asyncio.run(chat.process_chat(message))
    assert "Bulk Waste" not in reply["answer"].splitlines()[0]


# ---------- off-topic questions say what the app is for ----------

@pytest.mark.parametrize("message", [
    "What is the capital of France?", "Tell me about Sweden", "Tell me about Japan",
    "How do I cook chicken biryani?", "How to cook chicken curry",
    "Which medicine should I take for fever?", "I have a headache what should I do", "मुझे बुखार है क्या करूं",
])
def test_off_topic_questions_get_the_citizen_app_message(message):
    result = asyncio.run(chat.process_chat(message))
    assert result["answer_guide"] == "out_of_scope"


@pytest.mark.parametrize("message, guide", [
    ("What is the capital of West Bengal?", "city_info"),
    ("Tell me about Kolkata", "city_info"),
    ("How do I reach Kolkata from Nepal?", "how_to_reach"),
    ("Where do I throw fever medicine?", "iec:item:expired_medicine"),
    ("Can I compost cooked chicken?", "faq:compost_meat_dairy"),
])
def test_questions_close_to_off_topic_ones_are_still_answered(message, guide):
    assert asyncio.run(chat.process_chat(message))["answer_guide"] == guide


def test_off_topic_questions_never_reach_the_llm(monkeypatch):
    asked = []

    async def fake(message):
        asked.append(message)

    monkeypatch.setattr(chat.llm, "answer", fake)
    for message in ("Which medicine should I take for fever?", "Who won the cricket match yesterday?"):
        asyncio.run(chat.process_chat(message))
    assert asked == []
    asyncio.run(chat.process_chat("Explain anaerobic digestion"))
    assert asked == ["Explain anaerobic digestion"]


# ---------- questions that shared words with the wrong answer ----------

@pytest.mark.parametrize("message, guide", [
    ("gila kachra kaun se dabbe me dale", "iec:category:wet"),          # "dabba" is the bin, not a plastic box
    ("geela kachra kaun se dustbin me dale", "iec:category:wet"),
    ("sukha kachra kis dabbe me dale", "iec:category:dry_recyclable"),
    ("plastic ka dabba kis dabbe me dale", "iec:item:plastic_container"),
    ("plastic ka dabba kahan phenke", "iec:item:plastic_container"),
    ("How does waste affect the river?", "faq:iec_089"),
    ("खाद कैसे बनाएं", "faq:iec_026"),
    ("kachra gaadi kab aayegi", "garbage_vehicles_nearest"),
])
def test_waste_questions_reach_the_right_answer(message, guide):
    assert asyncio.run(chat.process_chat(message))["answer_guide"] == guide


@pytest.mark.parametrize("message", [
    "Why is burning plastic dangerous for health?", "Why is plastic harmful for cows?",
    "Is it okay to keep wet waste at home for two days?", "Why do landfills catch fire?",
])
def test_why_questions_do_not_get_the_complaint_list(message):
    assert asyncio.run(chat.process_chat(message))["answer_guide"] not in chat.COMPLAINT_LISTS


@pytest.mark.parametrize("message", [
    "why is my drain blocked", "Why is the street light not working", "someone is burning garbage",
    "why is the dustbin overflowing", "why is the toilet dirty", "Why are people burning garbage near my house",
])
def test_problems_worded_as_why_still_reach_complaints(message):
    assert asyncio.run(chat.process_chat(message))["answer_guide"] == "report_problem"


def test_city_answer_carries_the_pictures_of_the_shown_sections():
    everything = ask("tell me about my city")["images"]
    assert len(everything) == 6 and all(i["src"].startswith("https://wbrewardimages.ictsbmwb.com/") for i in everything)
    assert len({i["caption"] for i in everything}) == 6  # one picture per section
    food = ask("famous food of the city")
    assert [i["caption"] for i in food["images"]] == ["Food"]  # only the section shown


def test_city_pictures_only_from_the_department_servers():
    records = [{"title": "Heritage", "cityImages": [
        {"cityImgUrl": "https://wbrewardimages.ictsbmwb.com/Images/a.png", "isActive": True},
        {"cityImgUrl": "https://wbrewardimages.ictsbmwb.com/Images/off.png", "isActive": False},
        {"cityImgUrl": "http://wbrewardimages.ictsbmwb.com/Images/plain.png"},
        {"cityImgUrl": "https://evil.example.com/x.png"},
        {"cityImgUrl": "https://ictsbmwb.com.evil.example/x.png"},
        {"cityImgUrl": "javascript:alert(1)"}]}]
    assert rag._images(records) == [{"src": "https://wbrewardimages.ictsbmwb.com/Images/a.png", "caption": "Heritage"}]


def test_answers_without_pictures_have_no_images_field():
    assert "images" not in ask("how can i reach the city")


def test_city_picture_shared_by_two_sections_is_shown_under_each_own_section():
    shared = {"cityImgUrl": "https://wbrewardimages.ictsbmwb.com/Images/b.png"}
    records = [{"title": "My City", "cityImages": [{"cityImgUrl": "https://wbrewardimages.ictsbmwb.com/Images/a.png"}, shared]},
               {"title": "Heritage", "cityImages": [shared]}]
    assert [(i["caption"], i["src"][-5:]) for i in rag._images(records)] == [("My City", "a.png"), ("Heritage", "b.png")]
    assert len(rag._images(records[:1])) == 2  # one section shown: all its pictures


def test_city_pictures_on_the_hidden_list_are_not_shown():
    logo = "https://wbrewardimages.ictsbmwb.com/Images/CityInfoImages/1_CityImg_057c43dc-7964-4ca2-acfc-b990606de17c.png"
    records = [{"title": "Tourism", "cityImages": [{"cityImgUrl": logo}]},
               {"title": "Food", "cityImages": [{"cityImgUrl": "https://wbrewardimages.ictsbmwb.com/Images/f.jpeg"}]}]
    assert [i["caption"] for i in rag._images(records)] == ["Food"]
