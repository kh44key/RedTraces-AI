"""Choose exactly one candidate by validation only. Compare single-factor changes."""
import sys,json,math,itertools
from pathlib import Path
from collections import Counter
import numpy as np
from ml.pilot.commonio import dump,table,sha
from ml.pilot.metrics import choose,summary,bootstrap
from ml.benchmark_social import key
from ml.social_dataset import normalize
from .export import load,get,savepred,run_check,read
from .variants import SEEDS

BASE=[.55,.2,.2,.05]
def interval(correct,n):
    # Wilson, conditional on this sample. Does not account for model selection.
    z=1.95996398454
    p=correct/n
    h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))
    return [(p+z*z/(2*n)+s*h)/(1+z*z/n) for s in (-1,1)]

def record(y,p,t,base):
    m=summary(y,p,t,base)
    correct=m['tp']+m['tn']
    lo,hi=interval(correct,len(y))
    return dict(**m,correct=correct,ci_low=lo,ci_high=hi,gap=max(0,len(y)*9//10+1-correct),recall_preserved=m['tp']>=int(np.sum(base*y)))

def decision(y,pred,ref):
    if len(y)==0 or len(pred)!=len(y) or len(ref)!=len(y) or any(not np.isin(z,[0,1]).all() for z in (y,pred,ref)) or set(y)!={0,1}:
        raise ValueError('Full coverage and both classes required')
    return bool(10*np.sum(y==pred)>9*len(y) and np.sum(y*pred)>=np.sum(y*ref) and 10000*np.sum(y*pred)>=8473*y.sum())

def run(root,prev,out):
    if not (out/'verification.json').exists():raise ValueError('Verify first')
    truth,x,y,tr,va,_,lock=get(root,prev,out)
    arr=x[:,:4]
    base=(arr@BASE>=.53).astype(int)
    floor=max(.8473,float(base[y==1].mean()))
    v=np.load(out/'variants.npz')
    nn={'original':x[:,2],'prior':x[:,7],'mixed':v['mixed'],'mean':np.mean([v[str(s)] for s in SEEDS],axis=0)}
    for s in SEEDS:nn[str(s)]=v[str(s)]
    records=[];configs={};preds={}
    def add(name,weights=BASE,bank='original',t=.53,eligible=True):
        if not math.isclose(sum(weights),1) or min(weights)<0:raise ValueError('Weights')
        mat=arr.copy()
        mat[:,2]=nn[bank]
        p=mat@weights
        if t is None:t=choose(y,p,floor)['threshold']
        m=record(y,p,t,base)
        preds[name]=(p>=t).astype(int)
        configs[name]=dict(weights=list(weights),bank=bank,threshold=float(t))
        records.append(dict(model=name,eligible=bool(eligible and m['recall_preserved'] and m['coverage']==1),**m))
    add('A_v4')
    remove=[.55/.95,.2/.95,.2/.95,0.]
    add('A_no_aux',remove)
    add('B_prior_mask',bank='prior')
    add('B_no_mixed',bank='mixed')
    for s in SEEDS:add('B_seed_'+str(s),bank=str(s),eligible=False)
    add('B_representative_mean',bank='mean')
    check=load(out/'verification.json')
    from scipy.special import expit
    add('C_SVM',[0,1,0,0],t=float(expit(3*check['svm_margin'])))
    add('C_BERT',[1,0,0,0],t=check['bert_probability'])
    for name,index in [('C_neighbor',2),('C_auxiliary',3)]:add(name,[float(i==index) for i in range(4)],t=.5)
    if not all(np.any((preds[k]==y)&(base!=y)) for k in ['C_SVM','C_BERT','C_neighbor','C_auxiliary']):
        raise ValueError('No complementary mistakes')
    # Each family changes a single factor, including an explicitly separate threshold trial.
    add('E_v4_cut',t=None)
    add('E_no_aux_cut',remove,t=None)
    add('E_equal_fixed',[.25]*4)
    add('E_equal_cut',[.25]*4,t=None)
    add('E_mean_bank_cut',bank='mean',t=None)
    add('E_screen_cut',bank='mixed',t=None)
    for index,name in enumerate(['svm','neighbors','auxiliary'],1):
        for step in [-.05,.05]:
            weights=BASE.copy()
            weights[0]=round(weights[0]-step,2)
            weights[index]=round(weights[index]+step,2)
            k='E_'+name+('_less' if step<0 else '_more')
            add(k,weights)
            add(k+'_cut',weights,t=None)
    # Evaluate an earlier fixed grid winner without refitting the grid.
    w=lock['configs']['E11-weighted']
    if w['cols']==[0,4,5,6]:
        p=x[:,w['cols']]@w['weights']
        records.append(dict(model='E_prior_weight_grid',eligible=False,**record(y,p,w['threshold'],base)))
    best=max((r for r in records if r['eligible'] and r['model']!='A_v4'),key=lambda r:(r['correct'],r['tp'],-r['broken']))
    name=best['model']
    if best['correct']<int((base==y).sum()):raise ValueError('No non-regressing candidate')
    pred=preds[name]
    seeds=[]
    for s in SEEDS:
        z=next(t for t in records if t['model']=='B_seed_'+str(s))
        seeds.append(z['accuracy'])
    gains=bootstrap(y,pred,base,list(map(key,va)))
    cfg=configs[name]
    manifest=dict(version='social-v6-validation-1',status='frozen for independent evaluation only',chosen=name,candidate=cfg,
        baseline=configs['A_v4'],selection_rule='max correct then TP then fewest new errors, nonseed aggregate only',
        seed_values=SEEDS,seed_accuracy=seeds,seed_sd=float(np.std(seeds,ddof=1)),seed_range=[min(seeds),max(seeds)],
        paired_group_bootstrap=gains,validation_recall_floor=floor,validation=best,validation_target=decision(y,pred,base),fresh_holdout=None,
        components=['SecureBERT expit(margin)','LinearSVC expit(3*margin)','nine neighbors','Kwon expit(3*margin)'],
        normalizer='ml.social_dataset.normalize',length=112,model_files=lock['frozen_artifacts'],dataset_sha256=sha(root/'social_v2.jsonl.gz'),
        reference_sha256=sha(out/'helper/validation.csv'),feature_sha256=sha(prev/'validation.npz'),
        masks_sha256=sha(out/'bank_masks.json'),prior_mask_sha256=sha(prev/'mask.json'),environment=lock['environment'],
        code={str(p.relative_to(Path(__file__).resolve().parents[2])).replace('\\','/'):sha(p) for p in [Path(__file__).resolve(),*[Path(__file__).resolve().parents[1]/f for f in ('social_dataset.py','pilot/features.py','validation_v6/variants.py','validation_v6/fresh.py')],Path(__file__).resolve().parents[2]/'common/social_checkpoint.py']})
    table(out/'comparison.csv',records)
    dump(out/'configs.json',configs)
    savepred(out,'finalist',truth,pred)
    run_check(out,'finalist_comparison',['v4.csv','finalist.csv'])
    dump(out/'frozen.json',manifest)
    print(name,cfg,best['correct'],best['fp'],best['fn'],gains,seeds,flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
