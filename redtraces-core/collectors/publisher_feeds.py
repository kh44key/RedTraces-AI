"""Import publisher headlines and defensive advisory references. No training labels or private feeds."""
import argparse
import asyncio
from collections import Counter
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit,urlunsplit
from urllib.request import urlopen,Request
import uuid
from xml.etree import ElementTree as ET

FEEDS = {
    "kev": ("https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json","www.cisa.gov"),
    "msrc": ("https://api.msrc.microsoft.com/update-guide/rss","msrc.microsoft.com"),
    "cert": ("https://www.cisa.gov/cybersecurity-advisories/all.xml","www.cisa.gov"),
    "bleeping": ("https://www.bleepingcomputer.com/feed/","www.bleepingcomputer.com"),
    "hackernews": ("https://feeds.feedburner.com/TheHackersNews","thehackernews.com"),
}
LIMIT=24_000_000
CVE=re.compile(r"CVE-\d{4}-\d{4,9}")


def items(feed,body):
    if not body or len(body)>LIMIT:
        raise ValueError("Invalid feed size")
    if feed=="kev":
        catalog=json.loads(body)
        if catalog["count"]!=len(catalog["vulnerabilities"]):
            raise ValueError("Unexpected KEV count")
        for x in catalog["vulnerabilities"]:
            cve=x["cveID"]
            if not CVE.fullmatch(cve):
                continue
            day=date.fromisoformat(x["dateAdded"])
            yield (f"https://www.cisa.gov/known-exploited-vulnerabilities-catalog?search_api_fulltext={cve}",
                   f"{cve} — {x['vulnerabilityName']}",datetime(day.year,day.month,day.day,tzinfo=timezone.utc),
                   dict(cve_id=cve,record_type="vulnerability_advisory",date_basis="kev_date_added",
                        required_action=x["requiredAction"][:500],catalog_version=catalog["catalogVersion"]))
        return
    if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper() or b"\0" in body:
        raise ValueError("Unsafe XML")
    entries=ET.fromstring(body).findall("./channel/item")
    if not entries:
        raise ValueError("Empty RSS")
    for post in entries:
        name=html.unescape(post.findtext("title","")).strip()
        link=urlsplit(post.findtext("link","").strip())
        if (link.scheme!="https" or link.netloc!=FEEDS[feed][1] or not link.path.startswith("/")
                or len(link.path)>3000 or any(c in link.path for c in "\r\n\\")):
            continue
        url=urlunsplit(("https",link.netloc,link.path,"",""))
        if not name or re.search(r"(?i)\b(sponsored|webinar|black friday|coupon|deals?)\b",name):
            continue
        try:
            posted=parsedate_to_datetime(post.findtext("pubDate",""))
        except (ValueError,TypeError):
            continue
        if not posted or posted.tzinfo is None:
            continue
        info=dict(record_type="advisory_headline" if feed=="cert" else "news_headline",date_basis="publisher")
        if feed=="msrc":
            cve=link.path.rsplit("/",1)[-1]
            if not CVE.fullmatch(cve):
                continue
            info.update(cve_id=cve,record_type="vulnerability_advisory")
        yield url,name,posted.astimezone(timezone.utc),info


def prepare(feed,body,allow_prefix=False):
    now=datetime.now(timezone.utc)
    digest=hashlib.sha256(body).hexdigest()
    rows={}
    partial=False
    if feed=="msrc" and allow_prefix and not body.strip().endswith(b"</rss>"):
        end=body.rfind(b"</item>")
        if end<0:
            raise ValueError("Missing complete items")
        body=body[:end+len(b"</item>")]+b"</channel></rss>"
        partial=True
    for url,name,posted,extra in items(feed,body):
        if posted>now or posted.year<1999:
            continue
        text=" ".join(name.split())[:500]
        if len(text)<10 or "<" in text or ">" in text:
            continue
        meta=dict(provider="publisher_feed",feed=feed,feed_sha256=digest,partial_snapshot=partial,feed_url=FEEDS[feed][0],
                  source_reference=url,published_at=posted.isoformat(),training_eligible=False,**extra)
        if url not in rows or posted>rows[url]["posted_at"]:
            rows[url]=dict(id=uuid.uuid5(uuid.NAMESPACE_URL,"redtraces:publisher:"+url),
                           source=FEEDS[feed][1],platform="autodiscovery",raw_text=text,url=url,
                           posted_at=posted,collected_at=now,metadata_=meta,attachments=[])
    return list(rows.values())


async def apply(rows):
    from common.db import AsyncSessionFactory,engine
    from common.ioc import enrich_metadata
    from common.models import CollectedMessage as Message
    from sqlalchemy import select,text
    totals=Counter()
    try:
        async with AsyncSessionFactory.begin() as db:
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('redtraces:publisher-feed'))"))
            for start in range(0,len(rows),300):
                page=rows[start:start+300]
                known=set((await db.scalars(select(Message.url).where(
                    Message.platform=="autodiscovery",Message.url.in_([r["url"] for r in page])))).all())
                for r in page:
                    if r["url"] in known:
                        continue
                    r["metadata_"]=enrich_metadata(r["metadata_"],r["raw_text"])
                    db.add(Message(**r))
                    totals[r["metadata_"]["feed"]]+=1
                    known.add(r["url"])
    finally:
        await engine.dispose()
    return totals


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("feeds",nargs="+",choices=FEEDS)
    cli.add_argument("--local",type=Path,help="Read trusted HTTPS snapshots from this directory")
    cli.add_argument("--msrc-prefix",action="store_true",help="Only complete items from a partial local MSRC snapshot")
    cli.add_argument("--apply",action="store_true",help="Append unseen URLs in one transaction")
    cli.add_argument("--watch",action="store_true",help="Poll only the configured public HTTPS feeds every six hours")
    args=cli.parse_args()
    if args.watch:
        if args.local or not args.apply:
            cli.error("Use --watch with --apply and remote publisher feeds")
        while True:
            for feed in dict.fromkeys(args.feeds):
                try:
                    with urlopen(Request(FEEDS[feed][0],headers={"User-Agent":"RedTraces-CTI/1.0"}),timeout=45) as r:
                        if urlsplit(r.geturl()).scheme!="https":
                            raise ValueError("Expected HTTPS")
                        batch=prepare(feed,r.read(LIMIT+1))
                    counts=asyncio.run(apply(batch))
                    print(feed,"received",len(batch),"new",sum(counts.values()),flush=True)
                except Exception as exc:
                    print(feed,"skipped",type(exc).__name__,flush=True)
                time.sleep(10)
            time.sleep(21600)
    rows=[]
    for feed in dict.fromkeys(args.feeds):
        if args.local:
            body=(args.local/(feed+(".json" if feed=="kev" else ".xml"))).read_bytes()
        else:
            with urlopen(Request(FEEDS[feed][0],headers={"User-Agent":"RedTraces-CTI/1.0"}),timeout=45) as r:
                if urlsplit(r.geturl()).scheme!="https":
                    raise ValueError("Expected HTTPS")
                body=r.read(LIMIT+1)
        batch=prepare(feed,body,bool(args.local and args.msrc_prefix))
        if not batch:
            raise ValueError("No valid records for "+feed)
        print(feed,len(batch),"partial" if batch[0]["metadata_"]["partial_snapshot"] else "complete",hashlib.sha256(body).hexdigest())
        rows.extend(batch)
    if args.apply:
        print("New records",dict(asyncio.run(apply(rows))))


if __name__=="__main__":
    main()
