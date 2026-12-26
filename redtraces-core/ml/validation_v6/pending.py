"""No production text. Protect pre-existing chronological reservations and audit the existing queue."""
from pathlib import Path
from collections import Counter
import json,re,sys,csv,subprocess
from .export import load,read
from ml.pilot.commonio import dump,sha
from ml.pilot.review import workflow
from ml.pilot.intake import groups,uci,sanitize
from ml.pilot.starter import digest
from ml.pilot.forum import forum_rows
from ml.auxiliary_trial import prepare_aux,read_sample
from ml.benchmark_social import parts
from ml.pilot.features import incident

def audit(root,prev,out):
    prod=load(prev/'production.json')
    if prod['sha256']!=sha(prev/'reserved_private.json'):raise ValueError('Changed reservation')
    reserve=load(prev/'reserved_private.json')
    if set(reserve['reserved'])&set(reserve['earlier']):raise ValueError('Overlapping reservation')
    old={}
    for f in root.glob('field-*.csv'):
        rows=read(f)
        if any(digest(r['id']) not in reserve['reserved'] for r in rows):raise ValueError('Earlier evaluation not protected')
        old[f.name]=dict(n=len(rows),resolved=sum(r['adjudicated_label'] in ('0','1') for r in rows))
    q=prev/'review-03'
    workflow(q)
    queue=load(q/'provenance.json')
    source,held=forum_rows()
    releases={(name,digest(rid)):sanitize(text) for name,platform,rid,text,*rest in source+list(uci(prev/'uci.zip'))}
    if any(releases[(r['source_dataset'],r['source_record_id'])]!=r['text'] for r in queue):raise ValueError('Queue not tied to approved review release')
    if any(r['rights_status']!='review_only' or r['label_a'] or r['label_b'] or r['adjudicated_label'] for r in queue):raise ValueError('Prior pilot changed')
    sys.path.insert(0,str(prev/'lang'))
    from py3langid.langid import LanguageIdentifier,MODEL_FILE
    lang=LanguageIdentifier.from_pickled_model(MODEL_FILE,norm_probs=True)
    en=Counter()
    for r in queue:
        signal=re.sub(r'\bURL\b|\[redacted\]','',r['text']).strip()
        l,p=lang.classify(signal)
        en['screened_english' if l=='en' and p>=.95 else 'recheck']+=1
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    aux,_=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),tr+va+te)
    ids,excluded=groups([r['text'] for r in queue],[r['incident'] for r in queue],tr+va+te+aux+held)
    protected={r['content_hash'] for fn in root.glob('field-*.csv') for r in read(fn)}
    exact_field=sum(digest(re.sub(r'\W+',' ',r['normalized_text'].casefold()).strip()) in protected for r in queue)
    data=dict(queue=len(queue),languages=en,attested_english=0,rights=Counter(r['rights_status'] for r in queue),
       categories=Counter(r['sampling_category'] for r in queue),sources=Counter(r['source_dataset'] for r in queue),
       exact_field_hash_matches=exact_field,external_overlap=sum(i in excluded for i in ids),repeated_families=len(ids)-len(set(ids)),
       private_forms={f.name:sha(f) for f in q.glob('*.csv')},human_pairs=0,resolved=0,trainable=0,explicit_incidents=sum(bool(r['incident']) for r in queue),
       cve_rows=sum(bool(incident(r['text'])) for r in queue),prior_evaluation=old,previous_production=prod['n'],
       chronological_reserved=sum(prod['chronological'].values()),all_reserved=len(reserve['reserved']),independent_evaluation_ready=False)
    query="""SELECT platform,count(*),count(*) filter(where metadata ?| array['training_authorized','rights_status','training_permission','consent_for_training']) FROM collected_messages GROUP BY platform ORDER BY platform"""
    try:
        rows=subprocess.check_output(['docker','compose','exec','-T','redtraces-postgres','psql','-XAt','-U','redtraces','-d','redtracesai','-c',query],timeout=40,text=True)
        data['live_metadata']={p:dict(n=int(n),marked=int(k)) for p,n,k in [r.split('|') for r in rows.splitlines()]}
    except (OSError,subprocess.SubprocessError):data['live_metadata']=None
    dump(out/'pending.json',data)
    print(data)
if __name__=='__main__':audit(*map(Path,sys.argv[1:]))
