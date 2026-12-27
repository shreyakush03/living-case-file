"""The search comparison: which sentences it uses and how it counts. Invented text only."""
import random
import unittest

from evals.search_compare import interval, pick_sentence, rank_of, without_names


class SearchCompare(unittest.TestCase):
    def test_sentences_with_figures_or_too_short_are_not_used(self):
        good = "The tenant had paid the rent on time and the landlord accepted it without protest."
        text = f"Too short. The appeal was filed in 1999 by the tenant against the order of the court. {good}"
        self.assertEqual(pick_sentence(text, random.Random(1)), good)
        self.assertIsNone(pick_sentence("Too short.", random.Random(1)))

    def test_names_are_removed(self):
        self.assertEqual(without_names("The tenant met Ravi Rao in court."), "The tenant met in court.")

    def test_rank(self):
        hits = [{"document_id": "a"}, {"document_id": "b"}]
        self.assertEqual([rank_of(d, hits) for d in "abc"], [1, 2, 0])

    def test_interval_of_a_constant_difference(self):
        self.assertEqual(interval([1, 1, 1], random.Random(1)), (1, 1))


if __name__ == "__main__":
    unittest.main()
