"""Replay the original CLI, log its missing-field refusal, then run a narrowly scoped adapter."""
from pathlib import Path
import sys,subprocess,difflib,json
import numpy as np
from ml.pilot.commonio import sha,table,dump
from .cohort import load,read,verify
from .fit import aligned,COLS

KIT='811f34637c315611214dbc27067f061740c766f96ae45030ee56478740916661'
def adapter(text):
    pair=[("if None in r or any(not v or v.strip()!=v for v in r.values()):",
           "if None in r or any((v is None or v.strip()!=v or not v) and not (role=='oof' and k=='v6' and v=='') for k,v in r.items()):"),
          ("if r['label'] not in ('0','1') or r['v6'] not in ('0','1'):",
           "if r['label'] not in ('0','1') or r['v6'] not in (('0','1') if role=='validation' else ('',)):")]
    original=text
    for left,right in pair:
        if text.count(left)!=1:raise ValueError('Review helper change')
        text=text.replace(left,right)
    if text[text.index('def check_pair'): ]!=original[original.index('def check_pair'): ]:raise ValueError('Algorithm changed')
    return text

def validate_exports(root,prev,v6,out):
    train,val,manifest,held=aligned(root,prev,v6,out)
    info=load(out/'scores.json')
    sources=load(out/'precommit.json')
    verify(out/'precommit.json',info['precommit'])
    if sources['ordered']!=COLS:raise ValueError('Unplanned model')
    records=read(v6/'helper/finalist.csv')
    base={r['id']:r['prediction'] for r in records}
    for name,expected in [('oof',manifest),('validation',held)]:
        verify(out/(name+'.csv'),info[name])
        rows=read(out/(name+'.csv'))
        if len(rows)!=len(expected):raise ValueError('Lost rows')
        for r,e in zip(rows,expected):
            if any(r[k]!=v for k,v in e.items()):raise ValueError('Split or label mismatch')
            if r['v6']!=('' if name=='oof' else base[r['id']]):raise ValueError('Invalid baseline')
        scores=np.array([[float(r[c]) for c in COLS] for r in rows])
        for fold in sorted({r['fold'] for r in expected}):
            cache='full' if fold=='heldout' else 'fold_'+fold
            saved=np.load(out/'checkpoints'/(cache+'.npz'))['x']
            if not np.array_equal(saved,scores[[r['fold']==fold for r in rows]]):raise ValueError('Fold scores changed')
    return len(train),len(val)

def run(root,prev,v6,out):
    n,m=validate_exports(root,prev,v6,out)
    kit=out/'kit'
    src=kit/'try_stack.py'
    verify(src,KIT)
    verify(kit/'review_only_ids.json','0420d2c57ace02c38eb97243fb0968cb5980545d560ede7e6e7dc7824d7461e3')
    args=['--ntrain',str(n),'--nval',str(m)]
    initial=subprocess.run([sys.executable,src.name,str(out/'oof.csv'),str(out/'validation.csv'),str(out/'strict_run'),*args],cwd=kit,capture_output=True,text=True)
    if not initial.returncode or 'Blank, padded or malformed field' not in initial.stderr:raise ValueError('Unexpected original result '+initial.stderr[-160:])
    dump(out/'strict_status.json',dict(returncode=initial.returncode,error=initial.stderr.strip().splitlines()[-1],reason='OOF v6 unavailable. No value was invented. Validation v6 required.'))
    original=src.read_text(encoding='utf-8-sig')
    new=adapter(original)
    adapted=kit/'try_stack_compatible.py'
    with adapted.open('x',encoding='utf8') as f:f.write(new)
    with (out/'adapter.diff').open('x',encoding='utf8') as f:f.writelines(difflib.unified_diff(original.splitlines(True),new.splitlines(True),fromfile=src.name,tofile=adapted.name))
    for name,columns in load(out/'precommit.json')['comparisons'].items():
        paths=[]
        for part in ('oof','validation'):
            path=out/(part+'.csv')
            if columns!=COLS:
                rows=[{k:v for k,v in r.items() if k in columns or k not in COLS} for r in read(path)]
                path=out/(part+'_'+name+'.csv')
                table(path,rows)
            paths.append(str(path))
        dest=out/('stack_'+name)
        raw=subprocess.check_output([sys.executable,adapted.name,*paths,str(dest),*args],cwd=kit,text=True)
        stats=json.loads(raw)
        if stats!=load(dest/'validation_metrics.json'):raise ValueError('Stack mismatch')
        model=load(dest/'stack.json')
        if model['columns']!=columns or model['threshold']!=.5:raise ValueError('Unexpected specification')
        print(name,stats['stack']['correct'],stats['stack']['fp'],stats['stack']['fn'],flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
