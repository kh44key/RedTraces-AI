"use client";
import {useEffect, useMemo, useState} from "react";
import type {Signal} from "./intelligence-data";
import {reasons, type Finding} from "./review-policy";
import type {ChannelAudit} from "./channel-review";
import "./review-lab.css";

const num=(n:number)=>n.toLocaleString("en-US");
const grade=(n:number)=>n>=50?"high":n>=25?"mid":"low";
function useLocal<T>(file:string, poll=false) {
  const [data,setData]=useState<T|null>(null);
  useEffect(()=>{
    const ctrl=new AbortController();
    const load=async()=>{
      try {
        const r=await fetch("/"+file,{cache:"no-store",signal:ctrl.signal});
        if(r.ok)setData(await r.json());
      } catch { /* Optional local evidence, independent of live API responses. */ }
    };
    void load();
    const timer=poll?setInterval(()=>{if(!document.hidden)void load()},20000):undefined;
    return ()=>{clearInterval(timer);ctrl.abort()};
  },[file,poll]);
  return data;
}

function Pager({total,page,onPage,size=8}:{total:number;page:number;onPage:(n:number)=>void;size?:number}) {
  if(total<=size)return null;
  return <div className="rx-pages">
    <span>{num(page*size+1)}–{num(Math.min(total,(page+1)*size))} of {num(total)}</span>
    <button type="button" disabled={page===0} onClick={()=>onPage(page-1)}>Previous</button>
    <button type="button" disabled={(page+1)*size>=total} onClick={()=>onPage(page+1)}>Next</button>
  </div>;
}

export function Explanation({row}:{row?:Finding}){
  if(!row)return null;
  return <div className="rx-reasons">
    <b data-level={grade(row.score)}>Review priority {row.score}/100</b>
    {row.reasons.map(([key,n])=><span key={key}>{key} {n>0?"+":""}{n}</span>)}
    {!row.reasons.length&&<span>No positive factors recorded</span>}
    <small>{row.why} · {row.signal.collectionKind}</small>
  </div>;
}

