"""In-sample diagnostic only, with the same fixed operating points as validation."""
from pathlib import Path
import sys
import numpy as np
from ml.pilot.commonio import table,sha
from .select import record
from .export import get,load,read
from .fresh import paired
def run(root,prev,out):
    data=np.load(out/'training_scores.npz')
    x,y=data['x'],data['y']
    truth,features,vy,tr,va,_,lock=get(root,prev,out)
    if not np.array_equal(y,[r['label'] for r in tr]) or x.shape!=(len(tr),5):raise ValueError('Incomplete training comparison')
    configs=load(out/'configs.json')
    val={r['model']:r for r in read(out/'comparison.csv')}
    frozen=load(out/'frozen.json')
    if sha(out/'frozen.json')!=load(out/'checkpoint/sha256.json')['frozen.json']:raise ValueError('Candidate changed')
    # Show in-sample optimism explicitly. Each original neighbor query can retrieve itself.
    names=list(dict.fromkeys(['A_v4','A_no_aux','B_prior_mask','C_SVM','C_BERT','C_neighbor','C_auxiliary',frozen['chosen']]))
    ps=paired(x[:,:4],[configs[n] for n in names],dict(original=x[:,2],prior=x[:,4]))
    base=(ps[0]>=configs['A_v4']['threshold']).astype(int)
    result=[]
    for name,p in zip(names,ps):
        m=record(y,p,configs[name]['threshold'],base)
        result.append(dict(model=name,**m,validation_n=len(vy),validation_accuracy=float(val[name]['accuracy']),
                           gap_pp=100*(m['accuracy']-float(val[name]['accuracy']))))
    table(out/'training.csv',result)
    print([(r['model'],r['correct'],round(r['gap_pp'],3)) for r in result])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
