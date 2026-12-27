"""Read-only replay of the original English Social v4 test split against the running local API."""

import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict, deque
from pathlib import Path
from time import monotonic
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


local = build_opener(ProxyHandler({}), NoRedirect())


def classify(text, language="en"):
    payload = json.dumps(dict(profile="v4", language=language, text=text)).encode()
    request = Request(
        "http://127.0.0.1:8200/api/ai/classify",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with local.open(request, timeout=190) as response:
        return json.load(response)


def original_test():
    # Training stored normalized text. Sending it directly to the raw-text API
    # normalizes placeholders twice and changes the transformer input.
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "redtraces-core"))
    from ml.social_dataset import SRC, normalize

    path = root / "outputs/social-v2/social_v2.jsonl.gz"
    audit = json.loads((path.parent / "audit.json").read_text())
    with SRC.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != audit["source_sha256"]:
            raise ValueError("Original corpus fingerprint mismatch")
    raw = defaultdict(deque)
    with SRC.open(encoding="utf-8-sig", newline="") as data:
        for item in csv.DictReader(data):
            if item["quality_tier"] == "externally_annotated_tweet" and item["split"] == "test":
                raw[normalize(item["text"])].append((item["text"], int(item["label"])))
    with gzip.open(path, "rt", encoding="utf8") as data:
        test = [r for r in map(json.loads, data) if r["split"] == "test"]
    if len(test) != 2550 or sum(r["label"] for r in test) != 1218:
        raise ValueError("Unexpected Social v4 test split")
    for row in test:
        if not raw[row["text"]]:
            raise ValueError("Missing original test record")
        original, label = raw[row["text"]].popleft()
        if label != row["label"]:
            raise ValueError("Test label mismatch")
        row["text"] = original
    if any(raw.values()):
        raise ValueError("Unexpected additional test records")
    return test


def replay():
    test = original_test()
    counts = {name: 0 for name in ("tn", "fp", "fn", "tp", "not_evaluated", "unavailable")}
    start = monotonic()
    for i, row in enumerate(test, 1):
        result = classify(row["text"])
        if not result["model"].startswith("Social v4"):
            raise RuntimeError("Unexpected model")
        label = result["label"]
        if label in ("not_evaluated", "unavailable"):
            counts[label] += 1
        else:
            if (
                label not in ("relevant", "low_relevance")
                or result["available"] is not True
                or not math.isfinite(result["margin"])
                or result.get("threshold") != 0.53
                or (result["margin"] >= 0) != (label == "relevant")
            ):
                raise RuntimeError("Invalid inference response")
            key = (("tn", "fp"), ("fn", "tp"))[row["label"]][int(label == "relevant")]
            counts[key] += 1
        if i in (1, 10) or i % 100 == 0:
            print(
                json.dumps({"processed": i, "seconds": round(monotonic() - start, 2), **counts}),
                flush=True,
            )
    total = len(test)
    tp, tn = counts["tp"], counts["tn"]
    print(
        json.dumps(
            dict(
                split="reused English test",
                n=total,
                **counts,
                accuracy=(tp + tn) / total,
                recall=tp / 1218,
                precision=tp / max(tp + counts["fp"], 1),
                coverage=(tp + tn + counts["fp"] + counts["fn"]) / total,
                matches_reference=(tp, tn, counts["fp"], counts["fn"]) == (1032, 1134, 198, 186),
            )
        )
    )
    if counts["unavailable"] or counts["not_evaluated"]:
        raise SystemExit(1)


if __name__ == "__main__":
    replay()
