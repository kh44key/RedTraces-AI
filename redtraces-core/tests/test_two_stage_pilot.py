"""Smoke checks for the saved CPU pilot; not a performance evaluation."""

from pathlib import Path

import joblib
from scipy.sparse import hstack


MODEL_DIR = Path(__file__).resolve().parents[1] / "ml/outputs/two_stage_pilot"


def test_saved_pilots_infer_without_training_data():
    texts = [
        "A vendor published a defensive awareness guide about credential leaks.",
        "Forum post claims a stolen organization database is for sale.",
    ]
    stage1 = joblib.load(MODEL_DIR / "stage1_english_pilot.joblib")
    x1 = hstack([stage1["word"].transform(texts), stage1["char"].transform(texts)], format="csr")
    margins = stage1["model"].decision_function(x1)
    assert len(margins) == len(texts)
    assert isinstance(stage1["threshold"], float)

    stage2 = joblib.load(MODEL_DIR / "stage2_synthetic_pilot.joblib")
    x2 = hstack([stage2["word"].transform(texts), stage2["char"].transform(texts)], format="csr")
    categories = stage2["model"].predict(x2)
    assert len(categories) == len(texts)
    assert set(categories).issubset(set(stage2["labels"]))
    assert stage2["training_provenance"] == "synthetic_silver_only"
