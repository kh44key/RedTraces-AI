"""Package aggregate tables and project additions only. Never include private inputs or weights."""
import sys,json,shutil,zipfile,html
from pathlib import Path
from .export import load,read
from ml.pilot.commonio import sha,dump

def percent(x):return f'{float(x)*100:.2f}%'

def write(path,text):
    with path.open('x',encoding='utf-8') as f:f.write(text)

def render(out,training,validation,groups,live):
    def table(columns,rows):
        cell=lambda s:html.escape(str(s))
        return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+cell(t)+'</th>' for t in columns)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+cell(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
    def bar(value):
        return f'<div class="bar"><i style="width:{value:.3f}%"></i></div>'
    def label(name):return {'A_v4':'Social v4','E_no_aux_cut':'Frozen candidate','C_BERT':'SecureBERT','C_SVM':'Linear SVM','B_prior_mask':'Prior screen','B_no_mixed':'Remove mixed families','A_no_aux':'Remove auxiliary at 0.53'}.get(name,name)
    v={r['model']:r for r in validation}
    metrics=table(['Model','Correct','Accuracy','Precision','Recall','F1','FP','FN','Net'],[
        [label(k),v[k]['correct']]+[percent(v[k][j]) for j in ('accuracy','precision','recall','f1')]+[v[k][j] for j in ('fp','fn','net')]
        for k in ('A_v4','E_no_aux_cut','B_no_mixed','B_prior_mask','A_no_aux','C_BERT','C_SVM')])
    train=table(['Policy','Training','Validation','Gap in points'],[[label(r['model']),percent(r['accuracy']),percent(r['validation_accuracy']),f"{float(r['gap_pp']):.2f}"] for r in training])
    def chart(nodes):
        s=''
        for title,errors,n in nodes:
            s+=f'<div class="row"><span>{title}</span><b>{errors}/{n} · {percent(errors/n)}</b></div>'+bar(errors*100/n)
        return s
    g={r['group']:r for r in groups if r['model']=='v4'}
    misses=chart([(t,int(g[k]['fn']),int(g[k]['positives'])) for t,k in [('Phishing terms','phishing_cues'),('Informal incident cues','informal_incident_cues'),('Under 80 characters','short'),('All positives','all')]])
    alarms=chart([(t,int(g[k]['fp']),int(g[k]['negatives'])) for t,k in [('Business','business'),('Other negatives','other_negative'),('Advisory terms','advisory_cues'),('All negatives','all')]])
    page="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RedTraces · Validation v6</title><style>
*{box-sizing:border-box}body{margin:0;background:#f2f4f6;color:#173040;font:16px/1.5 system-ui,sans-serif}main{max-width:1100px;width:94%;margin:30px auto}header,section{padding:24px;border-radius:14px;background:white;border:1px solid #dde4e6;margin:0 0 18px}header{background:#102d3d;color:white}header small{color:#86e4cc;letter-spacing:2px;font-weight:bold}h1{font-size:clamp(25px,4vw,39px);line-height:1.14;margin:12px 0}h2{font-size:20px;margin:0 0 10px}p{margin:8px 0}.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}.row{display:flex;justify-content:space-between;gap:10px;font-size:14px}.bar{height:9px;background:#ebf0f2;border-radius:7px;margin:6px 0 16px}.bar i{display:block;height:100%;background:#087d74;border-radius:7px}.two section+section i{background:#b65f37}table{width:100%;border-collapse:collapse;white-space:nowrap;font:14px/1.65 system-ui;font-variant-numeric:tabular-nums}.scroll{overflow:auto}th,td{padding:8px 7px;text-align:right;border-bottom:1px solid #e4e8e9}th:first-child,td:first-child{text-align:left}tbody tr:first-child{background:#e4f5f1}small{color:#536777}a{color:#076862}details{margin-top:10px}summary{cursor:pointer;font-weight:bold}@media(max-width:720px){.two{grid-template-columns:1fr;gap:0}section{padding:16px}}@media print{section,.two{break-inside:avoid}.scroll{overflow:visible}table{font-size:11px}}
</style><main><header><small>REDTRACES / SOCIAL V6 / VALIDATION ONLY</small>
<h1>Two more correct decisions out of 2,215</h1>
<p>The candidate caught seven more threats and flagged five more negatives. Accuracy reached 86.86% at full coverage. Another 70 net corrections are needed to exceed 90% on this split.</p></header>
<section><h2>Keep Social v4 in production</h2><p>Grouped resampling found no consistent advantage. The 95% interval for the change was −0.26 to +0.43 percentage points. The independent holdout is still unlabelled.</p>"""+metrics+"""
<details><summary>How the winner was selected</summary><p>We required every message to receive a binary decision, preserved baseline recall, then maximized correct validation decisions. The winner excluded the auxiliary score and used a cutoff of 0.5157895747863044. It fixed ten previous errors and introduced eight. No historical test predictions were used for selection.</p></details></section>
<div class="two"><section><h2>Miss rate among actual threats</h2>"""+misses+"""<small>Matching words are imperfect indicators. Groups can overlap.</small></section>
<section><h2>False alarms among negatives</h2>"""+alarms+"""<small>Business accounts for 80 of 152 false alarms. Of 278 business posts, 80 were flagged.</small></section></div>
<section><h2>Where to collect paired labels</h2><p>Of 80 mistakes common to all six checked predictions, 40 were business posts. Pair marketing posts with real vendor advisories. Include short first-person compromise and phishing reports.</p>
<p>663 candidates passed automated screening. No independently paired labels are ready. No production text was used.</p></section>
<section><h2>Training and validation</h2>"""+train+"""<small>In-sample scores can include self-retrieval. Only validation scores informed selection.</small></section>
<p><a href="report.md">Method and findings</a> · <a href="comparison.csv">All comparisons</a> · <a href="README.md">Reproduction commands</a></p></main></html>"""
    write(out/'validation.html',page)

def publish(work,out):
    out.mkdir(parents=True,exist_ok=True)
    if list(out.iterdir()):raise ValueError('Use a fresh output folder')
    src=Path(__file__).parent
    files=['verification.json','reference.json','initial.csv','comparison.csv','training.csv','slices.csv','pending.json','stability.json','stability.csv','components.json','architecture.json','pair.json','required.json','finalist_comparison.json','ablation.json','bank_audit.json','configs.json','frozen.json','tests.log','helper_tests.log','pilot_tests.log']
    validation=read(work/'comparison.csv')
    training=read(work/'training.csv')
    groups=read(work/'slices.csv')
    if len(training)!=8 or len(validation)!=31 or any(float(r['coverage'])!=1 or int(r['n'])!=sum(int(r[k]) for k in ('tn','fp','fn','tp')) for r in training+validation):
        raise ValueError('Invalid comparison')
    if load(work/'frozen.json')['validation']['correct']!=1924 or load(work/'components.json')['full_validation']['all_wrong']!=80:
        raise ValueError('Update the audited narrative before publication')
    if any(sha(work/'checkpoint'/k)!=v for k,v in load(work/'checkpoint/sha256.json').items()):raise ValueError('Checkpoint changed')
    live=load(work/'pending.json')['live_metadata']
    live=f"{sum(r['n'] for r in live.values()):,}" if live else 'unavailable'
    lines=['| Model | Training accuracy | Validation accuracy | Difference, percentage points |','|---|---:|---:|---:|']
    for r in training:
        lines.append(f"| {r['model']} | {percent(r['accuracy'])} | {percent(r['validation_accuracy'])} | {float(r['gap_pp']):+.2f} |")
    report=(src/'report.md').read_text(encoding='utf8').replace('{{TRAINING}}','\n'.join(lines)).replace('{{LIVE}}',live)
    write(out/'report.md',report)
    render(out,training,validation,groups,live)
    for name in files:shutil.copyfile(work/name,out/name)
    shutil.copyfile(src/'README.md',out/'README.md')
    shutil.copyfile(src.parent/'pilot/annotation_guidelines.md',out/'annotation_guidelines.md')
    shutil.copyfile(work/'checkpoint/sha256.json',out/'private_checkpoint_hashes.json')
    code=out/'ml/validation_v6'
    code.mkdir(parents=True)
    for p in src.iterdir():
        if p.suffix in ('.py','.md'):shutil.copyfile(p,code/p.name)
    # Include unmodified helper scripts only. Exclude row-level CSVs.
    (out/'helper').mkdir()
    for name in ('validation_check.py','test_validation_check.py'):
        shutil.copyfile(work/'helper'/name,out/'helper'/name)
    checks={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()}
    dump(out/'SHA256.json',checks)
    with zipfile.ZipFile(out.with_suffix('.zip'),'x',zipfile.ZIP_DEFLATED) as zipout:
        for name in list(checks)+['SHA256.json']:zipout.write(out/name,name)
    print('Packaged',len(checks),'checksums')
if __name__=='__main__':publish(*map(Path,sys.argv[1:]))
