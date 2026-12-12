"""Tiny translation layer.

Source strings are English. Each language has a JSON file in ``locales/`` that maps
the English string to its translation; anything missing falls back to English.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

LANGUAGES = {
    "en": "English",
    "es": "Español",
    "zh": "中文",
    "hi": "हिन्दी",
    "ar": "العربية",
    "pt": "Português",
    "fr": "Français",
    "ru": "Русский",
    "de": "Deutsch",
    "ja": "日本語",
}
RTL = {"ar"}
LOCALE_DIR = Path(__file__).resolve().parent / "locales"

_lang = "en"
_table: dict[str, str] = {}


def detect() -> str:
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        for part in value.split(":"):
            code = part.split(".")[0].split("_")[0].split("-")[0].lower()
            if code in LANGUAGES:
                return code
    return "en"


def set_language(code: str | None) -> str:
    """Set the UI language ("auto" or None = from the environment). Returns the code used."""
    global _lang, _table
    if not code or code == "auto":
        code = detect()
    _lang = code if code in LANGUAGES else "en"
    _table = {}
    if _lang != "en":
        try:
            _table = json.loads((LOCALE_DIR / f"{_lang}.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _table = {}
    return _lang


def current() -> str:
    return _lang


def is_rtl() -> bool:
    return _lang in RTL


def _(text: str, **kwargs) -> str:
    translated = _table.get(text) or text
    return translated.format(**kwargs) if kwargs else translated
