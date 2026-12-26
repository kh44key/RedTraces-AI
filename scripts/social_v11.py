"""Academic experiment on approved data. All messages, vectors and checkpoints stay local."""
from collections import Counter
import csv, hashlib, io, json, sys, zipfile
from pathlib import Path
import joblib
import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.metrics import confusion_matrix
from sklearn.feature_extraction.text import HashingVectorizer, TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.linear_model import LogisticRegression
from ml.stack_v7.cohort import canon, inputs, markers
from ml.stack_v7.fit import aligned
from ml.social_dataset import normalize
from research_counts import archive

RULES = {"auxiliary": ["TelePhish: phishing vs other", "Telegram: spam vs ham"],
         "excluded": ["CybAttT", "all live posts", "all 663 review records", "test"],
         "near": 0.86, "seed": 71, "band": 0.20, "delta": 0.055,
         "decision": "Frozen v6 plus fixed auxiliary margin or confidence gate inside the routing band only."}

def task_files(folder):
    with zipfile.ZipFile(folder/'TelePhish.zip') as z:
        with z.open(max(z.infolist(),key=lambda f:f.file_size)) as src:
            rows=csv.DictReader(io.TextIOWrapper(src,encoding='utf-8-sig',newline=''))
            yield 'phishing',((r['message_content'],int(r['is_phishing']=='TRUE')) for r in rows if r['is_phishing'] in ('TRUE','FALSE'))
    with (folder/'telegram-spam-ham.csv').open(encoding='utf-8-sig',newline='') as src:
        yield 'spam',((r['text'],int(r['text_type']=='spam')) for r in csv.DictReader(src) if r['text_type'] in ('spam','ham'))

def sanitize(rows,blocked,screen,bank):
    # Reject placeholders, conflicting labels, repeated templates, incident families and close variants.
    unique={}
    counts=Counter()
    for raw,label in rows:
        counts['input']+=1
        t=normalize(raw)
        k=canon(t)
        if len(k)<22 or len(t)>2000 or len(k.split())<5:
            counts['short_or_long']+=1
            continue
        if k in unique:
            counts['duplicates']+=1
            if label!=unique[k][1]:unique[k]=(t,-1)
        else:unique[k]=(t,label)
    accepted=[]
    for t,y in unique.values():
        if y<0:counts['conflicts']+=1
        elif not blocked.isdisjoint(markers(t)):counts['protected_family']+=1
        else:accepted.append((t,y))
    keep=[]
    for i in range(0,len(accepted),64):
        batch=accepted[i:i+64]
        sim=screen.transform(canon(t) for t,_ in batch)@bank
        scores=sim.max(axis=1).toarray().ravel()
        keep.extend(r for r,s in zip(batch,scores) if s<RULES['near'])
        if i and i%12800==0:print("screened",i,flush=True)
    counts.update(near=len(accepted)-len(keep),retained=len(keep),positives=sum(y for _,y in keep))
    if not 0<counts['positives']<len(keep):raise ValueError("No usable binary labels")
    return keep,dict(counts)

def evaluate(name,y,p,band,reference,business):
    tn,fp,fn,tp=map(int,confusion_matrix(y,p,labels=[0,1]).ravel())
    good=y==p
    hard=int(good[band].sum())
    htp=int((p&band&(y==1)).sum())
    return dict(name=name,origin='v11',n=len(y),coverage=1,tn=tn,fp=fp,fn=fn,tp=tp,correct=tp+tn,
       accuracy=(tp+tn)/len(y),precision=tp/max(1,tp+fp),recall=tp/(tp+fn),f1=2*tp/(2*tp+fp+fn),
       difficult=hard,difficult_tp=htp,difficult_accuracy=hard/533,net=tp+tn-1924,gap=max(0,1994-tp-tn),
       fixed=int((good&~reference).sum()),broken=int((~good&reference).sum()),
       business_fp=int((business&p&(y==0)).sum()),passed=tp+tn>=1994 and tp>=886 and hard>=420 and htp>=192)

