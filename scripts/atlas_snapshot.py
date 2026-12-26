"""Build numeric dashboard summaries locally. Never publish raw Telegram messages or invite strings."""
import sys,json,re,hashlib,csv,sqlite3,subprocess,os
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from urllib.parse import urlparse

def channel_list(env):
    text=env.read_text(encoding='utf-8-sig')
    raw=re.search(r'(?im)^[ \t]*REDTRACES_TELEGRAM_CHANNELS[ \t]*=[ \t]*([^\r\n]+)$',text)
    entries=raw[1].strip().strip("'\"").split(',') if raw else []
    public,invites=[],set()
    bad=0
    for v in entries:
        value=v.strip().rstrip('/')
        if re.fullmatch(r'(?:https?://)?t\.me/(?:joinchat/|\+)[\w-]+',value,re.I):
            invites.add(value.split('/')[-1].lstrip('+'))
        elif re.fullmatch(r'(?:(?:https?://)?t\.me/|@)?[a-zA-Z0-9_]{5,32}',value,re.I):
            public.append(value.split('/')[-1].lstrip('@').lower())
        else:bad+=1
    handles=list(dict.fromkeys(public))
    return handles,dict(total=len(entries),public=len(handles),invites=len(invites),invalid=bad,
                        duplicates=len(entries)-bad-len(invites)-len(handles))

