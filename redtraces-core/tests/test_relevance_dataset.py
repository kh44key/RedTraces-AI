"""Tests for the strict CTI relevance dataset preparation step."""

from __future__ import annotations

import unittest

from ml.prepare_relevance_dataset import normalize_text, prepare


def row(
    text: str,
    label: int,
    split: str,
    uid: str,
    source: str = "fixture",
) -> dict[str, str]:
    return {
        "text": text,
        "label": str(label),
        "split": split,
        "source_group": source,
        "doc_id": f"{split}-doc",
        "uid": uid,
    }


class RelevanceDatasetTests(unittest.TestCase):
    def test_normalization_is_case_and_punctuation_insensitive(self) -> None:
        self.assertEqual(normalize_text("CVE-2026-1234!"), "cve 2026 1234")

    def test_prepare_protects_evaluation_and_removes_bad_training_rows(self) -> None:
        rows = [
            row("Kept CTI sentence", 1, "train", "train-keep"),
            row("Duplicate train", 0, "train", "train-dup-1"),
            row("duplicate TRAIN!", 0, "train", "train-dup-2"),
            row("Conflicting label", 0, "train", "train-conflict-0"),
            row("Conflicting label", 1, "train", "train-conflict-1"),
            row("Frozen test sentence", 1, "train", "train-leak"),
            row("Frozen test sentence", 1, "test", "test-1"),
            row("Validation sentence", 0, "validation", "validation-1"),
        ]

        clean, removed, audit = prepare(rows)

        self.assertEqual([item["uid"] for item in clean if item["split"] == "test"], ["test-1"])
        self.assertEqual(
            [item["uid"] for item in clean if item["split"] == "validation"],
            ["validation-1"],
        )
        self.assertEqual(audit["normalized_train_evaluation_overlap"], 0)
        self.assertEqual(
            audit["removed_training_rows"],
            {
                "conflicting_train_labels": 2,
                "cross_split_duplicate": 1,
                "duplicate_train_text": 1,
            },
        )
        self.assertEqual(len(removed), 4)


if __name__ == "__main__":
    unittest.main()
