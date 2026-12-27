"""Test semantic exceptions and robustness to normalization. All routing uses predictions only."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from ml.benchmark_social import parts
from social_v11 import evaluate
from social_v13 import digest, read, semantic


def candidates(x, primary, q, de, unrelated):
    # x[:,4:] contains the alternate normalization scores and guarded neighbor retrieval.
    bert, svm, near, _, clean_svm, clean_near, _, protected = x.T
    alternate = (11 * bert + 4 * clean_svm + 4 * clean_near) / 19
    lexical = (svm + clean_svm) / 2
    retrieval = np.median(np.array([near, clean_near, protected]), axis=0)
    mask_unstable = (np.abs(clean_near - near) > 0.25) | (
        np.abs(clean_svm - svm) > 0.15
    )
    threshold = 0.5157895747863044
    prior = primary >= threshold
    concurrent = (bert >= 0.5) == (lexical >= 0.5)
    opposite = (retrieval >= 0.5) != (bert >= 0.5)
    q_positive = q > 0
    supported = (q == de) & (q != 0)
    dispute = concurrent & opposite & ((bert >= 0.5) == q_positive) & (q != 0)
    fallback = ((11 * bert + 4 * lexical) / 15) >= threshold
    veto = unrelated & (de <= 0)
    promote = (de > 0) & q_positive & (bert >= 0.5) & (lexical >= 0.5)
    return {
        "Normalization stability": np.where(
            mask_unstable & supported & ((alternate >= threshold) == q_positive),
            q_positive,
            prior,
        ),
        "Retrieval disagreement": np.where(dispute, fallback, prior),
        "Unrelated meaning": prior & ~veto,
        "Specificity guard": (prior | promote) & ~veto,
        "Robust consensus": np.where(dispute & supported, q_positive, prior) & ~veto,
    }


def run(data, folder):
    out = folder / "stability"
    out.mkdir(exist_ok=False)
    cfg = read(data / "validation-v6/frozen.json")
    path = data / "pilot-v5/validation.npz"
    assert digest(path.read_bytes()) == cfg["feature_sha256"]
    x = np.load(path, allow_pickle=False)["x"]
    c = cfg["candidate"]
    prob = x[:, :4] @ c["weights"]
    band = abs(prob - c["threshold"]) <= 0.2
    prior = prob >= c["threshold"]
    _, va, _ = parts(Path("outputs/social-v2/social_v2.jsonl.gz"))
    texts = [r["text"] for r, include in zip(va, band) if include]
    assert len(texts) == 533 and len(va) == 2215
    directory = data / "social-v9/run"
    q, de = semantic(directory, texts)
    unrelated = np.array(read(directory / "qwen_private.json")["votes"]) == "I"
    predictions = {}
    for name, adjustment in candidates(x[band], prob[band], q, de, unrelated).items():
        pred = prior.copy()
        pred[band] = adjustment
        predictions[name] = pred
    np.savez_compressed(out / "predictions.npz", **predictions)
    truth = data / "validation-v6/helper/validation.csv"
    assert digest(truth.read_bytes()) == cfg["reference_sha256"]
    with truth.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    y = np.array([int(r["label"]) for r in rows])
    assert np.array_equal(y, [r["label"] for r in va]) and (prior == y).sum() == 1924
    business = np.array([bool(int(r["business"])) for r in rows])
    results = []
    for name, pred in predictions.items():
        item = evaluate(name, y, pred, band, prior == y, business)
        item.update(origin="v13")
        results.append(item)
        print(
            name,
            item["correct"],
            item["tp"],
            item["fp"],
            item["fn"],
            item["fixed"],
            item["broken"],
        )
    (out / "result.json").write_text(json.dumps({"results": results}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    run(args.data, args.folder)
