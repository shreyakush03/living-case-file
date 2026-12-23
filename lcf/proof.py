"""Find a claim's quotation in its source, to show it highlighted."""
from __future__ import annotations

import html
import re

CONTEXT = 500


def locate(text: str, quote: str) -> tuple[str, str, str] | None:
    """Return (before, quoted words, after), ignoring punctuation and line breaks."""
    words = re.findall(r"[a-zA-Z0-9]+", quote)
    if len(words) < 4:
        return None
    pattern = r"(?<![a-zA-Z0-9])" + r"[^a-zA-Z0-9]+".join(map(re.escape, words)) + r"(?![a-zA-Z0-9])"
    found = re.search(pattern, text, re.I)
    if not found:
        return None
    start, end = found.span()
    return text[max(0, start - CONTEXT):start], text[start:end], text[end:end + CONTEXT]


def highlighted(parts: tuple[str, str, str]) -> str:
    """HTML for one passage. Everything from the document is escaped."""
    before, quoted, after = (html.escape(p) for p in parts)
    return (f'<div style="white-space:pre-wrap">&hellip;{before}<mark>{quoted}</mark>'
            f"{after}&hellip;</div>")
