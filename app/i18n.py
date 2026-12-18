"""Reply language: English, Bengali or Hindi.

The language is chosen per request (the app's setting, sent as `lang`), or detected
from the script the citizen wrote in. It is held in a context variable, so every
function that produces text can call tr() without passing the language around.

Translations live in data/i18n/<lang>.json, keyed by the exact English text (with the
same {placeholders}). A text without a translation is shown in English, so adding a
new English text never breaks anything. Edits to those files apply without a restart.

The Bengali and Hindi texts were written for this project and should be reviewed by
native speakers before going live.
"""
import contextvars
import json
import re
from functools import lru_cache
from pathlib import Path

LANGS = ("en", "bn", "hi")
I18N_DIR = Path(__file__).resolve().parent.parent / "data" / "i18n"
BENGALI = re.compile(r"[ঀ-৿]")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# Speech recognition locale for each language (used by the chat page's mic button).
SPEECH_LOCALE = {"en": "en-IN", "bn": "bn-IN", "hi": "hi-IN"}

_lang: contextvars.ContextVar[str] = contextvars.ContextVar("lang", default="en")


def choose(requested: str | None, message: str = "") -> str:
    """The reply language: the app's setting, else the script the citizen typed in."""
    if requested in ("bn", "hi"):
        return requested
    if BENGALI.search(message):
        return "bn"
    if DEVANAGARI.search(message):
        return "hi"
    return "en"


def set_lang(lang: str) -> contextvars.Token:
    return _lang.set(lang if lang in LANGS else "en")


def reset(token: contextvars.Token) -> None:
    _lang.reset(token)


def get_lang() -> str:
    return _lang.get()


def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


def _files(lang: str) -> tuple[Path, ...]:
    """The waste FAQ's texts are kept apart; a text in <lang>.json wins."""
    return I18N_DIR / f"faq_{lang}.json", I18N_DIR / f"{lang}.json"


@lru_cache(maxsize=8)
def _catalog(lang: str, mtimes: tuple[float, ...]) -> dict[str, str]:
    data: dict = {}
    for path in _files(lang):
        if path.exists():
            data.update(json.loads(path.read_text(encoding="utf-8")))
    return {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, str)}


def catalog(lang: str) -> dict[str, str]:
    return _catalog(lang, tuple(_mtime(path) for path in _files(lang)))


def tr(text: str | None, lang: str | None = None) -> str | None:
    """`text` in the current language (English if there is no translation)."""
    if not text:
        return text
    lang = lang or _lang.get()
    if lang == "en":
        return text
    return catalog(lang).get(text, text)


def trf(text: str, **values) -> str:
    """Translate a template, then fill it: trf("You donated {days} days ago.", days=10)."""
    return tr(text).format(**values)


# Fields the APIs already send in Bengali (API document): shown instead of the English
# field when the reply language is Bengali. Hindi has no such fields: data/i18n/hi.json has the names.
BENGALI_FIELDS = {
    "categoryNameEn": "categoryNameMr",
    "issueNameEn": "issueNameMr",
    "districtName": "districtNameMar",
    "ulbName": "ulbNameMar",
    "issueName": "complaintTypeMar",  # complaint status (live API): Bengali despite "Mar"
}

# Names the API sends in English only (zones are district names): data/i18n has them in both languages.
TRANSLATED_FIELDS = ("zoneName",)


def localize_record(record: dict) -> dict:
    """A record with its names in the reply language: the API's own Bengali names, or our
    translation (Hindi, or a Bengali name the API left out)."""
    lang = _lang.get()
    if lang == "en" or not isinstance(record, dict):
        return record
    out = dict(record)
    for english, bengali in BENGALI_FIELDS.items():
        if lang == "bn" and out.get(bengali):
            out[english] = out[bengali]
        elif isinstance(out.get(english), str):
            out[english] = tr(out[english].strip())
    for field in TRANSLATED_FIELDS:  # no Bengali field in the API: our translation, both languages
        if isinstance(out.get(field), str):
            out[field] = tr(out[field].strip())
    if isinstance(out.get("issues"), list):
        out["issues"] = [localize_record(i) for i in out["issues"]]
    return out
