"use client";

import { useEffect, useState } from "react";
import "./investigations.css";

type SignalRow = {id:string; source:string; platform:string; when:string; summary:string;
  score:number; state:string; links:number};
type EventRow = {state:string; reason:string; analyst:string; version:number; at:string; rule?:string; sha256?:string;
  linked_id?:string; shared?:string[]; observable?:string};
type Detail = Omit<SignalRow,"links"> & {history:EventRow[]; observables:string[];
  points:Record<string,number>; language:string; positive_signals:string[]; role:string; username:string;
  entities:{kind:string;name:string;id:string;basis:string}[];
  techniques:{id:string;name:string;basis:string;evidence:string}[];
  timeline:{id:string;when:string;source:string;platform:string;shared:string[]}[]};
type Overview = {total:number; matched:number; items:SignalRow[]; kinds:Record<string,number>;
  as_of:string; counts:Record<string,number>; deploy:boolean; model:null|{test:{micro:{f1:number}}};
  heat:{tactic:string;id:string;name:string;count:number}[]};

const actions:Record<string,string[]> = {
  open:["investigate","dismiss","escalate","propose","link","block_request"],
  reopen:["investigate","dismiss","escalate","propose","link","block_request"],
  investigate:["escalate","propose","dismiss","link","block_request"],
  escalate:["investigate","propose","dismiss","link","block_request"], propose:["approve","reject"], approve:["reject","deploy"],
  dismiss:["reopen"], reject:["reopen"], failed:["reopen"], manual_required:["reopen"],
  link:["verify","dispute"], verify:["investigate","propose","escalate"], dispute:["reopen"],block_request:["reject","reopen"],
};
const labels:Record<string,string> = {link:"Propose link",verify:"Verify shared evidence",dispute:"Dispute link",
  block_request:"Request block review",investigate:"Investigate",dismiss:"Dismiss",escalate:"Escalate",
  propose:"Propose Sigma",approve:"Approve rule",reject:"Reject rule",deploy:"Submit to SIEM",reopen:"Reopen"};
const displayTime=(s:string)=>new Date(s).toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric"});
async function request<T>(url:string,init:RequestInit={}):Promise<T>{
  const res=await fetch(url,{credentials:"include",signal:AbortSignal.timeout(45000),...init});
  if (!res.ok) {
    const err=await res.json().catch(()=>null);
    throw new Error(typeof err?.detail==="string"?err.detail:"Unable to load analysis ("+res.status+").");
  }
  return res.json();
}

