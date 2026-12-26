"""Build independent CTI review queues from authorized, local CSVs. Python 3.9+."""
import argparse
import csv
import hashlib
import json
import random
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize(text):
    """Conservative for training: group reposts even if link destinations differ."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text).strip()
    text = re.sub(r"^rt\s+(?:@\w+:?\s+)?", "", text)
    text = re.sub(r"\b(?:https?://|www\.)\S+", " ", text)
    return " ".join(text.split())


def required(obj, field):
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or blank {field}")
    return value.strip()


def rows(base, spec, fields):
    path = base / required(spec, "path")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers) or not set(fields) <= set(headers):
            raise ValueError(f"{path.name} needs unique headers including {fields}")
        count = 0
        for count, row in enumerate(reader, 1):
            if None in row or None in row.values():
                raise ValueError(f"Malformed record {count} in {path.name}")
            yield count, row
        if not count:
            raise ValueError(f"Empty CSV: {path.name}")


def safe(value):
    # Protect CSV display in spreadsheet software. Preserve original data in inputs.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(path, header, records):
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows([safe(v) for v in row] for row in records)


def prepare(manifest, out):
    manifest, out = Path(manifest), Path(out)
    base = manifest.parent
    cfg = json.loads(manifest.read_text(encoding="utf-8-sig"))
    limit, seed = cfg.get("limit", 2000), cfg.get("seed", 42)
    if type(limit) is not int or limit <= 0 or type(seed) is not int:
        raise ValueError("Supply a positive integer limit and an integer seed")
    sources = cfg.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("Provide at least one candidate source")
    names, evidence = set(), {}
    for spec in sources:
        name = required(spec, "name")
        if name in names:
            raise ValueError("Source names must be unique")
        names.add(name)
        if spec.get("training_authorized") is not True or spec.get("human_annotated") is not True:
            raise ValueError(f"{name} lacks authorization or human annotation confirmation")
        for field in ("permission_evidence", "annotation_evidence"):
            path = base / required(spec, field)
            if not path.is_file() or path.stat().st_size == 0:
                raise ValueError(f"{name} requires a nonempty local {field} file")
            evidence[name, field] = hashlib.sha256(path.read_bytes()).hexdigest()
        if not spec.get("language_col") and spec.get("english_only") is not True:
            raise ValueError(f"{name} needs language_col or explicit english_only")
        for key in ("text_col", "label_col"):
            required(spec, key)
        if spec["text_col"] == spec["label_col"]:
            raise ValueError("Text and label columns must be distinct")

    protected = defaultdict(set)
    existing = cfg.get("existing", {})
    if not {"train", "validation", "test"} <= set(existing):
        raise ValueError("Provide existing train, validation and test CSVs")
    split_sizes = Counter()
    for split, spec in existing.items():
        text_col = required(spec, "text_col")
        for n, row in rows(base, spec, [text_col]):
            text = row[text_col]
            if not text.strip():
                raise ValueError(f"Missing text in {split} record {n}")
            protected[normalize(text)].add(split)
            split_sizes[split] += 1

    groups, audit = defaultdict(list), []
    for spec in sources:
        name = required(spec, "name")
        text_col, label_col = required(spec, "text_col"), required(spec, "label_col")
        lang_col = spec.get("language_col")
        fields = [text_col, label_col] + ([lang_col] if lang_col else [])
        for n, row in rows(base, spec, fields):
            text, label = row[text_col], row[label_col].strip()
            key = normalize(text)
            entry = dict(id=digest(key), source=name, record=n, source_label=label,
                         text_sha256=digest(text), status="", overlap="")
            audit.append(entry)
            if lang_col and row[lang_col].strip().casefold() not in {"en", "eng", "english"}:
                entry["status"] = "language_excluded"
            elif not key:
                entry["status"] = "no_usable_text"
            elif not label:
                entry["status"] = "missing_source_label"
            elif key in protected:
                entry["status"] = "existing_overlap"
                entry["overlap"] = ",".join(sorted(protected[key]))
            else:
                groups[key].append((entry, text))

    eligible = []
    for group in groups.values():
        if len({r["source_label"] for r, _ in group}) > 1:
            for r, _ in group:
                r["status"] = "conflicting_source_labels"
        else:
            eligible.append(group[0])
            for r, _ in group[1:]:
                r["status"] = "duplicate"
    rng = random.Random(seed)
    rng.shuffle(eligible)
    queue = []
    for i, (r, text) in enumerate(eligible):
        r["status"] = "selected" if i < limit else "reserve"
        if i < limit:
            queue.append((r["id"], text, "", ""))

    summary = dict(candidate_rows=len(audit), existing_rows=dict(split_sizes),
                   status_counts=dict(Counter(r["status"] for r in audit)),
                   selected_by_source=dict(Counter(r["source"] for r in audit if r["status"]=="selected")),
                   requested=limit, selected=len(queue), seed=seed,
                   manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
                   evidence_sha256={name: {k: evidence[name,k] for k in
                       ("permission_evidence", "annotation_evidence")} for name in sorted(names)})
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for reviewer in ("a", "b"):
        rng.shuffle(queue)
        write_csv(out / f"review_{reviewer}.csv", ["id", "text", "label", "reason"], queue)
    columns = ["id", "source", "record", "source_label", "text_sha256", "status", "overlap"]
    for filename, records in [("provenance.csv", audit),
                              ("quarantine.csv", [r for r in audit if r["status"] not in
                                                  {"selected", "reserve", "duplicate"}])]:
        write_csv(out / filename, columns, ([r[k] for k in columns] for r in records))
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.manifest, args.out), indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, csv.Error) as exc:
        parser.error(str(exc))
