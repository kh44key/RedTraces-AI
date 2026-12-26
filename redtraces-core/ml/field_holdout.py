"""Freeze a local, unlabeled, evaluation-only panel. Never export text or author information."""
import argparse
import csv
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess

from ml.benchmark_social import parts, key
from ml.social_dataset import normalize

QUERY = """SELECT json_build_object(
'id',id,'platform',platform,'source',source,'language',coalesce(metadata->'noise'->>'language','unknown'),
'day',(collected_at AT TIME ZONE 'UTC')::date,'text',left(raw_text,6000))
FROM collected_messages WHERE platform IN ('reddit','autodiscovery','facebook','instagram','x')
AND NOT (metadata ? 'cve_id' OR metadata ? 'redacted')
AND length(trim(raw_text))>11 ORDER BY collected_at DESC,id"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def freeze(root, out):
    seen = {key(r) for split in parts(root/"social_v2.jsonl.gz") for r in split}
    panel, strata = [], defaultdict(list)
    proc = subprocess.run(["docker","compose","exec","-T","redtraces-postgres","psql","-XAt",
                           "-U","redtraces","-d","redtracesai","-c",QUERY],
                          check=True,stdout=subprocess.PIPE)
    for raw in proc.stdout.splitlines():
        row = json.loads(raw)
        text = normalize(row.pop("text"))
        canonical = key({"text":text})
        if not canonical or canonical in seen:
            continue
        seen.add(canonical)
        source = digest(row.pop("source").strip().casefold())
        row.update(source_hash=source,content_hash=digest(canonical),split="test",
                   label_origin="unlabeled",reviewer_a="",reviewer_b="",label_a="",label_b="",
                   incident="",context_id="",adjudicated_label="",adjudicator="")
        strata[row["platform"],row["language"]].append(row)
    for group in sorted(strata):
        # Represent distinct sources first. Within each source, keep newest observations first.
        rows = strata[group]
        counts = Counter()
        def position(row):
            counts[row["source_hash"]] += 1
            return counts[row["source_hash"]]
        panel.extend(sorted(rows,key=position)[:60])
    if not panel:
        raise ValueError("No candidate records")
    with out.open("x",encoding="utf8",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(panel[0]))
        writer.writeheader()
        writer.writerows(panel)
    print(len(panel), Counter((r["platform"],r["language"]) for r in panel),hashlib.sha256(out.read_bytes()).hexdigest())


def validate(rows, cutoff, training_sources, training_incidents):
    """Fail closed on incomplete, weak, or contaminated test panels."""
    ids, keys = set(), set()
    for row in rows:
        if row["id"] in ids or row["content_hash"] in keys:
            raise ValueError("Repeated record")
        ids.add(row["id"])
        keys.add(row["content_hash"])
        reviewers = {row[k].strip().casefold() for k in ("reviewer_a","reviewer_b")}
        incident = " ".join(row["incident"].casefold().split())
        if (row["label_origin"] not in {"human","expert"} or row["split"] != "test" or
            len(reviewers)!=2 or "" in reviewers or not incident or
            incident in training_incidents or row["source_hash"] in training_sources or
            row["day"] <= cutoff):
            raise ValueError("Unverified label, missing context, or split leakage")
        a,b,y = (row[k] for k in ("label_a","label_b","adjudicated_label"))
        if y not in ("0","1") or not {a,b} <= {"0","1","uncertain"}:
            raise ValueError("Unresolved label")
        if a!=b or a!=y:
            if row["adjudicator"].strip().casefold() in reviewers | {""}:
                raise ValueError("Separate adjudication required")
    if not ids:
        raise ValueError("Empty panel")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    freeze(Path(__file__).resolve().parents[2]/"outputs/social-v2",parser.parse_args().out)
