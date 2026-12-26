"use client";
import { useEffect, useState } from "react";
import type { URLs, Source } from "./legacy-collectors";
import type { Signal } from "./intelligence-data";
import { apiRows } from "./live-data";

const platforms: [Source, string, string][] = [
  ["telegram", "Telegram", "For network timeouts, check permitted network access and allow the existing client to retry. Use local login only when the session requests it."],
  ["twitter", "X", "Configure an authorized X session locally and enable collection; add monitored accounts in X."],
  ["instagram", "Instagram", "Configure your own Instaloader session locally and enable collection; add profiles in Instagram."],
  ["facebook", "Facebook", "Configure authorized access locally and enable collection; add monitored pages in Facebook."],
  ["forums", "Dark forums", "Public reporting requires HTTPS access to KrebsOnSecurity and the US DOJ plus writable local storage. Direct forum crawling is off."],
];
const dataPlatforms = [
  ["reddit", "Reddit", "Requires approved Reddit API access, client ID and secret, an identifying user agent, permitted subreddits and a running collector."],
  ["darkweb", "Dark web", "Requires approved source scope, the configured Tor service and strict redaction. Retain only permitted summaries."],
  ["autodiscovery", "Auto-discovery", "Requires an approved search provider, available quota and scoped queries. Direct publisher imports are separate one-time runs."],
] as const;
type Status = { reachable: boolean; active: number; targets: number; note: string };
export default function LiveConnections({ urls, signals, navigate }: { urls: URLs; signals: Signal[]; navigate: (source: Source | "reddit" | "darkweb" | "autodiscovery") => void }) {
  const [statuses, setStatuses] = useState<Partial<Record<Source, Status>>>({});
  const [checked, setChecked] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    const check = async () => {
      if (pending) return;
      pending = true;
      const entries = await Promise.all(platforms.map(async ([source]) => {
        const get = async (path: string) => {
          const res = await fetch(urls[source].replace(/\/$/, "") + path, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]) });
          if (!res.ok) throw new Error("Unavailable");
          return res.json();
        };
        try {
          if (source === "forums") {
            const health = await get("/api/health");
            const feed = health.public_feed;
            return [source, { reachable: true, active: Number(health.collection_enabled === true), targets: Number(feed?.topics || 0),
              note: feed ? [feed.reports+" public reports", feed.succeeded+" of "+feed.topics+" publisher checks passed", "Direct crawling off"].join(" · ") : "Local alerts only" }] as const;
          }
          const [accounts, channels] = await Promise.all([get("/accounts"), get("/channels")]);
          const rows = apiRows(accounts);
          return [source, { reachable: true, active: rows.filter(r => r.active === true).length, targets: apiRows(channels).length,
            note: rows.map(r => typeof r.note === "string" ? r.note : "").filter(Boolean).join(" · ") || "No active collector session is reported." }] as const;
        } catch { return [source, { reachable: false, active: 0, targets: 0, note: "API cannot be reached from this browser. Check the local service and connection URL." }] as const; }
      }));
      if (!controller.signal.aborted) { setStatuses(Object.fromEntries(entries)); setChecked(new Date().toLocaleTimeString()); }
      pending = false;
    };
    void check();
    const timer = setInterval(() => { if (!document.hidden) void check(); }, 30000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [urls]);
  return <section className="rt-panel rt-live-connections" aria-label="Collector connections">
    <div className="rt-connection-intro">
      <div><span className="rt-eyebrow">COLLECTION CONTROL</span><h2>Know what is connected.</h2><p>API availability, account state and stored records are separate signals. An active session is not proof that new posts are arriving.</p><small>{checked ? `Status checked at ${checked} · refreshes every 30 seconds` : "Checking local collectors…"}</small></div>
      <img src="/images/collection-network.jpg" alt="Conceptual crimson communications network" width="1000" height="446" loading="lazy" />
    </div>
    <div className="rt-connection-grid">{platforms.map(([source, label, instruction]) => {
      const status = statuses[source];
      const rows = signals.filter(s => s.platform === label);
      const latest = rows.map(s => Date.parse(s.date)).filter(Number.isFinite).sort((a,b)=>b-a)[0];
      return <article key={source} className="rt-connection-card">
        <div className="rt-connection-heading"><h3>{label}</h3><span>{!status ? "Checking" : status.reachable ? "API available" : "Unavailable"}</span></div>
        <dl><div><dt>{source==="forums"?"Public monitoring":"Account state"}</dt><dd>{!status ? "Checking" : !status.reachable ? "Unknown" : source==="forums" ? (status.active?"Enabled":"Disabled") : status.active ? `${status.active} active session(s)` : "Not collecting"}</dd></div><div><dt>Configured targets</dt><dd>{status?.targets ?? "—"}</dd></div><div><dt>Loaded records</dt><dd>{rows.length}</dd></div><div><dt>Latest record</dt><dd>{latest ? new Date(latest).toLocaleString() : "No records received"}</dd></div></dl>
        <p>{status?.note}</p><p>{status?.active && source!=="forums" ? "Session reported. Verify timestamps below before assuming recent intake." : instruction}</p><button className="rt-btn" onClick={()=>navigate(source)}>Open {label} <span aria-hidden="true">↗</span></button>
      </article>;
    })}
    {dataPlatforms.map(([view, label, note]) => {
      const rows = signals.filter(s => s.platform === label);
      const latest = rows.map(s => Date.parse(s.date)).filter(Number.isFinite).sort((a,b)=>b-a)[0];
      return <article key={view} className="rt-connection-card">
        <div className="rt-connection-heading"><h3>{label}</h3><span>{rows.length ? "Stored records" : "No records"}</span></div>
        <dl><div><dt>Collector state</dt><dd>{rows.length ? "Data received" : "Waiting"}</dd></div><div><dt>Observed sources</dt><dd>{new Set(rows.map(s=>s.source)).size}</dd></div><div><dt>Loaded records</dt><dd>{rows.length}</dd></div><div><dt>Latest record</dt><dd>{latest ? new Date(latest).toLocaleString() : "No records received"}</dd></div></dl>
        <p>{note}</p><button className="rt-btn" onClick={()=>navigate(view)}>Open {label} <span aria-hidden="true">↗</span></button>
      </article>;
    })}</div>
    <details className="ev-guide"><summary>Setup requirements for every source</summary>
      <dl>
        <dt>Telegram</dt><dd>Application ID and hash, local authenticated session, network access and permitted targets. Network timeouts precede any conclusion about login state.</dd>
        <dt>X</dt><dd>Permitted account, valid session and CSRF token, enabled worker and selected accounts.</dd>
        <dt>Instagram</dt><dd>Approved access to monitored profiles and an enabled worker. A local authenticated session is needed for restricted access.</dd>
        <dt>Facebook</dt><dd>Authorized Page IDs, valid Page access token and read permissions for the Graph API, or an authorized local session for the existing adapter.</dd>
        <dt>Reddit</dt><dd>Approved API credentials, an identifying user agent, allowed subreddit list and a running Reddit worker.</dd>
        <dt>Discovery and news</dt><dd>Search provider key, quota and query scope. Publisher RSS and NVD require network access, rate controls and explicit refresh jobs.</dd>
        <dt>Dark web and forum intake</dt><dd>Only approved sources and redacted records. Manual intake and network collection are separate.</dd>
        <dt>Discord</dt><dd>Disabled. Requires explicit approval, bot authorization and permitted channel scope.</dd>
        <dt>Enrichment and SIEM</dt><dd>Approved provider configuration and quota. Response requires an authorized destination, separate reviewers and a tested rollback plan.</dd>
      </dl></details>
    <p className="rt-notice">Enter credentials only in local configuration—not in chat or browser URLs. Shared frontend links do not grant access to your local collector APIs.</p>
  </section>;
}
