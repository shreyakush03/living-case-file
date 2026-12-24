"""One format for every passage, wherever it comes from.

A passage keeps its source, version, place and the source's hash, so it can be
checked again later. Matter documents pass the same permission check as
everywhere else. Saved annotations only help to find things.
"""
from __future__ import annotations

import hashlib
import re

from ..library import Library, LibraryError
from ..policy import Actor
from ..store import Store

PASSAGE = 3000

# Each pattern gives (reporter, year, volume, page).
_PATTERNS = (
    ("SCC", r"\((?P<y>\d{4})\)\s*(?P<v>\d+)\s*SCC\s*(?P<p>\d+)"),
    ("SCC", r"(?<!\()\b(?P<y>\d{4})\s*\((?P<v>\d+)\)\s*SCC\s*(?P<p>\d+)"),
    ("SCC", r"\b(?P<y>\d{4})\s+SCC\s*\((?P<v>\d+)\)\s*(?P<p>\d+)"),
    ("SCR", r"\((?P<y>\d{4})\)\s*(?P<v>\d+)\s*S\.?C\.?R\.?\s*(?P<p>\d+)"),
    ("SCR", r"\b(?P<y>\d{4})\s+S\.?C\.?R\.?\s*\((?P<v>\d+)\)\s*(?P<p>\d+)"),
    ("SCW", r"\b(?P<y>\d{4})\s+AIR\s+SCW\s+(?P<p>\d+)"),
    ("AIR", r"\bAIR\s+(?P<y>\d{4})\s+(?:SC|S\.C\.|SUPREME COURT)\s+(?P<p>\d+)"),
    ("AIR", r"\b(?P<y>\d{4})\s+AIR\s+(?:SC\s+)?(?P<p>\d+)"),
)


def citations_in(text: str) -> list[tuple[str, tuple]]:
    """Law report citations in a piece of text, as (words as written, key)."""
    found = {}
    for reporter, pattern in _PATTERNS:
        for match in re.finditer(pattern, text, re.I):
            parts = match.groupdict()
            key = (reporter, parts["y"], parts.get("v") or "", parts["p"])
            found.setdefault(key, " ".join(match.group().split()))
    return [(words, key) for key, words in found.items()]


# Words too common in case titles to tell one party from another.
_COMMON = {"state", "union", "india", "others", "limited", "company", "corporation", "shri", "smt",
           "anr", "ors", "another", "commissioner", "income", "board", "pvt", "private", "through",
           "secretary", "government"}


def case_name_pattern(title: str) -> tuple[str, re.Pattern] | None:
    """Matches "First v. Second" in text, from the distinctive words of both parties.

    Returns (a word of the second party to look for first, the pattern), or None
    when a party has no distinctive word.
    """
    parties = re.split(r"\s+vs?\.?\s+", title, flags=re.I)
    if len(parties) < 2:
        return None
    first, second = ([w for w in re.findall(r"[A-Za-z]{4,}", p) if w.lower() not in _COMMON][:2]
                     for p in parties[:2])
    if not first or not second:
        return None
    pattern = (r"\b" + r"\W+(?:\w+\W+){0,3}?".join(map(re.escape, first))
               + r"\b.{0,60}?\bv(?:s|ersus)?\b\.?.{0,40}?\b" + re.escape(second[0]))
    return second[0].lower(), re.compile(pattern, re.I | re.S)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def passage(*, kind: str, document_id: str, version: str, text: str, start: int, end: int,
            title: str = "", found_by: str = "") -> dict:
    """`text` is the whole source; the passage is the part from start to end."""
    start, end = max(0, start), min(len(text), end)
    return {"evidence_id": f"{document_id}@{version}:{start}-{end}", "source_kind": kind,
            "document_id": document_id, "source_version": version, "start": start, "end": end,
            "text": text[start:end], "source_text_sha256": text_hash(text), "title": title,
            "found_by": found_by}


