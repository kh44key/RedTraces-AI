"use client";
import {useEffect, useState} from "react";
import snapshot from "./source-snapshot.json";
import inventory from "./collection-counts.json";
import {downloadFile} from "./intelligence-data";
import "./social-insights.css";

const n=(v:number)=>v.toLocaleString("en-US");
const social=snapshot.social;
const archive=inventory.archive;
const direct=social.by_platform;
export function useTelegramProgress(enabled=true){
 const [progress,setProgress]=useState(social.telegram_history);
 useEffect(()=>{
   if(!enabled||!["localhost","127.0.0.1","[::1]"].includes(location.hostname))return;
   const ctrl=new AbortController();
   const update=async()=>{
     if(document.hidden)return;
     try{
       const res=await fetch("/telegram-progress.json",{cache:"no-store",signal:ctrl.signal});
       if(!res.ok)return;
       const item=await res.json();
       const keys=["telegram","database","history","extra","overlap","goal","available","handles","metadata_only"];
       if(keys.some(k=>!Number.isSafeInteger(item[k])||item[k]<0)||item.goal!==50000||
           item.telegram!==item.database+item.extra||item.history!==item.extra+item.overlap)return;
       setProgress(prev=>Date.parse(item.checked)>Date.parse(prev.checked)?item:prev);
     }catch{/* The packaged dashboard keeps the last verified snapshot. */}
   };
   void update();
   const timer=window.setInterval(update,60000);
   document.addEventListener("visibilitychange",update);
   return ()=>{ctrl.abort();window.clearInterval(timer);document.removeEventListener("visibilitychange",update)};
 },[enabled]);
 return progress;
}
const feeds=[
  {title:"Research archive",unit:"distinct texts",counts:archive.by_platform,
   note:"Phishing research, spam and non-spam messages, and cyberattack news. Exact normalized text repeats are counted once across all three datasets."},
  {title:"Direct collection",unit:"posts and comments",counts:{Telegram:direct.telegram,Reddit:direct.reddit,X:direct.x,Facebook:direct.facebook,Instagram:direct.instagram},
   note:"Unique platform post IDs across the five primary channels. This count excludes search results and research datasets."},
  {title:"Publisher feeds",unit:"posts",counts:{Bluesky:social.bluesky_separate.posts},
   note:"Public security news from "+n(social.bluesky_separate.publisher_count)+" publishers. This archive has "+n(social.bluesky_separate.distinct_cleaned_text)+" distinct cleaned texts."},
];
const palette:Record<string,string>={Telegram:"#fd7285",Reddit:"#ffb57d",X:"#b5a1ff",Instagram:"#71d0c5",Facebook:"#90b8f0",Bluesky:"#81c4ff"};

export function SocialMix({library=false}:{library?:boolean}){
 const [index,select]=useState(0);
 const progress=useTelegramProgress();
 const current={
   posts_and_comments:social.posts_and_comments+progress.telegram-direct.telegram};
 const feed=index===1?{...feeds[index],counts:{...feeds[1].counts,Telegram:progress.telegram}}:feeds[index];
 const pairs=Object.entries(feed.counts) as [string,number][];
 const total=pairs.reduce((s,[,v])=>s+v,0);
 let cursor=0;
 const stops=pairs.map(([key,v])=>{
   const from=cursor;
   cursor+=100*v/Math.max(total,1);
   return palette[key]+" "+from+"% "+cursor+"%";
 });
 return <section className="ax-block si-mix">
  <div className="ax-titlebar"><div><small>SOCIAL INTELLIGENCE · {inventory.checked.slice(0,10)}</small><h2>Platform distribution</h2></div>
    {library&&<button onClick={()=>downloadFile("collection.json",JSON.stringify({...snapshot,inventory,latestTelegram:progress},null,2))}>Export inventory ↓</button>}</div>
  <div className="si-switch">{feeds.map((item,i)=><button key={item.title} aria-pressed={i===index} onClick={()=>select(i)}>{item.title}</button>)}</div>
  <div className="si-content">
    <div className="si-orbit" aria-hidden="true" style={{background:total?"conic-gradient("+stops.join(",")+")":"#353038"}}><div><b>{n(total)}</b><span>{feed.unit}</span></div></div>
    <div className="si-breakdown" aria-live="polite">
    <span className="rt-sr">{n(total)} {feed.unit}</span>
    {pairs.map(([name,v])=><div key={name} className="si-split"><i style={{background:palette[name]}}/>{name}<b>{n(v)}</b><span>{(100*v/Math.max(1,total)).toFixed(2)}%</span></div>)}
    <p>{feed.note}</p></div>
  </div>
  {library&&<><div className="ax-scroll"><table><thead><tr><th>Collection</th><th>Unit</th><th>Count</th></tr></thead>
  <tbody><tr><td>Research archive</td><td>Original rows</td><td>{n(archive.rows)}</td></tr>
  <tr><td>Research archive</td><td>Distinct texts</td><td>{n(archive.unique)}</td></tr>
  <tr><td>Direct social</td><td>Posts and comments</td><td>{n(current.posts_and_comments)}</td></tr>
  <tr><td>Bluesky</td><td>Publisher posts</td><td>{n(social.bluesky_separate.posts)}</td></tr>
  <tr><td>Telegram previews</td><td>Additional metadata records</td><td>{n(progress.metadata_only)}</td></tr>
  </tbody></table></div>
  <p>Counts use different units. Each group is reported separately.</p></>}
 </section>;
}

