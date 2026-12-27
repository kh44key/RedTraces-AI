"use client";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { CountUp, TelemetryGlobe } from "./telemetry-motion";
import { useAgencyMotion } from "./agency-motion";
import {AtlasHero,ProjectMenu,Library,Benchmarks,OverviewLinks,Ribbon,useAtlasMotion} from "./atlas";
import {SocialMix, LocalAnalyzer, useTelegramProgress, SecurityTopics} from "./social-insights";
import { WatchDesk, Corroboration, ResponseReadiness, ArtifactDesk, FeedStatus } from "./evidence-views";
import LiveConnections from "./live-connections";
import {rankEvidence} from "./review-policy";
import {EvidenceQueue,Explanation,ImportedPairs,SavedNews} from "./review-lab";
import LiveQualification from "./live-qualification";
import FalseFlagReview from "./false-flag-review";
import DarkWebClaims from "./darkweb-claims";
import Investigations from "./investigations";
import IOCReputation from "./ioc-reputation";
import { attachIndexedScores, apiRows, normalizeLiveSignal, indicatorsFromSignals, uniqueLiveSignals } from "./live-data";
import {
  Connections,
  ModuleView,
  defaults,
  type URLs,
  type Source,
} from "./legacy-collectors";
import {
  countsBy,
  downloadFile,
  emptyData,
  filterPeriod,
  initialCandidates,
  initialWatches,
  makeDemo,
  observableBundle,
  platformColors,
  type Candidate,
  type DataSet,
  type Indicator,
  type Signal,
  type Watch,
} from "./intelligence-data";

type View =
  | "overview"
  | "library"
  | "benchmarks"
  | "signals"
  | "watchlists"
  | "qualification"
  | "decisions"
  | "priority"
  | "tracing"
  | "iocs"
  | "stix"
  | "confidence"
  | "risk"
  | "attack"
  | "falseflag"
  | "correlation"
  | "noise"
  | "rules"
  | "siem"
  | "review"
  | "investigations"
  | "report"
  | "sources"
  | "connections"
  | "reddit"
  | "darkweb"
  | "autodiscovery"
  | Source;
