"""Compute in-sample scores of the frozen systems, never fit or select anything here."""
import os,sys,time,json,hashlib
from pathlib import Path
import numpy as np
from ml.benchmark_social import parts
from ml.pilot.commonio import dump,sha
from ml.pilot.features import runtime,neighbors,predict
from scipy.special import expit

def run(root,prev,out):
    start=time.perf_counter()
    if sha(root/'social_v2.jsonl.gz')!=json.loads((prev/'environment.json').read_text())['input_sha256']:raise ValueError('Unexpected corpus')
    tr,_,_=parts(root/'social_v2.jsonl.gz')
    tx=[r['text'] for r in tr]
    svm,bank,aux=runtime(root)
    os.environ['CTI_SOCIAL_DIRECTORY']=str(root/'runtime')
    from common.social_checkpoint import load_checkpoint
    import torch
    torch.set_num_threads(4)
    model=load_checkpoint()['pipeline']
    from tokenizers import Tokenizer
    tok=Tokenizer.from_file(str(root/'runtime/rt_social_v3/tokenizer.json'))
    idx=np.argsort([len(v.ids) for v in tok.encode_batch(tx)],kind='stable')
    cache=out/'in_sample'
    cache.mkdir(exist_ok=True)
    b=np.zeros(len(tr))
    for i in range(0,len(idx),32):
        ix=idx[i:i+32]
        file=cache/f'{i:05}.json'
        marker=hashlib.sha256(json.dumps([tx[j] for j in ix]).encode()).hexdigest()
        if not file.exists():
            pred=model.decision_function([tx[j] for j in ix])
            temp=file.with_suffix('.tmp')
            temp.write_text(json.dumps(dict(batch=marker,pred=pred)),encoding='utf8')
            temp.rename(file)
        info=json.loads(file.read_text())
        if marker!=info['batch'] or len(info['pred'])!=len(ix):raise ValueError('Bad batch')
        b[ix]=expit(info['pred'])
        if i%320==0:print(i+len(ix),'of',len(idx),round(time.perf_counter()-start,2),flush=True)
    guard=json.loads((prev/'mask.json').read_text())
    x=np.column_stack([b,expit(3*svm.decision_function(tx)),neighbors(bank,tx),predict(aux,tx),neighbors(bank,tx,guard)])
    if not np.isfinite(x).all():raise ValueError('Nonfinite')
    with (out/'training_scores.npz').open('xb') as f:np.savez_compressed(f,x=x,y=[r['label'] for r in tr])
    print('Complete',len(tr),time.perf_counter()-start,flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
