"""Fresh CPU spot replay and shared stage timings on validation records only."""
import numpy as np,sys,os,time,psutil,json
from pathlib import Path
from scipy.special import expit
from ml.benchmark_social import parts
from .features import runtime,neighbors,clean,predict
from .commonio import dump,table

def run(root,out):
    os.environ['CTI_SOCIAL_DIRECTORY']=str(root/'runtime')
    from common.social_checkpoint import load_checkpoint
    svm,pack,aux=runtime(root)
    model=load_checkpoint()['pipeline']
    _,va,_=parts(root/'social_v2.jsonl.gz')
    guard=json.loads((out/'mask.json').read_text())
    x=np.load(out/'validation.npz')['x']
    delta=[];timings=[]
    for i in np.random.default_rng(137).choice(len(va),32,replace=False):
        line=va[i]['text']
        text=[line];alt=[clean(line)]
        scores=[];row=[]
        for call in [lambda:expit(model.decision_function(text)),lambda:expit(3*svm.decision_function(text)),lambda:neighbors(pack,text),lambda:predict(aux,text),
                     lambda:expit(3*svm.decision_function(alt)),lambda:neighbors(pack,alt,guard),lambda:predict(aux,alt),lambda:neighbors(pack,text,guard)]:
            start=time.perf_counter();scores.append(call()[0]);row.append(1000*(time.perf_counter()-start))
        timings.append(row);delta.append(np.abs(np.array(scores)-x[i]))
    config=json.loads((out/'selection.json').read_text())['configs']
    results=[]
    for name,c in config.items():
        ids=c.get('cols',[0,1,2,3,7])
        elapsed=np.array(timings)[:,ids].sum(1)
        files=['rt_social_v3/model.safetensors','social.joblib','review-v1.joblib','kwon-v4.joblib','social.joblib','review-v1.joblib','kwon-v4.joblib','review-v1.joblib']
        results.append(dict(model=name,n=len(elapsed),median_ms=np.median(elapsed),p95_ms=np.percentile(elapsed,95),
            weights_bytes=sum((root/'runtime'/f).stat().st_size for f in set(files[i] for i in ids))))
    report=dict(rss_all_mb=psutil.Process().memory_info().rss/1e6,largest_score_delta_by_column=np.max(delta,axis=0).tolist(),n=len(delta))
    print(report,flush=True)
    if np.max(delta)>.001:raise ValueError('Cache spot replay failed')
    dump(out/'profile.json',report)
    table(out/'latency.csv',results)
if __name__=='__main__':run(*map(Path,sys.argv[1:3]))
