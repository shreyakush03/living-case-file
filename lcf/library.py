"""Read-only access to the 230 judgments, both search indexes and eight units.

Each result names its source version. Offsets from one version must never be
used with another, so quotes are always checked against the version they cite.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from functools import cached_property
from pathlib import Path

UNITS = ("metadata", "document_type", "ner", "citations", "rhetorical_roles",
         "extractive_summaries", "abstractive_summaries", "conclusions")
PROFILES = ("plain", "metadata")


class LibraryError(ValueError):
    pass


def read_jsonl(path: Path):
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


class Library:
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self._units: dict[str, dict] = {}
        self._profiles: dict[str, dict] = {}
        self._encoder = None

    @cached_property
    def judgments(self) -> dict[str, dict]:
        return {r["document_id"]: r for r in read_jsonl(self.root / "documents/judgments.jsonl")}

    def judgment(self, document_id: str) -> dict:
        if document_id not in self.judgments:
            raise LibraryError(f"No judgment with ID {document_id}")
        return self.judgments[document_id]

    def unit(self, unit_id: str, document_id: str) -> dict:
        """One saved output. Each unit loads on its own, so one failing hides no other."""
        if unit_id not in UNITS:
            raise LibraryError(f"Unknown unit {unit_id}. Choose from {', '.join(UNITS)}")
        if unit_id not in self._units:
            path = self.root / f"annotations/{unit_id}.jsonl"
            if not path.exists():
                raise LibraryError(f"Unit {unit_id} is unavailable")
            self._units[unit_id] = {r["document_id"]: r for r in read_jsonl(path)}
        record = self._units[unit_id].get(document_id)
        if record is None:
            raise LibraryError(f"Unit {unit_id} has no record for {document_id}")
        return {"unit_id": unit_id, **record}

    def describe(self, document_id: str) -> dict:
        """Court and document type from the saved annotations, when they have them."""
        found = {}
        for unit_id, field, name in (("metadata", "court", "court"),
                                     ("document_type", "label", "document_type")):
            try:
                value = self.unit(unit_id, document_id)["data"].get(field)
            except LibraryError:
                continue  # search still works without annotations
            if isinstance(value, dict):
                value = value.get("text")
            if value:
                found[name] = value
        return found

    # --- search -----------------------------------------------------------
    def _profile(self, name: str) -> dict:
        if name not in PROFILES:
            raise LibraryError(f"Unknown search profile {name}")
        if name not in self._profiles:
            chunks = list(read_jsonl(self.root / f"rag/{name}/chunks.jsonl"))
            index = sqlite3.connect(":memory:", check_same_thread=False)
            index.execute("CREATE VIRTUAL TABLE chunks USING fts5(body, tokenize='porter')")
            index.executemany("INSERT INTO chunks(rowid,body) VALUES(?,?)",
                              ((c["row_index"], c["embedding_text"]) for c in chunks))
            self._profiles[name] = {"chunks": chunks, "index": index}
        return self._profiles[name]

    def _vectors(self, name: str):
        import numpy as np

        profile = self._profile(name)
        if "vectors" not in profile:
            vectors = np.load(self.root / f"rag/{name}/embeddings.npy", allow_pickle=False)
            profile["vectors"] = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
        return profile["vectors"]

    def encode(self, query: str):
        """Turn a question into a vector with the model that built the index."""
        if self._encoder is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as error:
                raise LibraryError(
                    "Meaning-based search needs: pip install sentence-transformers") from error
            settings = json.loads((self.root / "rag/encoder.json").read_text(encoding="utf-8"))
            self._encoder = SentenceTransformer(
                settings["model_id"], device="cpu",
                revision=settings["compatible_query_encoder_revision"])
        return self._encoder.encode(query, normalize_embeddings=True, convert_to_numpy=True)

    def search_vector(self, vector, profile: str = "plain", limit: int = 5) -> list[dict]:
        import numpy as np

        scores = self._vectors(profile) @ (vector / np.linalg.norm(vector))
        return self._top(profile, ((int(i), float(scores[i])) for i in np.argsort(-scores)), limit)

    def search_words(self, query: str, profile: str = "plain", limit: int = 5) -> list[dict]:
        """Keyword search (BM25). Needs no model download."""
        words = re.findall(r"\w+", query)
        if not words:
            raise LibraryError("The search query is empty")
        match = " OR ".join(f'"{w}"' for w in words)
        rows = self._profile(profile)["index"].execute(
            "SELECT rowid, bm25(chunks) FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks)",
            (match,))
        return self._top(profile, ((row, -score) for row, score in rows), limit)

    def search(self, query: str, profile: str = "plain", method: str = "words",
               limit: int = 5) -> list[dict]:
        if method == "meaning":
            return self.search_vector(self.encode(query), profile, limit)
        return self.search_words(query, profile, limit)

    def _top(self, profile: str, ranked, limit: int) -> list[dict]:
        """Best passage from each judgment, so one long case cannot fill the list."""
        chunks = self._profile(profile)["chunks"]
        hits, seen = [], set()
        for row, score in ranked:
            chunk = chunks[row]
            if chunk["document_id"] in seen:
                continue
            seen.add(chunk["document_id"])
            judgment = self.judgment(chunk["document_id"])
            hits.append({
                "document_id": chunk["document_id"], "title": judgment["title"],
                "decision_date": judgment["decision_date"],
                "source_version": chunk["source_version"], "start": chunk["source_start"],
                "end": chunk["source_end"], "score": round(score, 4), "text": chunk["text"]})
            if len(hits) == limit:
                break
        return hits

    # --- evidence -----------------------------------------------------------
    def check_quote(self, document_id: str, start: int, end: int, text: str) -> bool:
        """True only if the clean judgment text has exactly these words there."""
        return self.judgment(document_id)["text"][start:end] == text

    def check_hash(self, document_id: str) -> bool:
        judgment = self.judgment(document_id)
        return hashlib.sha256(judgment["text"].encode()).hexdigest() == judgment["text_sha256"]
