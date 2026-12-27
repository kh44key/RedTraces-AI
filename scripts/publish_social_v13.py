"""Verify each prediction vector and export only aggregate validation results for the UI."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from social_v11 import evaluate

ROOT = Path(__file__).resolve().parents[1]


def publish(root, run):
    source = root / "validation-v6"
    cfg = json.loads((source / "frozen.json").read_text())
    val = source / "helper/validation.csv"
    assert hashlib.sha256(val.read_bytes()).hexdigest() == cfg["reference_sha256"]
    table = list(csv.DictReader(val.open(encoding="utf-8-sig")))
    assert len(table) == len({r["id"] for r in table}) == 2215
    y = np.array([int(r["label"]) for r in table])
    business = np.array([bool(int(r["business"])) for r in table])
    path = root / "pilot-v5/validation.npz"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == cfg["feature_sha256"]
    x = np.load(path, allow_pickle=False)["x"]
    c = cfg["candidate"]
    distance = x[:, :4] @ c["weights"] - c["threshold"]
    baseline = distance >= 0
    band = abs(distance) <= 0.2
    assert (
        band.sum() == 533
        and (baseline == y).sum() == 1924
        and (baseline & (y == 1)).sum() == 886
    )
    reports = []
    for family in ("experiment", "semantic", "stability"):
        folder = run / family
        recorded = json.loads((folder / "result.json").read_text())
        if family == "experiment":
            supervised = recorded["supervised"]
            vocabulary = recorded["vocabulary_only"]
        with np.load(folder / "predictions.npz", allow_pickle=False) as preds:
            assert len(preds.files) == len(recorded["results"])
            for item in recorded["results"]:
                name = item["name"]
                p = preds[name]
                assert p.dtype == np.bool_ and p.shape == (2215,)
                assert np.array_equal(p[~band], baseline[~band])
                audited = evaluate(name, y, p, band, baseline == y, business)
                audited["origin"] = "v13"
                assert audited == item
                if name == "Frozen v6":
                    assert np.array_equal(p, baseline)
                    continue
                audited["name"] = "v13 · " + name
                reports.append(audited)
    reports.sort(key=lambda r: (-r["correct"], -r["tp"], r["broken"]))
    assert len(reports) == len({r["name"] for r in reports}) == 18
    results = {
        "supervised": supervised,
        "vocabulary_only": vocabulary,
        "results": reports,
    }
    for dest in (ROOT / "app/social-v13.json", run / "aggregate.json"):
        dest.write_text(
            json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )
    print("Verified", len(reports), "experiments")
    for row in reports[:5]:
        print(
            row["name"],
            row["correct"],
            row["tp"],
            row["fp"],
            row["fn"],
            row["fixed"],
            row["broken"],
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    publish(args.data, args.folder)