export function EvidenceQueue({rows,inspect,mode}:{rows:Finding[];inspect:(item:Signal)=>void;mode:"noise"|"priority"|"source"}){
  const noise=mode==="noise";
  const [filter,choose]=useState("All");
  const [page,change]=useState(0);
  const [platform,setPlatform]=useState("");
  const platforms=[...new Set(rows.map(r=>r.signal.platform))].sort();
  const activePlatform=platforms.includes(platform)?platform:"";
  const source=activePlatform?rows.filter(r=>r.signal.platform===activePlatform):rows;
  const group=(r:Finding)=>noise?r.outcome:r.score>=50?"High · 50+":r.score>=25?"Medium · 25–49":"Low · 0–24";
  const choices=noise?[...reasons]:["High · 50+","Medium · 25–49","Low · 0–24"];
  const buckets=new Map<string,Finding[]>();
  for(const row of source){
    const label=group(row);
    if(!buckets.has(label))buckets.set(label,[]);
    buckets.get(label)!.push(row);
  }
  const shown=buckets.get(filter)??source;
  const current=Math.min(page,Math.max(0,Math.ceil(shown.length/8)-1));
  return <section className="rx-panel" aria-label={noise?"Noise decisions":"Signal priority"}>
    <div className="rx-head">
      <div><small>{noise?"CONTENT REVIEW":"SIGNAL TRIAGE"} · {num(source.length)} RECORDS</small>
      <h2>{noise?"Noise decisions":"Review priority"}</h2></div>
      {platforms.length>1&&<select aria-label="Review platform" value={activePlatform} onChange={e=>{setPlatform(e.target.value);choose("All");change(0)}}>
        <option value="">All sources</option>{platforms.map(p=><option key={p}>{p}</option>)}</select>}
    </div>
    <p>{noise?"Newest copy retained for identical normalized text of 32+ characters. Low relevance uses saved Social v4 labels. The other flags use text rules. No records are deleted.":"Select a post for its score breakdown. Points rank attention within the current feed. They do not estimate the probability of an attack."}</p>
    <div className="rx-filter">{["All",...choices].map(k=>{
      const count=k==="All"?source.length:buckets.get(k)?.length;
      return count?<button key={k} aria-pressed={k===(buckets.has(filter)?filter:"All")} onClick={()=>{choose(k);change(0)}}>{k}<b>{num(count)}</b></button>:null;
    })}</div>
    {mode==="source"&&<p>{source.filter(r=>r.indexed).length} indexed leads · {source.filter(r=>r.signal.aiScore!=null).length} scored locally · {source.filter(r=>r.signal.aiRelevance==="CTI relevant").length} above the CTI threshold</p>}
    {!noise&&<details className="rx-details"><summary>How the 100 points work</summary>
      <p>Incident terms +25, saved AI match +20, collector severity up to +20, observables +5 each up to +15, ATT&CK candidates +5 each up to +10, last 7 days +10 or last 30 days +5. A repeat costs 20 points. A low relevance or promotion flag costs 10. Scores stop at zero. The case queue uses separate reputation and corroboration evidence.</p>
    </details>}
    {shown.slice(current*8,current*8+8).map(row=><button className="rx-row" key={row.signal.id} onClick={()=>inspect(row.signal)}>
      <b data-level={grade(row.score)}>{row.score}<small>/100</small></b>
      <span><small>{row.signal.platform} · {row.signal.collectionKind}{row.signal.aiScore!=null?" · AI "+row.signal.aiScore.toFixed(4):""}</small>
        <strong>{row.signal.title||row.signal.topic}</strong>
        <em>{noise?row.why:row.reasons.map(([k,v])=>k+" "+(v>0?"+":"")+v).join(" · ")||"No positive factors recorded"}</em>
      </span><span className="rx-badge">{row.outcome} ↗</span>
    </button>)}
    {!shown.length&&<p>Clear the text or date filter to review the full feed.</p>}
    <Pager total={shown.length} page={current} onPage={change}/>
  </section>;
}

type Stats=Partial<Record<"relevant"|"low_relevance"|"unscored"|"pending",number>>;
type Audit={updated:number;total:number;counts:Stats;topics:Record<string,Stats>};
export function SavedNews(){
  const data=useLocal<Audit>("news-audit.json",true);
  if(!data?.counts||!data.topics)return null;
  const c=data.counts;
  return <section className="rx-panel" aria-label="Saved news scoring">
    <div className="rx-head"><div><small>LOCAL INFERENCE · TELEGRAM NEWS</small><h2>Saved post analysis</h2></div>
      <span>{num(data.total)} posts</span></div>
    <p>Separate snapshot of redacted Telegram history. Some posts overlap the live feed. English eligibility and model relevance are checked separately.</p>
    <div className="rx-grid">{[["CTI relevant",c.relevant],["Low relevance",c.low_relevance],["Language or length",c.unscored],["In queue",c.pending]].map(([k,n])=>
      <div key={k}><small>{k}</small><b>{num(Number(n||0))}</b></div>)}</div>
    <div className="rx-scroll"><table><thead><tr><th>Topic</th><th>Relevant</th><th>Low</th><th>Unscored</th><th>Queued</th></tr></thead>
    <tbody>{Object.entries(data.topics).sort((a,b)=>(b[1].relevant||0)-(a[1].relevant||0)).map(([topic,t])=>
      <tr key={topic}><td>{topic}</td>{[t.relevant,t.low_relevance,t.unscored,t.pending].map((v,i)=><td key={i}>{num(v||0)}</td>)}</tr>)}</tbody></table></div>
    <p>Last inference snapshot · {new Date(data.updated*1000).toLocaleString()}</p>
  </section>;
}

