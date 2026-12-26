"""Reconstruct groups and refit each fold to verify out-of-fold score provenance independently."""
from pathlib import Path
import json,sys,hashlib
import numpy as np
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.linear_model import LogisticRegression
from ml.pilot.commonio import sha,table,dump
from .cohort import read,load,verify,inputs,families
from .fit import models,scores,COLS
from .kit_run import validate_exports
from .evaluate import binary
def replay(root,prev,v6,out):
    n,m=validate_exports(root,prev,v6,out)
    training,va,protected,_=inputs(root,prev,v6,out)
    allrows=training+va
    g,_=families([r['text'] for r in allrows]+protected,[r['doc'] for r in training]+[None]*(len(va)+len(protected)))
    outside=set(g[len(training):])
    ix=[i for i in range(len(training)) if g[i] not in outside]
    train=[training[i] for i in ix]
    expected=read(out/'oof.csv')
    held=read(out/'validation.csv')
    if [r['id'] for r in train]!=[r['id'] for r in expected] or len(train)!=n or len(va)!=m:raise ValueError('Canonical discrepancy')
    y=np.array([int(r['label']) for r in train]);grp=np.array([g[i] for i in ix])
    cv=StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=42)
    x=np.zeros((len(y),len(COLS)))
    audit=[]
    for k,(fit,ev) in enumerate(cv.split(grp,y,grp)):
        if set(grp[fit])&set(grp[ev]) or not np.array_equal(ev,[i for i,r in enumerate(expected) if int(r['fold'])==k]):raise ValueError('Fold leak')
        pack=models([train[i] for i in fit])
        x[ev]=scores(pack,[train[i] for i in ev])
        for j,c in enumerate(COLS):
            p=x[ev,j]
            pred=p>=.5
            tn,fp,fn,tp=np.bincount(2*y[ev]+pred,minlength=4).tolist()
            audit.append(dict(fold=k,component=c,fit=len(fit),held=len(ev),positive=int(y[ev].sum()),n_fit_groups=len(set(grp[fit])),n_score_groups=len(set(grp[ev])),
                shared_families=0,correct=tn+tp,fp=fp,fn=fn))
        print('rechecked',k,flush=True)
    delta=float(np.max(np.abs(x-np.array([[float(r[c]) for c in COLS] for r in expected]))))
    val=scores(models(train),va)
    dval=float(np.max(np.abs(val-np.array([[float(r[c]) for c in COLS] for r in held]))))
    if max(delta,dval)>1e-9:raise ValueError('Replay drift')
    lr=LogisticRegression(C=1.,max_iter=2000,random_state=42,solver='lbfgs').fit(x,y)
    saved=binary(read(out/'stack_primary/predictions.csv'),[r['id'] for r in held])
    if not np.array_equal(lr.predict(val),saved):raise ValueError('Stack mismatch')
    table(out/'fold_replay.csv',audit)
    dump(out/'replay.json',dict(ntrain=n,nval=m,seed=42,max_oof_delta=delta,max_validation_delta=dval,
        reproduced=int(len(saved)),n_common_families=0,validation_exclusions=0))
    print('verified all scores',delta,dval)
if __name__=='__main__':replay(*map(Path,sys.argv[1:]))
