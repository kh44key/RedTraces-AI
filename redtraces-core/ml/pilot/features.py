"""Offline feature replay for the four frozen v4 components. No model fitting."""
from pathlib import Path
import re,sys,json,hashlib,html,unicodedata,time,importlib.metadata as md
import numpy as np,joblib,psutil
from scipy.special import expit
from tokenizers import Tokenizer
from ml.auxiliary_trial import predict
from ml.benchmark_social import key,parts
from ml.social_review_trial import replay,cache_key
from .starter import normalize,digest
from .commonio import dump,sha

def clean(t):
    s=html.unescape(unicodedata.normalize('NFKC',t))
    s=re.sub(r'[\u200b-\u200f\ufeff]','',s)
    s=re.sub(r'(?i)^\s*(?:rt|via)\s+(?:USER[: ]+)?','',s)
    return ' '.join(s.split())

def runtime(root):
    pins=json.loads(Path(__file__).with_name('trusted.json').read_text())
    for name,h in pins.items():
        if sha(root/name)!=h: raise ValueError('Unexpected artifact '+name)
    return (joblib.load(root/'runtime/social.joblib')['pipeline'],
            joblib.load(root/'runtime/review-v1.joblib'),
            joblib.load(root/'runtime/kwon-v4.joblib'))

def neighbors(pack,tx,guard=None):
    q=pack['vec'].transform(tx)
    bank=pack['bank']
    result=[]
    for i in range(0,len(tx),64):
        sims=(q[i:i+64]@bank.T).toarray()
        if guard is not None:
            for j,line in enumerate(tx[i:i+64]):
                for label in incident(line):
                    sims[j,guard.get(label,[])]=0
            sims[:,guard['remove']]=0
        ind=np.argpartition(sims,-9,axis=1)[:,-9:]
        w=np.take_along_axis(sims,ind,axis=1)**4
        result.extend(((w*pack['labels'][ind]).sum(1)+.05)/(w.sum(1)+.1))
    return np.asarray(result)

def incident(t):
    return set(re.findall(r'\bcve-\d{4}-\d{4,7}\b',t.lower()))

def screening(tr,pack):
    from collections import defaultdict
    if not np.array_equal(pack['labels'],[r['label'] for r in tr]):raise ValueError("Bank order")
    guard=defaultdict(list)
    groups=defaultdict(list)
    for i,r in enumerate(tr):
        for cve in incident(r['text']):guard[cve].append(i)
        g=key(dict(text=clean(r['text'])))
        groups[g].append(i)
    drop=set()
    for g,ix in groups.items():
        if not g or len({tr[i]['label'] for i in ix})>1:drop.update(ix)
        else:drop.update(ix[1:])
    # Existing sparse representation. Screen high-similarity training families only.
    bank=pack['bank']
    pairs=0
    for i in range(0,len(tr),64):
        sim=(bank[i:i+64]@bank.T).toarray()
        a,b=np.where(sim>=.92)
        for j,k in zip(i+a,b):
            if j>=k:continue
            pairs+=1
            if tr[j]['label']!=tr[k]['label']:drop.update((int(j),int(k)))
            elif j not in drop:drop.add(int(k))
    guard['remove']=sorted(drop)
    return dict(guard),pairs

def build(root,cache,out,split):
    if split not in ('test','validation'):raise ValueError(split)
    if split=='test' and not (out/'selection.json').exists():raise ValueError('Lock selection first')
    t=time.perf_counter()
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    rows=va if split=='validation' else te
    svm,pack,aux=runtime(root)
    ck=cache_key(root)
    logits=replay(cache/ck,rows,split)
    if split=='validation':
        guard,pairs=screening(tr,pack)
        dump(out/'mask.json',guard)
        dump(out/'environment.json',dict(versions={n:md.version(n) for n in ['numpy','scipy','torch','transformers','tokenizers','scikit-learn','joblib','psutil']},
             python=sys.version,cache=ck,input_sha256=sha(root/'social_v2.jsonl.gz'),excluded_neighbors=len(guard['remove']),high_sim_pairs=pairs))
    else:guard=json.loads((out/'mask.json').read_text())
    tx=[r['text'] for r in rows]
    alt=list(map(clean,tx))
    start=time.perf_counter()
    x=np.column_stack([expit(logits),expit(3*svm.decision_function(tx)),neighbors(pack,tx),predict(aux,tx)])
    step=time.perf_counter()
    extra=np.column_stack([expit(3*svm.decision_function(alt)),neighbors(pack,alt,guard),predict(aux,alt),neighbors(pack,tx,guard)])
    end=time.perf_counter()
    if not np.isfinite(x).all() or not np.isfinite(extra).all():raise ValueError('Invalid probabilities')
    tok=Tokenizer.from_file(str(root/'runtime/rt_social_v3/tokenizer.json'))
    tok.enable_truncation(max_length=112)
    token_hashes=[digest(str(v.ids)) for v in tok.encode_batch(tx)]
    with (out/(split+'.npz')).open('xb') as f:
        np.savez_compressed(f,x=np.column_stack([x,extra]),y=np.array([r['label'] for r in rows]),tokens=token_hashes)
    report=dict(n=len(rows),changed=sum(a!=b for a,b in zip(tx,alt)),elapsed_s=end-t,base_ms_per_row_no_bert=1000*(step-start)/len(rows),additional_ms_per_row=1000*(end-step)/len(rows),rss_mb=psutil.Process().memory_info().rss/1e6,features_sha256=sha(out/(split+'.npz')))
    dump(out/(split+'_timing.json'),report)
    print(report,flush=True)

if __name__=='__main__':
    build(*map(Path,sys.argv[1:4]),sys.argv[4])
