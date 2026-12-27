"""Resumable, inference-only audit of local, redacted Telegram news. Export counts only."""

import argparse
import hashlib
import json
import math
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docker/collectors"))
from telegram_decisions import english_candidate

TOPICS = {
    "Vulnerabilities",
    "Incidents",
    "Defence",
    "Network",
    "Malware",
    "Security",
    "Phishing",
    "Ransomware",
    "Intelligence",
    "Privacy",
}
MODEL = "Social v4 · SecureBERT ensemble"


def verdict(payload):
    margin = payload.get("margin")
    if (
        payload.get("model") != MODEL
        or not payload.get("available")
        or payload.get("threshold") != 0.53
        or type(margin) not in (float, int)
        or not math.isfinite(margin)
        or not 0 <= margin + 0.53 <= 1
    ):
        raise ValueError("Unexpected inference response")
    outcome = "relevant" if margin >= 0 else "low_relevance"
    if payload.get("label") != outcome:
        raise ValueError("Inconsistent inference response")
    return outcome


def summary(records, scores):
    counts = Counter()
    by_topic = {}
    for topic, key in records:
        status = scores.get(key, "pending") if key else "unscored"
        counts[status] += 1
        by_topic.setdefault(topic, Counter())[status] += 1
    return {
        "updated": int(time.time()),
        "model": MODEL,
        "total": len(records),
        "counts": counts,
        "topics": by_topic,
    }


def run(source, cache, through=None):
    with sqlite3.connect(
        source.resolve().as_uri() + "?mode=ro", uri=True, timeout=10
    ) as src:
        rows = src.execute(
            "select topic,body from posts where (? is null or seen <= ?) order by seen desc,id",
            (through, through),
        ).fetchall()
    db = sqlite3.connect(cache, timeout=15)
    db.execute(
        "create table if not exists predictions_v4(key text primary key,label text)"
    )
    scores = dict(db.execute("select key,label from predictions_v4"))
    records, todo = [], {}
    for topic, text in rows:
        key = None
        if english_candidate(text):
            key = hashlib.sha256(text.encode()).hexdigest()
            if key not in scores:
                todo[key] = text
        records.append((topic if topic in TOPICS else "Other", key))
    output = ROOT / "outputs/dashboard-static/news-audit.json"

    def save():
        db.commit()
        data = summary(records, scores)
        temp = output.with_suffix(".tmp")
        temp.write_text(json.dumps(data), encoding="ascii")
        temp.replace(output)
        print(data["updated"], dict(data["counts"]), flush=True)

    save()
    with httpx.Client(timeout=100, trust_env=False, follow_redirects=False) as api:
        for n, (key, body) in enumerate(todo.items()):
            for attempt in range(5):
                try:
                    response = api.post(
                        "http://127.0.0.1:8200/api/ai/classify",
                        json={"profile": "v4", "language": "en", "text": body},
                    )
                    response.raise_for_status()
                    data = response.json()
                    if (
                        data.get("model") == MODEL
                        and data.get("label") == "not_evaluated"
                    ):
                        label = "unscored"
                    else:
                        label = verdict(data)
                    break
                except (ValueError, httpx.HTTPError):
                    save()
                    if attempt == 4:
                        raise RuntimeError(
                            "Local classifier unavailable, resume with same cache"
                        ) from None
                    time.sleep(10 * (attempt + 1))
            db.execute("insert or ignore into predictions_v4 values(?,?)", (key, label))
            scores[key] = label
            if n % 25 == 0:
                save()
    save()
    db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("private_cache", type=Path)
    parser.add_argument("--through", help="Inclusive UTC ingestion cutoff in ISO format")
    args = parser.parse_args()
    run(args.source, args.private_cache, args.through)
