"""Offline intake. Review authority and model training authority are separate."""
import re,json,zipfile,csv,io,random,sys,html,unicodedata
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer
from ml.auxiliary_trial import prepare_aux,read_sample,predict
from ml.benchmark_social import parts,key
from ml.social_dataset import normalize as model_normalize
from .starter import digest,normalize,safe,write_csv,required,rows
from .features import runtime,incident
from .commonio import dump,sha
from scipy.special import expit
from .evaluate import patterns

QUOTA=dict(short_threat=400,misleading=350,promotion=250,informal=250,uncertain_score=300,disagreement=250,random_production=200)
PIN='bd6182891adb3cfc8334b82c062176dfbebc563bf0ba07e31c2645f916865a0a'
FIELDS='id text normalized_text platform source_dataset source_record_id language published_at_utc incident duplicate_group original_label annotation_method label_a label_b adjudicated_label reason rights_status split word_count character_count model_confidence sampling_category'.split()
BLIND=['id','text','label','reason']

def sanitize(t):
    t=unicodedata.normalize('NFKC',html.unescape(t))
    t=re.sub(r'<[^>]*>',' ',t)
    t=re.sub(r'[\u200b-\u200f\u202a-\u202e\ufeff]','',t)
    t=re.sub(r'(?i)(?:https?://|www\.)\S+|\b(?:[a-z0-9-]+\.)+(?:com|net|org|me|io|co|be|ru|uk|info|xyz|in|us|onion|cc|ly|tv|de|biz|pw|cn|to|gg|eu|pl)\b\S*',' URL ',t)
    t=re.sub(r'[\w.+-]+@[\w.-]+\.\w+|@\w+|(?<![\w-])(?:\+?\d[ .()-]*){8,}|\b[\w-]{40,}\b',' [redacted] ',t)
    return ' '.join(t.split())

def stamp(t):
    if not t:return ''
    a=datetime.fromisoformat(t)
    return a.astimezone(timezone.utc).isoformat() if a.tzinfo else ''

def uci(path):
    if sha(path)!=PIN:raise ValueError('UCI archive changed')
    with zipfile.ZipFile(path) as z:
        for name in sorted(z.namelist()):
            if '/' in name or not name.endswith('.csv'):continue
            for r in csv.DictReader(io.StringIO(z.read(name).decode('utf-8-sig'))):
                if r['CLASS'] not in ('0','1'):raise ValueError('Unexpected spam label')
                yield ('UCI-380','youtube',required(r,'COMMENT_ID'),r['CONTENT'],stamp(r['DATE']),r['CLASS'],'','review_only',False)

def extra(path,private):
    cfg=json.loads(path.read_text(encoding='utf-8-sig'))
    for spec in cfg['sources']:
        source=required(spec,'format')
        if source not in ('exchange','cybattt','production','approved'):raise ValueError('Unknown adapter')
        evidence=path.parent/required(spec,'review_document')
        if spec.get('review_authorized') is not True or not evidence.stat().st_size or sha(evidence)!=required(spec,'review_sha256'):
            raise ValueError('Require documented review and offline triage authority')
        src=path.parent/required(spec,'path')
        if sha(src)!=required(spec,'sha256'):raise ValueError('Changed source')
        if source=='exchange' and sha(src)!='5155d75d13bf0df5cef8ec98d840cce5adf94450bb920af8812c475d7c4e3bf9':
            raise ValueError('Only the original full training split is supported')
        if source=='cybattt' and sha(src)!='d0309914c4d296f4f6884154c1c1a11a34df9ac4b579cbda6ca62d2df87e8e1d':
            raise ValueError('Unexpected CybAttT release')
        if source=='production':
            if sha(private/'reserved_private.json')!=json.loads((private/'production.json').read_text())['sha256']:raise ValueError('Reservation changed')
            allowed=set(json.loads((private/'reserved_private.json').read_text())['earlier'])
        fields={'exchange':['text','label'],'cybattt':['text','majority'],'production':['id','platform','raw_text','posted_at','incident'],'approved':['id','platform','text','published_at_utc','incident']}[source]
        for i,r in rows(path.parent,spec,fields):
            v=r.get('majority',r.get('label',''))
            if source=='cybattt' and v not in ('Normal_News','High_Risk_News','Not_News'):continue
            if source=='exchange' and v not in ('0','1'):raise ValueError('Invalid label')
            prod=source=='production'
            if prod and digest(r['id']) not in allowed:continue
            if source=='approved' and r.get('split')!='train':raise ValueError('Require train split in approved adapter')
            yield (source if source!='approved' else required(spec,'name'),r.get('platform','x'),r.get('id',str(i)),
                   r['raw_text' if prod else 'text'],stamp(r.get('posted_at' if prod else 'published_at_utc','')),
                   v,r.get('incident',''),'review_only',prod)

