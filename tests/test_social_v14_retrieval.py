"""Small in-memory fixtures for the local text-only second pass."""

import sqlite3
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT / "scripts"), str(ROOT / "redtraces-core")])
from social_v14_retrieval import (
    canon,
    char_features,
    markers,
    predict,
    retrieve,
    ro,
    screen,
)


class RetrievalChecks(unittest.TestCase):
    def test_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "fixture.db"
            sqlite3.connect(db).close()
            with ro(db) as conn, self.assertRaises(sqlite3.OperationalError):
                conn.execute("create table example(n integer)")

    def test_protection_and_duplicate_filter(self):
        protected = "Vendor disclosed a serious vulnerability CVE-2020-12345 in network products."
        duplicate = "This traffic needs analyst attention urgently"
        near = "Vendor disclosed a serious vulnerability in network products."
        raw = [
            (protected, 1, -1),
            ("Different content but CVE-2020-12345 and a patch", 1, -1),
            (duplicate, 1, -1),
            (duplicate.upper(), 1, -1),
            ("Short", 1, -1),
            (near, 1, -1),
        ]
        vec = char_features()
        bank = vec.transform([canon(protected), canon(near)]).T.tocsr()
        audit = Counter()
        result = screen(raw, set(markers(protected)), bank, vec, audit, "fixture")
        self.assertEqual(len(result), 1)
        self.assertEqual(audit["fixture_near"], 1)
        self.assertEqual(audit["fixture_duplicate"], 1)
        self.assertEqual(audit["fixture_protected"], 2)

    def test_synthetic_repetition_has_no_extra_weight(self):
        bank = [
            ("ticket referral summer program", -1, 0),
            ("issue warning action", 1, 1),
        ]
        query = ["ticket referral summer program"]
        np.testing.assert_allclose(
            retrieve(bank, query, True), retrieve(bank + [bank[0]] * 30, query, True)
        )

    def test_no_neighbors_keeps_full_baseline(self):
        m = np.array([-0.7, 0.0, 0.13, -0.02, 0.9])
        v = np.zeros(3)
        for output in predict(m, v, v, v, v).values():
            np.testing.assert_array_equal(output, m >= 0)

    def test_immutable_outside_band(self):
        m = np.array([-0.25, 0.05, -0.03, 0.4])
        v = np.array([-1, 1])
        outputs = predict(m, v, v, v, v)
        self.assertTrue(any(not out[1] and out[2] for out in outputs.values()))
        for out in outputs.values():
            self.assertEqual(len(out), len(m))
            self.assertFalse(out[0])
            self.assertTrue(out[-1])

    def test_nonfinite_scores_rejected(self):
        with self.assertRaises(ValueError):
            predict(
                np.array([0.03]),
                np.array([np.nan]),
                np.zeros(1),
                np.zeros(1),
                np.zeros(1),
            )


if __name__ == "__main__":
    unittest.main()
