"""Ephemeral human-field reconciliation. Never save tweet text or identifiers."""
import csv,json,sys,io,re,unicodedata,collections,zipfile,concurrent.futures
from pathlib import Path
from .sources import read,urls,G,E,fields
from .commonio import dump
def decode(u):return read(u).decode('utf-8-sig')
def rows(u):return list(csv.DictReader(io.StringIO(decode(u))))
def audit(name):
    try:
        if name=='cyber':
            def norm(t):return ' '.join(unicodedata.normalize('NFKC',t).lower().split())
            data=rows(G+urls[name])
            by={x['id']:x for x in data}
            seen=collections.Counter()
            with Path('datasets/combined-relevance-v1/redtraces_combined_relevance.csv').open(encoding='utf8') as f:
                for x in csv.DictReader(f):
                    if x['quality_tier']!='externally_annotated_tweet':continue
                    raw=by.get(x['doc_id'])
                    if not raw:seen['unlinked']+=1;continue
                    if norm(raw['text'])!=norm(x['text']):seen['changed']+=1
                    label=raw['annotation']
                    seen[label]+=1
                    if label=='unknown' or int(label=='threat')!=int(x['label']):seen['mismatch']+=1
            return name,dict(verified=seen,distinct_ids=len(by),input=len(data))
        if name=='tweezers':
            results=[]
            for k in '12':
                lines=decode(G+'jiancui-research/tweezers/main/data/20240'+k+'_tweets_eval.json').splitlines()
                records=[json.loads(line) for line in lines if line.strip()]
                d=records[0]
                results.append(dict(n=len(records),kind=type(d).__name__,fields={k:type(d[k]).__name__ for k in fields(d)} if isinstance(d,dict) else len(d),lengths={k:sum(len(a.get(k,[])) for a in records) for k in fields(d) if isinstance(d[k],list)} if isinstance(d,dict) else {}))
            return name,results
        if name=='exchange':
            data=rows(G+E+'df_dev_full.csv')
            return name,dict(n=len(data),counts=collections.Counter(x['label'] for x in data))
        if name=='alerts':
            z=zipfile.ZipFile(io.BytesIO(read('https://codeload.github.com/PEASEC/CySecAlert/zip/refs/heads/main')))
            c=[]
            for p in z.namelist():
                if p.endswith('.java'):
                    lines=z.read(p).decode('utf8','replace').splitlines()
                    for i,x in enumerate(lines):
                        if re.search(r'(?:equals\("[1-5]"\)|case "[1-5]"|case [1-5]:|[1-5][.:] (?:.*?relevant|.*?security)|[Ii]rrelevant.{0,20}1|label = "[1-5]")',x) and len(x)<180:
                            c.append(p.split('/')[-1]+':'+''.join(l.strip() for l in lines[max(0,i-1):i+3])[:240])
            (dest/'mapping.txt').write_text('\n'.join(c),encoding='utf8')
            return name,len(c)
        if name=='phish':
            # Inspect JSON schema only. No images or posts are stored.
            src=json.loads(decode(G+'sergej-schultenkaemper/phishing-corpus/main/data/reddit.json'))
            one=(src[0] if isinstance(src,list) else next(iter(src.values())))
            return name,dict(n=len(src),keys=fields(one) if isinstance(one,dict) else type(one).__name__)
    except Exception as e:return name,dict(error=str(e)[:100])
if __name__=='__main__':
    dest=Path(sys.argv[1])
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        result=dict(pool.map(audit,['alerts','tweezers','exchange','cyber','phish']))
    dump(dest/'reconciliation.json',result)
    print(result)
