"""Tune only on validation. Fit second-level calibration using grouped out-of-fold predictions."""
from pathlib import Path
import sys,json,time,itertools
import numpy as np
from scipy.special import logit,expit
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from ml.benchmark_social import parts,key
from .metrics import thresholds,choose,summary
from .commonio import dump,table,sha

def linear(weights,cols=(0,1,2,3)):
    return dict(kind='weighted',cols=list(cols),weights=weights)

def matrix(x,mode):
    a=x[:,[0,1,2,3,7]]
    b=logit(a.clip(.001,.999))
    if mode=='raw':return a
    if mode=='logits':return b
    return np.c_[a,b,a.std(1),np.abs(a[:,0]-a[:,2]),a[:,0]*a[:,2],(a[:,:3]>=.5).sum(1)]

def score(cfg,x):
    if cfg['kind']=='weighted':return x[:,cfg['cols']]@cfg['weights']
    return expit(matrix(x,cfg['mode'])@cfg['coef']+cfg['intercept'])

def select(root,out):
    f=np.load(out/'validation.npz')
    x,y=f['x'],f['y']
    _,va,_=parts(root/'social_v2.jsonl.gz')
    if not np.array_equal(y,[r['label'] for r in va]):raise ValueError('Wrong validation order')
    groups=np.array([key(r) for r in va])
    w=[.55,.2,.2,.05]
    original=linear(w)
    prob=score(original,x)
    ref=(prob>=.53).astype(int)
    floor=float(ref[y==1].mean())
    grid=thresholds(y,prob)
    table(out/'threshold_analysis.csv',grid)
    configs={}
    records=[]
    def add(name,cfg,t=None,p=None,seconds=0,loss=None):
        if p is None:p=score(cfg,x)
        if t is None:t=choose(y,p,floor)['threshold']
        m=summary(y,p,t,ref)
        records.append(dict(model=name,split='validation',**m,fit_s=seconds,train_loss=loss,score_mode='OOF' if cfg['kind']=='stack' else 'frozen'))
        configs[name]=dict(cfg,threshold=t)
        print(name,round(t,5),m['tn']+m['tp'],m['fp'],m['fn'])
    add('E0-v4',original,.53)
    add('E1-accuracy',original,choose(y,prob,0)['threshold'])
    add('E1-F1',original,max(grid,key=lambda r:(r['f1'],r['accuracy']))['threshold'])
    add('E1-recall-floor',original)
    add('E1-monitor',original,max((r for r in grid if r['recall']>=.90),key=lambda r:(r['precision'],r['accuracy']))['threshold'])
    wo=linear([v/.95 for v in w[:3]],[0,1,2])
    add('E2-no-aux',wo,.53)
    add('E2-retuned',wo)
    add('E2-legacy',linear([.6,.2,.2],[0,1,2]),.51)
    add('E3-mask',linear(w,[0,1,7,3]),.53)
    add('E3-clean',linear(w,[0,4,5,6]),.53)
    add('E3-retuned',linear(w,[0,4,5,6]))
    add('E10-svm',linear([1],[1]),.5)
    add('E10-bert',linear([1],[0]),.56)
    add('E11-mean',linear([.25]*4))
    add('E11-vote',linear([1/3]*3,[0,1,2]),.5)
    search=[]
    for cols,a,b,c in itertools.product([[0,1,2,3],[0,4,5,6]],range(40,71,5),[10,20,30],[0,5,10]):
        if a+b+c>100:continue
        cfg=linear([a/100,b/100,(100-a-b-c)/100,c/100],cols)
        m=choose(y,score(cfg,x),floor)
        search.append(dict(cols=cols,weights=cfg['weights'],**m))
    table(out/'weights.csv',search)
    top=max(search,key=lambda r:(r['accuracy'],r['f1']))
    add('E11-weighted',linear(top['weights'],top['cols']))
    from sklearn.metrics import log_loss
    seeds=[42,137,2026]
    trials=[]
    best=None
    for mode,C in itertools.product(['raw','logits','interaction'],[.01,.1,1.,10.]):
        start=time.perf_counter()
        a=matrix(x,mode)
        oof=[]
        def fit(ix):
            return LogisticRegression(C=C,max_iter=1000).fit(a[ix],y[ix])
        for seed in seeds:
            z=np.empty(len(y))
            for tr,ev in StratifiedGroupKFold(5,shuffle=True,random_state=seed).split(a,y,groups):
                clf=fit(tr)
                z[ev]=clf.predict_proba(a[ev])[:,1]
            oof.append(z)
            trials.append(dict(mode=mode,C=C,seed=seed,loss=log_loss(y,z),**choose(y,z,floor)))
        z=np.mean(oof,axis=0)
        res=choose(y,z,floor)
        rank=res['accuracy'],res['f1'],-log_loss(y,z)
        if best is None or rank>best[0]:
            clf=fit(np.arange(len(y)))
            best=(rank,dict(kind='stack',mode=mode,C=C,coef=clf.coef_[0].tolist(),intercept=float(clf.intercept_[0]),seeds=seeds),z,time.perf_counter()-start,log_loss(y,clf.predict_proba(a)[:,1]))
    table(out/'stack_trials.csv',trials)
    add('E11-stack',best[1],None,*best[2:])
    with (out/'stack_oof.npy').open('xb') as fh:np.save(fh,best[2])
    table(out/'validation.csv',records)
    winner=max((r for r in records if r['recall']>=floor),key=lambda r:(r['accuracy'],r['f1']))['model']
    print('Selected',winner)
    dump(out/'selection.json',dict(version='social-v9-offline-1',winner=winner,validation_recall_floor=floor,configs=configs,
         environment=json.loads((out/'environment.json').read_text()),frozen_artifacts=json.loads(Path(__file__).with_name('trusted.json').read_text()),
         files={n:sha(out/n) for n in ['mask.json','validation.npz','validation.csv','stack_oof.npy']},selector_sha256=sha(__file__)))
if __name__=='__main__':select(*map(Path,sys.argv[1:3]))
