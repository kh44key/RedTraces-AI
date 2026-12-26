import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Activity, AlertTriangle, CheckCircle2, ClipboardCheck, Download,
  FileText, GitBranch, Network, Radar, ShieldAlert, ShieldCheck, Target,
} from "lucide-react";
import {
  DEMO_ATTACK_TECHNIQUES, DEMO_CAMPAIGN_EDGES, DEMO_CAMPAIGN_NODES,
  DEMO_PENDING_RULES, DEMO_SCORED_IOCS, DEMO_WEEKLY_REPORT,
  type PendingRule,
} from "./advancedDemoData";

export type IntelligenceView = "confidence" | "attack" | "campaigns" | "review" | "report" | "falseflag";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const FALSE_FLAG_SIGNALS = [
  ["account_provenance", "Account provenance and age"],
  ["temporal_pattern", "Temporal / posting pattern"],
  ["language_pattern", "Language / locale consistency"],
  ["network_overlap", "Infrastructure / network overlap"],
  ["style_consistency", "Communication-style consistency"],
  ["claim_evidence", "Claim-to-evidence consistency"],
  ["cross_platform", "Cross-platform consistency"],
  ["source_reputation", "Source history / reputation"],
] as const;

type FalseFlagObservation = {
  signal_id: string;
  direction: "unknown" | "supports_deception" | "supports_consistency" | "inconclusive";
  evidence_strength: number;
  source_reliability: number;
  independent_sources: number;
  evidence_refs: string[];
  note: string;
};

type FalseFlagResult = {
  score_percent: number;
  coverage_percent: number;
  disposition: string;
  proposal_dampened_ttp_score: number | null;
  components: Array<{signal_id:string;label:string;direction:string;contribution:number;spoofability:number;weight:number;evidence_refs:string[];note:string}>;
  limitations: string[];
};

type FalseFlagCase = {
  id: string;
  title: string;
  incident_period: string;
  case_type: string;
  status: string;
  claimed_or_implied_actor: string;
  public_assessment: string;
  summary: string;
  evidence_dimensions: string[];
  caveat: string;
  sources: Array<{title:string;url:string;source_type:string;supports:string}>;
};

type AttackProfile = { attack_id:string; name:string; associated_names:string[]; techniques:string[]; technique_count:number; source_url:string };
type ClaimConsistencyResult = {
  claimed_profile:{attack_id:string;name:string;source_url:string;profile_technique_count:number;matched_techniques:string[];matched_count:number;observed_coverage_percent:number;weighted_observed_overlap_percent:number};
  other_profile_overlaps:Array<{attack_id:string;name:string;source_url:string;matched_count:number;weighted_observed_overlap_percent:number}>;
  observed_technique_count:number; disposition:string; interpretation:string; limitations:string[];
  catalog_source:string; catalog_retrieved_at_utc:string; evidence_refs:string[];
};

