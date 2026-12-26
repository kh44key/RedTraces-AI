import unittest
from ml.field_holdout import validate
from common.triage import observable_set


class FieldTests(unittest.TestCase):
    def test_bad_metadata_does_not_break_evidence(self):
        for entry in ([], {"domains":None}, {"ipv4":42}, {"domains":"bad.invalid"}):
            self.assertEqual(observable_set({"iocs":entry},"CVE-2025-12345"), ["CVE-2025-12345"])

    def test_only_independent_human_labels_are_eligible(self):
        record = dict(id="id",content_hash="hash",label_origin="human",split="test",incident="new",
                      day="2026-01-02",reviewer_a="a",reviewer_b="b",label_a="1",label_b="0",
                      adjudicated_label="1",adjudicator="c",source_hash="source")
        def check(rows):
            validate(rows,"2026-01-01",{"training"},{"overlap"})
        check([record])
        for changes in (dict(label_origin="weak"), dict(label_origin="automatic"), dict(label_origin="synthetic"),
                        dict(day="2025-12-31"), dict(reviewer_b="A"), dict(adjudicator="b"),
                        dict(source_hash="training"),dict(incident=" OverLap "),dict(split="train")):
            with self.subTest(tuple(changes)), self.assertRaises(ValueError):
                check([dict(record,**changes)])
        with self.assertRaises(ValueError):
            check([record,record])


    def test_field_score_includes_abstentions(self):
        from ml.score_field import evaluate
        row = dict(id="x", content_hash="h", label_origin="human", split="test", incident="incident",
                   day="2026-01-02", reviewer_a="a", reviewer_b="b", label_a="1", label_b="1",
                   adjudicated_label="1", adjudicator="", source_hash="s", language="en", platform="test")
        rows = [row, dict(row, id="y", content_hash="j", language="ru")]
        history = dict(cutoff="2026-01-01", source_hashes=["train"], incidents=["old"])
        predictions = [dict(id="y", prediction="not_evaluated"), dict(id="x", prediction="0")]
        result = evaluate(rows, rows, predictions, history)
        self.assertEqual(result["overall"]["coverage"], .5)
        self.assertEqual(result["by_platform"]["test"]["fnr"], 1.)
        self.assertIsNone(result["by_language"]["ru"]["accuracy"])
        for bad in (predictions[:1], predictions*2, [predictions[0], dict(id="x", prediction="")]):
            with self.assertRaises(ValueError):
                evaluate(rows, rows, bad, history)
        with self.assertRaises(ValueError):
            evaluate(rows, [dict(row, day="2027-01-01"), rows[1]], predictions, history)
        with self.assertRaises(ValueError):
            evaluate(rows, rows, predictions, dict(history, incidents=["  INCIDENT "]))
