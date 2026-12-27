"use client";
import { useEffect, useState } from "react";
import "./channel-review.css";

type Report = {
  updated:number; status:string; configured:number; processed:number; capacity:number; watched:number;
  joined:number; qualified:number; scored:number; verified:number; unavailable:number; imported:number;
};
type Verdict = {
  number:number; context:boolean; label:string; passed:boolean; margin?:number;
};
export type ChannelAudit = {
  name:string; state:string; assessed_at:string; imported:number; reason:string;
  policy?:string; model?:string; posts:number; relevant:number; score:number; evaluated?:number;
  ai_relevant?:number; rule_relevant?:number; member_verified?:boolean; tracked?:boolean;
  first_joined_at?:string;joined_now?:boolean; membership?:string; qualified?:boolean; decisions?:Verdict[];
};

function readable(value:number) {
  return value.toLocaleString("en-US");
}

export function ReviewSnapshot() {
  const [data,setData]=useState<Report|null>(null);
  useEffect(()=>{
    const controller=new AbortController();
    const update=async()=>{
      try {
        const response=await fetch("/telegram-review.json",{cache:"no-store",signal:controller.signal});
        if(!response.ok) return;
        const item=await response.json() as Report;
        const fields=[item.updated,item.configured,item.processed,item.scored,item.qualified,item.joined,item.watched,item.capacity,item.unavailable];
        if(fields.every(n=>Number.isSafeInteger(n)&&n>=0)&&item.processed<=item.configured&&item.joined<=item.qualified) setData(item);
      } catch { /* A saved assessment still works without a local batch report. */ }
    };
    void update();
    const timer=setInterval(()=>{if(!document.hidden)void update()},15000);
    return()=>{controller.abort();clearInterval(timer)};
  },[]);
  if(!data) return null;
  return <section className="cr-snapshot" aria-label="Channel review totals">
    <div className="cr-head"><strong>Telegram review</strong><small>Snapshot · {new Date(data.updated*1000).toLocaleString()}</small></div>
    <div className="cr-stats">
      <div><small>Handles checked</small><strong>{readable(data.processed)} <em>/ {readable(data.configured)}</em></strong></div>
      <div><small>Posts scored</small><strong>{readable(data.scored)}</strong></div>
      <div><small>Qualified channels</small><strong>{readable(data.qualified)}</strong></div>
      <div><small>New memberships</small><strong>{readable(data.joined)}</strong></div>
      <div><small>Monitoring slots used</small><strong>{readable(data.watched)} <em>/ {readable(data.capacity)}</em></strong></div>
    </div>
    <p>Checks include accessible and unavailable handles. Only scored posts count as AI predictions. Telegram confirms each new membership.</p>
  </section>;
}