export function SecurityTopics(){
 const stats=useTelegramProgress() as typeof social.telegram_history & {keywords?:Record<string,number>,keyword_rows?:number};
 const [filter,change]=useState("");
 const [expanded,toggle]=useState(false);
 const keywords=Object.entries(stats.keywords||{}).filter(([k])=>k.toLowerCase().includes(filter.trim().toLowerCase())).sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
 if(!stats.keywords)return null;
 return <section className="ax-block si-topics">
   <div className="ax-titlebar"><div><small>TELEGRAM · {n(stats.keyword_rows||0)} POSTS CHECKED</small>
   <h2>Security keywords</h2></div>
   <input type="search" value={filter} aria-label="Find a security keyword" placeholder="Find a keyword" onChange={e=>change(e.target.value)}/></div>
   <p>Each post counts once per matching term. A mention alone does not confirm an incident.</p>
   <div className="si-tags">{keywords.slice(0,expanded||filter?undefined:12).map(([key,count])=><span key={key}>{key}<b>{n(count)}</b></span>)}</div>
   {!keywords.length&&<p>No matching keyword.</p>}
   {!filter&&keywords.length>12&&<button type="button" aria-expanded={expanded} onClick={()=>toggle(!expanded)}>{expanded?"Show fewer":"Show all "+keywords.length+" keywords"}</button>}
 </section>
}

export function LocalAnalyzer(){
 const [text,edit]=useState("");
 const [result,setResult]=useState("");
 const [busy,setBusy]=useState(false);
 const [test,setTest]=useState<{accuracy:number;rows:number}|null>(null);
 const endpoint="http://127.0.0.1:8200/api/ai/";
 useEffect(()=>{
   const ctrl=new AbortController();
   fetch(endpoint+"status",{signal:AbortSignal.any([ctrl.signal,AbortSignal.timeout(7000)])})
    .then(r=>r.ok?r.json():null).then(r=>{
      const info=r?.v4;
      if(info?.available && Number.isFinite(info.test_accuracy) && info.test_rows>0)
        setTest({accuracy:info.test_accuracy,rows:info.test_rows});
    }).catch(()=>{});
   return ()=>ctrl.abort();
 },[]);
 const run=async()=>{
   if(!text.trim()||busy)return;
   setBusy(true);setResult("");
   try{
    const r=await fetch(endpoint+"classify",{method:"POST",headers:{"Content-Type":"application/json"},
       body:JSON.stringify({profile:"v4",language:"en",text:text.trim()}),signal:AbortSignal.timeout(20000)});
    if(!r.ok)throw new Error();
    const data=await r.json();
    if(typeof data.model!=="string"||!data.model.includes("v4"))throw new Error();
    const label=({relevant:"CTI relevant",low_relevance:"Low relevance",irrelevant:"Low relevance",not_relevant:"Low relevance",manual_review:"Analyst review",not_evaluated:"Enter a longer English post"} as Record<string,string>)[data.label];
    if(!label)throw new Error();
    setResult(label+" · "+data.model);
   }catch{setResult("No prediction returned. Try again.")}finally{setBusy(false)}
 };
 return <section id="local-analyzer" className="ax-block si-ai">
   <div className="ax-titlebar"><div><small>ON-DEVICE AI · ENGLISH</small><h2>Threat relevance</h2></div>
   {test&&<span className="si-metric">Social v4 · {(test.accuracy*100).toFixed(2)}% test accuracy<br/>{n(test.rows)} test records</span>}</div>
   <p>Check a public post with the local SecureBERT ensemble. This estimates cybersecurity relevance. An analyst verifies the claim.</p>
   <textarea aria-label="Public post to classify" maxLength={4000} disabled={busy} value={text} onChange={e=>{edit(e.target.value);setResult("")}} placeholder="Paste an English public post…"/>
   <div className="si-tools"><button onClick={run} disabled={!text.trim()||busy}>{busy?"Analyzing…":"Analyze post ↗"}</button>
    <button disabled={busy} onClick={()=>{edit("A security advisory reports a ransomware incident and recommends installing a patch.");setResult("")}}>Try example</button>
    <button disabled={busy||!text} onClick={()=>{edit("");setResult("")}}>Clear</button></div>
   <output aria-live="polite">{result}</output>
 </section>;
}

export function TopicSummary(){
 return <section className="ax-block"><div className="ax-titlebar"><div><small>TELEGRAM · PUBLIC PREVIEWS</small><h2>Security topics</h2></div>
   <strong>{n(inventory.public.extra)} metadata records</strong></div>
   <p>{n(inventory.public.matched)} public posts matched topic rules. {n(inventory.public.overlap)} already appear in direct collection. Each remaining post contributes to one topic.</p>
   <div className="ax-summary">{Object.entries(inventory.public.topics).sort((a,b)=>b[1]-a[1]).map(([k,v])=><span key={k}>{k}<b>{n(v)}</b></span>)}</div>
 </section>;
}
