"""Every line of the department's item list (IEC/Categorywise Waste Content.docx) is known by the chatbot.

data/iec/department_items.json holds the lines (tools/read_department_items.py). Each one is named,
word for word, under "department" of one item or category in data/iec/, and asking where it goes
must give that entry. When the department sends a new list, the first test names the missing lines."""
import asyncio
import json
from collections import Counter
from pathlib import Path

import pytest

from app import chat, iec, quiz

LIST = json.loads((iec.IEC_DIR / "department_items.json").read_text(encoding="utf-8"))["items"]
LINES = sorted({line["item"].lower() for line in LIST})


def owners() -> dict[str, tuple[str, str]]:
    """Line -> (expected answer, category)."""
    cat = iec.catalogue()
    out = [(line.lower(), (f"iec:item:{i['id']}", i["category"])) for i in cat["items"] for line in i.get("department", [])]
    out += [(line.lower(), (f"iec:category:{k}", k)) for k, c in cat["categories"].items() for line in c.get("department", [])]
    twice = [line for line, n in Counter(line for line, _ in out).items() if n > 1]
    assert not twice, f"named under two items: {twice}"
    return dict(out)


def test_no_line_is_missing_or_invented():
    assert set(owners()) == set(LINES) and len(LINES) == 970


# "I want to give blood" is a blood donor: the single word is not waste. (Blood bags, samples and
# blood-stained things are all answered.)
NOT_ASKED = {"blood"}


@pytest.mark.parametrize("question", ["Where do I throw {}?", "{} goes in which bin", "how to dispose of {}", "{} kahan phenke",
                                      "I have {} at home, what should I do with it"])
def test_every_line_gets_its_own_answer(question):
    """Through the whole chatbot, so no other answer (complaint, van, safety) takes the question over."""
    wrong = []
    for line, (guide, _) in owners().items():
        if line not in NOT_ASKED:
            reply = asyncio.run(chat.process_chat(question.format(line)))
            if reply.get("answer_guide") != guide:
                wrong.append((line, guide, reply.get("answer_guide")))
    assert not wrong


# The document's four categories -> our categories (our bins are in waste_categories.json).
FITS = {
    "Dry Waste": {"dry_recyclable", "dry_other"},
    "Wet Waste": {"wet", "garden"},
    "Hazardous Waste": {"domestic_hazardous", "industrial", "used_oil"},
    "Biomedical Waste": {"home_medical", "healthcare"},
}
# Where the list says one thing and the approved guidance (Waste_Segregation_Chatbot_Guidance_Revised.docx)
# another, or the list names the thing in two categories: the answer given, and why.
KEPT = {
    ("Dry Waste", "e_waste"): "the list itself says to keep e-waste separate from dry waste; guidance: red bin",
    ("Dry Waste", "bulky"): "dry waste, but too big for a bin; guidance: separate pickup",
    ("Dry Waste", "c_and_d"): "guidance 4.3: tiles, sanitary ware and debris are never put in the blue bin",
    ("Dry Waste", "domestic_hazardous"): "'Tablets' stands among electronics; asked alone it is medicine. Both go in the red bin",
    ("Hazardous Waste", "e_waste"): "e-waste; red bin",
    ("Hazardous Waste", "home_medical"): "also in the list's biomedical part: needles and blood-stained items; yellow bin",
    ("Hazardous Waste", "healthcare"): "also in the list's biomedical part: hospitals and laboratories",
    ("Biomedical Waste", "domestic_hazardous"): "also in the list's hazardous part: medicines, disinfectants, batteries, mercury; red bin",
    ("Biomedical Waste", "industrial"): "also in the list's hazardous part: laboratory chemicals",
    ("Biomedical Waste", "sanitary"): "guidance: pads, diapers and condoms go wrapped with dry waste",
    ("Biomedical Waste", "e_waste"): "the list's own note: electronic healthcare waste; red bin",
    ("Biomedical Waste", "dry_recyclable"): "the list's own note: clean medicine packaging is dry waste",
    ("Biomedical Waste", "wet"): "the list's own note: canteen food of a hospital is wet waste",
}


def test_every_line_is_in_the_documents_category():
    own = owners()
    wrong = {(r["item"], r["category"], own[r["item"].lower()][1]) for r in LIST
             if own[r["item"].lower()][1] not in FITS[r["category"]] and (r["category"], own[r["item"].lower()][1]) not in KEPT}
    assert not wrong


def test_hospital_bag_colours_are_never_given_to_citizens():
    # The list's yellow, red, white and blue bags are for hospitals; the app has four household bins.
    for category in ("healthcare", "industrial", "used_oil"):
        reply = iec.category_answer(category)["answer"].lower()
        assert not any(f"{c} b" in reply for c in ("yellow", "red", "white", "blue", "green"))


@pytest.mark.parametrize("message,item", [
    ("toilet cleaner bottle kis dustbin me dale", "cleaning_chemicals"), ("gutkha packet kothay felbo", "gutkha_packet"),
    ("नेल पॉलिश कहाँ फेंकें", "cosmetic_chemical"), ("ব্যবহৃত মাস্ক কোথায় ফেলব", "face_mask"),
    ("where does a used tea bag go", "tea_leaves"), ("what should i do with used cooking oil", "cooking_oil"),
    ("where do i throw a broken plate", "ceramic"), ("where do i throw plate waste", "leftover_food"),
    ("phone battery which bin", "battery"), ("artificial flowers which bin", "decoration"),
])
def test_everyday_wordings(message, item):
    assert asyncio.run(chat.process_chat(message))["answer_guide"] == f"iec:item:{item}"


def test_the_quiz_asks_everyday_items_of_the_list():
    by_id = quiz.catalogue()["by_id"]
    for item, colour in {"cleaning_chemicals": "red", "cosmetic_chemical": "red", "sachet": "blue", "gutkha_packet": "blue",
                         "medicine_packaging": "blue", "cigarette": "blue", "stationery": "blue", "fruit_peels": "green",
                         "dairy": "green", "razor_blade": "yellow", "face_mask": "yellow"}.items():
        assert by_id[item]["bin"] == colour
    assert not {"hospital_waste", "industrial_waste", "cooking_oil"} & set(by_id)