function ClaimConsistencyTool() {
  const [claimedId, setClaimedId] = useState("");
  const [techniqueText, setTechniqueText] = useState("");
  const [evidenceRefs, setEvidenceRefs] = useState("");
  const profiles = useQuery({
    queryKey:["false-flag-attack-profiles"],
    queryFn:async()=>{
      const response=await fetch(`${API_URL}/api/intelligence/false-flag/groups`);
      if(!response.ok) throw new Error(`ATT&CK catalog unavailable (${response.status})`);
      return response.json() as Promise<{source:string;source_url:string;retrieved_at_utc:string;selection_rule:string;ranking_caveat:string;profiles:AttackProfile[]}>;
    }, staleTime:60*60_000,
  });
  const mutation=useMutation({
    mutationFn:async()=>{
      const response=await fetch(`${API_URL}/api/intelligence/false-flag/claim-consistency`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({claimed_attack_id:claimedId,observed_techniques:techniqueText.split(/[\s,;]+/).filter(Boolean),evidence_refs:evidenceRefs.split(/\n|,/).map(item=>item.trim()).filter(Boolean)}),
      });
      if(!response.ok) throw new Error(`Profile comparison failed (${response.status})`);
      return response.json() as Promise<ClaimConsistencyResult>;
    },
  });
  const profile=profiles.data?.profiles.find(item=>item.attack_id===claimedId);
  return <section className="mb-4 rounded-[20px] border border-[#edf0ee] bg-white p-4 sm:p-5">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-[9px] font-semibold uppercase tracking-[0.14em] text-[#a91d2c]">Novelty workflow · claim consistency</p><h2 className="mt-1 text-[14px] font-semibold">Compare a claimed APT identity with reported TTPs</h2><p className="mt-1 max-w-3xl text-[9px] leading-4 text-[#85938b]">Enter ATT&amp;CK technique IDs observed in an incident, not techniques merely inferred from a group name. RedTraces compares them with public ATT&amp;CK group associations and shows profile overlap for analyst review.</p></div><span className="rounded-lg bg-[#f3f5f4] px-2.5 py-1.5 text-[8px] font-semibold text-[#596760]">{profiles.data ? `${profiles.data.profiles.length} sourced profiles` : "Loading reference profiles"}</span></div>
    {profiles.isError&&<p role="status" className="mt-3 rounded-lg bg-[#fff6f6] p-3 text-[9px] text-[#9e2430]">ATT&amp;CK reference profiles did not load. Sync the local catalog and start the API.</p>}
    {profiles.data&&<p className="mt-3 rounded-lg bg-[#f8f9f8] p-3 text-[8px] leading-4 text-[#66736d]">{profiles.data.selection_rule} {profiles.data.ranking_caveat} · Updated {profiles.data.retrieved_at_utc?.slice(0,10)} · <a className="font-semibold text-[#a91d2c] underline" href={profiles.data.source_url} target="_blank" rel="noreferrer">MITRE TAXII source ↗</a></p>}
    <form className="mt-4 grid gap-3 lg:grid-cols-2" onSubmit={event=>{event.preventDefault();mutation.mutate();}}>
      <label className="text-[9px] font-medium text-[#65746c]">Claimed group
        <select required value={claimedId} onChange={event=>setClaimedId(event.target.value)} className="mt-1 block w-full rounded-lg border border-[#e6e9e7] bg-white px-3 py-2.5 text-[10px]">
          <option value="">Select the identity claimed by the source</option>{profiles.data?.profiles.map(item=><option key={item.attack_id} value={item.attack_id}>{item.name} · {item.attack_id}{item.associated_names.length?` · ${item.associated_names.slice(0,3).join(", ")}`:""}</option>)}
        </select>
      </label>
      <label className="text-[9px] font-medium text-[#65746c]">Observed ATT&amp;CK techniques (IDs, comma/space separated)
        <textarea required rows={2} value={techniqueText} onChange={event=>setTechniqueText(event.target.value)} placeholder="T1059.001, T1071.001, T1566.001" className="mt-1 block w-full resize-y rounded-lg border border-[#e6e9e7] px-3 py-2.5 font-mono text-[10px]"/>
      </label>
      <label className="text-[9px] font-medium text-[#65746c] lg:col-span-2">Source references supporting the observed TTP mapping
        <textarea required rows={2} value={evidenceRefs} onChange={event=>setEvidenceRefs(event.target.value)} placeholder="One report or incident evidence reference per line" className="mt-1 block w-full resize-y rounded-lg border border-[#e6e9e7] px-3 py-2.5 text-[9px]"/>
      </label>
      {profile&&<p className="text-[8px] leading-4 text-[#78847e] lg:col-span-2">Selected profile lists {profile.technique_count} public technique associations. <a className="font-semibold text-[#a91d2c] underline" href={profile.source_url} target="_blank" rel="noreferrer">Review its MITRE ATT&amp;CK citations ↗</a></p>}
      <button disabled={mutation.isPending||!claimedId||!profiles.data} className="w-fit rounded-xl bg-[#a91d2c] px-4 py-2.5 text-[9px] font-semibold text-white transition hover:bg-[#811622] disabled:opacity-50">{mutation.isPending?"Comparing profiles…":"Compare public TTP profiles"}</button>
    </form>
    {mutation.isError&&<p role="alert" className="mt-3 text-[9px] text-[#b42331]">{mutation.error.message}. Check the API and profile catalog.</p>}
    {mutation.data&&<div className="mt-4 rounded-[16px] border border-[#edf0ee] bg-[#fcfcfc] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2"><div><p className="text-[8px] font-semibold uppercase tracking-wider text-[#a91d2c]">Claimed profile · {mutation.data.claimed_profile.attack_id}</p><h3 className="mt-1 text-[12px] font-semibold">{mutation.data.claimed_profile.name}</h3></div><span className="rounded-lg bg-[#fff3e4] px-2.5 py-1.5 text-[8px] font-semibold text-[#875718]">{mutation.data.disposition.replace(/_/g," ")}</span></div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3"><MiniStat label="Weighted observed overlap" value={`${mutation.data.claimed_profile.weighted_observed_overlap_percent}%`} detail="TTP retrieval score · not probability"/><MiniStat label="Observed TTP coverage" value={`${mutation.data.claimed_profile.observed_coverage_percent}%`} detail={`${mutation.data.claimed_profile.matched_count}/${mutation.data.observed_technique_count} observed IDs found in profile`}/><MiniStat label="Reference profile size" value={`${mutation.data.claimed_profile.profile_technique_count}`} detail="Public linked techniques · incomplete"/></div>
      <p className="mt-3 text-[9px] leading-5 text-[#596760]">Matched IDs: <span className="font-mono">{mutation.data.claimed_profile.matched_techniques.join(", ")||"None in this profile"}</span></p>
      <h4 className="mt-4 text-[9px] font-semibold">Other public profiles with TTP overlap—not actor attribution</h4><div className="mt-2 flex flex-wrap gap-2">{mutation.data.other_profile_overlaps.map(item=><a key={item.attack_id} href={item.source_url} target="_blank" rel="noreferrer" className="rounded-lg border border-[#e8ece9] bg-white px-2.5 py-2 text-[8px] hover:border-[#cf9299]"><b>{item.name}</b> · {item.attack_id} · {item.matched_count} overlap / {item.weighted_observed_overlap_percent}% weighted ↗</a>)}</div>
      <p className="mt-3 rounded-lg bg-[#fff6f6] p-3 text-[8px] leading-4 text-[#674e52]">{mutation.data.interpretation}</p>
      <ul className="mt-3 list-disc space-y-1 pl-5 text-[8px] leading-4 text-[#77847d]">{mutation.data.limitations.map(item=><li key={item}>{item}</li>)}</ul>
    </div>}
  </section>;
}