class Retriever:
    def __init__(self, library: Library, store: Store, actor: Actor, profile: str = "plain"):
        self.library, self.store, self.actor, self.profile = library, store, actor, profile

    # --- judgments (public) ---------------------------------------------------
    def search(self, query: str, limit: int = 5, per_document: int = 1) -> list[dict]:
        hits = self.library.search(query, self.profile, limit=limit, per_document=per_document)
        return [self.judgment(h["document_id"], h["start"], h["end"], found_by=query)
                for h in hits]

    def judgment(self, document_id: str, start: int = 0, end: int | None = None,
                 found_by: str = "") -> dict:
        record = self.library.judgment(document_id)
        return passage(kind="judgment", document_id=document_id,
                       version=record["source_version"], text=record["text"], start=start,
                       end=end if end is not None else start + PASSAGE, title=record["title"],
                       found_by=found_by)

    def within(self, document_id: str, words: str, have: set) -> dict | None:
        """The part of one judgment that best matches the words and has not been read yet."""
        self.library.judgment(document_id)  # refuse an unknown ID
        wanted = set(re.findall(r"[a-z0-9]{3,}", words.lower()))
        parts = [(row, c) for row, c in enumerate(self.library._profile(self.profile)["chunks"])
                 if c["document_id"] == document_id]
        parts.sort(key=lambda p: -len(wanted & set(re.findall(r"[a-z0-9]{3,}",
                                                              p[1]["text"].lower()))))
        for row, _ in parts:
            place = self.library.clean_span(self.profile, row)
            if place is None:
                continue
            item = self.judgment(document_id, *place, found_by=words)
            if item["evidence_id"] not in have:
                return item
        return None

    # --- matter documents (permission checked) --------------------------------
    def document_record(self, document_id: str, version: str | None = None) -> dict:
        doc = self.store.document(document_id, version)
        # One message for missing and forbidden, so a refusal reveals nothing.
        if doc is None or not self.actor.can_read(doc):
            raise LibraryError(f"No document {document_id} is available to you")
        return doc

    def document(self, document_id: str, version: str | None = None, found_by: str = "") -> dict:
        doc = self.document_record(document_id, version)
        return {**passage(kind="matter_document", document_id=document_id, version=doc["version"],
                          text=doc["text"], start=0, end=len(doc["text"]), found_by=found_by),
                "visibility": doc["visibility"]}

    def source(self, document_id: str, version: str | None = None) -> dict:
        """The whole of one source the person may read, judgment or matter document."""
        if document_id in self.library.judgments:
            record = self.library.judgment(document_id)
            return {"kind": "judgment", "document_id": document_id, "title": record["title"],
                    "version": record["source_version"], "text": record["text"]}
        doc = self.document_record(document_id, version)
        return {"kind": "matter_document", "document_id": document_id, "title": document_id,
                "version": doc["version"], "text": doc["text"], "record": doc}

    # --- citations ------------------------------------------------------------
    def _citation_index(self) -> dict:
        if not hasattr(self.library, "citation_index"):
            index = {}
            for document_id, record in self.library.judgments.items():
                for _, key in citations_in(record.get("citations") or ""):
                    index[key] = document_id
            self.library.citation_index = index
        return self.library.citation_index

    def _annotated(self, item: dict) -> list[str]:
        """Citations the saved annotation places inside this passage, checked against the text."""
        try:
            entries = self.library.unit("citations", item["document_id"])["data"]
        except (LibraryError, OSError, KeyError):
            return []
        text = self.library.judgment(item["document_id"])["text"]
        return [e["text"] for e in entries if e.get("scope") != "current_case"
                and any(text[s["start"]:s["end"]] == e["text"]
                        and item["start"] <= s["start"] < item["end"] for s in e.get("spans", []))]

    def _name_patterns(self) -> list[tuple]:
        if not hasattr(self.library, "name_patterns"):
            patterns = []
            for document_id, record in self.library.judgments.items():
                if pattern := case_name_pattern(record.get("title") or ""):
                    patterns.append((document_id, *pattern))
            self.library.name_patterns = patterns
        return self.library.name_patterns

    def _named(self, item: dict) -> dict:
        """Library cases a passage names by their parties. A lead to check, not a citation."""
        lower, found = item["text"].lower(), {}
        for document_id, other_party, pattern in self._name_patterns():
            if document_id != item["document_id"] and other_party in lower:
                if match := pattern.search(item["text"]):
                    found[" ".join(match.group().split())] = document_id
        return found

    def follow(self, item: dict) -> tuple[dict, list[str]]:
        """The cases a passage cites: those in the library, and those that are not."""
        if item["source_kind"] != "judgment":
            return {}, []
        index, found, missing = self._citation_index(), {}, []
        named = self._named(item)
        cited = citations_in(item["text"])
        for words in self._annotated(item):
            cited += citations_in(words)
        for words, key in dict((k, (w, k)) for w, k in cited).values():
            target = index.get(key)
            if target is None:
                missing.append(words)
            elif target != item["document_id"]:
                found[words] = target
        for words, target in named.items():
            if target not in found.values():
                found[words] = target
        return found, sorted(set(missing))