export function DecisionDetails({row,select}:{row:ChannelAudit;select:()=>void}) {
  if(!row.decisions?.length) return null;
  const needed=Math.max(3,Math.ceil(row.posts*.35));
  return <details className="cr-detail" onToggle={event=>{if(event.currentTarget.open)select()}}>
    <summary>Show AI decisions</summary>
    <p><strong>{row.relevant} of {row.posts}</strong> passed both checks. This sample needs {needed} matches and at least 5 scored posts.</p>
    <p>The model marks a post relevant at a score of 0.53 or higher. The CTI rule checks security context separately. Only a double match counts.</p>
    <div className="cr-scroll" tabIndex={0} role="region" aria-label="Post decisions">
      <table aria-label="Post decisions">
        <thead><tr><th>Post</th><th>Score</th><th>CTI rule</th><th>Both</th></tr></thead>
        <tbody>{row.decisions.map(v=><tr key={v.number}>
          <td>#{v.number}</td>
          <td data-positive={v.label==="relevant"}>{typeof v.margin==="number" ? (0.53+v.margin).toFixed(4) : v.label==="relevant"?"Relevant":v.label==="low_relevance"?"Low":"Unscored"}</td>
          <td>{v.context?"Match":"—"}</td>
          <td data-positive={v.passed}>{v.passed?"Pass":"—"}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <p>Newest first. Message text and author details are omitted. Scores are uncalibrated.</p>
  </details>;
}

export function ReviewCards({rows,online,pending,check,present,setPresent}:{
  rows:ChannelAudit[];online:boolean;pending:boolean;present:boolean;setPresent:(v:boolean)=>void;check:(name:string,join?:boolean)=>Promise<void>
}){
  const [filter,setFilter]=useState("All");
  const [search,setSearch]=useState("");
  const [page,setPage]=useState(0);

  const [selection,setSelection]=useState("");
  const options=["All","New joins","Verified members","Qualified","Not qualified","Needs review"];
  const candidates=rows.filter(r=>{
    if(!present&&!r.name.toLowerCase().includes(search.trim().toLowerCase().replace(/^@/,""))) return false;
    if(filter==="New joins")return r.joined_now||Boolean(r.first_joined_at&&r.member_verified);
    if(filter==="Verified members")return r.member_verified&&r.tracked;
    if(filter==="Qualified")return r.qualified;
    if(filter==="Not qualified")return !r.qualified&&r.state!=="Needs review";
    if(filter==="Needs review")return r.state==="Needs review";
    return true;
  });
  // Anchor the open card when a newer batch arrives.
  const found=candidates.findIndex(r=>r.name===selection);
  const last=Math.max(0,Math.ceil(candidates.length/6)-1);
  const current=found>=0?Math.floor(found/6):Math.min(last,page);
  const changePage=(n:number)=>{setSelection("");setPage(n)};
  return <>
    <div className="cr-toolbar">
      <label><input type="checkbox" checked={present} onChange={e=>{setPresent(e.target.checked);setSearch("");changePage(0)}}/> Presentation mode</label>
      <select aria-label="Assessment filter" value={filter} onChange={e=>{setFilter(e.target.value);changePage(0)}}>
        {options.map(name=><option key={name}>{name}</option>)}
      </select>
      {!present&&<input aria-label="Search assessed channels" placeholder="Search assessments" value={search} onChange={e=>{setSearch(e.target.value);changePage(0)}}/>}
      <span>{candidates.length} assessments</span>
    </div>
    <div className="rt-connection-grid cr-cards">{candidates.slice(current*6,current*6+6).map(r=>
      <article data-assessment="ai" className="rt-connection-card" key={r.name}>
        <div className="rt-connection-heading"><h3>{present?"Public broadcast":"@"+r.name}</h3>
          <span>{r.joined_now?"Joined":r.state==="Monitoring"&&!online?"Qualified":r.state==="Not retained"?"Not qualified":r.state}</span>
        </div>
        <dl>
          <div><dt>AI relevant / scored</dt><dd>{r.ai_relevant} / {r.evaluated}</dd></div>
          <div><dt>CTI rule matches</dt><dd>{r.rule_relevant} / {r.posts}</dd></div>
          <div><dt>Passed both checks</dt><dd>{r.relevant} / {r.posts}</dd></div>
          <div><dt>Membership at last check</dt><dd>{r.membership}</dd></div>
          {r.first_joined_at&&<div><dt>First confirmed join</dt><dd>{new Date(r.first_joined_at).toLocaleDateString()}</dd></div>}
          <div><dt>New posts imported</dt><dd>{r.imported}</dd></div>
        </dl>
        <p>{r.reason}</p><small>Checked {new Date(r.assessed_at).toLocaleString()}</small>
        <DecisionDetails row={r} select={()=>setSelection(r.name)}/>
        {!present&&<div className="si-tools">
          <button className="rt-btn" type="button" disabled={pending} onClick={()=>void check(r.name)}>Recheck</button>
          {r.qualified&&<button className="rt-btn" type="button" disabled={pending} onClick={()=>void check(r.name,true)}>{r.member_verified?"Refresh monitoring":"Join if qualified"}</button>}
        </div>}
      </article>)}</div>
    {last>0&&<div className="cr-toolbar cr-pages">
      <button className="rt-btn" disabled={!current} onClick={()=>changePage(current-1)}>Previous</button>
      <span>{current+1} / {last+1}</span>
      <button className="rt-btn" disabled={current>=last} onClick={()=>changePage(current+1)}>Next</button>
    </div>}
  </>;
}
