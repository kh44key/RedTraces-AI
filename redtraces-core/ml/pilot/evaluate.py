"""Compare locked models with full coverage. No dependences on test-tuned parameters."""
from pathlib import Path
from collections import Counter,defaultdict
import json,re,sys,time,csv
import numpy as np
from sklearn.metrics import roc_curve,precision_recall_curve
from ml.benchmark_social import parts,key,near
from ml.auxiliary_trial import prepare_aux,read_sample
from .starter import digest
from .select import score
from .metrics import summary,bootstrap
from .commonio import dump,table,sha
patterns=dict(promotion=r'\b(?:job|hiring|hire|career|jobs|register|course|webinar|training|sale|discount|buy|join|offer|sign up|subscribe|free)\b',
  terminology=r'\b(?:cyber\w*|hack\w*|security|privacy|encrypt\w*|firewall|antivirus)\b',
  threat=r'\b(?:attack\w*|exploit\w*|phish\w*|malware|ransomware|breach\w*|compromis\w*|trojan|infect\w*|botnet|vulnerab\w*|cve)\b',
  phishing=r'\bphish\w*',malware=r'\b(?:malware|ransomware|trojan|virus|botnet)\b',
  vulnerability=r'\b(?:cve|vulnerab\w*|patch\w*|zero.day|exploit\w*)\b',breach=r'\b(?:breach\w*|leak\w*|stolen|compromis\w*)\b',
  link=r'\bURL\b',repost=r'^rt\b')

def groupstats(split,rs,tokens,conflicts,dups):
    info={}
    masks={}
    for typ,keys in [('text',[r['text'] for r in rs]),('normalized',list(map(key,rs))),('tokens112',tokens)]:
        if not len(keys):continue
        g=defaultdict(list)
        for i,k in enumerate(keys):g[k].append(i)
        bad=np.zeros(len(rs),bool)
        unavoidable=0
        for k,ix in g.items():
            if len(ix)<2:continue
            pos=sum(rs[i]['label'] for i in ix)
            item=dict(split=split,method=typ,family=digest(k),n=len(ix),positive=pos,negative=len(ix)-pos)
            dups.append(item)
            if 0<pos<len(ix):
                conflicts.append(item)
                bad[ix]=True
                unavoidable+=min(pos,len(ix)-pos)
        masks[typ]=bad
        info[typ]=dict(extra=len(keys)-len(g),conflicting_groups=len({keys[i] for i in np.where(bad)[0]}),conflicting_rows=int(bad.sum()),minimum_errors=unavoidable)
    return info,masks

def slices(rows,x,y,p,a,bad):
    tx=[r['text'] for r in rows]
    w=np.array([len(t.split()) for t in tx])
    short=np.array([len(t)<80 for t in tx])
    conf=np.maximum(p,1-p)
    votes=(x[:,:3]>=.5).sum(1)
    yield 'source CyberTweets / X',w>=0
    for lo,hi in [(1,5),(6,10),(11,20),(21,50),(51,10**6)]:
        yield f'{lo}-{hi} words' if lo!=51 else '51+ words',(w>=lo)&(w<=hi)
    for k,v in bad.items():yield 'conflict '+k,v
    yield '<80 chars',short
    yield '80+ chars',~short
    yield 'short and mixed',short&bad['normalized']
    yield 'short or mixed',short|bad['normalized']
    yield 'neither',~short&~bad['normalized']
    yield 'disagree',(votes==1)|(votes==2)
    yield 'unanimous',(votes==0)|(votes==3)
    for i in range(5,10):
        yield f'score {i*10}-{i*10+10}',(conf>=i/10)&(conf<((i+1)/10 if i<9 else 1.01))
    for k,pat in patterns.items():yield k,np.array([bool(re.search(pat,t,re.I)) for t in tx])

