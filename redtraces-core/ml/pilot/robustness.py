"""Additional *validation-only* diagnostics. Never evaluate these exploratory variants on historical test."""
import sys,time
from pathlib import Path
import numpy as np
from sklearn.model_selection import GroupKFold
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import log_loss
from ml.benchmark_social import parts,key
from .metrics import summary,choose
from .commonio import table
from .intake import groups

def run(root,out):
    f=np.load(out/'validation.npz')
    x,y=f['x'],f['y']
    _,va,_=parts(root/'social_v2.jsonl.gz')
    group,_=groups([r['text'] for r in va],['']*len(va),[])
    v4=x[:,:4]@[.55,.2,.2,.05]
    ref=(v4>=.53).astype(int)
    disagree=((x[:,:3]>=.5).sum(1)%3!=0)
    a=np.c_[x[:,[0,1,2,3,7]],np.std(x[:,:3],1),disagree,np.abs(x[:,0]-x[:,1]),x[:,7]-x[:,2]]
    result=[];hist=[]
    for seed in [42,137,2026]:
        folds=list(GroupKFold(5,shuffle=True,random_state=seed).split(a,y,group))
        for mode in ['disagreement','tree-3','tree-7','tree-7-balanced']:
            start=time.perf_counter();elapsed=0
            probs=np.zeros(len(y));cuts=np.zeros(len(y));loss=[]
            for j,(tr,ev) in enumerate(folds):
                if mode=='disagreement':
                    # Keep unanimous decisions unchanged. Retune only the disputed subset.
                    train=tr[disagree[tr]]
                    cut=choose(y[train],v4[train],ref[train][y[train]==1].mean())['threshold']
                    cuts[ev]=np.where(disagree[ev],cut,.53)
                    probs[ev]=v4[ev]
                else:
                    m=HistGradientBoostingClassifier(max_leaf_nodes=int(mode[5]),learning_rate=.05,max_iter=60,min_samples_leaf=60,
                       early_stopping=False,l2_regularization=4.,random_state=seed,class_weight='balanced' if mode.endswith('balanced') else None)
                    m.fit(a[tr],y[tr])
                    t=time.perf_counter()
                    probs[ev]=m.predict_proba(a[ev])[:,1]
                    elapsed+=time.perf_counter()-t
                    p=m.predict_proba(a[tr])[:,1]
                    loss.append(log_loss(y[tr],p))
                    cuts[ev]=choose(y[tr],p,ref[tr][y[tr]==1].mean())['threshold']
                    for i,(pt,pv) in enumerate(zip(m.staged_predict_proba(a[tr]),m.staged_predict_proba(a[ev])),1):
                        if i%5==0:hist.append(dict(mode=mode,seed=seed,fold=j,step=i,train=log_loss(y[tr],pt),validation=log_loss(y[ev],pv)))
            # Thresholds vary by held-out fold. Use original probabilities for ranking metrics.
            pred=(probs>=cuts).astype(int)
            res=summary(y,pred,.5,ref)
            raw=summary(y,probs,.5,ref)
            for k in ['roc_auc','pr_auc','average_precision','log_loss','brier']:res[k]=raw[k]
            res['threshold']='fold-specific'
            result.append(dict(method=mode,seed=seed,groups=len(set(group)),**res,train_loss=np.mean(loss) if loss else None,cv_seconds=time.perf_counter()-start,infer_us_row=1e6*elapsed/len(y)))
            print(seed,mode,res['net'],res['recall'],flush=True)
    table(out/'robustness.csv',result)
    table(out/'learning.csv',hist)
if __name__=='__main__':run(*map(Path,sys.argv[1:3]))
