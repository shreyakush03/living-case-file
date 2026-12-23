"""Find a claim's quotation in its source, to show it highlighted."""
from __future__ import annotations

import html
import re

CONTEXT = 500
# A page footer of numbered law reports can fall in the middle of a sentence, for example
# "... prima facie appears 12 (2009) 1 SCC 267. 13 (2011) 12 SCC 349. (new page) to be ...".
FOOTNOTE = r"[^a-zA-Z0-9]+\d{1,3}\s+\(\d{4}\)[^\n]{0,200}\n\s*\n[^a-zA-Z0-9]*"


def spans(text: str, quote: str) -> list[tuple[int, int]]:
    """Every place the quoted words appear, ignoring punctuation, line breaks and page footers."""
    words = re.findall(r"[a-zA-Z0-9]+", quote)
    if len(words) < 4:
        return []
    pattern = r"(?<![a-zA-Z0-9])" + rf"(?:{FOOTNOTE}|[^a-zA-Z0-9]+)".join(map(re.escape, words)) + r"(?![a-zA-Z0-9])"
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
