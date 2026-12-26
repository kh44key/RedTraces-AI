"use client";
import { useEffect, useState } from "react";
import { apiRows } from "./live-data";
type Row = Record<string, unknown>;
export default function LiveQualification({base}:{base:string}) {
  const [rows,setRows]=useState<Row[]>([]);
  const [state,setState]=useState("Loading source assessments…");
  useEffect(()=>{
    const controller=new AbortController();
    const update=async()=>{
      try {
        const response=await fetch(base.replace(/\/$/,"")+"/source-assessments",{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(8000)])});
        if(!response.ok) throw Error();
        const data=apiRows(await response.json());
        if(!controller.signal.aborted){setRows(data);setState(data.length ? "" : "No source has been assessed yet.");}
      } catch {if(!controller.signal.aborted)setState("Source assessments are unavailable. Check the Telegram API connection.");}
    };
    void update(); const timer=setInterval(()=>{if(!document.hidden)void update();},30000);
    return()=>{controller.abort();clearInterval(timer);};
  },[base]);
  return <section className="rt-panel rt-live-qualification">
    <div className="rt-connection-intro"><div><span className="rt-eyebrow">CONTENT BEFORE MEMBERSHIP</span><h2>Sources with evidence.</h2><p>Each assessment samples up to 20 recent public posts. At least five text posts, three CTI-relevant posts and a 35% relevance ratio are required before automatic retention. Relevance is rule-based, not an AI confidence score.</p></div><img src="/images/evidence-prisms.jpg" alt="Conceptual evidence prisms" width="1200" height="600" loading="lazy" /></div>
    {state && <p role="status">{state}</p>}
    <div className="rt-connection-grid">{rows.map(r=><article className="rt-connection-card" key={String(r.name)}><div className="rt-connection-heading"><h3>@{String(r.name)}</h3><span>{String(r.state)}</span></div><dl><div><dt>Relevant posts / sampled</dt><dd>{String(r.relevant)} / {String(r.posts)}</dd></div><div><dt>Content relevance</dt><dd>{String(r.score)}%</dd></div><div><dt>New records on last import</dt><dd>{String(r.imported)}</dd></div></dl><p>{String(r.reason)}</p><details><summary>Inspect sampled evidence</summary>{apiRows(r.samples).map(s=><p key={String(s.message_id)}>{String(s.text)}<br/><a href={`https://t.me/${encodeURIComponent(String(r.name))}/${Number(s.message_id)}`} target="_blank" rel="noreferrer">View original post ↗</a></p>)}</details></article>)}</div>
    <p className="rt-notice">A relevant security-news channel is not necessarily an attacker channel. Telegram rate limits stop collection; unavailable or private content is not bypassed.</p>
  </section>;
}
