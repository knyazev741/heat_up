"""Deterministic validation of final human-language warmup text."""

from __future__ import annotations

import re
import unicodedata

_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_PERSONAL_CLAIMS = re.compile(
    r"\b(?:я лично|мой опыт|я работаю|я учусь|я живу|я из\s|мой проект|я запустил|я тестировал)\b",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split()).strip()


def validate_writer_text(
    text: str | None, *, language: str | None, goal: str | None = None
) -> str | None:
    if not text:
        return None
    normalized = normalize_text(text)
    limit = 40 if goal == "comment_on_post" else 280
    if not normalized or len(normalized) > limit:
        return None
    if _URL.search(normalized) or _PERSONAL_CLAIMS.search(normalized):
        return None
    if goal == "comment_on_post":
        normalized = normalized.rstrip("!.").strip()
        words = normalized.split()
        if not 1 <= len(words) <= 2:
            return None
        if not re.fullmatch(
            r"[A-Za-zА-Яа-яЁё0-9-]+(?: [A-Za-zА-Яа-яЁё0-9-]+)?", normalized
        ):
            return None
    if language == "ru" and normalized:
        cyrillic = sum(1 for char in normalized if "а" <= char.lower() <= "я" or char.lower() == "ё")
        if cyrillic / len(normalized) < 0.10:
            return None
    if language == "en" and normalized:
        latin = sum(1 for char in normalized if "a" <= char.lower() <= "z")
        if latin / len(normalized) < 0.60:
            return None
    return normalized
