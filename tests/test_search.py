"""The court search shows the passage it found, from invented judgments."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcf.investigation.evidence import Retriever, case_name_pattern
from lcf.investigation.nodes import only_an_id, shown
from lcf.library import Library

WARRANTY = ("The warranty on the turbine lapsed when the maintenance log stopped. "
            "A supplier who keeps silent for a year cannot then insist on the log.")
FILLER = " ".join(f"Recital number {n} concerns the delivery schedule." for n in range(60))
CLEAN = f"{FILLER}\n\n{WARRANTY}\n\nThe appeal is dismissed."
# The index was built from a copy with page headers and other spacing, so its
# positions point somewhere else in the clean text.
NOISY = "PAGE 1 REPORTABLE JUDGMENT\n\n" * 40 + WARRANTY.replace(" ", "  ")


def shelf(folder: Path, judgments: list, chunks: list) -> Library:
    (folder / "documents").mkdir(parents=True)
    (folder / "rag/plain").mkdir(parents=True)
    (folder / "documents/judgments.jsonl").write_text(
        "".join(json.dumps(j) + "\n" for j in judgments), encoding="utf-8")
    (folder / "rag/plain/chunks.jsonl").write_text(
        "".join(json.dumps({"row_index": n, "source_version": "noisy_v1", "embedding_text": c["text"],
                            **c}) + "\n" for n, c in enumerate(chunks)), encoding="utf-8")
    return Library(folder)


def judgment(document_id, title, text):
    return {"document_id": document_id, "title": title, "text": text, "citations": "",
            "decision_date": "2001-02-03", "source_version": "clean_v1"}


def chunk(document_id, text, start=0):
    return {"document_id": document_id, "text": text, "source_start": start,
            "source_end": start + len(text)}


class Search(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        noisy = WARRANTY.replace(" ", "  ")
        broken = noisy.replace("maintenance  log  stopped", "maintenance  1og  st0pped")
        self.library = shelf(Path(folder.name), [
            judgment("sc-0000000000000001", "Orchid Turbines vs Kestrel Energy", CLEAN),
            judgment("sc-0000000000000002", "Harbour Mills vs Delta Freight",
                     "Followed Orchid Turbines Ltd. v. Kestrel Energy on turbine warranty."),
        ], [
            chunk("sc-0000000000000001", noisy, NOISY.index(noisy)),
            chunk("sc-0000000000000001", broken, 5),
            chunk("sc-0000000000000001", FILLER[:300]),
            chunk("sc-0000000000000001", "Words about a turbine warranty that no clean text holds, "
                                         "at any length whatsoever, so they are dropped."),
            chunk("sc-0000000000000002", "Followed Orchid Turbines Ltd. v. Kestrel Energy on "
                                         "turbine warranty."),
        ])
        self.retriever = Retriever(self.library, None, None)

    def test_the_passage_returned_is_the_one_found(self):
        hit = next(h for h in self.library.search_words("turbine warranty lapsed maintenance")
                   if h["document_id"] == "sc-0000000000000001")
        self.assertEqual(" ".join(hit["text"].split()), WARRANTY)
        self.assertEqual(CLEAN[hit["start"]:hit["end"]], hit["text"])
        self.assertEqual(hit["source_version"], "clean_v1")
        self.assertEqual(hit["index_start"], NOISY.index("The  warranty"))

    def test_a_damaged_passage_is_placed_and_a_foreign_one_dropped(self):
        start, end = self.library.clean_span("plain", 1)
        self.assertEqual(CLEAN[start:end], WARRANTY)
        self.assertIsNone(self.library.clean_span("plain", 3))

    def test_two_passages_of_one_judgment_and_never_three(self):
        found = self.retriever.search("turbine warranty delivery schedule", limit=6,
                                      per_document=2)
        ids = [e["document_id"] for e in found]
        self.assertEqual(ids.count("sc-0000000000000001"), 2)
        one = self.retriever.search("turbine warranty delivery schedule", limit=6)
        self.assertEqual([e["document_id"] for e in one].count("sc-0000000000000001"), 1)

    def test_reading_deeper_uses_clean_positions(self):
        item = self.retriever.within("sc-0000000000000001", "supplier keeps silent", set())
        self.assertIn("cannot then insist", item["text"])
        self.assertEqual(CLEAN[item["start"]:item["end"]], item["text"])

    def test_a_query_that_is_only_an_id_is_recognised(self):
        known = self.library.judgments
        for query in ("sc-0000000000000001", "[sc-0000000000000001@clean_v1:0-40]",
                      "judgment sc-0000000000000001"):
            self.assertEqual(only_an_id(query, known), "sc-0000000000000001", query)
        self.assertIsNone(only_an_id("sc-0000000000000001 warranty", known))
        self.assertIsNone(only_an_id("sc-ffffffffffffffff", known))

    def test_a_case_named_by_its_parties_can_be_followed(self):
        item = self.retriever.judgment("sc-0000000000000002")
        links, _ = self.retriever.follow(item)
        self.assertEqual(set(links.values()), {"sc-0000000000000001"})
        self.assertIsNone(case_name_pattern("A v B"))

    def test_every_search_keeps_its_best_passage_when_there_is_no_room(self):
        evidence = {f"{query}{n}": {"evidence_id": f"{query}{n}", "found_by": query, "title": "",
                                    "document_id": "d", "source_kind": "judgment",
                                    "text": f"text {query}{n}"}
                    for query in ("first", "second", "third") for n in range(3)}
        text = shown(evidence, 3)
        for best in ("first0", "second0", "third0"):
            self.assertIn(f"text {best}", text)


if __name__ == "__main__":
    unittest.main()
