"""Read-only analysis cache and a separate, audited analyst command path."""
import asyncio
from collections import Counter
from datetime import datetime, timezone, timedelta
import hashlib
import ipaddress
from importlib.util import find_spec
import json
import logging
import os
import time
from typing import Literal
from urllib.parse import urlsplit
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
import yaml

from common.db import AsyncSessionFactory
from common.entities import augment, trained
from common.models import CollectedMessage, IocLookupHistory, SignalDecision, AptUser
from common.triage import evidence_row, rank
from common.sigma_rule_generator import build_sigma_rules, IOCBatch
from common.siem_pusher import SIEMConfig, push_sigma_rule

_lock=asyncio.Lock()
_cache=None
POLICY="cti-review-1"

def compute(messages, reputation, now, previous):
    try:
        trust=json.loads(os.getenv("CTI_SOURCE_TRUST_JSON") or "{}")
        if not isinstance(trust,dict): trust={}
        trust={k:v for k,v in trust.items() if type(v) is int and 0<=v<=15}
    except ValueError:
        trust={}
    base={}
    fresh=[]
    for m in messages:
        key=(m.id,m.source,m.platform,m.posted_at,m.collected_at,
             hashlib.sha256(((m.raw_text or "")+str(m.metadata_)).encode()).digest())
        if key in previous:
            base[key]=previous[key]
        else:
            r=evidence_row(m)
            if r:
                fresh.append(r)
                base[key]=r
    augment([r for r in fresh if r["platform"] != "telegram"])
    rows=[r.copy() for r in base.values()]
    rows=rank(rows,reputation,trust,now)
    for row in rows:
        for key in [k for k in row if k.startswith("_")]:
            del row[key]
    return {r["id"]:r for r in rows},base

async def update_snapshot():
    global _cache
    async with _lock:
        if _cache and time.monotonic()-_cache[0]<115: return _cache[1:3]
        now=datetime.now(timezone.utc)
        async with AsyncSessionFactory() as db:
            messages=(await db.scalars(select(CollectedMessage).where(
                CollectedMessage.platform!="darkweb", ~CollectedMessage.metadata_.has_key("cve_id")
            ).order_by(CollectedMessage.collected_at.desc(),CollectedMessage.id).limit(10000))).all()
            reputation={}
            lookups=(await db.scalars(select(IocLookupHistory).where(
                IocLookupHistory.created_at>=now-timedelta(days=7)
            ).order_by(IocLookupHistory.created_at.desc()).limit(20000))).all()
            for r in lookups:
                reputation.setdefault(r.observable,r.result.get("score_reasons",[]))
        rows,base=await asyncio.to_thread(compute,messages,reputation,now,_cache[3] if _cache else {})
        _cache=(time.monotonic(),rows,now.isoformat(),base)
        return _cache[1:3]

async def snapshot():
    if _cache and time.monotonic()-_cache[0]<300:
        return _cache[1:3]
    return await update_snapshot()

async def refresh_loop():
    while True:
        try:
            await update_snapshot()
        except Exception:
            logging.getLogger(__name__).exception("Evidence index refresh failed")
        await asyncio.sleep(120)

def deployment_ready():
    if find_spec("sigma") is None: return False
    if os.getenv("CTI_DEPLOY_ENABLED","false").lower()!="true": return False
    if not all(os.getenv(key,"true").lower()=="true" for key in
               ("REDTRACES_APT_AUTH_ENABLED","REDTRACES_AUTH_ENABLED")): return False
    try:
        c=SIEMConfig.from_env()
        a,b=urlsplit(c.url),urlsplit(c.rule_endpoint or c.url)
        return bool(c.verify_ssl and c.api_key and a.hostname and a.scheme==b.scheme=="https"
                    and a.netloc==b.netloc and not a.username)
    except ValueError:
        return False

def make_rule(row, value):
    if value not in row["observables"] or value.startswith("CVE-") or not ("." in value or ":" in value):
        raise HTTPException(422,"Choose a public IP or domain from this record")
    kind="ip" if ":" in value or value.replace(".","").isdigit() else "domain"
    rule=build_sigma_rules({kind:IOCBatch(values={value})})[0]
    rule.update(title="RedTraces review "+rule["id"][:12],
                description="Analyst review of a reported observable; a match is not proof of compromise.",
                falsepositives=["Shared infrastructure", "Authorized or benign traffic"])
    return yaml.safe_dump(rule,sort_keys=False)

