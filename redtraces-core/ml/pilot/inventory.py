"""Evidence ledger for the audited release snapshot. Counts refer to new training intake only."""
import json,sys
from pathlib import Path
from .commonio import table
from .sources import G,urls
def inventory(d,out):
    release=json.loads((d/'release.json').read_text())
    prod=json.loads((d/'production.json').read_text())
    when=release['uci']['retrieved'][:10]
    records=[]
    def add(name,repo,file,version,date,n,lang,labels,method,human,text,lic,status,reason,existing=0,review=0):
        url=repo if repo.startswith(('https','local')) else 'https://github.com/'+repo
        link=release[file]['url'] if file in release else file
        records.append(dict(dataset=name,source_url=url,download_url=link,version=version,publication_date=date,retrieval_or_audit_date=when,
        records=n,language=lang,original_labels=labels,methodology=method,annotation=human,original_text=text,license=lic,
        training_permission=status,commercial_usage='Not cleared for this content and use',accepted_new_training=0,
        rejected_or_held_from_new_training=n,existing_component_rows=existing,review_queue=review,reasons=reason))
    q='quarantine'
    unknown='content license unverified'
    add('CyberTweets','behzadanksu/cybertweets','cyber','annotated.csv','2018 corpus',21368,'English benchmark','threat positive, business and irrelevant negative, unknown excluded','published annotation field reconciled by ID','human reference','yes',unknown,'frozen evaluation only','16,996 reconciled, 9,229 training. No fresh rights grant',9229)
    kw='https://data.mendeley.com/datasets/6tx3ndy6d9/2'
    add('Kwon manual sample',kw,kw,'2','2023-11-10',2000,'English subset','CA-positive / CA-negative','F and G annotators must match H final','human','yes','CC BY 4.0','frozen evaluation only','Separate auxiliary model. No rule or self-training rows',1391)
    add('Kwon extended pool',kw,kw,'2','2023-11-10','unverified','mixed or unverified','cyberattack relevance','rule or semi-supervised derivatives','automated','unverified','CC BY 4.0',q,'Separate from human reference')
    add('Microsoft Exchange CTI','PEASEC/msexchange-server-cti-dataset','exchange','master full','unverified',3001,'English','event-specific relevance','three experts, may use linked context','human','yes',unknown,q,'1,800 train only. 600 development and 601 test reserved. Needs rights and text-only review')
    add('CybAttT','HudaLughbi/CybAttT','cybattt','df_m.csv','2024',36080,'English','high risk, normal, non-news, excluded','three votes plus majority','human','yes',unknown,q,'Requires rights and fresh CTI mapping. Nine exclusions')
    add('CySecAlert','PEASEC/CySecAlert',release['alert1']['url']+' | '+release['alert2']['url'],'main','2021',13306,'unverified','1 irrelevant, 2 promotional, 3 relevant, 4 vulnerability, 5 unknown','released human code, verify rare and inconsistent cases','human codes','IDs only','BSD-2-Clause code',q,'No permitted original text. Do not duplicate through Exchange')
    add('Tweezers','jiancui-research/tweezers','https://github.com/jiancui-research/tweezers/tree/main/data','202401/02','2025 paper','10392 reported','unverified','uninformative / security / other','five experts per paper, released subset has event IDs','reported human','no original in inspected files',unknown,q,'438 event evaluation objects, no direct CTI labels or text')
    add('Threat existence','https://aclanthology.org/N19-1140/','https://github.com/viczong/cybersecurity_threat_severity_analysis','paper','2019','6000 reported','English reported','threat existence distinct from severity','five judgments reported','reported human','unavailable',unknown,q,'Original repository returned HTTP 404')
    add('Multimodal phishing','sergej-schultenkaemper/phishing-corpus','https://github.com/sergej-schultenkaemper/phishing-corpus/tree/main/data','main','unverified','2353 reported','2042 English reported','phishing image or post','annotation separate from Gemini analysis','mixed','titles and images',unknown,q,'2,202 Reddit objects inspected by schema. Need reuse authorization, text-only evidence and independent review')
    for i,(n,lab,human) in enumerate([(2500,'CTI +/-','human cross-annotation'),(99789,'CSI +/-','automatic self-training'),(999987,'none','none')]):
        add(['CTI-ANN sample','CTI-ANN automatic','CTI-ANN entire'][i],'bigbases/CTI-ANN','ann'+str(i),'main','unverified',n,'unverified',lab,human,human,'summaries and IDs' if i<2 else 'IDs only','CC BY 4.0 data artifacts',q,'Original posts absent. Summaries excluded')
    add('UCI YouTube Spam Collection','https://archive.ics.uci.edu/dataset/380/youtube+spam+collection','uci','DOI 10.24432/C58885','2015',1956,'English screened','spam / non-spam','source task only','CTI labels pending','yes','CC BY 4.0','local review only','Spam label discarded as training target. Pending independent labels and training clearance',review=218)
    for dataset,src,n,pub,used,why in [
        ('Mendeley English forum titles','https://data.mendeley.com/datasets/jt8yw5gdr2/1',2579,'2026-03-30',424,'2,466 sanitized unique titles. 487 prior holdout titles reserved. No bodies or topic labels used.'),
        ('Zenodo DarkForums safe tier','https://zenodo.org/records/21991378',201,'2026-08-18',21,'145 sanitized titles. Prior automated decisions ignored. No bodies used.')]:
        add(dataset,src,src,'1',pub,n,'English screened','No independent binary CTI gold','title-level only','pending','redacted titles','CC BY 4.0','local review only',why,review=used)
    add('RedTraces snapshot','local PostgreSQL','none','collection-time snapshot',when,prod['n'],'mixed','no verified labels','permission-marker counts and hashed reservation','unreviewed','not exported','per-source authorization needed',q,'No explicit permission markers in checked fields. Unverified signals and existing evaluation candidates excluded')
    for repo,desc in [('ndionysus/twitter-cyberthreat-detection','Identifiers require permitted text access'),('https://huggingface.co/datasets/naufalso/cybersec-topic-classification-dataset','Topic labels are not independently adjudicated CTI'),('https://archive.ics.uci.edu/dataset/228/sms+spam+collection','Private SMS and spam task mismatch')]:
        add(repo.split('/')[-1],repo,'none','lead','unverified','unverified','unverified','not validated','discovery only','unverified','not acquired',unknown,q,desc)
    table(out/'dataset_inventory.csv',records)
if __name__=='__main__':inventory(*map(Path,sys.argv[1:3]))
