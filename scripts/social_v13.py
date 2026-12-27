"""Experimental text-only specialists and fixed second-pass policies. No test scoring."""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from pathlib import Path

import joblib
import numpy as np
from import_platform_pairs import masked
from ml.stack_v7.cohort import canon, inputs, markers
from ml.stack_v7.fit import aligned
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion
from sklearn.svm import LinearSVC
from social_v11 import evaluate

SEED = 173
EVENT = re.compile(
    r"\b(?:data breach|phishing (?:attack|email|campaign|scam)|ransomware attack|security flaw|zero.day|cve[- ]?\d{4}|(?:has|have|been|was|were|got|just) (?:hacked|breached|attacked|stolen|infected|compromised)|malicious (?:code|app|software)|hackers? (?:steal|attack|leak)|accounts? (?:compromised|hacked)|exploited in the wild)\b",
    re.IGNORECASE,
)
GENERAL = re.compile(
    r"\b(?:webinar|tickets|register now|book (?:a|your) demo|stock market|trading|shares|analyst ratings?|dividend|hiring|jobs?|recruiting|training course|keynote|free trial|sponsoring|booth|market research|conference|quarterly results)\b",
    re.IGNORECASE,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def semantic(directory, texts):
    expected = digest(json.dumps(texts, ensure_ascii=False).encode())
    votes = []
    for name in ("qwen", "deberta"):
        obj = read(directory / (name + "_private.json"))
        if obj["recipe"]["input_sha256"] != expected or len(obj["votes"]) != len(texts):
            raise ValueError("Mismatch in cached inference or text order")
        votes.append(
            np.array([{"T": 1, "I": -1, "G": -1, "U": 0}[v] for v in obj["votes"]])
        )
    return votes


def synthetic_texts(path, protected):
    """Use the imported data only for vocabulary/IDF. Deduplicate after masking and remove protected families."""
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "select original,cleaned from pairs where verified=1"
        ).fetchall()
    seen = {}
    for row in rows:
        for cell in row:
            text = masked(json.loads(cell)["message"]).replace("<obs>", " observable ")
            key = canon(text)
            if key and key not in seen and protected.isdisjoint(markers(text)):
                seen[key] = text
    return list(seen.values())


def fit(texts, labels, extra, probes, out):
    features = FeatureUnion(
        [
            (
                "word",
                TfidfVectorizer(
                    ngram_range=(1, 3), sublinear_tf=True, min_df=2, dtype=np.float32
                ),
            ),
            (
                "char",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    min_df=3,
                    max_features=80000,
                    sublinear_tf=True,
                    dtype=np.float32,
                ),
            ),
        ]
    )
    features.fit(texts + extra)
    x, z = features.transform(texts), features.transform(probes)
    # Regularized log count ratios from the approved training labels only.
    pos = np.asarray(x[labels == 1].sum(axis=0)).ravel() + 0.5
    neg = np.asarray(x[labels == 0].sum(axis=0)).ravel() + 0.5
    ratio = np.log((pos / pos.sum()) / (neg / neg.sum()))
    model = LinearSVC(
        dual=True, C=0.35, class_weight="balanced", random_state=SEED, max_iter=5000
    )
    model.fit(x.multiply(ratio), labels)
    svm = np.tanh(model.decision_function(z.multiply(ratio)))
    logit = LogisticRegression(
        C=3, class_weight="balanced", max_iter=300, random_state=SEED
    )
    logit.fit(x, labels)
    linear = np.tanh(logit.decision_function(z) / 2)
    joblib.dump((features, model, ratio, logit), out, compress=2)
    return (svm + linear) / 2


def run(data, folder):
    out = folder / "experiment"
    out.mkdir(exist_ok=False)
    paths = (
        Path("outputs/social-v2"),
        data / "pilot-v5",
        data / "validation-v6",
        data / "stack-v7",
    )
    tr, va, folds, held = aligned(*paths)
    assert not {r["group_id"] for r in folds} & {r["group_id"] for r in held}
    cfg = read(paths[2] / "frozen.json")
    path = paths[1] / "validation.npz"
    assert digest(path.read_bytes()) == cfg["feature_sha256"]
    x = np.load(path, allow_pickle=False)["x"]
    base = x[:, :4] @ cfg["candidate"]["weights"] - cfg["candidate"]["threshold"]
    reference = base >= 0
    band = np.abs(base) <= 0.2
    assert (len(tr), len(va), band.sum()) == (4438, 2215, 533)
    texts = [r["text"] for r in tr]
    ty = np.array([r["label"] for r in tr])
    probe = [r["text"] for r, selected in zip(va, band) if selected]
    q, nli = semantic(data / "social-v9/run", probe)
    _, _, excluded, _ = inputs(*paths)
    protected = {
        tag for text in excluded + [v["text"] for v in va] for tag in markers(text)
    }
    extra = synthetic_texts(folder / "synthetic.sqlite3", protected)
    print(
        "Approved / unlabeled vocabulary / validation",
        len(tr),
        len(extra),
        len(va),
        flush=True,
    )
    policies = {}
    for name, unlabeled in [("Supervised", []), ("Paired vocabulary", extra)]:
        specialist = fit(texts, ty, unlabeled, probe, out / (name + ".joblib"))
        policies[name] = 0.075 * specialist
        policies[name + " agreement"] = np.where(
            (q == nli) & (specialist * q > 0), 0.09 * q + 0.04 * specialist, 0.0
        )
    context = np.array(
        [1 if EVENT.search(t) else -1 if GENERAL.search(t) else 0 for t in probe]
    )
    policies["Context"] = 0.14 * context
    policies["Independent votes"] = 0.035 * q + 0.025 * nli + 0.08 * context
    policies["Context agreement"] = np.where(
        (q == context) | (nli == context), 0.16 * context, 0.0
    )
    policies["Conservative fusion"] = np.where(q == nli, 0.025 * q, 0.0) + 0.1 * context
    predictions = {"Frozen v6": reference}
    for name, shift in policies.items():
        assert shift.shape == (533,) and np.isfinite(shift).all()
        p = reference.copy()
        p[band] = base[band] + shift >= 0
        predictions[name] = p
    np.savez_compressed(out / "predictions.npz", **predictions)
    truth = paths[2] / "helper/validation.csv"
    assert digest(truth.read_bytes()) == cfg["reference_sha256"]
    with truth.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    business = np.array([bool(int(r["business"])) for r in rows])
    y = np.array([int(r["label"]) for r in rows])
    ref = reference == y
    assert ref.sum() == 1924 and np.array_equal(y, [r["label"] for r in va])
    results = []
    for name, p in predictions.items():
        metrics = evaluate(name, y, p, band, ref, business)
        metrics["origin"] = "v13"
        results.append(metrics)
        print(
            name,
            metrics["correct"],
            metrics["tp"],
            metrics["fp"],
            metrics["fn"],
            metrics["fixed"],
            metrics["broken"],
        )
    report = {
        "results": results,
        "supervised": len(tr),
        "vocabulary_only": len(extra),
        "validation": len(va),
        "difficult": 533,
        "production_changed": False,
        "test_scored": False,
    }
    (out / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    run(args.data, args.folder)
