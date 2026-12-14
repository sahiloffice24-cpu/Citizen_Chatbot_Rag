"""Check that every quote in the FAQ files appears on the cited PDF page.

Files: data/iec/faq_draft.json and data/iec/faq_iec_dataset.json (its SWM Rules 2026 quotes;
sources with only a page reference are skipped).

Usage:  python tools/verify_faq_sources.py D:\\IEC Datasets   (folders holding the PDFs)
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

ROOT = Path(__file__).resolve().parent.parent
FAQS = [ROOT / "data" / "iec" / "faq_draft.json", ROOT / "data" / "iec" / "faq_iec_dataset.json"]


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


@lru_cache(maxsize=None)
def pages(path: Path) -> list[str]:
    return [norm(p.extract_text() or "") for p in pypdf.PdfReader(path).pages]


def find_pdf(name: str, pdf_dirs: list[Path]) -> Path:
    for folder in pdf_dirs:
        if (folder / name).exists():
            return folder / name
    raise FileNotFoundError(f"{name} not found in {', '.join(map(str, pdf_dirs))}")


def main(pdf_dirs: list[Path]) -> int:
    checked = missing = entries = 0
    for faq in FAQS:
        data = json.loads(faq.read_text(encoding="utf-8"))
        docs = data["documents"]
        for entry in data["entries"]:
            quoted = [src for src in entry["sources"] if src.get("quotes")]
            entries += bool(quoted)
            for src in quoted:
                page = pages(find_pdf(docs[src["doc"]]["file"], pdf_dirs))[src["pdf_page"] - 1]
                for quote in src["quotes"]:
                    checked += 1
                    if norm(quote) not in page:
                        missing += 1
                        print(f"MISSING  {entry['id']}  {src['doc']} p.{src['pdf_page']}: {quote[:80]}")
    print(f"{checked} quotes checked in {entries} entries, {missing} not found.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main([Path(a) for a in sys.argv[1:]] or [Path(r"D:\IEC"), ROOT / "Datasets"]))
