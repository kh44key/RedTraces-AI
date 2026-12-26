"""Training-fold error weighting for frozen score calibration. No text features or test results."""
import time,sys
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.model_selection import GroupKFold
from ml.benchmark_social import parts
from .commonio import table
from .intake import groups
from .select import matrix
from .metrics import choose,summary
def run(root,out):
    f=np.load(out/'validation.npz')
    x,y=f['x'],f['y']
    _,va,_=parts(root/'social_v2.jsonl.gz')
    group,_=groups([r['text'] for r in va],['']*len(va),[])
    ref=(x[:,:4]@[.55,.2,.2,.05]>=.53).astype(int)
    features=matrix(x,'interaction')
    records=[]
    for seed in [42,137,2026]:
        folds=list(GroupKFold(5,shuffle=True,random_state=seed).split(x,y,group))
        for method in ('uniform','false_alarm','missed_threat','both'):
            for scale in ([1.] if method=='uniform' else [1.5,2.]):
                start=time.perf_counter();pred=np.zeros(len(y));cuts=np.zeros(len(y))
                losses=[];latency=0.
                for tr,ev in folds:
                    mistakes=(ref[tr]!=y[tr])
                    if method=='false_alarm':mistakes &= y[tr]==0
                    if method=='missed_threat':mistakes &= y[tr]==1
                    weights=np.where(mistakes,scale,1.)
                    clf=LogisticRegression(C=.1,max_iter=500).fit(features[tr],y[tr],sample_weight=weights)
                    p=clf.predict_proba(features[tr])[:,1]
                    losses.append(log_loss(y[tr],p))
                    cuts[ev]=choose(y[tr],p,ref[tr][y[tr]==1].mean())['threshold']
                    t=time.perf_counter()
                    pred[ev]=clf.predict_proba(features[ev])[:,1]
                    latency+=time.perf_counter()-t
                res=summary(y,(pred>=cuts).astype(int),.5,ref)
                raw=summary(y,pred,.5,ref)
                for k in ['roc_auc','pr_auc','average_precision','log_loss','brier']:res[k]=raw[k]
                res['threshold']='fold-specific'
                records.append(dict(method=method,scale=scale,seed=seed,groups=len(set(group)),**res,train_loss=np.mean(losses),
                                    cv_seconds=time.perf_counter()-start,infer_us_row=latency*1e6/len(y)))
    table(out/'hard_cases.csv',records)
    for r in records:print(r['method'],r['scale'],r['seed'],r['net'],r['fp'],r['fn'])
if __name__=='__main__':run(*map(Path,sys.argv[1:3]))
