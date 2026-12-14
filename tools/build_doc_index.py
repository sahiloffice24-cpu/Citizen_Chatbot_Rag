"""Build the document passage index (data/rag/doc_passages.json) from the waste PDFs.

    python -m tools.build_doc_index

Reads every PDF in IEC/ and Datasets/, keeps the English pages, cuts them into short
passages (about PASSAGE_WORDS words, each with its PDF page) and writes them to
data/rag/doc_passages.json. app/docs.py searches these passages; the LLM fallback
(app/llm.py) gets the closest ones as background, next to the FAQ and waste items.

Passages are never shown to citizens as they are: they only ground the LLM fallback,
which is off until LLM_ENABLED=true.

Run it again whenever a PDF is added, removed or replaced. A new PDF not listed in
DOCUMENTS below is indexed with its file name as title; add it to DOCUMENTS to give it
a title, or to leave it out (use=False) with the reason.
"""
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pypdf

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = (ROOT / "IEC", ROOT / "Datasets")
OUT = ROOT / "data" / "rag" / "doc_passages.json"

PASSAGE_WORDS = 120   # words per passage, roughly
MIN_WORDS = 25        # shorter passages are dropped (headings, captions)
MIN_LETTER_SHARE = 0.6  # pages of tables and numbers are dropped
HEADER_SHARE = 0.3    # a line on this share of a document's pages is a running header or footer
MAX_NUMBER_SHARE = 0.25  # passages with more number tokens than this are tables
MIN_ENGLISH_SHARE = 0.85  # share of words that look like English words (vowels, normal capitals)
INDIC_SHARE = 0.05    # pages with more Hindi or Bengali letters than this are the Hindi text

# file name -> title, and whether its passages are used. A document is left out when
# its facts could be wrong for citizens of this city (superseded law, another city).
DOCUMENTS = {
    "solid-waste-management-rules-2026.pdf": {
        "title": "Solid Waste Management Rules, 2026 (Gazette of India)", "use": True},
    "Plastic Waste Management Rules, 2016, (Second Amendments), 2021.pdf": {
        "title": "Plastic Waste Management (Second Amendment) Rules, 2021", "use": True},
    "OWM_at_Home_A_Guidebook_English.pdf": {
        "title": "Organic Waste Management at Home: A Guidebook", "use": True},
    "PromotingBehaviourChange-forStrengtheningWasteSegregation-at-Source-PolicyGuidelines.pdf": {
        "title": "Promoting Behaviour Change for Strengthening Waste Segregation at Source", "use": True},
    "segregate.pdf": {
        "title": "Segregate, Segregate, Segregate (Centre for Science and Environment, 2020)", "use": True},
    "swachh-bharat-2.pdf": {
        "title": "Swachh Bharat Mission (Urban) 2.0 Operational Guidelines", "use": True},
    "IEC_Research_Summary.pdf": {
        "title": "IEC Research Summary", "use": True},
    "20240710555191345.pdf": {
        "title": "Solid Waste Management Rules, 2016 (as amended)", "use": False,
        "reason": "Replaced by the Solid Waste Management Rules, 2026: its rules could contradict them."},
    "Report_IN_Nagpur_SolidWasteManagement_ArcadisGermanyGmbH_2017.pdf": {
        "title": "Nagpur Solid Waste Management Report (Arcadis, 2017)", "use": False,
        "reason": "About Nagpur: its fees, schedules and figures are not this city's."},
}

# Pages starting with these are lists, not guidance.
SKIP_PAGE = re.compile(r"^\W*(table of )?contents\b|^\W*(references|bibliography|acknowledge?ments?|abbreviations"
                       r"|acronyms|foreword|glossary)\b", re.I)
INDIC = re.compile(r"[\u0900-\u0DFF]")  # Devanagari, Bengali and other Indic scripts
TOC_LINE = re.compile(r"(\.\s*){4,}\s*\d+\s*$|^\s*\d{1,3}\s*$")
SENTENCE = re.compile(r"(?<=[.!?;])\s+(?=[A-Z(\"'])")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _line_key(line: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line)).strip().lower()


def repeated_lines(pages: list[str]) -> set[str]:
    """Running headers and footers: lines (page numbers aside) on at least HEADER_SHARE of the pages."""
    counts = Counter(key for text in pages for key in {_line_key(line) for line in text.splitlines()} if key)
    return {key for key, n in counts.items() if n >= max(2, len(pages) * HEADER_SHARE)}