function RecordPanel({endpoint,id,open,refresh,deploy}:{endpoint:string;id:string;open:(id:string)=>void;refresh:()=>void;deploy:boolean}){
  const [row,setRow]=useState<Detail|null>(null),[note,setNote]=useState(""),[error,setError]=useState("");
  const [busy,setBusy]=useState(false),[value,setValue]=useState(""),[version,reload]=useState(0);
  const [peer,setPeer]=useState("");
  useEffect(()=>{
    let active=true;
    request<Detail>(endpoint+"/"+id).then(r=>{if(active)setRow(r)}).catch(e=>{if(active)setError(e.message)});
    return ()=>{active=false};
  },[endpoint,id,version]);
  if(!row)return <p role="status">{error||"Loading evidence…"}</p>;
  const last=row.history[0],state=last?.state||"open";
  const valid=row.observables.filter(v=>!v.startsWith("CVE-")&&/[.:]/.test(v));
  async function download(stix:boolean){
    setError("");
    try{
      const body=stix?await request(endpoint+"/"+id+"/observations"):row;
      const url=URL.createObjectURL(new Blob([JSON.stringify(body,null,2)],{type:"application/json"}));
      const anchor=document.createElement("a");
      anchor.href=url;anchor.download=(stix?"observations-":"review-")+id+".json";anchor.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError(String(e))}
  }
  async function decide(action:string){
    if (busy || (action==="deploy"&&!window.confirm("Submit this approved rule to the configured SIEM?")))return;
    setError("");setBusy(true);
    try{
      await request(endpoint+"/"+id,{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({state:action,reason:note.trim(),previous:last?.version||0,observable:value,linked_id:peer||null})});
      setNote("");setValue("");reload(v=>v+1);refresh();
    }catch(e){setError(String(e))}
    finally{setBusy(false)}
  }
  return <div className="iv-detail">
    <div className="iv-line"><b>{row.platform} · {row.source}</b><span>{displayTime(row.when)} · {row.language}</span></div>
    <p>{row.summary}</p>
    <small>Record {row.id}</small>
    <h3>Priority {row.score}/100 · {state}</h3>
    <div className="iv-tags">{Object.entries(row.points).map(([key,n])=><span key={key}>{key} +{n}</span>)}</div>
    <p>{row.positive_signals.join(" · ")||"No recent positive reputation evidence. This does not establish safety."}</p>
    <h3>Entity candidates</h3>
    <div className="iv-tags">{row.entities.map((e,i)=><span key={i}>{e.kind} · <b>{e.name}</b> · {e.id||e.basis}</span>)}
    {!row.entities.length&&"No supported entity match."}</div>
    <h3>ATT&CK evidence</h3>
    {row.techniques.map(t=><p key={t.id}><b>{t.id} · {t.name}</b> ({t.basis})<br/>“{t.evidence}”</p>)}
    {!row.techniques.length&&<p>No supported technique found.</p>}
    <h3>Shared evidence · 30-day window</h3>
    <div className="iv-tags">{row.observables.map(o=><span key={o}>{o}</span>)}</div>
    {row.timeline.length?<ol className="iv-graph">{row.timeline.map(x=><li key={x.id}>
      <button disabled={busy} onClick={()=>open(x.id)}>{displayTime(x.when)} · {x.source} → {x.shared.join(", ")}</button>
    </li>)}</ol>:<p>No qualifying cross-source links.</p>}
    <h3>Analyst decision</h3>
    <div className="iv-tags">
      <button onClick={()=>download(false)}>Export evidence report</button>
      <button disabled={!row.observables.some(o=>!o.startsWith("CVE-"))} onClick={()=>download(true)}>STIX 2.1 observations</button>
    </div>
    {row.timeline.length>0&&<select aria-label="Linked evidence" value={peer} onChange={e=>setPeer(e.target.value)}>
      <option value="">Select a shared-evidence link for review</option>
      {row.timeline.map(x=><option value={x.id} key={x.id}>{x.source} · {x.id.slice(0,8)}</option>)}</select>}
    {last?.rule&&<details><summary>Inspect Sigma · {last.sha256?.slice(0,12)}</summary><pre>{last.rule}</pre></details>}
    {valid.length>0&&<select aria-label="Observable for Sigma" value={value} onChange={e=>setValue(e.target.value)}>
      <option value="">Select an IP or domain to propose a rule</option>
      {valid.map(v=><option key={v}>{v}</option>)}</select>}
    <textarea aria-label="Decision reason" value={note} onChange={e=>setNote(e.target.value)} maxLength={450}
      placeholder="Explain your decision (8+ characters). Use redacted references only."/>
    <div className="iv-tags">{(actions[state]||[]).map(a=>
      <button key={a} className="rt-btn" disabled={busy||note.trim().length<8||(["propose","block_request"].includes(a)&&!value)||(a==="link"&&!peer)
        ||(["approve","verify"].includes(a)&&last?.analyst===row.username)||(["verify","dispute","approve","reject"].includes(a)&&row.role==="analyst")
        ||(a==="deploy"&&(!deploy||row.role!=="admin"))} onClick={()=>decide(a)}>{labels[a]}</button>)}</div>
    <p>Separate reviewer required for approval. {deploy?"Admin submission only.":"SIEM submission disabled."} No automatic blocks.</p>
    {error&&<p role="alert">{error} <button onClick={()=>reload(v=>v+1)}>Reload record</button></p>}
    {row.history.map(h=><p key={h.version}><b>{h.analyst} · {h.state}</b> · {new Date(h.at).toLocaleString()}<br/>{h.reason}
      {h.linked_id&&<><br/>Linked record: {h.linked_id} · {h.shared?.join(", ")}</>}
      {h.observable&&<><br/>{h.observable}</>}</p>)}
  </div>;
}

