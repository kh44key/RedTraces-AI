"""Build a strict, leakage-checked RedTraces relevance-classification CSV.

Only training rows are removed. The published validation and test partitions
remain byte-for-byte equivalent at the row level so model comparisons stay
honest and reproducible.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


REQUIRED_COLUMNS = {"text", "label", "split", "source_group", "doc_id", "uid"}
EVALUATION_SPLITS = {"validation", "test"}


def normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).lower()
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_csv", type=Path)
    parser.add_argument("output_csv", type=Path)
    parser.add_argument(
        "--audit-json",
        type=Path,
        default=None,
        help="Defaults to <output>.audit.json.",
    )
    parser.add_argument(
        "--removed-csv",
        type=Path,
        default=None,
        help="Optional file containing excluded training rows and reasons.",
    )
    return parser.parse_args()


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        missing = REQUIRED_COLUMNS.difference(fieldnames)
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")
        rows = list(reader)
    return fieldnames, rows


def prepare(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]], dict[str, object]]:
    invalid_splits = sorted({row["split"] for row in rows} - {"train", "validation", "test"})
    if invalid_splits:
        raise ValueError(f"Unexpected split values: {invalid_splits}")

    for row in rows:
        row["_normalized_text"] = normalize_text(row["text"])

    protected_keys = {
        row["_normalized_text"]
        for row in rows
        if row["split"] in EVALUATION_SPLITS
    }
    train_labels: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if row["split"] == "train":
            train_labels[row["_normalized_text"]].add(row["label"])
    conflict_keys = {key for key, labels in train_labels.items() if len(labels) > 1}

    kept_train: list[dict[str, str]] = []
    removed: list[dict[str, str]] = []
    seen_train: set[str] = set()
    reasons: Counter[str] = Counter()

    for row in rows:
        if row["split"] != "train":
            continue
        key = row["_normalized_text"]
        reason = ""
        if not key:
            reason = "blank"
        elif key in protected_keys:
            reason = "cross_split_duplicate"
        elif key in conflict_keys:
            reason = "conflicting_train_labels"
        elif key in seen_train:
            reason = "duplicate_train_text"

        if reason:
            reasons[reason] += 1
            removed.append({**row, "remove_reason": reason})
        else:
            seen_train.add(key)
            kept_train.append(row)

    evaluation_rows = [row for row in rows if row["split"] in EVALUATION_SPLITS]
    clean_rows = kept_train + evaluation_rows

    leaked_keys = {
        row["_normalized_text"] for row in kept_train
    }.intersection(protected_keys)
    if leaked_keys:
        raise AssertionError(f"Training/evaluation text leakage remains: {len(leaked_keys)} keys")

    split_counts = Counter(row["split"] for row in clean_rows)
    label_counts = Counter(row["label"] for row in clean_rows)
    source_counts = Counter(row["source_group"] for row in kept_train)
    audit = {
        "input_rows": len(rows),
        "output_rows": len(clean_rows),
        "removed_training_rows": dict(sorted(reasons.items())),
        "split_counts": dict(sorted(split_counts.items())),
        "label_counts": dict(sorted(label_counts.items())),
        "training_source_counts": dict(sorted(source_counts.items())),
        "validation_and_test_rows_changed": False,
        "normalized_train_evaluation_overlap": 0,
    }
    return clean_rows, removed, audit


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    args = parse_args()
    audit_path = args.audit_json or args.output_csv.with_suffix(".audit.json")
    fieldnames, rows = read_rows(args.input_csv)
    clean_rows, removed_rows, audit = prepare(rows)
    write_csv(args.output_csv, fieldnames, clean_rows)
    if args.removed_csv:
        write_csv(args.removed_csv, [*fieldnames, "remove_reason"], removed_rows)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
