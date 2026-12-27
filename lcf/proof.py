"""Find a claim's quotation in its source, to show it highlighted."""
from __future__ import annotations

import html
import re

CONTEXT = 500
# A page footer of numbered law reports can fall in the middle of a sentence, for example
# "... prima facie appears 12 (2009) 1 SCC 267. 13 (2011) 12 SCC 349. (new page) to be ...".
FOOTNOTE = r"[^a-zA-Z0-9]+\d{1,3}\s+\(\d{4}\)[^\n]{0,200}\n\s*\n[^a-zA-Z0-9]*"


# A PDF can store these letters as one joined character. A model writes them apart.
JOINED = {"ffi": "\ufb03", "ffl": "\ufb04", "ff": "\ufb00", "fi": "\ufb01", "fl": "\ufb02"}

LEFT_OUT = 600  # the most characters a "..." may stand for


def word_pattern(word: str) -> str:
    """The word, with its letters apart or joined."""
    return re.sub("|".join(JOINED), lambda m: f"(?:{m.group()}|{joined_forms(m.group())})",
                  re.escape(word), flags=re.I)


def joined_forms(letters: str) -> str:
    """Every way a PDF may join these letters, such as f + fi for ffi."""
    whole = [JOINED[letters.lower()]]
    if letters.lower() in ("ffi", "ffl"):
        whole += ["f" + JOINED["f" + letters[-1].lower()], JOINED["ff"] + letters[-1]]
    return "|".join(whole)


def spans(text: str, quote: str) -> list[tuple[int, int]]:
    """Every place the quoted words appear, ignoring punctuation, line breaks and page footers.

    A quotation may leave words out with "...". Every piece must then be there, in order
    and close together, and the span includes what was left out, so a reader sees it.
    """
    for letters, joined in JOINED.items():
        quote = quote.replace(joined, letters)
    pieces = [re.findall(r"[a-zA-Z0-9]+", part) for part in re.split(r"\.\s?\.\s?\.|\u2026", quote)]
    pieces = [words for words in pieces if words]
    if not pieces or any(len(words) < 4 for words in pieces):
        return []
    gap = rf"(?:{FOOTNOTE}|[^a-zA-Z0-9]+)"
    pattern = (r"(?<![a-zA-Z0-9])"
               + rf"(?![a-zA-Z0-9])[\s\S]{{1,{LEFT_OUT}}}?(?<![a-zA-Z0-9])".join(
                   gap.join(map(word_pattern, words)) for words in pieces)
               + r"(?![a-zA-Z0-9])")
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
