"""Independent export of frozen truth. No predictions are read by this module."""
import sys,json,csv,io,gzip,urllib.request,hashlib,re,unicodedata,time
from pathlib import Path
from collections import defaultdict,Counter
from ml.social_dataset import normalize,SRC
from ml.pilot.commonio import sha,dump,table
from ml.pilot.starter import digest

def canonical(t):return re.sub(r'\W+',' ',t.casefold()).strip()
def released(prev):
    spec=json.loads((prev/'release.json').read_text())['cyber']
    if spec['sha256']!='5554b3592b58b5ea2c1d81531f9d951b6aa190c25bc69695d5d3adf78f19d4e2':raise ValueError('Check release fingerprint')
    for attempt in range(3):
        try:
            with urllib.request.urlopen('https://raw.githubusercontent.com/behzadanksu/cybertweets/master/annotated.csv',timeout=55) as f:
                body=f.read(20_000_000)
            if hashlib.sha256(body).hexdigest()!=spec['sha256']:raise ValueError('Release changed')
            return {r['id']:r for r in csv.DictReader(io.StringIO(body.decode('utf-8-sig')))}
        except OSError:
            if attempt==2:raise
            time.sleep(2)
def export(root,prev,out):
    src_hash=sha(SRC)
    if src_hash!=json.loads((root/'audit.json').read_text())['source_sha256']:raise ValueError('Wrong local source')
    raw=released(prev)
    groups=defaultdict(list);mapped=Counter()
    def reduced(t):return ' '.join(unicodedata.normalize('NFKC',t).lower().split())
    with SRC.open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            if row['quality_tier']!='externally_annotated_tweet':continue
            r=raw[row['doc_id']]
            c=r['annotation']
            if c not in ('threat','business','irrelevant') or int(c=='threat')!=int(row['label']) or reduced(row['text'])!=reduced(r['text']):raise ValueError('Mapping mismatch')
            mapped[c]+=1
            text=normalize(row['text'])
            groups[canonical(text)].append((row['split'],text,int(row['label']),c,digest('redtraces-cti-v6/'+row['doc_id'])))
    tr=[];va=[];test_count=0;skipped=0;contradictions=0
    for k,rs in groups.items():
        train=[r for r in rs if r[0]=='train']
        if len({r[2] for r in train})>1:contradictions+=1
        if k and len(train)==len(rs) and len({r[2] for r in train})==1:tr.append(train[0])
        test_count+=sum(r[0]=='test' for r in rs)
        current=[r for r in rs if r[0]=='validation']
        if any(r[0]=='test' for r in rs):skipped+=len(current)
        else:va.extend(current)
    path=root/'social_v2.jsonl.gz'
    if sha(path)!=json.loads((prev/'environment.json').read_text())['input_sha256']:raise ValueError('Wrong data')
    with gzip.open(path,'rt',encoding='utf8') as f:rows=[json.loads(s) for s in f]
    held={canonical(r['text']) for r in rows if r['split']=='test'}
    for name,records in [('train',tr),('validation',va)]:
        expected=[(r['text'],r['label']) for r in rows if r['split']==name and (name=='train' or canonical(r['text']) not in held)]
        if [(r[1],r[2]) for r in records]!=expected:raise ValueError('Split order mismatch')
        if len({r[-1] for r in records})!=len(records):raise ValueError('Repeated source ID')
    flags=[dict(id=i,label=y,business=int(c=='business'),short=int(len(t)<80)) for s,t,y,c,i in va]
    table(out/'helper/validation.csv',flags)
    audit=dict(train=len(tr),validation=len(va),test=test_count,skipped_preexisting=skipped,training_conflicts_before_filter=contradictions,
        train_groups=Counter(r[3] for r in tr),validation_groups=Counter(r[3] for r in va),mapped=mapped,
        dataset_sha256=sha(path),original_sha256=src_hash,validation_sha256=sha(out/'helper/validation.csv'),
        ordered_text_sha256=digest(json.dumps([r[1] for r in va],ensure_ascii=False)))
    dump(out/'reference.json',audit)
    print(audit)
if __name__=='__main__':export(*map(Path,sys.argv[1:]))
