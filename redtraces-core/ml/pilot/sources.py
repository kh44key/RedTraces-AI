"""Read public release schemas and counts without retaining third-party post text.
The CC BY UCI archive is kept in the private workspace for independent review only."""
import csv,json,io,urllib.request,hashlib,datetime,zipfile,sys,collections,concurrent.futures,re
from pathlib import Path
G='https://raw.githubusercontent.com/'
E='PEASEC/msexchange-server-cti-dataset/master/external/SpecializedCySec/'
urls={'cyber':'behzadanksu/cybertweets/master/annotated.csv','exchange':E+'df_train_full.csv',
 'cybattt':'HudaLughbi/CybAttT/main/df_m.csv',
 **{'alert'+i:'PEASEC/CySecAlert/main/twitter-data/labeledtweets'+i+'.json' for i in ['1','2']},
 **{'ann'+str(i):'bigbases/CTI-ANN/main/datasets/'+name+'.csv' for i,name in enumerate(['X-Annotated-Dataset','X-CTI-ANN-Dataset','X-CTI-Entire-Dataset'])},
 'uci':'https://archive.ics.uci.edu/static/public/380/youtube+spam+collection.zip'}
def read(url):
    with urllib.request.urlopen(url,timeout=30) as resp:
        b=resp.read(60_000_000)
        if len(b)>=60_000_000:raise ValueError('size limit')
        return b
def fields(obj):
    return [str(k) for k in obj if re.fullmatch('[a-zA-Z][a-zA-Z _0-9-]{0,45}',str(k))]
def check(k):
    url=urls[k] if k=='uci' else G+urls[k]
    info={'url':url,'retrieved':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        data=read(url)
        info['sha256']=hashlib.sha256(data).hexdigest()
        if k=='uci':
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                info['files']={p:len(list(csv.DictReader(io.StringIO(z.read(p).decode('utf-8-sig'))))) for p in z.namelist() if p.endswith('.csv') and '/' not in p}
            info['rows']=sum(info['files'].values())
            with (out/'uci.zip').open('xb') as f:f.write(data)
        elif k.startswith('alert'):
            obj=json.loads(data)
            rows=list(obj.values()) if isinstance(obj,dict) else obj
            info.update(rows=len(rows),kind=type(obj).__name__,first_type=type(rows[0]).__name__)
            if isinstance(rows[0],dict):
                info['fields']=fields(rows[0])
                for name in info['fields']:
                    if re.search('label|annotat|code|relev|category|class',name,re.I):
                        counts=collections.Counter(str(r.get(name)) for r in rows)
                        if len(counts)<15:info[name]=dict(counts)
            elif len(set(map(str,rows)))<15:info['codes']=dict(collections.Counter(map(str,rows)))
        else:
            s=data.decode('utf-8-sig')
            try: sep=csv.Sniffer().sniff(s[:5000], delimiters=',;\t').delimiter
            except csv.Error:sep=','
            csv.field_size_limit(1_000_000)
            rdr=csv.DictReader(io.StringIO(s),delimiter=sep)
            info.update(fields=fields(rdr.fieldnames),width=len(rdr.fieldnames),separator=sep)
            counts=collections.defaultdict(collections.Counter)
            n=bad=links=0
            for r in rdr:
                n+=1
                bad+=int(None in r or None in r.values())
                for name in info['fields']:
                    if name.lower() in ('label','relevant','annotation','class','cti','is_cti','category','cti_label'):
                        counts[name][r.get(name)]+=1
                links+=bool(re.search('https?://',r.get('text') or ''))
            info.update(rows=n,bad=bad,links=links,labels={name:dict(c) for name,c in counts.items() if len(c)<20})
    except Exception as e:info.update(error=str(e)[:100])
    print(k,{a:b for a,b in info.items() if a not in ('url','retrieved','sha256')},flush=True)
    return k,info
if __name__=='__main__':
    out=Path(sys.argv[1])
    with (out/'release.json').open('x') as f,concurrent.futures.ThreadPoolExecutor(3) as pool:
        json.dump(dict(pool.map(check,urls)),f,indent=2)
