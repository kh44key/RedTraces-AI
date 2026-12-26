"""Experiment B. One representative per near-duplicate component in the existing training bank."""
from collections import defaultdict,Counter
from pathlib import Path
import sys
import numpy as np
from ml.benchmark_social import key,parts
from ml.pilot.features import clean,runtime,neighbors,incident
from ml.pilot.commonio import dump
SEEDS=[42,123,2026]

def masks(bank,rows):
    parent=list(range(len(rows)))
    def find(i):
        while i!=parent[i]:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    def merge(i,j):
        a,b=find(i),find(j)
        parent[max(a,b)]=min(a,b)
    seen={}
    for i,r in enumerate(rows):
        k=key(dict(text=clean(r['text'])))
        merge(i,seen.setdefault(k,i))
    for start in range(0,len(rows),64):
        a,b=np.where((bank[start:start+64]@bank.T).toarray()>=.92)
        for i,j in zip(a,b):
            if start+i<j:merge(start+int(i),int(j))
    families=defaultdict(list)
    for i in range(len(rows)):families[find(i)].append(i)
    bad=set()
    for ix in families.values():
        if len({rows[i]['label'] for i in ix})>1 or any(not key(dict(text=clean(rows[i]['text']))) for i in ix):bad.update(ix)
    result={'mixed':sorted(bad)}
    for seed in SEEDS:
        rng=np.random.default_rng(seed)
        removed=set(bad)
        for ix in families.values():
            if len(ix)>1 and not removed.intersection(ix):removed.update(set(ix)-{int(rng.choice(ix))})
        result[str(seed)]=sorted(removed)
    return result,len(families)

def run(root,out):
    tr,va,_=parts(root/'social_v2.jsonl.gz')
    _,pack,_=runtime(root)
    if not np.array_equal(pack['labels'],[r['label'] for r in tr]):raise ValueError('Wrong neighbor bank')
    configs,n=masks(pack['bank'],tr)
    dump(out/'bank_masks.json',configs)
    def details(rs):
        cves=Counter(c for r in rs for c in incident(r['text']))
        return dict(reposts=sum(r['text'].lower().startswith('rt ') for r in rs),cve_rows=sum(bool(incident(r['text'])) for r in rs),cves=len(cves))
    seen=set(c for r in tr for c in incident(r['text']))
    shared=[bool(incident(r['text'])&seen) for r in va]
    stats=dict(training_families=n,excluded={s:len(ix) for s,ix in configs.items()},train=details(tr),validation=details(va),matched_cve_validation=sum(shared))
    dump(out/'bank_audit.json',stats)
    print(stats,flush=True)
    q=pack['vec'].transform([r['text'] for r in va])
    preds=defaultdict(list)
    for i in range(0,len(va),64):
        similarities=(q[i:i+64]@pack['bank'].T).toarray()
        for seed,removed in configs.items():
            s=similarities.copy()
            s[:,removed]=0
            ind=np.argpartition(s,-9,axis=1)[:,-9:]
            w=np.take_along_axis(s,ind,axis=1)**4
            preds[seed].extend(((w*pack['labels'][ind]).sum(1)+.05)/(w.sum(1)+.1))
    with (out/'variants.npz').open('xb') as f:np.savez_compressed(f,**preds)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
