"use client";
import { useEffect, useMemo, useState } from "react";
import type { Signal } from "./intelligence-data";
import { activity, candidateArtifacts, evidenceGroups, searchWatch } from "./evidence-tools";

type Input={rows:Signal[]; inspect:(r:Signal)=>void};
const fmt=(n:number)=>n.toLocaleString("en-US");
const date=(d:number)=>d?new Date(d).toLocaleString():"Unreported";
const key="redtraces-watch-terms-v1";

export function WatchDesk({rows,inspect}:Input) {
  const [terms,setTerms]=useState<string[]>([]);
  const [value,setValue]=useState("");
  const [chosen,setChosen]=useState("");
  const [notice,setNotice]=useState("");
  useEffect(()=>{try{
    const saved=JSON.parse(localStorage.getItem(key)||"[]");
    if(Array.isArray(saved))setTerms(saved.filter(t=>typeof t==="string"&&t.length<=100).slice(0,12));
  }catch{setNotice("Browser storage is unavailable. Changes will last for this session.");}},[]);
  const suggestions=useMemo(()=>["ransomware","phishing","malware","Microsoft","Linux","Chrome"]
    .filter(t=>searchWatch(rows,t).length>0).slice(0,4),[rows]);
  const options=[...new Set([...terms,...suggestions])];
  const current=options.includes(chosen)?chosen:options[0]||"";
  const matches=useMemo(()=>searchWatch(rows,current),[rows,current]);
  function save(next:string[]){
    setTerms(next);
    try{localStorage.setItem(key,JSON.stringify(next));setNotice("Watchlist saved in this browser.");}
    catch{setNotice("Browser storage is unavailable. Changes will last for this session.");}
  }
  return <section className="rt-panel ev-panel">
    <span className="rt-eyebrow">SOURCE MONITORING</span><h2>Watch the collected feed</h2>
    <p>Search the selected period for any of up to ten comma-separated terms. Saved watches refresh with the loaded feed. No subscription or external search is created.</p>
    <form className="ev-inline" onSubmit={e=>{e.preventDefault();const t=value.trim();
      if(!t.split(",").some(x=>x.trim().length>=2)||t.split(",").length>10){setNotice("Use up to ten terms with at least two characters.");return;}
      if(terms.length>=12&&!terms.includes(t)){setNotice("Remove a saved watch before adding another.");return;}
      save([...new Set([t,...terms])]);setChosen(t);setValue("");}}>
      <input aria-label="Watch terms" value={value} maxLength={100} onChange={e=>setValue(e.target.value)} required placeholder="Organization, product, domain or topic"/>
      <button className="rt-btn rt-primary">Save watch</button>
    </form>
    {notice&&<p role="status">{notice}</p>}
    <div className="ev-inline">{options.map(t=><button className="rt-btn" key={t} aria-pressed={t===current} onClick={()=>setChosen(t)}>{t} · {terms.includes(t)?"Saved":"Suggested"}</button>)}</div>
    <div className="ev-line"><div><h3>{current||"Select a watch"}</h3><p>{fmt(matches.length)} matching records · {fmt(new Set(matches.map(s=>s.source)).size)} sources</p></div>
      {terms.includes(current)&&<button className="rt-btn" onClick={()=>save(terms.filter(t=>t!==current))}>Remove saved watch</button>}</div>
    {matches.slice(0,10).map(s=><button className="ev-item" key={s.id} onClick={()=>inspect(s)}><span>{s.title||s.source}</span><small>{s.platform} · {s.date?.slice(0,10)}</small></button>)}
    {!matches.length&&<p>There are no matching headlines in this selection. Try another term or time range.</p>}
  </section>;
}

export function Corroboration({rows,inspect}:Input){
  const groups=useMemo(()=>evidenceGroups(rows),[rows]);
  const repeated=groups.filter(g=>g.sources.size>1);
  return <section className="rt-panel ev-panel"><span className="rt-eyebrow">EVIDENCE QUALITY</span>
    <h2>{fmt(repeated.length)} values reported by multiple sources</h2>
    <p>Ranked by platform diversity, source count and sightings. Reposts and shared infrastructure still need verification. Select a row to see an example.</p>
    {repeated.slice(0,7).map(g=><button className="ev-item" key={g.value} onClick={()=>inspect(g.example)}><span>{g.value}</span><small>{g.sources.size} sources · {g.platforms.size} platforms · {g.reports} records</small></button>)}
    {!repeated.length&&<p>{fmt(groups.length)} distinct values in the current selection. No cross-source matches.</p>}
  </section>;
}

