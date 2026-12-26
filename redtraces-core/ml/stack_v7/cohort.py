"""Prepare split manifests without using a single pilot annotation or evaluation label for selection."""
from collections import Counter,defaultdict
from pathlib import Path
import sys,re,json,hashlib
import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.model_selection import StratifiedGroupKFold
from ml.pilot.commonio import sha,table,dump
from ml.pilot.starter import digest,normalize as repost
from ml.benchmark_social import parts,key
from ml.social_dataset import normalize
from ml.validation_v6.export import read,load
from ml.pilot.features import incident
from ml.pilot.forum import forum_rows
ROOT=Path('datasets/smah-cti')
DATA=ROOT/'redtraces_relevance_strict.csv'
PIN='7067fc9c38bb41aba89c67e4c8bf71b076c527de604492a58f73fd405b9a9cb9'
SEED=42
def verify(path,expected):
    if sha(path)!=expected:raise ValueError('Fingerprint mismatch '+str(path))
def inputs(root,prev,v6,out):
    verify(DATA,PIN)
    ref=load(v6/'reference.json')
    verify(root/'social_v2.jsonl.gz',ref['dataset_sha256'])
    verify(v6/'helper/validation.csv',ref['validation_sha256'])
    social,va,te=parts(root/'social_v2.jsonl.gz')
    if digest(json.dumps([r['text'] for r in va],ensure_ascii=False))!=ref['ordered_text_sha256']:raise ValueError('Wrong validation order')
    truth=read(v6/'helper/validation.csv')
    if len(va)!=len(truth) or any(int(r['label'])!=v['label'] for r,v in zip(truth,va)):raise ValueError('Validation order')
    for r,v in zip(truth,va):v['id']=r['id']
    q=prev/'review-03'
    meta=load(out/'kit/review_summary.json')
    for fn,h in meta['original_sha256'].items():verify(q/fn,h)
    pilot=load(q/'provenance.json')
    blocked=set(load(out/'kit/review_only_ids.json'))
    if {r['id'] for r in pilot}!=blocked or len(blocked)!=663:raise ValueError('Review set changed')
    blocked.update(r['source_record_id'] for r in pilot)
    strict=read(DATA)
    training=[];other=[]
    for item in strict:
        if item['split']!='train':
            other.append(item['text']);continue
        if item['label'] not in ('0','1') or not item['uid'] or not item['text'].strip():raise ValueError('Invalid training row')
        raw=item['uid']
        uid=digest('smah-strict-v7/'+raw)
        if {raw,uid,digest(raw),digest(raw.removeprefix('cti-ann-x-'))}&blocked:raise ValueError('Blocked training ID')
        doc=item['doc_id'] if item['source_group']!='cti-ann-x' else raw
        training.append(dict(id=uid,text=normalize(item['text']),doc=doc,source=item['source_group'],label=int(item['label'])))
    ids=[r['id'] for r in training+va]
    if len(set(ids))!=len(ids) or set(ids)&blocked:raise ValueError('Repeated ID')
    extra=forum_rows()[1]
    protected=[r['text'] for r in pilot]+[r['text'] for r in extra]+other+[r['text'] for r in te]
    return training,va,protected,pilot

def canon(t):
    return key(dict(text=normalize(repost(t))))

def markers(t):
    k=canon(t)
    w=k.split()
    tokens=['exact/'+k]
    tokens.extend('incident/'+s for s in sorted(incident(t)))
    for value in re.findall(r'\b(?:apt|fin|unc|ta)[ -]?\d{2,5}\b',t.lower()):
        tokens.append('actor/'+re.sub('[ -]','',value))
    for value in re.findall(r'\b(?:operation|campaign) [a-z][a-z0-9-]{4,}\b',t.lower()):
        if value.split()[1] not in {'against','targeting','which','using','involving','called','started','began','named','since','based'}:
            tokens.append('named/'+value)
    if len(w)>=6:
        skeleton=['NUM' if s.isdigit() else s for s in w]
        tokens.append('skeleton/'+' '.join(skeleton))
        if len(w)>=8:
            for side,words in [('start',skeleton[:8]),('end',skeleton[-8:])]:
                if len(set(words))>=5:tokens.append(side+'/'+' '.join(words))
    return tokens

