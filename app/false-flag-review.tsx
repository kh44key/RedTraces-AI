"use client";

import { useEffect, useState, type FormEvent } from "react";

type Profile = { attack_id: string; name: string; associated_names: string[]; techniques: string[]; technique_count: number; source_url: string; domains?: string[]; technique_evidence: { id: string; name: string; url: string; reported_behavior: string }[] };
type Catalog = { version: string; source: string; source_url: string; license: string; selection_rule: string; ranking_caveat: string; retrieved_at_utc: string; profiles: Profile[] };
type CaseRecord = { id: string; title: string; incident_period: string; case_type: string; status: string; claimed_or_implied_actor: string; public_assessment: string; summary: string; evidence_dimensions: string[]; caveat: string; sources: { title: string; url: string; source_type: string; supports: string }[] };
type SourceQuality = "government" | "peer_reviewed" | "vendor_research" | "reputable_media" | "unverified";
type EvidenceRecord = { technique_id: string; source_url: string; source_title: string; evidence_excerpt: string; source_quality: SourceQuality; observed_date: string; added_by?: { id: string; username: string }; added_at_utc?: string };
type RankedProfile = { attack_id: string; name: string; source_url: string; profile_technique_count: number; matched_techniques: string[]; matched_count: number; observed_coverage_percent: number; weighted_observed_overlap_percent: number };
type Comparison = { claimed_profile: RankedProfile | null; claimed_profile_unmapped: boolean; ranked_profiles: RankedProfile[]; other_profile_overlaps: RankedProfile[]; observed_technique_count: number; evidence_record_count: number; source_quality_percent: number; recency_percent: number; distinct_source_hosts: number; top_candidate_margin_points: number | null; disposition: string; interpretation: string; limitations: string[]; score_is_probability: false; catalog_version: string; catalog_retrieved_at_utc: string };
type AptUser = { id: string; username: string; role: "analyst" | "reviewer" | "admin" };
type AptCase = { id: string; title: string; status: string; claimed_attack_id: string | null; observed_techniques: string[]; evidence_records: EvidenceRecord[]; comparison: Comparison; catalog_version: string; catalog_retrieved_at: string; created_by: string; created_at: string; review_decision: string | null; review_note: string | null; reviewed_by: string | null; reviewed_at: string | null; independently_labeled_group_id: string | null; independent_label_source_url: string | null; case_family: string | null; evaluation_split: string | null };
type EvaluationReport = { status: string; metrics_are_not_calibrated: boolean; warning: string; reports_by_catalog_version: { catalog_version: string; independent_test_cases: number; case_families: number; top1_recall: number | null; top3_recall: number | null; top10_recall: number | null; precision_at_3: number | null; mean_reciprocal_rank: number | null; abstention_rate: number | null; errors: { case_id: string; case_family: string; label: string; predicted_top1: string | null; rank: number | null; abstained: boolean }[] }[] };
type AuditEvent = { id: string; event_type: string; actor_id: string | null; payload: Record<string, unknown>; created_at: string; previous_hash: string; event_hash: string };

type ApiError = Error & { status?: number };
const API_BASE = (import.meta.env.VITE_REDTRACES_API_URL || "http://localhost:8200").replace(/\/$/, "");
const qualityLabel: Record<SourceQuality, string> = { government: "Government / primary", peer_reviewed: "Peer-reviewed research", vendor_research: "Vendor threat research", reputable_media: "Reputable media", unverified: "Unverified / analyst lead" };
const emptyEvidence = (): EvidenceRecord => ({ technique_id: "", source_url: "", source_title: "", evidence_excerpt: "", source_quality: "vendor_research", observed_date: "" });

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
  });
  const payload = await response.json().catch(() => ({})) as { detail?: string };
  if (!response.ok) {
    const error = new Error(payload.detail || `API request failed (${response.status})`) as ApiError;
    error.status = response.status;
    throw error;
  }
  return payload as T;
}