def observations(row):
    """Share as reported cyber observables, never as confirmed malicious activity."""
    from stix2 import Bundle, IPv4Address, IPv6Address, DomainName, File, ObservedData, Note
    items=[]
    for v in row["observables"]:
        if v.startswith("CVE-"): continue
        if "." not in v and ":" not in v:
            items.append(File(hashes={{32:"MD5",40:"SHA-1",64:"SHA-256"}[len(v)]:v}))
        else:
            try:
                ip=ipaddress.ip_address(v)
            except ValueError:
                items.append(DomainName(value=v))
            else:
                items.append((IPv4Address if ip.version==4 else IPv6Address)(value=v))
    if not items: raise HTTPException(422,"No exportable observables")
    when=datetime.fromisoformat(row["when"])
    observed=ObservedData(first_observed=when,last_observed=when,number_observed=1,
                          object_refs=[o.id for o in items])
    note=Note(content=f"RedTraces {row['platform']} report {row['id']}. Mentions only; not verified malicious.",
              object_refs=[observed.id])
    return json.loads(Bundle(objects=[*items,observed,note]).serialize())

class Decision(BaseModel):
    previous:int=Field(ge=0)
    state:Literal["investigate","dismiss","escalate","propose","approve","reject","deploy","reopen","link","verify","dispute","block_request"]
    reason:str=Field(min_length=8,max_length=450)
    observable:str=Field(default="",max_length=200)
    linked_id:uuid.UUID|None=None

def validate_change(state, prior, actor, role):
    old=prior.state if prior else "open"
    choices={
        "open":{"investigate","dismiss","escalate","propose"},
        "investigate":{"dismiss","escalate","propose"},
        "escalate":{"dismiss","propose","investigate"},
        "propose":{"reject","approve"}, "approve":{"deploy","reject"},
        "dismiss":{"reopen"},"reject":{"reopen"},"reopen":{"investigate","dismiss","escalate","propose"},
        "failed":{"reopen"},"manual_required":{"reopen"}}
    for k in ("open","investigate","escalate","reopen"):
        choices[k].update({"link","block_request"})
    choices.update(link={"verify","dispute"},verify={"investigate","propose","escalate"},
                   dispute={"reopen"},block_request={"reject","reopen"})
    if state not in choices.get(old,set()): raise HTTPException(409,"Invalid state transition; refresh")
    if state in {"approve","reject","deploy","verify","dispute"} and role not in {"reviewer","admin"}:
        raise HTTPException(403,"Reviewer role required")
    if state in {"approve","verify"} and prior.actor_id==actor:
        raise HTTPException(403,"A different authenticated reviewer must approve this proposal")
    if state=="deploy" and (role!="admin" or not deployment_ready()):
        raise HTTPException(403,"Secure authenticated SIEM deployment is not configured")

def format_event(event):
    return dict(version=event.id,state=event.state,at=event.created_at.isoformat(),**event.details)

