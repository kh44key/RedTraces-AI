"""Score a complete, independently reviewed panel locally. Exports aggregate metrics only."""
import argparse
from collections import defaultdict
import csv
from datetime import date
import hashlib
import json
from pathlib import Path

from ml.field_holdout import validate


def read_panel(path):
    with path.open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def canonical(value):
    return " ".join(value.casefold().split())


def metrics(rows):
    n = len(rows)
    matrix = [[0, 0], [0, 0]]
    for row in rows:
        pred = row["prediction"]
        if pred not in {"0", "1", "not_evaluated"}:
            raise ValueError("Prediction must be binary or a documented abstention")
        if pred != "not_evaluated":
            matrix[int(row["adjudicated_label"])][int(pred)] += 1
    (tn, fp), (fn, tp) = matrix
    scored = tn + fp + fn + tp

    def rate(num, den):
        return num / den if den else None

    f1 = [rate(2*x, 2*x + fp + fn) for x in (tn, tp)]
    return dict(n=n, scored=scored, abstentions=n-scored, coverage=rate(scored, n),
                accuracy=rate(tp+tn, scored), precision=rate(tp, tp+fp), recall=rate(tp, tp+fn),
                fpr=rate(fp, fp+tn), fnr=rate(fn, fn+tp), confusion=matrix, per_class_f1=f1,
                macro_f1=sum(f1)/2 if None not in f1 else None)


def evaluate(frozen, reviewed, predictions, history):
    """Keep reviewer decisions separate from predictions until after adjudication."""
    if any(r["platform"].strip().casefold()=="telegram" for r in frozen):
        raise ValueError("Restricted platform. Use a separately authorized evaluation corpus.")
    original = {r["id"]: r for r in frozen}
    scores = {r["id"]: r for r in predictions}
    if (not original or len(original) != len(frozen) or len(scores) != len(predictions)
            or original.keys() != scores.keys() or original.keys() != {r["id"] for r in reviewed}
            or len(reviewed) != len(frozen)):
        raise ValueError("Every frozen record must have one review and one prediction")
    cutoff = date.fromisoformat(history["cutoff"]).isoformat()
    sources = {v.strip().lower() for v in history["source_hashes"]}
    incidents = {canonical(v) for v in history["incidents"]}
    if not sources or not incidents or "" in sources or "" in incidents:
        raise ValueError("Training provenance required")
    validate(reviewed, cutoff, sources, incidents)
    combined = []
    for row in reviewed:
        reference = original[row["id"]]
        if any(reference[k] != row[k] for k in ("platform","day","content_hash","source_hash","split","language")):
            raise ValueError("Frozen provenance changed")
        if (not row["source_hash"] or not row["content_hash"] or not row["id"]
                or date.fromisoformat(row["day"]).isoformat() != row["day"]):
            raise ValueError("Missing or invalid provenance")
        combined.append(dict(row, prediction=scores[row["id"]]["prediction"]))

    def group_by(key):
        groups = defaultdict(list)
        for row in combined:
            groups[row[key]].append(row)
        return {name: metrics(items) for name, items in sorted(groups.items())}

    return dict(overall=metrics(combined), by_platform=group_by("platform"),
                by_language=group_by("language"), incident_count=len({canonical(r["incident"]) for r in combined}),
                raw_agreement=sum(r["label_a"] == r["label_b"] for r in combined)/len(combined))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("frozen", "reviewed", "predictions", "history", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    history = json.loads(args.history.read_text(encoding="utf8"))
    if hashlib.sha256(args.frozen.read_bytes()).hexdigest() != history["panel_sha256"]:
        raise ValueError("Panel digest mismatch")
    result = evaluate(read_panel(args.frozen), read_panel(args.reviewed), read_panel(args.predictions), history)
    with args.out.open("x", encoding="utf8") as dest:
        json.dump(result, dest, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
