"""Summarize locally held study archives. Never export posts, IDs, labels by row or digests."""
import csv,io,sys,hashlib,zipfile,unicodedata,json,sqlite3
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone

def canonical(text):
    return ' '.join(unicodedata.normalize('NFKC',text or '').casefold().split())

def verified(path, expected, git=False):
    data=path.read_bytes()
    digest=(hashlib.sha1(f'blob {len(data)}\0'.encode()+data) if git else hashlib.sha256(data)).hexdigest()
    if expected!=digest:raise ValueError('Invalid local study file '+path.name)
    return data

def archive(root):
    csv.field_size_limit(2000000)
    seen=set()
    groups=[]
    def count(stream,platform,field,is_study=False):
        reader=csv.DictReader(io.TextIOWrapper(stream,encoding='utf-8-sig',newline=''))
        ids=set()
        total=distinct=empty=0
        for r in reader:
            if None in r or r.get(field) is None:raise ValueError('Malformed data')
            if is_study:
                key=r['group_id'],r['message_id']
                if not all(key) or key in ids:raise ValueError('Missing or repeated study ID')
                ids.add(key)
            total+=1
            value=canonical(r[field])
            if not value:
                empty+=1
                continue
            digest=hashlib.sha256(value.encode()).digest()
            if digest not in seen:
                seen.add(digest)
                distinct+=1
        groups.append(dict(platform=platform,rows=total,unique=distinct,empty=empty,repeated=total-distinct-empty))
    with zipfile.ZipFile(io.BytesIO(verified(root/'TelePhish.zip','07e7996ce261e403ea2e0e0d480caa7337a12648',True))) as z:
        f=max(z.infolist(),key=lambda i:i.file_size)
        if f.file_size!=164368455:raise ValueError('Unexpected member')
        with z.open(f) as stream:count(stream,'Telegram','message_content',True)
    count(io.BytesIO(verified(root/'telegram-spam-ham.csv','e37aad7084aace8957b0c94d09760db2bb69b6ce2bba12587f3008ad867fc58c')),'Telegram','text')
    count(io.BytesIO(verified(root/'cybattt.csv','d0309914c4d296f4f6884154c1c1a11a34df9ac4b579cbda6ca62d2df87e8e1d')),'X','text')
    if [g['rows'] for g in groups]!=[58209,20348,36080]:raise ValueError('Study count mismatch')
    by=Counter()
    for g in groups:by[g['platform']]+=g['unique']
    return dict(rows=sum(g['rows'] for g in groups),unique=len(seen),by_platform=dict(by),samples=groups)

def public_stats(root):
    from direct_social_counts import pg,mysql
    found=set(pg("""SELECT DISTINCT md5(lower(split_part(url,'/',4))||'/'||(metadata->>'message_id'))
        FROM collected_messages WHERE platform='telegram' AND url ~* '^https?://t.me/[a-z_0-9]+/[0-9]+'
        AND metadata->>'message_id'=split_part(url,'/',5) AND NOT (metadata ? 'provider')
        AND length(trim(raw_text))>0"""))
    found.update(mysql("""SELECT DISTINCT md5(concat(lower(trim(leading '@' from channel)),'/',message_id))
        FROM telegram_leaks_db.leaks WHERE length(trim(text))>0 AND channel IS NOT NULL AND message_id IS NOT NULL"""))
    history=root/'telegram_news.sqlite3'
    if history.exists():
        with sqlite3.connect(history.resolve().as_uri()+'?mode=ro',uri=True) as news:
            found.update(x[0] for x in news.execute('SELECT id FROM posts WHERE length(trim(body))>0'))
        news.close()
    with sqlite3.connect((root/'public_telegram.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('BEGIN')
        if db.execute('pragma quick_check').fetchone()[0]!='ok':raise ValueError('Preview cache integrity')
        checks=dict(db.execute('select status,count(*) from checks group by status'))
        rows=dict(db.execute('select post_key,topic from observations'))
    topics=Counter(t for k,t in rows.items() if k not in found)
    return dict(checked=sum(checks.values()),public_pages=checks.get('ok',0),matched=len(rows),
                overlap=len(rows.keys()&found),extra=sum(topics.values()),topics=dict(topics))

def run(directory):
    result=dict(checked=datetime.now(timezone.utc).isoformat(),archive=archive(directory/'research'),public=public_stats(directory/'social'))
    report=Path('app/collection-counts.json')
    report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))
if __name__=='__main__':run(Path(sys.argv[1]))
