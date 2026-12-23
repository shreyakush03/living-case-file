"""Search saved work by meaning, with LanceDB and FastEmbed.

The index is a copy that can be rebuilt. It holds an ID and a vector for each passage,
never the text, and SQLite decides what exists and who may read it. IDs are made from the
text, so changed or deleted text loses its entry at the next search.
FastEmbed runs on this computer; only its model file is downloaded, once.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import threading
import warnings
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

MODEL = "BAAI/bge-small-en-v1.5"
_lock = threading.Lock()
_model = None


def _embedder():
    """The local model, or None when it is switched off or cannot be loaded."""
    global _model
    if os.environ.get("LCF_SEARCH") == "keywords":
        return None
    with _lock:
        if _model is None:
            try:
                from fastembed import TextEmbedding
                _model = TextEmbedding(MODEL)
            except Exception as error:  # not installed, or no internet for the first download
                print(f"Meaning search is off, using keywords: {error}", file=sys.stderr)
                _model = False
        return _model or None


def passage_id(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower())}


def closest(folder: Path, query: str, readable: list[str], everything: list[str],
            limit: int) -> tuple[list[str], str]:
    """The readable passages nearest to the query, and how they were found.

    everything is all saved text, readable or not: it only decides which entries to drop.
    """
    if not readable:
        return [], "nothing saved"
    model = _embedder()
    if model is None:
        wanted = words(query)
        ranked = sorted(readable, key=lambda t: -len(wanted & words(t)))
        return [t for t in ranked[:limit] if wanted & words(t)], "keywords"

    import lancedb
    import pyarrow as pa

    vector = [float(x) for x in next(iter(model.query_embed(query)))]
    saved = {passage_id(t): t for t in everything}
    allowed = {passage_id(t): t for t in readable}
    with _lock:
        table = lancedb.connect(str(folder)).create_table("passages", exist_ok=True, schema=pa.schema(
            [("id", pa.string()), ("vector", pa.list_(pa.float32(), len(vector)))]))
        known = {row["id"] for row in table.to_arrow().select(["id"]).to_pylist()}
        if gone := known - saved.keys():
            table.delete(f"id IN ({_quoted(gone)})")
            with warnings.catch_warnings():  # old versions would keep the deleted vectors
                warnings.simplefilter("ignore")
                table.optimize(cleanup_older_than=timedelta(0), delete_unverified=True)
        if new := [i for i in {**saved, **allowed} if i not in known]:
            texts = [{**saved, **allowed}[i] for i in new]
            table.add([{"id": i, "vector": [float(x) for x in v]}
                       for i, v in zip(new, model.embed(texts))])
        rows = (table.search(vector).metric("cosine")
                .where(f"id IN ({_quoted(allowed)})", prefilter=True).limit(limit).to_list())
    return [allowed[row["id"]] for row in rows], "meaning"


def _quoted(ids) -> str:
    return ", ".join(f"'{i}'" for i in ids)  # our own hashes, so nothing to escape
