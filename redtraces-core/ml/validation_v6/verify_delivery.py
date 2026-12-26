"""Independent consistency, packaging and privacy tests for the actual local delivery."""
import csv,json,sys,zipfile,hashlib
from pathlib import Path
from ml.pilot.commonio import sha
from .export import read,load
def verify(root,prev,work,pub):
    pins=load(work/'frozen.json')
    for file,h in pins['model_files'].items():
        assert sha(root/file)==h,file
    for file,h in pins['code'].items():
        assert sha(Path(__file__).resolve().parents[2]/file)==h,file
    for file,h in load(work/'checkpoint/sha256.json').items():assert sha(work/'checkpoint'/file)==h,file
    for file,h in load(pub/'SHA256.json').items():assert sha(pub/file)==h,file
    assert load(pub/'frozen.json')==pins
    assert not (work/'fresh_started.json').exists()
    truth={r['id']:int(r['label']) for r in read(work/'helper/validation.csv')}
    assert len(truth)==2215
    exports=list((work/'helper').glob('*.csv'))
    for f in exports:
        if f.name=='validation.csv':continue
        rows=read(f)
        assert len(rows)==len(truth) and set(truth)=={r['id'] for r in rows}
        assert all(set(r)=={'id','prediction'} and r['prediction'] in ('0','1') for r in rows)
    scores=read(pub/'comparison.csv')
    tr=read(pub/'training.csv')
    for name,entries,size in [('train',tr,9229),('validation',scores,2215)]:
        for r in entries:
            assert int(r['n'])==size
            assert sum(int(r[k]) for k in ['tn','fp','fn','tp'])==size and float(r['coverage'])==1
            assert abs(float(r['accuracy'])-(int(r['tn'])+int(r['tp']))/size)<1e-12
            assert int(r['net'])==int(r['fixed'])-int(r['broken'])
            assert float(r['ci_low'])<=float(r['accuracy'])<=float(r['ci_high'])
    for key,filename in [('A_v4','v4'),('B_prior_mask','candidate'),(pins['chosen'],'finalist')]:
        m=next(row for row in scores if row['model']==key)
        pred={r['id']:int(r['prediction']) for r in read(work/'helper'/(filename+'.csv'))}
        assert int(m['correct'])==sum(truth[i]==pred[i] for i in truth)
    source=load(prev/'review-03/provenance.json')
    with zipfile.ZipFile(pub.with_suffix('.zip')) as z:
        assert z.testzip() is None
        assert set(z.namelist())==set(load(pub/'SHA256.json'))|{'SHA256.json'}
        assert all(z.read(k)==(pub/k).read_bytes() for k in z.namelist())
        data=b'\n'.join(z.read(k) for k in z.namelist())
        assert all(i.encode() not in data for i in truth)
        assert all(r['text'].encode() not in data and r['id'].encode() not in data for r in source)
        assert not any(f.endswith(('.npz','.safetensors','.joblib','.xlsx')) or 'annotation_reviewer_' in f for f in z.namelist())
        assert not any('text' in (read(pub/f)[0]) for f in z.namelist() if f.endswith('.csv'))
        print(len(z.namelist()),'ZIP files, contents and checksums verified')
    assert not any(k in (pub/'report.md').read_text(encoding='utf8') for k in ('{{TRAINING}}','{{LIVE}}'))
    print('Verified model pins, frozen code, full coverage, validation IDs, training/validation counts and private data exclusions')
if __name__=='__main__':verify(*map(Path,sys.argv[1:]))