def run(d,folder,out):
    out.mkdir(parents=True,exist_ok=False)
    (out/'protocol.json').write_text(json.dumps(RULES,indent=2))
    checks=archive(folder)
    print('Archive verified',checks['unique'],flush=True)
    paths=(Path('outputs/social-v2'),d/'pilot-v5',d/'validation-v6',d/'stack-v7')
    tr,va,split,held=aligned(*paths)
    _,_,protected,_=inputs(*paths)
    assert len(tr)==4438 and len(va)==2215
    assert {r['group_id'] for r in split}.isdisjoint(r['group_id'] for r in held)
    cfg=json.loads((d/'validation-v6/frozen.json').read_text())
    cache=d/'pilot-v5/validation.npz'
    assert hashlib.sha256(cache.read_bytes()).hexdigest()==cfg['feature_sha256']
    data=np.load(cache)
    base=data['x'][:,:4]@cfg['candidate']['weights']
    threshold=cfg['candidate']['threshold']
    band=abs(base-threshold)<=RULES['band']
    assert band.sum()==533
    tx=[r['text'] for r in tr]
    ty=np.array([r['label'] for r in tr])
    vx=[r['text'] for r in va]
    guarded=sorted(set(tx+vx+protected))
    blocked=set(tag for t in guarded for tag in markers(t))
    screen=HashingVectorizer(analyzer='char_wb',ngram_range=(4,4),alternate_sign=False,n_features=2**21,dtype=np.float32)
    bank=screen.transform(canon(t) for t in guarded).T.tocsr()
    print('Protected screen',len(guarded),flush=True)
    aux=[]
    summary={}
    encoder=HashingVectorizer(ngram_range=(1,2),n_features=2**19,alternate_sign=True,dtype=np.float32)
    for name,rows in task_files(folder):
        cleaned,counts=sanitize(rows,blocked,screen,bank)
        summary[name]=counts
        print(name,counts,flush=True)
        x=encoder.transform(t for t,y in cleaned)
        head=LinearSVC(C=.4,class_weight='balanced',random_state=71,dual=True,max_iter=3000)
        head.fit(x,[y for t,y in cleaned])
        joblib.dump((encoder,head),out/(name+'.joblib'),compress=3)
        aux.append(np.tanh(head.decision_function(encoder.transform(tx+vx))))
        del x,head,cleaned
    del bank,blocked,guarded
    signals=np.array(aux).T
    text=TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True,dtype=np.float32)
    x=text.fit_transform(tx)
    v=text.transform(vx)
    decisions={'Social v6':base>=threshold}
    for name,indices in [('Text control',[]),('Phishing',[0]),('Spam',[1]),('Both',[0,1])]:
        features=signals[:,indices]*.6
        a=hstack([x,csr_matrix(features[:len(tx)])],format='csr')
        b=hstack([v,csr_matrix(features[len(tx):])],format='csr')
        clf=LogisticRegression(C=3,class_weight='balanced',max_iter=700,random_state=71).fit(a,ty)
        joblib.dump(dict(vectorizer=text,columns=indices,scale=.6,classifier=clf),out/('cti-'+name+'.joblib'),compress=3)
        margin=np.tanh(clf.decision_function(b)/2)
        decisions['v11 '+name]=np.where(band,base+RULES['delta']*margin,base)>=threshold
        if len(indices)==2:
            confident=band&(abs(margin)>=.60)
            decisions['v11 High confidence']=np.where(confident,base+RULES['delta']*margin,base)>=threshold
    np.savez_compressed(out/'predictions.npz',**decisions)
    # Read labels and business tags for reporting after decisions are saved.
    y=np.array([r['label'] for r in va])
    assert np.array_equal(y,data['y'])
    with (d/'validation-v6/helper/validation.csv').open(encoding='utf-8-sig') as fp:
        business=np.array([r['business'].lower() in ('true','1','yes') for r in csv.DictReader(fp)])
    ref=decisions['Social v6']==y
    assert ref.sum()==1924
    results=[]
    for name,p in decisions.items():
        assert np.array_equal(p[~band],decisions['Social v6'][~band])
        m=evaluate(name,y,p,band,ref,business)
        results.append(m)
        print(name,m['correct'],m['tp'],m['fp'],m['fn'],m['business_fp'],flush=True)
    assert results[0]['business_fp']==84
    report=dict(training=summary,cti_train=len(tr),archive_unique=checks['unique'],results=results,
                production_changed=False,test_scored=False)
    (out/'result.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':run(*map(Path,sys.argv[1:]))
