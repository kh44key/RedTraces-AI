"""Validate frozen score provenance and run the supplied helper locally."""
from pathlib import Path
import csv,sys,json,subprocess
import numpy as np
from scipy.special import expit
from ml.pilot.commonio import table,dump,sha
from ml.pilot.starter import digest
from ml.benchmark_social import parts
from ml.social_review_trial import cache_key,replay
from ml.auxiliary_trial import read_sample,prepare_aux
from ml.pilot.select import score
from ml.pilot.features import runtime
from ml.pilot.metrics import summary

def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def read(f):
    with f.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream,strict=True))
def run_check(out,name,paths,group=True):
    expected=load(out/'reference.json')['validation']
    args=['validation_check.py','validation.csv',*paths,'--expected',str(expected)]
    if group:args+=['--group','business','--group','short']
    raw=subprocess.check_output([sys.executable,*args],cwd=out/'helper',text=True)
    result=json.loads(raw)
    dump(out/(name+'.json'),result)
    print(name,'shared',result['full_validation']['all_wrong'],flush=True)

def get(root,prev,out):
    ref=load(out/'reference.json')
    file=out/'helper/validation.csv'
    if sha(file)!=ref['validation_sha256']:raise ValueError('Changed validation')
    truth=read(file)
    if len({r['id'] for r in truth})!=len(truth) or len(truth)!=ref['validation']:raise ValueError('IDs')
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    if digest(json.dumps([r['text'] for r in va],ensure_ascii=False))!=ref['ordered_text_sha256']:raise ValueError('Changed row order')
    lock=load(prev/'selection.json')
    if sha(prev/'validation.npz')!=lock['files']['validation.npz']:raise ValueError('Changed predictions')
    f=np.load(prev/'validation.npz')
    y=np.array([int(r['label']) for r in truth])
    if not np.array_equal(f['y'],y) or not np.array_equal([r['label'] for r in va],y):raise ValueError('Labels misaligned')
    x=f['x']
    if x.shape!=(len(y),8) or not np.isfinite(x).all() or np.any((x<0)|(x>1)):raise ValueError('Features')
    return truth,x,y,tr,va,te,lock

def savepred(out,name,truth,p):
    if len(truth)!=len(p) or not np.isin(p,[0,1]).all():raise ValueError('Coverage')
    table(out/'helper'/(name+'.csv'),[dict(id=r['id'],prediction=int(v)) for r,v in zip(truth,p)])

def run(root,prev,out,archive):
    for name,h in load(archive/'checksums.json').items():
        if sha(archive/name)!=h:raise ValueError('Previous audit changed '+name)
    for name,h in {'test_validation_check.py':'44458735171b1820980cd63e9e2e5ec623298d80836ca966e4c31ab509e15453','validation_check.py':'389a2c37694032ce79ae829fdb4f5fb110e02e89635a7bb229a3c580b2b2a9d0'}.items():
        if sha(out/'helper'/name)!=h:raise ValueError('Unknown helper')
    if sha(prev/'selection.json')!=sha(archive/'selection.json'):raise ValueError('Selection mismatch')
    truth,x,y,tr,va,te,lock=get(root,prev,out)
    svm,bank,aux=runtime(root)
    if not np.array_equal(bank['labels'],[r['label'] for r in tr]):raise ValueError('Wrong bank')
    ck=cache_key(root)
    if ck!=lock['environment']['cache'] or not np.allclose(x[:,0],expit(replay(prev/'parity'/ck,va,'validation')),atol=1e-12,rtol=0):
        raise ValueError('BERT cache')
    m=load(root/'cpu_results.json')
    bert=load(root/'runtime/rt_social_v3/results.json')['standalone_test']['threshold']
    scores={'v4':(score(lock['configs']['E0-v4'],x),.53),
            'candidate':(score(lock['configs']['E3-mask'],x),.53),
            'clean':(score(lock['configs']['E3-clean'],x),.53),
            'svm':(x[:,1],float(expit(3*m['threshold']))),'svm_zero':(x[:,1],.5),
            'securebert':(x[:,0],bert),'neighbor':(x[:,2],.5),'kwon':(x[:,3],.5),
            'no_aux':(score(lock['configs']['E2-no-aux'],x),.53)}
    results=[]
    base=(scores['v4'][0]>=.53).astype(int)
    for name,(p,t) in scores.items():
        pred=(p>=t).astype(int)
        report=summary(y,p,t,base)
        if name=='svm' and [[report['tn'],report['fp']],[report['fn'],report['tp']]]!=m['validation']['confusion']:raise ValueError('SVM mismatch')
        if name in ('v4','candidate','clean','svm_zero','securebert','no_aux'):
            tag=dict(v4='E0-v4',candidate='E3-mask',clean='E3-clean',svm_zero='E10-svm',securebert='E10-bert',no_aux='E2-no-aux')[name]
            old=next(r for r in read(archive/'experiment_results.csv') if r['model']==tag and r['split']=='validation')
            if any(report[k]!=int(old[k]) for k in ['tn','fp','fn','tp']):raise ValueError(name)
        savepred(out,name,truth,pred)
        results.append(dict(model=name,**report))
    table(out/'initial.csv',results)
    tests=subprocess.run([sys.executable,'-m','unittest','-v','test_validation_check.py'],cwd=out/'helper',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    with (out/'helper_tests.log').open('x',encoding='utf8') as f:f.write(tests.stdout)
    tests.check_returncode()
    pair=['v4.csv','candidate.csv']
    run_check(out,'required',pair,False)
    run_check(out,'pair',pair)
    run_check(out,'components',pair+['securebert.csv','svm.csv','neighbor.csv','kwon.csv'])
    run_check(out,'architecture',['v4.csv','securebert.csv','svm.csv'])
    run_check(out,'ablation',['v4.csv','no_aux.csv'])
    _,counts=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),tr+va+te)
    if counts!=load(archive/'overlap.json')['auxiliary']:raise ValueError('Auxiliary mismatch')
    hist=load(archive/'baseline_evaluation.json')['test']['E0-v4']
    if (hist['tp']+hist['tn'],hist['fp'],hist['fn'])!=(2166,198,186):raise ValueError('Historical mismatch')
    dump(out/'verification.json',dict(auxiliary=counts,historical_reference_only=[hist['tn'],hist['fp'],hist['fn'],hist['tp']],cached_bert=ck,
        checked_files=len(load(archive/'checksums.json')),svm_margin=m['threshold'],bert_probability=bert,
        differing_E3_predictions=int(np.sum((scores['candidate'][0]>=.53)!=(scores['clean'][0]>=.53)))))
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
