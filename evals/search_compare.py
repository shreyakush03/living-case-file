"""Compare word search with meaning search, on both supplied indexes.

    python -m evals.search_compare              the sentences as written
    python -m evals.search_compare --no-names   the same sentences without names

One sentence is taken from the supplied summary of each judgment, and a search passes if it
brings back that judgment. No model requests; needs sentence-transformers. Results go to
results/search_compare/.

Limits: the summaries were written by a model from these same judgments, so a sentence can share
words with its source, and the metadata index also holds generated text. A sentence can fit other
judgments too, which this counts as a miss. It measures finding a known judgment, not finding
every passage a legal question needs.
"""
from __future__ import annotations

import csv
import random
import re
import sys
import time

from lcf.config import DATA_ROOT, PROJECT_ROOT
from lcf.library import PROFILES, Library

SEED, LIMIT, SHORTEST, LONGEST, RESAMPLES = 7, 5, 10, 45, 2000


def pick_sentence(summary: str, rng: random.Random) -> str | None:
    """A sentence without figures, so dates and section numbers do not give the case away."""
    sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+", summary)]
    usable = [s for s in sentences
              if SHORTEST <= len(s.split()) <= LONGEST and not re.search(r"\d", s)]
    return rng.choice(usable) if usable else None


def without_names(sentence: str) -> str:
    """Drop words with a capital letter after the first one: people, places, Acts, courts."""
    first, *rest = sentence.split()
    return " ".join([first, *(w for w in rest if not re.search(r"[A-Z]", w))])


def rank_of(document_id: str, hits: list[dict]) -> int:
    """Place of the wanted judgment, counted from 1; 0 if it is not there."""
    return next((n for n, h in enumerate(hits, 1) if h["document_id"] == document_id), 0)


def interval(differences: list[int], rng: random.Random) -> tuple[float, float]:
    """95% bootstrap interval for the mean difference between two methods on the same questions."""
    means = sorted(sum(rng.choices(differences, k=len(differences))) / len(differences)
                   for _ in range(RESAMPLES))
    return means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]


def main() -> None:
    library, rng = Library(DATA_ROOT), random.Random(SEED)
    questions = [(d, pick_sentence(library.unit("abstractive_summaries", d)["data"]["text"], rng))
                 for d in sorted(library.judgments)]
    skipped = sum(q is None for _, q in questions)
    no_names = "--no-names" in sys.argv[1:]
    questions = [(d, without_names(q) if no_names else q) for d, q in questions if q]
    started = time.time()
    vectors = [library.encode(q) for _, q in questions]
    print(f"{len(questions)} questions, {skipped} judgments had no usable sentence, "
          f"encoded in {time.time() - started:.0f} s")
    ranks = {}
    for profile in PROFILES:
        ranks[profile, "words"] = [rank_of(d, library.search_words(q, profile, LIMIT))
                                   for d, q in questions]
        ranks[profile, "meaning"] = [rank_of(d, library.search_vector(v, profile, LIMIT))
                                     for (d, _), v in zip(questions, vectors)]
    out = PROJECT_ROOT / "results/search_compare" / ("no_names" if no_names else "as_written")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "questions.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["document_id", "question", *(f"{p}_{m}_rank" for p, m in ranks)])
        writer.writerows([d, q, *(r[i] for r in ranks.values())]
                         for i, (d, q) in enumerate(questions))
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["index", "method", "questions", "first", "in_top_5"])
        for (profile, method), found in ranks.items():
            row = [profile, method, len(found), sum(r == 1 for r in found), sum(r > 0 for r in found)]
            writer.writerow(row)
            print(*row)
    pairs = [((p, "meaning"), (p, "words")) for p in PROFILES]
    pairs += [(("metadata", m), ("plain", m)) for m in ("words", "meaning")]
    with (out / "differences.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["compared", "against", "measure", "difference", "low", "high"])
        for a, b in pairs:
            for measure, test in (("first", lambda r: r == 1), ("in_top_5", lambda r: r > 0)):
                gap = [test(x) - test(y) for x, y in zip(ranks[a], ranks[b])]
                row = [" ".join(a), " ".join(b), measure,
                       *(round(v, 3) for v in (sum(gap) / len(gap), *interval(gap, rng)))]
                writer.writerow(row)
                print(*row)


if __name__ == "__main__":
    main()
