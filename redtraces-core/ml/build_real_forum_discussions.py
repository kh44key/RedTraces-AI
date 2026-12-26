"""Build a small, provenance-preserving real-forum relevance supplement.

The public source files are kept under git-ignored ``private/datasets``.
Only short, re-redacted excerpts are exported. Preliminary annotations are
train candidates, never an independently reviewed evaluation set.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ZENODO_INPUT = ROOT / "private/datasets/darkforum/safe_corpus.json"
MENDELEY_INPUT = ROOT / "private/datasets/mendeley/dwenglish.csv"
OUTPUT = ROOT / "datasets/real-forum-discussions"

ZENODO_REVIEW = {
    # Real multi-post threads, reviewed as whole conversations. A claimed
    # breach/offer is relevant; replies by themselves are not separate rows.
    "934": (1, "data_leak", "claimed stolen-vehicle database offered behind a paywall"),
    "594": (0, "not_applicable", "retrospective incident report and thank-you replies"),
    "1048": (1, "data_leak", "database listing with claimed SQL records"),
    "1028": (1, "data_leak", "database listing with claimed CSV records"),
    "1035": (1, "data_leak", "claimed leaked database offered behind a paywall"),
    "1362": (0, "not_applicable", "retrospective incident description, not a fresh offer"),
    "1204": (1, "data_leak", "database listing with claimed records"),
    "1032": (1, "data_leak", "unverified claim of a leaked database"),
    "1183": (1, "data_leak", "poster says data were uploaded for download"),
    "1466": (1, "data_leak", "database listing with claimed records"),
    "1094": (1, "data_leak", "poster says database was uploaded"),
    "4232": (1, "data_leak", "poster says database was uploaded"),
    "667": (1, "data_leak", "claimed hospital data leak behind a paywall"),
    "1289": (1, "data_leak", "database listing with claimed records"),
    "923": (1, "data_leak", "database listing with claimed records"),
    "2882": (1, "data_leak", "claimed account database with sample description"),
    "4630": (1, "data_leak", "claimed confidential corporate data"),
    "1657": (1, "data_leak", "claimed customer database backup listing"),
}

MENDELEY_REVIEW = {
    "588": (1, "data_leak", "direct claimed sale of a stolen organization database"),
    "5063": (1, "data_leak", "discussion about selling an allegedly stolen database"),
    "622": (1, "malware", "direct offer of malware/ransomware material"),
    "5612": (0, "not_applicable", "learning question without a threat claim"),
    "5617": (0, "not_applicable", "learning discussion without a threat claim"),
    "4016": (0, "not_applicable", "general security explanation"),
    "4145": (0, "not_applicable", "learning resources and safe practice"),
    "4167": (0, "not_applicable", "ethical-hacking learning resources"),
    "4276": (0, "not_applicable", "personal account recovery question"),
    "4344": (0, "not_applicable", "personal archive password help"),
    "4789": (0, "not_applicable", "web-security course discussion"),
    "4818": (0, "not_applicable", "blog-copying question"),
    "4925": (0, "not_applicable", "defensive security guide question"),
    "4973": (0, "not_applicable", "cybersecurity learning community question"),
    "5096": (0, "not_applicable", "ethical-hacking course question"),
    "5101": (0, "not_applicable", "explicitly authorized sandbox testing"),
    "5132": (0, "not_applicable", "general education question"),
    "5150": (0, "not_applicable", "general education question"),
    "5282": (0, "not_applicable", "general geopolitical discussion"),
    "5396": (0, "not_applicable", "home-router administration question"),
    "5466": (0, "not_applicable", "general education question"),
    "5473": (0, "not_applicable", "general education question"),
    "5564": (0, "not_applicable", "personal archive recovery question"),
    "579": (0, "not_applicable", "request for a hacking teacher"),
    "1210": (0, "not_applicable", "authorized CTF and training community"),
    "1232": (0, "not_applicable", "privacy-focused photo application"),
    "1248": (0, "not_applicable", "secure mobile operating system discussion"),
    "1321": (0, "not_applicable", "defensive spyware-detection advice"),
    "1393": (0, "not_applicable", "home-network administration"),
    "1465": (0, "not_applicable", "defensive software update advisory"),
    "1566": (0, "not_applicable", "password-manager user guide"),
    "1567": (0, "not_applicable", "secure email setup guide"),
    "1021": (0, "not_applicable", "browser privacy bug discussion"),
    "1107": (0, "not_applicable", "retrospective privacy news and advice"),
    "810": (0, "not_applicable", "news discussion of a historic source-code leak"),
    "1304": (0, "not_applicable", "reposted historic breach reporting"),
    "4110": (None, "not_applicable", "title suggests a dump but excerpt needs independent review"),
    "5301": (None, "not_applicable", "vague claim without verifiable object or offer"),
}

URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[a-z2-7]{56}\.onion\b")
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
HANDLE = re.compile(r"(?<!\w)@[A-Za-z][A-Za-z0-9_.-]{2,}")
SECRET = re.compile(r"\b(?:[a-fA-F0-9]{32,}|[A-Za-z0-9+/]{45,}={0,2})\b")
LONG_NUMBER = re.compile(r"\b\d{7,}\b")
SPACED_LONG_NUMBER = re.compile(r"\b\d{1,3}(?:[ -]\d{2,3}){2,}\b")
CONTACT = re.compile(r"(?i)\b(?:telegram|matrix|discord)\s*(?:id|handle)?\s*[:=]\s*\S+")
SAMPLE_BOUNDARY = re.compile(
    r"(?i)\b(?:sample\s*(?:data)?\b\s*:?|code\s*:|insert\s+into\b|"
    r"values\s*\(|download\s*(?:link)?\s*:|contact\s*(?:me)?\s*:|"
    r"telegram\s*(?:id)?\s*:|tg\s*:|on\s+the\s+news\s*:|"
    r"photo(?:s)?\s+of\s+wet\s+signature\b)"
)


def safe_excerpt(value: object, limit: int = 370) -> str:
    """Keep the authentic claim, not sample records, contact routes or dumps."""
    text = unicodedata.normalize("NFKC", str(value or "")).replace("\x00", " ")
    text = " ".join(text.split())
    boundary = SAMPLE_BOUNDARY.search(text)
    if boundary:
        text = text[: boundary.start()]
    text = URL.sub("[URL]", text)
    text = EMAIL.sub("[EMAIL]", text)
    text = IPV4.sub("[IP_ADDR]", text)
    text = CONTACT.sub("[CONTACT]", text)
    text = HANDLE.sub("[HANDLE]", text)
    text = SECRET.sub("[SECRET]", text)
    text = SPACED_LONG_NUMBER.sub("[NUMBER]", text)
    text = LONG_NUMBER.sub("[NUMBER]", text)
    return " ".join(text[:limit].split())


def make_record(
    *, source_group: str, source_id: str, title: str, posts: list[str],
    label: int | None, category: str, rationale: str, source_url: str,
    genuine_replies: bool,
) -> dict[str, object]:
    title = safe_excerpt(title, 190)
    posts = [
        safe_excerpt(post) or "[CONTENT WITHHELD: raw data sample]"
        for post in posts if str(post or "").strip()
    ]
    digest = hashlib.sha256(f"{source_group}:{source_id}".encode()).hexdigest()[:16]
    prefix = [f"THREAD: {title}"]
    if posts:
        prefix.append(f"POST: {posts[0]}")
        prefix.extend(f"REPLY {index}: {post}" for index, post in enumerate(posts[1:4], 1))
    return {
        "uid": f"real-forum-{digest}",
        "doc_id": f"{source_group}:{source_id}",
        "source_group": source_group,
        "source_id": source_id,
        "source_url": source_url,
        "license": "CC BY 4.0",
        "origin": "authentic_public_forum_excerpt",
        "transformation": "redacted_and_truncated; no raw dump samples or contacts",
        "has_genuine_replies": genuine_replies,
        "title": title,
        "posts": posts,
        "text": "\n".join(prefix),
        "label": label,
        "stage2_category": category,
        "annotation_status": "assistant_preliminary_train_only" if label is not None else "needs_independent_review",
        "annotation_rationale": rationale,
        "split": "train_candidate" if label is not None else "review_queue",
    }


def main() -> None:
    if not ZENODO_INPUT.exists() or not MENDELEY_INPUT.exists():
        raise SystemExit("Missing licensed source file(s) under private/datasets.")
    forum = [json.loads(line) for line in ZENODO_INPUT.read_text(encoding="utf-8").splitlines() if line.strip()]
    csv.field_size_limit(10_000_000)
    with MENDELEY_INPUT.open(encoding="utf-8-sig", newline="") as handle:
        mendeley = {row["id"]: row for row in csv.DictReader(handle)}

    records: list[dict[str, object]] = []
    for thread in forum:
        posts = thread.get("posts") or []
        if len(posts) < 2:  # Single posts can contain residual breach-dump samples.
            continue
        source_id = str(thread["thread_id"])
        if len(posts) > 1 and source_id not in ZENODO_REVIEW:
            raise ValueError(f"Multi-post thread {source_id} needs an explicit decision")
        decision = ZENODO_REVIEW.get(source_id, (None, "not_applicable", "single-post thread not yet reviewed"))
        records.append(make_record(
            source_group="zenodo-darkforum", source_id=source_id,
            title=str(thread.get("title") or ""),
            posts=[str(post.get("content") or "") for post in posts],
            label=decision[0], category=decision[1], rationale=decision[2],
            source_url="https://zenodo.org/records/21991378", genuine_replies=len(posts) > 1,
        ))
    for source_id, decision in MENDELEY_REVIEW.items():
        thread = mendeley.get(source_id)
        if thread is None:
            raise ValueError(f"Mendeley source id {source_id} is missing")
        # Mendeley concatenates source discussion text: no turn boundaries are
        # inferred or invented.
        records.append(make_record(
            source_group="mendeley-dwenglish", source_id=source_id,
            title=str(thread.get("title") or ""),
            posts=[str(thread.get("content") or "")],
            label=decision[0], category=decision[1], rationale=decision[2],
            source_url="https://data.mendeley.com/datasets/jt8yw5gdr2/1",
            genuine_replies=False,
        ))

    assert len({row["uid"] for row in records}) == len(records)
    assert all("@" not in str(row["text"]) for row in records)
    assert all(not EMAIL.search(str(row["text"])) for row in records)
    assert all(not URL.search(str(row["text"])) for row in records)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    target = OUTPUT / "real_forum_discussions.jsonl"
    target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")
    audit = {
        "source_records": {"zenodo": len(forum), "mendeley": len(mendeley)},
        "exported_records": len(records),
        "by_source": dict(Counter(str(row["source_group"]) for row in records)),
        "preliminary_labels": dict(Counter(str(row["label"]) for row in records)),
        "genuine_multi_post_discussions": sum(bool(row["has_genuine_replies"]) for row in records),
        "annotation_status": dict(Counter(str(row["annotation_status"]) for row in records)),
        "independent_gold_labels": 0,
        "evaluation_rows": 0,
        "raw_source_samples_exported": False,
        "license": "CC BY 4.0; see each row's source_url",
    }
    (OUTPUT / "audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
