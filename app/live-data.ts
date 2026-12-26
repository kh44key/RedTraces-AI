import type { Signal, Indicator } from "./intelligence-data";

type Row = Record<string, unknown>;
export function apiRows(value: unknown): Row[] {
  if (Array.isArray(value)) return value.filter((r): r is Row => !!r && typeof r === "object");
  if (value && typeof value === "object") {
    const r = value as Row;
    return apiRows(r.items ?? r.alerts ?? r.data ?? []);
  }
  return [];
}
function strings(value: unknown): string[] {
  if (typeof value === "string") {
    try { return strings(JSON.parse(value)); } catch { return []; }
  }
  if (Array.isArray(value)) return value.filter((s): s is string => typeof s === "string");
  if (value && typeof value === "object") return Object.values(value).flatMap(strings);
  return [];
}
export function canonicalPlatform(value: string): string {
  const normalized = value.trim().toLowerCase().replace(/[\s_-]+/g, "");
  return ({
    telegram: "Telegram",
    reddit: "Reddit",
    darkweb: "Dark web",
    autodiscovery: "Auto-discovery",
    discovery: "Auto-discovery",
    twitter: "X",
    x: "X",
    facebook: "Facebook",
    instagram: "Instagram",
    forums: "Dark forums",
  } as Record<string, string>)[normalized] || value;
}
export function normalizeLiveSignal(r: Row, platform: string, index: number): Signal {
  platform = canonicalPlatform(platform);
  const metadata = (r.metadata && typeof r.metadata === "object" ? r.metadata : {}) as Row;
  const text = String(r.raw_text ?? r.text ?? r.content ?? r.content_snippet ?? r.message ?? r.description ?? r.title ?? "");
  const sourceLabel = String(r.source ?? r.channel ?? r.channel_name ?? r.author_username ?? r.username ?? r.url ?? platform);
  const source = platform === "Telegram" ? sourceLabel.replace(/^@/, "").toLowerCase() : sourceLabel;
  const date = String(r.posted_at ?? r.message_date ?? r.created_at ?? r.collected_at ?? r.processed_at ?? r.timestamp ?? r.first_seen_utc ?? r.date ?? "");
  // Collector SQL timestamps are UTC, even when they omit the timezone suffix.
  const utcDate = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(date) ? date.replace(" ", "T") + "Z" : date;
  const types: Record<string, string> = {};
  const iocs = (metadata.iocs ?? r.iocs ?? {}) as Row;
  if (iocs && typeof iocs === "object") {
    for (const [type, values] of Object.entries(iocs)) for (const value of strings(values)) types[value] = type;
  }
  for (const value of strings(r.detected_domains)) types[value] ??= "Domain";
  const forward = metadata.forward_origin as Row | undefined;
  return {
    id: `${platform}-${source}-${String(r.message_id ?? r.tweet_id ?? r.post_id ?? r.id ?? index)}`,
    title: String(r.title ?? r.page_title ?? text ?? "Collected post").slice(0, 110),
    text, source, platform, date: utcDate,
    publishedAt: String(r.posted_at ?? r.message_date ?? r.created_at ?? r.timestamp ?? r.date ?? ""),
    receivedAt: String(r.collected_at ?? r.processed_at ?? r.first_seen_utc ?? ""),
    severity: !r.severity || r.severity === "unknown" ? "Unrated" : String(r.severity), score: null,
    status: "Unreviewed", topic: "Collected content",
    indicators: [...new Set([...strings(metadata.iocs), ...strings(r.iocs), ...strings(r.detected_domains)])],
    observableTypes: types,
    attackCandidates: Array.isArray(r.attack_candidates) ? r.attack_candidates.filter((x): x is { technique_id: string; evidence_excerpt: string; status: string } => !!x && typeof x === "object" && typeof (x as Row).technique_id === "string") : [],
    forwardedFrom: forward?.channel_id ? `Telegram channel ${String(forward.channel_id)}${forward.message_id ? ` / post ${forward.message_id}` : ""}` : undefined,
  };
}

export function indicatorsFromSignals(signals: Signal[], stored: Indicator[]): Indicator[] {
  const existing = new Set(stored.map(r => r.value));
  const result = new Map<string, Indicator>();
  for (const signal of signals) for (const value of new Set(signal.indicators)) {
    if (existing.has(value)) continue;
    const row = result.get(value);
    if (row) {
      row.sightings++;
      if (Date.parse(signal.date) > Date.parse(row.date)) row.date = signal.date;
    } else result.set(value, {id: `observed:${value}`, value, type: signal.observableTypes?.[value] ?? "Observable",
      sightings:1, source:signal.source, date:signal.date, score:null, confidence:null});
  }
  return [...stored, ...result.values()];
}