function PublicFalseFlagCasebook() {
  const cases = useQuery({
    queryKey: ["false-flag-casebook"],
    queryFn: async () => {
      const response = await fetch(`${API_URL}/api/intelligence/false-flag/cases`);
      if (!response.ok) throw new Error(`Casebook unavailable (${response.status})`);
      return response.json() as Promise<{dataset_name:string;dataset_version:string;curation_note:string;items:FalseFlagCase[]}>;
    },
    staleTime: 5 * 60_000,
  });
  return <section className="mb-4 rounded-[20px] border border-[#edf0ee] bg-white p-4 sm:p-5">
    <div className="flex flex-wrap items-end justify-between gap-2"><div><p className="text-[9px] font-semibold uppercase tracking-[0.14em] text-[#a91d2c]">Research casebook · source-linked</p><h2 className="mt-1 text-[15px] font-semibold">Public APT deception cases</h2><p className="mt-1 text-[9px] text-[#85938b]">Curated public reporting, with claims, assessments, and caveats kept distinct.</p></div><span className="rounded-lg bg-[#fff3f4] px-2.5 py-1.5 text-[8px] font-semibold text-[#9e2430]">{cases.data ? `${cases.data.items.length} reviewed cases · v${cases.data.dataset_version}` : "Loading sourced cases"}</span></div>
    {cases.isError && <p role="status" className="mt-3 rounded-lg bg-[#fff6f6] p-3 text-[9px] text-[#9e2430]">Could not load the local casebook. Start the RedTraces API to view its source records.</p>}
    <div className="mt-4 grid gap-3 xl:grid-cols-2">{cases.data?.items.map(item=><article key={item.id} className="rounded-[16px] border border-[#edf0ee] p-4">
      <div className="flex flex-wrap items-start justify-between gap-2"><div><h3 className="text-[12px] font-semibold">{item.title}</h3><p className="mt-1 text-[8px] text-[#87958d]">{item.incident_period} · {item.case_type}</p></div><span className="max-w-[230px] rounded-md bg-[#fff4e6] px-2 py-1 text-[8px] leading-3 text-[#875718]">{item.status}</span></div>
      <p className="mt-3 text-[9px] leading-5 text-[#596760]">{item.summary}</p>
      <div className="mt-3 rounded-xl bg-[#f8f9f8] p-3 text-[8px] leading-4"><p><b>Public assessment:</b> {item.public_assessment}</p><p className="mt-1 text-[#777f7b]"><b>Claim:</b> {item.claimed_or_implied_actor}</p></div>
      <div className="mt-3 flex flex-wrap gap-1">{item.evidence_dimensions.map(d=><span key={d} className="rounded-md bg-[#f1f4f2] px-2 py-1 text-[7px] text-[#65746c]">{d}</span>)}</div>
      <p className="mt-3 border-l-2 border-[#dfb6bb] pl-2 text-[8px] leading-4 text-[#75666a]"><b>Caveat:</b> {item.caveat}</p>
      <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 border-t border-[#edf0ee] pt-3">{item.sources.map(source=><a key={source.url} href={source.url} target="_blank" rel="noreferrer" title={source.supports} className="text-[8px] font-semibold text-[#a91d2c] underline decoration-[#e7c7ca] underline-offset-2">{source.title} ↗</a>)}</div>
    </article>)}</div>
    {cases.data && <p className="mt-3 text-[8px] leading-4 text-[#87918b]">{cases.data.curation_note} These are examples for analyst learning—not a balanced ML benchmark, and not sufficient to claim detection accuracy.</p>}
  </section>;
}

function FalseFlagReview() {
  const [observations, setObservations] = useState<FalseFlagObservation[]>(FALSE_FLAG_SIGNALS.map(([signal_id]) => ({
    signal_id, direction: "unknown", evidence_strength: 0, source_reliability: 0,
    independent_sources: 0, evidence_refs: [], note: "",
  })));
  const [ttpScore, setTtpScore] = useState("");
  const mutation = useMutation({
    mutationFn: async () => {
      const response = await fetch(`${API_URL}/api/intelligence/false-flag/assess`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ observations, ttp_match_score: ttpScore === "" ? null : Number(ttpScore) / 100 }),
      });
      if (!response.ok) throw new Error(`Assessment failed (${response.status})`);
      return response.json() as Promise<FalseFlagResult>;
    },
  });
  const update = (id: string, patch: Partial<FalseFlagObservation>) =>
    setObservations(current => current.map(item => item.signal_id === id ? { ...item, ...patch } : item));

  return <main className="px-1 pb-3 pt-6 sm:px-2">
    <Header eyebrow="Research novelty · evidence-led review" title="False-flag hypothesis assessment" description="Review the eight proposal signals as competing evidence. The score is a transparent triage index—not an actor attribution or probability."/>
    <PublicFalseFlagCasebook/>
    <ClaimConsistencyTool/>
    <section className="mb-4 rounded-[18px] border border-[#f1d8db] bg-[#fffafa] p-4 text-[10px] leading-5 text-[#5f4c4f]">
      <b className="flex items-center gap-2 text-[#9e2430]"><ShieldAlert size={15}/> Important scope</b>
      This assesses whether available evidence warrants reviewing a deception / false-flag hypothesis. It cannot establish who operated an account or campaign. Do not enter personal identifiers; cite public evidence IDs or URLs only.
    </section>
    <section className="mb-4 rounded-[20px] border border-[#edf0ee] bg-white p-4 sm:p-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div><h2 className="text-[13px] font-semibold">Analyst observations</h2><p className="mt-1 text-[9px] text-[#85938b]">Unknown is the default. Only mark a signal after reviewing its cited evidence.</p></div>
        <label className="text-[9px] font-medium text-[#65746c]">Baseline TTP match (optional, 0–100)<input type="number" min="0" max="100" value={ttpScore} onChange={event=>setTtpScore(event.target.value)} placeholder="Leave blank if not assessed" className="mt-1 block w-full rounded-lg border border-[#e6e9e7] px-3 py-2 text-[10px] sm:w-52"/></label>
      </div>
      <div className="mt-4 space-y-3">
        {FALSE_FLAG_SIGNALS.map(([id,label], index) => {
          const item = observations[index];
          return <article key={id} className="rounded-[15px] border border-[#edf0ee] p-3 sm:p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h3 className="text-[10px] font-semibold">{label}</h3><select aria-label={`${label} evidence direction`} value={item.direction} onChange={event=>update(id,{direction:event.target.value as FalseFlagObservation["direction"]})} className="rounded-lg border border-[#e6e9e7] bg-white px-2 py-2 text-[9px]"><option value="unknown">Unknown / not reviewed</option><option value="supports_deception">Supports deception hypothesis</option><option value="supports_consistency">Supports consistency / alternative explanation</option><option value="inconclusive">Reviewed, inconclusive</option></select></div>
            <div className="grid gap-2 sm:grid-cols-3">
              <label className="text-[8px] text-[#7d8983]">Evidence strength: {item.evidence_strength.toFixed(1)}<input type="range" min="0" max="1" step="0.1" value={item.evidence_strength} onChange={event=>update(id,{evidence_strength:Number(event.target.value)})} className="mt-1 block w-full accent-[#b42331]"/></label>
              <label className="text-[8px] text-[#7d8983]">Source reliability: {item.source_reliability.toFixed(1)}<input type="range" min="0" max="1" step="0.1" value={item.source_reliability} onChange={event=>update(id,{source_reliability:Number(event.target.value)})} className="mt-1 block w-full accent-[#b42331]"/></label>
              <label className="text-[8px] text-[#7d8983]">Independent sources<input type="number" min="0" max="100" value={item.independent_sources} onChange={event=>update(id,{independent_sources:Number(event.target.value)})} className="mt-1 block w-full rounded-lg border border-[#e6e9e7] px-2 py-1.5 text-[9px]"/></label>
            </div>
            <div className="mt-2 grid gap-2 sm:grid-cols-2"><input value={item.evidence_refs.join(", ")} onChange={event=>update(id,{evidence_refs:event.target.value.split(",").map(ref=>ref.trim()).filter(Boolean).slice(0,10)})} placeholder="Evidence reference(s), e.g. report ID or public URL" className="rounded-lg border border-[#e6e9e7] px-2.5 py-2 text-[9px]"/><input value={item.note} onChange={event=>update(id,{note:event.target.value.slice(0,500)})} placeholder="Short observation / alternative explanation" className="rounded-lg border border-[#e6e9e7] px-2.5 py-2 text-[9px]"/></div>
          </article>;
        })}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3"><button onClick={()=>mutation.mutate()} disabled={mutation.isPending} className="rounded-xl bg-[#a91d2c] px-4 py-2.5 text-[9px] font-semibold text-white transition hover:bg-[#811622] disabled:opacity-50">{mutation.isPending ? "Assessing…" : "Assess cited evidence"}</button><span className="text-[8px] text-[#87958d]">Calculations run locally in the RedTraces API; nothing is saved.</span></div>
      {mutation.isError && <p role="alert" className="mt-3 text-[9px] text-[#b42331]">{mutation.error.message}. Check that the RedTraces API is running.</p>}
    </section>
    {mutation.data && <section className="rounded-[20px] border border-[#edf0ee] bg-white p-4 sm:p-5">
      <div className="grid gap-3 sm:grid-cols-3"><MiniStat label="False-flag hypothesis index" value={`${mutation.data.score_percent}%`} detail="Heuristic evidence index; not probability"/><MiniStat label="Evidence coverage" value={`${mutation.data.coverage_percent}%`} detail="Weighted share of reviewed dimensions"/><MiniStat label="Review disposition" value={mutation.data.disposition.replace(/_/g," ")} detail="Analyst triage only"/></div>
      {ttpScore !== "" && <p className="mt-3 rounded-xl bg-[#fff6f6] p-3 text-[9px] leading-5 text-[#624b4e]">Proposal formula output: <b>{mutation.data.proposal_dampened_ttp_score === null ? "not calculated" : `${(mutation.data.proposal_dampened_ttp_score * 100).toFixed(1)}%`}</b>. It is withheld below 50% evidence coverage and is not a calibrated attribution probability.</p>}
      <h3 className="mb-2 mt-5 text-[11px] font-semibold">Signal-by-signal explanation</h3><div className="overflow-x-auto"><table className="w-full min-w-[650px] text-left text-[9px]"><thead className="text-[#87958d]"><tr><th className="border-b p-2">Signal</th><th className="border-b p-2">Finding</th><th className="border-b p-2">Weighted effect</th><th className="border-b p-2">Evidence refs</th></tr></thead><tbody>{mutation.data.components.map(row=><tr key={row.signal_id}><td className="border-b p-2 font-medium">{row.label}</td><td className="border-b p-2">{row.direction.replace(/_/g," ")}</td><td className="border-b p-2 font-mono">{row.contribution > 0 ? "+" : ""}{(row.contribution*100).toFixed(2)} pts <span className="text-[#98a19d]">· spoofability {row.spoofability}</span></td><td className="border-b p-2">{row.evidence_refs.join(", ") || "—"}</td></tr>)}</tbody></table></div>
      <ul className="mt-4 list-disc space-y-1 pl-5 text-[8px] leading-4 text-[#77847d]">{mutation.data.limitations.map(limit=><li key={limit}>{limit}</li>)}</ul>
    </section>}
  </main>;
}

function downloadText(filename: string, content: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

const relativeTime = (value: string) => {
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60_000));
  return minutes < 60 ? `${minutes}m ago` : `${Math.floor(minutes / 60)}h ago`;
};

const severityStyle = (severity: string) => severity === "critical"
  ? "bg-[#ffebe8] text-[#b5372d]" : severity === "high"
    ? "bg-[#fff3dd] text-[#a46505]" : "bg-[#edf7f1] text-[#167449]";

function Header({ eyebrow, title, description }: { eyebrow: string; title: string; description: string }) {
  return <div className="mb-5"><p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-[#167449]">{eyebrow}</p><h1 className="mt-1 text-[30px] font-semibold tracking-[-0.045em]">{title}</h1><p className="mt-1 text-[11px] text-[#85938b]">{description}</p></div>;
}

function MiniStat({ label, value, detail }: { label: string; value: string | number; detail: string }) {
  return <section className="rounded-[20px] border border-[#edf0ee] bg-white p-5"><p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-[#8a9890]">{label}</p><p className="mt-3 text-[28px] font-semibold tracking-[-0.04em]">{value}</p><p className="mt-2 text-[9px] text-[#91a098]">{detail}</p></section>;
}

function ConfidenceFeed() {
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="Prioritized intelligence" title="Confidence-scored IOC feed" description="Corroboration, source diversity and sightings combined into an analyst-ready priority score." />
    <div className="mb-3 grid gap-3 sm:grid-cols-3"><MiniStat label="High confidence" value={DEMO_SCORED_IOCS.filter(i => i.confidence >= 80).length} detail="Score of 80 or higher"/><MiniStat label="Cross-platform" value={DEMO_SCORED_IOCS.filter(i => i.sources.length > 1).length} detail="Seen on multiple sources"/><MiniStat label="Average confidence" value={`${Math.round(DEMO_SCORED_IOCS.reduce((s, i) => s + i.confidence, 0) / DEMO_SCORED_IOCS.length)}%`} detail="Across the active feed"/></div>
    <section className="overflow-hidden rounded-[22px] border border-[#edf0ee] bg-white"><div className="grid grid-cols-[minmax(210px,1fr)_110px_150px_110px_90px] gap-3 border-b border-[#edf0ee] bg-[#f8faf9] px-5 py-3 text-[9px] font-semibold uppercase tracking-[0.12em] text-[#8a9890]"><span>Indicator</span><span>Confidence</span><span>Sources</span><span>Campaign</span><span>Last seen</span></div>{DEMO_SCORED_IOCS.map(i => <div key={i.id} className="grid grid-cols-[minmax(210px,1fr)_110px_150px_110px_90px] items-center gap-3 border-b border-[#f0f2f1] px-5 py-4 last:border-0"><div className="min-w-0"><div className="flex gap-2"><span className={`rounded-md px-2 py-1 text-[8px] font-semibold uppercase ${severityStyle(i.severity)}`}>{i.type}</span><span className={`rounded-md px-2 py-1 text-[8px] font-semibold uppercase ${severityStyle(i.severity)}`}>{i.severity}</span></div><p className="mt-2 truncate font-mono text-[10px] text-[#425149]">{i.value}</p></div><div><div className="flex items-center gap-2"><b className="text-[13px] text-[#167449]">{i.confidence}</b><div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#e8eeeb]"><div className="h-full rounded-full bg-[#26a86b]" style={{ width: `${i.confidence}%` }}/></div></div><p className="mt-1 text-[8px] text-[#91a098]">{i.sightings} sightings</p></div><div className="flex flex-wrap gap-1">{i.sources.map(s => <span key={s} className="rounded-md bg-[#f2f5f3] px-1.5 py-1 text-[8px] text-[#65746c]">{s}</span>)}</div><span className="truncate text-[9px] font-semibold text-[#536259]">{i.campaign}</span><span className="text-[9px] text-[#93a098]">{relativeTime(i.last_seen)}</span></div>)}</section></main>;
}

function AttackHeatmap() {
  const tactics = [...new Set(DEMO_ATTACK_TECHNIQUES.map(t => t.tactic))];
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="MITRE ATT&CK mapping" title="ATT&CK Navigator heatmap" description="Technique coverage derived from extracted indicators and campaign context; ready for Navigator layer export." />
    <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-[18px] border border-[#edf0ee] bg-white p-4"><div className="flex items-center gap-2 text-[10px] text-[#65746c]"><Radar size={16} className="text-[#167449]"/> Enterprise ATT&CK · Demo layer · {DEMO_ATTACK_TECHNIQUES.length} techniques</div><button className="inline-flex items-center gap-2 rounded-xl bg-[#167449] px-4 py-2 text-[9px] font-semibold text-white"><Download size={13}/> Export Navigator JSON</button></div>
    <section className="overflow-x-auto rounded-[22px] border border-[#edf0ee] bg-white p-5"><div className="grid min-w-[900px] grid-cols-5 gap-3">{tactics.map(tactic => <div key={tactic}><p className="mb-3 rounded-xl bg-[#102f23] px-3 py-2.5 text-center text-[9px] font-semibold text-white">{tactic}</p><div className="space-y-2">{DEMO_ATTACK_TECHNIQUES.filter(t => t.tactic === tactic).map(t => <article key={t.id} className="rounded-xl border p-3" style={{ backgroundColor: `rgba(22,116,73,${0.08 + t.score / 150})`, borderColor: `rgba(22,116,73,${0.2 + t.score / 160})` }}><div className="flex justify-between gap-2"><span className="font-mono text-[9px] font-semibold">{t.id}</span><b className="text-[10px] text-[#0e5336]">{t.score}</b></div><p className="mt-2 text-[9px] font-semibold leading-4">{t.name}</p><p className="mt-2 text-[8px] text-[#536259]">{t.evidence} evidence links</p></article>)}</div></div>)}</div><div className="mt-5 flex items-center gap-3 text-[8px] text-[#87958d]"><span>Low</span>{[.12,.25,.4,.58,.76].map(v => <span key={v} className="h-3 w-8 rounded" style={{ backgroundColor: `rgba(22,116,73,${v})` }}/>) }<span>High confidence</span></div></section></main>;
}

function CampaignGraph() {
  const node = (id: string) => DEMO_CAMPAIGN_NODES.find(n => n.id === id)!;
  const colors = { campaign: "#167449", actor: "#70459a", ioc: "#c46b16", source: "#1876a8" };
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="Cross-platform correlation" title="Campaign graph" description="A connected view of actors, infrastructure, indicators and originating social sources."/><div className="grid gap-3 xl:grid-cols-[1fr_280px]"><section className="relative min-h-[610px] overflow-hidden rounded-[22px] border border-[#edf0ee] bg-[radial-gradient(circle_at_center,#f2f7f4_0,#fff_62%)]"><svg className="absolute inset-0 h-full w-full" aria-label="Campaign relationship graph">{DEMO_CAMPAIGN_EDGES.map((e, i) => <line key={i} x1={`${node(e.from).x}%`} y1={`${node(e.from).y}%`} x2={`${node(e.to).x}%`} y2={`${node(e.to).y}%`} stroke="#b8c9c0" strokeWidth="1.5" strokeDasharray={i > 5 ? "5 5" : undefined}/>)}</svg>{DEMO_CAMPAIGN_NODES.map(n => <div key={n.id} className="absolute -translate-x-1/2 -translate-y-1/2 text-center" style={{ left: `${n.x}%`, top: `${n.y}%` }}><span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl border-4 border-white text-white shadow-lg" style={{ backgroundColor: colors[n.kind] }}>{n.kind === "campaign" ? <Target size={19}/> : n.kind === "actor" ? <ShieldCheck size={18}/> : n.kind === "ioc" ? <AlertTriangle size={17}/> : <Activity size={17}/>}</span><p className="mt-2 max-w-36 rounded-lg bg-white/90 px-2 py-1 text-[9px] font-semibold shadow-sm">{n.label}</p></div>)}</section><aside className="space-y-3"><section className="rounded-[22px] bg-[#102f23] p-5 text-white"><p className="text-[9px] uppercase tracking-[0.14em] text-white/55">Primary cluster</p><h2 className="mt-2 text-[23px] font-semibold">NightJackal</h2><p className="mt-2 text-[10px] leading-5 text-white/65">High-confidence phishing and loader activity corroborated across three collection platforms.</p><div className="mt-5 grid grid-cols-2 gap-2"><div className="rounded-xl bg-white/10 p-3"><b className="text-xl">96%</b><p className="text-[8px] text-white/55">confidence</p></div><div className="rounded-xl bg-white/10 p-3"><b className="text-xl">6</b><p className="text-[8px] text-white/55">linked objects</p></div></div></section>{Object.entries(colors).map(([kind,color]) => <div key={kind} className="flex items-center gap-3 rounded-xl border border-[#edf0ee] bg-white p-3 text-[9px] capitalize text-[#536259]"><span className="h-3 w-3 rounded-full" style={{backgroundColor:color}}/>{kind}</div>)}</aside></div></main>;
}

function ReviewQueue() {
  const [rules, setRules] = useState(DEMO_PENDING_RULES);
  const review = (id: string, approve: boolean) => setRules(current => current.filter(rule => rule.id !== id));
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="Human-in-the-loop validation" title="Pending-review rules" description="Approve, reject or return generated detections before SIEM and EDR deployment."/><div className="mb-3 grid gap-3 sm:grid-cols-3"><MiniStat label="Awaiting review" value={rules.length} detail="Analyst decision required"/><MiniStat label="Critical priority" value={rules.filter(r => r.severity === "critical").length} detail="Review these first"/><MiniStat label="Average IOC coverage" value={(rules.reduce((s,r)=>s+r.ioc_count,0)/Math.max(1,rules.length)).toFixed(1)} detail="Indicators per rule"/></div><section className="space-y-3">{rules.map((rule: PendingRule) => <article key={rule.id} className="flex flex-col gap-4 rounded-[20px] border border-[#edf0ee] bg-white p-5 lg:flex-row lg:items-center"><span className={`grid h-12 w-12 shrink-0 place-items-center rounded-2xl ${rule.format === "Sigma" ? "bg-[#e8f4ff] text-[#1876a8]" : "bg-[#f2ecf8] text-[#70459a]"}`}><ClipboardCheck size={19}/></span><div className="min-w-0 flex-1"><div className="flex flex-wrap gap-2"><span className="font-mono text-[8px] text-[#91a098]">{rule.id}</span><span className={`rounded-md px-2 py-0.5 text-[8px] font-semibold ${severityStyle(rule.severity)}`}>{rule.severity}</span><span className="rounded-md bg-[#f2f5f3] px-2 py-0.5 text-[8px] font-semibold text-[#65746c]">{rule.status}</span></div><h2 className="mt-2 text-[13px] font-semibold">{rule.title}</h2><p className="mt-1 text-[9px] text-[#87958d]">{rule.format} · {rule.target} · {rule.ioc_count} IOCs · {rule.campaign} · {relativeTime(rule.created_at)}</p></div><div className="flex gap-2"><button onClick={() => review(rule.id,false)} className="rounded-xl border border-[#e2e7e4] px-3 py-2 text-[9px] font-semibold text-[#65746c]">Request changes</button><button onClick={() => review(rule.id,true)} className="inline-flex items-center gap-1.5 rounded-xl bg-[#167449] px-3 py-2 text-[9px] font-semibold text-white"><CheckCircle2 size={12}/> Approve</button></div></article>)}{rules.length === 0 && <div className="grid min-h-64 place-items-center rounded-[22px] border border-[#dcebe3] bg-[#f3faf6] text-center"><div><CheckCircle2 className="mx-auto text-[#167449]" size={34}/><p className="mt-3 text-[13px] font-semibold">Review queue cleared</p><p className="mt-1 text-[10px] text-[#789086]">All demo rules have been processed.</p></div></div>}</section></main>;
}

function WeeklyReport() {
  const r = DEMO_WEEKLY_REPORT;
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="Executive intelligence" title="Latest weekly report" description="One briefing tying collection, analysis, ATT&CK mapping, campaigns and detection output together."/><article className="overflow-hidden rounded-[24px] border border-[#e5eae7] bg-white shadow-[0_20px_50px_rgba(31,52,40,0.06)]"><header className="bg-[#102f23] p-6 text-white sm:p-8"><div className="flex flex-col justify-between gap-5 sm:flex-row"><div><p className="text-[9px] font-semibold uppercase tracking-[0.18em] text-[#70d7a6]">RedTraces AI · Weekly brief</p><h2 className="mt-3 text-[27px] font-semibold">{r.title}</h2><p className="mt-2 text-[10px] text-white/55">Reporting period: {r.period} · Generated {relativeTime(r.generated_at)}</p></div><button className="inline-flex h-fit items-center justify-center gap-2 rounded-xl bg-white px-4 py-2.5 text-[9px] font-semibold text-[#102f23]"><Download size={13}/> Download PDF</button></div></header><div className="p-6 sm:p-8"><div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">{Object.entries(r.metrics).map(([label,value]) => <div key={label} className="rounded-xl bg-[#f5f8f6] p-3"><b className="text-[19px]">{value}</b><p className="mt-1 text-[8px] capitalize text-[#87958d]">{label.replace("_"," ")}</p></div>)}</div><section className="mt-7 rounded-[18px] border-l-4 border-[#167449] bg-[#f3faf6] p-5"><p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-[#167449]">Executive summary</p><p className="mt-3 text-[11px] leading-6 text-[#536259]">{r.executive_summary}</p></section><div className="mt-7 grid gap-6 lg:grid-cols-2"><section><h3 className="flex items-center gap-2 text-[12px] font-semibold"><AlertTriangle size={15} className="text-[#c46b16]"/> Key findings</h3><div className="mt-3 space-y-2">{r.findings.map((f,i)=><div key={f} className="flex gap-3 rounded-xl border border-[#edf0ee] p-3"><span className="font-mono text-[9px] font-semibold text-[#167449]">0{i+1}</span><p className="text-[10px] leading-5 text-[#65746c]">{f}</p></div>)}</div></section><section><h3 className="flex items-center gap-2 text-[12px] font-semibold"><ShieldCheck size={15} className="text-[#167449]"/> Recommended actions</h3><div className="mt-3 space-y-2">{r.recommendations.map((f,i)=><div key={f} className="flex gap-3 rounded-xl border border-[#edf0ee] p-3"><CheckCircle2 size={14} className="mt-0.5 shrink-0 text-[#167449]"/><p className="text-[10px] leading-5 text-[#65746c]">{f}</p></div>)}</div></section></div><div className="mt-8 flex flex-wrap items-center gap-2 border-t border-[#edf0ee] pt-5 text-[8px] text-[#91a098]"><FileText size={12}/> Generated from collection, normalized IOC, STIX store, ATT&CK mapping, campaign correlation and rule-generation modules.</div></div></article></main>;
}

export function IntelligenceWorkspace({ view }: { view: IntelligenceView }) {
  const component = useMemo(() => ({ confidence: <ConfidenceFeed/>, attack: <AttackHeatmap/>, campaigns: <CampaignGraph/>, review: <ReviewQueue/>, report: <DownloadableWeeklyReport/>, falseflag: <FalseFlagReview/> })[view], [view]);
  return component;
}

function DownloadableWeeklyReport() {
  const r = DEMO_WEEKLY_REPORT;
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="Executive intelligence" title="Latest weekly report" description="One briefing tying collection, analysis, ATT&CK mapping, campaigns and detection output together."/><article className="overflow-hidden rounded-[24px] border border-[#e5eae7] bg-white shadow-[0_20px_50px_rgba(31,52,40,0.06)]"><header className="bg-[#102f23] p-6 text-white sm:p-8"><div className="flex flex-col justify-between gap-5 sm:flex-row"><div><p className="text-[9px] font-semibold uppercase tracking-[0.18em] text-[#70d7a6]">RedTraces AI · Weekly brief</p><h2 className="mt-3 text-[27px] font-semibold">{r.title}</h2><p className="mt-2 text-[10px] text-white/55">Reporting period: {r.period} · Generated {relativeTime(r.generated_at)}</p></div><button onClick={() => window.print()} title="Choose Save as PDF in the print dialog" className="inline-flex h-fit items-center justify-center gap-2 rounded-xl bg-white px-4 py-2.5 text-[9px] font-semibold text-[#102f23]"><Download size={13}/> Save report as PDF</button></div></header><div className="p-6 sm:p-8"><div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">{Object.entries(r.metrics).map(([label,value]) => <div key={label} className="rounded-xl bg-[#f5f8f6] p-3"><b className="text-[19px]">{value}</b><p className="mt-1 text-[8px] capitalize text-[#87958d]">{label.replace("_"," ")}</p></div>)}</div><section className="mt-7 rounded-[18px] border-l-4 border-[#167449] bg-[#f3faf6] p-5"><p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-[#167449]">Executive summary</p><p className="mt-3 text-[11px] leading-6 text-[#536259]">{r.executive_summary}</p></section><div className="mt-7 grid gap-6 lg:grid-cols-2"><section><h3 className="flex items-center gap-2 text-[12px] font-semibold"><AlertTriangle size={15} className="text-[#c46b16]"/> Key findings</h3><div className="mt-3 space-y-2">{r.findings.map((f,i)=><div key={f} className="flex gap-3 rounded-xl border border-[#edf0ee] p-3"><span className="font-mono text-[9px] font-semibold text-[#167449]">0{i+1}</span><p className="text-[10px] leading-5 text-[#65746c]">{f}</p></div>)}</div></section><section><h3 className="flex items-center gap-2 text-[12px] font-semibold"><ShieldCheck size={15} className="text-[#167449]"/> Recommended actions</h3><div className="mt-3 space-y-2">{r.recommendations.map(f=><div key={f} className="flex gap-3 rounded-xl border border-[#edf0ee] p-3"><CheckCircle2 size={14} className="mt-0.5 shrink-0 text-[#167449]"/><p className="text-[10px] leading-5 text-[#65746c]">{f}</p></div>)}</div></section></div></div></article></main>;
}

export function ManualRuleBuilder() {
  const [format, setFormat] = useState<"Sigma" | "YARA">("Sigma");
  const [title, setTitle] = useState("Block confirmed NightJackal infrastructure");
  const [indicator, setIndicator] = useState("203.0.113.77");
  const [generated, setGenerated] = useState<Array<{ title: string; format: "Sigma" | "YARA"; content: string }>>([]);
  const build = () => {
    if (!title.trim() || !indicator.trim()) return;
    const content = format === "Sigma" ? `title: ${title}\nid: ${crypto.randomUUID()}\nstatus: experimental\nlogsource:\n  category: firewall\ndetection:\n  selection:\n    destination.ip:\n      - ${indicator}\n  condition: selection\nlevel: high\n` : `// V1 hash rule; extend with strings and byte patterns.\nrule ${title.replace(/[^A-Za-z0-9_]/g, "_")} {\n  meta:\n    description = "Generated in RedTraces AI"\n  condition:\n    hash.sha256(0, filesize) == "${indicator}"\n}\n`;
    setGenerated(current => [{ title, format, content }, ...current]);
  };
  return <section className="mb-3 rounded-[22px] border border-[#dcebe3] bg-[#f3faf6] p-5"><div className="flex flex-col justify-between gap-3 sm:flex-row"><div><p className="text-[9px] font-semibold uppercase tracking-[0.14em] text-[#167449]">Manual authoring</p><h2 className="mt-1 text-[15px] font-semibold">Create a detection rule</h2></div><span className="text-[9px] text-[#789086]">Demo builder · downloadable output</span></div><div className="mt-4 grid gap-2 lg:grid-cols-[110px_1fr_1fr_auto]"><select value={format} onChange={e => setFormat(e.target.value as "Sigma" | "YARA")} className="rounded-xl border border-[#dfe6e2] bg-white px-3 py-2.5 text-[10px]"><option>Sigma</option><option>YARA</option></select><input value={title} onChange={e => setTitle(e.target.value)} aria-label="Rule title" className="rounded-xl border border-[#dfe6e2] bg-white px-3 py-2.5 text-[10px]"/><input value={indicator} onChange={e => setIndicator(e.target.value)} aria-label="IOC value" className="rounded-xl border border-[#dfe6e2] bg-white px-3 py-2.5 font-mono text-[10px]"/><button onClick={build} className="rounded-xl bg-[#167449] px-4 py-2.5 text-[9px] font-semibold text-white">Generate rule</button></div>{generated.length > 0 && <div className="mt-4 space-y-2">{generated.map((rule,index)=><div key={`${rule.title}-${index}`} className="flex items-center gap-3 rounded-xl border border-[#e2e9e5] bg-white p-3"><FileText size={15} className="text-[#167449]"/><div className="min-w-0 flex-1"><p className="truncate text-[10px] font-semibold">{rule.title}</p><p className="text-[8px] text-[#91a098]">{rule.format} · generated just now</p></div><button onClick={() => downloadText(`${rule.title.replace(/[^A-Za-z0-9_-]/g,"_")}.${rule.format === "Sigma" ? "yml" : "yar"}`,rule.content)} className="inline-flex items-center gap-1 rounded-lg border border-[#dfe6e2] px-3 py-2 text-[8px] font-semibold"><Download size={11}/> Download</button></div>)}</div>}</section>;
}

export function SettingsWorkspace() {
  const [compact,setCompact] = useState(() => localStorage.getItem("rt-compact") === "true");
  const [animate,setAnimate] = useState(() => localStorage.getItem("rt-animate") !== "false");
  const [refresh,setRefresh] = useState(() => localStorage.getItem("rt-refresh") || "15");
  const [saved,setSaved] = useState(false);
  const save = () => { localStorage.setItem("rt-compact",String(compact)); localStorage.setItem("rt-animate",String(animate)); localStorage.setItem("rt-refresh",refresh); setSaved(true); window.setTimeout(()=>setSaved(false),1800); };
  return <main className="px-1 pb-3 pt-6 sm:px-2"><Header eyebrow="Workspace preferences" title="Settings" description="Configure the local dashboard demonstration without changing collector credentials."/><div className="grid gap-3 xl:grid-cols-[1fr_320px]"><section className="rounded-[22px] border border-[#edf0ee] bg-white p-6"><h2 className="text-[13px] font-semibold">Display and feed</h2><label className="mt-5 flex items-center justify-between border-b border-[#edf0ee] pb-4"><span><b className="block text-[10px]">Compact signal cards</b><small className="text-[9px] text-[#91a098]">Show more intelligence rows</small></span><input type="checkbox" checked={compact} onChange={e=>setCompact(e.target.checked)} className="h-4 w-4 accent-[#167449]"/></label><label className="flex items-center justify-between border-b border-[#edf0ee] py-4"><span><b className="block text-[10px]">Insert animations</b><small className="text-[9px] text-[#91a098]">Animate new live signals</small></span><input type="checkbox" checked={animate} onChange={e=>setAnimate(e.target.checked)} className="h-4 w-4 accent-[#167449]"/></label><label className="mt-4 block text-[9px] font-semibold text-[#65746c]">Refresh interval<select value={refresh} onChange={e=>setRefresh(e.target.value)} className="mt-2 block w-full rounded-xl border border-[#dfe6e2] bg-white px-3 py-3 text-[10px]"><option value="5">Every 5 seconds</option><option value="15">Every 15 seconds</option><option value="30">Every 30 seconds</option></select></label><button onClick={save} className="mt-5 rounded-xl bg-[#167449] px-5 py-2.5 text-[9px] font-semibold text-white">{saved ? "Preferences saved" : "Save preferences"}</button></section><aside className="rounded-[22px] bg-[#102f23] p-6 text-white"><p className="text-[9px] uppercase tracking-[0.14em] text-white/50">Environment</p><h2 className="mt-2 text-[20px] font-semibold">Demo mode active</h2><p className="mt-3 text-[10px] leading-5 text-white/60">All modules use safe synthetic data. Collector API keys are not needed for this presentation mode.</p><div className="mt-5 rounded-xl bg-white/10 p-4 font-mono text-[9px] text-white/70">VITE_DEMO_MODE=true</div></aside></div></main>;
}
