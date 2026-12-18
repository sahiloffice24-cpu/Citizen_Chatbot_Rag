"""Hide entries the live APIs still hold from app testing: zones named "Test Zone" or "abc", blood donors
named "Hshshs" or "Sample Donor", a toilet named after a tester.

The lists are in data/api_test_data.json, so staff can add a name without a code change. The real fix is
the backend team deleting these entries; HIDE_TEST_DATA=false in .env switches this off.
"""
import json
import os
import re
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "api_test_data.json"
# The fields that name an entry, and (blood donors) its address and e-mail, per API.
NAME_FIELDS = {"zone_list": ("zoneName",), "toilets": ("toiletName",), "blood_donors": ("bD_Name", "bD_Address")}
EMAIL_FIELDS = {"blood_donors": ("bD_Emailid",)}
# Random typing is looked for only in people's names: places use acronyms ("Bengal SBM", "KMC toilet").
RANDOM_CHECKED = {"blood_donors"}
LETTERS = re.compile(r"[a-z]+")
VOWELS = set("aeiouy")
SHORT_FORMS = {"md", "sk", "mr", "dr", "jr", "sr", "st"}  # "Md Rahim", "Sk Abdul": real short forms


@lru_cache(maxsize=2)
def _load(mtime: float) -> dict:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    return {"words": {w.lower() for w in data.get("words", [])},
            "email": [e.lower() for e in data.get("email_contains", [])],
            "hide": {api: {n.strip().lower() for n in names} for api, names in data.get("hide", {}).items()}}


def _rules() -> dict | None:
    if os.getenv("HIDE_TEST_DATA", "true").strip().lower() in ("false", "0", "no", "off"):
        return None
    try:
        return _load(PATH.stat().st_mtime)
    except (OSError, ValueError):
        return None


def _random_typing(text: str) -> bool:
    """ "Hshshs", "bznznznn", "Ddddd": a word of 3+ letters with no vowel, or one letter 3 times in a row.
    Only Latin letters are checked; real names in Bengali or Hindi script are never hidden by this."""
    words = LETTERS.findall(text.lower())
    scraps = [w for w in words if len(w) == 2 and not set(w) & VOWELS and w not in SHORT_FORMS]  # "Bb Hc Nug"
    return any(len(w) >= 3 and not set(w) & VOWELS for w in words) or len(scraps) >= 2 \
        or bool(re.search(r"([a-z])\1\1", text.lower()))


def is_test(api_name: str, record: dict) -> bool:
    rules = _rules()
    if not rules or api_name not in NAME_FIELDS or not isinstance(record, dict):
        return False
    names = [str(record.get(f) or "").strip() for f in NAME_FIELDS[api_name]]
    if names[0].lower() in rules["hide"].get(api_name, set()):
        return True
    if any(set(LETTERS.findall(n.lower())) & rules["words"] for n in names):
        return True
    if api_name in RANDOM_CHECKED and any(_random_typing(n) for n in names):
        return True
    emails = [str(record.get(f) or "").lower() for f in EMAIL_FIELDS.get(api_name, ())]
    return any(part in e for e in emails for part in rules["email"])


def without_test(api_name: str, records: list) -> list:
    return [r for r in records if not is_test(api_name, r)]
