"""Train a fresh word/character SVM, neighbor bank and auxiliary-style model for each fold."""
import json,sys,time,warnings
from pathlib import Path
from collections import Counter
import numpy as np,joblib,sklearn
from scipy.special import expit
from sklearn.exceptions import ConvergenceWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline,FeatureUnion
from sklearn.svm import LinearSVC
from ml.pilot.commonio import dump,table,sha
from ml.pilot.starter import digest
from ml.pilot.features import neighbors
from ml.auxiliary_trial import fit as auxiliary,predict
from .cohort import read,load,inputs,verify,SEED
COLS=['p_social_svm','p_neighbors','p_aux_svm']
SIX=['v4','candidate','securebert','svm','neighbor','kwon']
def precommit(out):
    settings=dict(ordered=COLS,seed=SEED,fold_count=5,threshold=.5,C=1.,solver='lbfgs',max_iter=2000,
      classifier_versions=['ml.train_social_cpu LinearSVC C=.15','ml.social_review_trial nine-neighbor bank','ml.auxiliary_trial balanced LinearSVC C=.5'],
      score_rules=['expit(3*margin)','similarity^4 weights with .05/.10 smoothing','expit(3*margin)'],
      input='ml.social_dataset.normalize, text only. Fresh vocabulary and IDF on training side of each fold.',
      excluded=['SecureBERT missing fold-specific fits','v4 and masked E3 depend on SecureBERT','no reuse of legacy fitted models as stack features'],
      comparisons={'primary':COLS,'no_aux':COLS[:2],'no_neighbors':[COLS[0],COLS[2]],'no_main':COLS[1:]},
      six_vote=SIX,policy='Fixed majority of the six supplied streams, tie to v6. Secondary validation-only diagnostic.',
      selection='Primary alone eligible. Require more correct, FP and FN both lower, recall >= v6 and >= 0.8686, complete coverage.',
      code_sha={f.name:sha(f) for f in [Path(__file__),Path(__file__).with_name('cohort.py')]})
    dest=out/'precommit.json'
    if dest.exists():
        if load(dest)!=settings:raise ValueError('Precommit changed')
    else:dump(dest,settings)
    return settings

def aligned(root,prev,v6,out):
    train,validation,_,_=inputs(root,prev,v6,out)
    plan=load(out/'plan.json')
    verify(out/'folds.csv',plan['fold_digest'])
    rows=read(out/'folds.csv')
    lookup={r['id']:r for r in train}
    split=[r for r in rows if r['split']=='oof']
    held=rows[len(split):]
    if len(rows)!=len({r['id'] for r in rows}) or len(split)!=plan['eligible'] or len(held)!=len(validation):
        raise ValueError('Invalid counts')
    ordered=[lookup[r['id']] for r in split]
    if any(r['id']!=t['id'] or int(r['label'])!=t['label'] for r,t in zip(rows,ordered+validation)):raise ValueError('Canonical mismatch')
    by={}
    for r in rows:
        if by.setdefault(r['group_id'],r['fold'])!=r['fold']:raise ValueError('Family overlap')
    if {r['fold'] for r in split}!=set('01234') or {r['fold'] for r in held}!={'heldout'}:raise ValueError('Fold set')
    if {r['id'] for r in rows}&set(load(out/'kit/review_only_ids.json')):raise ValueError('Pilot contamination')
    return ordered,validation,split,held

def models(train):
    x=[r['text'] for r in train];y=np.asarray([r['label'] for r in train])
    lexical=Pipeline([('features',FeatureUnion([
        ('word',TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True)),
        ('char',TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=3,sublinear_tf=True,max_features=100000))])),
        ('svm',LinearSVC(C=.15,dual=True,max_iter=4000,random_state=42))]).fit(x,y)
    vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True,dtype=np.float32)
    bank=dict(vec=vec,bank=vec.fit_transform(x),labels=y)
    aux=auxiliary(train,False)
    return lexical,bank,aux

def scores(pack,rs):
    tx=[r['text'] for r in rs]
    svm,bank,aux=pack
    x=np.column_stack([expit(3*svm.decision_function(tx)),neighbors(bank,tx),predict(aux,tx)])
    if x.shape!=(len(tx),3) or not np.isfinite(x).all() or x.min()<0 or x.max()>1:raise ValueError('Invalid scores')
    return x

def fitrun(root,prev,v6,out):
    settings=precommit(out)
    tr,va,split,held=aligned(root,prev,v6,out)
    folds=np.array([int(r['fold']) for r in split])
    oof=np.full((len(tr),3),np.nan)
    ck=out/'checkpoints';ck.mkdir(exist_ok=True)
    log=[]
    warnings.simplefilter('error',ConvergenceWarning)
    for k in range(6):
        start=time.perf_counter()
        full=k==5
        name='full' if full else 'fold_'+str(k)
        train=tr if full else [r for i,r in enumerate(tr) if folds[i]!=k]
        targets=va if full else [r for i,r in enumerate(tr) if folds[i]==k]
        if set(r['id'] for r in train)&set(r['id'] for r in targets):raise ValueError('Not held out')
        signature=digest(json.dumps([settings,[r['id'] for r in train],[r['id'] for r in targets],sha(out/'folds.csv')]))
        file=ck/(name+'.npz')
        if file.exists():
            cache=np.load(file)
            if str(cache['signature'])!=signature:raise ValueError('Bad fold cache')
            pred=cache['x']
        else:
            pack=models(train)
            pred=scores(pack,targets)
            if full:
                with (ck/'base.joblib').open('xb') as f:joblib.dump(pack,f,compress=3)
            with file.open('xb') as f:np.savez_compressed(f,signature=signature,x=pred)
            del pack
        if full:val=pred
        else:oof[folds==k]=pred
        log.append(dict(model_fit=name,fit_rows=len(train),score_rows=len(targets),seconds=time.perf_counter()-start,
             input_digest=signature,score_digest=sha(file)))
        print(name,len(train),len(targets),round(log[-1]['seconds'],1),flush=True)
    if not np.isfinite(oof).all() or not np.isfinite(val).all():raise ValueError('Missing scores')
    verify(v6/'helper/finalist.csv','803c09e60447f6047fcaa207bd8f51cffa14010751832972201a3efec385aeae')
    saved=read(v6/'helper/finalist.csv')
    ref={r['id']:r['prediction'] for r in saved}
    if len(ref)!=len(saved) or set(ref)!={r['id'] for r in held}:raise ValueError('Lost v6 IDs')
    for name,manifest,x in [('oof',split,oof),('validation',held,val)]:
        rows=[dict(**r,v6=ref[r['id']] if name=='validation' else '',
             use_status='evaluation_approved' if name=='validation' else 'train_approved',
             **dict(zip(COLS,x[i]))) for i,r in enumerate(manifest)]
        table(out/(name+'.csv'),rows)
    table(out/'fit_log.csv',log)
    dump(out/'scores.json',dict(sklearn=sklearn.__version__,numpy=np.__version__,ntrain=len(tr),nval=len(va),
         oof=sha(out/'oof.csv'),validation=sha(out/'validation.csv'),base=sha(ck/'base.joblib'),precommit=sha(out/'precommit.json')))
if __name__=='__main__':fitrun(*map(Path,sys.argv[1:]))
