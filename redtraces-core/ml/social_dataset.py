"""Prepare a derived, minimized social-text training corpus; never rewrite the input."""
import csv
import gzip
import hashlib
import html
import json
import re
import unicodedata
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "datasets/combined-relevance-v1/redtraces_combined_relevance.csv"
OUT = ROOT / "outputs/social-v2"

def normalize(s):
    s = unicodedata.normalize("NFKC", html.unescape(s)).lower()
    s = re.sub(r"(?i)\b(?:https?://|www\.)\S+", " URL ", s)
    s = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", " EMAIL ", s)
    s = re.sub(r"(?<!\w)@\w+", " USER ", s)
    return " ".join(s.split())

def prepare():
    OUT.mkdir(exist_ok=True, parents=True)
    groups = defaultdict(list)
    counts = Counter()
    with SRC.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["quality_tier"] != "externally_annotated_tweet":
                counts["excluded_generated"] += 1
                continue
            split = row["split"]
            assert split in ("train","validation","test") and row["label"] in ("0","1")
            text = normalize(row["text"])
            key = re.sub(r"\W+", " ", text.casefold()).strip()
            counts["original_"+split] += 1
            groups[key].append((split,text,int(row["label"])))
    with gzip.open(OUT/"social_v2.jsonl.gz","wt",encoding="utf8") as out:
        for key, rows in groups.items():
            train = [r for r in rows if r[0]=="train"]
            held = [r for r in rows if r[0]!="train"]
            if held or not key or len({r[2] for r in train})!=1:
                counts["excluded_overlap_conflict_blank"] += len(train)
                train = []
            counts["removed_training_duplicates"] += max(0,len(train)-1)
            if len({r[0] for r in held})>1:
                counts["validation_test_shared_keys"] += 1
            for split,text,label in train[:1]+held:
                counts["kept_"+split]+=1
                out.write(json.dumps(dict(split=split,text=text,label=label))+"\n")
    assert counts["kept_test"]==2550 and counts["kept_validation"]==2549
    stats = dict(counts, source_sha256=hashlib.sha256(SRC.read_bytes()).hexdigest())
    (OUT/"audit.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    print(stats)

if __name__=="__main__":
    prepare()
