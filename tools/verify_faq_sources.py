"""Check that every quote in data/iec/faq_draft.json appears on the cited PDF page.

Usage:  python tools/verify_faq_sources.py D:\\IEC
Needs:  pip install pypdf   (a development tool only; the chatbot does not use it)

Text is compared after Unicode NFKC (so the PDF ligature "ﬁ" matches "fi"), straight
quotes and collapsed whitespace, ignoring case. Exit code 1 if any quote is missing.
"""
import json
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

import pypdf

FAQ = Path(__file__).resolve().parent.parent / "data" / "iec" / "faq_draft.json"


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


@lru_cache(maxsize=None)
def pages(path: Path) -> list[str]:
    return [norm(p.extract_text() or "") for p in pypdf.PdfReader(path).pages]


def main(pdf_dir: Path) -> int:
    data = json.loads(FAQ.read_text(encoding="utf-8"))
    docs = data["documents"]
    checked = missing = 0
    for entry in data["entries"]:
        for src in entry["sources"]:
            text = pages(pdf_dir / docs[src["doc"]]["file"])
            page = text[src["pdf_page"] - 1]
            for quote in src["quotes"]:
                checked += 1
                if norm(quote) not in page:
                    missing += 1
                    print(f"MISSING  {entry['id']}  {src['doc']} p.{src['pdf_page']}: {quote[:80]}")
    print(f"{checked} quotes checked in {len(data['entries'])} entries, {missing} not found.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else r"D:\IEC")))
