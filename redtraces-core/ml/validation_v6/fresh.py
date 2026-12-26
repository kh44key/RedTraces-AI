"""One paired evaluation on an independently reserved, permission-cleared panel."""
from pathlib import Path
import sys,os,json,re
from datetime import date
import numpy as np
from scipy.special import expit
from ml.field_holdout import validate
from ml.benchmark_social import parts,key
from ml.social_dataset import normalize
from ml.pilot.features import runtime,neighbors,predict,incident
from ml.pilot.intake import groups
from ml.auxiliary_trial import prepare_aux,read_sample
from ml.pilot.starter import digest
from ml.pilot.commonio import sha,dump
from .export import read,load
from .select import record,decision
from .variants import SEEDS

def verify_rows(roster,rows,hist):
    if not rows or len(roster)!=len(rows):raise ValueError('Missing records')
    original={r['id']:r for r in roster}
    if len(original)!=len(roster) or original.keys()!={r['id'] for r in rows}:raise ValueError('Wrong panel')
    for r in rows:
        prev=original[r['id']]
        if not r['id'].strip() or not r['text'].strip() or any(r[k]!=prev[k] for k in ('source_hash','content_hash','platform','day','language','incident')):raise ValueError('Roster changed')
        if r['platform'].lower()=='telegram' or r['language']!='en' or r['evaluation_authorized']!='yes' or prev['evaluation_authorized']!='yes':
            raise ValueError('Unverified evaluation permission or English language')
        if digest(key(dict(text=normalize(r['text']))))!=r['content_hash'] or digest(r['text'])!=prev['raw_sha256']:raise ValueError('Text changed')
        date.fromisoformat(r['day'])
    sources=set(hist['source_hashes'])
    incidents=set(' '.join(s.casefold().split()) for s in hist['incidents'])
    if not sources or not incidents or '' in sources|incidents:raise ValueError('Training history needed')
    validate(rows,date.fromisoformat(hist['cutoff']).isoformat(),sources,incidents)
    if {r['adjudicated_label'] for r in rows}!={'0','1'}:raise ValueError('Both classes required')

def paired(x,policies,banks):
    if not np.isfinite(x).all():raise ValueError('Incomplete scores')
    result=[]
    for cfg in policies:
        a=x.copy()
        a[:,2]=banks[cfg['bank']]
        p=a@cfg['weights']
        if not np.isfinite(p).all():raise ValueError('Nonfinite predictions')
        result.append(p)
    return result

def run(root,prev,out,folder):
    lock=load(out/'frozen.json')
    meta=load(folder/'authorization.json')
    for f in ['roster.csv','reviewed.csv','evidence.pdf','history.json']:
        if sha(folder/f)!=meta['checksums'][f] or (folder/f).stat().st_size==0:raise ValueError('Invalid panel documentation')
    if meta['model_hash']!=sha(out/'frozen.json') or not all(meta[k] is True for k in ['representative','chronological','rights_verified','independent','never_scored','excluded_from_sampling','incident_audited']):raise ValueError('Unverified panel')
    rows=read(folder/'reviewed.csv')
    verify_rows(read(folder/'roster.csv'),rows,load(folder/'history.json'))
    for f,v in lock['code'].items():
        if sha(Path(__file__).resolve().parents[2]/f)!=v:raise ValueError('Changed inference code')
    if sha(out/'bank_masks.json')!=lock['masks_sha256'] or sha(prev/'mask.json')!=lock['prior_mask_sha256'] or sha(root/'social_v2.jsonl.gz')!=lock['dataset_sha256']:raise ValueError('Changed bank or data')
    if any(sha(root/k)!=v for k,v in lock['model_files'].items()):raise ValueError('Changed models')
    texts=[normalize(r['text']) for r in rows]
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    aux,_=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),tr+va+te)
    ref=tr+va+te+aux+[dict(text=r['normalized_text']) for r in load(prev/'review-03/provenance.json')]
    fam,blocked=groups(texts,['']*len(rows),ref)
    if blocked:raise ValueError('Cross-partition overlap. Stop entire evaluation.')
    os.environ['CTI_SOCIAL_DIRECTORY']=str(root/'runtime')
    from common.social_checkpoint import load_checkpoint
    model=load_checkpoint()['pipeline']
    svm,pack,auxiliary=runtime(root)
    policies=[lock['baseline'],lock['candidate']]
    # An exclusive start marker prevents accidental repeats. An interrupted run needs review.
    dump(out/'fresh_started.json',dict(panel=sha(folder/'roster.csv'),model=sha(out/'frozen.json')))
    b=np.concatenate([expit(model.decision_function(texts[i:i+16])) for i in range(0,len(texts),16)])
    banks={'original':neighbors(pack,texts)}
    variant=policies[1]['bank']
    masks=load(out/'bank_masks.json')
    if variant=='prior':banks['prior']=neighbors(pack,texts,load(prev/'mask.json'))
    if variant=='mixed':banks['mixed']=neighbors(pack,texts,{'remove':masks['mixed']})
    if variant=='mean':banks['mean']=np.mean([neighbors(pack,texts,{'remove':masks[str(s)]}) for s in SEEDS],axis=0)
    x=np.column_stack([b,expit(3*svm.decision_function(texts)),banks['original'],predict(auxiliary,texts)])
    a,c=paired(x,policies,banks)
    y=np.array([int(r['adjudicated_label']) for r in rows])
    ta,tc=[cfg['threshold'] for cfg in policies]
    baseline=(a>=ta).astype(int)
    pred=(c>=tc).astype(int)
    dump(out/'fresh_result.json',dict(v4=record(y,a,ta,baseline),candidate=record(y,c,tc,baseline),
        strict_goal=bool(10*np.sum(y==pred)>9*len(y) and np.sum(y*pred)>=np.sum(y*baseline)),
        includes_aspirational_floor=decision(y,pred,baseline),families=len(set(fam))))
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
