"""Offline evidence extraction and ranking. No identity, breach or blocking verdicts."""
import hashlib
import ipaddress
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from common.preprocessing import preprocess_text
from common.ioc import reference_metadata

# Conservative English phrases, not one-to-one assignments from actor or product names.
BEHAVIOR = {
    "T1566.001": r"(?:spear[- ]?phishing|phishing|malicious email).{0,52}\battachment",
    "T1566.002": r"(?:spear[- ]?phishing|phishing|malicious email).{0,52}\blink",
    "T1059.001": r"(?:execut\w+|ran|using|used)\s+(?:a\s+)?powershell\b",
    "T1059.003": r"(?:execut\w+|ran|using|used)\s+cmd\.exe\b",
    "T1486": r"(?:encrypts?|encrypted|encrypting)\s+(?:the |victim.s |user.s |their )?(?:files|drives|data)\b.{0,90}\bransom|ransomware.{0,100}\bencrypt\w*\b",
    "T1003": r"\bcredential dumping\b|\bdump(?:ed|ing)? (?:user |windows )?credentials\b",
    "T1110": r"\bbrute[- ]forc(?:e|ing)\s+(?:attacks?|logins?|passwords?|credentials?)",
    "T1110.003": r"\bpassword spray(?:ing)?\b",
    "T1498": r"\b(?:network|volumetric) (?:denial.of.service|ddos)\b",
    "T1190": r"\bexploit\w* (?:an? |the )?(?:public[- ]facing|internet[- ]facing) (?:application|server|service)",
    "T1078": r"\b(?:used|using|abused) (?:compromised|stolen|valid) (?:accounts|credentials)\b",
    "T1195.002": r"\bsoftware supply[- ]chain attack\b",
    "T1041": r"\bexfiltrat\w+.{0,65}\b(?:c2|command.and.control) (?:channel|server)",
    "T1566": r"\b(?:spear[- ]?phishing|phishing) (?:emails?|campaigns?|attacks?|messages?)\b",
}
PHRASES = {k:re.compile(v,re.I) for k,v in BEHAVIOR.items()}
TOKEN = re.compile(r"\bT\d{4}(?:\.\d{3})?\b",re.I)
CVE = re.compile(r"\bCVE-\d{4}-\d{4,9}\b",re.I)
IGNORE = {"system","at","menu","net","find","route","ftp","mail","pass","explorer","windows","agent","cookie",
          "team","ping","black","patch","apple","copy","user","cloud","event","prompt","light","test","security","screen","browser"}

@lru_cache(maxsize=1)
def catalog():
    doc=json.loads(Path(__file__).with_name("enterprise20.json").read_text(encoding="utf8"))
    names={}
    for code,kind,name,aliases in doc["entities"]:
        for variant in [name,*aliases]:
            if len(variant)<4 or variant.casefold() in IGNORE: continue
            names[variant.casefold()] = (kind,name,code,variant)
    # Index phrases on their first token, so adding aliases doesn't scan the entire dictionary per post.
    index=defaultdict(list)
    for alias,row in sorted(names.items(),key=lambda p:-len(p[0])):
        first=re.match(r"\w+",alias)
        if first: index[first[0]].append((alias,row))
    return doc["techniques"],index

def extract(text):
    techniques, index=catalog()
    hits={}
    for match in TOKEN.finditer(text):
        if match[0].upper() in techniques:
            hits[match[0].upper()]=(match,"explicit ID")
    for code,pattern in PHRASES.items():
        if code in hits or code not in techniques: continue
        if code=="T1566" and any(c.startswith("T1566.") for c in hits): continue
        m=pattern.search(text)
        if m and not re.search(r"\b(?:no|never|not|prevent|without)\b.{0,32}$",text[max(0,m.start()-45):m.start()],re.I):
            hits[code]=(m,"phrase")
    mapped=[dict(id=k,name=techniques[k][0],tactics=techniques[k][1],basis=b,evidence=m[0][:160])
            for k,(m,b) in hits.items()]
    entities={}
    folded=text.lower()
    for token in re.finditer(r"\w+",folded):
        for alias,(kind,name,code,variant) in index.get(token[0],()):
            start=token.start()
            end=start+len(alias)
            if not folded.startswith(alias,start) or (end<len(folded) and folded[end].isalnum()): continue
            if " " not in alias and not any(c.isdigit() for c in alias) and text[start:end]!=variant:
                continue
            entities[code]=dict(kind="actor" if kind=="intrusion-set" else kind,name=name,id=code,basis="ATT&CK name")
            break
    return list(entities.values())[:20],mapped

