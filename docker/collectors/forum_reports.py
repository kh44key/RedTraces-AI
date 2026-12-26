"""Allowlisted public reporting on forums. Only publisher metadata is retained."""
import datetime as dt
import json
import re
from contextlib import closing
import sqlite3
import time
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

from forum_keywords import CATEGORY_SIGNALS, SECTOR_KEYWORDS, ACCESS_TYPE_KEYWORDS

TAGS = ("breachforums", "raidforums", "dark-web", "exploit-in", "xss-is",
        "darknet", "hydra-market", "alphabay", "darkode", "silk-road", "leakbase")
FEEDS = {tag: f"https://krebsonsecurity.com/tag/{tag}/feed/" for tag in TAGS}
RELEASES = {
    "doj-forum-takedown": "https://www.justice.gov/opa/pr/united-states-leads-dismantlement-one-worlds-largest-hacker-forums",
    "doj-breachforums": "https://www.justice.gov/opa/pr/two-members-shinyhunters-hacking-group-and-founders-breachforums-indicted",
    "doj-sentencing": "https://www.justice.gov/opa/pr/founder-one-worlds-largest-hacker-forums-resentenced-three-years-prison",
}
FEEDS.update(RELEASES)
LIMIT = 2_000_000
SOURCE = "KrebsOnSecurity · forum reporting"
UTC = dt.timezone.utc


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_feed(tag):
    request = Request(FEEDS[tag], headers={"User-Agent": "RedTraces/1.0 public RSS reader",
                                           "Accept": "text/html" if tag in RELEASES else "application/rss+xml, application/xml"})
    end = time.monotonic() + 35
    with build_opener(NoRedirect).open(request, timeout=12) as r:
        if r.status != 200 or r.url != FEEDS[tag]:
            raise ValueError("unexpected response")
        content = bytearray()
        while chunk := r.read(32768):
            content.extend(chunk)
            if len(content) > LIMIT or time.monotonic() > end:
                raise ValueError("response limit")
        return bytes(content)


def classify(title, categories):
    # Adapt the supplied module's lexical evidence weights to public RSS metadata.
    text = " ".join([title, *categories]).casefold()
    if re.search(r"verify you are human|captcha|checking your browser|access denied", text):
        return None
    def hits(mapping):
        return {k: sum(bool(re.search(r"(?<!\w)"+re.escape(v.casefold())+r"(?!\w)", text))
                       for v in terms) for k, terms in mapping.items()}
    counts = hits(CATEGORY_SIGNALS)
    category = max(counts, key=counts.get) if any(counts.values()) else "forum_reporting"
    sectors = [k for k, n in hits(SECTOR_KEYWORDS).items() if n]
    access = [k for k, n in hits(ACCESS_TYPE_KEYWORDS).items() if n]
    score = min(45, 22 + 8 * sum(counts.values())) if any(counts.values()) else 0
    score += min(12, len(sectors)*6) + min(14, len(access)*7)
    score += 20 if re.search(r"\bcve-\d{4}-\d{4,7}\b", text) else 0
    return category, sectors, access, min(score, 100)


class ReleaseMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, name, attrs):
        fields = dict(attrs)
        if name == 'meta' and fields.get('property') in ('og:title','article:published_time'):
            self.fields[fields['property']] = fields.get('content') or ""


def parse_release(tag, blob):
    parser = ReleaseMetadata()
    parser.feed(blob.decode("utf8"))
    title = " ".join(parser.fields.get("og:title","").split())
    date = dt.datetime.fromisoformat(parser.fields.get("article:published_time",""))
    if (not date.tzinfo or date > dt.datetime.now(UTC) or len(title)>195
            or "forum" not in title.lower() or re.search(r"@|[<>]|https?://",title)):
        raise ValueError("unexpected release metadata")
    result = classify(title, [])
    if result is None:
        raise ValueError("invalid release")
    category, sectors, access, score = result
    return dict(url=RELEASES[tag],published=date.astimezone(UTC).isoformat(),
                title=title, tags=[tag], category=category, score=score,
                keywords=[category, *sectors, *access])


