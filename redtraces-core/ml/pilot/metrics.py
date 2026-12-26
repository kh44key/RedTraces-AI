import numpy as np
from sklearn.metrics import roc_auc_score,average_precision_score,precision_recall_curve,auc,log_loss
from collections import Counter
from .commonio import table

def thresholds(y,p):
    """All distinct decision sets, including all-positive and all-negative when possible."""
    y=np.asarray(y,dtype=int)
    p=np.asarray(p,dtype=float)
    if not len(y) or len(p)!=len(y) or set(y)!={0,1} or not np.all((0<=p)&(p<=1)):
        raise ValueError('Require aligned binary truth and bounded scores')
    o=p.argsort()
    t=np.unique(np.r_[0, p, 1., .5, .53])
    n=np.searchsorted(p[o],t,side='left')
    fn=np.r_[0,y[o].cumsum()][n]
    tn=n-fn
    tp=y.sum()-fn
    fp=len(y)-y.sum()-tn
    accuracy=(tp+tn)/len(y)
    precision=tp/np.maximum(tp+fp,1)
    recall=tp/y.sum()
    spec=tn/(len(y)-y.sum())
    f1=2*tp/(2*tp+fp+fn)
    return [dict(threshold=float(a),accuracy=float(b),precision=float(c),recall=float(d),f1=float(e),
                 fp=int(f),fn=int(g),specificity=float(h),balanced_accuracy=float((h+d)/2))
            for a,b,c,d,e,f,g,h in zip(t,accuracy,precision,recall,f1,fp,fn,spec)]

def choose(y,p,floor):
    grid=thresholds(y,p)
    rank=lambda a:(a['accuracy'],a['f1'],a['recall'],-abs(a['threshold']-.5))
    return max((a for a in grid if a['recall']>=floor),key=rank)

def summary(y,p,t,base):
    y=np.asarray(y)
    if len(p)!=len(y) or not np.isfinite(p).all():raise ValueError('Coverage failure')
    pred=(p>=t).astype(int)
    tn,fp,fn,tp=np.bincount(2*y+pred,minlength=4).tolist()
    f1=2*tp/max(1,2*tp+fn+fp)
    neg=2*tn/max(1,2*tn+fn+fp)
    pr,rc,_=precision_recall_curve(y,p)
    fixed=int(((pred==y)&(base!=y)).sum())
    broken=int(((pred!=y)&(base==y)).sum())
    return dict(n=len(y),coverage=1.,threshold=t,accuracy=(tp+tn)/len(y),precision=tp/max(1,tp+fp),
      recall=tp/(tp+fn),f1=f1,negative_f1=neg,macro_f1=(f1+neg)/2,weighted_f1=((tp+fn)*f1+(tn+fp)*neg)/len(y),
      specificity=tn/(tn+fp),balanced_accuracy=(tp/(tp+fn)+tn/(tn+fp))/2,
      roc_auc=roc_auc_score(y,p),pr_auc=auc(rc,pr),average_precision=average_precision_score(y,p),
      log_loss=log_loss(y,p),brier=float(np.mean((p-y)**2)),tn=tn,fp=fp,fn=fn,tp=tp,
      fixed=fixed,broken=broken,net=fixed-broken)

def bootstrap(y,p,b,groups):
    # Paired bootstrap by normalized family, NOT independent incidents.
    _,inv=np.unique(groups,return_inverse=True)
    ok=np.bincount(inv,weights=p==y)
    ref=np.bincount(inv,weights=b==y)
    size=np.bincount(inv)
    rng=np.random.default_rng(42)
    estimates=[]
    for _ in range(2000):
        ids=rng.integers(len(size),size=len(size))
        estimates.append([ok[ids].sum()/size[ids].sum(),(ok[ids]-ref[ids]).sum()/size[ids].sum()])
    return dict(zip(('accuracy','delta'),np.percentile(estimates,[2.5,97.5],axis=0).T.tolist()))
