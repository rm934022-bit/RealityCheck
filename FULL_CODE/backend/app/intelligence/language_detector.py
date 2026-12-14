"""Deterministic language and English/Hinglish code-mixing detector."""

from __future__ import annotations

import re

from app.intelligence.contracts import QueryLanguage
from app.intelligence.expression_lexicon import HINGLISH_LEXICAL_MARKERS

_DEVANAGARI_CHAR_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_ALPHA_RE = re.compile(r"[A-Za-z]")
_WORD_RE = re.compile(r"[a-zA-Z]+")


class LanguageDetector:
    """Classifies shopper text into English, Romanized Hinglish, Devanagari Hindi, or Mixed Script."""

    def detect(self, raw_query: str) -> tuple[QueryLanguage, list[str]]:
        if not isinstance(raw_query, str) or not raw_query.strip():
            return QueryLanguage.UNKNOWN, []

        has_devanagari = bool(_DEVANAGARI_CHAR_RE.search(raw_query))
        has_latin = bool(_LATIN_ALPHA_RE.search(raw_query))

        words = [m.group(0).lower() for m in _WORD_RE.finditer(raw_query)]
        hinglish_hits = list(dict.fromkeys(w for w in words if w in HINGLISH_LEXICAL_MARKERS))

        if has_devanagari and has_latin:
            return QueryLanguage.MIXED_SCRIPT, ["devanagari_script"] + hinglish_hits
        if has_devanagari and not has_latin:
            return QueryLanguage.HINDI_DEVANAGARI, ["devanagari_script"]
        if hinglish_hits:
            return QueryLanguage.HINGLISH, hinglish_hits
        if has_latin:
            return QueryLanguage.ENGLISH, []
        return QueryLanguage.UNKNOWN, []