export default function Investigations({api,mode}:{api:string;mode:string}){
  const endpoint=api.replace(/\/$/,"")+"/api/intelligence/triage";
  const [data,setData]=useState<Overview|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(true);
  const [id,select]=useState(""),[q,search]=useState(""),[offset,page]=useState(0),[revision,refresh]=useState(0);
  useEffect(()=>{
    const timer=setInterval(()=>{if(!document.hidden)refresh(n=>n+1)},60000);
    return ()=>clearInterval(timer);
  },[]);
  const [technique,tech]=useState(""),[kind,entity]=useState(""),[state,status]=useState(""),[linked,link]=useState(mode==="correlation");
  const reset=()=>{page(0);select("")};
  useEffect(()=>{
    let active=true;
    setBusy(true);
    const params=new URLSearchParams({q,technique,kind,state,linked:String(linked),offset:String(offset)});
    const timer=setTimeout(()=>request<Overview>(endpoint+"?"+params)
      .then(r=>{if(active){setData(r);setError("")}})
      .catch(e=>{if(active)setError(e.message)})
      .finally(()=>{if(active)setBusy(false)}),240);
    return ()=>{clearTimeout(timer);active=false};
  },[endpoint,q,technique,kind,state,linked,offset,revision]);
  const heading=mode==="attack"?"ATT&CK heatmap":mode==="correlation"?"Shared evidence":mode==="risk"?"Priority breakdown":"Analyst queue";
  const max=Math.max(1,...(data?.heat||[]).map(t=>t.count));
  return <section className="iv">
    <div className="iv-line"><h2>{heading}</h2><button className="rt-btn" onClick={()=>refresh(v=>v+1)}>Refresh queue</button></div>
    {error&&<p role="alert">Cannot refresh analysis: {error}</p>}
    {!data&&!error&&<p role="status">Building the evidence index…</p>}
    {data&&<>
      <p>PostgreSQL · latest 10,000 eligible records · excludes CVE catalog entries and redacted claims · snapshot {new Date(data.as_of).toLocaleString()}</p>
      <div className="iv-metrics">{[["Analyzed",data.total],["Unreviewed",data.counts.open||0],["Cross-source links¹",data.counts.linked||0],
        ["Escalations",data.counts.escalate||0]].map(([k,v])=><div key={k}><small>{k}</small><b>{v.toLocaleString()}</b></div>)}</div>
      <p>¹ Records sharing an observable with another source, not verified campaigns. Score = review priority, not probability.</p>
      <div className="iv-tags" role="status">
        {["escalate","propose","block_request","link","failed"].filter(k=>data.counts[k]>0).map(k=>
          <button key={k} onClick={()=>{status(k);search("");tech("");entity("");link(false);reset()}}>
            {data.counts[k]} · {({escalate:"Escalated",propose:"Rule review",block_request:"Block review",link:"Link review",failed:"Delivery error"} as Record<string,string>)[k]}
          </button>)}
      </div>
      {mode==="attack"&&<>
        <h3>Enterprise v20.0 · candidate mentions by tactic</h3>
        <p>Select a tile to filter the queue. Counts represent records with explicit IDs or matching phrases, not confirmed attacks.</p>
        <div className="iv-heat">{data.heat.map(t=>
          <button key={t.tactic+t.id} aria-pressed={technique===t.id} style={{background:"rgba(211, 38, 70,"+(.11+.56*Math.sqrt(t.count/max))+")"}}
            onClick={()=>{tech(technique===t.id?"":t.id);reset()}}>
            <small>{t.tactic.replaceAll("-"," ")}</small><b>{t.id} · {t.count}</b>{t.name}
          </button>)}</div>
      </>}
      <details><summary>Scoring and model limits</summary>
        <p>Source rating 0–15 (unrated = 0), recency 0–15, distinct other sources 0–15, positive reputation reports in the past week 0–30,
          non-CVE correlation 0–10, candidate behavior 0–15. Identical reposts and very common indicators do not count as independent support.
          Current links show at most 24 records. A shared host is not proof of common ownership.</p>
        <p>{data.model?"English entity model: "+(data.model.test.micro.f1*100).toFixed(2)+"% exact span micro-F1 on AnnoCTR reports.":"Entity model unavailable."}
          {" "}Catalog names are separate from model predictions. Analyst validation is required.</p>
      </details>
      <div className="iv-controls">
        <input aria-label="Find evidence" placeholder="Source, excerpt, entity or IOC" value={q} onChange={e=>{search(e.target.value);reset()}}/>
        <select aria-label="Entity type" value={kind} onChange={e=>{entity(e.target.value);reset()}}>
          <option value="">All entities</option>{Object.entries(data.kinds).map(([k,v])=><option value={k} key={k}>{k} · {v}</option>)}</select>
        <select aria-label="Review state" value={state} onChange={e=>{status(e.target.value);reset()}}>
          <option value="">All states</option>{Object.keys(data.counts).filter(k=>k!=="linked").map(k=><option key={k}>{k}</option>)}</select>
        <label><input type="checkbox" checked={linked} onChange={e=>{link(e.target.checked);reset()}}/> Linked only</label>
        {technique&&<button onClick={()=>{tech("");reset()}}>{technique} ×</button>}
      </div>
      <div className="iv-line"><small>{busy?"Updating…":data.matched+" matches · sorted by priority"}</small>
        <div><button disabled={offset===0||busy} onClick={()=>{page(offset-15);select("")}}>← Previous</button>
        <button disabled={offset+15>=data.matched||busy} onClick={()=>{page(offset+15);select("")}}>Next →</button></div></div>
      <div className="iv-work">
        <div className="iv-list">{data.items.map(r=><button key={r.id} aria-pressed={id===r.id} onClick={()=>select(r.id)}>
          <b>{r.score}</b><span><small>{r.platform} · {r.state} · {r.links} links</small>{r.summary||r.source}</span>
        </button>)}{!data.items.length&&<p>No matching records.</p>}</div>
        {id?<RecordPanel key={id} id={id} endpoint={endpoint} deploy={data.deploy} open={select} refresh={()=>refresh(v=>v+1)}/>:
          <div className="iv-detail"><h3>Select evidence to investigate</h3><p>Inspect techniques, entities, and source timelines. Decisions are recorded in PostgreSQL.</p></div>}
      </div>
    </>}
  </section>;
}
