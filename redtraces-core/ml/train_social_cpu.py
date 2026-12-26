"""Compact local social specialist. Fit in the same sklearn runtime as the API."""
import gzip, json, re
from pathlib import Path
import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, confusion_matrix
from common.relevance_ai import classify_relevance

def metrics(y, pred):
    return dict(accuracy=float(accuracy_score(y,pred)), precision=float(precision_score(y,pred,zero_division=0)),
        recall=float(recall_score(y,pred)), macro_f1=float(f1_score(y,pred,average="macro")),
        confusion=confusion_matrix(y,pred,labels=[0,1]).tolist())

def key(r):
    return re.sub(r"\W+", " ", r["text"].casefold()).strip()

def train(root):
    with gzip.open(root/"social_v2.jsonl.gz","rt",encoding="utf8") as f:
        data=[json.loads(line) for line in f]
    tr,va,te=([r for r in data if r["split"]==s] for s in ("train","validation","test"))
    reserved=set(map(key,te))
    va=[r for r in va if key(r) not in reserved]
    assert not set(map(key,tr)) & (reserved|set(map(key,va)))
    assert len(te)==2550 and len(tr)>9000 and len(va)>2000
    def xy(part):
        return [r["text"] for r in part],np.array([r["label"] for r in part])
    x,y=xy(tr)
    vx,vy=xy(va)
    features=FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),min_df=3,sublinear_tf=True,max_features=100000))])
    m=features.fit_transform(x)
    v=features.transform(vx)
    results=[]
    for c in (.15,.5,1.5,4.0):
        model=LinearSVC(C=c,random_state=42,dual=True,max_iter=4000).fit(m,y)
        margins=model.decision_function(v)
        for t in np.arange(-.30,.31,.02):
            stats=metrics(vy,margins>=t)
            if stats["recall"]>=.8:
                results.append((stats["accuracy"],stats["macro_f1"],float(t),c,model,stats))
    _,_,t,c,model,validation=max(results,key=lambda r:r[:2])
    pipeline=Pipeline([("features",features),("svm",model)])
    tx,ty=xy(te)
    test=metrics(ty,pipeline.decision_function(tx)>=t)
    base=[classify_relevance(text)["label"] for text in tx]
    valid=np.array([p in ("relevant","low_relevance") for p in base])
    assert valid.sum()>2000
    baseline=metrics(ty[valid],np.array(base)[valid]=="relevant")
    report=dict(domain="CyberTweets 2018 (English social posts)",rows=dict(train=len(tr),validation=len(va),test=len(te)),
        threshold=t,C=c,validation=validation,test=test,report_model_scored=int(valid.sum()),report_model=baseline,
        social_same_subset=metrics(ty[valid],pipeline.decision_function(tx)[valid]>=t))
    print(json.dumps(report,indent=2),flush=True)
    (root/"cpu_results.json").write_text(json.dumps(report,indent=2))
    runtime=root/"runtime"
    runtime.mkdir(exist_ok=True)
    joblib.dump(dict(pipeline=pipeline,report=report),runtime/"social.joblib",compress=3)
if __name__=="__main__":
    train(Path("/experiment"))