def _values(mapping, key):
    value = mapping.get(key) if isinstance(mapping,dict) else None
    return [v for v in value[:50] if isinstance(v,str)] if isinstance(value,list) else []


def observable_set(meta, text):
    values=set()
    iocs=meta.get("iocs") or {}
    for family in ("ipv4","ipv6","md5","sha1","sha256","domains"):
        for v in _values(iocs,family):
            if not isinstance(v,str): continue
            v=v.lower().strip(". ")
            if family.startswith("ip"):
                try:
                    ip=ipaddress.ip_address(v)
                    if not ip.is_global or ip.is_multicast: continue
                    v=ip.compressed
                except ValueError: continue
            elif family=="domains":
                if not re.fullmatch(r"(?=.{4,200}$)(?:[a-z0-9-]+\.)+[a-z]{2,24}",v): continue
                if re.search(r"(^|\.)(?:t\.me|telegram\.me|telegram\.org|x\.com|google\.com|github\.com|twitter\.com|reddit\.com|facebook\.com|instagram\.com|linkedin\.com|microsoft\.com|youtube\.com|t\.co|nist\.gov|mitre\.org|cve\.org|bit\.ly|example\.com)$",v): continue
            elif not re.fullmatch(r"(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64})",v): continue
            values.add(v)
    values.update(x.upper() for x in CVE.findall(text))
    return sorted(values)[:30]

def evidence_row(message):
    meta=message.metadata_ if isinstance(message.metadata_,dict) else {}
    noise=meta.get("noise") if isinstance(meta.get("noise"),dict) else {}
    if message.platform=="darkweb" or meta.get("redacted"): return None
    text=preprocess_text((message.raw_text or "")[:6000]).text
    if not text.strip(): return None
    when=(message.posted_at or message.collected_at).astimezone(timezone.utc)
    entities,mapping=extract(text)
    source=message.source[:160]
    if "://" in source:
        try: source=urlsplit(source).hostname or message.platform
        except ValueError: source=message.platform
    source=re.sub(r"\S+@\S+","[redacted]",source)
    summary=re.sub(r"https?://\S+|\S+@\S+|\b\d{9,}\b","[redacted]",text,flags=re.I)[:300]
    return dict(id=str(message.id),source=source,platform=message.platform,when=when.isoformat(),
                summary=summary,entities=entities,techniques=mapping,observables=observable_set(meta,text),
                references=reference_metadata(text),
                _urls=_values(meta.get("iocs"),"urls")[:30],_at=when,
                _fingerprint=hashlib.sha256(re.sub(r"\W+"," ",text.lower()).encode()).hexdigest(),
                _text=text[:1600],language=noise.get("language","unknown"))

def rank(rows, reputation, trust, now):
    postings=defaultdict(list)
    for row in rows:
        for obs in row["observables"]: postings[obs].append(row)
    for row in rows:
        links={}
        keys=set()
        for obs in row["observables"]:
            peers=postings[obs]
            if len(peers)>50: continue
            for other in peers:
                if other["_fingerprint"]==row["_fingerprint"] or abs((other["_at"]-row["_at"]).total_seconds())>30*86400: continue
                if other["source"].casefold()==row["source"].casefold(): continue
                keys.add(obs)
                links[other["id"]]=other
        distinct=len({i["source"].casefold() for i in links.values()})
        row["links"]=list(links)[:24]
        row["shared"]=sorted(keys)
        row["source_count"]=distinct
        reasons=[]
        for obs in [*row["observables"],*row["_urls"]]:
            match=reputation.get(obs)
            if match: reasons.extend(match)
        row["positive_signals"]=sorted(set(reasons))
        age=(now-row["_at"]).total_seconds()/86400
        row["points"]={
            "source":trust.get(row["source"],0),
            "recency": 0 if age<0 else 15 if age<=7 else 10 if age<=30 else 5 if age<=90 else 0,
            "sightings":min(15,5*distinct),
            "reputation":min(30,15*len(row["positive_signals"])),
            "correlation":10 if any(not x.startswith("CVE-") for x in keys) else 0,
            "behavior":min(15,len(row["techniques"])*5)}
        row["score"]=sum(row["points"].values())
    return sorted(rows,key=lambda r:(r["score"],len(r["entities"]),r["when"]),reverse=True)
