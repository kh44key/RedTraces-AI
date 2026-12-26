"""Read untouched saved validation decisions. Score pre-registered policies only."""
from pathlib import Path
import sys,re,itertools,json
import numpy as np
from scipy.special import expit
from ml.pilot.commonio import dump,table,sha
from ml.pilot.metrics import bootstrap
from ml.validation_v6.select import interval
from ml.validation_v6.export import get
from .cohort import verify,read,load
from .fit import SIX,COLS

def binary(rows,ids):
    by={r['id']:r['prediction'] for r in rows}
    if set(by)!=set(ids) or len(rows)!=len(ids) or not set(by.values())<={'0','1'}:raise ValueError('Coverage or invalid predictions')
    return np.array([int(by[i]) for i in ids])

def vote(mat,ref):
    if mat.shape!=(len(ref),6) or not np.isin(mat,[0,1]).all():raise ValueError('Six binary predictions required')
    s=mat.sum(1)
    return np.where(s==3,ref,s>3).astype(int)

def metrics(y,p,ref):
    if not len(y)==len(p)==len(ref) or set(y)!={0,1} or not np.isin(p,[0,1]).all() or not np.isin(ref,[0,1]).all():raise ValueError('Coverage')
    tn,fp,fn,tp=np.bincount(2*y+p,minlength=4).tolist()
    n=len(y)
    a=tn+tp
    fixed=int(((ref!=y)&(p==y)).sum())
    broken=int(((ref==y)&(p!=y)).sum())
    preserved=tp>=int(np.sum(ref*y)) and 10000*tp>=8686*(tp+fn)
    both=fp<int(np.sum((ref==1)&(y==0))) and fn<int(np.sum((ref==0)&(y==1)))
    lo,hi=interval(a,n)
    return dict(n=n,correct=a,accuracy=a/n,precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn),
       f1=2*tp/(2*tp+fp+fn),coverage=1.,tn=tn,fp=fp,fn=fn,tp=tp,fixed=fixed,broken=broken,net=fixed-broken,
       shared_errors=int(((ref!=y)&(p!=y)).sum()),ci_low=lo,ci_high=hi,recall_pass=preserved,both_errors_reduced=both,
       strict_above_90=10*a>9*n,all_targets=bool(10*a>9*n and preserved and both),gap=max(0,n*9//10+1-a))

def run(root,prev,v6,out,prior):
    for path,h in load(prior/'SHA256.json').items():verify(prior/path,h)
    if sha(prior/'frozen.json')!=sha(v6/'frozen.json'):raise ValueError('Frozen version mismatch')
    lock=load(v6/'frozen.json')
    for k,h in lock['model_files'].items():verify(root/k,h)
    truth,x,y,tr,va,_,_=get(root,prev,v6)
    ids=[r['id'] for r in truth]
    base=binary(read(v6/'helper/finalist.csv'),ids)
    if not np.array_equal(base,x[:,:4]@lock['candidate']['weights']>=lock['candidate']['threshold']):raise ValueError('v6 parity')
    if (metrics(y,base,base)['fp'],metrics(y,base,base)['fn'])!=(157,134):raise ValueError('Incorrect comparator')
    original={k:binary(read(v6/'helper'/(k+'.csv')),ids) for k in SIX}
    expected=load(v6/'components.json')['full_validation']['models']
    for (name,p),entry in zip(original.items(),expected):
        if any(metrics(y,p,base)[k]!=entry[k] for k in ['tn','fp','fn','tp']):raise ValueError('Component mismatch')
    mat=np.column_stack(list(original.values()))
    saved=load(out/'precommit.json')
    if saved['six_vote']!=SIX:raise ValueError('Voting plan changed')
    pred={'v6':base,**original,'six_vote':vote(mat,base)}
    exports=read(out/'validation.csv')
    if ids!=[r['id'] for r in exports] or not np.array_equal(y,[int(r['label']) for r in exports]):raise ValueError('Wrong exports')
    for k,cols in saved['comparisons'].items():
        path=out/('stack_'+k)
        p=binary(read(path/'predictions.csv'),ids)
        model=load(path/'stack.json')
        z=np.array([[float(r[col]) for col in cols] for r in exports])@model['weights']+model['intercept']
        if not np.array_equal(z>=0,p):raise ValueError('Coefficient mismatch')
        m=metrics(y,p,base)
        if any(m[c]!=load(path/'validation_metrics.json')['stack'][c] for c in ('fp','fn','tp','tn','correct')):raise ValueError('Kit mismatch')
        pred['stack_'+k]=p
    for c in COLS:pred['refit_'+c[2:]]=np.array([int(float(r[c])>=.5) for r in exports])
    table(out/'results.csv',[dict(policy=k,**metrics(y,p,base)) for k,p in pred.items()])
    def cue(s):return np.array([bool(re.search(s,r['text'],re.I)) for r in va])
    business=np.array([r['business']=='1' for r in truth]);short=np.array([r['short']=='1' for r in truth])
    informal=cue(r'\b(?:my|i|we|our|me|us|got)\b')&cue(r'\b(?:phish\w*|scam\w*|breach\w*|infect\w*|hacked|compromis\w*|stolen|locked out|ransomware|malware|leak\w*)\b')
    masks={'all':np.ones(len(y),bool),'business':business,'other_negatives':~business&(y==0),'short':short,'long':~short,'informal':informal,
        'phishing':cue(r'\bphish\w*'),'advisory':cue(r'\b(?:advisor(?:y|ies)|vulnerab\w*|patch\w*|exploit\w*|cve|update\w*|zero.day)\b')}
    errors=[]
    for group,mask in masks.items():
        for name,p in pred.items():
            tn,fp,fn,tp=np.bincount((2*y+p)[mask],minlength=4).tolist()
            errors.append(dict(group=group,policy=name,rows=int(mask.sum()),negatives=tn+fp,positives=tp+fn,
              fp=fp,fn=fn,false_alarm_rate=fp/(tn+fp) if tn+fp else None,miss_rate=fn/(tp+fn) if tp+fn else None,
              fixed=int((mask&(p==y)&(base!=y)).sum()),broken=int((mask&(p!=y)&(base==y)).sum())))
    table(out/'groups.csv',errors)
    table(out/'agreement.csv',[dict(left=a,right=b,agree=int((pred[a]==pred[b]).sum()),shared_wrong=int(((pred[a]!=y)&(pred[b]!=y)).sum()))
        for a,b in itertools.combinations(['v6']+SIX,2)])
    failed=(mat!=y[:,None]).all(1)
    info=dict(all_six_wrong=int(failed.sum()),shared_fp=int((failed&(y==0)).sum()),shared_fn=int((failed&(y==1)).sum()),
        all_six_and_v6_wrong=int((failed&(base!=y)).sum()),ties=int((mat.sum(1)==3).sum()),
        identical_to_v6={k:int((base==p).sum()) for k,p in original.items()},n=len(y),approved_for_production=False,
        historical_scored=False,pilot_scored=False,eligible_for_new_holdout=False)
    groups=[r['group_id'] for r in read(out/'validation.csv')]
    info['bootstrap']={k:bootstrap(y,pred[k],base,groups) for k in ['v6','six_vote','stack_primary']}
    info['eligible_for_new_holdout']=bool(metrics(y,pred['stack_primary'],base)['both_errors_reduced'] and metrics(y,pred['stack_primary'],base)['recall_pass'])
    dump(out/'overlap.json',info)
    print(info,flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
