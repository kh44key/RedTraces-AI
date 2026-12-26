"""Local, resumable public channel statistics for the approved list.

Reads only Telegram's public preview pages, without cookies, joins, media or
linked targets. Never saves message text, handles, tokens, links or authors.
This material is excluded from model training and evaluation.
"""
import hashlib,sqlite3,re,sys,time,threading,concurrent.futures,os
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
import requests
from bs4 import BeautifulSoup
from atlas_snapshot import channel_list
from security_topics import topic as classify_topic

TOPICS={
    'Ransomware': r'\bransomware\b|вымогател',
    'Phishing': r'\b(?:phishing|smishing|vishing)\b|фишинг',
    'Vulnerabilities': r'\bcve-\d{4}-\d+|\b(?:vulnerabilit\w*|zero.day|security patch|security bulletin|advisory)\b|уязвим',
    'Incidents': r'\b(?:data leak|data breach|breached|cyber.attack|ddos|cyberattack|compromised)\b|утечк',
    'Malware': r'\b(?:malware|infostealer|spyware|botnet|trojan|rootkit)\b|вредонос',
    'Security': r'\b(?:cybersecurity|cyber security|infosec|threat intelligence|threat actor|cyber threat|incident response|data protection|threat hunting)\b|кибербезопасн',
}
PATTERNS=[(name,re.compile(pattern,re.I)) for name,pattern in TOPICS.items()]
stop=threading.Event()
pace=threading.Lock()
def parse(body,handle,on_match=None):
    doc=BeautifulSoup(body,'lxml')
    result={}
    for node in doc.select('.tgme_widget_message[data-post]'):
        name,_,key=node['data-post'].partition('/')
        if name.casefold()!=handle or not re.fullmatch('[0-9]{1,15}',key):continue
        text=node.select_one('.tgme_widget_message_text')
        date=node.select_one('time[datetime]')
        if not text or not date:continue
        value=' '.join(text.stripped_strings).strip()
        if not value:continue
        try:day=datetime.fromisoformat(date['datetime'].replace('Z','+00:00')).date().isoformat()
        except ValueError:continue
        topic=classify_topic(value,PATTERNS)
        if not topic:continue
        fingerprint=hashlib.md5((handle+'/'+key).encode()).hexdigest()
        result[fingerprint]=(day,topic,len(value))
        if on_match is not None:
            on_match(fingerprint,day,topic,value)
    before=None
    for link in doc.select('a.tme_messages_more[href]'):
        parts=re.fullmatch(r'(?:https://t\.me)?/s/([a-zA-Z0-9_]+)\?before=([1-9][0-9]{0,14})',link['href'])
        if parts and parts[1].casefold()==handle:
            before=int(parts[2])
            break
    return result,before

def collect(path,history=False):
    handles,_=channel_list(Path('.env'))
    db=sqlite3.connect(path)
    db.executescript("""CREATE TABLE IF NOT EXISTS observations(post_key TEXT PRIMARY KEY,day TEXT,topic TEXT,characters INTEGER,seen TEXT);
    CREATE TABLE IF NOT EXISTS checks(code TEXT PRIMARY KEY,checked TEXT,status TEXT,n INTEGER);""")
    now=datetime.now(timezone.utc).isoformat()
    done={r[0] for r in db.execute("SELECT code FROM checks WHERE datetime(checked)>=datetime('now','-12 hours') AND status IN ('ok','no_preview')")}
    queue=[(h,hashlib.sha256(h.encode()).hexdigest()) for h in handles]
    if history:
        ready={r[0] for r in db.execute("SELECT code FROM checks WHERE status='ok' AND n>=3")}
        queue=[t for t in queue if t[1] in ready]
    else:
        queue=[t for t in queue if t[1] not in done]
    def fetch_page(h,code,before):
        with pace:
            if stop.wait(1.05):return None
        try:
            with requests.get('https://t.me/s/'+h,params={'before':before} if before else {},headers={'User-Agent':'RedTracesUniversity/1.0 (public channel statistics)'},allow_redirects=False,timeout=(5,12),stream=True) as resp:
                if resp.status_code in (429,403,401):
                    stop.set()
                    return code,'limited',{}
                if resp.status_code in (301,302,404):return code,'no_preview',{}
                if resp.status_code!=200:return code,'network',{}
                chunks=bytearray()
                for block in resp.iter_content(16384):
                    chunks.extend(block)
                    if len(chunks)>2500000:return code,'size',{}
            return code,'ok',parse(chunks.decode('utf-8','replace'),h)
        except requests.RequestException:return code,'network',{}
    stats=Counter()
    def fetch(pair):
        h,code=pair
        cursor=None
        items={}
        for _ in range(4 if history else 1):
            data=fetch_page(h,code,cursor)
            if not data or data[1]!='ok':
                return (code,'ok',items) if items else data
            values,next_id=data[2]
            items.update(values)
            if not next_id or not values or (cursor and next_id>=cursor):break
            cursor=next_id
        return code,'ok',items
    print('Public channels',len(handles),'pending',len(queue))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for item in pool.map(fetch,queue):
            if item is None:continue
            code,status,values=item
            stats[status]+=1
            with db:
                db.executemany('INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?)',[(k,*v,now) for k,v in values.items()])
                if not history or status=='ok':
                    db.execute('INSERT OR REPLACE INTO checks VALUES(?,?,?,?)',(code,now,status,len(values)))
            if sum(stats.values())%30==0:print(dict(stats),db.execute('SELECT count(*) FROM observations').fetchone()[0])
    print('End',dict(stats),'total',db.execute('SELECT count(*) FROM observations').fetchone()[0],'integrity',db.execute('pragma quick_check').fetchone()[0])
    db.close()
if __name__=='__main__':collect(Path(sys.argv[1]),'--history' in sys.argv)
