"""Build data/words/english.txt, the real English words used by app/scope.py.

Source: the npm package "dictionary-en" (Hunspell en_US, made from SCOWL; licence kept next
to the list). Run once, only when changing the dictionary:

    npm pack dictionary-en && tar xzf dictionary-en-*.tgz
    python tools/build_english_words.py package
"""
import re
import shutil
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "words"


def expand(dic: list[str], aff: list[str]) -> set[str]:
    """Every word with its endings and prefixes; names (capital letters) are left out."""
    rules: dict[str, list] = {}
    for line in aff:
        part = line.split()
        if len(part) >= 5 and part[0] in ("SFX", "PFX"):
            strip = "" if part[2] == "0" else part[2]
            rules.setdefault(part[1], []).append((part[0], strip, part[3].split("/")[0], part[4]))
    words = set()
    for line in dic:
        word, _, flags = line.strip().partition("/")
        if not re.fullmatch(r"[a-z]{2,}", word):
            continue
        forms = {word}
        for flag in flags:
            for kind, strip, add, condition in rules.get(flag, []):
                if kind == "SFX" and re.search(f"(?:{condition})$", word):
                    forms.add(word[:len(word) - len(strip)] + add)
        for flag in flags:
            for kind, _, add, _ in rules.get(flag, []):
                if kind == "PFX":
                    forms |= {add + form for form in set(forms)}
        words |= {f for f in forms if f.isalpha()}
    return words


if __name__ == "__main__":
    package = Path(sys.argv[1])
    found = expand((package / "index.dic").read_text(encoding="utf-8").splitlines(),
                   (package / "index.aff").read_text(encoding="utf-8").splitlines())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "english.txt").write_text("\n".join(sorted(found)) + "\n", encoding="utf-8", newline="\n")
    shutil.copy(package / "license", OUT / "english.LICENSE.txt")
    print(len(found), "words")
