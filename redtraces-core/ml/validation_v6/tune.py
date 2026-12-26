"""Run a matched, authorized fine-tuning trial using the original private trainer."""
from pathlib import Path
import argparse
from ml.pilot import train
from ml.pilot.commonio import dump
from .export import load
from .variants import SEEDS

def grid():
    return [dict(lr=lr,epochs=5,batch=8,accumulate=effective//8,decay=.02,dropout=.1,length=112,weighted=False)
            for lr,effective in [(1e-5,16),(2e-5,16),(1e-5,32),(2e-5,32)]]

def run(root,prev,plan,out,arch,trial,seed):
    config=load(plan)
    if trial not in range(4) or seed not in SEEDS:raise ValueError('Unmatched trial')
    if arch not in ('securebert','deberta'):raise ValueError('Unsupported backbone')
    if arch=='deberta' and config['experiment']!='E9':raise ValueError('Use E9 for DeBERTa')
    if config['experiment']=='E6':
        batches=[row for f in config['batches'] for row in load(plan.parent/f)]
        if not any(r['adjudicated_label']=='0' and r['sampling_category'] in ('promotion','misleading') for r in batches):
            raise ValueError('Need reviewed negative examples')
        if not any(r['adjudicated_label']=='1' and r['sampling_category'] in ('informal','short_threat') for r in batches):
            raise ValueError('Need reviewed threat reports')
        train.authorized(plan,config,'human_verified_failure_categories')
    old=train.SEARCH
    try:
        train.SEARCH=grid()
        train.run(root,prev,plan,out,arch,trial,seed)
    finally:train.SEARCH=old

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['root','prev','plan','out']:p.add_argument(k,type=Path)
    p.add_argument('--arch',choices=['securebert','deberta'],default='securebert')
    p.add_argument('--trial',type=int,required=True,choices=range(4))
    p.add_argument('--seed',type=int,required=True,choices=SEEDS)
    run(**vars(p.parse_args()))