def groups(texts,incidents,reference):
    """Transitive components. A single protected match blocks the entire family."""
    parent=list(range(len(texts)))
    def find(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    def union(i,j):
        a,b=find(i),find(j)
        parent[max(a,b)]=min(a,b)
    seen={}
    blocked=set()
    refs={key(r) for r in reference}
    cves={c for r in reference for c in incident(r['text'])}
    def canonical(t):return key(dict(text=model_normalize(normalize(t))))
    keys=list(map(canonical,texts))
    for i,t in enumerate(texts):
        cs=incident(t)
        if not keys[i] or keys[i] in refs or cs&cves:blocked.add(i)
        for x in ['t/'+keys[i]]+['c/'+c for c in cs]+(['i/'+incidents[i].strip().casefold()] if incidents[i].strip() else []):
            union(i,seen.setdefault(x,i))
    vec=HashingVectorizer(analyzer='char_wb',ngram_range=(4,4),n_features=2**20,alternate_sign=False,dtype=np.float32)
    if not keys:return [],set()
    a=vec.transform(keys)
    b=vec.transform([key(r) for r in reference]) if reference else None
    for n in range(0,len(texts),64):
        q=a[n:n+64]
        ix,jx=np.where((q@a.T).toarray()>=.86)
        for i,j in zip(ix,jx):union(n+int(i),int(j))
        if b is not None:blocked.update(n+int(i) for i in np.where((q@b.T).toarray().max(1)>=.82)[0])
    return [find(i) for i in range(len(texts))],{find(i) for i in blocked}

def assign(rs,seed=137):
    shuffled=rs.copy();random.Random(seed).shuffle(shuffled)
    picked=[];counts=Counter()
    # Random stratum first to avoid skewing its capture toward leftovers.
    for category in ['random_production','informal','short_threat','misleading','promotion','disagreement','uncertain_score']:
        pool=[r for r in shuffled if not r['sampling_category'] and category in r['_eligible']]
        if category in ('uncertain_score','disagreement'):pool.sort(key=lambda r:r['model_confidence'])
        for r in pool[:QUOTA[category]]:
            r['sampling_category']=category;counts[category]+=1;picked.append(r)
    return picked,{k:counts[k] for k in QUOTA}

def run(root,private,out,manifest=None):
    sys.path.insert(0,str(private/'lang'))
    from py3langid.langid import LanguageIdentifier,MODEL_FILE
    lang=LanguageIdentifier.from_pickled_model(MODEL_FILE,norm_probs=True)
    source=list(uci(private/'uci.zip'))
    from .forum import forum_rows
    titles,reserved_titles=forum_rows()
    source.extend(titles)
    if manifest:source.extend(extra(manifest,private))
    reasons=Counter()
    pool=[];ids=set()
    for name,platform,rid,raw,date,old,inc,status,prod in source:
        identity=digest(name+'|'+platform+'|'+rid)
        if not rid or identity in ids:reasons['invalid_or_duplicate_id']+=1;continue
        ids.add(identity)
        t=sanitize(raw)
        if '\ufffd' in t or not 12<=len(t)<=700 or re.search(r'[\x00-\x1f]|@|(?i:\b(?:password|phone|address|whatsapp|call me|i am \d+|i.m \d+|years old)\b)',t):
            reasons['quality_or_privacy']+=1;continue
        signal=re.sub(r'\bURL\b|\[redacted\]','',t).strip()
        if len(re.findall('[a-zA-Z]{2,}',signal))<4:reasons['insufficient_text']+=1;continue
        language,p=lang.classify(signal)
        if language!='en' or p<.95:reasons['language_unverified']+=1;continue
        r=dict.fromkeys(FIELDS,'')
        r.update(id=identity[:24],text=t,normalized_text=model_normalize(t),platform=platform,source_dataset=name,source_record_id=digest(rid),
             language='en',published_at_utc=date,incident=inc,original_label=old,annotation_method='pending_pair',rights_status=status,
             split='pool',word_count=len(t.split()),character_count=len(t),_production=prod)
        pool.append(r)
    tr,va,te=parts(root/'social_v2.jsonl.gz')
    aux,_=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),tr+va+te)
    families,excluded=groups([r['text'] for r in pool],[r['incident'] for r in pool],tr+va+te+aux+reserved_titles)
    unique=[]
    for i,(g,r) in enumerate(zip(families,pool)):
        if g in excluded:reasons['benchmark_aux_or_holdout']+=1;continue
        if i!=g:reasons['duplicate_family']+=1;continue
        r['duplicate_group']=digest(r['normalized_text']);unique.append(r)
    svm,_,aux_model=runtime(root)
    tx=[r['normalized_text'] for r in unique]
    if tx:
        a=expit(3*svm.decision_function(tx));b=predict(aux_model,tx)
        for r,u,v in zip(unique,a,b):
            t=r['text']
            hit=lambda k:bool(re.search(patterns[k],t,re.I))
            flags=[]
            if r['_production']:flags.append('random_production')
            if hit('threat') and r['character_count']<80:flags.append('short_threat')
            if hit('terminology') and not hit('threat'):flags.append('misleading')
            if hit('promotion') or re.search(r'\b(?:check out|check my|sub to|my channel|follow me|new video|make money|earn money)\b',t,re.I):flags.append('promotion')
            if re.search(r'\b(?:my|we|i|our|got)\b',t,re.I) and re.search(r'hacked|phish|breach|infect|stolen|compromis|scam',t,re.I):flags.append('informal')
            if (u>=.5)!=(v>=.5):flags.append('disagreement')
            r['model_confidence']=float(.5+abs((u+v)/2-.5))
            if r['model_confidence']<=.60:flags.append('uncertain_score')
            r['_eligible']=flags
    selected,counts=assign(unique)
    by_source={s:dict(Counter(r['sampling_category'] for r in selected if r['source_dataset']==s)) for s in sorted(set(r['source_dataset'] for r in selected))}
    out.mkdir(exist_ok=False)
    dump(out/'provenance.json',[{k:r[k] for k in FIELDS} for r in selected])
    for name,seed in [('a',137),('b',2026)]:
        rs=selected.copy();random.Random(seed).shuffle(rs)
        write_csv(out/f'annotation_reviewer_{name}.csv',BLIND,[(r['id'],r['text'],'','') for r in rs])
    report=dict(reserved_titles=len(reserved_titles),raw=len(source),excluded=reasons,unique=len(unique),selected=len(selected),categories=counts,by_source=by_source,
              shortage={k:QUOTA[k]-counts[k] for k in QUOTA},awaiting=len(selected),eligible_new_training=0,
              sources=Counter(r['source_dataset'] for r in selected),archive_sha256=PIN,manifest_sha256=sha(manifest) if manifest else None)
    dump(out/'pilot.json',report)
    print(report)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
