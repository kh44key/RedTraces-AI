"""Reconcile historical negative subclasses without storing IDs or raw messages."""
import sys,csv,json
from pathlib import Path
from collections import defaultdict,Counter
from .sources import G,urls
from .audit_sources import rows
from .commonio import dump
from ml.social_dataset import normalize,SRC
from ml.benchmark_social import parts,key
def audit(root,d):
    src={r['id']:r['annotation'] for r in rows(G+urls['cyber'])}
    labels=defaultdict(set)
    with SRC.open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['quality_tier']!='externally_annotated_tweet':continue
            c=src[r['doc_id']]
            if c not in ('threat','business','irrelevant') or int(c=='threat')!=int(r['label']):raise ValueError('Labels changed')
            labels[r['split'],normalize(r['text']),int(r['label'])].add(c)
    train,val,_=parts(root/'social_v2.jsonl.gz')
    with (d/'paired_private.csv').open(encoding='utf-8-sig') as f:
        pred=[int(r['v4']) for r in csv.DictReader(f) if r['split']=='validation']
    result={}
    for name,rs in [('train',train),('validation',val)]:
        stats=defaultdict(Counter)
        for i,r in enumerate(rs):
            g=labels[name,r['text'],r['label']]
            if not g:raise ValueError('No match')
            k=next(iter(g)) if len(g)==1 else 'ambiguous'
            stats[k]['n']+=1
            if name=='validation':stats[k]['wrong']+=int(pred[i]!=r['label'])
        result[name]=stats
    dump(d/'business.json',result)
    print(result)
if __name__=='__main__':audit(*map(Path,sys.argv[1:3]))
