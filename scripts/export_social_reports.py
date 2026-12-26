"""Write aggregate-only FYP tables from the same checked snapshots as the UI."""
import csv
import json
from math import isclose
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("name", "origin", "n", "correct", "accuracy", "coverage", "precision",
          "recall", "f1", "tp", "tn", "fp", "fn", "fixed", "broken", "net",
          "difficult", "difficult_tp", "difficult_accuracy", "business_fp", "gap", "passed")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(score):
    n = score["n"]
    tp, tn, fp, fn = (score[key] for key in ("tp", "tn", "fp", "fn"))
    check(n == 2215 and n == tp + tn + fp + fn and score["coverage"] == 1, "coverage")
    check(tp + fn == 1020 and tp + tn == score["correct"], "labels")
    check(score["fixed"] - score["broken"] == score["net"] == tp + tn - 1924, "net")
    for key, value in (
        ("accuracy", (tp + tn) / n), ("precision", tp / (tp + fp)),
        ("recall", tp / (tp + fn)), ("f1", 2 * tp / (2 * tp + fp + fn)),
        ("difficult_accuracy", score["difficult"] / 533),
    ):
        check(isclose(score[key], value, abs_tol=1e-9), key)
    check(score["gap"] == max(0, 1994 - tp - tn), "gap")
    check(score["passed"] == (tp + tn >= 1994 and tp >= 886
          and score["difficult"] >= 420 and score["difficult_tp"] >= 192), "thresholds")


def write_table(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def export():
    snapshot = json.loads((ROOT / "app/source-snapshot.json").read_text(encoding="utf-8"))
    counts = json.loads((ROOT / "app/collection-counts.json").read_text(encoding="utf-8"))
    study, live = counts["archive"], snapshot["social"]
    check(sum(study["by_platform"].values()) == study["unique"], "archive")
    check(sum(live["by_platform"].values()) == live["posts_and_comments"], "post IDs")
    check(study["rows"] - sum(s["empty"] + s["repeated"] for s in study["samples"])
          == study["unique"], "deduplication")
    scores = snapshot["evaluation"]["results"]
    for score in scores:
        validate(score)

    data = []
    for group, unit, values, timestamp in (
        ("Research", "distinct_normalized_text", study["by_platform"], counts["checked"]),
        ("Direct", "post_or_comment", live["by_platform"], live["checked_utc"]),
        ("Publisher", "post", {"Bluesky": live["bluesky_separate"]["posts"]}, live["checked_utc"]),
    ):
        for platform, value in values.items():
            data.append((group, platform, unit, value, timestamp))
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    write_table(reports / "social-collection.csv",
                ("collection", "platform", "unit", "count", "snapshot_utc"), data)
    write_table(reports / "social-evaluation.csv", FIELDS,
                ([row[key] for key in FIELDS] for row in scores))
    print(f"Verified {len(scores)} evaluations and exported {len(data)} platform counts.")


if __name__ == "__main__":
    export()