type Detail = { title: string; label: string; body: ReactNode } | null;
const menu: { section: string; items: [View, string, string][] }[] = [
  {
    section: "WORKSPACE",
    items: [
      ["overview", "Overview", "grid"],
      ["library", "Dataset library", "layers"],
      ["benchmarks", "Model evaluation", "pulse"],
      ["signals", "Live signals", "pulse"],
      ["watchlists", "Target watchlists", "target"],
    ],
  },
  {
    section: "INTELLIGENCE",
    items: [
      ["iocs", "IOC explorer", "scan"],
      ["decisions", "AI decisions", "layers"],
      ["priority", "Priority scoring", "target"],
      ["qualification", "Source qualification", "check"],
      ["tracing", "Forward tracing", "branch"],
      ["noise", "Noise filtering", "filter"],
      ["confidence", "Evidence confidence", "layers"],
      ["risk", "Risk scoring", "shield"],
      ["attack", "ATT&CK mapping", "grid"],
      ["falseflag", "APT claim review", "shield"],
      ["correlation", "Source correlation", "network"],
    ],
  },
  {
    section: "OPERATIONS",
    items: [
      ["investigations", "Analyst queue", "layers"],
      ["stix", "STIX store", "cube"],
      ["rules", "Rule library", "code"],
      ["siem", "SIEM deployments", "send"],
      ["review", "Artifact review", "check"],
      ["report", "Current report", "file"],
    ],
  },
  {
    section: "COLLECTION",
    items: [
      ["sources", "All sources", "layers"],
      ["telegram", "Telegram", "send"],
      ["reddit", "Reddit", "network"],
      ["darkweb", "Dark web", "shield"],
      ["forums", "Dark forums", "globe"],
      ["twitter", "X / Twitter", "pulse"],
      ["facebook", "Facebook", "users"],
      ["instagram", "Instagram", "scan"],
      ["autodiscovery", "Auto-discovery", "compass"],
      ["connections", "Connections", "settings"],
    ],
  },
];
const descriptions: Partial<Record<View, string>> = {
  investigations: "Prioritize evidence, review relationships and propose detection rules.",
  overview: "Monitor collection and review your evidence.",
  library: "Explore public datasets, workbook counts and local snapshots.",
  benchmarks: "Compare threat detection on the same evaluation records.",
  signals: "Collected content with its source, context and review status.",
  watchlists: "Give your investigations a focus, not just a keyword.",
  decisions: "Compare confirmed Telegram joins with skipped broadcasts and test SecureBERT.",
  priority: "See which posts deserve attention and how each score was calculated.",
  qualification: "Inspect content relevance before deciding what to monitor.",
  tracing: "Follow visible forwarding evidence. Never invent missing hops.",
  iocs: "Extracted observables are a starting point, not proof of compromise.",
  stix: "Portable intelligence, with context and provenance preserved.",
  confidence: "Evidence strength is not the probability of maliciousness.",
  risk: "Explainable review priorities, not a guarantee of compromise.",
  attack: "Review evidence-backed ATT&CK techniques against sourced reference profiles.",
  falseflag: "Compare a public actor claim with sourced behavior patterns—without guessing attribution.",
  correlation:
    "Explore source relationships without assuming a shared attacker.",
  noise: "Less repetition. More context. A clearer signal.",
  rules: "Author detection drafts. Validate before deploying.",
  siem: "An auditable handoff from intelligence to detection.",
  review: "Human review is the last mile of reliable intelligence.",
  report: "A concise, exportable snapshot of this workspace.",
  sources: "Collection coverage and observable yield in one place.",
  connections: "Your existing collector services, in one workspace.",
  reddit: "Relevant public Reddit discussions retained by the CTI collector.",
  darkweb: "Assess public breach claims using provenance, independent corroboration, and human review—not claims as proof.",
  autodiscovery: "Public CTI discoveries gathered through rate-conscious search techniques.",
};
const paths: Record<string, ReactNode> = {
  grid: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="2" />
      <rect x="14" y="3" width="7" height="7" rx="2" />
      <rect x="3" y="14" width="7" height="7" rx="2" />
      <rect x="14" y="14" width="7" height="7" rx="2" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6Z" />
      <path d="m8.5 12 2.5 2.5 4.5-5" />
    </>
  ),
  pulse: <path d="M2 12h4l3-7 5 14 3-7h5" />,
  target: (
    <>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="5" />
      <circle cx="12" cy="12" r="1" />
    </>
  ),
  compass: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m16 8-2 6-6 2 2-6Z" />
    </>
  ),
  scan: (
    <>
      <path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M3 12h18" />
    </>
  ),
  check: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12 3 3 5-6" />
    </>
  ),
  branch: (
    <>
      <circle cx="6" cy="5" r="2" />
      <circle cx="6" cy="19" r="2" />
      <circle cx="18" cy="5" r="2" />
      <path d="M6 7v10m0-4c8 0 12-1 12-6" />
    </>
  ),
  filter: <path d="M3 5h18l-7 8v6l-4 2v-8Z" />,
  layers: (
    <>
      <path d="m3 8 9-5 9 5-9 5Zm0 5 9 5 9-5m-18 5 9 5 9-5" />
    </>
  ),
  network: (
    <>
      <circle cx="12" cy="5" r="3" />
      <circle cx="5" cy="19" r="3" />
      <circle cx="19" cy="19" r="3" />
      <path d="m10 8-4 8m8-8 4 8M8 19h8" />
    </>
  ),
  cube: (
    <>
      <path d="m12 2 9 5v10l-9 5-9-5V7Zm0 10v10M3 7l9 5 9-5M7 5l10 5" />
    </>
  ),
  code: (
    <>
      <path d="m8 7-5 5 5 5m8-10 5 5-5 5m-3-14-2 18" />
    </>
  ),
  send: (
    <>
      <path d="m3 3 19 8-8 3-3 8Z" />
      <path d="m3 3 11 11" />
    </>
  ),
  file: (
    <>
      <path d="M14 3H5v18h14V8Zm0 0v5h5M8 12h8m-8 4h6" />
    </>
  ),
  globe: (
    <>
      <circle cx="12" cy="12" r="9" />
      <ellipse cx="12" cy="12" rx="4" ry="9" />
      <path d="M3 12h18" />
    </>
  ),
  users: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 21v-3a6 6 0 0 1 12 0v3m0-16a3 3 0 0 1 0 6m3 3c3 0 3 4 3 7" />
    </>
  ),
  settings: (
    <>
      <path d="M4 7h16M4 17h16" />
      <circle cx="8" cy="7" r="3" />
      <circle cx="16" cy="17" r="3" />
    </>
  ),
  search: (
    <>
      <circle cx="10" cy="10" r="6" />
      <path d="m15 15 5 5" />
    </>
  ),
  arrow: <path d="M4 12h16m-6-6 6 6-6 6" />,
  down: <path d="m7 10 5 5 5-5" />,
  plus: <path d="M12 4v16M4 12h16" />,
  close: <path d="m6 6 12 12M6 18 18 6" />,
  download: (
    <>
      <path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" />
    </>
  ),
  bell: (
    <>
      <path d="M5 17h14l-2-4V9A5 5 0 0 0 7 9v4Zm5 3h4" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 6v6l4 2" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 7v5h-5M4 17v-5h5M5 7a8 8 0 0 1 13-2l2 3M4 16l2 3a8 8 0 0 0 13-2" />
    </>
  ),
  bolt: <path d="m13 2-9 12h7l-1 8 10-13h-7Z" />,
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  pause: (
    <>
      <path d="M8 5v14M16 5v14" />
    </>
  ),
  play: <path d="m7 4 14 8-14 8Z" />,
};
function Icon({ name, size = 18 }: { name: string; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name] || paths.shield}
    </svg>
  );
}
function Pill({ children, tone = "" }: { children: ReactNode; tone?: string }) {
  return <span className={`rt-pill ${tone}`}>{children}</span>;
}
function Button({
  children,
  onClick,
  primary,
  icon,
  disabled = false,
}: {
  children: ReactNode;
  onClick?: () => void;
  primary?: boolean;
  icon?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      className={`rt-btn ${primary ? "rt-primary" : ""}`}
      onClick={onClick}
      disabled={disabled}
    >
      {icon && <Icon name={icon} size={16} />}
      {children}
    </button>
  );
}
function Panel({
  title,
  sub,
  action,
  children,
  className = "",
}: {
  title?: string;
  sub?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rt-panel ${className}`}>
      {title && (
        <header className="rt-panel-head">
          <div>
            <h2>{title}</h2>
            {sub && <p>{sub}</p>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  );
}
type BulletinSummary = {
  checked: string; sources: number; pages: number; added: number; stored: number;
  topics: {name: string; count: number}[];
};

function BulletinReview() {
  const [snapshot, setSnapshot] = useState<BulletinSummary | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    fetch("/darkweb-summary.json", {signal: abort.signal, cache: "no-store"})
      .then(r => r.ok ? r.json() : null)
      .then((v: BulletinSummary | null) => {
        if (abort.signal.aborted || !v || !Array.isArray(v.topics)) return;
        if (![v.sources, v.pages, v.added, v.stored].every(n => Number.isSafeInteger(n) && n >= 0)) return;
        if (v.topics.some(t => typeof t.name !== "string" || !Number.isSafeInteger(t.count) || t.count < 0)) return;
        if (v.topics.reduce((n, t) => n + t.count, 0) === v.stored) setSnapshot(v);
      }).catch(() => {});
    return () => abort.abort();
  }, []);
  if (!snapshot) return null;
  return <Panel title="Public bulletin review" className="rt-bulletins"
    sub={`Checked ${new Date(snapshot.checked).toLocaleString()} · These unverified findings are counted separately from the live feed.`}>
    <div className="ev-kpis">
      <div><small>Sources checked</small><b>{snapshot.sources}</b></div>
      <div><small>Pages received</small><b>{snapshot.pages}</b></div>
      <div><small>New findings</small><b>{snapshot.added}</b></div>
      <div><small>Saved findings</small><b>{snapshot.stored}</b></div>
    </div>
    <div className="rt-row rt-gap" style={{flexWrap:"wrap"}}>
      {snapshot.topics.map((topic,i) => <Pill key={i}>{topic.name} · {topic.count}</Pill>)}
    </div>
  </Panel>;
}

function Empty({
  title = "No records in this view",
  text = "Try another time range or connect a collection source.",
}: {
  title?: string;
  text?: string;
}) {
  return (
    <div className="rt-empty">
      <Icon name="layers" size={32} />
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}
function Score({
  value,
  color = "var(--rt-purple)",
}: {
  value: number | null;
  color?: string;
}) {
  return value === null ? (
    <span className="rt-muted">Not scored</span>
  ) : (
    <span className="rt-score">
      <b>{value}</b>
      <span>
        <i style={{ width: `${Math.min(100, value)}%`, background: color }} />
      </span>
    </span>
  );
}
function timeAgo(date: string) {
  const m = Math.max(0, Math.floor((Date.now() - Date.parse(date)) / 60000));
  return !Number.isFinite(m)
    ? "Unknown time"
    : m < 60
      ? `${m}m ago`
      : m < 1440
        ? `${Math.floor(m / 60)}h ago`
        : `${Math.floor(m / 1440)}d ago`;
}
function Stat({
  label,
  value,
  sub,
  icon,
  index = 0,
}: {
  label: string;
  value: number | string;
  sub: string;
  icon: string;
  index?: number;
}) {
  return (
    <article className="rt-stat" style={{ "--i": index } as CSSProperties}>
      <div className="rt-stat-label">
        {label}
        <span>
          <Icon name={icon} />
        </span>
      </div>
      <strong>
        <CountUp value={value} />
      </strong>
      <div className="rt-stat-foot">
        <Icon name="clock" size={11} />
        {sub}
      </div>
    </article>
  );
}
function Orbit({ motion }: { motion: boolean }) {
  const dots: { x: number; y: number; opacity: number; radius: number }[] = [];
  for (let lat = -80; lat <= 80; lat += 8) {
    for (let lon = -88; lon <= 88; lon += 8) {
      const phi = (lat * Math.PI) / 180,
        theta = (lon * Math.PI) / 180;
      const depth = Math.cos(phi) * Math.cos(theta);
      dots.push({
        x: 240 + 150 * Math.cos(phi) * Math.sin(theta),
        y: 175 + 150 * Math.sin(phi),
        opacity: 0.13 + depth * 0.52,
        radius: depth > 0.75 ? 1.65 : 1,
      });
    }
  }
  return (
    <div className="rt-globe-scene" aria-hidden="true">
      <TelemetryGlobe running={motion} />
      <svg className="rt-globe" viewBox="0 0 480 350" fill="none">
        <defs>
          <radialGradient id="globe-light" cx=".35" cy=".3" r=".75">
            <stop stopColor="#8bbb92" stopOpacity=".3" />
            <stop offset=".7" stopColor="#368a65" stopOpacity=".1" />
            <stop offset="1" stopColor="#0c3133" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="route-light">
            <stop stopColor="#b0d0b5" stopOpacity="0" />
            <stop offset=".55" stopColor="#f2f7f3" />
            <stop offset="1" stopColor="#dfece1" />
          </linearGradient>
          <filter id="node-glow">
            <feGaussianBlur stdDeviation="4" />
          </filter>
        </defs>
        <circle
          cx="240"
          cy="175"
          r="150"
          fill="url(#globe-light)"
          stroke="#cde2d0"
          strokeOpacity=".14"
        />
        <g className="rt-globe-lattice">
          {dots.map((p, i) => (
            <circle
              key={i}
              cx={p.x}
              cy={p.y}
              r={p.radius}
              fill="#dfece1"
              opacity={p.opacity}
            />
          ))}
        </g>
        <ellipse
          cx="240"
          cy="175"
          rx="177"
          ry="55"
          stroke="#d9e8db"
          strokeOpacity=".17"
          transform="rotate(-30 240 175)"
        />
        <ellipse
          cx="240"
          cy="175"
          rx="172"
          ry="58"
          stroke="#d9e8db"
          strokeOpacity=".13"
          transform="rotate(38 240 175)"
        />
        <path
          className="rt-globe-route"
          d="M119 224 Q230 -15 348 127 M170 94 Q323 114 312 278 M119 224 Q285 317 348 127"
          stroke="url(#route-light)"
          strokeWidth="1.4"
        />
        <path
          className="rt-packet-route"
          d="M119 224 Q230 -15 348 127"
          stroke="#8bbb92"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <path
          className="rt-packet-route packet-two"
          d="M170 94 Q323 114 312 278"
          stroke="#8bbb92"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <circle
          className="rt-globe-scan"
          cx="240"
          cy="175"
          r="154"
          stroke="#8bbb92"
          strokeWidth="1"
          strokeDasharray="45 922"
        />
        {[
          [119, 224],
          [170, 94],
          [348, 127],
          [312, 278],
        ].map(([x, y], i) => (
          <g
            key={x}
            className="rt-globe-beacon"
            style={{ animationDelay: `${i * 0.7}s` }}
          >
            <circle
              cx={x}
              cy={y}
              r="11"
              fill="#f2f7f3"
              opacity=".45"
              filter="url(#node-glow)"
            />
            <circle cx={x} cy={y} r="6" stroke="#f2f7f3" strokeOpacity=".5" />
            <circle cx={x} cy={y} r="2.5" fill="#f2f7f3" />
          </g>
        ))}
      </svg>
      <div className="rt-globe-caption gc-top">
        <span className="rt-caption-icon">
          <Icon name="network" size={16} />
        </span>
        <div>
          <b>Connected intelligence</b>
          <small>Signals become context</small>
        </div>
      </div>
      <div className="rt-globe-caption gc-bottom">
        <Icon name="check" size={15} />
        <span>Evidence, not assumptions.</span>
      </div>
    </div>
  );
}
function ActivityChart({ signals, days }: { signals: Signal[]; days: number }) {
  const allTime = days === 0;
  if (allTime) {
    const timestamps = signals.map(s => Date.parse(s.date)).filter(Number.isFinite);
    days = Math.max(1, Math.ceil((Date.now() - Math.min(Date.now(), ...timestamps)) / 86400000));
  }
  const [active, setActive] = useState<number | null>(null);
  const buckets = Array.from(
    { length: days === 1 ? 12 : days === 7 ? 7 : 10 },
    (_, i) => i,
  );
  const now = Date.now(),
    start = now - days * 86400000,
    span = (days * 86400000) / buckets.length;
  const values = buckets.map(
    (i) =>
      signals.filter(
        (s) =>
          Date.parse(s.date) >= start + i * span &&
          Date.parse(s.date) < start + (i + 1) * span,
      ).length,
  );
  const max = Math.max(...values, 4),
    W = 640,
    H = 178;
  const pts = values.map((v, i) => ({
    x: 36 + (i * (W - 52)) / (values.length - 1),
    y: 22 + ((max - v) / max) * (H - 38),
  }));
  const line = pts
    .map((p, i) =>
      i
        ? `C ${pts[i - 1].x + 28} ${pts[i - 1].y}, ${p.x - 28} ${p.y}, ${p.x} ${p.y}`
        : `M ${p.x} ${p.y}`,
    )
    .join(" ");
  const priorityValues = buckets.map(
    (i) =>
      signals.filter(
        (s) =>
          ["High", "Critical"].includes(s.severity) &&
          Date.parse(s.date) >= start + i * span &&
          Date.parse(s.date) < start + (i + 1) * span,
      ).length,
  );
  const priorityPoints = priorityValues.map((v, i) => ({
    x: pts[i].x,
    y: 22 + ((max - v) / max) * (H - 38),
  }));
  const priorityLine = priorityPoints
    .map((p, i) =>
      i
        ? `C ${priorityPoints[i - 1].x + 28} ${priorityPoints[i - 1].y}, ${p.x - 28} ${p.y}, ${p.x} ${p.y}`
        : `M ${p.x} ${p.y}`,
    )
    .join(" ");
  return (
    <div className="rt-chart">
      <div className="rt-chart-summary">
        <strong>
          {signals.length}
          <small> signals</small>
        </strong>
        <span>
          <i className="rt-dot" /> All signals
          <i className="rt-dot rt-priority-dot" /> High priority
        </span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H + 38}`}
        role="img"
        aria-label={`${signals.length} signals across ${allTime ? "the loaded date range" : `the last ${days} days`}`}
      >
        <defs>
          <linearGradient id="activity-fill" x1="0" x2="0" y1="0" y2="1">
            <stop stopColor="#ecf4ed" stopOpacity=".35" />
            <stop offset="1" stopColor="#ecf4ed" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[0, 1, 2, 3].map((i) => (
          <g key={i}>
            <line
              x1="36"
              x2={W - 10}
              y1={22 + i * 47}
              y2={22 + i * 47}
              stroke="#dae9dd"
              strokeDasharray="3 5"
            />
            <text x="0" y={26 + i * 47} fill="#579d77" fontSize="10">
              {Math.round(max * (1 - i / 3))}
            </text>
          </g>
        ))}
        <path
          d={`${line} L ${pts.at(-1)?.x} ${H} L 36 ${H} Z`}
          fill="url(#activity-fill)"
        />
        <path
          className="rt-draw-line"
          d={line}
          fill="none"
          stroke="#abceb0"
          strokeWidth="2.5"
        />
        <path
          className="rt-priority-line"
          d={priorityLine}
          fill="none"
          stroke="#85b78f"
          strokeWidth="1.8"
          strokeDasharray="4 5"
        />
        {pts.map((p, i) => (
          <g
            key={i}
            tabIndex={0}
            role="button"
            aria-label={`${new Date(start + i * span).toLocaleDateString("en-GB", { month: "short", day: "numeric" })}: ${values[i]} signals`}
            onFocus={() => setActive(i)}
            onBlur={() => setActive(null)}
            onMouseEnter={() => setActive(i)}
            onMouseLeave={() => setActive(null)}
          >
            <rect x={p.x - 20} y="5" width="40" height={H} fill="transparent" />
            <circle
              cx={p.x}
              cy={p.y}
              r={active === i ? 6 : 3}
              fill="#abceb0"
              stroke="#ffffff"
              strokeWidth="3"
            />
            <text
              x={p.x}
              y={H + 26}
              textAnchor="middle"
              fill="#67a67f"
              fontSize="10"
            >
              {days === 1
                ? new Date(start + i * span).getHours() + ":00"
                : new Date(start + i * span).toLocaleDateString("en-GB", {
                    day: "numeric",
                    month: "short",
                  })}
            </text>
          </g>
        ))}
        {active !== null && (
          <g pointerEvents="none">
            <rect
              x={Math.min(pts[active].x - 38, W - 90)}
              y="0"
              width="80"
              height="25"
              rx="7"
              fill="#175d52"
            />
            <text
              x={Math.min(pts[active].x + 2, W - 50)}
              y="17"
              fill="#f2f7f3"
              fontSize="11"
              textAnchor="middle"
            >
              {values[active]} signals
            </text>
          </g>
        )}
      </svg>
    </div>
  );
}
function SourceDonut({ signals, full }: { signals: Signal[]; full:boolean }) {
  const progress=useTelegramProgress(full);
  const counts=new Map(countsBy(signals,(s)=>s.platform));
  if(full && progress.telegram) counts.set("Telegram",progress.telegram);
  const data=[...counts.entries()].sort(([a,n],[b,m])=>Number(a==="Auto-discovery")-Number(b==="Auto-discovery")||m-n);
  const total=data.reduce((sum,[,n])=>sum+n,0);
  let cumulative = 0;
  const stops = data
    .map(([p, n]) => {
      const a = cumulative;
      cumulative += (n / Math.max(total, 1)) * 100;
      return `${platformColors[p] || "#dae9dd"} ${a}% ${cumulative}%`;
    })
    .join(",");
  return (
    <div className="rt-source-chart">
      <div
        className="rt-donut"
        style={{
          background: total
            ? `conic-gradient(from -90deg, ${stops})`
            : "#114d49",
        }}
        role="img"
        aria-label={data.map(([p, n]) => `${p}: ${n}`).join(",")}
      >
        <div>
          <strong>{data.length}</strong>
          <span>platforms</span>
        </div>
      </div>
      <div className="rt-legend">
        {data.map(([p, n]) => (
          <div key={p}>
            <span>
              <i style={{ background: platformColors[p] || "#dae9dd" }} />
              {p}
            </span>
            <b>{n.toLocaleString("en-US")}</b>
            <small>{(100*n/Math.max(total,1)).toFixed(1)}%</small>
          </div>
        ))}
      </div>
    </div>
  );
}
function Dialog({
  detail,
  close,
}: {
  detail: NonNullable<Detail>;
  close: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement;
    ref.current?.focus();
    const handle = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
      if (e.key === "Tab") {
        const els = ref.current?.querySelectorAll<HTMLElement>(
          'button,input,select,textarea,[tabindex="0"]',
        );
        if (!els?.length) return;
        const first = els[0],
          last = els[els.length - 1];
        if (
          e.shiftKey &&
          (document.activeElement === first ||
            document.activeElement === ref.current)
        ) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", handle);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", handle);
      document.body.style.overflow = overflow;
      previous?.focus();
    };
  }, [close]);
  return (
    <div className="rt-modal-backdrop" onClick={close}>
      <div
        ref={ref}
        tabIndex={-1}
        className="rt-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="detail-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header>
          <span className="rt-eyebrow">{detail.label}</span>
          <button
            className="rt-icon-btn"
            aria-label="Close details"
            onClick={close}
          >
            <Icon name="close" />
          </button>
        </header>
        <h2 id="detail-title">{detail.title}</h2>
        <div className="rt-dialog-body">{detail.body}</div>
      </div>
    </div>
  );
}
function WatchForm({ save }: { save: (w: Watch) => void }) {
  const [name, setName] = useState(""),
    [domain, setDomain] = useState(""),
    [keywords, setKeywords] = useState("");
  return (
    <form
      className="rt-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim() && keywords.trim())
          save({
            name: name.trim(),
            domain: domain.trim(),
            keywords: keywords.trim(),
            enabled: true,
          });
      }}
    >
      <label>
        Organization or investigation
        <input
          required
          maxLength={80}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Aster Bank"
        />
      </label>
      <label>
        Domain or identifier
        <input
          maxLength={120}
          value={domain}
          onChange={(e) => setDomain(e.target.value)}
          placeholder="aster.example"
        />
      </label>
      <label>
        Aliases and context keywords
        <textarea
          required
          maxLength={500}
          value={keywords}
          onChange={(e) => setKeywords(e.target.value)}
          placeholder="Brand aliases, exposure claims, access-sale context…"
        />
      </label>
      <p className="rt-notice">
        This demo watchlist is saved only in this browser. It does not start
        crawlers or join channels.
      </p>
      <button className="rt-btn rt-primary" type="submit">
        Save demo watchlist <Icon name="arrow" size={16} />
      </button>
    </form>
  );
}

