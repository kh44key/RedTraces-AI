"use client";
import {useEffect,useRef,useState} from "react";
import {AnimatePresence,motion} from "motion/react";
import {gsap} from "gsap";
import {ScrollTrigger} from "gsap/ScrollTrigger";
import Lenis from "lenis";
import s from "./source-snapshot.json";
import v13 from "./social-v13.json";
import v14 from "./social-v14.json";
import refresh14 from "./social-v14-refresh.json";
import {downloadFile,type Signal} from "./intelligence-data";
const n=(v:number)=>v.toLocaleString("en-US");
const pct=(v:number)=>(v*100).toFixed(2)+"%";
const rm=s.ransomware;
const stamp=s.checked.slice(0,10);
import {SocialMix,TopicSummary,useTelegramProgress} from "./social-insights";
export function useAtlasMotion(enabled:boolean,view:string){
 useEffect(()=>{
   if(!enabled||typeof window==="undefined")return;
   gsap.registerPlugin(ScrollTrigger);
   if(!matchMedia("(pointer:fine)").matches)return;
   const scroll=new Lenis({autoRaf:true,lerp:.17,allowNestedScroll:true,prevent:(node)=>!!node.closest("aside,dialog,textarea,[role=dialog],.rt-table-wrap,.ax-scroll")});
   scroll.on("scroll",ScrollTrigger.update);
   return ()=>scroll.destroy();
 },[enabled]);
 useEffect(()=>{
  if(!enabled)return;
  const ctx=gsap.context(()=>{
    if(document.querySelector(".ax-title"))gsap.from(".ax-title > span",{y:13,opacity:0,duration:.65,stagger:.09,ease:"power3.out"});
    const sphere=document.querySelector(".ax-globe");
    if(sphere)gsap.to(sphere,{yPercent:8,ease:"none",scrollTrigger:{trigger:sphere,start:"top top",end:"bottom top",scrub:.5}});
    document.querySelectorAll(".ax-block,.ax-link").forEach(el=>{
      gsap.from(el,{y:16,opacity:.2,duration:.5,ease:"power2.out",scrollTrigger:{trigger:el,start:"top 99%",once:true}});
    });
  });
  return ()=>ctx.revert();
 },[enabled,view]);
}
function Planet({active}:{active:boolean}){
 const ref=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  const node=ref.current;
  let closed=false,dispose:(()=>void)|undefined;
  if(node)void import("./atlas-globe").then(m=>{if(!closed)dispose=m.mount(node,active)});
  return ()=>{closed=true;dispose?.()};
 },[active]);
 return <div className="ax-planet" aria-hidden="true"><div className="ax-globe" ref={ref}/><span className="ax-map-tag">GLOBAL COVERAGE</span></div>;
}
type Go=(name:string)=>void;
export function AtlasHero({active,go}:{active:boolean;go:Go}){
 return <section className="ax-hero">
   <div className="ax-copy"><div className="ax-caption"><i/> THREAT INTELLIGENCE</div>
   <h2 className="ax-title"><span>Global threat</span><span>overview<span className="ax-period">.</span></span></h2>
   <p>Review public advisories, investigate signals and compare evidence across sources.</p>
   <div className="ax-cta"><motion.button whileTap={active?{scale:.97}:undefined} onClick={()=>go("signals")}>Explore signals <span>↗</span></motion.button>
   <button onClick={()=>go("library")}>Dataset library <span>→</span></button></div></div>
   <Planet active={active}/></section>
}
export function ProjectMenu({go,active}:{go:Go;active:boolean}){
 const [open,toggle]=useState(false);
 const host=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  const close=(e:PointerEvent)=>{if(!host.current?.contains(e.target as Node))toggle(false)};
  const esc=(e:KeyboardEvent)=>{if(e.key==="Escape")toggle(false)};
  window.addEventListener("pointerdown",close);window.addEventListener("keydown",esc);
  return ()=>{window.removeEventListener("pointerdown",close);window.removeEventListener("keydown",esc)};
 },[]);
 return <div ref={host} className="ax-work"><button className="ax-select" onClick={()=>toggle(!open)} aria-expanded={open}>
 <span className="ax-square">R</span><span>Research desk<small>Local workspace</small></span><span>⌄</span></button>
 <AnimatePresence>{open&&<motion.div className="ax-options" initial={{opacity:0,y:-7}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-5}} transition={{duration:active?.18:0}}>
 {["overview","library","benchmarks","connections"].map((id,i)=><button key={id} onClick={()=>{toggle(false);go(id)}}>{["Overview","Dataset library","Model evaluation","Connections"][i]} <span>↗</span></button>)}</motion.div>}</AnimatePresence></div>
}
export function Ribbon({view,signals,go}:{view:string;signals:Signal[];go:Go}){
 const tg=useTelegramProgress(view==="telegram"||view==="sources");
 const source=({twitter:"X",reddit:"Reddit",facebook:"Facebook",instagram:"Instagram",telegram:"Telegram",darkweb:"Dark web",forums:"Dark forums",autodiscovery:"Auto-discovery"} as Record<string,string>)[view];
 const subset=source?signals.filter(v=>v.platform===source):signals;
 const origin=new Set(subset.map(p=>p.source)).size;
 const linked=subset.filter(t=>t.indicators.length).length;
 const label=source?source+" archive":"Current selection";
 const context:Record<string,[string,string,string]>={
  telegram:[n(tg.telegram),"direct Telegram posts","library"],
  reddit:[n(s.social.by_platform.reddit),"direct submissions and comments","library"],
  twitter:[n(s.social.by_platform.x),"direct X posts · indexed results excluded","library"],
  instagram:[n(s.social.by_platform.instagram),"direct Instagram posts · indexed results excluded","library"],
  facebook:[n(s.social.by_platform.facebook),"direct Facebook posts · indexed results excluded","library"],
  sources:[n(s.social.posts_and_comments+tg.telegram-s.social.by_platform.telegram),"direct posts and comments on five platforms","library"],
  tracing:[n(s.telegram.monitored),"monitored channels","library"],
  falseflag:[n(rm.archive),"historical ransomware claims · attribution unverified","library"],
  darkweb:[n(rm.posts),"posts in the incident archive","library"],
  forums:[n(rm.archive),"historical ransomware claims","library"],
  noise:[n(subset.filter(row=>row.aiRelevance==="Low relevance").length),"low relevance decisions","decisions"],
  priority:[n(linked),"records with observable evidence","iocs"],
  decisions:[n(s.telegram.public),"configured public handles","qualification"],
  risk:[n(s.kev.ransom),"KEV records with ransomware use","library"],
  iocs:[n(s.unique),"distinct normalized indicators","library"],
  confidence:[n(s.kev.linked),"CVE matches in KEV","library"],
  autodiscovery:[n(subset.length),"public discovery records","signals"],
  qualification:[n(s.telegram.public),"unique public handles","library"],
 };
 const info=context[view]||[n(s.kev.rows),"known exploited vulnerabilities","library"];
 return <div className="ax-ribbon"><span>{label}<b>{n(subset.length)} records</b></span><span>Source labels<b>{n(origin)}</b></span><span>With indicators<b>{n(linked)}</b></span><button onClick={()=>go(info[2])}><small>Research snapshot · {stamp}</small><strong>{info[0]}</strong> {info[1]} ↗</button></div>
}
export function OverviewLinks({go}:{go:Go}){
 return <div className="ax-links">{[
   ["Dataset library",n(s.unique),"distinct indicators","library"],
   ["Ransomware",n(rm.latest),"posts in 24h at snapshot","library"],
   ["Model evaluation",pct(s.evaluation.results[0].accuracy),"frozen v6 · validation","benchmarks"]
 ].map(([title,num,unit,target])=><button className="ax-link" key={title} onClick={()=>go(target)}><span>{title} <b>↗</b></span><strong>{num}</strong><small>{unit}</small></button>)}</div>
}
export function Benchmarks(){
 const [group,choose]=useState("all");
 const retrieval=v14.results.filter(r=>r.name!=="Frozen v6").map(r=>({...r,name:"v14 · "+r.name})).sort((a,b)=>b.correct-a.correct||b.tp-a.tp);
 const refreshed=refresh14.results.filter(r=>r.name!=="Frozen v6").map(r=>({...r,name:"v14.1 · "+r.name})).sort((a,b)=>b.correct-a.correct||b.tp-a.tp);
 const all=[...s.evaluation.results,...v13.results,...retrieval,...refreshed].sort((a,b)=>b.correct-a.correct||b.tp-a.tp);
 const rows=group==="v14.1"?refreshed:group==="v14"?retrieval:group==="v13"?v13.results:all;
 return <section className="ax-block"><div className="ax-titlebar"><div><small>REUSED VALIDATION · {n(all.length)} COMPARISONS</small><h2>Social classification</h2></div>
 <button onClick={()=>downloadFile("validation.json",JSON.stringify({...s.evaluation,results:all,v13_vocabulary_only:v13.vocabulary_only,v14_screened:v14.screened,v14_policy:v14.policy,v14_refresh_screened:refresh14.screened,v14_refresh_policy:refresh14.policy},null,2))}>Export metrics ↓</button></div>
 <p>{n(s.evaluation.validation)} evaluation records · 100% coverage. Social v6 is the frozen reference. Social v12 tested {n(s.evaluation.approved)} approved examples alongside {n(s.evaluation.weak_cti.retained)} machine-labeled CTI summaries at reduced weight. Social v11 used separate phishing and spam classifiers.</p>
 <p>Social v13 uses {n(v13.supervised)} approved training examples. A separate model learns its vocabulary from an additional {n(v13.vocabulary_only)} masked texts. Synthetic examples supplied no threat labels. Only the 533 difficult decisions were eligible for a second pass.</p>
 <p>Social v14 looked for similar posts among {n(v14.screened.news_retained)} real Telegram records and {n(v14.screened.templates_retained)} synthetic examples after screening. It used existing model predictions for comparison. Only the original labeled validation data determined accuracy. No model weights changed.</p>
 <p>Social v14.1 compared binary and three-class models trained on {n(refresh14.policy.approved_train)} approved records. A text rule identified {n(refresh14.screened.training_subclass)} training negatives about promotions, jobs or finance for the third class. The updated retrieval index used {n(refresh14.screened.news_retained)} Telegram posts and {n(refresh14.screened.templates_retained)} synthetic examples. Their model scores supplied context only. The comparison keeps all 1,682 decisions outside the difficult segment fixed.</p>
 <div className="si-switch"><button type="button" aria-pressed={group==="all"} onClick={()=>choose("all")}>All comparisons ({all.length})</button><button type="button" aria-pressed={group==="v14.1"} onClick={()=>choose("v14.1")}>Social v14.1 ({refreshed.length})</button><button type="button" aria-pressed={group==="v14"} onClick={()=>choose("v14")}>Social v14 ({retrieval.length})</button><button type="button" aria-pressed={group==="v13"} onClick={()=>choose("v13")}>Social v13 ({v13.results.length})</button></div>
 <div className="ax-summary"><span>Highest accuracy<b>{pct(rows[0].accuracy)}</b></span><span>Correct decisions<b>{n(rows[0].correct)} / 2,215</b></span><span>Threat recall<b>{pct(rows[0].recall)}</b></span><span>Target<b>Above 90%</b></span></div>
 <p>{rows[0].tp<886?"The leading run falls short of the 886 true-positive minimum. ":""}{n(Math.max(0,1994-rows[0].correct))} more correct decisions needed for the accuracy target. The production classifier remains unchanged.</p>
 <div className="ax-scroll" tabIndex={0} aria-label="Validation comparisons"><table><thead><tr>{["Experiment","Accuracy","Recall","Precision","F1","FP","FN","Fixed","Broken","Net","Business FP","TP","Hard / 533","Hard TP"].map(x=><th key={x}>{x}</th>)}</tr></thead>
 <tbody>{rows.map(r=><tr key={r.name}><td>{r.name}</td><td>{pct(r.accuracy)}</td><td>{pct(r.recall)}</td><td>{pct(r.precision)}</td><td>{pct(r.f1)}</td><td>{r.fp}</td><td>{r.fn}</td><td>{r.fixed}</td><td>{r.broken}</td><td>{r.net}</td><td>{r.business_fp}</td><td>{r.tp}</td><td>{r.difficult}</td><td>{r.difficult_tp}</td></tr>)}</tbody></table></div>
 <p>All comparisons use the same 2,215 records. The original criterion was above 90% accuracy with at least 886 true positives. Field performance requires fresh evaluation.</p></section>
}
type Sheet=typeof s.sheets[number];
type Preview=[string,string,number];
function Workbook({sheet,close}:{sheet:Sheet;close:()=>void}){
 const [items,setItems]=useState<Preview[]>([]);
 const [failed,fail]=useState(false);
 const [needle,find]=useState("");
 const [page,turn]=useState(0);
 const [kev,only]=useState(false);
 const dialog=useRef<HTMLDialogElement>(null);
 useEffect(()=>{
   const modal=dialog.current!;
   modal.showModal();
   const controller=new AbortController();
   fetch("/inventory/"+sheet.sha256+".json",{signal:controller.signal})
   .then(r=>{if(!r.ok)throw new Error();return r.json()})
   .then(rows=>{if(!Array.isArray(rows)||rows.length!==sheet.rows)throw new Error();setItems(rows)})
   .catch(()=>{if(!controller.signal.aborted)fail(true)});
   return ()=>{controller.abort();modal.close()};
 },[sheet]);
 const term=needle.trim().toLowerCase();
 const found=items.map(([code,type,matched],i)=>({code,type,matched,i})).filter(row=>(!kev||row.matched)&&(row.code+" "+row.type).toLowerCase().includes(term));
 const end=Math.min((page+1)*40,found.length);
 return <dialog className="ax-dialog" ref={dialog} aria-labelledby="ax-file" onCancel={close}>
  <div className="ax-titlebar"><h2 id="ax-file">{sheet.file}</h2><button onClick={close}>Close ×</button></div>
  <p>Public CVE IDs are searchable. Other values use a consistent masked ID across workbooks. Repeated sightings are retained.</p>
  <div className="ax-seg"><input placeholder="Find an ID or type" aria-label="Find an ID or type" value={needle} onChange={e=>{find(e.target.value);turn(0)}}/>
   {sheet.kind==="CVE"&&<button aria-pressed={kev} onClick={()=>{only(!kev);turn(0)}}>CISA KEV only</button>}</div>
  {failed?<p role="alert">Preview unavailable. Regenerate the local workbook index.</p>:!items.length?<p role="status">Opening {n(sheet.rows)} rows…</p>:<>
  <div className="ax-pages"><span aria-live="polite">{found.length?n(40*page+1):0}–{n(end)} of {n(found.length)}</span>
  <button disabled={!page} onClick={()=>turn(page-1)}>← Previous</button><button disabled={end>=found.length} onClick={()=>turn(page+1)}>Next →</button></div>
  <div className="ax-scroll" key={page+"-"+term+"-"+kev}>
  <table><thead><tr><th>Entry</th><th>Reference</th><th>Type</th><th>In KEV</th></tr></thead>
  <tbody>{found.slice(page*40,end).map(row=><tr key={row.i}><td>{n(row.i+1)}</td><td>{row.code}</td><td>{row.type.toUpperCase()}</td><td>{row.matched?"Yes":row.type==="cve id"?"No":"—"}</td></tr>)}</tbody></table>
  {!found.length&&<p>No matching entries.</p>}</div></>}
 </dialog>
}
export function Library({query}:{query:string}){
 const [opened,open]=useState<Sheet|null>(null);
 const [kind,select]=useState("All");
 const [order,sort]=useState("Rows");
 const rows=s.sheets.filter(r=>(kind==="All"||r.kind===kind)&&r.file.toLowerCase().includes(query.trim().toLowerCase())).sort((a,b)=>order==="Rows"?b.rows-a.rows:a.file.localeCompare(b.file));
 const series=Object.entries(rm.history).slice(-18);
 const peak=Math.max(...series.map(([,v])=>v));
 const [hover,point]=useState(series.length-1);
 const [focus,setFocus]=useState("");
 return <>
 <SocialMix library/><TopicSummary/>
 <section className="ax-block"><div className="ax-titlebar"><h2>Telegram · Indicator archive</h2><strong>{n(s.unique)} distinct values</strong></div>
 <div className="ax-summary">{Object.entries(s.types).map(([key,v])=><span key={key}>{key.toUpperCase()} rows<b>{n(v)}</b></span>)}</div>
 <p>{n(s.records)} workbook observations include {n(s.uniqueCve)} distinct CVE references and {n(s.kev.linked)} matches in the known exploited vulnerability catalog. These observations are counted separately from social posts.</p>
 <div className="ax-seg">{["All","IOC","CVE"].map(k=><button key={k} aria-pressed={kind===k} onClick={()=>select(k)}>{k}</button>)}<button onClick={()=>sort(order==="Rows"?"Name":"Rows")}>Sort by {order==="Rows"?"name":"rows"} ⇅</button></div>
 <div className="ax-scroll"><table><thead><tr><th>Workbook · {rows.length} of {s.sheets.length}</th><th>Class</th><th>Rows</th><th>Distinct</th><th>Verify</th></tr></thead>
 <tbody>{rows.map(r=><tr key={r.file}><td><button className="ax-filename" onClick={()=>open(r)}>{r.file} ↗</button></td><td>{r.kind}</td><td>{n(r.rows)}</td><td>{n(r.unique)}</td><td><button onClick={()=>setFocus(focus===r.sha256?"":r.sha256)}>SHA-256</button></td></tr>)}</tbody></table></div>
 {opened&&<Workbook sheet={opened} close={()=>open(null)}/>}
 {focus&&<p className="ax-hash">{focus}</p>}{!rows.length&&<p>No matching workbooks. Change your search or file class.</p>}
 <p>Selected public broadcasts · {s.telegram.public} distinct handles · {s.telegram.monitored} monitored channels</p></section>
 <section className="ax-block"><div className="ax-titlebar"><h2>Ransomware claims</h2><strong>{series[hover][0]} · {n(series[hover][1])} claims</strong></div>
 <div className="ax-series">{series.map(([m,v],i)=><button key={m} aria-label={m+" "+v+" claims"} title={m+" · "+v} onFocus={()=>point(i)} onPointerEnter={()=>point(i)} onClick={()=>point(i)} aria-pressed={hover===i} style={{height:Math.max(3,100*v/peak)+"%"}}/>)}</div>
 <p>{series[0][0]} through {series.at(-1)?.[0]} · Latest 18 months present in the archive. Counts represent published claims, not verified incidents.</p></section>
 <section className="ax-block"><h2>Bluesky publisher archive</h2><p>{n(s.social.bluesky_separate.posts)} public posts across {s.social.bluesky_separate.publisher_count} publishers. The archive contains {n(s.social.bluesky_separate.distinct_cleaned_text)} distinct cleaned texts.</p></section></>
}
