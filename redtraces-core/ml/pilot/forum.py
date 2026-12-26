"""Title-only release adapters. No source topic, provisional labels, bodies or author fields."""
import csv,json
from pathlib import Path
from .commonio import sha
from ml.build_real_forum_discussions import safe_excerpt

def forum_rows():
    z=Path('datasets/darkforum/darkforum_title_review.csv')
    m=Path('private/datasets/mendeley/forum_title_review_queue.jsonl')
    pins={z:'d3585252037bded3e989f676566e8200a2309f3d3554b1b5ff0f59a605cafd51',m:'288e7bf8d90f5c2554a3691cd9969f1ccbb4585110310f13b504e97ac09e3929'}
    if any(sha(p)!=v for p,v in pins.items()):raise ValueError('Re-audit forum versions')
    items=[];refs=[]
    with z.open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            items.append(('Zenodo-21991378','forum',r['uid'],safe_excerpt(r['text'],190),'','','','review_only',False))
    with m.open(encoding='utf-8-sig') as f:
        for line in f:
            r=json.loads(line)
            title=safe_excerpt(r['title_redacted'],190)
            if r['assigned_partition']=='prospective_holdout':
                refs.append({'text':title});continue
            if r['assigned_partition']!='development':raise ValueError('Unknown forum split')
            items.append(('Mendeley-jt8yw5gdr2','forum',r['source_id'],title,'','','','review_only',False))
    return items,refs
