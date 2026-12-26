from unittest.mock import patch, Mock
from unittest import TestCase

from common import relevance_ai as ai
from common.false_flag import compare_claim_to_profiles


class ReplayTests(TestCase):
    def test_bad_prediction_uses_fallback_own_threshold(self):
        def artifact(threshold, value):
            pipe = Mock()
            pipe.decision_function.return_value = [value]
            return dict(pipeline=pipe, report=dict(domain="test", threshold=threshold,
                        rows={"test": 2}, test=dict(accuracy=.5, recall=.5)))
        bad = dict(artifact(.4, float("nan")), name="SecureBERT · Social v3")
        good = artifact(-.1, 0.)
        with patch.object(ai, "_social", return_value=bad), patch.object(ai, "_fallback", return_value=good), \
                patch.object(ai, "model_status", return_value={"enabled": True}):
            result = ai.classify_social("English model smoke test", "en")
        self.assertTrue(result["fallback"])
        self.assertEqual(result["model"], "Social v2 · LinearSVC")
        self.assertEqual(result["label"], "relevant")
        self.assertEqual(result["threshold"], -.1)

    def test_unmapped_ids_cannot_unlock_ranking(self):
        groups = [dict(attack_id="G0001", name="A", techniques=["T1059"], source_url="https://a.invalid")]
        result = compare_claim_to_profiles(None, ["T1059", "T9998", "T9999"], groups)
        self.assertEqual(result["ranked_profiles"], [])
        self.assertEqual(result["unmapped_techniques"], ["T9998", "T9999"])

    def test_ties_are_disclosed(self):
        ids = ["T1059", "T1566", "T1071"]
        groups = [dict(attack_id=g, name=g, techniques=ids, source_url="https://a.invalid")
                  for g in ["G0001", "G0002"]]
        self.assertEqual(compare_claim_to_profiles(None, ids, groups)["tied_leaders"], ["G0001", "G0002"])
