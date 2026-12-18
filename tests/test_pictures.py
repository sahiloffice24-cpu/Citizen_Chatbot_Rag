"""Item pictures (app/pictures.py): a line of the department's list has its own picture, else its item's."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import iec, pictures, quiz
from app.main import app

ROOT = Path(__file__).resolve().parent.parent
ITEMS = json.loads((ROOT / "data" / "iec" / "waste_items.json").read_text(encoding="utf-8"))
client = TestClient(app)


def test_slug_of_a_line():
    assert pictures.slug("Paper advertisements and pamphlets") == "paper_advertisements_and_pamphlets"
    assert pictures.slug("Tissue paper rolls (empty cardboard cores)") == "tissue_paper_rolls"


def test_every_photo_is_named_after_an_item_or_a_line_and_is_small():
    names = {i["id"] for i in ITEMS["items"]} | {pictures.slug(l) for i in ITEMS["items"] for l in i.get("department", [])}
    photos = [p for p in (pictures.PICTURES_DIR / "items").iterdir() if p.suffix.lower() in (".webp", ".png", ".jpg")]
    assert photos
    for p in photos:
        assert p.stem in names, f"{p.name} is not an item id or a line of the list"
        assert p.stat().st_size < 30 * 1024, f"{p.name} is too big for phones"
        response = client.get(f"/static/quiz/items/{p.name}")
        assert response.status_code == 200 and response.headers["content-type"].startswith("image/")


def test_every_picture_field_names_a_file():
    for item in ITEMS["items"]:
        if item.get("picture"):
            assert pictures.picture("items", item["picture"]), item["id"]


def test_a_line_has_its_own_picture_and_the_item_its_chosen_one():
    by_id = quiz.catalogue()["by_id"]
    magazines = next(i for i in by_id.values() if i["name"]["en"] == "Old magazines")
    assert quiz._item_card(magazines)["image"] == "/static/quiz/items/old_magazines.webp"
    assert quiz._item_card(by_id["books"])["image"] == "/static/quiz/items/books_and_notebooks.webp"
    # A line without a picture of its own ("Paper posters") shows its item's picture.
    posters = next(i for i in by_id.values() if i["name"]["en"] == "Paper posters")
    assert quiz._item_card(posters)["image"] == "/static/quiz/items/office_papers.webp"
    # A photo replaces the drawing of the same name.
    assert quiz._item_card(by_id["newspaper"])["image"] == "/static/quiz/items/newspaper.webp"


def test_answer_shows_the_picture_of_the_line_asked_about():
    assert iec.answer("where do I throw old magazines")["image"] == "/static/quiz/items/old_magazines.webp"
    assert iec.answer("egg cartons made of paper pulp which bin")["image"] == "/static/quiz/items/egg_cartons_made_of_paper_pulp.webp"
    assert iec.answer("where do I throw cardboard box")["image"] == "/static/quiz/items/corrugated_cardboard_boxes.webp"
    assert iec.answer("where do I throw banana peel")["image"] == "/static/quiz/items/banana_peel.svg"


def test_answer_without_a_picture_has_no_image():
    item = next(i for i in iec.catalogue()["items"] if not pictures.item_picture(i))
    assert "image" not in iec.item_answer(item)


def test_chat_reply_carries_the_image():
    reply = client.post("/chat", json={"message": "where should I throw paper receipts"}).json()
    assert reply["image"] == "/static/quiz/items/paper_receipts.webp"


def test_an_item_never_mixes_a_photo_with_a_drawing():
    """Once an item has photos, every name it is asked under shows a photo, never the old drawing or the emoji."""
    from app import iec
    for item in iec.catalogue()["items"]:
        shown = {pictures.item_picture(item, line) for line in (item.get("department") or []) + [None]}
        if any(p and p.endswith(".webp") for p in shown):
            assert all(p and p.endswith(".webp") for p in shown), item["id"]


def test_no_picture_is_shown_for_two_different_items():
    from app import iec
    used = {}
    for item in iec.catalogue()["items"]:
        for line in (item.get("department") or []) + [None]:
            if p := pictures.item_picture(item, line):
                used.setdefault(p, set()).add(item["id"])
    assert {p: ids for p, ids in used.items() if len(ids) > 1} == {}
