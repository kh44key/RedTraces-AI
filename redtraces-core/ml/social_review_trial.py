"""Offline validation-locked social ensemble and a separately reported review policy."""
import argparse
import gzip
import hashlib
import importlib.metadata
import json
from pathlib import Path
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import f1_score
import joblib

from ml.benchmark_social import parts, metrics


def cache_key(base):
    signature = hashlib.sha256((base/"social_v2.jsonl.gz").read_bytes())
    for path in sorted((base/"runtime/rt_social_v3").glob("*")):
        if path.is_file():
            with path.open("rb") as f:
                for buf in iter(lambda: f.read(1024*1024), b""):
                    signature.update(buf)
    for name in ("torch", "transformers", "tokenizers"):
        signature.update(importlib.metadata.version(name).encode())
    return signature.hexdigest()


def replay(path, rows, split):
    order = sorted(range(len(rows)),key=lambda i: len(rows[i]["text"]))
    result = np.zeros(len(rows))
    for start in range(0,len(rows),32):
        values = json.loads((path/f"{split}-{start}.json").read_text())
        if len(values)!=len(order[start:start+32]) or not np.isfinite(values).all():
            raise ValueError("Invalid replay")
        result[order[start:start+32]] = values
    return result


def scores(y, pred):
    r=metrics(y,pred)
    r["n"]=len(y)
    r["f1_by_class"]=f1_score(y,pred,labels=[0,1],average=None,zero_division=0).tolist()
    return r


def select(y, x):
    # Predefined small grid. Fit the blend and decision cutoff on validation only.
    best=None
    for svm in [0,.1,.2,.3,.4]:
        for neighbors in [0,.1,.2]:
            weights=[1-svm-neighbors,svm,neighbors]
            p=x@weights
            for t in np.arange(.40,.611,.01):
                decision=p>=t
                if decision[y==1].mean()<.80:
                    continue
                rank=(float(np.mean(decision==y)),float(decision[y==1].mean()))
                if best is None or rank>best[0]:
                    best=rank,weights,float(t)
    if best is None:
        raise ValueError("No eligible model")
    _,weights,t=best
    p=x@weights
    # Assess a distinct manual-review workflow. Do not replace whole-test metrics.
    for delta in np.arange(0,.501,.005):
        keep=np.abs(p-t)>=delta
        if keep.mean()>=.40 and np.mean((p[keep]>=t)==y[keep])>=.93:
            return weights,t,float(delta)
    return weights,t,None


def run(root,cache,out):
    train,valid,test=parts(root/"social_v2.jsonl.gz")
    cache=cache/cache_key(root)
    svm=joblib.load(root/"runtime/social.joblib")["pipeline"]
    vec=TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),min_df=2,sublinear_tf=True,dtype=np.float32)
    bank=vec.fit_transform([r["text"] for r in train])
    labels=np.array([r["label"] for r in train])

    def features(rows,split):
        texts=[r["text"] for r in rows]
        bert=replay(cache,rows,split)
        lexical=svm.decision_function(texts)
        q=vec.transform(texts)
        local=[]
        for start in range(0,len(texts),64):
            sims=(q[start:start+64]@bank.T).toarray()
            ind=np.argpartition(sims,-9,axis=1)[:,-9:]
            weights=np.take_along_axis(sims,ind,axis=1)**4
            local.extend(((weights*labels[ind]).sum(1)+.05)/(weights.sum(1)+.1))
        return np.column_stack((1/(1+np.exp(-bert)),1/(1+np.exp(-3*lexical)),local))

    def summarize(rows,features,locked):
        w,t,delta=locked
        y=np.array([r["label"] for r in rows])
        p=features@w
        r=dict(all=scores(y,p>=t))
        if delta is not None:
            keep=np.abs(p-t)>=delta
            r.update(covered=scores(y[keep],p[keep]>=t),coverage=float(keep.mean()),
                     manual_review=int((~keep).sum()),deferred_class_counts=np.bincount(y[~keep]).tolist())
        return r

    vx=features(valid,"validation")
    locked=select(np.array([r["label"] for r in valid]),vx)
    report=dict(weights_bert_svm_neighbors=locked[0],threshold=locked[1],review_radius=locked[2],
                validation=summarize(valid,vx,locked),protocol="Fixed 2550. Review result is conditional only.")
    print("LOCKED",report,flush=True)
    with out.with_suffix(".lock.json").open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2)
    report["test"]=summarize(test,features(test,"test"),locked)
    with out.open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2)
    print(report["test"])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","cache","out"):
        ap.add_argument(k,type=Path)
    a=ap.parse_args()
    run(a.root,a.cache,a.out)
