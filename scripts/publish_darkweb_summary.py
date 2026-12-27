"""Publish counts only from a completed, isolated dark-web module run."""

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

CATEGORIES = {
    "ransomware_leak": "Ransomware claims",
    "malware_stealer": "Malware",
    "database_leak": "Database leak claims",
    "initial_access": "Initial access",
    "exploit_chatter": "Exploit discussion",
    "general_cti": "General intelligence",
}


def summary(folder):
    report = folder / "summary.json"
    data = json.loads(report.read_text(encoding="utf-8"))
    keys = ("domains", "attempted", "html", "new", "stored", "parsed", "filtered", "duplicate")
    if not all(type(data.get(k)) is int and data[k] >= 0 for k in keys):
        raise ValueError("Invalid counts")
    if not (
        data["domains"]
        == data["attempted"]
        >= data["html"]
        >= data["parsed"]
        == data["new"] + data["duplicate"] + data["filtered"]
    ):
        raise ValueError("Incomplete module run")
    db = (folder / "approved.sqlite").resolve().as_uri()
    with sqlite3.connect(db + "?mode=ro", uri=True) as conn:
        rows = conn.execute(
            "SELECT category,count(*) FROM cti_findings GROUP BY category ORDER BY count(*) DESC,category"
        ).fetchall()
    if sum(n for _, n in rows) != data["stored"] or data["new"] > data["stored"]:
        raise ValueError("Summary and SQLite counts differ")
    return dict(
        checked=datetime.fromtimestamp(report.stat().st_mtime, timezone.utc).isoformat(),
        sources=data["domains"],
        pages=data["html"],
        added=data["new"],
        stored=data["stored"],
        topics=[dict(name=CATEGORIES.get(k, "Other"), count=n) for k, n in rows],
    )


def publish(folder):
    data = summary(folder)
    path = Path(__file__).resolve().parents[1] / "outputs/dashboard-static/darkweb-summary.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".new")
    temp.write_text(json.dumps(data) + "\n", encoding="ascii")
    temp.replace(path)
    print(json.dumps(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    publish(parser.parse_args().folder)