type Pairs={template_scores?:{label:string;score:number}[];version:number;templates:string[];rows:[number,number,number][]};
export function ImportedPairs(){
  const data=useLocal<Pairs>("synthetic-pairs.json");
  const [platform,select]=useState(-1);
  const [topic,filter]=useState(-1);
  const [page,change]=useState(0);
  const [exception,flag]=useState(false);
  const rows=useMemo(()=>data?.rows.map(([p,t,ok],i)=>({p,t,ok,i}))??[],[data]);
  if(data?.version!==1||!rows.length)return null;
  const visible=rows.filter(r=>(platform<0||r.p===platform)&&(topic<0||r.t===topic)&&(!exception||!r.ok));
  const current=Math.min(page,Math.max(0,Math.ceil(visible.length/10)-1));
  const platforms=["Telegram","X","Dark web"];
  const reset=()=>{filter(-1);select(-1);change(0)};
  return <section className="rx-panel" aria-label="Synthetic import">
    <div className="rx-head"><div><small>USER IMPORT · SYNTHETIC</small><h2>Paired message library</h2></div><span>{num(rows.length)} pairs</span></div>
    <p>Original and cleaned versions share an ID. Each pair counts once. Both files are stored locally, outside live collection. Seven cleaned templates remain after masking IP addresses and URLs. The CSVs contain no threat labels. One URL also masks a word inside its path. Its mapping is flagged for review and excluded from the vocabulary experiment.</p>
    <div className="rx-filter">{["All",...platforms].map((p,i)=><button key={p} aria-pressed={platform===i-1&&!exception} onClick={()=>{reset();flag(false);select(i-1)}}>{p}<b>{num(i?rows.filter(r=>r.p===i-1).length:rows.length)}</b></button>)}
    <button aria-pressed={exception} onClick={()=>{reset();flag(!exception)}}>Check mapping<b>{rows.filter(r=>!r.ok).length}</b></button></div>
    {data.template_scores&&<p>SecureBERT scored the seven masked templates once each. The same score is shown for matching pairs. These scores measure relevance and cannot establish accuracy without reference labels.</p>}
    <select value={topic} aria-label="Cleaned template" onChange={e=>{filter(Number(e.target.value));flag(false);change(0)}}>
      <option value={-1}>All templates</option>
      {data.templates.map((t,i)=><option key={i} value={i}>{t.replace("<obs>","[…]")}</option>)}
    </select>
    <Pager total={visible.length} size={10} page={current} onPage={change}/>
    <div className="rx-scroll"><table><thead><tr><th>Pair</th><th>Platform tag</th><th>Cleaned message</th>{data.template_scores&&<th>Template AI</th>}<th>Mapping</th></tr></thead><tbody>
    {visible.slice(current*10,current*10+10).map(({p,t,ok,i})=><tr key={i}><td>#{i+1}</td><td>{platforms[p]}</td><td>{data.templates[t].replace("<obs>",t<4?"[IP]":"[URL]")}</td>{data.template_scores&&<td>{data.template_scores[t].score.toFixed(4)} · {data.template_scores[t].label==="relevant"?"Relevant":"Low"}</td>}<td>{ok?"Matched":"Review"}</td></tr>)}
    </tbody></table></div>
  </section>;
}

function channelOutcome(r:ChannelAudit){
  if(r.joined_now&&r.member_verified)return "Joined";
  if(r.first_joined_at&&r.member_verified)return "Previously joined · latest sample";
  if(r.member_verified)return "Already a member";
  if(r.state==="Needs review")return "Needs review";
  return r.qualified?"Qualified":"Skipped";
}
function ChannelCase({r,alias}:{r:ChannelAudit;alias:string}){
  const top=(r.decisions??[]).filter(v=>Number.isFinite(v.margin)).sort((a,b)=>Number(b.passed)-Number(a.passed)||(b.margin??0)-(a.margin??0)).slice(0,3);
  return <article className="rx-case">
    <small>{channelOutcome(r)} · {new Date(r.assessed_at).toLocaleDateString()}</small><h3>{alias}</h3>
    <strong>{r.relevant}/{r.posts} passed both checks</strong>
    <p>{r.reason} {r.joined_now&&r.member_verified?"Telegram verified membership. "+r.imported+" posts imported.":r.first_joined_at&&r.member_verified?"Telegram verified membership. First joined "+new Date(r.first_joined_at).toLocaleDateString()+". This sample is from the most recent check.":!r.qualified&&!r.member_verified?"No join requested.":r.membership}</p>
    <div className="rx-marks" aria-label="Recent post checks">{r.decisions?.map(v=><i key={v.number} data-state={v.passed?"pass":v.margin==null?"skip":"miss"} title={"Post "+v.number+" · "+(v.passed?"Both passed":v.margin==null?"Unscored":"No double match")}/>)}</div>
    <p>Required {Math.max(3,Math.ceil(r.posts*.35))} matches · {r.evaluated} scored · {r.ai_relevant} AI matches</p>
    {top.map(v=><div className="rx-pred" key={v.number}><span>Post #{v.number}</span><b>{(.53+v.margin!).toFixed(4)}</b><span>{v.context?"CTI match":"No CTI match"}</span><strong>{v.passed?"Pass":"Skip"}</strong></div>)}
    {!top.length&&<p>No eligible English post scores for this sample.</p>}
  </article>;
}

export function ChannelStories({rows,present}:{rows:ChannelAudit[];present:boolean}){
  const [index,setIndex]=useState(0);
  const joined=rows.filter(r=>(r.joined_now||r.first_joined_at)&&r.member_verified).sort((a,b)=>Number(Boolean(b.joined_now))-Number(Boolean(a.joined_now)));
  const skipped=rows.filter(r=>channelOutcome(r)==="Skipped"&&(r.evaluated??0)>=5).sort((a,b)=>b.posts-a.posts);
  const alias=(r:ChannelAudit)=>present?"Broadcast "+String([...rows].sort((a,b)=>a.name.localeCompare(b.name)).indexOf(r)+1).padStart(3,"0"):"@"+r.name;
  const examples=[joined[index%Math.max(1,joined.length)],skipped[index%Math.max(1,skipped.length)]].filter(Boolean);
  return <section className="rx-panel" aria-label="AI decision comparison">
    <div className="rx-head"><div><small>SECUREBERT · CHANNEL REVIEW</small><h2>Why the collector joined or skipped</h2></div>
      {Math.max(joined.length,skipped.length)>1&&<button onClick={()=>setIndex(i=>i+1)}>Next comparison →</button>}</div>
    <p>Each mark represents a recent post. Green means the AI score reached 0.53 and a CTI rule matched. Amber marks a failed check. Grey means unscored. The strongest double matches appear first.</p>
    <div className="rx-cases">{examples.map(r=><ChannelCase r={r} alias={alias(r)} key={r.name}/>)}</div>
    <p>Only Telegram-confirmed joins are counted. Skipping a channel leaves existing subscriptions unchanged.</p>
  </section>;
}

export function ModelStory(){
  return <section className="rx-panel" aria-label="Social model training">
    <div className="rx-head"><div><small>DEPLOYED · SOCIAL V4</small><h2>How SecureBERT makes a decision</h2></div></div>
    <p>RedTraces fine-tuned a pretrained SecureBERT checkpoint on 9,229 labeled English CyberTweets, including 4,120 relevant and 5,109 low-relevance examples. The auxiliary classifier used a separate 1,391-example set. Reusing the same training set across components does not increase its size.</p>
    <div className="rx-grid">{[["SecureBERT","55%"],["Text SVM","20%"],["9 neighbors","20%"],["Auxiliary SVM","5%"]].map(([name,weight])=><div key={name}><small>{name}</small><b>{weight}</b></div>)}</div>
    <p>Normalize the English text, combine the four scores, then check the 0.53 threshold. Recent channel posts also need independent CTI context. A model match does not confirm an incident. Validation uses 2,215 posts and the historical test set contains 2,550. Live messages do not retrain the model.</p>
  </section>;
}