function RelevanceCheck({ signal, endpoint }: { signal: Signal; endpoint: string }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");
  const social = ["Telegram", "Reddit", "X", "Facebook", "Instagram"].includes(signal.platform);
  const check = async () => {
    setBusy(true);
    try {
      const api = new URL(endpoint);
      if (!["localhost", "127.0.0.1", "[::1]"].includes(api.hostname)) throw Error();
      const response = await fetch(new URL("/api/ai/classify", api), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: signal.text, language: "en", profile: social ? "v4" : "report" }),
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw Error();
      const prediction = await response.json();
      const label = prediction.label === "relevant" ? "CTI relevant" : "Low relevance";
      setResult(prediction.label === "not_evaluated" ? "Not evaluated: insufficient English text."
        : prediction.margin == null ? "Model unavailable. Review manually."
        : label + " · " + prediction.model + " · score " + (prediction.margin+prediction.threshold).toFixed(4)
          + " / threshold " + prediction.threshold.toFixed(2) + " (not a probability)");
    } catch {
      setResult("Could not classify locally. Check the core API or review manually.");
    } finally {
      setBusy(false);
    }
  };
  return <section className="rt-notice">
    <strong>AI triage · {social ? "Social posts" : "Reports"}</strong>
    <p>English only · Runs locally. Relevance does not establish maliciousness.</p>
    <Button primary disabled={busy || !signal.text.trim() || signal.text.length > 20000} onClick={check}>
      {busy ? "Checking…" : "Check CTI relevance"}
    </Button>
    {result && <p role="status">{result}</p>}
  </section>;
}

