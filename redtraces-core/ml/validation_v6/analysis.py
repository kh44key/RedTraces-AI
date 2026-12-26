"""Post-freeze validation diagnostics only. No text, per-message predictions or IDs exported."""
import json,sys,re
from pathlib import Path
import numpy as np
from sklearn.model_selection import GroupKFold
from ml.pilot.commonio import table,dump
from ml.pilot.metrics import choose,bootstrap
from ml.pilot.intake import groups
from ml.pilot.features import incident
from .export import get,read,load
from .select import record,interval
from .variants import SEEDS

def run(root,prev,out):
    truth,x,y,tr,va,_,lock=get(root,prev,out)
    candidate=load(out/'frozen.json')['candidate']
    preds={}
    for name in ['v4','candidate','securebert','svm','neighbor','kwon','finalist','no_aux']:
        data=read(out/'helper'/(name+'.csv'))
        if [r['id'] for r in data]!=[r['id'] for r in truth]:raise ValueError('Mismatch')
        preds[name]=np.array([int(r['prediction']) for r in data])
    common=np.logical_and.reduce([p!=y for name,p in preds.items() if name not in ('finalist','no_aux')])
    cves={c for r in tr for c in incident(r['text'])}
    def cue(pat):return np.array([bool(re.search(pat,r['text'],re.I)) for r in va])
    short=np.array([r['short']=='1' for r in truth])
    biz=np.array([r['business']=='1' for r in truth])
    phish=cue(r'\bphish\w*')
    incident_cue=cue(r'\b(?:phish\w*|scam\w*|breach\w*|infect\w*|hacked|compromis\w*|stolen|locked out|ransomware|malware|leak\w*)\b')
    first=cue(r'\b(?:my|i|we|our|me|us|got)\b')
    promo=cue(r'\b(?:job|hiring|hire|career|jobs|register|course|webinar|training|sale|discount|buy|join|offer|sign up|subscribe|free)\b')
    advisory=cue(r'\b(?:advisor(?:y|ies)|vulnerab\w*|patch\w*|exploit\w*|cve|update\w*|zero.day)\b')
    masks={'all':np.ones(len(y),bool),'business':biz,'other_negative':(~biz)&(y==0),'short':short,'long':~short,
           'informal_incident_cues':first&incident_cue,'phishing_cues':phish,'phishing_short':phish&short,
           'promotion_cues':promo,'advisory_cues':advisory,'promotion_and_advisory':promo&advisory,
           'repost':cue(r'^rt\b'),'business_with_advisory_cues':biz&advisory,'link_present':cue(r'\bURL\b'),
           'shared_cve':np.array([bool(incident(r['text'])&cves) for r in va])}
    result=[]
    for group,mask in masks.items():
        for name,p in preds.items():
            tn,fp,fn,tp=np.bincount((y*2+p)[mask],minlength=4).tolist()
            result.append(dict(group=group,model=name,n=int(mask.sum()),positives=fn+tp,negatives=tn+fp,
                tn=tn,fp=fp,fn=fn,tp=tp,miss_rate=fn/(fn+tp) if fn+tp else None,false_alarm_rate=fp/(tn+fp) if tn+fp else None,
                all_six_wrong=int((mask&common).sum()),shared_fp=int((mask&common&(y==0)).sum()),shared_fn=int((mask&common&(y==1)).sum())))
    table(out/'slices.csv',result)
    # Resample only the validation folds where the decision threshold is estimated. Fixed model weights throughout.
    fam,_=groups([r['text'] for r in va],['']*len(va),[])
    ref=preds['v4']
    if candidate['bank']!='original':raise ValueError('Review updated bank before resampling')
    p=x[:,:4]@candidate['weights']
    if not np.array_equal(p>=candidate['threshold'],preds['finalist']):raise ValueError('Prediction drift')
    rows=[]
    for seed in SEEDS:
        thresholds=np.zeros(len(y))
        for train,ev in GroupKFold(5,shuffle=True,random_state=seed).split(x,y,fam):
            floor=max(float(ref[train][y[train]==1].mean()),.8473)
            thresholds[ev]=choose(y[train],p[train],floor)['threshold']
        pred=(p>=thresholds).astype(int)
        tn,fp,fn,tp=np.bincount(y*2+pred,minlength=4).tolist()
        rows.append(dict(seed=seed,n=len(y),coverage=1,tn=tn,fp=fp,fn=fn,tp=tp,accuracy=float((y==pred).mean()),
                      recall=tp/(tp+fn),precision=tp/(tp+fp),f1=2*tp/(2*tp+fp+fn),cut_min=thresholds.min(),cut_max=thresholds.max(),
                      net=int((y==pred).sum()-(y==ref).sum())))
    table(out/'stability.csv',rows)
    report=dict(n_groups=len(set(fam)),mean_accuracy=np.mean([r['accuracy'] for r in rows]),sd_accuracy=np.std([r['accuracy'] for r in rows],ddof=1),
                v4=bootstrap(y,ref,ref,fam),finalist=bootstrap(y,preds['finalist'],ref,fam))
    dump(out/'stability.json',report)
    print(report)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
