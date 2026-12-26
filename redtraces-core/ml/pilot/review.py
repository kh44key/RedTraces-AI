"""Blind pair comparison and separate final approval, always in fresh directories."""
import argparse,json,csv,math,sys
from collections import Counter
from pathlib import Path
from sklearn.metrics import cohen_kappa_score
from .intake import BLIND
from .starter import safe,write_csv,required
from .commonio import dump,sha

def read(path,expected,blank=False):
    got={}
    with path.open(encoding='utf-8-sig',newline='') as f:
        data=csv.DictReader(f)
        if data.fieldnames!=BLIND:raise ValueError('Unexpected review fields')
        for r in data:
            k=r['id']
            if None in r or None in r.values() or k not in expected or k in got or r['text']!=safe(expected[k]['text']):
                raise ValueError('Unknown, changed or duplicate review item')
            v=r['label'].strip().casefold()
            if blank and (v or r['reason'].strip()):raise ValueError('Queue already annotated')
            if not blank and (v not in {'0','1','uncertain'} or (v=='uncertain' and not r['reason'].strip())):
                raise ValueError('Incomplete label or uncertain without reason')
            got[k]=(v,r['reason'].strip())
    if got.keys()!=expected.keys():raise ValueError('Missing items')
    return got

def workflow(q,out=None,people=None,third=None,approval=None):
    rows=json.loads((q/'provenance.json').read_text(encoding='utf8'))
    by={r['id']:r for r in rows}
    if len(rows)!=len(by) or not rows:raise ValueError('Invalid queue')
    a,b=(read(q/f'annotation_reviewer_{i}.csv',by,out is None) for i in 'ab')
    if out is None:
        if len(by)>1 and list(a)==list(b):raise ValueError('Shuffles match')
        print(len(by),'blind pairs verified')
        return
    if not people or len(set(v.strip().casefold() for v in people if v.strip()))!=(3 if third else 2) or len(people)!=(3 if third else 2):
        raise ValueError('Require distinct reviewer identifiers')
    disputes={k:r for k,r in by.items() if a[k][0]!=b[k][0] or a[k][0]=='uncertain'}
    final=read(third,disputes) if third else {}
    same=sum(a[k][0]==b[k][0] for k in by)
    uncertain=sum('uncertain' in (a[k][0],b[k][0]) for k in by)
    kappa=cohen_kappa_score([a[k][0] for k in by],[b[k][0] for k in by],labels=['0','1','uncertain']) if len({a[k][0] for k in by}|{b[k][0] for k in by})>1 else None
    grants={}
    if approval:
        auth=json.loads(approval.read_text(encoding='utf-8-sig'))
        if required(auth,'queue_sha256')!=sha(q/'provenance.json'):raise ValueError('Wrong queue')
        for item in auth['grants']:
            doc=approval.parent/required(item,'training_document')
            if item.get('training_authorized') is not True or not doc.stat().st_size or sha(doc)!=required(item,'training_sha256'):raise ValueError('Training rights evidence missing')
            for k in item['approved_ids']:
                if k not in by or k in grants or by[k]['source_dataset']!=item['source'] or k not in item['english_verified_ids']:raise ValueError('Wrong grant scope')
                grants[k]=item['training_sha256']
    for k,r in by.items():
        value,reason=final.get(k,('uncertain','pending') if k in disputes else a[k])
        resolved=value in ('0','1')
        approved=resolved and k in grants
        r.update(label_a=a[k][0],label_b=b[k][0],adjudicated_label=value,reason=reason,
                 annotation_method='third_review' if k in final else 'unresolved' if k in disputes else 'pair_agreement',
                 split='candidate' if approved else 'quarantine',rights_status='approved_training' if approved else 'review_only',
                 evidence=grants.get(k,''),reason_a=a[k][1],reason_b=b[k][1])
    accepted=[r for r in rows if r['split']=='candidate']
    out.mkdir(exist_ok=False)
    if disputes and not third:write_csv(out/'adjudicate.csv',BLIND,[(k,r['text'],'','') for k,r in disputes.items()])
    dump(out/'resolved_private.json',rows)
    dump(out/'approved.json',accepted)
    dump(out/'review_log.json',dict(reviewers=people,queue_sha256=sha(q/'provenance.json'),approval_sha256=sha(approval) if approval else None,approved_sha256=sha(out/'approved.json')))
    stats=dict(n=len(rows),agreement_percent=100*same/len(rows),kappa=kappa,disagreements=len(rows)-same,uncertain_either=uncertain,
               adjudication_needed=len(disputes),unresolved=sum(r['adjudicated_label']=='uncertain' for r in rows),
               resolved_labels=Counter(r['adjudicated_label'] for r in rows),accepted=Counter(r['adjudicated_label'] for r in accepted))
    dump(out/'agreement.json',stats)
    print(stats)
    return stats

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('q',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--people',nargs='+')
    p.add_argument('--third',type=Path)
    p.add_argument('--approval',type=Path)
    workflow(**vars(p.parse_args()))