export default function IntelligenceConsole() {
  const [view, setView] = useState<View>(import.meta.env.VITE_LOCAL_INFERENCE_ONLY === "1" ? "noise" : "overview"),
    [demo] = useState(false),
    [ready, setReady] = useState(false),
    [days, setDays] = useState(0),
    [query, setQuery] = useState(""),
    [platform, setPlatform] = useState("All platforms"),
    [motion, setMotion] = useState(true),
    [mobile, setMobile] = useState(false);
  const [data, setData] = useState<DataSet>(emptyData),
    [urls, setUrls] = useState<URLs>(defaults),
    [busy, setBusy] = useState(false),
    [detail, setDetail] = useState<Detail>(null),
    [toast, setToast] = useState(""),
    [refresh, setRefresh] = useState(0);
  const [watches, setWatches] = useState<Watch[]>(initialWatches),
    [candidates, setCandidates] = useState<Candidate[]>(initialCandidates),
    [reviews, setReviews] = useState<Record<string, string>>({}),
    [noiseFilter, setNoiseFilter] = useState("All decisions");
  const [ruleType, setRuleType] = useState("Sigma"),
    [ruleName, setRuleName] = useState("Network observable review"),
    [ruleValue, setRuleValue] = useState("");
  const [aiText, setAiText] = useState("");
  const inferenceOnly = import.meta.env.VITE_LOCAL_INFERENCE_ONLY === "1";
  const fullCollection = !demo && !days && !query && platform === "All platforms";
  const [aiProfile, setAiProfile] = useState(inferenceOnly ? "social" : "v4");
  const lastFeed = useRef<{ path: string; rows: Signal[]; time: string } | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [aiResult, setAiResult] = useState<{
    label: string;
    margin: number | null;
    model: string;
  } | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const agencyMotion = useAgencyMotion(view, ready, busy, motion);
  useAtlasMotion(agencyMotion && ready,view);
  const [page, setPage] = useState(0);
  useEffect(()=>{setPage(0)},[view,query,platform,days]);
  const pageSize=60;
  const pageFor=(length:number)=>Math.min(page,Math.max(0,Math.ceil(length/pageSize)-1));
  const pageStart=(length:number)=>pageFor(length)*pageSize;
  const pages=(length:number)=>{
    if(length<=pageSize)return null;
    const current=pageFor(length),max=Math.ceil(length/pageSize);
    return <div className="ax-pages">
      <span aria-live="polite">{(current*pageSize+1).toLocaleString()}–{Math.min(length,(current+1)*pageSize).toLocaleString()} of {length.toLocaleString()}</span>
      <button disabled={!current} onClick={()=>setPage(current-1)}>← Previous</button>
      <button disabled={current+1>=max} onClick={()=>setPage(current+1)}>Next →</button>
    </div>
  };
  const classifyWithAI = async () => {
    const text = aiText.trim();
    if (!text || aiBusy) return;
    setAiBusy(true);
    setAiResult(null);
    try {
      const response = await fetch(
        `${urls.telegram.replace(/\/$/, "")}/api/ai/classify`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, language: "en", profile: aiProfile }),
          signal: AbortSignal.timeout(10000),
        },
      );
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setAiResult(await response.json());
    } catch {
      setAiResult({
        label: "unavailable",
        margin: null,
        model: "Local relevance API could not be reached",
      });
    } finally {
      setAiBusy(false);
    }
  };
  useEffect(() => {
    try {
      const u = localStorage.getItem("redtraces-ai-collector-urls");
      if (u && !inferenceOnly) setUrls({ ...defaults, ...JSON.parse(u) });
      const w = localStorage.getItem("redtraces-demo-watches");
      if (w) setWatches(JSON.parse(w));
      const c = localStorage.getItem("redtraces-demo-candidates");
      if (c) setCandidates(JSON.parse(c));
      const r = localStorage.getItem("redtraces-demo-reviews");
      if (r) setReviews(JSON.parse(r));
      setMotion(
        localStorage.getItem("redtraces-motion") !== "false" &&
          !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
      );
    } catch {}
    setReady(true);
  }, []);
  useEffect(() => {
    if (ready) {
      localStorage.setItem("redtraces-demo-watches", JSON.stringify(watches));
      localStorage.setItem(
        "redtraces-demo-candidates",
        JSON.stringify(candidates),
      );
      localStorage.setItem("redtraces-demo-reviews", JSON.stringify(reviews));
    }
  }, [watches, candidates, reviews, ready]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 4000);
    return () => clearTimeout(t);
  }, [toast]);
  useEffect(() => {
    if (!ready || demo) return;
    const timer = setInterval(() => {
      if (!document.hidden) setRefresh(n => n + 1);
    }, 30000);
    return () => clearInterval(timer);
  }, [ready, demo]);
  useEffect(() => {
    if (!ready) return;
    let alive = true;
    const controller = new AbortController();
    setBusy(true);
    if (demo) {
      setData(makeDemo());
      setBusy(false);
      return;
    }
    const next = emptyData();
    if (inferenceOnly) {
      // Explicit standalone mode for presenting local model behavior during a database outage.
      fetch("http://127.0.0.1:8201/api/ai/status", {signal: controller.signal})
        .then(response => {
          if (!response.ok) throw new Error();
          return response.json();
        })
        .then(status => { next.noise.relevance_model = status; })
        .catch(() => { next.errors.push("local classifier"); })
        .finally(() => {
          if (alive) {
            next.loaded = true;
            setData(next);
            setBusy(false);
          }
        });
      return () => { alive = false; controller.abort(); };
    }
    const get = async (path: string, label: string) => {
      try {
        const res = await fetch(path, {
          signal: AbortSignal.any([
            controller.signal,
            AbortSignal.timeout(label === "Collected signals" ? 25000 : 10000),
          ]),
        });
        if (!res.ok) throw Error(String(res.status));
        return await res.json();
      } catch {
        if (!controller.signal.aborted) next.errors.push(label);
        return null;
      }
    };
    const indexedScores=fetch("/indexed-ai.json",{cache:"no-store",signal:controller.signal})
      .then(r=>r.ok?r.json():null).catch(()=>null);
    const core = urls.telegram.replace(/\/$/, "");
    const collected = async (platformName: string) => {
      const pageSize = 5000;
      const items: Record<string, unknown>[] = [];
      let total = 0;
      do {
        const page = await get(`${core}/api/messages?platform=${platformName}&limit=${pageSize}&offset=${items.length}`, "Collected signals");
        if (!page || controller.signal.aborted) return null;
        if (!items.length) total = Number(page.total ?? apiRows(page).length);
        const rows = apiRows(page);
        if (!Number.isSafeInteger(total) || total < 0 || (!rows.length && items.length < total)) {
          next.errors.push("Collected signals");
          return null;
        }
        items.push(...rows);
        if (items.length >= 50000 && items.length < total) {
          next.errors.push("Latest 50,000 records shown for " + platformName);
          break;
        }
      } while (items.length < total);
      return { items };
    };
    const telegramHistory=async()=>{
      const items:Record<string,unknown>[]=[];
      let cursor:number|undefined;
      do{
        const page=await get(core+"/api/telegram/collector-history"+(cursor?"?before_id="+cursor:""),"Telegram collector feed");
        if(!page||controller.signal.aborted)return {items};
        items.push(...apiRows(page));
        const after=Number(page.next_id);
        if(!after)break;
        if(!Number.isSafeInteger(after)||after<1||(cursor!==undefined&&after>=cursor)){
          next.errors.push("Telegram collector pagination");break;
        }
        cursor=after;
      }while(!controller.signal.aborted);
      return {items};
    };
    Promise.all([
      Promise.all(["telegram","reddit","darkweb","facebook","instagram","x","autodiscovery"].map(collected))
        .then(pages=>pages.some(Boolean) ? {items:pages.flatMap(page=>page?.items ?? [])}: null),
      get(`${core}/api/intelligence/iocs?limit=1000`, "IOC store"),
      get(`${core}/api/artifacts`, "Artifacts"),
      get(`${core}/api/layer2/metrics`, "Noise metrics"),
      get(`${core}/api/siem/push-log`, "SIEM log"),
      telegramHistory(),
      ...(["forums", "twitter", "facebook", "instagram"] as Source[]).map((s) =>
        get(
          urls[s].replace(/\/$/, "") +
            (s === "forums"
              ? "/api/data?limit=1000&period=all"
              : "/leaks?limit=5000"),
          s,
        ),
      ),
    ]).then(async ([messages, iocs, artifacts, noise, siem, telegram, ...social]) => {
      if (!alive) return;
      type Row = Record<string, unknown>;
      next.signals = apiRows(messages).map((r: Row, i: number) =>
        normalizeLiveSignal(
          r,
          String(r.platform || "Telegram").replace(/^telegram$/, "Telegram"),
          i,
        ),
      );
      const feedKey = core + "/sources";
      if (messages !== null) {
        lastFeed.current = { path: feedKey, rows: next.signals.slice(), time: new Date().toLocaleTimeString() };
      } else if (lastFeed.current?.path === feedKey) {
        next.signals = lastFeed.current.rows.slice();
        next.errors = next.errors.map(label => label === "Collected signals"
          ? "Collected signals (stale · last loaded " + lastFeed.current?.time + ")" : label);
      }
      social.forEach((d, i) => {
        const rows = apiRows(d);
        next.signals.push(
          ...rows.map((r: Row, j: number) =>
            normalizeLiveSignal(r, ["Dark forums", "X", "Facebook", "Instagram"][i], j),
          ),
        );
      });
      next.signals.push(...apiRows(telegram)
        .filter(r => r.pipeline !== "redtraces-core")
        .map((r, i) => normalizeLiveSignal(r, "Telegram", i)));
      next.signals = uniqueLiveSignals(next.signals)
        .sort((a, b) => (Date.parse(b.date) || 0) - (Date.parse(a.date) || 0));
      next.signals=await attachIndexedScores(next.signals,await indexedScores);
      if(!alive)return;
      next.indicators = (iocs?.items || []).map((r: Row) => ({
        id: String(r.stix_id),
        value: String(r.ioc_value),
        type: String(r.ioc_type),
        sightings: Number(r.sighting_count || 0),
        source: String(r.source_id || "Unknown"),
        date: String(r.last_seen || ""),
        score: null,
        confidence: null,
      }));
      next.indicators = indicatorsFromSignals(next.signals, next.indicators);
      next.artifacts = (artifacts?.items || []).map((r: Row) => ({
        name: String(r.name),
        type: String(r.artifact_type),
        status: String(r.status),
        size: Number(r.size_bytes),
      }));
      next.deployments = siem?.items || [];
      if (noise?.available) next.noise = noise;
      else if (noise?.relevance_model) next.noise.relevance_model = noise.relevance_model;
      next.loaded = true;
      if (alive) {
        setData(next);
        setBusy(false);
      }
    });
    return () => {
      alive = false;
      controller.abort();
    };
  }, [demo, ready, urls, refresh]);
  const notify = (s: string) => setToast(s);
  const go = (v: View) => {
    setView(v);
    setMobile(false);
    setQuery("");
    setPlatform("All platforms");
    window.scrollTo({ top: 0, behavior: "instant" });
  };
  const visit = (id:string) => go(id as View);
  const useDraft = (value: string, format: string) => {
    setRuleType(format);
    setRuleName("Observed value for analyst review");
    setRuleValue(value);
    if (view !== "rules") go("rules");
    else window.scrollTo({top:0,behavior:"instant"});
    notify("Draft populated from evidence. No submission was made.");
  };
  const baseSignals = useMemo(
    () => filterPeriod(data.signals, days),
    [data.signals, days],
  );
  const ranking=useMemo(()=>rankEvidence(baseSignals, Date.now()),[baseSignals]);
  const signals = baseSignals.filter(
    (s) =>
      (platform === "All platforms" || s.platform === platform) &&
      `${s.title} ${s.text} ${s.source} ${s.id}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const selected=new Set(signals.map(r=>r.id));
  const findings=ranking.findings.filter(r=>selected.has(r.signal.id));
  const indicators = filterPeriod(data.indicators, days).map(i=>i.score==null && ranking.observable.has(i.value)
    ? {...i,score:ranking.observable.get(i.value)!} : i).filter((i) =>
    `${i.value} ${i.type} ${i.source}`
      .toLowerCase()
      .includes(query.toLowerCase()),
  );
  const sources = countsBy(signals, (s) => s.source);
  const high = findings.filter(r=>r.score>=50).length;
  const label =
    menu.flatMap((m) => m.items).find((x) => x[0] === view)?.[1] || view;
  const detailSignal = (s: Signal) =>
    setDetail({
      title: s.title,
      label: `${demo ? "SYNTHETIC DEMO" : "COLLECTED EVIDENCE"} · ${s.id}`,
      body: (
        <>
          <div className="rt-row rt-gap">
            <Pill tone={s.severity.toLowerCase()}>{s.severity}</Pill>
            <Pill>{s.platform}</Pill>
            <Pill>{reviews[s.id] || s.status}</Pill>
          </div>
          {!demo&&<Explanation row={ranking.byId.get(s.id)}/>}
          <p className="rt-evidence-text">{s.text}</p>
          <dl className="rt-dl">
            <dt>Source</dt>
            <dd>{s.source}</dd>
            <dt>Observed</dt>
            <dd>{s.date ? new Date(s.date).toLocaleString() : "Unknown"}</dd>
            <dt>Source claim</dt>
            <dd>Not independently verified</dd>
            {demo && <><dt>Relevance score</dt>
            <dd>
              {s.score ?? "Unavailable"}
              {s.score !== null ? " / 100 · simulated" : ""}
            </dd></>}
            <dt>Forward origin</dt>
            <dd>{s.forwardedFrom || (s.forwardHidden?"Origin hidden or unavailable":"No forwarding reference recorded")}</dd>
            {s.aiRelevance&&<><dt>Local AI relevance</dt><dd>{s.aiRelevance}{s.aiScore!=null?" · "+s.aiScore.toFixed(4)+" / threshold 0.53":""}</dd></>}
          </dl>
          {s.platform === "Telegram" && <p className="rt-footnote">Local AI checks relevance on configured public broadcasts. A relevance label does not verify the reported incident.</p>}
          {!demo && !s.platform.startsWith("Dark") && <RelevanceCheck key={s.id} signal={s} endpoint={urls.telegram} />}
          <h3>Extracted observables</h3>
          {s.indicators.length ? (
            s.indicators.map((i) => (
              <code className="rt-code-chip" key={i}>
                {i}
              </code>
            ))
          ) : (
            <p className="rt-muted">
              No associated observable values supplied.
            </p>
          )}
          <h3>ATT&CK mentions — analyst review required</h3>
          {s.attackCandidates?.length ? s.attackCandidates.map((candidate) => <p key={candidate.technique_id}><strong>{candidate.technique_id}</strong> · unreviewed explicit mention<br />{candidate.evidence_excerpt}</p>) : <p className="rt-muted">No explicit ATT&CK technique ID found; this record is not automatically mapped.</p>}
          <p className="rt-notice">
            A relevant post or repeated claim is not proof of a breach. Verify
            context and provenance before taking action.
          </p>
          {demo && (
            <div className="rt-row rt-gap">
              <Button
                primary
                icon="check"
                onClick={() => {
                  setReviews((r) => ({ ...r, [s.id]: "Reviewed" }));
                  setDetail(null);
                  notify("Demo evidence marked as reviewed.");
                }}
              >
                Mark reviewed
              </Button>
              <Button
                onClick={() => {
                  setReviews((r) => ({ ...r, [s.id]: "Dismissed" }));
                  setDetail(null);
                  notify("Demo evidence dismissed.");
                }}
              >
                Dismiss
              </Button>
            </div>
          )}
        </>
      ),
    });
  const signalTable = (rows: Signal[], compact = false) => (
    <>
    {!compact && pages(rows.length)}
    <div className="rt-table-wrap">
      <table className="rt-table">
        <thead>
          <tr>
            <th>Signal / context</th>
            <th>Source</th>
            <th>Priority</th>
            {!compact && <th>Observed</th>}
            <th>
              <span className="rt-sr">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {(compact ? rows : rows.slice(pageStart(rows.length), pageStart(rows.length)+pageSize)).map((s) => (
            <tr key={s.id}>
              <td>
                <button
                  className="rt-title-link"
                  onClick={() => detailSignal(s)}
                >
                  {s.title}
                </button>
                <small>
                  {s.id} <span>·</span> {reviews[s.id] || s.status}
                </small>
              </td>
              <td>
                <span
                  className="rt-source-dot"
                  style={
                    {
                      "--source": platformColors[s.platform] || "#ebf3ec",
                    } as CSSProperties
                  }
                />
                {s.platform}
                <small>{s.source}</small>
              </td>
              <td>
                {demo?<Pill tone={s.severity.toLowerCase()}>{s.severity}</Pill>:<b>{ranking.byId.get(s.id)?.score} / 100</b>}
                <small>{s.collectionKind}{s.aiScore!=null?" · AI "+s.aiScore.toFixed(4):""}</small>
              </td>
              {!compact && <td className="rt-muted">{timeAgo(s.date)}</td>}
              <td>
                <button
                  className="rt-icon-btn"
                  aria-label={`Inspect ${s.id}`}
                  onClick={() => detailSignal(s)}
                >
                  <Icon name="arrow" size={16} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <Empty />}
    </div>
    </>
  );
  const exportReport = () => {
    downloadFile(
      `redtraces-${demo ? "demo" : "live"}-report.json`,
      JSON.stringify(
        {
          mode: demo ? "synthetic-demo" : "live",
          generated_at: new Date().toISOString(),
          range_days: days,
          scope:
            "Currently loaded records filtered by time and search; not the entire database",
          signals,
          indicators,
          artifacts: data.artifacts,
        },
        null,
        2,
      ),
    );
    notify("Report exported with its data mode and scope.");
  };
  const demoOnly = (body: ReactNode) =>
    demo ? (
      body
    ) : (
      <Panel>
        <Empty
          title="No live records are exposed for this module"
          text="The connected API does not currently provide this workflow. Configure the corresponding backend before using it; results are never fabricated."
        />
      </Panel>
    );
  const candidateCards = () => (
    <div className="rt-card-grid">
      {candidates
        .filter((c) =>
          `${c.name} ${c.reason}`.toLowerCase().includes(query.toLowerCase()),
        )
        .map((c) => (
          <Panel key={c.name} className="rt-candidate">
            <div className="rt-row rt-between">
              <span
                className="rt-source-icon"
                style={{ color: platformColors[c.platform] }}
              >
                <Icon
                  name={c.platform === "Telegram" ? "send" : "globe"}
                  size={22}
                />
              </span>
              <Pill tone={c.state === "Rejected" ? "low" : "purple"}>
                {c.state}
              </Pill>
            </div>
            <h3>{c.name}</h3>
            <p>{c.reason}</p>
            <div className="rt-candidate-score">
              <span>Content relevance</span>
              <Score value={c.score} />
            </div>
            <div className="rt-row rt-between rt-muted">
              <span>
                {c.relevant} relevant / {c.posts} sampled posts
              </span>
              <span>{c.platform}</span>
            </div>
            <div className="rt-row rt-gap rt-card-actions">
              <Button
                primary
                disabled={c.state === "Monitoring"}
                icon="plus"
                onClick={() => {
                  setCandidates((a) =>
                    a.map((x) =>
                      x.name === c.name ? { ...x, state: "Monitoring" } : x,
                    ),
                  );
                  notify("Demo source retained. No real channel was joined.");
                }}
              >
                Retain source
              </Button>
              <Button
                disabled={c.state === "Rejected"}
                onClick={() => {
                  setCandidates((a) =>
                    a.map((x) =>
                      x.name === c.name ? { ...x, state: "Rejected" } : x,
                    ),
                  );
                  notify("Demo source rejected.");
                }}
              >
                Reject
              </Button>
            </div>
          </Panel>
        ))}
    </div>
  );
  let content: ReactNode;
  if (view === "library") content = <><Library query={query}/><ImportedPairs/></>;
  else if (view==="decisions") content=<><LiveQualification key="decisions" base={urls.telegram} stories/><LocalAnalyzer/></>;
  else if (view==="priority") content=<EvidenceQueue mode="priority" rows={findings} inspect={detailSignal}/>;
  else if (view === "benchmarks") content = <Benchmarks/>;
  else if (view === "overview")
    content = (
      <>
        <AtlasHero active={agencyMotion} go={visit}/>
        <div className="si-pair"><SocialMix/><LocalAnalyzer/></div>
        <div className="rt-stats">
          <Stat
            label="Loaded signals"
            value={signals.length}
            sub={days ? `In the last ${days} ${days === 1 ? "day" : "days"}` : "All loaded collector records"}
            icon="pulse"
            index={0}
          />
          <Stat
            label="High-priority signals"
            value={high}
            sub="Review priority of 50 or above"
            icon="shield"
            index={1}
          />
          <Stat
            label="Extracted observables"
            value={indicators.length}
            sub="Context verification required"
            icon="scan"
            index={2}
          />
          <Stat
            label="Observed sources"
            value={sources.length}
            sub="In the selected signal set"
            icon="network"
            index={3}
          />
        </div>
        <div className="rt-chart-grid">
          <Panel
            title="Signal activity"
            sub="Your collection footprint over time"
            action={
              <Pill>
                {days ? `Last ${days} ${days === 1 ? "day" : "days"}` : "Loaded date range"}
              </Pill>
            }
          >
            <ActivityChart signals={signals} days={days} />
          </Panel>
          <Panel
            title="Source distribution"
            sub={fullCollection?"Verified Telegram posts and loaded records by source":"Loaded records matching this filter"}
            action={<Icon name="globe" />}
          >
            <SourceDonut signals={signals} full={fullCollection} />
          </Panel>
        </div>
        <div className="rt-lower-grid">
          <Panel
            title="Signals worth a closer look"
            sub={
              demo
                ? "Synthetic scenarios · unverified claims"
                : "Loaded evidence · review before action"
            }
            action={
              <button className="rt-text-btn" onClick={() => go("signals")}>
                View all <Icon name="arrow" size={14} />
              </button>
            }
          >
            {signalTable(signals.slice(0, 4), true)}
          </Panel>
          <Panel
            title="Investigation focus"
            sub="Turn monitoring into a mission"
            className="rt-focus-panel"
          >
            {(demo ? watches.filter((w) => w.enabled) : [])
              .slice(0, 3)
              .map((w, i) => (
                <button
                  key={w.name}
                  className="rt-focus-item"
                  onClick={() => {
                    go("signals");
                    setQuery(w.name.split(" ")[0]);
                  }}
                >
                  <span className="rt-focus-avatar">
                    {w.name
                      .split(" ")
                      .map((s) => s[0])
                      .join("")
                      .slice(0, 2)}
                  </span>
                  <span>
                    <b>{w.name}</b>
                    <small>
                      {
                        signals.filter((s) =>
                          (s.title + " " + s.text)
                            .toLowerCase()
                            .includes(w.name.toLowerCase()),
                        ).length
                      }{" "}
                      matching signals
                    </small>
                  </span>
                  <Icon name="arrow" size={15} />
                </button>
              ))}
            {!demo && (
              <p className="rt-muted">
                Live watchlist execution is not connected.
              </p>
            )}
            <button className="rt-add-focus" onClick={() => go("watchlists")}>
              <Icon name="plus" size={16} /> Create a focused watchlist
            </button>
          </Panel>
        </div>
        <OverviewLinks go={visit}/>
      </>
    );
  else if (view === "signals")
    content = (
      <Panel
        title="Collected signals"
        sub={`${signals.length} records in this view`}
        action={
          <select
            aria-label="Filter by platform"
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
          >
            <option>All platforms</option>
            {Object.keys(platformColors).map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        }
      >
        {signalTable(signals)}
      </Panel>
    );
  else if (!demo && view === "qualification")
    content = <LiveQualification key="qualification" base={urls.telegram} />;
  else if (!demo && view === "tracing") {
    const telegram = signals.filter(s => s.platform === "Telegram");
    const visible = telegram.filter(s => s.forwardedFrom);
    const hidden = telegram.filter(s=>s.forwardHidden).length;
    content = <Panel title="Forward tracing" sub="Telegram API records in the selected period. Public preview text without forwarding headers is excluded.">
      <div className="ev-kpis">
        <div><small>Telegram records checked</small><b>{telegram.length.toLocaleString()}</b></div>
        <div><small>Hidden origin</small><b>{hidden}</b></div>
        <div><small>With visible origin</small><b>{visible.length}</b></div>
        <div><small>No forwarding reference</small><b>{telegram.length - visible.length - hidden}</b></div>
      </div>
      {visible.length ? <div className="rt-connection-grid">{visible.map(s=><article className="rt-connection-card" key={s.id}><small>Forwarded from</small><h3>{s.forwardedFrom}</h3><p>Received in {s.source}</p><p>{s.title}</p><small>Intermediate hops and original author are unknown.</small><button type="button" className="rt-btn" onClick={()=>detailSignal(s)}>Inspect forwarded post</button></article>)}</div>
        : <Empty title={telegram.length ? "No visible forwarding origins in these records" : "No Telegram records loaded in this time range"} text="A missing origin does not prove that a post was original. Hidden origins are never inferred." />}
    </Panel>;
  }
  else if (!demo && view === "watchlists")
    content = <WatchDesk rows={signals} inspect={detailSignal} />;
  else if (view === "watchlists")
    content = demoOnly(
      <>
        <div className="rt-inline-note">
          <Icon name="target" />
          <span>
            Watchlists capture organizations, aliases and context. Demo changes
            are browser-local.
          </span>
          <Button
            primary
            icon="plus"
            onClick={() =>
              setDetail({
                title: "New target watchlist",
                label: "FOCUSED MONITORING · DEMO",
                body: (
                  <WatchForm
                    save={(w) => {
                      setWatches((a) => [...a, w]);
                      setDetail(null);
                      notify("Demo watchlist saved.");
                    }}
                  />
                ),
              })
            }
          >
            New watchlist
          </Button>
        </div>
        <div className="rt-card-grid">
          {watches.map((w, i) => (
            <Panel key={i} className="rt-watch-card">
              <div className="rt-row rt-between">
                <span className="rt-focus-avatar">
                  {w.name.slice(0, 2).toUpperCase()}
                </span>
                <button
                  role="switch"
                  aria-checked={w.enabled}
                  aria-label={`Enable ${w.name}`}
                  className={`rt-switch ${w.enabled ? "on" : ""}`}
                  onClick={() =>
                    setWatches((a) =>
                      a.map((v, j) =>
                        j === i ? { ...v, enabled: !v.enabled } : v,
                      ),
                    )
                  }
                >
                  <i />
                </button>
              </div>
              <h3>{w.name}</h3>
              <code>{w.domain || "No domain specified"}</code>
              <p>{w.keywords}</p>
              <div className="rt-row rt-between">
                <Pill tone={w.enabled ? "purple" : ""}>
                  {w.enabled ? "Monitoring · demo" : "Paused"}
                </Pill>
                <button
                  className="rt-text-btn"
                  onClick={() => {
                    go("signals");
                    setQuery(w.name.split(" ")[0]);
                  }}
                >
                  View signals <Icon name="arrow" size={14} />
                </button>
              </div>
            </Panel>
          ))}
        </div>
      </>,
    );
  else if (view === "qualification")
    content = demoOnly(
      <>
        <section className="rt-pipeline">
          {[
            ["target", "Define scope", "Aliases + context"],
            ["search", "Discover sources", "Public candidate feeds"],
            ["filter", "Sample content", "Relevance over names"],
            ["check", "Retain & monitor", "Review-backed decisions"],
          ].map((s, i) => (
            <div key={s[1]}>
              <span>0{i + 1}</span>
              <Icon name={s[0]} size={23} />
              <h3>{s[1]}</h3>
              <p>{s[2]}</p>
              {i < 3 && <Icon name="arrow" />}
            </div>
          ))}
        </section>
        <div className="rt-inline-note">
          <Icon name="compass" />
          <span>
            Simulated qualification. Scores reflect sample content, not the
            channel name. Real joining remains disabled.
          </span>
          <Button
            icon="refresh"
            onClick={() => {
              setCandidates(initialCandidates);
              notify("Demo candidate sample reset. No network discovery ran.");
            }}
          >
            Reset sample
          </Button>
        </div>
        {candidateCards()}
      </>,
    );
  else if (["iocs", "confidence", "risk", "stix"].includes(view))
    content = (
      <>
        {view === "risk" && !demo && <Investigations api={urls.telegram} mode="risk" />}
        {view === "confidence" && !demo && <Corroboration rows={signals} inspect={detailSignal} />}
        {(view === "iocs" || view === "confidence") && <IOCReputation api={urls.telegram} />}
        <div className="rt-stats three">
          <Stat
            label="Loaded observables"
            value={indicators.length}
            sub="Filtered by selected date range"
            icon="scan"
          />
          <Stat
            label="Recorded sightings"
            value={indicators.reduce((a, i) => a + i.sightings, 0)}
            sub="Repeated observations included"
            icon="layers"
            index={1}
          />
          <Stat
            label={view === "stix" ? "STIX artifacts" : "Observable types"}
            value={
              view === "stix"
                ? data.artifacts.filter((a) => a.type === "stix").length
                : new Set(indicators.map((i) => i.type)).size
            }
            sub={demo ? "Synthetic demonstration" : "Connected store records"}
            icon="cube"
            index={2}
          />
        </div>
        <Panel
          title={
            view === "confidence"
              ? "Evidence-ranked observables"
              : view === "risk"
                ? "Review priority"
                : view === "stix"
                  ? "Structured intelligence store"
                  : "Observable inventory"
          }
          sub={
            view === "risk"
              ? "Each observable inherits the highest review priority among its linked posts in this period. Case scoring uses separate evidence."
              : view === "confidence"
                ? "Sightings show repeated observations, not proof of maliciousness. Confidence requires a connected scoring service."
                : "An extracted domain, URL or IP is not automatically malicious."
          }
          action={
            <Button
              icon="download"
              onClick={() => {
                downloadFile(
                  `redtraces-${demo ? "demo" : "live"}-observables.json`,
                  JSON.stringify(
                    view === "stix"
                      ? observableBundle(indicators, demo)
                      : indicators,
                    null,
                    2,
                  ),
                );
                notify(
                  view === "stix"
                    ? "STIX observable bundle downloaded. Unsupported types are omitted."
                    : "Observables exported.",
                );
              }}
            >
              Export {view === "stix" ? "STIX" : "JSON"}
            </Button>
          }
        >
          {pages(indicators.length)}
          <div className="rt-table-wrap">
            <table className="rt-table">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Observable</th>
                  <th>Sightings</th>
                  <th>
                    {view === "confidence"
                      ? "Evidence score"
                      : "Priority score"}
                  </th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {[...indicators]
                  .sort(
                    (a, b) =>
                      (view === "confidence"
                        ? b.confidence || 0
                        : b.score || 0) -
                      (view === "confidence"
                        ? a.confidence || 0
                        : a.score || 0),
                  )
                  .slice(pageStart(indicators.length),pageStart(indicators.length)+pageSize)
                  .map((i) => (
                    <tr key={i.id}>
                      <td>
                        <Pill>{i.type}</Pill>
                      </td>
                      <td>
                        <button
                          className="rt-title-link rt-mono"
                          onClick={() =>
                            setDetail({
                              title: i.value,
                              label: "OBSERVABLE EVIDENCE",
                              body: (
                                <>
                                  <dl className="rt-dl">
                                    <dt>Type</dt>
                                    <dd>{i.type}</dd>
                                    <dt>Source</dt>
                                    <dd>{i.source}</dd>
                                    <dt>Sightings</dt>
                                    <dd>{i.sightings}</dd>
                                    <dt>Last observed</dt>
                                    <dd>{i.date}</dd>
                                    <dt>Assessment</dt>
                                    <dd>
                                      {demo
                                        ? "Synthetic example; not malicious infrastructure"
                                        : "Unverified observable"}
                                    </dd>
                                  </dl>
                                  <p className="rt-notice">
                                    Repeat sightings strengthen evidence of
                                    observation, not evidence of malicious
                                    intent.
                                  </p>
                                </>
                              ),
                            })
                          }
                        >
                          {i.value}
                        </button>
                        <small>{i.id}</small>
                      </td>
                      <td>{i.sightings}×</td>
                      <td>
                        <Score
                          value={view === "confidence" ? i.confidence : i.score}
                        />
                      </td>
                      <td className="rt-muted">{i.source}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
            {!indicators.length && <Empty />}
          </div>
        </Panel>
        {view === "stix" && (
          <p className="rt-footnote">
            Exports use STIX 2.1 cyber-observable objects for supported IPs,
            domains and URLs. No maliciousness assertion is added.
          </p>
        )}
      </>
    );
  else if (view === "noise")
    content = (
      <>
        {!inferenceOnly && <>
        {!demo&&<><EvidenceQueue mode="noise" rows={findings} inspect={detailSignal}/><SavedNews/></>}
        <div className="rt-stats three">
          <Stat
            label="Processed messages"
            value={data.noise.processed}
            sub="Separate collector counters since reset"
            icon="layers"
          />
          <Stat
            label="Accepted"
            value={data.noise.accepted}
            sub="Retained for downstream analysis"
            icon="check"
          />
          <Stat
            label="Filtered out"
            value={data.noise.rejected}
            sub="Duplicates, off-topic and spam"
            icon="filter"
          />
        </div>
        <div className="rt-chart-grid">
          <Panel
            title="Why content was filtered"
            sub="Counts from the filtering pipeline"
          >
            <div className="rt-bars">
              {Object.entries(data.noise.reasons).map(([reason, n]) => (
                <button
                  key={reason}
                  disabled={!demo} onClick={() => setNoiseFilter(reason)}
                  className={noiseFilter === reason ? "active" : ""}
                >
                  <span>{reason}</span>
                  <span className="rt-bar-track">
                    <i
                      style={{
                        width: `${(n / Math.max(data.noise.rejected, 1)) * 100}%`,
                      }}
                    />
                  </span>
                  <b>{n}</b>
                </button>
              ))}
            </div>
            {!data.noise.rejected && (
              <Empty title="No filtering counters reported" />
            )}
          </Panel>
          <Panel
            title="Processing stages"
            sub="Counts reported for each detector"
          >
            <div className="rt-step-list">
              {Object.entries(data.noise.detectors).map(([n, v], i) => (
                <div key={n}>
                  <span>0{i + 1}</span>
                  <b>{n}</b>
                  <Pill>{v}</Pill>
                </div>
              ))}
            </div>
            <p className="rt-footnote">
              {demo
                ? "Illustrative counters, not evidence of a deployed BERT or FastText model."
                : "Live counters are reported by the collector; availability depends on Redis configuration."}
            </p>
          </Panel>
        </div>
        </>}
        <Panel
          title="AI-assisted relevance triage"
          sub={
            (aiProfile === "v4" ? data.noise.relevance_model?.v4?.model : aiProfile === "review" ? data.noise.relevance_model?.review?.model : aiProfile === "social" ? data.noise.relevance_model?.social?.model : data.noise.relevance_model?.model) ??
            "Local model status is not available from the core API."
          }
          action={
            <Pill tone={data.noise.relevance_model?.available ? "high" : "low"}>
              {data.noise.relevance_model?.available ? "MODEL LOADED" : "UNAVAILABLE"}
            </Pill>
          }
        >
          {data.noise.relevance_model?.available ? (
            <>
              {aiProfile === "report" && <><div className="rt-step-list">
                <div><span>01</span><b>Frozen test accuracy</b><Pill>{(data.noise.relevance_model.test_accuracy * 100).toFixed(1)}%</Pill></div>
                <div><span>02</span><b>Relevant-message recall</b><Pill>{(data.noise.relevance_model.test_relevant_recall * 100).toFixed(1)}%</Pill></div>
                <div><span>03</span><b>Test examples</b><Pill>{data.noise.relevance_model.test_rows.toLocaleString()}</Pill></div>
                <div><span>04</span><b>Automatic rejection</b><Pill>{data.noise.relevance_model.auto_filter ? "Enabled" : "Off · advisory only"}</Pill></div>
              </div>
              <p className="rt-footnote">
                {data.noise.relevance_model.scope}. Evaluation: {data.noise.relevance_model.evaluation_domain}. These figures are not measured on Telegram or dark-forum conversations; treat the prediction as a review aid, not a maliciousness verdict.
              </p></>}
              <div className="rt-form">
                <label>
                  English relevance model
                  <select value={aiProfile} disabled={aiBusy} onChange={e => { setAiProfile(e.target.value); setAiResult(null); }}>
                    <option value="report">Formal reports · pilot</option>
                    {data.noise.relevance_model.v4?.available && <option value="v4">Social v4 · Full coverage</option>}
                    {data.noise.relevance_model.review?.available && <option value="review">Social posts · Analyst review</option>}
                    <option value="social" disabled={!data.noise.relevance_model.social?.available}>Social posts · {data.noise.relevance_model.social?.model || "unavailable"}</option>
                  </select>
                </label>
                {aiProfile === "v4" && data.noise.relevance_model.v4?.available && <div className="rt-step-list">
                  <div><span>01</span><b>English social post classifier</b><Pill>SecureBERT ensemble</Pill></div>
                  <div><span>02</span><b>Relevance threshold</b><Pill>0.53</Pill></div>
                  <p className="rt-footnote">Short or unsupported posts need a manual check. Use AI decisions to inspect Telegram samples.</p>
                </div>}
                {aiProfile === "review" && <div className="rt-step-list">
                  <div><span>01</span><b>Full benchmark accuracy · 2,550 posts</b><Pill>84.75%</Pill></div>
                  <div><span>02</span><b>Accuracy on 1,989 decided posts</b><Pill>91.86%</Pill></div>
                  <div><span>03</span><b>Decision coverage</b><Pill>78%</Pill></div>
                  <div><span>04</span><b>Deferred to analyst</b><Pill>561 · 22%</Pill></div>
                  <p className="rt-footnote">Historical English CyberTweets benchmark. Uncertain messages require manual review. Nothing is discarded or submitted.</p>
                </div>}
                {aiProfile === "social" && data.noise.relevance_model.social?.available && (
                  <p className="rt-footnote">{data.noise.relevance_model.social.model} · {(data.noise.relevance_model.social.test_accuracy * 100).toFixed(2)}% accuracy
                    {" · "}{(data.noise.relevance_model.social.test_relevant_recall * 100).toFixed(2)}% recall on {data.noise.relevance_model.social.test_rows.toLocaleString()} CyberTweets benchmark posts. Not evaluated on this live feed.</p>
                )}
                <label>
                  Try an English message locally
                  <textarea
                    disabled={aiBusy}
                    value={aiText}
                    maxLength={20000}
                    onChange={(event) => { setAiText(event.target.value); setAiResult(null); }}
                    placeholder="Paste a message to check whether the pilot considers it CTI-relevant. This endpoint does not store the submitted text."
                  />
                </label>
                <Button primary disabled={aiBusy || !aiText.trim()} onClick={classifyWithAI}>
                  {aiBusy ? "Checking…" : "Classify message"}
                </Button>
                {aiResult && (
                  <p className="rt-footnote" role="status">
                    Result: <b>{aiResult.label === "manual_review" ? "Manual review required" : aiResult.label}</b> · {aiResult.model}
                    {aiResult.margin !== null && ` · decision margin ${aiResult.margin.toFixed(3)} (not a probability)`}
                  </p>
                )}
              </div>
            </>
          ) : (
            <Empty title="Model status unavailable" text="Start the core API and check its AI status before relying on classification." />
          )}
        </Panel>
        {!demo&&!inferenceOnly&&<ImportedPairs/>}
        {demo && (
          <Panel
            title="Decision inspection"
            action={
              <Button onClick={() => setNoiseFilter("All decisions")}>
                All decisions
              </Button>
            }
          >
            <div className="rt-decision-list">
              {["Duplicates", "Off-topic", "Spam"]
                .filter(
                  (r) => noiseFilter === "All decisions" || noiseFilter === r,
                )
                .map((r) => (
                  <article key={r}>
                    <Pill tone="low">{r}</Pill>
                    <div>
                      <h3>
                        {
                          (
                            {
                              Duplicates:
                                "Previously seen report reposted without new context",
                              "Off-topic":
                                "Product promotion with no threat context",
                              Spam: "Repeated referral links and advertisements",
                            } as Record<string, string>
                          )[r]
                        }
                      </h3>
                      <p>
                        Example decision · retained in the audit trail, excluded
                        from the analyst feed.
                      </p>
                    </div>
                    <Icon name="filter" />
                  </article>
                ))}
            </div>
          </Panel>
        )}
      </>
    );
  else if (view === "tracing")
    content = demoOnly(
      <>
        <Panel
          title="Visible provenance"
          sub="Observed forward metadata, with an explicit boundary around what is unknown"
        >
          <div className="rt-trace-flow">
            {[
              ["Research Archive", "Source message · available"],
              ["Signal Exchange", "Observed forward · available"],
              ["RedTraces", "Collection record · preserved"],
            ].map((n, i) => (
              <div key={n[0]}>
                <span className="rt-trace-node">
                  <Icon name={i === 2 ? "shield" : "send"} size={25} />
                </span>
                <h3>{n[0]}</h3>
                <p>{n[1]}</p>
                {i < 2 && (
                  <span className="rt-trace-arrow">
                    Visible edge <Icon name="arrow" />
                  </span>
                )}
              </div>
            ))}
          </div>
          <p className="rt-notice">
            Synthetic path. Telegram forwarding metadata does not expose a
            complete hop history. Hidden or copied origins remain unknown; this
            is not person attribution.
          </p>
        </Panel>
        <Panel
          title="Forwarded sample messages"
          sub="Inspect each record for its reported source"
        >
          {signalTable(signals.filter((s) => s.forwardedFrom))}
        </Panel>
      </>,
    );
  else if (view === "attack" || view === "investigations")
    content = <Investigations key={view} api={urls.telegram} mode={view} />;
  else if (view === "falseflag")
    content = <FalseFlagReview />;
  else if (view === "correlation")
    content = (
      <>
        {!demo && <Investigations api={urls.telegram} mode="correlation" />}
        <Panel
          title="Source constellation"
          sub="Source-to-platform membership only; edges do not imply shared actors or campaigns"
        >
          <div className="rt-constellation">
            <div className="rt-constellation-center">
              <Icon name="shield" size={34} />
              <b>{signals.length}</b>
              <span>signals</span>
            </div>
            {countsBy(signals, (s) => s.platform).sort(([a],[b])=>Number(a==="Auto-discovery")-Number(b==="Auto-discovery")).map(([p, n], i, platforms) => (
              <button
                key={p}
                className="rt-constellation-node"
                style={
                  {
                    "--n": i,
                      "--angle": `${i * 360 / platforms.length}deg`,
                    "--source": platformColors[p],
                  } as CSSProperties
                }
                onClick={() => {
                  go("signals");
                  setPlatform(p);
                }}
              >
                <Icon name={p === "Telegram" ? "send" : "globe"} size={21} />
                <b>{p}</b>
                <span>{n} signals</span>
              </button>
            ))}
          </div>
        </Panel>
        <Panel title="Observed source relationships">
          <div className="rt-source-grid">
            {sources.map(([s, n]) => (
              <button
                key={s}
                className="rt-source-tile"
                onClick={() => {
                  go("signals");
                  setQuery(s);
                }}
              >
                <Icon name="network" />
                <b>{s}</b>
                <span>{n} collected signals</span>
                <Icon name="arrow" size={16} />
              </button>
            ))}
          </div>
        </Panel>
      </>
    );
  else if (view === "sources")
    content = (
      <>
      <LiveConnections urls={urls} signals={data.signals} navigate={go} />
      <Panel
        title="Source inventory"
        sub="Select a source to inspect its collected messages"
      >
        <div className="rt-source-grid">
          {sources.map(([s, n]) => (
            <button
              key={s}
              className="rt-source-tile"
              onClick={() => {
                go("signals");
                setQuery(s);
              }}
            >
              <Icon name="globe" />
              <b>{s}</b>
              <span>{n} signals</span>
              <Icon name="arrow" size={16} />
            </button>
          ))}
        </div>
        {!sources.length && <Empty />}
      </Panel>
      </>
    );
  else if (view === "rules")
    content = (
      <>
        <Panel
          title="Detection rule workbench"
          sub="Sigma matches log events. YARA matches file content. Both need testing before use."
        >
          <form
            className="rt-rule-form"
            onSubmit={(e) => {
              e.preventDefault();
              const escaped = JSON.stringify(ruleValue);
              const content =
                ruleType === "Sigma"
                  ? `title: ${JSON.stringify(ruleName)}\nid: ${crypto.randomUUID()}\nstatus: experimental\ndescription: Local draft for analyst review; not deployed.\nlogsource:\n  category: network_connection\n  product: windows\ndetection:\n  selection:\n    DestinationIp: ${escaped}\n  condition: selection\nfalsepositives:\n  - Legitimate connections to the same destination\nlevel: low\n`
                  : `rule redtraces_local_draft {\n  meta:\n    description = ${JSON.stringify(ruleName)}\n    status = "Draft - review required"\n  strings:\n    $observable = ${escaped} ascii wide\n  condition:\n    $observable\n}\n`;
              downloadFile(
                `redtraces-draft.${ruleType === "Sigma" ? "yml" : "yar"}`,
                content,
                "text/plain",
              );
              notify("Local draft downloaded. Nothing was deployed.");
            }}
          >
            <label>
              Rule format
              <select
                value={ruleType}
                onChange={(e) => setRuleType(e.target.value)}
              >
                <option>Sigma</option>
                <option>YARA</option>
              </select>
            </label>
            <label>
              Rule title
              <input
                required
                maxLength={120}
                value={ruleName}
                onChange={(e) => setRuleName(e.target.value)}
              />
            </label>
            <label>
              {ruleType === "Sigma"
                ? "Destination IPv4 (log field)"
                : "Literal string to match"}
              <input
                required
                maxLength={200}
                pattern={
                  ruleType === "Sigma"
                    ? "(?:(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])\\.){3}(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
                    : undefined
                }
                value={ruleValue}
                onChange={(e) => setRuleValue(e.target.value)}
              />
            </label>
            <button className="rt-btn rt-primary" type="submit">
              <Icon name="download" size={16} /> Download draft
            </button>
          </form>
          <p className="rt-notice">
            Drafts are generated locally. Sigma requires matching telemetry
            fields; YARA string matches are not proof of malware. Review false
            positives in a lab.
          </p>
        </Panel>
        {!demo && <ArtifactDesk rows={signals} inspect={detailSignal} useDraft={useDraft} mode="rules" />}
        <Panel title="Available artifacts">
          {!data.artifacts.some(a=>a.type!=="stix") && <p className="rt-footnote">The server has no saved rules. Drafts downloaded above remain local files.</p>}
          <div className="rt-artifacts">
            {data.artifacts
              .filter((a) => a.type !== "stix")
              .map((a) => (
                <article key={a.name}>
                  <span className="rt-source-icon">
                    <Icon name="code" />
                  </span>
                  <div>
                    <h3>{a.name}</h3>
                    <p>{a.status}</p>
                  </div>
                  <Pill>{a.type.toUpperCase()}</Pill>
                </article>
              ))}
          </div>
        </Panel>
      </>
    );
  else if (view === "siem")
    content = (
      <>
      {!demo && <ResponseReadiness base={urls.telegram} openQueue={()=>go("investigations")} attempts={data.deployments.length} />}
      <Panel
        title="Deployment audit"
        sub="Read-only deployment history. This interface does not push rules into production."
      >
        <div className="rt-table-wrap">
          <table className="rt-table">
            <thead>
              <tr>
                <th>Artifact</th>
                <th>Destination</th>
                <th>Status</th>
                <th>Attempted</th>
              </tr>
            </thead>
            <tbody>
              {data.deployments.map((d, i) => (
                <tr key={i}>
                  <td>{String(d.artifact_id || "—")}</td>
                  <td>{String(d.siem_type || "—")}</td>
                  <td>
                    <Pill>{String(d.status || "Unknown")}</Pill>
                  </td>
                  <td>{String(d.attempted_at || "—")}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.deployments.length && (
            <Empty
              title="No deployments recorded"
              text="Generated drafts are not deployed automatically."
            />
          )}
        </div>
      </Panel></>
    );
  else if (!demo && view === "review")
    content = <>
      <ArtifactDesk rows={signals} inspect={detailSignal} useDraft={useDraft} mode="review" />
      <Panel title="Unreviewed source evidence" sub="Recent source records with observable values. Record formal decisions in the analyst queue."
        action={<Button onClick={()=>go("investigations")}>Open analyst queue</Button>}>
        {signalTable(signals.filter(s=>s.status==="Unreviewed" && s.indicators.length>0).slice(0,30))}
      </Panel>
    </>;
  else if (view === "review")
    content = (
      <Panel
        title="Review queue"
        sub="Inspect evidence and record a browser-local review decision"
      >
        {signalTable(
          signals.filter((s) => s.status === "Needs review" && !reviews[s.id]),
        )}
      </Panel>
    );
  else if (view === "report")
    content = (
      <Panel
        title="Intelligence situation report"
        sub={`${demo ? "Synthetic demonstration" : "Loaded live data"} · generated ${new Date().toLocaleDateString("en-GB")}`}
        action={
          <Button primary icon="download" onClick={exportReport}>
            Export report
          </Button>
        }
      >
        <div className="rt-report">
          <h3>Scope and collection</h3>
          <p>
            This view contains {signals.length} messages from {sources.length}{" "}
            observed sources over {days ? `the selected ${days}-day period` : "the loaded date range"}. It includes{" "}
            {indicators.length} extracted observables and {high} high-priority
            messages. Counts refer to loaded, filtered records, not the entire
            database.
          </p>
          <h3>Analyst interpretation</h3>
          <p>
            Source claims require verification. Observables support
            investigation but do not establish maliciousness. Repeated posts and
            visible forwards can preserve context without proving an actor
            relationship or a complete propagation history.
          </p>
          <h3>Outputs and readiness</h3>
          <p>
            {data.artifacts.length} artifacts are listed. Detection drafts
            require independent testing and approval.{" "}
            {demo
              ? "All data in this report is synthetic. No collection, joining, model training or SIEM deployment was performed by the demonstration."
              : "Live mode displays only records returned by connected APIs. Missing modules are shown as unavailable rather than filled with sample records."}
          </p>
          <h3>Next review actions</h3>
          <ol>
            <li>Verify claims and inspect their source context.</li>
            <li>Validate observables before creating detection content.</li>
            <li>Review irrelevant sources and duplicate content.</li>
            <li>Document gaps in provenance and model evaluation.</li>
          </ol>
        </div>
      </Panel>
    );
  else if (["reddit", "darkweb", "autodiscovery"].includes(view)) {
    const p = ({ reddit: "Reddit", darkweb: "Dark web", autodiscovery: "Auto-discovery" } as Record<string, string>)[view];
    const rows = signals.filter((s) => s.platform === p);
    content = (
      <>
        {view === "darkweb" && <>{!demo && <BulletinReview />}<DarkWebClaims /></>}
        <div className="rt-stats three">
          <Stat label={`${p} signals`} value={rows.length} sub="Loaded live records" icon="pulse" />
          <Stat label="Observed sources" value={new Set(rows.map((s) => s.source)).size} sub="Distinct source identifiers" icon="layers" index={1} />
          <Stat label="Extracted observables" value={rows.reduce((n, s) => n + s.indicators.length, 0)} sub="Retained with source context" icon="scan" index={2} />
        </div>
        <Panel title={`${p} intelligence feed`} sub="Collected records with source and observation time">
          {signalTable(rows)}
        </Panel>
      </>
    );
  }
  else if (view === "connections")
    content = (
      <>
      <LiveConnections urls={urls} signals={data.signals} navigate={go} />
      <div className="rt-legacy">
        <Connections urls={urls} setUrls={setUrls} />
      </div>
      </>
    );
  else {
    const p = (
      {
        telegram: "Telegram",
        forums: "Dark forums",
        twitter: "X",
        facebook: "Facebook",
        instagram: "Instagram",
      } as Record<string, string>
    )[view];
    content = demo ? (
      <Panel
        title={`${p} collection preview`}
        sub="Synthetic sample feed. Switch to Live to use the existing collector controls."
      >
        {signalTable(signals.filter((s) => s.platform === p))}
      </Panel>
    ) : (
      <>
      {view==="telegram"&&<><SecurityTopics/><SavedNews/></>}
      <FeedStatus label={p} rows={signals.filter(s=>s.platform===p)} />
      {["facebook","instagram","twitter"].includes(view)&&<EvidenceQueue key={p} mode="source" rows={findings.filter(r=>r.signal.platform===p)} inspect={detailSignal}/>}
      <Panel title={p+" · stored evidence"} sub="All loaded records, newest first. Indexed results are search leads, separate from direct posts.">
        {signalTable(signals.filter(s=>s.platform===p))}
      </Panel>
      <details className="rt-panel"><summary>Collector controls and diagnostics</summary>
      <div className="rt-legacy">
        <ModuleView
          key={view + urls[view as Source]}
          type={view as Source}
          url={urls[view as Source]}
        />
      </div>
      </details>
      </>
    );
  }
  return (
    <div className={`rt-app rt-agency ${agencyMotion ? "" : "rt-reduced"}`}>
      <div className="rt-scroll-progress" aria-hidden="true" />
      <a className="rt-skip" href="#rt-content">
        Skip to content
      </a>
      {mobile && (
        <button
          className="rt-sidebar-backdrop"
          aria-label="Close navigation"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className={`rt-sidebar ${mobile ? "is-open" : ""}`}>
        <button className="rt-brand" onClick={() => go("overview")}>
          <span className="rt-brand-mark">
            <Icon name="shield" size={24} />
          </span>
          <span>
            <span className="rt-wordmark">Red<span>Traces</span></span><small>INTELLIGENCE WORKSPACE</small>
          </span>
        </button>
        <ProjectMenu go={visit} active={agencyMotion}/>
        <nav aria-label="Main navigation">
          {menu.map((g) => (
            <div className="rt-nav-group" key={g.section}>
              <span>{g.section}</span>
              {g.items.map(([id, name, icon]) => (
                <button
                  key={id}
                  className={view === id ? "is-active" : ""}
                  aria-current={view === id ? "page" : undefined}
                  onClick={() => go(id)}
                >
                  <Icon name={icon} size={17} />
                  <span>{name}</span>
                  {id === "signals" && <small>{baseSignals.length}</small>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="rt-sidebar-bottom">
          <span className="rt-avatar">RT</span>
          <div>
            <b>Threat analyst</b>
            <small>Local workspace</small>
          </div>
          <button
            className="rt-icon-btn"
            aria-label="Open connections"
            onClick={() => go("connections")}
          >
            <Icon name="settings" size={17} />
          </button>
        </div>
      </aside>
      <div className="rt-workspace">
        <header className="rt-topbar">
          <div className="rt-breadcrumb">
            <button
              className="rt-icon-btn rt-mobile-menu"
              aria-label="Open navigation"
              onClick={() => setMobile(true)}
            >
              <Icon name="menu" />
            </button>
            <span>Workspace</span>
            <span>/</span>
            <b>{label}</b>
          </div>
          <div className="rt-top-actions">
            <label className="rt-search">
              <Icon name="search" size={16} />
              <input
                ref={searchRef}
                aria-label="Search current view"
                placeholder="Search intelligence…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <kbd>Ctrl K</kbd>
            </label>
            <button
              className="rt-icon-btn"
              title={motion ? "Reduce animations" : "Enable animations"}
              aria-label={motion ? "Reduce animations" : "Enable animations"}
              onClick={() => {
                setMotion(!motion);
                localStorage.setItem("redtraces-motion", String(!motion));
              }}
            >
              <Icon name={motion ? "pause" : "play"} size={16} />
            </button>
            <button
              className="rt-notification rt-icon-btn"
              aria-label="Open review queue"
              onClick={() => go(demo ? "review" : "investigations")}
            >
              <Icon name="bell" />
              {signals.some(
                (s) => s.status === "Needs review" && !reviews[s.id],
              ) && <i />}
            </button>
            <span className="rt-avatar rt-top-avatar">RT</span>
          </div>
        </header>
        <main id="rt-content" className="rt-main" data-view={view}>
          <div className="rt-page-head">
            <div>
              <div className="rt-eyebrow">
                REDTRACES /{" "}
                {view === "overview"
                  ? "COMMAND CENTER"
                  : menu.find((g) => g.items.some((x) => x[0] === view))
                      ?.section}
              </div>
              <h1>
                {view === "overview" ? "Intelligence overview" : label}
                <span className="rt-heading-dot" />
              </h1>
              <p>
                {descriptions[view] ||
                  "Your existing collection tools, connected to the intelligence workspace."}
              </p>
            </div>
            <div className="rt-page-actions">
              <label className="rt-period">
                <Icon name="clock" size={15} />
                <select
                  aria-label="Time range"
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value))}
                >
                  <option value={0}>All collected data</option>
                  <option value={1}>Last 24 hours</option>
                  <option value={7}>Last 7 days</option>
                  <option value={30}>Last 30 days</option>
                </select>
              </label>
              <Button icon="download" onClick={exportReport}>
                Export
              </Button>
            </div>
          </div>
          <div className="rt-mode-banner">
            <span>
              <i className={`rt-status-dot ${demo ? "demo" : ""}`} />
              <b>{inferenceOnly ? "Offline inference" : demo ? "Demo workspace" : "Live workspace"}</b>
              <span className="rt-mode-explainer">
                {inferenceOnly ? "Local models only · No feeds or database access" : demo
                  ? "Synthetic data. Real possibilities. No external actions."
                  : "Actual API records · refreshes every 30s · collection status in Sources"}
              </span>
            </span>
            <div className="rt-row rt-gap">
              <button
                className={`rt-refresh ${busy ? "spinning" : ""}`}
                aria-label="Refresh workspace data"
                disabled={busy}
                onClick={() => setRefresh((n) => n + 1)}
              >
                <Icon name="refresh" size={14} />
              </button>
              <button className="rt-text-btn" onClick={() => go("sources")}>Collector status</button>
            </div>
          </div>
          {inferenceOnly && view !== "noise" && <p role="status" style={{color:"#ffd0ce", padding:"12px", background:"#421316"}}>
            Offline inference only · Open Noise filtering to test local models. Collection, database and review services are unavailable in this view.
          </p>}
          {!demo && data.errors.length > 0 && !["overview","library","benchmarks"].includes(view) && (
            <div className="rt-error" role="status">
              <Icon name="shield" />
              <span>
                Some services are unavailable: {data.errors.join(", ")}. Other
                connected data remains visible.
              </span>
              <button className="rt-text-btn" onClick={() => go("connections")}>
                Check connections
              </button>
            </div>
          )}
          {(!ready || (busy && !data.loaded)) && !["overview","library","benchmarks"].includes(view) ? (
            <Panel>
              <div className="rt-loading" role="status">
                <span />
                <h3>Connecting the signals</h3>
                <p>Reading the selected workspace…</p>
              </div>
            </Panel>
          ) : (
            <div key={`${view}-${demo}`} className="rt-view">
              {!inferenceOnly && !["overview","library","benchmarks"].includes(view) && <Ribbon view={view} signals={signals} go={visit}/>}
              {inferenceOnly && view !== "noise" ? <Panel title="Full stack required">
                <Button onClick={() => go("noise")}>Return to local classification</Button>
              </Panel> : content}
            </div>
          )}
          <footer className="rt-footer">
            <span>
              <Icon name="shield" size={13} /> RedTraces · Intelligence with
              context
            </span>
            <span>
              {inferenceOnly ? "LOCAL CLASSIFIER" : <>{demo ? "DEMONSTRATION DATA" : "LIVE API MODE"} <i />{" "}{signals.length} loaded signals in range</>}
            </span>
          </footer>
        </main>
      </div>
      {detail && <Dialog detail={detail} close={() => setDetail(null)} />}
      <div className="rt-toast-region" role="status" aria-live="polite">
        {toast && (
          <div className="rt-toast">
            <Icon name="check" size={18} />
            {toast}
          </div>
        )}
      </div>
    </div>
  );
}
