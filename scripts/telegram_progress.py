"""Join direct Telegram IDs locally. Publish only aggregates, atomically, to the dashboard."""
from pathlib import Path
import argparse, json, sqlite3, time
from datetime import datetime, timezone
from direct_social_counts import mysql,pg
from security_topics import TERMS, LINK
from collections import Counter

def stored_topics():
    """Local SQL text stays in this process. No message or source names are published."""
    rows=pg("""SELECT md5(lower(split_part(url,'/',4))||'/'||(metadata->>'message_id')),
      encode(convert_to(left(raw_text,3500),'UTF8'),'hex') FROM collected_messages
      WHERE platform='telegram' AND url ~* '^https?://t.me/[a-z_0-9]+/[0-9]+'
      AND metadata->>'message_id'=split_part(url,'/',5) AND NOT (metadata ? 'provider')
      AND length(trim(raw_text))>0""")
    other=mysql("""SELECT md5(concat(lower(trim(leading '@' from channel)),'/',message_id)),hex(left(text,3500))
        FROM telegram_leaks_db.leaks WHERE length(trim(text))>0 AND channel IS NOT NULL AND message_id IS NOT NULL""")
    for batch,sep in [(rows,'|'),(other,'\t')]:
        for row in batch:
            key,body=row.split(sep,1)
            yield key,bytes.fromhex(body).decode('utf8','replace')

def keyword_summary(directory,cache):
    totals=Counter()
    seen=set()
    def count(key,body):
        if key in seen:return
        seen.add(key)
        if key not in cache:
            value=LINK.sub(' ',body)
            cache[key]=tuple(term for term,rx in TERMS if rx.search(value))
        totals.update(cache[key])
    for key,body in stored_topics():count(key,body)
    db=sqlite3.connect((directory/'telegram_news.sqlite3').resolve().as_uri()+'?mode=ro',uri=True,timeout=15)
    try:
        rows=db.execute("SELECT id,body FROM posts WHERE length(trim(body))>0").fetchall()
    finally:db.close()
    for key,body in rows:count(key,body)
    return {term:totals[term] for term,_ in TERMS},len(seen)

def existing():
    keys=set(pg("""SELECT DISTINCT md5(lower(split_part(url,'/',4))||'/'||(metadata->>'message_id'))
        FROM collected_messages WHERE platform='telegram' AND url ~* '^https?://t.me/[a-z_0-9]+/[0-9]+'
        AND metadata->>'message_id'=split_part(url,'/',5) AND NOT (metadata ? 'provider')
        AND length(trim(raw_text))>0"""))
    keys.update(mysql("""SELECT DISTINCT md5(concat(lower(trim(leading '@' from channel)),'/',message_id))
        FROM telegram_leaks_db.leaks WHERE length(trim(text))>0 AND channel IS NOT NULL AND message_id IS NOT NULL"""))
    return keys

def stats(directory,keys=None):
    if keys is None:keys=existing()
    db=sqlite3.connect((directory/'telegram_news.sqlite3').resolve().as_uri()+'?mode=ro',uri=True,timeout=12)
    try:
        db.execute("BEGIN")
        rows={r[0] for r in db.execute('SELECT id FROM posts WHERE length(trim(body))>0')}
        n,pages,available,active=db.execute("""SELECT count(*),coalesce(sum(pages),0),
            coalesce(sum(state='ok'),0),count(cursor) FROM progress WHERE pages>0""").fetchone()
        distinct=db.execute('SELECT count(DISTINCT body) FROM posts WHERE length(trim(body))>0').fetchone()[0]
        last=db.execute('SELECT max(last_check) FROM progress').fetchone()[0]
        paused=db.execute("SELECT v FROM control WHERE k='pause'").fetchone()
    finally:db.close()
    previews=directory/'public_telegram.sqlite3'
    previous=0
    if previews.is_file():
        with sqlite3.connect(previews.resolve().as_uri()+'?mode=ro',uri=True) as con:
            previous=len({r[0] for r in con.execute('SELECT post_key FROM observations')}-keys-rows)
        con.close()
    return dict(checked=datetime.now(timezone.utc).isoformat(),goal=50000,telegram=len(keys|rows),
        database=len(keys),history=len(rows),overlap=len(rows&keys),extra=len(rows-keys),
        distinct_history_text=distinct,handles=n,available=available,history_cursors=active,
        pages=pages,metadata_only=previous,last_check=last,paused=bool(paused and paused[0]>time.time()))

def include_history(social,path):
    if not (path/'telegram_news.sqlite3').exists():return
    progress=stats(path)
    progress['keywords'],progress['keyword_rows']=keyword_summary(path,{})
    social['telegram_history']=progress
    social['by_platform']['telegram']=progress['telegram']
    social['posts_and_comments']=sum(social['by_platform'].values())
    social['remaining_to_100000']=max(0,100000-social['posts_and_comments'])
    social['basis']+=' Public history uses the same channel and post key. SQL insertion counts exclude that history.'

def publish(folder,watch):
    out=Path('outputs/dashboard-static/telegram-progress.json')
    out.parent.mkdir(exist_ok=True,parents=True)
    cache={}
    while True:
        try:
            report=stats(folder)
            report['keywords'],report['keyword_rows']=keyword_summary(folder,cache)
            temp=out.with_suffix('.new')
            temp.write_text(json.dumps(report)+'\n',encoding='ascii')
            temp.replace(out)
            print(report['checked'],report['telegram'],report['extra'],report['overlap'],flush=True)
            if not watch or report['paused'] or time.time()-(report['last_check'] or 0)>7200:break
        except Exception as exc:
            if not watch:raise
            print("Refresh unavailable",type(exc).__name__,flush=True)
            if out.exists() and time.time()-out.stat().st_mtime>900:break
        time.sleep(65)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    p.add_argument('--watch',action='store_true')
    args=p.parse_args()
    publish(args.directory,args.watch)
