"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import "./darkweb-claims.css";

const API = (import.meta.env.VITE_REDTRACES_API_URL || "http://localhost:8200").replace(/\/$/, "");
const outcomes = [
  ["corroborated", "Corroborated"],
  ["plausible_but_unverified", "Plausible but unverified"],
  ["likely_recycled_or_inconsistent", "Likely recycled / inconsistent"],
  ["inconclusive", "Inconclusive"],
] as const;
type Outcome = (typeof outcomes)[number][0];
type Claim = {
  id: string; claim_summary: string; source_name: string; source_reference: string;
  observed_at: string; provenance_notes: string; source_quality: string;
  independent_corroboration_count: number; corroboration_references: string[]; internal_consistency: string;
  recency_assessment: string; outcome: Outcome; review_status: "pending" | "reviewed";
  review_note: string | null; evaluation_split: string | null; independent_label: Outcome | null;
  created_by_username: string | null; reviewed_by_username: string | null; independent_labeled_by_username: string | null;
};
type Eval = {
  status: string; independent_test_cases: number; case_families: number;
  outcome_agreement: number | null; false_positive_corroboration_calls: number;
  false_negative_corroboration_calls: number; warning: string;
};
const label = (value: string) => outcomes.find(([key]) => key === value)?.[1] ?? value.replaceAll("_", " ");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...init, credentials: "include",
    headers: { ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers },
  });
  const body = await response.json().catch(() => ({})) as { detail?: string };
  if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
  return body as T;
}

