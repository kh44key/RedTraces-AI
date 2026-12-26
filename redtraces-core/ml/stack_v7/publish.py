"""Local aggregate bundle. Never include raw texts, per-row feature files or fitted text pipelines."""
from pathlib import Path
import sys,shutil,zipfile
from ml.pilot.commonio import dump,sha
from .cohort import read,load,ROOT
def fmt(v):return f'{100*float(v):.2f}%'
def publish(work,out):
    src=Path(__file__).parent
    out.mkdir(exist_ok=False,parents=True)
    rows=read(work/'results.csv')
    groups=read(work/'groups.csv')
    values={r['policy']:r for r in rows}
    if (values['v6']['correct'],values['stack_primary']['correct'],values['six_vote']['correct'])!=('1924','1419','1923'):
        raise ValueError('Review narrative before publishing changed results')
    if any(int(r['n'])!=2215 or float(r['coverage'])!=1 or sum(int(r[k]) for k in ('tn','fp','fn','tp'))!=2215 for r in rows):
        raise ValueError('Incomplete coverage')
    if load(work/'replay.json')['reproduced']!=2215 or load(work/'pilot_analysis.json')['eligible']!=0:raise ValueError('Missing verification')
    files=['results.csv','groups.csv','overlap.json','agreement.csv','precommit.json','plan.json','scores.json','fit_log.csv','replay.json',
           'fold_replay.csv','kit_tests.log','tests.log','adapter_tests.json','strict_status.json','adapter.diff','pilot_analysis.json',
           'review_counts.csv','review_templates.csv']
    for f in files:shutil.copyfile(work/f,out/f)
    shutil.copyfile(src/'README.md',out/'README.md')
    shutil.copyfile(src.parent/'pilot/annotation_guidelines.md',out/'annotation_guidelines.md')
    for f in ['LICENSE-DATA','LICENSE-CTI-ANN-DATA.md']:shutil.copyfile(ROOT/f,out/f)
    res=['| Policy | Correct / 2,215 | Accuracy | Precision | Recall | F1 | FP | FN | Fixed | Broken | Net |',
         '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    labels={'v6':'Social v6','v4':'Social v4','six_vote':'Six-way vote','stack_primary':'OOF research stack',
        'stack_no_aux':'Without auxiliary SVM','stack_no_neighbors':'Without neighbors','stack_no_main':'Without main SVM'}
    for k,name in labels.items():
        r=values[k]
        res.append('| '+' | '.join([name,r['correct']]+[fmt(r[v]) for v in ('accuracy','precision','recall','f1')]+[r[v] for v in ('fp','fn','fixed','broken','net')])+' |')
    g=['| Group | Rows | Negatives | Positives | v6 FP / FN | Vote FP / FN | Stack FP / FN |','|---|---:|---:|---:|---:|---:|---:|']
    for k in ('business','other_negatives','short','long','informal','phishing','advisory'):
        r={a['policy']:a for a in groups if a['group']==k}
        g.append('| '+' | '.join([k.replace('_',' ')]+[r['v6'][m] for m in ('rows','negatives','positives')]+[r[p]['fp']+' / '+r[p]['fn'] for p in ('v6','six_vote','stack_primary')])+' |')
    doc=(src/'report.md').read_text(encoding='utf8').replace('{{RESULTS}}','\n'.join(res)).replace('{{GROUPS}}','\n'.join(g))
    (out/'report.md').write_text(doc,encoding='utf8')
    (out/'kit').mkdir()
    for f in ['try_stack.py','try_stack_compatible.py','test_review.py','START_HERE.md','CODEX_NEXT.md']:
        shutil.copyfile(work/'kit'/f,out/'kit'/f)
    (out/'ml/stack_v7').mkdir(parents=True)
    for f in src.iterdir():
        if f.suffix in ('.md','.py'):shutil.copyfile(f,out/'ml/stack_v7'/f.name)
    for name in load(work/'precommit.json')['comparisons']:
        sub='stack_'+name
        (out/sub).mkdir()
        for f in ('stack.json','validation_metrics.json'):shutil.copyfile(work/sub/f,out/sub/f)
    sums={f.relative_to(out).as_posix():sha(f) for f in out.rglob('*') if f.is_file()}
    dump(out/'SHA256.json',sums)
    with zipfile.ZipFile(out.with_suffix('.zip'),'x',zipfile.ZIP_DEFLATED) as z:
        for f in list(sums)+['SHA256.json']:z.write(out/f,f)
    with zipfile.ZipFile(out.with_suffix('.zip')) as z:
        assert z.testzip() is None
        for f in z.namelist():
            assert z.read(f)==(out/f).read_bytes()
            if f.endswith('.csv'):assert not set(read(out/f)[0])&{'text','id','group_id','prediction','reason'}
            assert not f.endswith(('.joblib','.npz','.xlsx','.safetensors'))
        data=b'\n'.join(z.read(f) for f in z.namelist())
        for f in ('validation.csv','oof.csv','kit/RedTraces-663-AI-Review.csv'):
            for r in read(work/f):
                if r['id'].encode() in data or ('text' in r and r['text'].encode() in data):raise ValueError('Unexpected private data')
        print('Verified',len(z.namelist()),'ZIP entries and private row exclusions.')
if __name__=='__main__':publish(*map(Path,sys.argv[1:]))
