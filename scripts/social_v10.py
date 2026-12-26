"""Approved, grouped training only. Never deploy or fit on the 2,215-row benchmark."""
from pathlib import Path
import sys,json,re,hashlib,joblib
import numpy as np
from scipy.special import expit
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion,Pipeline
from sklearn.svm import LinearSVC
from sklearn.naive_bayes import ComplementNB
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from ml.stack_v7.fit import aligned

def run(d,out):
    out.mkdir(parents=True,exist_ok=True)
    a,b=d/'pilot-v5',d/'validation-v6'
    tr,va,f,h=aligned(Path('outputs/social-v2'),a,b,d/'stack-v7')
    lock=json.loads((b/'frozen.json').read_text())
    assert not {x['group_id'] for x in f}&{x['group_id'] for x in h}
    assert not {x['text'] for x in tr}&{x['text'] for x in va}
    assert hashlib.sha256((a/'validation.npz').read_bytes()).hexdigest()==lock['feature_sha256']
    cache=np.load(a/'validation.npz')
    cfg=lock['candidate']
    cut=cfg['threshold']
    base=cache['x'][:,:4]@cfg['weights']
    band=np.abs(base-cut)<=.2
    assert (len(tr),len(va),band.sum())==(4438,2215,533)
    tx=[r['text'] for r in tr]
    vx=[r['text'] for r in va]
    ty=[r['label'] for r in tr]
    finance=re.compile(r"\b(?:earnings|quarterly|revenues?|dividend|market cap|share price|stocks?|shares|investors?|ipo|ebitda|venture capital|funding round|valuation|profit|nasdaq|nyse|recruiting|hiring|career|webinar|register today|conference|job opening|sponsorship|partnership|expo|keynote|award|market forecast|market research|market share)\b",re.I)
    incident=re.compile(r"\b(?:phishing|breach(?:ed|es)?|hacked|ransomware|botnet|trojan|stolen|exfiltrat\w*|infected|compromised|exploit(?:ed|ation)?|zero.day|leaked|cve[- ]\d{4}|ddos|data leak|vulnerabilit\w*|cyber.attack\w*|malicious|backdoor)\b",re.I)
    prior=np.array([-.12 if finance.search(t) and not incident.search(t) else 0 for t in vx])
    scores={'Social v6':base,'Context guard':np.where(band,base+prior,base)}
    vec=FeatureUnion([(k,TfidfVectorizer(analyzer=k,ngram_range=n,min_df=2,sublinear_tf=True,dtype=np.float32)) for k,n in [('word',(1,2)),('char_wb',(3,5))]])
    x=vec.fit_transform(tx)
    v=vec.transform(vx)
    probs=[]
    for name,m in [('Logistic',LogisticRegression(C=4,class_weight='balanced',max_iter=500)),('Margin',LinearSVC(C=.38,class_weight='balanced',random_state=19)),('Complement',ComplementNB(alpha=.5))]:
        m.fit(x,ty)
        p=expit(3*m.decision_function(v)) if name=='Margin' else m.predict_proba(v)[:,1]
        probs.append(p)
        joblib.dump(Pipeline([('tfidf',vec),('classifier',m)]),out/(name+'.joblib'),compress=3)
        scores[name+' specialist']=p-.5+cut
        scores[name+' blend']=np.where(band,base+.115*(p-.5),base)
    q=np.median(probs,axis=0)
    scores['Guarded consensus']=np.where(band,base+.12*(q-.5)+prior,base)
    scores['Unanimous']=np.where(band&((np.max(probs,axis=0)<.30)|(np.min(probs,axis=0)>.70)),base+.14*(q-.5),base)
    # Separate register-specific fit, using the same approved training partition.
    ix=[i for i,r in enumerate(tr) if r['source']=='cti-ann-x']
    assert len(ix)==2452
    sx=[tx[i] for i in ix]
    sy=[ty[i] for i in ix]
    print('Social training rows / positives',len(sx),sum(sy))
    from sklearn.base import clone
    social=Pipeline([('tfidf',clone(vec)),('classifier',LogisticRegression(C=3,class_weight='balanced',max_iter=500))])
    social.fit(sx,sy)
    joblib.dump(social,out/'Social-only.joblib',compress=3)
    sp=social.predict_proba(vx)[:,1]
    scores['Social-only specialist']=sp-.5+cut
    scores['Social-only blend']=np.where(band,base+.1*(sp-.5),base)
    # Reuse local zero-shot votes only after matching the entire ordered text input.
    routed=[t for t,flag in zip(vx,band) if flag]
    key=hashlib.sha256(json.dumps(routed,ensure_ascii=False).encode()).hexdigest()
    def votes(model):
        data=json.loads((d/'social-v9/run'/(model+'_private.json')).read_text())
        assert data['recipe']['input_sha256']==key and data['recipe']['n']==len(routed)==len(data['votes'])
        assert set(data['votes'])<=set('TGIU')
        z=np.zeros(len(vx),dtype=int)
        z[band]=[{'T':1,'G':-1,'I':-1,'U':0}[v] for v in data['votes']]
        return z
    lm,nli=votes('qwen'),votes('deberta')
    agree=np.where(lm==nli,lm,0)
    support=np.sign(sp-.5)
    signed=np.where((support==lm)&(np.sign(q-.5)==lm),lm,0)
    for label,vote in [('Semantic agreement',agree),('Social + semantic',signed),('Four-way agreement',np.where(signed==nli,signed,0))]:
        scores[label]=base+.05*vote
    scores['Qwen narrow review']=np.where(band & (np.abs(base-cut)<=.05) & (lm!=0),cut+.1*lm,base)
    scores['Threat corroboration']=np.where((agree==1)&(support==1),base+.05,base)
    decisions={name:p>=cut for name,p in scores.items()}
    np.savez_compressed(out/'predictions.npz',**decisions)
    y=np.array([r['label'] for r in va])
    assert np.array_equal(y,cache['y'])
    ref=decisions['Social v6']==y
    assert ref.sum()==1924
    results=[]
    for name,p in decisions.items():
        tn,fp,fn,tp=map(int,confusion_matrix(y,p,labels=[0,1]).ravel())
        good=p==y
        hard=int(good[band].sum())
        htp=int(sum(p&band&(y==1)))
        results.append(dict(name=name,correct=tn+tp,n=len(y),accuracy=float(good.mean()),coverage=1,
            precision=tp/max(1,tp+fp),recall=tp/(tp+fn),f1=2*tp/(2*tp+fp+fn),
            tn=tn,tp=tp,fp=fp,fn=fn,fixed=int(sum(good&~ref)),broken=int(sum(~good&ref)),
            difficult=hard,difficult_tp=htp,passed=tn+tp>=1994 and tp>=886 and hard>=420 and htp>=192))
        print(name,tn+tp,tp,fp,fn,flush=True)
    (out/'metrics.json').write_text(json.dumps(dict(approved=len(tr),training_positives=sum(ty),social_only=len(sx),social_positives=sum(sy),validation=len(va),results=results,
        baseline_hash=lock['feature_sha256'],test_scored=False,production_changed=False),indent=2))

if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
