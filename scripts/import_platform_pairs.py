"""Keep raw and cleaned versions together, exclusively in a local synthetic collection."""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OBS = re.compile(
    r"(?i)(?:hxxps?|https?)://\S+|(?:[0-9]{1,3}(?:\[\.\]|\.(?!\s))){3}[0-9]{1,3}"
)
TEMPLATES = (
    "Login brute-force noise from <obs> overnight.",
    "New watchlist entry: <obs>",
    "Seeing repeated scanning from <obs>. Anyone else?",
    "Suspicious traffic involving <obs>, please check your logs.",
    "Possible credential harvesting at <obs>",
    "Phishing page reported: <obs> (do not visit)",
    "Users are receiving links to <obs>",
)
PLATFORMS = ["telegram", "x", "darkweb"]


def masked(text):
    return OBS.sub("<obs>", text).strip()


def pair(raw, cleaned):
    if not raw["id"] or any(
        raw[k] != cleaned[k]
        for k in ("id", "platform", "timestamp", "source_name", "ioc_type", "ioc_value")
    ):
        raise ValueError("Pair metadata mismatch")
    if any(r["synthetic"].strip().lower() != "true" for r in (raw, cleaned)):
        raise ValueError("Only explicitly synthetic records may enter this partition")
    p = PLATFORMS.index(raw["platform"])
    t = TEMPLATES.index(masked(cleaned["message"]))
    if raw["ioc_type"] != ("ip" if t < 4 else "url"):
        raise ValueError("Observable group mismatch")
    matches = [OBS.findall(r["message"]) for r in (raw, cleaned)]
    expected = re.sub("^http", "hxxp", raw["ioc_value"], flags=re.IGNORECASE).replace(
        ".", "[.]"
    )
    valid = all(
        len(items) == 1 and items[0].rstrip(".,?!") == expected.rstrip(".,?!")
        for items in matches
    )
    return [p, t, int(valid)]


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    index = {row["id"]: row for row in rows}
    if not rows or len(index) != len(rows):
        raise ValueError("Duplicate or missing IDs")
    return index


def template_predictions():
    """Run each masked template once. No records or addresses are transmitted."""
    from score_saved_news import verdict
    from verify_social_runtime import classify

    results = []
    for index, value in enumerate(TEMPLATES):
        response = classify(value.replace("<obs>", "[IP]" if index < 4 else "[URL]"))
        results.append(
            {"label": verdict(response), "score": round(0.53 + response["margin"], 6)}
        )
    return results


def run(folder, private, classify_templates=False):
    raw, clean = [
        read(folder / (name + ".csv"))
        for name in ("platform_messages_5000", "cleaned_5000")
    ]
    if raw.keys() != clean.keys():
        raise ValueError("Missing pairing ID")
    rows = [pair(row, clean[k]) for k, row in raw.items()]
    digest = hashlib.sha256(
        json.dumps([raw, clean], sort_keys=True).encode()
    ).hexdigest()
    private.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(private / "synthetic.sqlite3")
    with db:
        db.execute("""create table if not exists pairs(
            batch text, record_id text, original text, cleaned text, verified int,
            primary key(batch, record_id))""")
        db.executemany(
            "insert or ignore into pairs values(?,?,?,?,?)",
            (
                (digest, k, json.dumps(r), json.dumps(clean[k]), rows[i][2])
                for i, (k, r) in enumerate(raw.items())
            ),
        )
        stored = db.execute(
            "select count(*) from pairs where batch=?", (digest,)
        ).fetchone()[0]
        if stored != len(rows):
            raise ValueError("Incomplete import")
    db.close()
    # Export only small integers. Display templates are fixed strings, never raw CSV cells.
    data = {"version": 1, "rows": rows, "templates": TEMPLATES, "platforms": PLATFORMS}
    if classify_templates:
        data["template_scores"] = template_predictions()
    out = ROOT / "outputs/dashboard-static/synthetic-pairs.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(data, separators=(",", ":")), encoding="ascii")
    temp.replace(out)
    print(
        json.dumps(
            {
                "pairs": stored,
                "verified": sum(r[2] for r in rows),
                "channels": Counter(r["platform"] for r in raw.values()),
                "templates": Counter(r[1] for r in rows),
                "masked_originals": len({masked(r["message"]) for r in raw.values()}),
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--classify-templates", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.private, args.classify_templates)
