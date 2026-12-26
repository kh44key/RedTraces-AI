"""Freeze the last collection-time quintile of each platform before any active selection."""
import csv,sys,io,subprocess
from pathlib import Path
from collections import Counter
from .starter import digest
from .commonio import dump,sha
SQL="""COPY (WITH limits AS (SELECT platform,
percentile_disc(.80) WITHIN GROUP (ORDER BY collected_at) AS cutoff FROM collected_messages GROUP BY platform)
SELECT c.id,c.platform,c.collected_at,c.collected_at>=l.cutoff AS reserved,
c.metadata ?| array['training_authorized','rights_status','training_permission','consent_for_training'] AS marked
FROM collected_messages c JOIN limits l USING(platform) ORDER BY c.collected_at,c.id) TO STDOUT WITH CSV HEADER"""
def reserve(root,out):
    prev={r['id'] for fn in root.glob('field-*.csv') for r in csv.DictReader(fn.open(encoding='utf-8-sig'))}
    cmd=['docker','compose','exec','-T','redtraces-postgres','psql','-Xq','-v','ON_ERROR_STOP=1','-U','redtraces','-d','redtracesai','-c',SQL]
    rows=list(csv.DictReader(io.StringIO(subprocess.check_output(cmd,text=True))))
    counts=Counter();reserved=Counter();marked=Counter();hold=set(map(digest,prev))
    for r in rows:
        k=r['platform'];counts[k]+=1
        if r['reserved']=='t':
            reserved[k]+=1;hold.add(digest(r['id']))
        if r['marked']=='t':marked[k]+=1
    dump(out/'reserved_private.json',dict(reserved=sorted(hold),earlier=sorted(digest(r['id']) for r in rows if r['reserved']=='f' and r['id'] not in prev)))
    stats=dict(n=len(rows),counts=counts,chronological=reserved,markers=marked,prior=len(prev),protected=len(hold),sha256=sha(out/'reserved_private.json'))
    dump(out/'production.json',stats)
    print(stats)
if __name__=='__main__':reserve(*map(Path,sys.argv[1:3]))