export function ArtifactDesk({rows,inspect,useDraft,mode}:Input&{useDraft:(v:string,format:string)=>void;mode:string}){
  const items=useMemo(()=>candidateArtifacts(rows),[rows]);
  const ips=items.filter(i=>i.type==="ipv4");
  const pool=mode==="rules"&&ips.length?ips:items;
  const [offset,move]=useState(0);
  const start=offset<pool.length?offset:0;
  return <section className="rt-panel ev-panel"><span className="rt-eyebrow">{mode==="rules"?"DRAFT INPUTS":"EVIDENCE REVIEW"}</span>
    <h2>{fmt(pool.length)} {mode==="rules"&&ips.length?"observed IPv4 values":"observable candidates"}</h2>
    <p>Derived from collected records. Inspect the source before preparing a draft. A mention alone does not establish malicious activity. Changes here cannot approve, submit or activate a rule.</p>
    {pool.slice(start,start+6).map(c=><div key={c.value} className="ev-line"><div><b>{c.value}</b><p>{c.type.toUpperCase()} · {fmt(c.count)} record{c.count===1?"":"s"} · {c.example.platform}</p></div>
      <div className="ev-inline"><button className="rt-btn" onClick={()=>inspect(c.example)}>Evidence</button>
      <button className="rt-btn" onClick={()=>useDraft(c.value,c.type==="ipv4"?"Sigma":"YARA")}>Prepare {c.type==="ipv4"?"Sigma":"YARA"}</button></div></div>)}
    {pool.length>6&&<div className="ev-inline"><button className="rt-btn" disabled={!start} onClick={()=>move(start-6)}>Previous</button>
      <span>{start+1}–{Math.min(pool.length,start+6)} of {fmt(pool.length)}</span>
      <button className="rt-btn" disabled={start+6>=pool.length} onClick={()=>move(start+6)}>Next</button></div>}
    {!pool.length&&<p>{fmt(rows.length)} records checked in the selected range. No supported values found.</p>}
  </section>;
}

type ReviewState={total:number;deploy:boolean;counts:Record<string,number>;as_of:string};
export function ResponseReadiness({base,openQueue,attempts}:{base:string;openQueue:()=>void;attempts:number}){
  const [state,setState]=useState<ReviewState|null>(null);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let active=true;
    const controller=new AbortController();
    async function load(){
      try{
        const r=await fetch(base.replace(/\/$/,"")+"/api/intelligence/triage",{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(12000)])});
        if(!r.ok)throw Error();
        const data=await r.json();
        if(active){setState(data);setFailed(false);}
      }catch{if(active)setFailed(true);}
    }
    void load();const t=setInterval(()=>{if(!document.hidden)void load();},30000);
    return()=>{active=false;clearInterval(t);controller.abort();};
  },[base]);
  return <section className="rt-panel ev-panel"><span className="rt-eyebrow">READ-ONLY CHECK</span>
    <h2>{failed?"Connector check unavailable":!state?"Checking the response workflow…":state.deploy?"SIEM connector configured":"SIEM submission disabled"}</h2>
    {state&&<><p>Queue snapshot · {new Date(state.as_of).toLocaleString()} {failed?"· stale":""}</p><div className="ev-kpis">
      {[["Eligible records",state.total],["Proposals",state.counts.propose||0],["Approved",state.counts.approve||0],["Logged attempts",attempts]].map(([k,v])=><div key={k}><small>{k}</small><b>{fmt(Number(v))}</b></div>)}</div></>}
    <p>Submission requires a configured lab destination, an analyst proposal, a separate reviewer and an authorized administrator. No submission is made from this view.</p>
    <button className="rt-btn" onClick={openQueue}>Open investigation queue</button></section>;
}

export function FeedStatus({rows,label}:{rows:Signal[];label:string}){
  const a=activity(rows);
  return <section className="rt-panel ev-panel"><span className="rt-eyebrow">STORED FEED · {label}</span>
    <div className="ev-kpis"><div><small>Loaded records</small><b>{fmt(rows.length)}</b></div><div><small>Observed origins</small><b>{a.origins.size}</b></div>
    <div><small>Latest source date</small><strong>{date(a.published)}</strong></div><div><small>Latest recorded intake</small><strong>{date(a.collected)}</strong></div></div>
    <p>These dates reflect records in the selected range. Check Connections for the current session.</p>
  </section>;
}