function ErrorMessage({ children }: { children: string }) { return <p className="rt-ff-error" role="alert">{children}</p>; }

export default function FalseFlagReview() {
  const [user, setUser] = useState<AptUser | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [casebook, setCasebook] = useState<CaseRecord[]>([]);
  const [cases, setCases] = useState<AptCase[]>([]);
  const [evaluation, setEvaluation] = useState<EvaluationReport | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [auditVerification, setAuditVerification] = useState("");
  const [selectedCase, setSelectedCase] = useState<AptCase | null>(null);
  const [claimedId, setClaimedId] = useState("");
  const [evidence, setEvidence] = useState<EvidenceRecord[]>([emptyEvidence()]);
  const [title, setTitle] = useState("");
  const [reviewDecision, setReviewDecision] = useState("inconclusive");
  const [reviewStatus, setReviewStatus] = useState("in_review");
  const [reviewNote, setReviewNote] = useState("");
  const [labelGroup, setLabelGroup] = useState("");
  const [labelSource, setLabelSource] = useState("");
  const [caseFamily, setCaseFamily] = useState("");
  const [evaluationSplit, setEvaluationSplit] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refreshWorkspace = async () => {
    const [nextCatalog, nextCases, nextCasebook, nextEvaluation] = await Promise.all([
      apiRequest<Catalog>("/api/intelligence/apt/groups"),
      apiRequest<{ items: AptCase[] }>("/api/intelligence/apt/cases"),
      apiRequest<{ items: CaseRecord[] }>("/api/intelligence/false-flag/cases"),
      apiRequest<EvaluationReport>("/api/intelligence/apt/evaluation"),
    ]);
    setCatalog(nextCatalog);
    setCases(nextCases.items);
    setCasebook(nextCasebook.items);
    setEvaluation(nextEvaluation);
  };

  useEffect(() => {
    let active = true;
    void apiRequest<AptUser>("/api/intelligence/apt/auth/me")
      .then(async (profile) => {
        if (!active) return;
        setUser(profile);
        await refreshWorkspace();
      })
      .catch((reason: ApiError) => {
        if (!active) return;
        if (reason.status !== 401) setError(reason.message || "The API is unavailable.");
      })
      .finally(() => { if (active) setAuthLoading(false); });
    return () => { active = false; };
  }, []);

  const updateEvidence = (index: number, field: keyof EvidenceRecord, value: string) => setEvidence((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, [field]: value } : row));

  const compare = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError(""); setSelectedCase(null); setAuditEvents([]);
    try {
      const records = evidence.filter((item) => Object.values(item).some(Boolean));
      if (records.length === 0 || records.length > 100 || records.some((item) => Object.values(item).some((value) => !value))) {
        throw new Error("Complete every evidence field for each row, or remove unused rows.");
      }
      const response = await apiRequest<AptCase>("/api/intelligence/apt/cases", {
        method: "POST",
        body: JSON.stringify({ title: title.trim() || `APT review · ${new Date().toISOString().slice(0, 10)}`, claimed_attack_id: claimedId || null, evidence_records: records }),
      });
      setSelectedCase(response); setCases((items) => [response, ...items.filter((item) => item.id !== response.id)]);
      setTitle("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Case comparison failed"); }
    finally { setBusy(false); }
  };

  const openCase = async (id: string) => {
    try {
      const item = await apiRequest<AptCase>(`/api/intelligence/apt/cases/${id}`);
      setSelectedCase(item); setError("");
      setReviewDecision(item.review_decision || "inconclusive");
      setReviewStatus(item.status === "closed" ? "closed" : "in_review");
      setReviewNote(item.review_note || "");
      setLabelGroup(item.independently_labeled_group_id || "");
      setLabelSource(item.independent_label_source_url || "");
      setCaseFamily(item.case_family || "");
      setEvaluationSplit(item.evaluation_split || "");
      if (user && user.role !== "analyst") {
        const audit = await apiRequest<{ items: AuditEvent[] }>(`/api/intelligence/apt/cases/${id}/audit`);
        setAuditEvents(audit.items);
      } else setAuditEvents([]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load case"); }
  };

  const verifyAudit = async () => {
    try {
      const result = await apiRequest<{ verified: boolean; event_count: number; first_invalid_event?: number }>("/api/intelligence/apt/audit/verify");
      setAuditVerification(result.verified ? `Verified ${result.event_count} chained events` : `Integrity check failed at event ${result.first_invalid_event}`);
    } catch (reason) { setAuditVerification(reason instanceof Error ? reason.message : "Audit check failed"); }
  };

  const submitReview = async () => {
    if (!selectedCase) return;
    setError(""); setBusy(true);
    try {
      const hasLabel = Boolean(labelGroup || labelSource || caseFamily || evaluationSplit);
      const updated = await apiRequest<AptCase>(`/api/intelligence/apt/cases/${selectedCase.id}/review`, {
        method: "POST",
        body: JSON.stringify({
          decision: reviewDecision, status: reviewStatus, note: reviewNote,
          ...(hasLabel ? { independently_labeled_group_id: labelGroup, independent_label_source_url: labelSource, case_family: caseFamily, evaluation_split: evaluationSplit } : {}),
        }),
      });
      setSelectedCase(updated); setCases((items) => items.map((item) => item.id === updated.id ? updated : item));
      setEvaluation(await apiRequest<EvaluationReport>("/api/intelligence/apt/evaluation"));
      const audit = await apiRequest<{ items: AuditEvent[] }>(`/api/intelligence/apt/cases/${updated.id}/audit`);
      setAuditEvents(audit.items);
      setReviewNote("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Review submission failed"); }
    finally { setBusy(false); }
  };

  const exportAssessment = () => {
    if (!selectedCase) return;
    const blob = new Blob([JSON.stringify({ schema_version: "redtraces-apt-review/2.0", exported_at: new Date().toISOString(), case: selectedCase, reviewer_audit_events: auditEvents }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob); const anchor = document.createElement("a");
    anchor.href = url; anchor.download = `redtraces-apt-review-${selectedCase.id}.json`; anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  if (authLoading) return <section className="rt-panel rt-ff-panel" role="status">Connecting to the protected APT review service…</section>;
  if (!user) return <section className="rt-panel rt-ff-panel" role="status"><h2>Connecting to APT review</h2><p className="rt-ff-case-intro">{error || "The local APT service has not returned an analyst profile yet. Check that the API is running."}</p></section>;
  if (!catalog || !evaluation) return <section className="rt-panel rt-ff-panel" role="status" aria-live="polite"><h2>Loading protected APT workspace</h2>{error && <ErrorMessage>{error}</ErrorMessage>}</section>;

  const comparison = selectedCase?.comparison || null;
  const chosen = catalog.profiles.find((item) => item.attack_id === claimedId);
  const testSummary = evaluation.reports_by_catalog_version.reduce((acc, item) => ({ n: acc.n + item.independent_test_cases, top1: acc.top1 + (item.top1_recall ?? 0) * item.independent_test_cases, top3: acc.top3 + (item.top3_recall ?? 0) * item.independent_test_cases, mrr: acc.mrr + (item.mean_reciprocal_rank ?? 0) * item.independent_test_cases, abstain: acc.abstain + (item.abstention_rate ?? 0) * item.independent_test_cases }), { n: 0, top1: 0, top3: 0, mrr: 0, abstain: 0 });

  return <div className="rt-ff-workspace">
    <section className="rt-panel rt-ff-intro">
      <div className="rt-ff-heading"><div><span className="rt-eyebrow">Evidence-led analyst review · {catalog.version}</span><h2>APT claim consistency</h2></div><div className="rt-ff-heading-actions"><span className="rt-ff-status">{user.username} · {user.role} · local workspace</span></div></div>
      <p>Compare incident techniques supported by cited evidence with public ATT&amp;CK behavior profiles. Results are retrieval candidates for analyst review—not actor attribution, confidence of guilt, or an automated blocking signal.</p>
      <div className="rt-ff-callout"><b>Guardrail:</b> every technique needs its own source passage. The service abstains from candidate ranking below three distinct TTPs or when no mapped profile overlaps.</div>
    </section>

    <section className="rt-panel rt-ff-panel">
      <div className="rt-ff-heading"><div><span className="rt-eyebrow">Pinned public behavior reference</span><h3>ATT&amp;CK group profiles</h3></div><span className="rt-pill">{catalog.profiles.length} groups · {catalog.profiles.filter((item) => item.techniques.length > 0).length} mapped</span></div>
      <div className="rt-ff-source-note">{catalog.source} · {catalog.license} · Snapshot {catalog.retrieved_at_utc.slice(0, 10)} · <a href={catalog.source_url} target="_blank" rel="noreferrer">MITRE source ↗</a><br />{catalog.selection_rule} {catalog.ranking_caveat}</div>
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <form className="rt-ff-form" onSubmit={compare}>
        <label>Group claimed by the source (optional)
          <select value={claimedId} onChange={(event) => setClaimedId(event.target.value)}><option value="">No claim — rank all mapped profiles</option>{catalog.profiles.map((item) => <option key={item.attack_id} value={item.attack_id}>{item.name} · {item.attack_id}{item.techniques.length === 0 ? " · lookup only, no mapped TTPs" : ""}</option>)}</select>
        </label>
        <label>Case title<input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Incident or investigation reference" maxLength={240} /></label>
        <div className="rt-ff-wide rt-ff-evidence-block">
          <div className="rt-ff-heading"><div><h4>Source-linked technique evidence</h4><small>Each row is persisted with its citation, exact supporting passage, source tier and observation date.</small></div><button type="button" className="rt-btn" onClick={() => setEvidence((rows) => [...rows, emptyEvidence()])}>+ Add evidence row</button></div>
          <div className="rt-ff-evidence-list">{evidence.map((record, index) => <div className="rt-ff-evidence-row rt-ff-evidence-row-expanded" key={index}>
            <label>ATT&amp;CK technique ID<input value={record.technique_id} onChange={(event) => updateEvidence(index, "technique_id", event.target.value)} placeholder="T1059.001" /></label>
            <label>Report URL<input type="url" value={record.source_url} onChange={(event) => updateEvidence(index, "source_url", event.target.value)} placeholder="https://report.example/incident" /></label>
            <label>Source title<input value={record.source_title} onChange={(event) => updateEvidence(index, "source_title", event.target.value)} placeholder="Report / advisory name" /></label>
            <label>Source tier<select value={record.source_quality} onChange={(event) => updateEvidence(index, "source_quality", event.target.value)}>{(Object.keys(qualityLabel) as SourceQuality[]).map((quality) => <option key={quality} value={quality}>{qualityLabel[quality]}</option>)}</select></label>
            <label>Observed date<input type="date" value={record.observed_date} onChange={(event) => updateEvidence(index, "observed_date", event.target.value)} /></label>
            <label className="rt-ff-evidence-excerpt">Supporting passage<textarea value={record.evidence_excerpt} onChange={(event) => updateEvidence(index, "evidence_excerpt", event.target.value)} placeholder="Paste the short report passage supporting this technique mapping" maxLength={1200} rows={3} /></label>
            <button type="button" className="rt-btn rt-ff-remove" aria-label={`Remove evidence row ${index + 1}`} disabled={evidence.length === 1} onClick={() => setEvidence((rows) => rows.filter((_, rowIndex) => rowIndex !== index))}>Remove</button>
          </div>)}</div>
          <small className="rt-ff-profile-hint">Citations are format-checked, not fetched or independently authenticated. Source tiers and evidence mapping still require analyst verification. Repeated reports do not automatically imply independent corroboration.</small>
        </div>
        {chosen && <div className="rt-ff-profile-detail"><p className="rt-ff-profile-hint">{chosen.techniques.length ? `This profile contains ${chosen.technique_count} public technique associations.` : "Lookup-only profile: no public TTP mapping is available for scoring."} <a href={chosen.source_url} target="_blank" rel="noreferrer">Open source profile ↗</a></p>{chosen.technique_evidence.length > 0 && <details><summary>Inspect reported behaviors and citations</summary><div className="rt-ff-techniques">{chosen.technique_evidence.map((item) => <article key={item.id}><a href={item.url} target="_blank" rel="noreferrer"><b>{item.id}</b> · {item.name} ↗</a><p>{item.reported_behavior}</p></article>)}</div></details>}</div>}
        <button className="rt-btn rt-primary" disabled={busy}>{busy ? "Saving and comparing…" : "Create auditable comparison case"}<span aria-hidden="true"> →</span></button>
      </form>
    </section>

    <section className="rt-panel rt-ff-panel">
      <div className="rt-ff-heading"><div><span className="rt-eyebrow">Durable case history · reviewer workflow</span><h3>APT review cases</h3></div><span className="rt-pill">{cases.length} stored</span></div>
      {cases.length ? <div className="rt-ff-case-list">{cases.map((item) => <button type="button" key={item.id} className={`rt-ff-case-row${selectedCase?.id === item.id ? " is-selected" : ""}`} onClick={() => void openCase(item.id)}><span><b>{item.title}</b><small>{item.claimed_attack_id || "No claim"} · {item.observed_techniques.length} TTPs · {item.catalog_version} · {item.status}</small></span><span>{item.review_decision || "Awaiting review"}</span></button>)}</div> : <p className="rt-ff-case-intro">No cases have been saved yet. Comparisons are persisted by the API, not browser storage.</p>}
    </section>

    {selectedCase && comparison && <section className="rt-panel rt-ff-panel" aria-live="polite" aria-label="APT profile comparison results">
      <div className="rt-ff-heading"><div><span className="rt-eyebrow">{selectedCase.title} · {comparison.catalog_version}</span><h3>Candidate profile ranking</h3></div><div className="rt-ff-heading-actions"><span className="rt-ff-status">{comparison.disposition.replaceAll("_", " ")}</span><button type="button" className="rt-btn" onClick={exportAssessment}>Export case JSON</button></div></div>
      <div className="rt-ff-metrics">
        <article><small>Top candidate</small><b>{comparison.ranked_profiles[0]?.name || "No documented overlap"}</b><span>{comparison.ranked_profiles[0]?.attack_id || "No profile match"}</span></article>
        <article><small>Weighted overlap</small><b>{comparison.ranked_profiles[0]?.weighted_observed_overlap_percent ?? 0}%</b><span>Similarity measure · not probability</span></article>
        <article><small>Evidence set</small><b>{comparison.observed_technique_count} TTPs</b><span>{comparison.evidence_record_count} cited evidence records</span></article>
        <article><small>Source quality / recency</small><b>{comparison.source_quality_percent}% / {comparison.recency_percent}%</b><span>Heuristic summaries · analyst-selected tiers</span></article>
        <article><small>Source hosts</small><b>{comparison.distinct_source_hosts}</b><span>Host count only; independence is not inferred</span></article>
        <article><small>Top-two margin</small><b>{comparison.top_candidate_margin_points === null ? "—" : `${comparison.top_candidate_margin_points} pts`}</b><span>Descriptive separation only</span></article>
      </div>
      {comparison.claimed_profile && <div className="rt-ff-callout"><b>Claim consistency:</b> {comparison.claimed_profile.name} ({comparison.claimed_profile.attack_id}) has {comparison.claimed_profile.weighted_observed_overlap_percent}% weighted overlap across {comparison.claimed_profile.matched_count}/{comparison.observed_technique_count} observed techniques. This does not prove or disprove attribution.</div>}
      {comparison.claimed_profile_unmapped && <div className="rt-ff-callout">The claimed profile has no mapped public techniques in this catalog snapshot. Its lack of overlap is not evidence against that group.</div>}
      <h4>Ranked profiles <small>· documented behavior overlap, not likely operators</small></h4>
      {comparison.ranked_profiles.length ? <div className="rt-ff-alternatives">{comparison.ranked_profiles.map((item, index) => <a key={item.attack_id} href={item.source_url} target="_blank" rel="noreferrer"><b>#{index + 1} {item.name}</b><span>{item.attack_id} · {item.weighted_observed_overlap_percent}% weighted overlap · {item.matched_count}/{comparison.observed_technique_count} techniques · {item.profile_technique_count} reported TTPs ↗</span><small>Matched: {item.matched_techniques.join(", ")}</small></a>)}</div> : <p className="rt-ff-callout">No candidates are presented. Keep the conclusion unknown; do not force an attribution.</p>}
      <p className="rt-ff-callout">{comparison.interpretation}</p>
      <ul className="rt-ff-limits">{comparison.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
      {user.role !== "analyst" && selectedCase.created_by !== user.id && <div className="rt-ff-review-box">
        <h4>Independent reviewer decision</h4><p className="rt-ff-profile-hint">Review only from cited evidence. Another user must review; analysts cannot approve their own cases.</p>
        <div className="rt-ff-validation-form">
          <label>Decision<select value={reviewDecision} onChange={(event) => setReviewDecision(event.target.value)}><option value="inconclusive">Inconclusive</option><option value="accepted_for_triage">Accept for analyst triage</option><option value="rejected">Reject this mapping</option></select></label>
          <label>Case status<select value={reviewStatus} onChange={(event) => setReviewStatus(event.target.value)}><option value="in_review">In review</option><option value="closed">Closed</option></select></label>
          <label className="rt-ff-validation-wide">Reviewer rationale<textarea value={reviewNote} onChange={(event) => setReviewNote(event.target.value)} rows={3} minLength={10} maxLength={2000} placeholder="Explain the review decision and uncertainty" /></label>
          <h4 className="rt-ff-validation-wide">Optional independent benchmark label</h4>
          <label>Independently established group<select value={labelGroup} onChange={(event) => setLabelGroup(event.target.value)}><option value="">No benchmark label</option>{catalog.profiles.filter((item) => item.techniques.length > 0).map((item) => <option key={item.attack_id} value={item.attack_id}>{item.name} · {item.attack_id}</option>)}</select></label>
          <label>Case family / campaign<input value={caseFamily} onChange={(event) => setCaseFamily(event.target.value)} placeholder="Stable campaign-family key" /></label>
          <label className="rt-ff-validation-wide">Independent label source<input type="url" value={labelSource} onChange={(event) => setLabelSource(event.target.value)} placeholder="Independent public attribution report" /></label>
          <label>Evaluation split<select value={evaluationSplit} onChange={(event) => setEvaluationSplit(event.target.value)}><option value="">Not in benchmark</option><option value="development">Development</option><option value="test">Blind test</option></select></label>
          <p className="rt-ff-profile-hint rt-ff-validation-wide">Benchmark fields must be entered together. The server prevents the same campaign family from crossing development and test splits.</p>
          <button type="button" className="rt-btn rt-primary" disabled={busy || reviewNote.trim().length < 10} onClick={() => void submitReview()}>{busy ? "Saving review…" : "Submit reviewer decision"}</button>
        </div>
      </div>}
      {user.role !== "analyst" && selectedCase.created_by === user.id && <p className="rt-ff-callout">Independent review is disabled for your own case. Sign in with a separate reviewer account to meet separation of duties.</p>}
      {user.role !== "analyst" && <div className="rt-ff-audit-tools"><button type="button" className="rt-btn" onClick={() => void verifyAudit()}>Verify audit chain</button><span>{auditVerification}</span>{auditEvents.length > 0 && <details><summary>Case audit history ({auditEvents.length})</summary>{auditEvents.map((event) => <article key={event.id}><b>{event.event_type}</b><span>{event.created_at} · {event.actor_id || "system"}</span><code>{event.event_hash}</code></article>)}</details>}</div>}
    </section>}

    <section className="rt-panel rt-ff-panel">
      <div className="rt-ff-heading"><div><span className="rt-eyebrow">Independent evaluation · server-side benchmark</span><h3>Blind-test retrieval metrics</h3></div><span className="rt-pill">{testSummary.n} labeled test cases</span></div>
      <div className="rt-ff-metrics">
        <article><small>Top-1 recall</small><b>{testSummary.n ? `${Math.round(100 * testSummary.top1 / testSummary.n)}%` : "—"}</b><span>Known group ranked first</span></article>
        <article><small>Top-3 recall</small><b>{testSummary.n ? `${Math.round(100 * testSummary.top3 / testSummary.n)}%` : "—"}</b><span>Known group appears in top 3</span></article>
        <article><small>Mean reciprocal rank</small><b>{testSummary.n ? (testSummary.mrr / testSummary.n).toFixed(2) : "—"}</b><span>Per catalog version; higher is better</span></article>
        <article><small>Precision@3</small><b>{testSummary.n ? `${Math.round(100 * evaluation.reports_by_catalog_version.reduce((sum, item) => sum + (item.precision_at_3 ?? 0) * item.independent_test_cases, 0) / testSummary.n)}%` : "—"}</b><span>One independent label per case</span></article>
        <article><small>Abstention rate</small><b>{testSummary.n ? `${Math.round(100 * testSummary.abstain / testSummary.n)}%` : "—"}</b><span>Unknown/insufficient cases remain explicit</span></article>
      </div>
      {evaluation.reports_by_catalog_version.flatMap((report) => report.errors).length > 0 && <details className="rt-ff-eval-errors"><summary>Inspect test errors</summary><div>{evaluation.reports_by_catalog_version.flatMap((report) => report.errors).map((item) => <p key={item.case_id}>{item.case_family}: expected {item.label}; top candidate {item.predicted_top1 || "none"}; rank {item.rank ?? "not in top 10"}{item.abstained ? " · abstained" : ""}</p>)}</div></details>}
      <p className="rt-ff-callout"><b>{evaluation.status.replaceAll("_", " ")}.</b> {evaluation.warning} Metrics are descriptive and not calibrated accuracy.</p>
    </section>

    <section className="rt-panel rt-ff-panel">
      <div className="rt-ff-heading"><div><span className="rt-eyebrow">Research casebook · public sources</span><h3>Historical deception and contested-claim cases</h3></div><span className="rt-pill">{casebook.length} curated cases</span></div>
      <p className="rt-ff-case-intro">These cases separate a public claim, later assessment, and unresolved caveats. They illustrate attribution uncertainty; they are not a balanced detector benchmark.</p>
      <div className="rt-ff-cases">{casebook.map((item) => <article key={item.id}><div className="rt-ff-heading"><div><h4>{item.title}</h4><small>{item.incident_period} · {item.case_type}</small></div><span className="rt-ff-status">{item.status}</span></div><p>{item.summary}</p><div className="rt-ff-claim"><b>Claim / implied actor:</b> {item.claimed_or_implied_actor}<br/><b>Public assessment:</b> {item.public_assessment}</div><p className="rt-ff-caveat"><b>Caveat:</b> {item.caveat}</p><div className="rt-ff-links">{item.sources.map((source) => <a key={source.url} href={source.url} target="_blank" rel="noreferrer" title={source.supports}>{source.title} ↗</a>)}</div></article>)}</div>
    </section>
  </div>;
}