class Components:
    def __init__(self,n):self.parent=list(range(n))
    def get(self,i):
        while self.parent[i]!=i:
            self.parent[i]=self.parent[self.parent[i]]
            i=self.parent[i]
        return i
    def union(self,i,j):
        a,b=self.get(i),self.get(j)
        self.parent[max(a,b)]=min(a,b)

def families(texts,docs=None,cutoff=.86):
    uf=Components(len(texts))
    seen={};counts=Counter()
    for i,t in enumerate(texts):
        tokens=markers(t)
        if docs and docs[i]:tokens.append('document/'+docs[i])
        for g in tokens:
            if g in seen:
                uf.union(i,seen[g]);counts[g.split('/')[0]]+=1
            else:seen[g]=i
    # Stateless representations for screening only, never fit IDF on evaluation records.
    vec=HashingVectorizer(analyzer='char_wb',ngram_range=(4,4),alternate_sign=False,n_features=2**21,dtype=np.float32)
    x=vec.transform(map(canon,texts))
    for lo in range(0,len(texts),128):
        a=(x[lo:lo+128]@x[:lo+128].T).tocoo()
        use=(a.data>=cutoff)&(a.row+lo>a.col)
        for i,j in zip(a.row[use]+lo,a.col[use]):uf.union(int(i),int(j))
        counts['near_pairs']+=int(use.sum())
    return [uf.get(i) for i in range(len(texts))],counts

def plan(root,prev,v6,out):
    tr,va,protected,pilot=inputs(root,prev,v6,out)
    data=tr+va
    docs=[r['doc'] for r in tr]+[None]*(len(va)+len(protected))
    f,c=families([r['text'] for r in data]+protected,docs)
    n=len(tr);m=len(va)
    outside=set(f[n:])
    # Purge the complete connected training family. Never delete evaluation rows.
    keep=[i for i in range(n) if f[i] not in outside]
    train=[tr[i] for i in keep]
    grp=np.array([f[i] for i in keep])
    y=np.array([r['label'] for r in train])
    folds=np.full(len(y),-1)
    cv=StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=42)
    split=[]
    for fold,(a,b) in enumerate(cv.split(grp,y,grp)):
        if set(grp[a])&set(grp[b]) or set(y[b])!={0,1} or set(y[a])!={0,1}:raise ValueError('Bad fold')
        folds[b]=fold
        split.append(dict(fold=fold,n=len(b),positive=int(y[b].sum()),families=len(set(grp[b])),fit=len(a)))
    if np.any(folds<0):raise ValueError('Missing fold')
    rows=[]
    for i,j in enumerate(keep+list(range(n,n+m))):
        r=data[j]
        rows.append(dict(id=r['id'],group_id=digest('family/'+data[f[j]]['id']),split='oof' if j<n else 'validation',
                         fold=int(folds[i]) if j<n else 'heldout',label=r['label']))
    if len(set(r['group_id'] for r in rows[:len(keep)])&set(r['group_id'] for r in rows[len(keep):])):raise ValueError('Overlap')
    table(out/'folds.csv',rows)
    stats=dict(input_train=n,original_sources=Counter(r['source'] for r in tr),eligible=len(train),positive=int(y.sum()),sources=Counter(r['source'] for r in train),
         purged=n-len(train),groups=len(set(grp)),largest_family=max(Counter(grp).values()),folds=split,seed=SEED,
         validation=m,validation_families=len(set(f[n:n+m])),reference_checks=c,held_train_overlap=0,fold_digest=sha(out/'folds.csv'),
         excluded_by_validation=len([i for i in range(n) if f[i] in set(f[n:n+m])]),review_only_count=len(pilot),
         strict_sha256=sha(DATA),training_scope='local academic research only, strict SMAH-CTI reports and CTI-ANN manual summaries',
         comparator='Frozen Social v6 on original validation only. No honest fold-local v6 exists on the distinct training cohort.')
    dump(out/'plan.json',stats)
    print(stats,flush=True)
if __name__=='__main__':plan(*map(Path,sys.argv[1:]))
