"""Local, resumable public security-news history. No account, joins, invite links or model training."""
import argparse, hashlib, json, os, re, sqlite3, time
from pathlib import Path
from datetime import datetime, timezone
import requests
from atlas_snapshot import channel_list
from public_broadcasts import parse

# Keep news text only. Drop offers, credential dumps, contact details, linked payloads and code.
SKIP = re.compile(r"(?i)password\s*[:=]|private key|seed phrase|api[_ -]?key|bearer\s|access[_ -]?token|"
                  r"@[\w.]{2,}\.[a-z]{2,}:|for sale|combo.?list|stealer logs|buy now|dm me|contact me|"
                  r"(?<!\w)(?:curl|wget|powershell|mshta|cmd\.exe|eval|exec)\s|<script|\.onion\b|"
                  r"[a-z0-9+/]{55,}|t\.me/\+|joinchat/|-----BEGIN")
MASK = re.compile(r"(?i)(?:https?://|www\.|t\.me/)\S+|[\w.+-]+@[\w.-]+|@\w+|"
                  r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b[\da-f]{20,}\b|"
                  r"(?:\+?\d[\s().-]*){9,}|(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?")
def clean(value):
    if len(value)>3500 or SKIP.search(value):
        return ""
    text=" ".join(MASK.sub("[redacted]",value).split())
    if sum(c.isalpha() for c in text.replace("[redacted]",""))<32:
        return ""
    return text[:1600]

def store(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY,day TEXT,topic TEXT,body TEXT,seen TEXT);
      CREATE TABLE IF NOT EXISTS progress(code TEXT PRIMARY KEY,cursor INTEGER,pages INTEGER,
          state TEXT,due REAL,last_check REAL);
      CREATE TABLE IF NOT EXISTS control(k TEXT PRIMARY KEY,v REAL);
      CREATE INDEX IF NOT EXISTS post_time ON posts(seen);
    """)

def request(session,h,before):
    with session.get("https://t.me/s/"+h,params={"before":before} if before else {},
                     allow_redirects=False,stream=True,timeout=(6,18)) as r:
        if r.status_code in (401,403,429):
            delay=r.headers.get("Retry-After","")
            return "paused",max(3600,int(delay) if delay.isdecimal() else 86400),{}
        if r.status_code in (301,302,303,307,308,404,410):return "unavailable",None,{}
        if r.status_code!=200 or 'text/html' not in r.headers.get("Content-Type",""):return "retry",None,{}
        buf=bytearray()
        for chunk in r.iter_content(16384):
            buf.extend(chunk)
            if len(buf)>2500000:return "unavailable",None,{}
        values={}
        def accept(key,day,topic,body):
            text=clean(body)
            if text:values[key]=(day,topic,text)
        _,cursor=parse(buf.decode('utf8','replace'),h,accept)
        if before and cursor and cursor>=before:cursor=None
        return "ok",cursor,values

def run(dest,limit,page_budget,continuous=False):
    handles,_=channel_list(Path(".env"))
    targets={hashlib.sha256(h.encode()).hexdigest():h for h in handles}
    if not targets:raise SystemExit("No public list")
    dest.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(dest,timeout=90)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=90000")
    store(db)
    pause=db.execute("select v from control where k='pause'").fetchone()
    if pause and pause[0]>time.time():raise SystemExit("Cooldown still active")
    with db:
        db.executemany("insert or ignore into progress values(?,NULL,0,'ready',0,0)",[(k,) for k in targets])
    session=requests.Session()
    session.headers["User-Agent"]="RedTracesUniversity/1.1 (public security news)"
    total=db.execute('select count(*) from posts').fetchone()[0]
    print("Public list",len(targets),"saved",total,"goal",limit,flush=True)
    last=0
    errors=0
    for i in range(page_budget):
        if total>=limit:break
        queue=db.execute("""select code,cursor,pages from progress where due<=?
           order by pages,last_check,code""",(time.time(),))
        pair=next((record for record in queue if record[0] in targets),None)
        queue.close()
        if pair is None:
            if not continuous or not targets:break
            time.sleep(300)
            continue
        code,before,pages=pair
        if i and i%50==0:
            active,_=channel_list(Path(".env"))
            targets={hashlib.sha256(h.encode()).hexdigest():h for h in active}
            if code not in targets:continue
        time.sleep(max(0,1.2-(time.monotonic()-last)))
        last=time.monotonic()
        try:state,cursor,values=request(session,targets[code],before)
        except (requests.RequestException,ValueError):state,cursor,values="retry",None,{}
        now=time.time()
        if state=="paused":
            with db:db.execute("insert or replace into control values('pause',?)",(now+cursor,))
            print("Paused on server restriction",flush=True)
            break
        errors=errors+1 if state=="retry" else 0
        stamp=datetime.now(timezone.utc).isoformat()
        with db:
            n=db.total_changes
            db.executemany("insert or ignore into posts values(?,?,?,?,?)",
                [(k,*v,stamp) for k,v in values.items()])
            total+=db.total_changes-n
            if state=='retry':
                db.execute("update progress set due=?,state=?,last_check=? where code=?",(now+1800,state,now,code))
            else:
                due=0 if cursor else now+86400
                db.execute("update progress set cursor=?, pages=pages+1,state=?,due=?,last_check=? where code=?",
                            (cursor,state,due,now,code))
        if (i+1)%25==0 or i==0:print(stamp,"requests",i+1,"total posts",total,flush=True)
        if errors>=5 and errors%5==0:
            if not continuous:break
            wait=min(1800,120*2**min(errors//5-1,4))
            print("Temporary network errors, next attempt in",wait,"seconds",flush=True)
            time.sleep(wait)
            session.close()
            session=requests.Session()
            session.headers["User-Agent"]="RedTracesUniversity/1.1 (public security news)"
    print("Stopped",total,"posts",dict(db.execute("select state,count(*) from progress group by state")),flush=True)
    session.close()
    db.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db",type=Path)
    parser.add_argument("--limit",type=int,default=50000)
    parser.add_argument("--pages",type=int,default=12000)
    parser.add_argument("--continuous",action="store_true",help="Back off on transient network errors and preserve rate limits")
    args=parser.parse_args()
    run(args.db,args.limit,args.pages,args.continuous)
