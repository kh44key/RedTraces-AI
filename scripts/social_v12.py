"""Isolated weak-supervision experiment. Keep labels, weights and predictions outside Git."""
import csv,hashlib,json,subprocess,sys,io
from collections import Counter
from pathlib import Path
import joblib
import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer,TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from ml.stack_v7.fit import aligned
from ml.stack_v7.cohort import inputs,markers,canon
from social_v11 import sanitize,evaluate

COMMIT="d68ba901fd9078827f2c7cfec2857f1e1386616c"
SHA="165dc341d124da6c9a280e6661b0a25d907e57a1c0e923ab0608d38de6c05d26"
LABELS={"CSI-Negative":0,"CSI-Positive":1}
def main(d,run):
    out=run/'trial'
    out.mkdir(exist_ok=False)
    policy=dict(seed=71,weak_weight=.15,band=.2,deltas=[.05,.12],source_commit=COMMIT,
                labels=LABELS,protected_cutoff=.86,test_scored=False,production_changed=False)
    (out/'policy.json').write_text(json.dumps(policy,indent=2))
    file=run/'weak.csv'
    assert hashlib.sha256(file.read_bytes()).hexdigest()==SHA
    args=(Path("outputs/social-v2"),d/'pilot-v5',d/'validation-v6',d/'stack-v7')
    train,val,folds,held=aligned(*args)
    _,_,extra,pilot=inputs(*args)
    assert (len(train),len(val),len(pilot))==(4438,2215,663)
    assert {t['group_id'] for t in folds}.isdisjoint(t['group_id'] for t in held)
    def read(name):
        return subprocess.check_output(["git","-C",str(run/'ann-git'),"show",COMMIT+":datasets/"+name]).decode("utf-8-sig")
    assert "CC-BY 4.0" in read("DATA_LICENSE.md")
    protected_ids={row['ID'] for row in csv.DictReader(io.StringIO(read('X-Annotated-Dataset.csv')))}
    protected_ids.update(str(r['source_record_id']).removeprefix('cti-ann-x-') for r in pilot)
    with file.open(encoding='utf-8-sig',newline='') as f:
        id_counts=Counter(r['ID'] for r in csv.DictReader(f))
    assert sum(id_counts.values())==99789
    guarded=sorted(set([r['text'] for r in train+val]+extra))
    screen=HashingVectorizer(analyzer='char_wb',ngram_range=(4,4),n_features=2**21,
                             alternate_sign=False,dtype=np.float32)
    protected=set(tag for t in guarded for tag in markers(t))
    bank=screen.transform(canon(t) for t in guarded).T.tocsr()
    with file.open(encoding='utf-8-sig',newline='') as f:
        stream=((r['summary'],LABELS[r['label']]) for r in csv.DictReader(f)
           if id_counts[r['ID']]==1 and r['ID'].isdigit() and r['ID'] not in protected_ids)
        weak,counts=sanitize(stream,protected,screen,bank)
    counts.update(original=sum(id_counts.values()),removed_id=sum(id_counts.values())-counts['input'])
    print('Screened weak supervision',counts,flush=True)
    del bank,guarded,id_counts,protected
    cfg=json.loads((d/'validation-v6/frozen.json').read_text())
    path=d/'pilot-v5/validation.npz'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==cfg['feature_sha256']
    scores=np.load(path)['x'][:,:4]@cfg['candidate']['weights']-cfg['candidate']['threshold']
    baseline=scores>=0
    band=abs(scores)<=policy['band']
    assert band.sum()==533
    tx=[r['text'] for r in train]+[t for t,y in weak]
    ty=np.array([r['label'] for r in train]+[y for t,y in weak])
    validation_text=[r['text'] for r in val]
    weights=np.r_[np.ones(len(train)),np.full(len(weak),policy['weak_weight'])]
    models={}
    for name,analyzer,span in [('Word','word',(1,2)),('Character','char_wb',(3,4))]:
        vec=TfidfVectorizer(analyzer=analyzer,ngram_range=span,max_features=95000,
                           sublinear_tf=True,min_df=4,dtype=np.float32)
        x=vec.fit_transform(tx)
        z=vec.transform(validation_text)
        model=LinearSVC(dual=True,C=.8,class_weight='balanced',random_state=71,max_iter=2500)
        model.fit(x,ty,sample_weight=weights)
        models[name]=np.tanh(model.decision_function(z))
        joblib.dump((vec,model),out/(name+'.joblib'),compress=3)
        print(name,x.shape,flush=True)
        if name=='Word':
            logit=LogisticRegression(C=4,class_weight='balanced',random_state=71,max_iter=400)
            logit.fit(x,ty,sample_weight=weights)
            models['Logistic']=np.tanh(logit.decision_function(z)/2)
            joblib.dump((vec,logit),out/'Logistic.joblib',compress=3)
        del x,z,vec,model
    vote=np.stack(list(models.values()))
    models['Median']=np.median(vote,axis=0)
    models['Agreement']=np.where((vote.min(0)>.45)|(vote.max(0)<-.45),models['Median'],0.)
    preds={}
    for name,margin in models.items():
        assert np.isfinite(margin).all()
        for delta in policy['deltas']:
            preds[f'v12 {name} {delta:.2f}']=np.where(band,scores+delta*margin>=0,baseline)
    np.savez_compressed(out/'predictions.npz',**preds)
    truth=d/'validation-v6/helper/validation.csv'
    assert hashlib.sha256(truth.read_bytes()).hexdigest()==cfg['reference_sha256']
    with truth.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    business=np.array([bool(int(r['business'])) for r in rows])
    y=np.array([int(r['label']) for r in rows])
    ref=baseline==y
    assert ref.sum()==1924 and np.array_equal(y,[r['label'] for r in val])
    results=[]
    for name,p in preds.items():
        assert np.array_equal(p[~band],baseline[~band])
        m=evaluate(name,y,p,band,ref,business)
        m['origin']='v12'
        print(name,m['correct'],m['tp'],m['fp'],m['fn'],m['fixed'],m['broken'],flush=True)
        results.append(m)
    (out/'result.json').write_text(json.dumps(dict(results=results,weak_cti=counts,policy=policy),indent=2))
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
