"""Evaluate stored local decisions. Protected labels are read after inference only."""
import csv,json,hashlib,sys
import numpy as np
from pathlib import Path

def score(d,experiments=()):
    model=d/'v10b'
    lockroot=d.parent/'validation-v6'
    lock=json.loads((lockroot/'frozen.json').read_text())
    path=lockroot/'helper/validation.csv'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==lock['reference_sha256']
    metrics=json.loads((model/'metrics.json').read_text())
    pred=np.load(model/'predictions.npz',allow_pickle=False)
    with path.open(encoding='utf-8-sig') as csvfile:
        rows=list(csv.DictReader(csvfile))
    assert len(rows)==len({r['id'] for r in rows})==2215
    business=np.array([bool(int(r['business'])) for r in rows])
    y=np.array([bool(int(r['label'])) for r in rows])
    assert not np.any(business&y)
    for row in metrics['results']:
        p=pred[row['name']]
        assert p.dtype==bool and len(p)==len(y) and int(sum(p==y))==row['correct']
        assert row['tp']==int(sum(p&y)) and row['fp']==int(sum(p&~y))
        row['business_fp']=int(sum(p&business))
        row['net']=row['fixed']-row['broken']
        row['gap']=max(0,1994-row['correct'])
        row['difficult_accuracy']=row['difficult']/533
        row['origin']='v10' if row['name']!='Social v6' else 'frozen'
    ref=metrics['results'][0]
    prev=d.parent/'social-v9/run'
    plan=json.loads((prev/'plan.json').read_text())
    assert plan['benchmark']==hashlib.sha256((lockroot/'frozen.json').read_bytes()).hexdigest()
    prior=json.loads((prev/'summary.json').read_text())['results']
    for k in ('n','correct','tp','fp','tn','fn','business_fp'):
        assert prior['v6'][k]==ref[k]
    for k,title in [('lexical_control','Lexical'),('qwen','Qwen3 8B'),('deberta','DeBERTa'),('agreement','Consensus')]:
        r=prior[k]
        assert r['coverage']==1 and r['n']==len(y) and r['routed']==533
        entry={k:r[k] for k in ('correct','accuracy','n','coverage','precision','recall','f1','tn','tp','fp','fn','fixed','broken','business_fp','net')}
        entry.update(name='v9 · '+title,origin='previous evaluation',difficult=r['band_correct'],difficult_tp=r['band_tp'],difficult_accuracy=r['band_correct']/533,gap=max(0,1994-r['correct']),passed=r['passed_reused_validation'])
        metrics['results'].append(entry)
    for folder in experiments:
        from export_social_reports import validate
        trial=json.loads((folder/'result.json').read_text())
        saved=np.load(folder/'predictions.npz',allow_pickle=False)
        for row in trial['results']:
            name=row['name']
            p=saved[name]
            validate(row)
            assert p.dtype==bool and p.shape==y.shape and int(sum(p==y))==row['correct']
            assert int(sum(p&y))==row['tp'] and int(sum(p&business))==row['business_fp']
            if name=='Social v6':
                assert np.array_equal(p,pred[name])
                continue
            assert name.startswith(('v11 ','v12 ')) and not any(s['name']==name for s in metrics['results'])
            metrics['results'].append(row)
        if 'training' in trial:
            metrics['auxiliary_training']={k:t['retained'] for k,t in trial['training'].items()}
        if 'weak_cti' in trial:
            metrics['weak_cti']=trial['weak_cti']
    metrics['results'].sort(key=lambda r:-r['correct'])
    assert ref['business_fp']==84
    for r in metrics['results']:
        assert r['correct']==r['net']+1924 and r['coverage']==1 and r['correct']+r['fp']+r['fn']==2215
    (d/'scorecard.json').write_text(json.dumps(metrics,indent=2))
    with (d/'experiments.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        w=csv.DictWriter(stream,fieldnames=list(ref))
        w.writeheader()
        w.writerows(metrics['results'])
    print('Verified',len(metrics['results']),'policies.',sum(int(r['passed']) for r in metrics['results']),'passed.')
if __name__=='__main__':score(Path(sys.argv[1]),list(map(Path,sys.argv[2:])))