export default function DarkWebClaims() {
  const [claims, setClaims] = useState<Claim[]>([]);
  const [evaluation, setEvaluation] = useState<Eval | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reviewing, setReviewing] = useState("");
  const [labeling, setLabeling] = useState("");
  const [reviewOutcome, setReviewOutcome] = useState<Outcome>("inconclusive");
  const [reviewNote, setReviewNote] = useState("");
  const [labelOutcome, setLabelOutcome] = useState("");
  const [labelSource, setLabelSource] = useState("");
  const [split, setSplit] = useState<"development" | "test">("development");
  const [family, setFamily] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [claimData, evalData] = await Promise.all([
        request<{ items: Claim[] }>("/api/intelligence/darkweb/claims?limit=200"),
        request<Eval>("/api/intelligence/darkweb/evaluation"),
      ]);
      setClaims(claimData.items);
      setEvaluation(evalData);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load the claim-review service.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  async function addClaim(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    setSaving(true); setError(""); setNotice("");
    const form = new FormData(formElement);
    try {
      await request<Claim>("/api/intelligence/darkweb/claims", {
        method: "POST",
        body: JSON.stringify({
          claim_summary: form.get("summary"), source_name: form.get("source"),
          source_reference: form.get("reference"), observed_at: new Date(String(form.get("observed"))).toISOString(),
          provenance_notes: form.get("provenance"), source_quality: form.get("quality"),
          corroboration_references: String(form.get("corroboration_references") || "").split(/\r?\n/).map(value => value.trim()).filter(Boolean),
          internal_consistency: form.get("consistency"), recency_assessment: form.get("recency"),
        }),
      });
      formElement.reset();
      setNotice("Claim saved as inconclusive and pending analyst review.");
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Claim could not be saved.");
    } finally { setSaving(false); }
  }

  async function submitReview(event: FormEvent<HTMLFormElement>, claimId: string) {
    event.preventDefault(); setSaving(true); setError("");
    try {
      await request<Claim>(`/api/intelligence/darkweb/claims/${claimId}/review`, {
        method: "POST",
        body: JSON.stringify({ outcome: reviewOutcome, note: reviewNote }),
      });
      setReviewing(""); setReviewNote("");
      setNotice("Analyst review saved. No automatic breach confirmation is made.");
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Review could not be saved.");
    } finally { setSaving(false); }
  }

  async function submitIndependentLabel(event: FormEvent<HTMLFormElement>, claimId: string) {
    event.preventDefault(); setSaving(true); setError("");
    try {
      await request<Claim>(`/api/intelligence/darkweb/claims/${claimId}/benchmark-label`, {
        method: "POST", body: JSON.stringify({ independent_label: labelOutcome,
          independent_label_source: labelSource, evaluation_split: split, case_family: family }),
      });
      setLabeling(""); setLabelOutcome(""); setLabelSource(""); setFamily("");
      setNotice("Independent benchmark label saved by a separate reviewer.");
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Independent label could not be saved.");
    } finally { setSaving(false); }
  }

  return <section className="rt-dw-workflow" aria-labelledby="rt-dw-title">
    <header className="rt-dw-head">
      <div><span className="rt-dw-kicker">Evidence-led assessment</span><h2 id="rt-dw-title">Dark-web claim verification</h2>
        <p>A listing is an allegation, not proof of a breach. Record source metadata and public corroboration; keep exposed files and personal records out of this workspace.</p></div>
      <span className="rt-dw-badge">Human review required</span>
    </header>

    <div className="rt-dw-metrics">
      <div><small>Claims recorded</small><b>{claims.length}</b></div>
      <div><small>Awaiting review</small><b>{claims.filter(c => c.review_status === "pending").length}</b></div>
      <div><small>Independent test cases</small><b>{evaluation?.independent_test_cases ?? 0}</b></div>
      <div><small>False corroboration calls</small><b>{evaluation?.independent_test_cases ? evaluation.false_positive_corroboration_calls : "—"}</b></div>
    </div>

    <div className="rt-dw-grid">
      <form className="rt-dw-card" onSubmit={addClaim}>
        <h3>Record a claim</h3>
        <p>Use a short, redacted description and a public HTTPS report/reference. Do not paste leaked samples.</p>
        <label>Claim summary<textarea name="summary" minLength={10} maxLength={700} required placeholder="Example: A forum account claims it accessed a named organization; no sample is retained." /></label>
        <div className="rt-dw-two">
          <label>Claim source<input name="source" required maxLength={180} placeholder="Forum / publisher / report name" /></label>
          <label>Observed at<input name="observed" type="datetime-local" required /></label>
        </div>
        <label>Safe public evidence reference<input name="reference" type="url" required placeholder="https://… (public report, not an onion link)" /></label>
        <label>Provenance notes<textarea name="provenance" minLength={10} maxLength={1200} required placeholder="Who reported it, when, how the reference was obtained, and what is independently corroborated." /></label>
        <div className="rt-dw-three">
          <label>Source quality<select name="quality"><option value="unknown">Unknown</option><option value="claimant_only">Claimant only</option><option value="reputable_media">Reputable media</option><option value="independent_research">Independent research</option><option value="government">Government</option><option value="official_statement">Official statement</option></select></label>
          <label>Internal consistency<select name="consistency"><option value="unknown">Unknown</option><option value="consistent">Consistent</option><option value="inconsistent">Inconsistent</option></select></label>
          <label>Recency / recycling check<select name="recency"><option value="unknown">Unknown</option><option value="current">Appears current</option><option value="possibly_recycled">Possibly recycled</option><option value="old">Known old claim</option></select></label>
        </div>
        <label>Other public reporting references<textarea name="corroboration_references" placeholder="Optional: public HTTPS sources, one per line (not onion links)" /></label>
        <button className="rt-dw-submit" disabled={saving}>{saving ? "Saving…" : "Save for analyst review"}<span>→</span></button>
      </form>

      <div className="rt-dw-card rt-dw-guidance">
        <h3>Assessment rules</h3>
        <ol><li>Seek corroboration independent of the claimant and their screenshots.</li><li>Check whether the source is primary, dated, and traceable.</li><li>Compare details for internal consistency and signs of old/recycled material.</li><li>Keep only redacted summaries and safe references; never store exposed personal records.</li><li>Use cautious outcomes; only an analyst can record the reviewed assessment.</li></ol>
        <div className="rt-dw-outcomes">{outcomes.map(([key, title]) => <span key={key}>{title}</span>)}</div>
        <p className="rt-dw-warning">“Corroborated” means the claim is supported by the recorded evidence. It is not a legal finding or an automated declaration that a breach is confirmed.</p>
        {evaluation && <div className="rt-dw-eval"><b>Held-out evaluation</b><span>{evaluation.outcome_agreement === null ? "Not measurable yet" : `${Math.round(evaluation.outcome_agreement * 100)}% outcome agreement`}</span><small>{evaluation.warning}</small></div>}
      </div>
    </div>

    <div className="rt-dw-card rt-dw-records">
      <div className="rt-dw-record-head"><div><h3>Claim register</h3><p>Audit-trailed records; evidence content is not stored.</p></div><button type="button" onClick={() => void refresh()}>Refresh</button></div>
      {error && <p className="rt-dw-error" role="alert">{error}</p>}{notice && <p className="rt-dw-notice" role="status">{notice}</p>}
      {loading ? <p className="rt-dw-empty">Loading claim register…</p> : claims.length === 0 ? <p className="rt-dw-empty">No claims have been recorded yet. Add a cited, redacted claim to begin; the dashboard does not invent examples or label claims as live.</p> : <div className="rt-dw-list">{claims.map(claim => <article key={claim.id}>
        <div className="rt-dw-claim-top"><span className={`rt-dw-status ${claim.review_status}`}>{claim.review_status === "pending" ? "Pending review" : "Reviewed"}</span><span>{label(claim.outcome)}</span></div>
        <h4>{claim.claim_summary}</h4><p>{claim.source_name} · observed {new Date(claim.observed_at).toLocaleString()}</p>
        <p>Source quality: {label(claim.source_quality)} · other reporting hosts: {claim.independent_corroboration_count} (check independence) · consistency: {label(claim.internal_consistency)} · recency: {label(claim.recency_assessment)}</p>
        {claim.corroboration_references?.length > 0 && <p>Corroboration: {claim.corroboration_references.map((reference, index) => <span key={index + reference}>{index > 0 ? " · " : ""}<a href={reference} target="_blank" rel="noreferrer">Source {index + 1} ↗</a></span>)}</p>}
        <p>{claim.provenance_notes}</p><p>Added by {claim.created_by_username || "analyst"}{claim.reviewed_by_username ? ` · reviewed by ${claim.reviewed_by_username}` : ""}</p><a href={claim.source_reference} target="_blank" rel="noreferrer">Open public evidence reference ↗</a>
        {claim.review_status === "pending" && <div className="rt-dw-review"><button type="button" onClick={() => { setReviewing(reviewing === claim.id ? "" : claim.id); setReviewOutcome("inconclusive"); }}>Review claim</button>
          {reviewing === claim.id && <form onSubmit={event => void submitReview(event, claim.id)}>
            <label>Analyst outcome<select value={reviewOutcome} onChange={e => setReviewOutcome(e.target.value as Outcome)}>{outcomes.map(([key, title]) => <option key={key} value={key}>{title}</option>)}</select></label>
            <label>Review rationale<textarea required minLength={10} maxLength={1200} value={reviewNote} onChange={e => setReviewNote(e.target.value)} placeholder="Explain corroboration, provenance, consistency and recency findings." /></label>
            <button className="rt-dw-submit" disabled={saving}>{saving ? "Saving…" : "Save analyst review"}</button>
          </form>}</div>}
        {claim.review_status === "reviewed" && !claim.independent_label && <div className="rt-dw-review"><button type="button" onClick={() => setLabeling(labeling === claim.id ? "" : claim.id)}>Add independent evaluation label</button>
          {labeling === claim.id && <form onSubmit={event => void submitIndependentLabel(event, claim.id)}>
            <p>Must be completed by a different reviewer than both the submitter and assessing analyst.</p>
            <label>Independent reference outcome<select required value={labelOutcome} onChange={e => setLabelOutcome(e.target.value)}><option value="">Choose reference label</option>{outcomes.map(([key, title]) => <option key={key} value={key}>{title}</option>)}</select></label>
            <label>Campaign / incident family<input required value={family} onChange={e => setFamily(e.target.value)} placeholder="Stable family name for split isolation" /></label>
            <label>Independent label source<input required type="url" value={labelSource} onChange={e => setLabelSource(e.target.value)} placeholder="https://…" /></label>
            <label>Evaluation split<select value={split} onChange={e => setSplit(e.target.value as "development" | "test")}><option value="development">Development</option><option value="test">Held-out test</option></select></label>
            <button className="rt-dw-submit" disabled={saving}>{saving ? "Saving…" : "Save independent label"}</button>
          </form>}</div>}
        {claim.independent_label && <small className="rt-dw-gold">Independent benchmark label: {label(claim.independent_label)} · {claim.evaluation_split} split</small>}
      </article>)}</div>}
    </div>
  </section>;
}
