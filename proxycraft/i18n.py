"""Interface language is separate from the language of a printed card."""

import locale
import os

from proxycraft.catalog import HOME
from proxycraft.media import read_json, write_json

# The engine's legacy messages are German. Select the desktop locale at the UI boundary.
_language = "de"


def current():
    return _language


def preferred():
    configured = os.environ.get("PROXYCRAFT_LANGUAGE") or read_json(
        HOME / "language.json", ""
    )
    if configured in ("de", "en"):
        return configured
    return (
        "de"
        if (locale.getlocale()[0] or "").lower().startswith(("de", "german"))
        else "en"
    )


def set_language(lang, *, save=False):
    global _language
    if lang not in ("de", "en"):
        raise ValueError("Unsupported language")
    if save:
        write_json(HOME / "language.json", lang)
    _language = lang


def t(english, german):
    return english if _language == "en" else german


def tr(value):
    """Translate only interface strings. Never run this over a card or a deck entry."""
    if _language == "de" or not isinstance(value, str) or not value:
        return value
    from proxycraft.english import translate

    return translate(value)
