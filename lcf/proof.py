"""Find a claim's quotation in its source, to show it highlighted."""
from __future__ import annotations

import html
import re

CONTEXT = 500


def spans(text: str, quote: str) -> list[tuple[int, int]]:
    """Every place the quoted words appear, ignoring punctuation and line breaks."""
    words = re.findall(r"[a-zA-Z0-9]+", quote)
    if len(words) < 4:
        return []
    pattern = r"(?<![a-zA-Z0-9])" + r"[^a-zA-Z0-9]+".join(map(re.escape, words)) + r"(?![a-zA-Z0-9])"
    return [found.span() for found in re.finditer(pattern, text, re.I)]


def locate(text: str, quote: str) -> tuple[str, str, str] | None:
    """Return (before, quoted words, after) for the first place the words appear."""
    found = spans(text, quote)
    if not found:
        return None
    start, end = found[0]
    return text[max(0, start - CONTEXT):start], text[start:end], text[end:end + CONTEXT]


def highlighted(parts: tuple[str, str, str]) -> str:
    """HTML for one passage. Everything from the document is escaped."""
    before, quoted, after = (html.escape(p) for p in parts)
    return (f'<div style="white-space:pre-wrap">&hellip;{before}<mark>{quoted}</mark>'
            f"{after}&hellip;</div>")
