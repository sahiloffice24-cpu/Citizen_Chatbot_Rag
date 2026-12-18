"""Bengali and Hindi replies: nothing left in English, and everyday local wordings understood."""
import ast
import asyncio
import re
from pathlib import Path

import pytest

from app import chat, faq, i18n, rag
from app.questions import QUESTIONS

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("bn", "hi")
OTHER_SCRIPT = {"bn": re.compile(r"[\u0900-\u0963\u0966-\u097f]"), "hi": re.compile(r"[\u0980-\u09ff]")}


def say(message, lang=None, **kwargs):
    return asyncio.run(chat.process_chat(message, lang=lang, **kwargs))


@pytest.mark.parametrize("lang", LANGS)
def test_every_text_in_the_code_is_translated(lang):
    texts = set()
    for path in (ROOT / "app").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in ("tr", "trf") \
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                texts.add(node.args[0].value)
    assert not [t for t in texts if t not in i18n.catalog(lang)]


@pytest.mark.parametrize("lang", LANGS)
def test_every_faq_entry_is_translated(lang):
    texts = []
    for e in faq.knowledge()["entries"]:
        texts += [e["questions"][0], e["answer"]["en"], (e.get("citizen_action") or {}).get("en")]
    assert not [t for t in texts if t and t not in i18n.catalog(lang)]


@pytest.mark.parametrize("lang", LANGS)
def test_question_labels_are_translated(lang):
    labels = [q["question"] for q in QUESTIONS] + chat.WASTE_STARTERS
    labels += [g["examples"][0] for g in rag.load_guides() if g.get("examples")]
    assert not [t for t in labels if t not in i18n.catalog(lang)]


@pytest.mark.parametrize("lang", LANGS)
def test_translations_keep_placeholders_and_script(lang):
    for english, text in i18n.catalog(lang).items():
        assert set(re.findall(r"{\w+}", english)) == set(re.findall(r"{\w+}", text)), english
        assert not OTHER_SCRIPT[lang].search(text), text


def test_faq_answer_in_bengali_has_no_english_note():
    reply = say("What is composting?", lang="bn")
    assert "কম্পোস্ট" in reply["answer"] and "note" not in reply


def test_hindi_complaint_categories():
    answer = say("What complaint types are available?", lang="hi")["answer"]
    assert "घर-घर कचरा संग्रह" in answer and "Waste not collected" not in answer


def test_did_you_mean_label_names_the_item_in_bengali():
    token = i18n.set_lang("bn")
    try:
        assert chat.shown_label("iec:item:battery", "x") == "ব্যবহৃত ব্যাটারি: কোথায় ফেলব?"
    finally:
        i18n.reset(token)


@pytest.mark.parametrize("message,guide", [
    ("गीला कचरा क्या होता है", "iec:category:wet"), ("मछली की हड्डी किस डिब्बे में", "iec:item:fish_bones"),
    ("প্লাস্টিকের প্যাকেট কোথায় ফেলব", "iec:item:plastic_bag"), ("purono juto ki korbo", "iec:item:old_shoes"),
    ("liquor bottle", "iec:item:glass_bottle"), ("coconut shell", "iec:item:coconut_shell"),
    ("ময়লার গাড়ি আসেনি", "report_problem"), ("moyla gari asheni", "report_problem"),
    ("amar barir moyla neoa hoyni", "report_problem"), ("আমার এলাকায় ময়লা তোলা হয়নি", "report_problem"),
])
def test_local_wordings(message, guide):
    assert say(message)["answer_guide"] == guide


@pytest.mark.parametrize("message", ["আমার এলাকায় ময়লা তোলা হয়নি", "कचरा गाड़ी नहीं आई", "dustbin is overflowing"])
def test_a_described_problem_is_not_asked_about(message, monkeypatch):
    monkeypatch.setattr(chat.embed, "rank", lambda *a, **k: [(0.95, "faq:iec_053", "q"), (0.92, "toilets_list", "q")])
    found = {"answer": "x", "answer_guide": "report_problem"}
    assert asyncio.run(chat._with_meaning(message, found, None, None)) is found


@pytest.mark.parametrize("message", ["used mask", "used tissue"])
def test_used_things_are_not_batteries(message):
    assert "iec_037" not in say(message)["answer_guide"]


def test_unknown_thing_in_the_waste_section_asks_the_material():
    assert say("matchbox", section="waste")["answer_guide"] == "flow:iec_material:material"
    assert say("matchbox")["answer_guide"] == "out_of_scope"
    assert say("chief minister", section="waste")["answer_guide"] == "out_of_scope"


def test_live_vehicle_number_is_shown():
    record = {"vehcileNumber": "WB40AB6787", "date": "16/12/2026", "time": "10:41:00", "area": "", "userName": "X",
              "userMobile": "9999999999", "latitude": "22.5", "longitude": "88.3"}
    answer = rag.render("garbage_vehicles", {"data": [record]}, "Where are the garbage vehicles?")["answer"]
    assert "WB40AB6787 – last seen 16/12/2026" in answer and "9999999999" not in answer


LIVE_TYPES = [{"categoryNameEn": c, "issues": [{"issueNameEn": i} for i in issues]} for c, issues in {
    "Door-to-Door Waste Collection": ["Waste not collected", "Collector did not visit lane/house"],
    "Street Sweeping & Cleaning": ["Street not cleaned", "Litter accumulation"],
    "Bulk Waste / Special Waste": ["Dead animal lifting issue"]}.items()]  # names of the live API, 16 Dec 2026


