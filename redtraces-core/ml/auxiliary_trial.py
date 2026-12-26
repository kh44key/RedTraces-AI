"""Separate supervised auxiliary domain. Lock selection on validation. Never overwrite an experiment."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
import zipfile

import joblib
import numpy as np
from scipy.special import expit
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.svm import LinearSVC

from ml.benchmark_social import parts, key
from ml.social_dataset import normalize
from ml.social_review_trial import cache_key, replay, scores

DOI="10.17632/6tx3ndy6d9.2"
HASH="0d973f064178a97f76243bc71df4254252859b0f69fa5d5c59d202e343477108"


def read_sample(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=HASH:
        raise ValueError("Expected the version 2 author-provided sample")
    with zipfile.ZipFile(path) as z:
        strings=["".join(i.itertext()) for i in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        rows=ET.fromstring(z.read("xl/worksheets/sheet1.xml")).find("{*}sheetData")
    def cells(row):
        return {c.get("r")[0]:strings[int(c.findtext("{*}v"))].strip()
                for c in row if c.get("t")=="s" and c.get("r")[0] in "CFGH"}
    assert cells(rows[0])==dict(C="Tweet",F="Label1",G="Label2",H="Cyberattack Relevance")
    data=[]
    for row in rows[1:]:
        c=cells(row)
        if c.get("H") not in ("CA-positive","CA-negative"):
            raise ValueError("Missing final reference label")
        data.append(dict(text=normalize(c.get("C","")),label=int(c["H"]=="CA-positive"),
                         agreement=c.get("F")==c.get("G")==c["H"]))
    return data


def prepare_aux(data,original):
    counts=Counter(input=len(data),positive=sum(r["label"] for r in data))
    g=defaultdict(list)
    for r in data:
        g[key(r)].append(r)
    pool=[]
    for k,rs in g.items():
        if len(k)<12:
            counts["too_short"]+=len(rs)
        elif len({r["label"] for r in rs})!=1:
            counts["conflict"]+=len(rs)
        elif not any(r["agreement"] for r in rs):
            counts["disagreement"]+=len(rs)
        else:
            pool.append(next(r for r in rs if r["agreement"]))
            counts["duplicates"]+=len(rs)-1
    # The screen uses no benchmark labels. Fit the representation on auxiliary candidates only.
    vec=TfidfVectorizer(analyzer="char_wb",ngram_range=(4,4),dtype=np.float32)
    a=vec.fit_transform([key(r) for r in pool])
    b=vec.transform([key(r) for r in original])
    canonical=set(key(r) for r in original)
    retained=[]
    for n in range(0,len(pool),64):
        similarities=(a[n:n+64] @ b.T).toarray().max(axis=1)
        for r,v in zip(pool[n:n+64],similarities):
            if key(r) in canonical or v>=.85:
                counts["cross_corpus_overlap"]+=1
            else:
                retained.append(r)
    counts.update(used=len(retained),used_positive=sum(r["label"] for r in retained))
    return retained,dict(counts)


def features():
    return FeatureUnion([("word",TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True)),
        ("chars",TfidfVectorizer(ngram_range=(3,5),analyzer="char",min_df=3,max_features=90000,sublinear_tf=True))])


def fit(rows,nb=False):
    vectorizer=features()
    x=vectorizer.fit_transform([r["text"] for r in rows])
    y=np.array([r["label"] for r in rows])
    scale=None
    if nb:
        binary=x.sign()
        def prob(label):
            total=np.asarray(binary[y==label].sum(axis=0)).ravel()+1
            return total/total.sum()
        scale=np.clip(np.log(prob(1)/prob(0)),-3,3)
        x=x.multiply(scale).tocsr()
    model=LinearSVC(C=.5,dual=True,class_weight="balanced",max_iter=5000,random_state=42).fit(x,y)
    return vectorizer,scale,model


def predict(model,texts):
    vec,scale,clf=model
    x=vec.transform(texts)
    if scale is not None:
        x=x.multiply(scale).tocsr()
    return expit(3*clf.decision_function(x))


def choose(y,x):
    best=None
    comparisons={}
    for aux in [0,.05,.10,.15,.20]:
        for nb in [0,.10,.20,.30]:
            for nn in [.1,.2,.3]:
                for svm in [0,.1,.2]:
                    w=[round(1-svm-aux-nb-nn,4),svm,nn,nb,aux]
                    if w[0]<.4:
                        continue
                    p=x@w
                    for t in range(43,59):
                        d=p>=t/100
                        recall=d[y==1].mean()
                        if recall<.83:
                            continue
                        rank=(int((d==y).sum()),float(recall),-sum(i>0 for i in w))
                        scenario="with_aux" if aux else ("with_nb" if nb else "original_components")
                        comparisons[scenario]=max(comparisons.get(scenario,0),rank[0]/len(y))
                        if best is None or rank>best[0]:
                            best=rank,w,t/100
    if best is None:
        raise ValueError("No eligible candidates")
    return dict(weights=best[1],threshold=best[2],validation_comparisons=comparisons)


def analyze(rows,truth,pred):
    groups=defaultdict(list)
    for i,r in enumerate(rows):
        groups[key(r)].append(i)
    conflicts=[ix for ix in groups.values() if len({truth[i] for i in ix})>1]
    idx=[i for g in conflicts for i in g]
    return dict(conflict_keys=len(conflicts),affected_rows=len(idx),
                wrong_on_conflicts=int((pred[idx]!=truth[idx]).sum()),
                minimum_errors_for_equal_keys=sum(min(Counter(int(truth[i]) for i in g).values()) for g in conflicts),
                no_link_count=sum("URL" not in r["text"] for r in rows),
                under_80_errors=sum(int(len(r["text"])<80 and truth[i]!=pred[i]) for i,r in enumerate(rows)))


def run(root,cache,sample,out):
    out.mkdir(exist_ok=False)
    tr,va,te=parts(root/"social_v2.jsonl.gz")
    aux,audit=prepare_aux(read_sample(sample),tr+va+te)
    print(audit,flush=True)
    base=root/"runtime"
    pack=joblib.load(base/"review-v1.joblib")
    svm=joblib.load(base/"social.joblib")["pipeline"]
    cache=cache/cache_key(root)
    nbmodel=fit(tr,True)
    auxmodel=fit(aux)
    joblib.dump((nbmodel,auxmodel),out/"auxiliary.joblib",compress=3)
    def matrix(rows,split):
        tx=[r["text"] for r in rows]
        logits=replay(cache,rows,split)
        lex=expit(3*svm.decision_function(tx))
        q=pack["vec"].transform(tx)
        local=[]
        for start in range(0,len(tx),64):
            sims=(q[start:start+64] @ pack["bank"].T).toarray()
            ind=np.argpartition(sims,-9,axis=1)[:,-9:]
            weights=np.take_along_axis(sims,ind,axis=1)**4
            local.extend(((weights*pack["labels"][ind]).sum(1)+.05)/(weights.sum(1)+.1))
        return np.column_stack([expit(logits),lex,local,predict(nbmodel,tx),predict(auxmodel,tx)])
    x=matrix(va,"validation")
    y=np.array([r["label"] for r in va])
    locked=choose(y,x)
    locked.update(order=["v3","svm","neighbors","nbsvm","kwon"],source=DOI,source_sha256=HASH,audit=audit,
                  validation=scores(y,(x@locked["weights"])>=locked["threshold"]))
    with (out/"locked.json").open("x") as f:
        json.dump(locked,f,indent=2)
    print("LOCKED",locked,flush=True)
    x=matrix(te,"test")
    y=np.array([r["label"] for r in te])
    decision=(x@locked["weights"])>=locked["threshold"]
    prior=x[:,:3]@pack["weights"]>=pack["threshold"]
    assert scores(y,prior)["confusion"]==[[1124,208],[181,1037]]
    report=dict(locked=locked,test=scores(y,decision),errors=analyze(te,y,decision),
                prior_fixed=int(((prior!=y)&(decision==y)).sum()),prior_broken=int(((prior==y)&(decision!=y)).sum()))
    with (out/"result.json").open("x") as f:
        json.dump(report,f,indent=2)
    print(report["test"],report["errors"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","cache","sample","out"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    run(a.root,a.cache,a.sample,a.out)
