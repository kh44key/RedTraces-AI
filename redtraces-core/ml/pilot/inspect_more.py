"""Additional codebook / field audits. Persist counts, never post IDs or text."""
from .sources import G,read,urls,E,fields
import pathlib,sys,hashlib,csv,io,json,concurrent.futures,collections,zipfile,re
from .commonio import dump
out=pathlib.Path(sys.argv[1])
def probe(k):
    url=more[k]
    r={'url':url}
    try:
        b=read(url)
        r.update(sha256=hashlib.sha256(b).hexdigest(),size=len(b))
        if k=='cybattt':
            rows=list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
            r['labels']={name:dict(c) for name in rows[0] if name!='text' and len(c:=collections.Counter(x[name] for x in rows))<20}
            r['unique_text']=len({x['text'] for x in rows})
            r['empty']=sum(not x['text'].strip() for x in rows)
        elif k=='alert':
            z=zipfile.ZipFile(io.BytesIO(b))
            r['license']=[n for n in z.namelist() if 'license' in n.lower()][:6]
            code=[]
            for n in z.namelist():
                if n.endswith('.java'):
                    for l in z.read(n).decode('utf8','replace').splitlines():
                        if re.search(r'(?i)(relevant|irrelevant|unrelated|label.*[1-5]|[1-5].*label|enum.*label|[1-5].*security)',l) and len(l)<175:code.append(n.split('/')[-1]+':'+l.strip())
            (out/'codebook.txt').write_text('\n'.join(code),encoding='utf8')
        elif k.startswith('twe'):
            obj=json.loads(b)
            r['rows']=len(obj)
            first=next(iter(obj.values())) if isinstance(obj,dict) else obj[0]
            r['schema']=fields(first) if isinstance(first,dict) else type(first).__name__
        elif k.startswith('ex'):
            rows=list(csv.DictReader(io.StringIO(b.decode('utf8'))))
            r.update(rows=len(rows),labels=dict(collections.Counter(x['label'] for x in rows)))
        elif k=='phish':
            r['paths']=list(set(re.findall(r'/phishing-corpus/(?:blob|tree)/[^"/]+/data/([\w.-]+)',b.decode())))[:20]
        elif k=='sev':r['visible']=True
    except Exception as e:r['error']=str(e)[:110]
    print(k,{a:c for a,c in r.items() if a not in ('sha256','url')},flush=True)
    return k,r
more={'cybattt':G+urls['cybattt'],'alert':'https://codeload.github.com/PEASEC/CySecAlert/zip/refs/heads/main','phish':'https://github.com/sergej-schultenkaemper/phishing-corpus/tree/main/data','sev':'https://github.com/viczong/cybersecurity_threat_severity_analysis',**{'twe'+i:G+'jiancui-research/tweezers/main/data/20240'+i+'_tweets_eval.json' for i in '12'},**{'ex'+i:G+E+'df_'+i+'.csv' for i in ('test','val','validation','dev')}}
with concurrent.futures.ThreadPoolExecutor(3) as pool:dump(out/'more.json',dict(pool.map(probe,more)))
