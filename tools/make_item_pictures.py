"""Make the small item pictures used by the chat from full-size ones.

    python tools/make_item_pictures.py                      # every picture in IEC/items_original/ and its folders
    python tools/make_item_pictures.py "IEC/items_original/paper_cardboard/02_Old magazines.png"

Each picture is named after a line of the department's list or an item id; a number in front
is ignored ("02_Old magazines.png" -> app/static/quiz/items/old_magazines.webp). A name that is
neither is skipped with a warning, so a picture is never shown for the wrong thing.

Output: 256 x 256 WebP, quality 80, transparent background kept (about 15 KB each). That is sharp on
phones and light on mobile data. Keep the full-size originals in IEC/items_original/, outside the app.
"""
import json
import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.pictures import slug  # noqa: E402

SOURCE = ROOT / "IEC" / "items_original"
TARGET = ROOT / "app" / "static" / "quiz" / "items"
ITEMS = ROOT / "data" / "iec" / "waste_items.json"
SIZE = 256
QUALITY = 80
TYPES = {".png", ".jpg", ".jpeg", ".webp"}


def known_names() -> dict[str, str]:
    """File name -> what it shows, for every item id and line of the department's list."""
    names = {}
    for item in json.loads(ITEMS.read_text(encoding="utf-8"))["items"]:
        names[item["id"]] = item["id"]
        for line in item.get("department", []):
            names.setdefault(slug(line), f'{item["id"]}: {line}')
    return names


def convert(path: Path, name: str) -> Path:
    picture = Image.open(path).convert("RGBA")
    picture.thumbnail((SIZE, SIZE), Image.LANCZOS)
    square = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))  # not square: centred on a transparent square
    square.paste(picture, ((SIZE - picture.width) // 2, (SIZE - picture.height) // 2))
    out = TARGET / f"{name}.webp"
    square.save(out, "WEBP", quality=QUALITY, method=6)
    return out


def main(args: list[str]) -> int:
    files = [Path(a) for a in args] or sorted(p for p in SOURCE.rglob("*") if p.suffix.lower() in TYPES)
    names = known_names()
    skipped = 0
    for path in files:
        name = slug(re.sub(r"^\d+[_\s.-]*", "", path.stem))
        if name not in names:
            print(f"SKIPPED  {path.name}: not an item id or a line of the list (data/iec/waste_items.json)")
            skipped += 1
            continue
        out = convert(path, name)
        print(f"{out.stat().st_size / 1024:5.1f} KB  {out.name}  <- {path.name}  ({names[name]})")
    return 1 if skipped else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