def evaluate(root,out):
    lock=json.loads((out/'selection.json').read_text())
    if any(sha(out/f)!=v for f,v in lock['files'].items()) or lock['selector_sha256']!=sha(Path(__file__).with_name('select.py')):raise ValueError('Selection changed')
    if sha(root/'social_v2.jsonl.gz')!=lock['environment']['input_sha256']:raise ValueError('Changed data')
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    with (out/'validation.csv').open(encoding='utf-8-sig') as f:fits={r['model']:r for r in csv.DictReader(f)}
    results=[];errors=[];dups=[];conflicts=[];curves=[];report={};comp=[]
    report['train']=groupstats('train',tr,[],conflicts,dups)[0]
    for split,rs in [('validation',va),('test',te)]:
        f=np.load(out/(split+'.npz'))
        x,y=f['x'],f['y']
        if not np.array_equal(y,[r['label'] for r in rs]):raise ValueError('labels mismatch')
        info,bad=groupstats(split,rs,f['tokens'],conflicts,dups)
        report[split]=info
        for name,cfg in lock['configs'].items():
            start=time.perf_counter()
            p=score(cfg,x)
            elapsed=(time.perf_counter()-start)*1e6/len(y)
            if split=='validation' and cfg['kind']=='stack':p=np.load(out/'stack_oof.npy')
            pred=(p>=cfg['threshold']).astype(int)
            if name=='E0-v4':base=pred
            m=summary(y,p,cfg['threshold'],base)
            print(split,name,m['tn']+m['tp'],m['fp'],m['fn'],flush=True)
            if split=='validation' and m['fp']!=int(fits[name]['fp']):raise ValueError('replay')
            if name=='E0-v4' and [m['tn'],m['fp'],m['fn'],m['tp']]!=([1043,152,141,879] if split=='validation' else [1134,198,186,1032]):raise ValueError('Baseline parity')
            results.append(dict(model=name,split=split,**m,fit_s=fits[name]['fit_s'],train_loss=fits[name]['train_loss'],fusion_us_row=elapsed,validation_logloss=fits[name]['log_loss']))
            for k,z in slices(rs,x,y,p,pred,bad):
                fp=int((z&(pred==1)&(y==0)).sum());fn=int((z&(pred==0)&(y==1)).sum())
                errors.append(dict(split=split,model=name,category=k,n=z.sum(),fp=fp,fn=fn,errors=fp+fn,rate=(fp+fn)/z.sum() if z.any() else None))
            fp,tp,_=roc_curve(y,p)
            pr,rc,_=precision_recall_curve(y,p)
            for kind,u,v in [('ROC',fp,tp),('PR',rc,pr)]:
                for i in np.unique(np.linspace(0,len(u)-1,min(300,len(u))).astype(int)):
                    curves.append(dict(split=split,model=name,curve=kind,x=u[i],y=v[i]))
            if name in ('E0-v4',lock['winner']):
                info[name]=dict(**m,interval=bootstrap(y,pred,base,list(map(key,rs))))
            if name==lock['winner']:
                comp.extend(dict(split=split,index=i,reference=int(y[i]),v4=int(base[i]),candidate=int(pred[i]),change='same' if pred[i]==base[i] else ('fixed' if pred[i]==y[i] else 'broken')) for i in range(len(y)))
    table(out/'experiment_results.csv',results)
    table(out/'errors.csv',errors)
    table(out/'duplicate_analysis.csv',dups)
    table(out/'label_conflicts.csv',conflicts)
    table(out/'curves.csv',curves)
    table(out/'paired_private.csv',comp)
    dump(out/'baseline_evaluation.json',report)
    aux,counts=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),tr+va+te)
    overlaps={}
    for name,a,b in [('train_validation',tr,va),('train_test',tr,te),('validation_test',va,te),('aux_test',aux,te)]:
        overlaps[name]=dict(exact=len(set(map(key,a))&set(map(key,b))),**near(a,b))
    dump(out/'overlap.json',dict(auxiliary=counts,pairs=overlaps))
if __name__=='__main__':evaluate(*map(Path,sys.argv[1:3]))
