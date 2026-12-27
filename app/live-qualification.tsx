"use client";
import { useEffect, useState } from "react";
import { apiRows } from "./live-data";
type Assessment = {
  name:string;state:string;assessed_at:string;imported:number;reason:string;
  policy?:string;model?:string;posts:number;relevant:number;score:number;evaluated?:number;
  ai_relevant?:number;rule_relevant?:number;member_verified?:boolean;tracked?:boolean;
  joined_now?:boolean;membership?:string;qualified?:boolean;
};
export default function LiveQualification({base}:{base:string}) {
  const [rows,setRows]=useState<Assessment[]>([]);
  const [online,setOnline]=useState(false);
  const [handle,setHandle]=useState("");
  const [pending,setPending]=useState(false);
  const [feedback,setFeedback]=useState("");
  const [state,setState]=useState("Loading assessments…");
  const root=base.replace(/\/$/,"");
  useEffect(()=>{
    const controller=new AbortController();
    const update=async()=>{
      void fetch(root+"/accounts",{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(9000)])})
        .then(async response=>response.ok && apiRows(await response.json()).some(a=>a.status==="online" && a.active===true))
        .then(connected=>{if(!controller.signal.aborted)setOnline(connected)})
        .catch(()=>{if(!controller.signal.aborted)setOnline(false)});
      try {
        const response=await fetch(root+"/source-assessments",{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(12000)])});
        if(!response.ok) throw Error();
        const data=apiRows(await response.json()) as unknown as Assessment[];
        if(!controller.signal.aborted){setRows(data);setState(data.length ? "" : "No public channels assessed yet.");}
      } catch {if(!controller.signal.aborted)setState("Source assessments are unavailable.");}
    };
    void update();
    const timer=setInterval(()=>{if(!document.hidden)void update()},60000);
    return()=>{controller.abort();clearInterval(timer)};
  },[root]);
  const check=async(name:string,join=false)=>{
    if(pending||!/^@?[a-zA-Z0-9_]{5,32}$/.test(name.trim()))return;
    setPending(true);setFeedback("Checking recent posts and Telegram membership…");
    try{
      const r=await fetch(root+"/qualify-channel",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({handle:name.trim(),join_if_relevant:join}),signal:AbortSignal.timeout(170000)});
      if(!r.ok){
        const messages:Record<number,string>={403:"Choose a public handle from your configured list.",409:"The worker is busy or disconnected.",422:"Use an accessible public broadcast channel.",429:"Telegram has requested a pause."};
        setFeedback(messages[r.status]||"The assessment did not complete. Check the latest membership before retrying.");return;
      }
      const item=await r.json() as Assessment;
      setRows(prev=>[item,...prev.filter(v=>v.name.toLowerCase()!==item.name.toLowerCase())]);
      setHandle("");setState("");
      setFeedback(item.joined_now?"Telegram confirmed a new membership.":item.membership+" · "+item.reason);
    }catch{setFeedback("Unable to confirm the result. Refresh the assessment before retrying.")}
    finally{setPending(false)}
  };
  const modelRows=rows.filter(r=>r.policy==="public-cti-v1");
  const previous=rows.filter(r=>!r.policy);
  return <section className="rt-panel rt-live-qualification">
    <div className="rt-connection-intro"><div><span className="rt-eyebrow">LOCAL AI · TELEGRAM · {online?"Live session":"Saved checks"}</span>
      <h2>Channel relevance</h2><p>The model reviews up to 20 posts from an approved public channel. At least five English posts must be scored. At least three posts and 35% of the full sample must pass both AI and CTI rules.</p>
      <form className="si-tools" onSubmit={e=>{e.preventDefault();void check(handle)}}>
        <input aria-label="Approved public handle" placeholder="@channel" value={handle} disabled={pending} maxLength={33} onChange={e=>setHandle(e.target.value)}/>
        <button className="rt-btn" type="submit" disabled={pending||!/^@?[a-zA-Z0-9_]{5,32}$/.test(handle.trim())}>Assess channel</button>
      </form>
      <p role="status">{feedback||state||"Assessment alone leaves membership unchanged."}</p></div>
      <img src="/images/evidence-prisms.jpg" alt="" width="1200" height="600" loading="lazy" /></div>
    <div className="rt-connection-grid">{modelRows.map(r=><article data-assessment="ai" className="rt-connection-card" key={r.name}>
      <div className="rt-connection-heading"><h3>@{r.name}</h3><span>{r.state==="Monitoring"&&!online?"Qualified":r.state}</span></div>
      <dl>
        <div><dt>AI relevant / scored</dt><dd>{r.ai_relevant} / {r.evaluated}</dd></div>
        <div><dt>Passed both checks</dt><dd>{r.relevant} / {r.posts}</dd></div>
        <div><dt>Membership at last check</dt><dd>{r.membership}</dd></div>
        <div><dt>New posts imported</dt><dd>{r.imported}</dd></div>
      </dl>
      <p>{r.reason}</p><small>Checked {new Date(r.assessed_at).toLocaleString()}</small>
      <div className="si-tools">
        <button className="rt-btn" type="button" disabled={pending} onClick={()=>void check(r.name)}>Recheck</button>
        {r.qualified&&<button className="rt-btn" type="button" disabled={pending} onClick={()=>void check(r.name,true)}>{r.member_verified?"Refresh monitoring":"Join if qualified"}</button>}
      </div></article>)}</div>
    {previous.length>0&&<details><summary>Earlier rule-based checks ({previous.length})</summary>
      <div className="rt-connection-grid">{previous.map(r=><article className="rt-connection-card" key={r.name}>
        <h3>@{r.name}</h3><p>{r.relevant} of {r.posts} posts matched the rules.</p>
        <small>Membership unverified · {new Date(r.assessed_at).toLocaleString()}</small>
      </article>)}</div></details>}
  </section>;
}
