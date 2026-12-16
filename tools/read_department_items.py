"""Read the department's item list (IEC/Categorywise Waste Content.docx) into data/iec/department_items.json.

Every line of the document is kept, with its category, section and heading, so that
tests/test_department_items.py can check that the chatbot knows each one and gives its bin.
Run again when the department sends a new version:

    python -m tools.read_department_items
"""
import json
import re
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "IEC" / "Categorywise Waste Content.docx"
OUT = ROOT / "data" / "iec" / "department_items.json"
# Sentences and references of the document that are not items.
NOT_ITEMS = re.compile(r"^(important|note|these |the following|commercial properties|for commercial|households generate|"
                       r"if your objective|waste contaminated with|primarily|items that can|mainly infectious|"
                       r"contaminated recyclable plastic$|metallic sharps$|glass and metallic|yellow bag|red bag|blue container|"
                       r"white translucent|site\.bbmp|\+3)", re.I)


def read() -> list[dict]:
    out = []
    for row in Document(str(SOURCE)).tables[0].rows[1:]:
        category, cell = row.cells[0].text.strip(), row.cells[1]
        part = section = group = ""
        for line in (p.text.strip() for p in cell.paragraphs):
            if not line or NOT_ITEMS.search(line):
                continue
            if re.match(r"^\d+\.\s", line):
                part, section, group = line, "", ""
            elif re.match(r"^[A-M]\.\s", line):
                section, group = line, ""
            elif line.endswith(":"):
                group = line.rstrip(":")
            else:
                out.append({"category": category, "part": part, "section": section, "group": group,
                            "item": line.rstrip(".").strip()})
        for number, table in enumerate(cell.tables, 1):
            heading = [c.text.strip() for c in table.rows[0].cells]
            for r in table.rows[1:]:
                cells = [c.text.strip() for c in r.cells]
                for item in ([cells[1]] if len(cells) == 2 and heading[0] == "Sr."
                             else [x.strip() for x in cells[-1].split(",")]):
                    out.append({"category": category, "part": f"table {number}", "section": "" if heading[0] == "Sr." and
                                len(cells) == 2 else cells[0 if heading[0] != "Sr." else 1], "group": "", "item": item})
    return out


if __name__ == "__main__":
    items = read()
    OUT.write_text(json.dumps({"_about": "Made by tools/read_department_items.py. Do not edit.",
                               "document": SOURCE.name, "items": items}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8", newline="\n")
    print(len(items), "lines,", len({i["item"].lower() for i in items}), "different")
