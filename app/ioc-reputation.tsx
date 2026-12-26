"use client";
import { useEffect, useState } from "react";

export default function IOCReputation({ api }: { api: string }) {
  const [kind, setKind] = useState("ip");
  const [value, setValue] = useState("");
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<any[]>([]);
  async function loadHistory() {
    try {
      const response = await fetch(`${api.replace(/\/$/, "")}/api/intelligence/ioc-reputation/history?limit=20`);
      if (response.ok) setHistory((await response.json()).items || []);
    } catch { /* Preserve existing display when API is unavailable. */ }
  }
  useEffect(() => { void loadHistory(); }, [api]);
  async function check(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setResult(null);
    try {
      const response = await fetch(`${api.replace(/\/$/, "")}/api/intelligence/ioc-reputation`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, value }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Lookup failed");
      setResult(body);
      await loadHistory();
    } catch (e) { setError(e instanceof Error ? e.message : "Lookup failed"); }
    finally { setBusy(false); }
  }
  return <section className="rt-panel" style={{ padding: 24, margin: "20px 0" }}>
    <h2>IOC trust evidence</h2>
    <p>On-demand cross-check with external providers. Submitting shares this observable with the configured providers; do not submit private or sensitive indicators.</p>
    <form onSubmit={check} style={{ display: "flex", gap: 12, flexWrap: "wrap", margin: "16px 0" }}>
      <select value={kind} onChange={e => setKind(e.target.value)} aria-label="Observable type"><option value="ip">Public IP</option><option value="url">Public URL</option></select>
      <input value={value} onChange={e => setValue(e.target.value)} placeholder="Enter an observable to check" aria-label="Observable" required style={{ flex: 1, minWidth: 220 }} />
      <button type="submit" disabled={busy}>{busy ? "Checking…" : "Check provider evidence"}</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {result && <div><p>{result.assessment}</p><p>Priority signal: {result.triage_score ?? "insufficient evidence"} {result.triage_score != null ? "/ 100" : ""} — not a probability</p><p>Checked: {result.checked_at}</p>{result.providers.map((p: any) => <div key={p.provider} style={{ marginTop: 12 }}><strong>{p.provider}: {p.status.replaceAll("_", " ")}</strong>{p.evidence && <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(p.evidence, null, 2)}</pre>}</div>)}</div>}
    {history.length > 0 && <details style={{ marginTop: 16 }}><summary>Recent saved lookups ({history.length})</summary>{history.map((item: any) => <p key={item.id}>{item.created_at} · {item.observable_type} · {item.observable} · priority {item.triage_score ?? "unavailable"}</p>)}</details>}
  </section>;
}
