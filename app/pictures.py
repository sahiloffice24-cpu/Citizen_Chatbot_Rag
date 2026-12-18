"""Pictures for the quiz, the games and the item answers: files in app/static/quiz/<kind>/.

An item's picture is found in this order:
  1. the line of the department's list it was asked under: "Old magazines" -> items/old_magazines.webp
  2. the file named in the item's "picture" field in data/iec/waste_items.json ("books_and_notebooks")
  3. the file named after the item's id: items/books.webp (or .svg)
Nothing found: the app shows the item's emoji. A new file is picked up without a restart.

tools/make_item_pictures.py turns full-size pictures into the small WebP files used here.
"""
import re
from functools import lru_cache
from pathlib import Path

PICTURES_DIR = Path(__file__).resolve().parent / "static" / "quiz"
PICTURE_TYPES = (".webp", ".png", ".jpg", ".svg")  # the first one found wins: a photo replaces the drawing
NOTE = re.compile(r"\s*\([^)]*\)")  # "Tissue paper rolls (empty cardboard cores)": the note is not in the name


def slug(text: str) -> str:
    """A file name for a line of the list: "Paper advertisements and pamphlets" -> "paper_advertisements_and_pamphlets"."""
    return re.sub(r"[^a-z0-9]+", "_", NOTE.sub("", text).lower()).strip("_")


@lru_cache(maxsize=8)
def _files(kind: str, mtime: float) -> dict[str, str]:
    files = sorted((PICTURES_DIR / kind).glob("*"), key=lambda p: -PICTURE_TYPES.index(p.suffix.lower())
                   if p.suffix.lower() in PICTURE_TYPES else 0)
    return {p.stem: f"/static/quiz/{kind}/{p.name}" for p in files if p.suffix.lower() in PICTURE_TYPES}


def picture(kind: str, key: str | None) -> str | None:
    """The address of a picture ("bins", "items", "games", "suspects"), or None when there is no file for it."""
    folder = PICTURES_DIR / kind
    if not key or not folder.is_dir():
        return None
    return _files(kind, folder.stat().st_mtime).get(key)


def item_picture(item: dict, line: str | None = None) -> str | None:
    """The picture of an item, asked under one line of the department's list (`line`) or under its own name."""
    for key in (slug(line) if line else None, item.get("picture"), item["id"].partition("#")[0]):
        found = picture("items", key)
        if found:
            return found
    return None