@pytest.mark.parametrize("message,issue", [
    ("dead dog on road", "Dead animal lifting issue"), ("kachra gadi nahi aayi", "Waste not collected"),
    ("The garbage vehicle did not come", "Waste not collected"), ("ময়লার গাড়ি আসেনি", "Waste not collected"),
    ("कचरा गाड़ी नहीं आई", "Waste not collected"), ("street not swept", "Street not cleaned"),
    ("garbage lying on road", "Litter accumulation"), ("सड़क पर कचरा पड़ा है", "Litter accumulation"),
    ("street light not working", None), ("mosquito problem in my area", None), ("where is the garbage vehicle", None),
])
def test_everyday_problems_find_the_live_issue(message, issue):
    found, _ = rag.find_issue(LIVE_TYPES, message)
    assert (found or {}).get("issueNameEn") == issue


# ---------- language bugs fixed 2026-12-18 ----------

@pytest.mark.parametrize("message, lang, item", [
    ("প্লাস্টিক বোতল", "bn", "plastic_bottle"),                 # catalogue says "প্লাস্টিকের বোতল"
    ("প্লাস্টিক বোতল কোন বিনে?", "bn", "plastic_bottle"),
    ("ওষুধ পাতা", "bn", "medicine_packaging"),
    ("पुराना मोबाइल फोन", "hi", "mobile_phone"),                  # catalogue says "फ़ोन" (with the dot)
    ("दवाई की खाली पत्ती", "hi", "medicine_packaging"),          # catalogue says "दवाई का पत्ता"
    ("प्लास्टिक बोतल", "hi", "plastic_bottle"),
])
def test_item_names_without_endings_or_dots(message, lang, item):
    reply = say(message, lang)
    assert reply["answer_guide"] == f"iec:item:{item}" and reply["lang"] == lang


@pytest.mark.parametrize("composed, decomposed", [
    ("পাবলিক টয়লেট কোথায়",
     "পাবলিক টয়লেট কোথায়"),
])
def test_bengali_letters_typed_either_way(composed, decomposed):
    """Some keyboards type "য়" as one character (U+09DF), others as য + dot: both are understood."""
    assert say(composed, "bn")["answer_guide"] == say(decomposed, "bn")["answer_guide"] == "toilets_list"


@pytest.mark.parametrize("message, lang", [
    ("Play games", "en"), ("play games", "bn"), ("খেলা খেলুন", "bn"), ("গেম খেলব", "bn"),
    ("खेल खेलें", "hi"), ("game khelna hai", "hi"), ("कौन से गेम हैं", "hi"),
])
def test_typed_play_games_shows_the_games(message, lang):
    reply = say(message, lang)
    assert reply["answer_guide"] == "games_menu"
    assert "Play waste quiz" in reply["suggestions"]
    if lang != "en":
        assert not [label for label in reply["suggestion_labels"] if re.search(r"[A-Za-z]{3}", label)]


@pytest.mark.parametrize("message", ["play cricket game", "Who won the game?"])
def test_other_games_are_not_our_games(message):
    assert say(message, "en")["answer_guide"] != "games_menu"


@pytest.mark.parametrize("message, lang", [
    ("मैं रक्तदाता बनना चाहता हूँ", "hi"), ("আমি রক্তদাতা হতে চাই", "bn"), ("main blood donor banna chahta hoon", "hi"),
])
def test_becoming_a_donor_starts_registration(message, lang, logged_in):
    assert say(message, lang)["answer_guide"].startswith("flow:blood_donor")


@pytest.mark.parametrize("message", ["অভিযোগ জানাতে চাই", "obhijog korte chai", "नई शिकायत दर्ज करानी है"])
def test_wanting_to_complain_starts_a_complaint(message):
    assert say(message)["answer_guide"].startswith("flow:grievance")


@pytest.mark.parametrize("lang", LANGS)
def test_zone_names_are_translated(lang):
    reply = say("Which zones are there?", lang)
    assert reply["answer_guide"] == "zones"
    assert "Bankura" not in reply["answer"] and "Kolkata" not in reply["answer"]


def test_hindi_complaint_categories_are_translated():
    reply = say("नाली जाम है", "hi")
    assert "Drainage" not in reply["answer"] and "Street not swept" not in reply["answer"]


@pytest.mark.parametrize("message, lang", [("শহর সম্পর্কে বলুন", "bn"), ("मेरे शहर के बारे में बताओ", "hi")])
def test_about_my_city_shows_everything_without_not_found(message, lang):
    reply = say(message, lang)
    assert reply["answer_guide"] == "city_info"
    assert i18n.tr("I couldn't find that in the city information. Here is what is available:", lang) not in reply["answer"]


@pytest.mark.parametrize("lang", LANGS)
def test_city_titles_and_van_statuses_are_translated(lang):
    city = say("Tell me about my city", lang)["answer"]
    vans = say("Where are the garbage vehicles?", lang)["answer"]
    assert "My City:" not in city
    assert "(Collecting)" not in vans and "(On route)" not in vans


def test_no_bracketed_plurals_in_hindi():
    assert not [v for v in i18n.catalog("hi").values() if re.search(r"[ऀ-ॿ]\([ऀ-ॿ]+\)", v)]


@pytest.mark.parametrize("message", ["আমার এলাকায় ময়লা পড়ে আছে", "রাস্তায় ময়লা পড়ে আছে"])
def test_bengali_garbage_lying_is_a_problem(message):
    assert say(message, "bn")["answer_guide"] == "report_problem"
