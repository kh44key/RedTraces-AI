"""Local, non-ML archive of public cybersecurity publisher posts from Bluesky.

No search, login, replies, user discovery, media downloads or linked page fetches.
Use a new folder for a new snapshot. Reuse it to continue a partial snapshot.
"""
import argparse
import concurrent.futures
import json
import re
import sqlite3
import threading
from pathlib import Path

import requests


FEED = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"
PUBLISHERS = (
    "bleepingcomputer.com", "helpnetsecurity.com", "therecordmedia.bsky.social",
    "cybernews.bsky.social", "darkreading.bsky.social", "ncsc.gov.uk",
    "cyberscoop.bsky.social", "cybersecuritynews.bsky.social",
    "malwarebytes.com", "sansisc.bsky.social",
    "arstechnica.com", "theregister.com", "eff.org",
    "msrc.microsoft.com", "securitylab.github.com", "talosintelligence.com",
    "wired.com", "techcrunch.com", "theverge.com", "engadget.com", "gizmodo.com",
    "krebsonsecurity.com", "securityweek.com", "databreaches.net",
    "securityaffairs.com", "thehackernews.com", "cisa.gov", "rapid7.com",
    "welivesecurity.com", "cert.europa.eu", "certbund.de", "isc.sans.edu",
    "proofpoint.com", "eset.com", "ncsc.nl", "cloudflare.com", "arcticwolf.com",
    "troyhunt.com", "grahamcluley.com", "securityboulevard.com",
    "techmeme.com", "404media.co", "theregister.bsky.social", "heise.de",
)
ADDITIONAL_TECH = {"wired.com", "techcrunch.com", "theverge.com", "engadget.com", "gizmodo.com"}
GENERAL_NEWS = {"arstechnica.com", "theregister.com", "eff.org", "techmeme.com",
                "404media.co", "theregister.bsky.social", "heise.de", "cloudflare.com"} | ADDITIONAL_TECH
SECURITY_CONTEXT = re.compile(r"\b(?:vulnerabilit\w+|CVE-\d+|security (?:advisory|update|patch|flaw|incident|alert|bug)"
                              r"|ransomware|malware|phishing|spyware|DDoS|data (?:breach\w*|leak\w*)|backdoor\w*"
                              r"|zero[- ]day|botnet\w*|cyber[- ]?(?:attack|crime|threat|incident)\w*|infostealer\w*"
                              r"|threat actor\w*|credential theft|account takeover|hack(?:ed|ers?))\b",re.I)
TOPIC = re.compile(r"\b(?:vulnerabilit\w+|CVE-\d{4}-\d+|security (?:advisory|update|patch|flaw|incident|alert)"
                   r"|data (?:breach\w*|leak\w*)|ransomware|malware|breach\w*|phishing|intrusion\w*|spyware"
                   r"|cyber[- ]?(?:attack|crime|threat|espionage|incident)\w*|zero[- ]day|backdoor\w*"
                   r"|botnet\w*|infostealer\w*|DDoS|credential theft|account takeover|hack(?:ing|ed|ers?)"
                   r"|threat actor\w*|scams?|patch(?:ed|es)?|exploit\w*|trojans?|extortion|social engineering"
                   r"|data theft|supply.chain attack\w*|security bug\w*|identity theft|malicious|fraud)\b",re.I)
PRIVATE = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:\+?[0-9][ ()-]*){10,}|(?<!\w)@[\w.-]+",re.I)
LINK = re.compile(r"https?://\S+",re.I)
STOP = threading.Event()
LOCK = threading.Lock()
LOG = threading.Lock()


