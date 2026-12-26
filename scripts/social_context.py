"""Fixed, inference-only context checks on the v6 routing band. No label access in the router."""
import csv, hashlib, json, re, sys
from pathlib import Path
import numpy as np
from ml.benchmark_social import parts
from social_v11 import evaluate

EVENT = re.compile(r"\b(?:has been|have been|was|were|got|reportedly|just|being|is|are|been)\s+(?:\w+\s+)?(?:hacked|leaked|stolen|infected|compromised|breached|hit by|exploited|targeted|exposed|attacked)\b"
    r"|\b(?:data breach|ransomware attack|attackers? (?:gain|steal|target|exploit|use|spread|access)|"
    r"hackers? (?:gain|steal|target|exploit|use|spread|access)|malware (?:campaign|attack|infect)|"
    r"zero.day|phishing (?:campaign|attack|email|scam)|exploited in the wild|cve[- ]\d{4}|"
    r"security (?:flaw|vulnerability)|breach (?:affects|exposes|hits)|leaks? (?:data|passwords|credentials)|"
    r"(?:million|thousand|\d+[km]) (?:accounts?|customers?|users?|records?|passwords?))",re.I)
PROMO = re.compile(r"\b(?:webinar|register|registration|join (?:us|me|our)|come (?:meet|see|join)|"
    r"free (?:trial|demo|guide|course|download|ebook|training|report)|"
    r"download (?:our|your|the)|book (?:your|a)|learn (?:how|more)|"
    r"we.re (?:hiring|excited|proud)|proud to|pleased to|sponsoring|exhibiting|booth|"
    r"opening keynote|tickets|congratulations|congrats|honored to|award|"
    r"job|jobs|career|careers|vacancy|recruiting|hiring|apply now|jobsearch|"
    r"our (?:solution|product|services|platform|team|experts|booth)|"
    r"market (?:size|research|share|forecast|report)|stock|shares|investors?|"
    r"ipo|quarterly|earnings|revenue|valuation|dividend|venture capital|funding round|acquisition)\b",re.I)

def run(data, out):
    out.mkdir(exist_ok=False)
    va=parts(Path('outputs/social-v2/social_v2.jsonl.gz'))[1]
    tx=[r['text'] for r in va]
    lock=json.loads((data/'validation-v6/frozen.json').read_text())
    features=data/'pilot-v5/validation.npz'
    assert hashlib.sha256(features.read_bytes()).hexdigest()==lock['feature_sha256']
    ref=json.loads((data/'validation-v6/reference.json').read_text())
    digest=lambda seq:hashlib.sha256(json.dumps(seq,ensure_ascii=False).encode()).hexdigest()
    assert digest(tx)==ref['ordered_text_sha256']
    cfg=lock['candidate']
    distance=np.load(features)['x'][:,:4]@cfg['weights']-cfg['threshold']
    band=np.abs(distance)<=.2
    baseline=distance>=0
    assert len(tx)==2215 and int(band.sum())==533
    routed=[t for i,t in enumerate(tx) if band[i]]
    def votes(model):
        p=json.loads((data/'social-v9/run'/(model+'_private.json')).read_text())
        assert p['recipe']['input_sha256']==digest(routed) and len(p['votes'])==533
        signal=np.zeros(len(tx),dtype=int)
        signal[band]=[{'T':1,'G':-1,'I':-1,'U':0}[v] for v in p['votes']]
        return signal
    q,n=votes('qwen'),votes('deberta')
    event=np.array([bool(EVENT.search(t)) for t in tx])
    promo=np.array([bool(PROMO.search(t)) for t in tx])&~event
    context=event.astype(int)-promo.astype(int)
    outputs={'v11 Event context':np.where(band&(context!=0),event,baseline),
             'v11 Context agreement':np.where(band&(context!=0)&((q==context)|(n==context)),event,baseline),
             'v11 Commercial context':np.where(band&promo&(q<0),False,baseline),
             'v11 Event confirmation':np.where(band&event&(q>0)&(n>0),True,baseline)}
    np.savez_compressed(out/'predictions.npz',**outputs)
    path=data/'validation-v6/helper/validation.csv'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==lock['reference_sha256']
    with path.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    business=np.array([bool(int(r['business'])) for r in rows])
    y=np.array([r['label'] for r in va])
    assert np.array_equal(y,[int(r['label']) for r in rows])
    results=[]
    for name,p in outputs.items():
        assert np.array_equal(p[~band],baseline[~band])
        score=evaluate(name,y,p,band,baseline==y,business)
        results.append(score)
        print(name,score['correct'],score['tp'],score['fp'],score['fn'],score['business_fp'])
    (out/'result.json').write_text(json.dumps(dict(results=results),indent=2)+'\n')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