def parse(tag, blob):
    if tag in RELEASES and len(blob)<=LIMIT:
        yield parse_release(tag,blob)
        return
    if tag not in FEEDS or len(blob) > LIMIT or b'\0' in blob or re.search(br'<!DOCTYPE|<!ENTITY', blob, re.I):
        raise ValueError("unsupported feed")
    root = ET.fromstring(blob)
    if root.tag != 'rss' or root.find('channel') is None:
        raise ValueError("expected RSS")
    for item in root.findall("channel/item")[:50]:
        link = (item.findtext("link") or "").strip()
        if not re.fullmatch(r"https://krebsonsecurity\.com/20\d\d/(?:0[1-9]|1[0-2])/[a-zA-Z0-9_-]{1,220}/?", link):
            continue
        title = " ".join(unescape(item.findtext("title") or "").split())[:190]
        if not title or re.search(r"@|\.onion|https?://|[<>]|(?:\d[ -]?){12}", title, re.I):
            continue
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "")
            if not date.tzinfo or date > dt.datetime.now(UTC):
                continue
        except (TypeError, ValueError, OverflowError):
            continue
        result = classify(title, [(c.text or "")[:90] for c in item.findall("category")[:40]])
        if result is None:
            continue
        category, sectors, access, score = result
        yield dict(url=link.rstrip("/")+"/", published=date.astimezone(UTC).isoformat(),
                   title=title, tags=[tag], category=category, score=score,
                   keywords=[category, *sectors, *access])


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS public_forum_reports (
        alert_id INTEGER PRIMARY KEY REFERENCES alerts(id), published TEXT NOT NULL,
        tags TEXT NOT NULL, category TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS forum_feed_checks (
        tag TEXT PRIMARY KEY, checked TEXT NOT NULL, succeeded TEXT,
        status TEXT NOT NULL, items INTEGER NOT NULL, added INTEGER NOT NULL)""")


def normalize_public_rows(db):
    """Correct display separators from the first import and align to UI bands.
    Manual records never appear in public_forum_reports.
    """
    bad = "·".encode("utf8").decode("cp1252").encode("utf8").decode("cp1252")
    db.execute("""UPDATE alerts SET source=replace(source,?,?),
        content_snippet=replace(content_snippet,?,?),
        severity=CASE WHEN score>=90 THEN 'CRITICAL' WHEN score>=70 THEN 'HIGH'
                      WHEN score>=40 THEN 'MEDIUM' ELSE 'LOW' END
        WHERE id IN (SELECT alert_id FROM public_forum_reports)
        AND (instr(source,?)>0 OR instr(content_snippet,?)>0 OR
             severity<>CASE WHEN score>=90 THEN 'CRITICAL' WHEN score>=70 THEN 'HIGH'
                            WHEN score>=40 THEN 'MEDIUM' ELSE 'LOW' END)""",
               (bad,"·",bad,"·",bad,bad))


def store(db, tag, records):
    now = dt.datetime.now(UTC).isoformat()
    added = 0
    publisher = "US DOJ · forum reporting" if tag in RELEASES else SOURCE
    for r in records:
        score = r["score"]
        level = "CRITICAL" if score >= 90 else "HIGH" if score >= 70 else "MEDIUM" if score >= 40 else "LOW"
        snippet = f"Public report · {r['published'][:10]} · {r['title']}"
        cur = db.execute("""INSERT INTO alerts (url,first_seen_utc,page_title,content_snippet,
            matched_keywords,severity,score,source) VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(url) DO NOTHING""",
            (r['url'], now, r['title'], snippet, json.dumps(r['keywords']+[tag]), level, score, publisher))
        if cur.rowcount:
            db.execute("INSERT INTO public_forum_reports VALUES (?,?,?,?)",
                       (cur.lastrowid, r['published'], json.dumps([tag]), r['category']))
            added += 1
        else:
            old = db.execute("""SELECT alert_id,tags FROM public_forum_reports
                                JOIN alerts ON alerts.id=alert_id WHERE url=? AND source=?""",
                             (r['url'],publisher)).fetchone()
            if old and tag not in json.loads(old[1]):
                tags = sorted(set(json.loads(old[1])) | {tag})
                db.execute("UPDATE public_forum_reports SET tags=? WHERE alert_id=?", (json.dumps(tags),old[0]))
                db.execute("UPDATE alerts SET matched_keywords=? WHERE id=?",
                           (json.dumps(r['keywords']+tags),old[0]))
    return added


def poll(path, tag, fetch=read_feed):
    if tag not in FEEDS:
        raise ValueError("unknown topic")
    try:
        records = list(parse(tag, fetch(tag)))
        status = "ok"
    except Exception as exc:
        records, status = [], type(exc).__name__[:60]
    now = dt.datetime.now(UTC).isoformat()
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        schema(db)
        added = store(db, tag, records)
        db.execute("""INSERT INTO forum_feed_checks VALUES (?,?,?,?,?,?)
            ON CONFLICT(tag) DO UPDATE SET checked=excluded.checked, status=excluded.status,
            succeeded=coalesce(excluded.succeeded,forum_feed_checks.succeeded),
            items=excluded.items,added=excluded.added""",
            (tag, now, now if status=="ok" else None, status, len(records), added))
    return status, len(records), added


def summary(db):
    count, latest = db.execute("SELECT COUNT(*),MAX(published) FROM public_forum_reports").fetchone()
    rows = db.execute("SELECT tag,status,checked,succeeded,items,added FROM forum_feed_checks ORDER BY tag")
    checks = [dict(zip(("topic","status","checked","succeeded","items","added"), row)) for row in rows]
    return dict(publishers=["KrebsOnSecurity","US DOJ"], rss_topics=len(TAGS), releases=len(RELEASES), topics=len(FEEDS), reports=count, latest_publication=latest,
                succeeded=sum(c['status']=='ok' for c in checks), checks=checks)


def worker(path, stop):
    while not stop.is_set():
        for tag in FEEDS:
            if stop.is_set():
                return
            try:
                with closing(sqlite3.connect(path)) as db, db:
                    row=db.execute("SELECT checked,status FROM forum_feed_checks WHERE tag=?", (tag,)).fetchone()
                if row:
                    elapsed=(dt.datetime.now(UTC)-dt.datetime.fromisoformat(row[0])).total_seconds()
                    if 0 <= elapsed < ((604800 if tag in RELEASES else 21600) if row[1]=="ok" else 3600):
                        continue
                print("Public forum feed", tag, *poll(path,tag), flush=True)
            except sqlite3.Error:
                print("Forum store unavailable", flush=True)
            if stop.wait(3):
                return
        stop.wait(900)
