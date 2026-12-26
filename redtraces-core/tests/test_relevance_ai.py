"""Tests for the optional relevance pilot and its fail-open behavior."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from common import relevance_ai


class _Vectorizer:
    def transform(self, _texts: list[str]) -> list[str]:
        return ["features"]


class _Classifier:
    def decision_function(self, _features: object) -> list[float]:
        return [0.4]


class RelevancePilotTest(unittest.TestCase):
    def test_standalone_threshold_is_from_validation_and_uses_logit_margin(self):
        from common.social_checkpoint import report_for
        import json
        import math
        from pathlib import Path
        report = {"domain": "test", "epoch": 1, "validation": [{"threshold": .47}],
                  "standalone_test": {"threshold": .47,"confusion": [[1103,229],[167,1051]],
                                      "accuracy": 2154/2550, "recall": 1051/1218}}
        with patch.object(Path, "read_text", return_value=json.dumps(report)):
            self.assertAlmostEqual(report_for(Path("."))["threshold"], math.log(.47/.53))
        report["standalone_test"]["threshold"] = .25
        with patch.object(Path, "read_text", return_value=json.dumps(report)):
            with self.assertRaises(ValueError):
                report_for(Path("."))

    def test_names_served_checkpoint_and_falls_back_on_load_failure(self):
        checkpoint = {"name": "SecureBERT · Social v3", "pipeline": _Classifier(), "report": {
            "domain": "test", "threshold": .2, "rows": {"test": 10},
            "test": {"accuracy": .8, "recall": .9}}}
        self.addCleanup(relevance_ai._social.cache_clear)
        relevance_ai._social.cache_clear()
        with patch("common.social_checkpoint.load_checkpoint", return_value=checkpoint), patch.object(
                relevance_ai, "model_status", return_value={"enabled": True}):
            result = relevance_ai.classify_social("A sufficiently long English message.", "en")
            self.assertEqual(result["model"], checkpoint["name"])
            self.assertEqual(result["label"], "relevant")
        relevance_ai._social.cache_clear()
        with patch("common.social_checkpoint.load_checkpoint", side_effect=ValueError), patch.object(
                relevance_ai.joblib, "load", return_value=checkpoint):
            self.assertIs(relevance_ai._social(), checkpoint)

    def test_social_not_available_never_falls_back_to_report(self):
        with patch.object(relevance_ai, "_social", return_value=None):
            result = relevance_ai.classify_social("A sufficiently long social media post", "en")
        self.assertEqual(result["label"], "unavailable")

    def test_social_uses_saved_threshold_and_abstains(self):
        artifact = {"pipeline": _Classifier(), "report": {
            "domain": "test", "threshold": .45, "rows": {"test": 10},
            "test": {"accuracy": .8, "recall": .9}}}
        with patch.object(relevance_ai, "_social", return_value=artifact), patch.object(
                relevance_ai, "model_status", return_value={"enabled": True}):
            for text, language in [("short", "en"), ("A sufficiently long input", "fr")]:
                self.assertEqual(relevance_ai.classify_social(text, language)["label"], "not_evaluated")
            result = relevance_ai.classify_social("A sufficiently long social media post", "en")
            self.assertEqual(result["label"], "low_relevance")
            self.assertEqual(result["margin"], .4)
            self.assertFalse(result["auto_filter"])

    def test_social_masks_identifiers(self):
        from ml.social_dataset import normalize
        text = "Alert @author USER@example.org https://example.org/path?private=test"
        self.assertEqual(normalize(text), "alert USER EMAIL URL")

    def test_missing_model_fails_open(self) -> None:
        with patch.dict(os.environ, {"CTI_RELEVANCE_MODEL_PATH": "missing-model.joblib"}):
            relevance_ai._load.cache_clear()
            result = relevance_ai.classify_relevance("A sufficiently long English threat report.")
        self.assertEqual(result["label"], "unavailable")

    def test_non_english_text_is_not_scored(self) -> None:
        with patch.object(relevance_ai, "model_status", return_value={"enabled": True, "available": True, "model": "pilot"}):
            result = relevance_ai.classify_relevance("Это достаточно длинный текст", "ru")
        self.assertEqual(result["label"], "not_evaluated")

    def test_loaded_model_returns_margin_not_probability(self) -> None:
        artifact = {
            "word_vectorizer": _Vectorizer(),
            "char_vectorizer": _Vectorizer(),
            "model": _Classifier(),
            "threshold": 0.1,
        }
        with patch.object(relevance_ai, "model_status", return_value={"enabled": True, "available": True, "model": "pilot"}), patch.object(relevance_ai, "_model_path", return_value=relevance_ai.DEFAULT_MODEL), patch.object(relevance_ai, "_load", return_value=artifact), patch.object(relevance_ai, "hstack", return_value=["features"]):
            result = relevance_ai.classify_relevance("A sufficiently long English threat report.")
        self.assertEqual(result["label"], "relevant")
        self.assertEqual(result["margin"], 0.4)
        self.assertNotIn("probability", result)


if __name__ == "__main__":
    unittest.main()
