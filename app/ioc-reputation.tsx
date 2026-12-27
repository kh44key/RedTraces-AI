"use client";
import {useEffect,useState,type FormEvent} from "react";

type Kind="ip"|"url";
type Service={provider:string;kind:Kind;access:string;local:boolean;setting:string};
type Settings={providers:Service[];automatic:boolean;auto_urls:boolean;auto_external_ips:boolean;interval_seconds:number};
type Outcome={provider:string;status:string;http_status?:number;evidence?:Record<string,unknown>};
type Report={id?:string;providers:Outcome[];observable:string;observable_type:Kind;checked_at:string;
  triage_score:number|null;score_reasons:string[];trigger?:string;cached?:boolean};
const labels:Record<string,string>={received:"Response received",no_record:"No record",not_configured:"Key needed",
  authorization_required:"Check key or permission",rate_limited:"Rate limited",cooldown:"Cooling down",unavailable:"Unavailable",
  stale_snapshot:"Dated snapshot",disabled:"Disabled",configured:"Key present",public:"Public access",unsupported:"Unsupported",
  manual_only:"Manual lookup only"};

function ProviderReport({report}:{report:Report}){
  return <div className="rx-details">
    <p>{report.cached?"Cached response · ":""}{new Date(report.checked_at).toLocaleString()} · {report.trigger==="automatic"?"Automatic":"On demand"}</p>
    <p>{report.triage_score!=null?"Reputation priority "+report.triage_score+"/100 · "+report.score_reasons.join(" · "):"No positive reputation score. Missing evidence cannot establish safety."}</p>
    {report.providers.map(p=><details key={p.provider} className="rx-details">
      <summary>{p.provider} · {labels[p.status]||p.status}{p.http_status?" · HTTP "+p.http_status:""}</summary>
      {p.evidence?<div className="rx-reasons">{Object.entries(p.evidence).map(([key,v])=>
        <span key={key}>{key.replaceAll("_"," ")} · {String(v)}</span>)}</div>:<p>No evidence fields returned.</p>}
    </details>)}
  </div>;
}

export default function IOCReputation({api}:{api:string}){
  const endpoint=api.replace(/\/$/,"")+"/api/intelligence/ioc-reputation";
  const [kind,setKind]=useState<Kind>("ip");
  const [value,setValue]=useState("");
  const [response,setResponse]=useState<Report|null>(null);
  const [settings,setSettings]=useState<Settings|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const [history,setHistory]=useState<Report[]>([]);
  const [revision,refresh]=useState(0);
  useEffect(()=>{
    const ctrl=new AbortController();
    const run=async()=>{
      try{
        const config={signal:AbortSignal.any([ctrl.signal,AbortSignal.timeout(15000)]),cache:"no-store" as const};
        const [meta,logs]=await Promise.all([fetch(endpoint+"/providers",config),fetch(endpoint+"/history?limit=100",config)]);
        if(!meta.ok||!logs.ok)throw Error();
        const policy=await meta.json(),saved=await logs.json();
        if(!ctrl.signal.aborted){setSettings(policy);setHistory(saved.items??[])}
      }catch{if(!ctrl.signal.aborted)setError("Could not refresh enrichment. Check the local API.")}
    };
    void run();
    const timer=window.setInterval(()=>{if(!document.hidden)void run()},60000);
    return ()=>{ctrl.abort();clearInterval(timer)};
  },[endpoint,revision]);
  async function check(event:FormEvent){
    event.preventDefault();
    if(!value.trim()||busy)return;
    setBusy(true);setError("");setResponse(null);
    try{
      const res=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({kind,value:value.trim()}),signal:AbortSignal.timeout(50000)});
      const data=await res.json();
      if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"Could not complete lookup");
      setResponse(data);refresh(n=>n+1);
    }catch(e){setError(e instanceof Error?e.message:"Lookup unavailable")}
    finally{setBusy(false)}
  }
  const reports=history.filter(r=>r.observable_type===kind);
  return <section className="rx-panel" aria-label="IOC enrichment">
    <div className="rx-head"><div><small>IOC EXPLORER · REPUTATION</small><h2>Provider evidence</h2></div>
      <button onClick={()=>{setError("");refresh(n=>n+1)}}>Refresh evidence</button></div>
    {settings&&<p>{settings.automatic?
      "Automatic IP checks every "+Math.round(settings.interval_seconds/60)+" minutes · "+(settings.auto_external_ips?"External queries enabled":"Local feed matching only"):
      "Manual IP checks"} · Automatic URL sharing {settings.auto_urls&&settings.automatic?"on":"off"}.</p>}
    <div className="rx-filter">{(["ip","url"] as const).map(k=><button key={k} disabled={busy} aria-pressed={kind===k} onClick={()=>{setKind(k);setResponse(null);setValue("");setError("")}}>{k==="ip"?"Public IP":"Public URL"}</button>)}</div>
    <div className="rx-scroll"><table><thead><tr><th>Provider</th><th>Access</th><th>Latest check</th><th>Evidence</th></tr></thead>
      <tbody>{settings?.providers.filter(p=>p.kind===kind).map(p=>{
        const records=reports.flatMap(r=>r.providers.filter(e=>e.provider===p.provider));
        const latest=records.find(e=>!["manual_only","disabled","not_configured"].includes(e.status));
        const last=latest?.status??(p.access==="not_configured"?"not_configured":"");
        const details=latest?.evidence;
        return <tr key={p.provider}>
          <td>{p.provider}</td><td>{p.local?"Local feed":labels[p.access]||p.access}</td>
          <td>{labels[last]||"No check yet"}</td>
          <td>{details?Object.entries(details).slice(0,3).map(([k,v])=>k.replaceAll("_"," ")+" "+String(v)).join(" · "):
            p.access==="not_configured"?p.setting:latest?.http_status?"HTTP "+latest.http_status:"No evidence"}</td>
        </tr>})}</tbody></table></div>
    <p>Submitting shares only the entered public observable with enabled providers. Keep private information out. OTX pulse mentions and network routing are context. Spamhaus Project DROP matches are checked locally. Older snapshots cannot add priority points.</p>
    <form className="si-tools" onSubmit={check}>
      <input required value={value} onChange={e=>{setValue(e.target.value);setResponse(null)}} disabled={busy}
        aria-label="Observable" maxLength={2048} placeholder={kind==="ip"?"Public IP address":"Public URL without a query or fragment"}/>
      <button type="submit" disabled={busy||!value.trim()}>{busy?"Checking…":"Check provider evidence"}</button>
    </form>
    {error&&<p role="alert">{error}</p>}
    {response&&<ProviderReport report={response}/>}
    {reports.length>0&&<details style={{marginTop:16}} className="rx-details">
      <summary>Saved {kind.toUpperCase()} lookups ({reports.length})</summary>
      {reports.map(row=><details key={row.id} style={{marginTop:15}}>
        <summary>{row.observable} · {new Date(row.checked_at).toLocaleString()}</summary>
        <ProviderReport report={row}/>
      </details>)}
    </details>}
  </section>;
}
