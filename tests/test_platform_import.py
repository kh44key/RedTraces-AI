import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from import_platform_pairs import masked, pair
from score_saved_news import MODEL, summary, verdict


class PairTests(unittest.TestCase):
    def setUp(self):
        self.raw = {
            "id": "1",
            "timestamp": "date",
            "platform": "telegram",
            "source_name": "test",
            "ioc_type": "ip",
            "ioc_value": "192.0.2.1",
            "synthetic": "True",
            "message": "Security information 192[.]0[.]2[.]1",
        }
        self.clean = dict(
            self.raw, synthetic="TRUE", message="New watchlist entry: 192[.]0[.]2[.]1"
        )

    def test_pair_and_redaction(self):
        self.assertEqual(pair(self.raw, self.clean), [0, 1, 1])
        self.assertEqual(masked(self.clean["message"]), "New watchlist entry: <obs>")
        self.assertEqual(masked("test hxxps://example[.]org/abc"), "test <obs>")

    def test_conflicts_and_synthetic_boundary(self):
        for key, value in (
            ("id", "changed"),
            ("synthetic", "false"),
            ("platform", "x"),
            ("message", "unknown"),
            ("ioc_value", "mismatch"),
        ):
            with self.assertRaises(ValueError):
                pair(self.raw, dict(self.clean, **{key: value}))

    def test_unconfirmed_is_flagged(self):
        self.assertEqual(
            pair(dict(self.raw, message="No IP included"), self.clean)[-1], 0
        )

    def test_score_rejects_bad_predictions(self):
        response = {
            "model": MODEL,
            "label": "relevant",
            "margin": 0.0,
            "available": True,
            "threshold": 0.53,
        }
        self.assertEqual(verdict(response), "relevant")
        for k, v in (
            ("margin", float("nan")),
            ("model", "other"),
            ("margin", -1.0),
            ("threshold", 0.1),
        ):
            with self.assertRaises(ValueError):
                verdict(dict(response, **{k: v}))

    def test_counts_do_not_double_score_repeated_text(self):
        data = summary(
            [
                ("Security", "key"),
                ("Security", "key"),
                ("Defence", None),
                ("Privacy", "later"),
            ],
            {"key": "low_relevance"},
        )
        self.assertEqual(data["total"], sum(data["counts"].values()))
        self.assertEqual(
            data["counts"], {"low_relevance": 2, "unscored": 1, "pending": 1}
        )
        self.assertNotIn("key", str(data["topics"]))