def workbook(p):
    with ZipFile(p) as z:
        strings=[''.join(t.itertext()) for t in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        # The second worksheet carries summary cells, with some formatted blank rows.
        assert 'xl/worksheets/sheet1.xml' in z.namelist()
        assert sum(1 for x in ET.fromstring(z.read('xl/worksheets/sheet2.xml')).iter()
                   if x.tag.endswith('}v') and x.text) <= 1
        with z.open('xl/worksheets/sheet1.xml') as xml:
            for _,el in ET.iterparse(xml,events=['end']):
                if not el.tag.endswith('}row'):continue
                fields={}
                for c in el:
                    letter=c.get('r','?')[0]
                    if letter not in ('A','B'):continue
                    val=c.findtext('{*}v','')
                    fields[letter]=strings[int(val)] if c.get('t')=='s' and val else val
                el.clear()
                if fields.get('A') and fields['A'].strip().casefold() not in ('ioc',"ioc's"):
                    yield fields['A'].strip().casefold(),fields.get('B','').strip().lower()

def build(d):
    import direct_social_counts as local
    from atlas_telegram import run as telegram_check
    social=local.audit('2026-12-26 10:24:57')
    # Drop identifiers before any summary or static application output.
    social.pop('telegram_channels',None)
    from telegram_progress import include_history
    include_history(social,d/'social')
    social['autodiscovery_records']=int(local.pg("SELECT count(*) FROM collected_messages WHERE platform='autodiscovery'")[0])
    blue=local.extra_posts(d/'social')
    total=social['posts_and_comments']+blue['posts']
    social.update(bluesky_separate=blue,all_direct_social_including_bluesky=total,
                  remaining_including_bluesky=max(0,100000-total))
    telegram=telegram_check()
    src=d/'sources'
    def read(key):return (src/(key+'.source')).read_text(encoding='utf8',errors='replace')
    def clean(key):return ' '.join(re.sub('<[^>]+>',' ',read(key)).split())
    def match(key,pat):
        m=re.search(pat,clean(key),re.I)
        return int(m[1].replace(',','')) if m else None
    checks=subprocess.check_output(['git','-C',str(d/'optima-tree'),'ls-tree','-r','HEAD'],text=True)
    sheets=[]
    directory=Path('public/inventory')
    directory.mkdir(parents=True,exist_ok=True)
    with (src/'kev.source').open(encoding='utf-8-sig') as f:
        kev=list(csv.DictReader(f))
    catalog={r['cveID'].casefold() for r in kev}
    sets={'CVE':set(),'IOC':set()}
    types=Counter()
    opaque={}
    for line in checks.splitlines():
        if not line.endswith('.xlsx'):continue
        meta,name=line.split('\t',1)
        p=d/'optima'/Path(name).name
        raw=p.read_bytes()
        if hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()!=meta.split()[-1]:
            raise ValueError('Dataset fingerprint mismatch')
        category='CVE' if name.split('/')[-1].startswith('FOUND_') else 'IOC'
        local=set()
        count=0
        preview=[]
        for a,b in workbook(p):
            if not a:continue
            count+=1
            local.add(a)
            cve=bool(re.fullmatch('cve-[0-9]{4}-[0-9]{4,}',a))
            code=a.upper() if cve else opaque.setdefault(a,'ID-'+str(len(opaque)+1).zfill(6))
            preview.append([code,b if b in {'cve id','domain','url','ip','hash'} else 'other',int(a in catalog)])
            types[b if b in {'url','ip','domain','md5','sha256','sha1','hash','file hash','cve id','ipv4','ipv6'} else 'other']+=1
        sets[category].update(local)
        sheets.append(dict(file=p.name,kind=category,rows=count,unique=len(local),sha256=hashlib.sha256(raw).hexdigest()))
        assert len(preview)==count and len({row[0] for row in preview})==len(local)
        (directory/(sheets[-1]['sha256']+'.json')).write_text(json.dumps(preview,separators=(',',':')),encoding='ascii')
    assert len(sheets)==21
    # Keep overlapping providers separate. No claim, domain or organization names leave the source store.
    archive=json.loads(read('ransomarchive'))
    look=json.loads(read('feeds'))['posts']
    stats=json.loads(read('www.ransomlook.io'))
    def months(rows):return dict(sorted(Counter(str(x['discovered'])[:7] for x in rows if str(x['discovered'])[:4].isdigit()).items()))
    data=dict(checked=datetime.now(timezone.utc).isoformat(),sheets=sheets,types=types,
        unique=len(sets['CVE']|sets['IOC']),uniqueCve=len(sets['CVE']),uniqueIoc=len(sets['IOC']),
        records=sum(s['rows'] for s in sheets),telegram=telegram,
        ransomware=dict(lookup=stats['posts_total'],latest=stats['posts_24h'],posts=len(look),months=months(look),
          archive=len(archive),history=months(archive),feed=match('ransomfeed.it',r'Globale totale\s+([\d,]+)'),
          live=match('www.ransomware.live',r'database contains\s+([\d,]+)\s+victims'),
          tools=clean('www.nomoreransom.org').lower().count('download'),catalog=len(re.findall('(?m)^- ',read('deepdark')))),
        kev=dict(rows=len(kev),ransom=sum(r['knownRansomwareCampaignUse']=='Known' for r in kev),
            linked=len({r['cveID'].casefold() for r in kev} & sets['CVE'])),
        social=social,evaluation=json.loads((d/'scorecard.json').read_text()))
    (d/'summary.json').write_text(json.dumps(data,indent=2))
    # Publish neutral workbook identifiers and aggregate counts only.
    presentation=json.loads(json.dumps(data))
    for i,row in enumerate(presentation['sheets'],1):
        row['file']=f"{row['kind']} collection {i:02d}"
    b=presentation['social']['bluesky_separate']
    b['publisher_count']=len(b.pop('publishers'))
    presentation['telegram']={key:telegram[key] for key in ('monitored','public','overlap')}
    presentation['ransomware']={key:data['ransomware'][key] for key in ('archive','history','posts','latest')}
    (Path('app')/'source-snapshot.json').write_text(json.dumps(presentation,ensure_ascii=True,indent=2)+'\n')
    with (d/'workbooks.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.DictWriter(f,fieldnames=list(sheets[0]))
        wr.writeheader()
        wr.writerows(sheets)
    print({k:data[k] for k in ['records','unique','uniqueIoc','uniqueCve','types','telegram','kev']})
    print({k:v for k,v in data['ransomware'].items() if isinstance(v,(int,type(None)))})

if __name__=='__main__':build(Path(sys.argv[1]))
