"""Audit the kit in isolation. No pipeline used for fitting imports this module."""
from pathlib import Path
from collections import Counter,defaultdict
import re,sys
from .cohort import read,load,verify,digest,canon,families,inputs,DATA
from ml.pilot.commonio import dump,table,sha
from ml.pilot.starter import safe
from ml.pilot.intake import groups
from ml.auxiliary_trial import prepare_aux,read_sample
from ml.benchmark_social import parts

def dist(rs):
    return dict(n=len(rs),zero=sum(x['label']=='0' for x in rs),one=sum(x['label']=='1' for x in rs),uncertain=sum(x['label']=='uncertain' for x in rs))

def review(root,prev,v6,out):
    kit=out/'kit'
    q=prev/'review-03'
    training,va,protected,original=inputs(root,prev,v6,out)
    by={r['id']:r for r in original}
    master=read(kit/'RedTraces-663-AI-Review.csv')
    if len(master)!=663 or {r['id'] for r in master}!=set(by):raise ValueError('Remapped IDs')
    for r in master:
        o=by[r['id']]
        if r['text']!=safe(o['text']) or any(r[k]!=o[k] for k in ['source_dataset','sampling_category','rights_status']):raise ValueError('Changed source fields')
        if r['annotation_method']!='AI_provisional' or r['training_eligible']!='no' or o['rights_status']!='review_only' or any(o[k] for k in ['label_a','label_b','adjudicated_label']):raise ValueError('Invalid annotation status')
    for name in 'AB':
        old=read(q/('annotation_reviewer_'+name.lower()+'.csv'))
        if old!=read(kit/('blind_'+name+'.csv')):raise ValueError('Changed reviewer form')
    rows=[]
    for column in ('source_dataset','sampling_category','confidence','category','similar_template'):
        for value in sorted({r[column] for r in master if r[column]}):
            rows.append(dict(field=column,value=value,**dist([r for r in master if r[column]==value])))
    table(out/'review_counts.csv',rows)
    texts=[by[r['id']]['text'] for r in master]
    # Threshold and rule changes are diagnostic only. Preserve each original ID.
    ix,e=families(texts,cutoff=.80)
    components=defaultdict(list)
    for g,r in zip(ix,master):components[g].append(r)
    families_found=[]
    for rs in sorted(components.values(),key=len,reverse=True):
        if len(rs)>1:
            families_found.append(dict(group=len(families_found)+1,**dist(rs),previously_marked=sum(bool(r['similar_template']) for r in rs),
                                       mixed_calls=len({r['label'] for r in rs})>1))
    table(out/'review_templates.csv',families_found,['group','n','zero','one','uncertain','previously_marked','mixed_calls'])
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    aux,_=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),tr+va+te)
    g,excluded=groups(texts,['']*len(texts),tr+va+te+aux)
    hard=[r for r in master if r['sampling_category'] in ('misleading','disagreement','short_threat','informal') and r['label']=='0']
    keywords=[r for r in master if r['label']=='0' and re.search(r'\b(?:hack\w*|breach\w*|virus\w*|malware|phish\w*|scam\w*|security|attack\w*|leak\w*|fraud\w*|spyware|vulnerab\w*)\b',r['text'],re.I)]
    data=dict(**dist(master),original_ids_verified=len(by),unique_canonical=len(set(map(canon,texts))),
        prior_flagged=sum(bool(r['similar_template']) for r in master),candidate_families=len(families_found),candidate_rows=sum(r['n'] for r in families_found),
        repeated_beyond_first=sum(r['n']-1 for r in families_found),mixed_families=sum(r['mixed_calls'] for r in families_found),
        template_links=e,grouped_proxy=dist([rs[0] for rs in components.values()]),prior_screen_matches=sum(i in excluded for i in g),
        hard_negative_candidates=len(hard),negative_with_security_terms=len(keywords),without_UCI=dist([r for r in master if r['source_dataset']!='UCI-380']),
        priority=Counter(r['priority'] for r in master),human_labels=0,eligible=0,provenance='AI_provisional / review_only',
        protected_originals=load(kit/'review_summary.json')['original_sha256'])
    dump(out/'pilot_analysis.json',data)
    print(data)
if __name__=='__main__':review(*map(Path,sys.argv[1:]))