def clean(text: str, headers: set[str] = frozenset()) -> str:
    """One page of PDF text as running prose: no headers, page numbers, contents lines or broken words."""
    lines = [line for line in text.replace("\u00ad", "").splitlines()
             if not TOC_LINE.search(line) and _line_key(line) not in headers]
    text = "\n".join(lines)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # hyphen at a line break
    text = re.sub(r"[\uf000-\uf8ff\ufffd]", " ", text)     # icon fonts and unreadable glyphs
    text = re.sub(r"[\u2022\u25aa\u25cf\u25a0\u25e6]", " ", text)  # bullets
    if len(INDIC.findall(text)) <= len(text) * INDIC_SHARE:
        text = INDIC.sub(" ", text)  # a Hindi page header on an English page
    return re.sub(r"\s+", " ", text).strip()


def usable(text: str) -> bool:
    if len(text.split()) < MIN_WORDS or SKIP_PAGE.search(text[:80]):
        return False
    if INDIC.search(text):
        return False  # the Hindi half of the gazette; the English half carries the same rules
    letters = sum(c.isalpha() for c in text)
    return letters / max(1, sum(not c.isspace() for c in text)) >= MIN_LETTER_SHARE


def readable(passage: str) -> bool:
    """English prose, not a table of numbers or Hindi typed in a legacy font ("LoPN Hkkjr fe\u201dku")."""
    tokens = passage.split()
    numbers = sum(any(c.isdigit() for c in t) for t in tokens)
    words = [t.strip(".,;:()[]\"'") for t in tokens]
    words = [w for w in words if len(w) >= 3 and w.isalpha()]
    english = sum(bool(re.search(r"[aeiouyAEIOUY]", w)) and (w.islower() or w.istitle() or w.isupper())
                  and w.isascii() for w in words)
    return numbers <= len(tokens) * MAX_NUMBER_SHARE and english >= max(1, len(words)) * MIN_ENGLISH_SHARE


def passages(text: str) -> list[str]:
    """Sentences grouped into passages of about PASSAGE_WORDS words."""
    out, current = [], []
    for sentence in SENTENCE.split(text):
        words = sentence.split()
        if len(words) > PASSAGE_WORDS * 2:  # a run-on table: cut it into pieces
            for i in range(0, len(words), PASSAGE_WORDS):
                out.append(" ".join(words[i:i + PASSAGE_WORDS]))
            continue
        current.extend(words)
        if len(current) >= PASSAGE_WORDS:
            out.append(" ".join(current))
            current = []
    if current:
        if out and len(current) < MIN_WORDS:
            out[-1] += " " + " ".join(current)  # a short tail joins the passage before it
        else:
            out.append(" ".join(current))
    return [p for p in out if len(p.split()) >= MIN_WORDS and readable(p)]


def build() -> dict:
    documents, all_passages, seen = {}, [], {}
    pdfs = sorted(p for folder in FOLDERS if folder.exists() for p in folder.glob("*.pdf"))
    for number, path in enumerate(pdfs, 1):
        digest = sha256(path)
        rel = path.relative_to(ROOT).as_posix()
        if digest in seen:
            print(f"  same file as {seen[digest]}, skipped: {rel}")
            continue
        seen[digest] = rel
        info = DOCUMENTS.get(path.name, {"title": path.stem, "use": True})
        doc_id = f"doc{len(documents) + 1:02d}"
        entry = {"file": rel, "title": info["title"], "sha256": digest, "use": info["use"]}
        if not info["use"]:
            entry["reason"] = info["reason"]
            documents[doc_id] = entry
            print(f"  left out: {rel} ({info['reason']})")
            continue
        reader = pypdf.PdfReader(path)
        raw = [page.extract_text() or "" for page in reader.pages]
        headers = repeated_lines(raw)
        count, kept_pages = 0, 0
        for page_number, page_text in enumerate(raw, 1):
            text = clean(page_text, headers)
            if not usable(text):
                continue
            kept_pages += 1
            for i, passage in enumerate(passages(text), 1):
                all_passages.append({"id": f"{doc_id}-p{page_number}-{i}", "doc": doc_id,
                                     "page": page_number, "text": passage})
                count += 1
        entry.update(pages=len(reader.pages), pages_used=kept_pages, passages=count)
        documents[doc_id] = entry
        print(f"  {rel}: {kept_pages}/{len(reader.pages)} pages, {count} passages")
    return {
        "_about": "Passages of the waste PDFs in IEC/ and Datasets/, for the LLM fallback (app/docs.py, "
                  "app/llm.py). Built by tools/build_doc_index.py: do not edit by hand, run it again.",
        "built": date.today().isoformat(),
        "documents": documents,
        "passages": all_passages,
    }


def main() -> int:
    index = build()
    OUT.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(index['passages'])} passages from "
          f"{sum(d['use'] for d in index['documents'].values())} documents -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