def register(app, current_user, audit):
    router=APIRouter(prefix="/api/intelligence/triage")
    @router.get("/{signal_id}/observations")
    async def stix(signal_id:uuid.UUID,user:AptUser=Depends(current_user)):
        if not find_spec("stix2"): raise HTTPException(503,"STIX support is not installed")
        rows,_=await snapshot()
        row=rows.get(str(signal_id))
        if not row: raise HTTPException(404,"Record not in active window")
        return await asyncio.to_thread(observations,row)
    @router.get("")
    async def queue(q:str=Query("",max_length=100),technique:str="",kind:str="",state:str="",
                    linked:bool=False,offset:int=Query(0,ge=0),user:AptUser=Depends(current_user)):
        rows,at=await snapshot()
        async with AsyncSessionFactory() as db:
            states={str(k):v for k,v in (await db.execute(select(SignalDecision.signal_id,SignalDecision.state)
                .distinct(SignalDecision.signal_id).order_by(SignalDecision.signal_id,SignalDecision.id.desc()))).all()}
        heat=Counter()
        kinds=Counter()
        count=Counter()
        shown=[]
        for r in rows.values():
            status=states.get(r["id"],"open")
            count[status]+=1
            if r["links"]: count["linked"]+=1
            for t in r["techniques"]:
                for tactic in t["tactics"]: heat[(tactic,t["id"],t["name"])]+=1
            kinds.update({e["kind"] for e in r["entities"]})
            if linked and not r["links"]: continue
            if state and status!=state: continue
            if technique and not any(t["id"]==technique for t in r["techniques"]): continue
            if kind and not any(e["kind"]==kind for e in r["entities"]): continue
            if q and q.casefold() not in " ".join([r["source"],r["summary"],r["platform"],*r["observables"],
                *(e["name"] for e in r["entities"])]).casefold(): continue
            shown.append(dict(id=r["id"],platform=r["platform"],when=r["when"],summary=r["summary"][:145],
                source=r["source"],score=r["score"],state=status,links=len(r["links"])))
        model=trained()
        return dict(as_of=at,total=len(rows),matched=len(shown),items=shown[offset:offset+15],
            counts=count,kinds=kinds,model=model["evaluation"] if model else None,deploy=deployment_ready(),
            heat=[dict(tactic=t,id=i,name=n,count=v) for (t,i,n),v in heat.most_common()])
    @router.get("/{signal_id}")
    async def detail(signal_id:uuid.UUID,user:AptUser=Depends(current_user)):
        rows,_=await snapshot()
        row=rows.get(str(signal_id))
        if not row: raise HTTPException(404,"Not in the active analysis window")
        async with AsyncSessionFactory() as db:
            events=(await db.scalars(select(SignalDecision).where(SignalDecision.signal_id==signal_id)
                .order_by(SignalDecision.id.desc()))).all()
        timeline=[dict(id=i,when=rows[i]["when"],source=rows[i]["source"],platform=rows[i]["platform"],
                      shared=sorted(set(row["observables"])&set(rows[i]["observables"])))
                  for i in row["links"]]
        return dict(**row,history=[format_event(e) for e in events],timeline=sorted(timeline,key=lambda e:e["when"]),
                    role=user.role,username=user.username,policy=POLICY)

    @router.post("/{signal_id}")
    async def decide(signal_id:uuid.UUID, payload:Decision, user:AptUser=Depends(current_user)):
        rows,_=await snapshot()
        row=rows.get(str(signal_id))
        if not row: raise HTTPException(404,"Not in active window")
        if len(payload.reason.strip())<8: raise HTTPException(422,"Add an explanatory review note")
        if payload.state=="link" and (not payload.linked_id or str(payload.linked_id) not in row["links"]):
            raise HTTPException(422,"Record is not linked by eligible evidence")
        async def save(db,state,details):
            ev=SignalDecision(signal_id=signal_id,actor_id=user.id,state=state,details=dict(**details,analyst=user.username))
            db.add(ev)
            await db.flush()
            await audit(db,"signal."+state,dict(signal_id=str(signal_id),version=ev.id,**ev.details),actor=user)
            await db.commit()
            return format_event(ev)
        async with AsyncSessionFactory() as db:
            if not await db.scalar(select(CollectedMessage.id).where(CollectedMessage.id==signal_id).with_for_update()):
                raise HTTPException(409,"Source record changed. Refresh the queue.")
            prev=await db.scalar(select(SignalDecision).where(SignalDecision.signal_id==signal_id)
                                 .order_by(SignalDecision.id.desc()).limit(1))
            if (prev.id if prev else 0)!=payload.previous: raise HTTPException(409,"Concurrent review; refresh the record")
            validate_change(payload.state,prev,user.id,user.role)
            info=dict(reason=payload.reason.strip(),score=row["score"],points=row["points"],policy=POLICY,
                      techniques=[t["id"] for t in row["techniques"]])
            if payload.state=="link":
                peer=rows[str(payload.linked_id)]
                info.update(linked_id=peer["id"],shared=sorted(set(peer["observables"])&set(row["observables"])))
            if payload.state in ("verify","dispute"):
                info.update(linked_id=prev.details["linked_id"],shared=prev.details["shared"])
            if payload.state=="block_request":
                make_rule(row,payload.observable)
                info.update(observable=payload.observable,execution="manual review only")
            if payload.state=="propose":
                rule=make_rule(row,payload.observable)
                info.update(rule=rule,sha256=hashlib.sha256(rule.encode()).hexdigest(),observable=payload.observable)
            if payload.state in ("approve","deploy"):
                info.update({k:prev.details[k] for k in ("rule","sha256","observable")})
                if hashlib.sha256(info["rule"].encode()).hexdigest()!=info["sha256"]:
                    raise HTTPException(409,"Rule no longer matches original proposal")
            if payload.state!="deploy":
                return await save(db,payload.state,info)
            # Commit before contacting the connector. Never retry automatically after an ambiguous failure.
            await save(db,"dispatching",info)
        try:
            result=await asyncio.to_thread(push_sigma_rule,info["rule"])
            outcome={"success":"sent","manual_required":"manual_required"}.get(result.status,"failed")
        except Exception:
            outcome="failed"
        async with AsyncSessionFactory() as db:
            return await save(db,outcome,info)
    app.include_router(router)
