"""Export only aggregate diagnostics. Never export message text, IDs or hashes of posts."""
from pathlib import Path
import sys,csv,json,statistics,shutil,zipfile
from .inventory import inventory
from .commonio import dump,table,sha
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(p,s):
    with p.open('x',encoding='utf8') as f:f.write(s)
def report(root,d,out):
    pilot=json.loads((d/'review-03/pilot.json').read_text())
    if pilot['selected']!=663 or pilot['sources']!={'UCI-380':218,'Zenodo-21991378':21,'Mendeley-jt8yw5gdr2':424}:
        raise ValueError('Snapshot changed. Reconcile the narrative before publishing.')
    out.mkdir(exist_ok=False)
    src=Path(__file__).parent
    inventory(d,out)
    rs=read(d/'experiment_results.csv')
    errors=read(d/'errors.csv')
    tune=read(d/'threshold_analysis.csv')
    learn=read(d/'learning.csv')
    keys=['<80 chars','conflict normalized','short and mixed','disagree','phishing','malware','vulnerability','breach','promotion']
    curve=[[i]+[statistics.mean(float(r[k]) for r in learn if r['mode']=='tree-3' and int(r['step'])==i) for k in ('train','validation')] for i in range(5,61,5)]
    graph=dict(results=rs,errors=[r for r in errors if r['category'] in keys],curves=read(d/'curves.csv'),learning=curve,
        grid=[[float(r[k]) for k in ['threshold','accuracy','recall']] for r in tune],
        epochs=[r['accuracy'] for r in json.loads((root/'runtime/rt_social_v3/results.json').read_text())['validation']])
    write(out/'dashboard.html',(src/'dashboard.html').read_text(encoding='utf8').replace('__DATA__',json.dumps(graph,separators=(',',':')).replace('</','<\\/')))
    lat={r['model']:r for r in read(d/'latency.csv')}
    lines=['# Full-coverage comparisons','','All configurations were locked before historical replay. The positive class is relevant CTI. Counts in the last three columns compare each row with v4 on the historical benchmark.','',
       '| Experiment | Cutoff | Validation | Historical | Precision | Recall | F1 | FP | FN | Fixed | New | Net |',
       '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    val={r['model']:r for r in rs if r['split']=='validation'}
    for r in rs:
        if r['split']!='test':continue
        pct=lambda v:f'{float(v)*100:.2f}%'
        lines.append('| '+' | '.join([r['model'],f"{float(r['threshold']):.6f}",pct(val[r['model']]['accuracy'])]+[pct(r[k]) for k in ['accuracy','precision','recall','f1']]+[r[k] for k in ['fp','fn','fixed','broken','net']])+' |')
    lines+=['','## How to interpret the rows','',
        'E0 is the production reference. E1 measures the four threshold objectives. The monitoring rule maximizes precision subject to validation recall of at least 90%. E2 removes the Kwon score and renormalizes the three remaining weights. The legacy comparison uses the prior three-way weights and cutoff.',
        '', 'E3 masks 794 redundant or conflicting neighbor-bank rows and prevents retrieval by shared CVE. The clean variant also normalizes the lexical and neighbor query. Frozen neural weights and neural input remain unchanged. Full E3 retraining awaits documented training authority.',
        '', 'E10 isolates the existing word and character SVM as a low-cost social baseline and the neural component for comparison. E11-mean is four-way soft voting. E11-vote is the three-way probability mean. E11-weighted searches a recall-constrained grid. E11-stack is logistic calibration with five grouped folds repeated at seeds 42, 137 and 2026. Validation scores for the stack are out of fold. Thresholds and settings still use validation labels. None of these estimates is an independent field result.',
        '', '## Timing and fit metrics','',
        'See latency.csv for the sum of required single-row CPU stage timings over the same 32 validation messages. These measurements exclude model loading, the API, final fusion and storage. Memory with all components loaded was 812.6 MB RSS in this run. Artifact bytes include classifier weights and banks, excluding tokenizers and settings. The largest absolute difference from cached scores was under 0.000002.',
        '', 'experiment_results.csv contains all confusion cells, coverage, PR and ROC areas, F1 variants, calibration metrics and fusion timing. Zero fit time and a blank loss mean frozen inference without a new fit. Stack fit time includes the winning configuration’s grouped cross-validation and refit. Per-epoch historical training losses and total historical training time were unavailable. learning.csv records new tree training and held-fold losses. robustness.csv compares follow-up methods only within validation.',
        '', '## Experiments awaiting data','',
        'E4 needs approved Exchange training records and a text-only relevance check. E5 requires independent CTI decisions on CybAttT. E6 needs confirmed hard negatives. E7 needs production authorization, paired reviews and holdout family clearance. E8 and E9 need the same approved training set as their comparator and reviewed local model snapshots. No result was imputed for any of these trials.']
    write(out/'model_comparison.md','\n'.join(lines)+'\n')
    for name in ['baseline_evaluation.json','experiment_results.csv','errors.csv','latency.csv','profile.json','learning.csv','robustness.csv','overlap.json','threshold_analysis.csv','stack_trials.csv','weights.csv','environment.json','release.json','catalog.json','reconciliation.json','more.json','selection.json','production.json','tests-verified.log','review-03/pilot.json','business.json','hard_cases.csv']:
        shutil.copyfile(d/name,out/Path(name).name)
    for name in ['duplicate_analysis.csv','label_conflicts.csv']:
        records=read(d/name)
        table(out/name,[dict(group=i,**{k:v for k,v in r.items() if k!='family'}) for i,r in enumerate(records,1)])
    for name in ['annotation_guidelines.md','README.md','dataset_quality_report.md','remaining_blockers.md','final_evaluation_report.md']:
        shutil.copyfile(src/name,out/name)
    dump(out/'checksums.json',{p.name:sha(p) for p in out.iterdir() if p.is_file()})
    with zipfile.ZipFile(out.with_suffix('.zip'),'x',zipfile.ZIP_DEFLATED) as z:
        for p in out.iterdir():z.write(p,p.name)
        for p in src.iterdir():
            if p.suffix in ('.py','.json','.html') and p.is_file():z.write(p,'ml/pilot/'+p.name)
if __name__=='__main__':report(*map(Path,sys.argv[1:4]))
