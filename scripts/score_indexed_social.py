"""Score only saved public social search leads locally. No scraping, credentials or paid API calls."""

import argparse
import hashlib
import json
import time
from collections import Counter
from pathlib import Path

import httpx
from score_saved_news import MODEL, ROOT, english_candidate, verdict


def indexed(text):
    return hashlib.sha256(("indexed-v4\n" + text).encode("utf8")).hexdigest()


def leads(client):
    for platform, port in (("facebook", 8103), ("instagram", 8104), ("x", 8102)):
        result = client.get(
            f"http://127.0.0.1:8200/api/messages?platform={platform}&limit=5000"
        )
        result.raise_for_status()
        page = result.json()
        for r in page["items"]:
            if (r.get("metadata") or {}).get("provider") == "serper":
                yield platform, r.get("raw_text") or ""
        result = client.get(f"http://127.0.0.1:{port}/leaks?limit=5000")
        result.raise_for_status()
        for r in result.json():
            if r.get("author_id") == "serper-public-index":
                yield platform, r.get("text") or ""


def run(folder):
    folder.mkdir(exist_ok=True, parents=True)
    output = ROOT / "outputs/dashboard-static/indexed-ai.json"
    cache = folder / "search-predictions.json"
    scores = json.loads(cache.read_text()) if cache.is_file() else {}
    counts = Counter()

    def save():
        for path in (cache, output):
            temp = path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(
                    {"model": MODEL, "values": scores} if path == output else scores
                )
            )
            temp.replace(path)
        print(len(scores), dict(counts), flush=True)

    with httpx.Client(timeout=120, follow_redirects=False, trust_env=False) as client:
        rows = list(leads(client))
        for platform, text in rows:
            if not english_candidate(text):
                counts[platform + "_ineligible"] += 1
                continue
            key = indexed(text)
            if key not in scores:
                for attempt in range(4):
                    try:
                        response = client.post(
                            "http://127.0.0.1:8200/api/ai/classify",
                            json={
                                "profile": "v4",
                                "language": "en",
                                "text": text[:6000],
                            },
                        )
                        response.raise_for_status()
                        data = response.json()
                        label = verdict(data)
                        scores[key] = {"label": label, "score": data["margin"] + 0.53}
                        if len(scores) % 10 == 0:
                            save()
                        break
                    except (httpx.HTTPError, ValueError):
                        save()
                        if attempt == 3:
                            counts[platform + "_unscored"] += 1
                            break
                        time.sleep(8)
            if key in scores:
                counts[platform + "_" + scores[key]["label"]] += 1
    save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    run(parser.parse_args().private)