def parse(item, handle):
    p = item.get("post") or {}
    a = p.get("author") or {}
    rec = p.get("record") or {}
    uri = p.get("uri","")
    key = uri.rsplit("/",1)[-1]
    if (item.get("reason") or item.get("reply") or rec.get("reply") or p.get("labels")
            or a.get("handle","").lower()!=handle or not a.get("did")
            or rec.get("$type")!="app.bsky.feed.post" or not rec.get("createdAt")
            or uri!="at://"+a["did"]+"/app.bsky.feed.post/"+key
            or not re.fullmatch(r"[a-z0-9]{13}",key)):
        return
    body = " ".join(LINK.sub("",rec.get("text") or "").split())
    if len(body)<25 or not TOPIC.search(body):
        return
    if handle in GENERAL_NEWS and not SECURITY_CONTEXT.search(body):
        return
    text = PRIVATE.sub("[redacted]",body)
    return uri,handle,rec["createdAt"],text,"https://bsky.app/profile/"+handle+"/post/"+key


def collect(folder,handle):
    conn = sqlite3.connect(folder/"publisher_posts.sqlite3",timeout=30)
    client = requests.Session()
    client.headers.update({"User-Agent":"RedTracesUniversity/1.0 (public cybersecurity news reader)"})
    try:
        progress = conn.execute("SELECT cursor,pages,complete FROM progress WHERE handle=?",(handle,)).fetchone()
        cursor,pages,complete = progress or (None,0,False)
        if complete:
            return
        # For mixed-topic tech publishers, include only the recent security subset.
        while pages<(20 if handle in ADDITIONAL_TECH else 240) and not STOP.is_set():
            params={"actor":handle,"filter":"posts_no_replies","limit":100}
            if cursor:
                params["cursor"]=cursor
            for attempt in range(3):
                with LOCK:
                    if STOP.wait(0.75):
                        return
                try:
                    res=client.get(FEED,params=params,timeout=(8,20),allow_redirects=False)
                    if res.status_code==429:
                        STOP.set()
                        print("HTTP 429. All publisher collection paused.",flush=True)
                        return
                    if res.status_code!=200:
                        if 400<=res.status_code<500:
                            print(handle,"HTTP",res.status_code,flush=True)
                            return
                        raise requests.ConnectionError()
                    result=res.json()
                    if not isinstance(result.get("feed"),list):
                        raise ValueError("Unexpected response")
                    break
                except (requests.RequestException,ValueError) as err:
                    if attempt==2:
                        print(handle,type(err).__name__,"checkpoint preserved",flush=True)
                        return
                    if STOP.wait(3*(attempt+1)):
                        return
            rows=[row for item in result["feed"] if (row:=parse(item,handle))]
            after=result.get("cursor")
            if after and after==cursor:
                print(handle,"cursor stalled",flush=True)
                return
            pages+=1
            with conn:
                conn.executemany("INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?)",rows)
                conn.execute("INSERT OR REPLACE INTO progress VALUES (?,?,?,?)",(handle,after,pages,not after))
            if not after or pages%10==0:
                with LOG:
                    n=conn.execute("SELECT count(*) FROM posts WHERE handle=?",(handle,)).fetchone()[0]
                    print(handle,pages,n,"complete" if not after else "active",flush=True)
            if not after:
                return
            cursor=after
    finally:
        conn.close()
        client.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    args.folder.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(args.folder/"publisher_posts.sqlite3") as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS posts(uri TEXT PRIMARY KEY,handle TEXT,
            created_at TEXT,body TEXT,source_url TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS progress(handle TEXT PRIMARY KEY,cursor TEXT,pages INTEGER,complete INTEGER);""")
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda h:collect(args.folder,h),PUBLISHERS))
        print(json.dumps(dict(db.execute("SELECT handle,count(*) FROM posts GROUP BY handle"))))
        print("Unique posts, distinct cleaned text",db.execute("SELECT count(*),count(DISTINCT body) FROM posts").fetchone())
        print("Complete publishers",db.execute("SELECT count(*) FROM progress WHERE complete").fetchone()[0])
        print("Database check",db.execute("PRAGMA quick_check").fetchone()[0])
    db.close()


if __name__=="__main__":
    main()
