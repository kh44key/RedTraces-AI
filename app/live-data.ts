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
  const date = String(r.posted_at ?? r.message_date ?? r.tweet_date ?? r.created_at ?? r.collected_at ?? r.processed_at ?? r.timestamp ?? r.first_seen_utc ?? r.date ?? "");
  // Collector SQL timestamps are UTC, even when they omit the timezone suffix.
  const utcDate = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(date) ? date.replace(" ", "T") + "Z" : date;
  const types: Record<string, string> = {};
  const iocs = (metadata.iocs ?? r.iocs ?? {}) as Row;
  if (iocs && typeof iocs === "object") {
    for (const [type, values] of Object.entries(iocs)) for (const value of strings(values)) types[value] = type;
  }
  for (const value of strings(r.detected_domains)) types[value] ??= "Domain";
  const forward = metadata.forward_origin as Row | undefined;
  const hidden = forward?.status === "hidden_or_unavailable";
  const channel = !hidden && /^[1-9]\d*$/.test(String(forward?.channel_id)) ? String(forward?.channel_id) : "";
  const post = /^[1-9]\d*$/.test(String(forward?.message_id)) ? String(forward?.message_id) : "";
  const prediction = metadata.ai_relevance as Row | undefined;
  return {
    id: `${platform}-${source}-${String(r.message_id ?? (platform === "Telegram" ? metadata.message_id : undefined) ?? r.tweet_id ?? r.post_id ?? r.id ?? index)}`,
    title: String(r.title ?? r.page_title ?? text ?? "Collected post").slice(0, 110),
    text, source, platform, date: utcDate,
    collectionKind: metadata.provider==="serper" || r.author_id==="serper-public-index" || String(r.post_id??r.tweet_id??"").startsWith("serper_")
      ? "Search index" : metadata.provider==="publisher_feed" ? "Publisher feed" : platform==="Auto-discovery" ? "Discovery" : "Collector record",
    publishedAt: String(r.posted_at ?? r.message_date ?? r.tweet_date ?? r.created_at ?? r.timestamp ?? r.date ?? ""),
    receivedAt: String(r.collected_at ?? r.processed_at ?? r.first_seen_utc ?? ""),
    severity: !r.severity || r.severity === "unknown" ? "Unrated" : String(r.severity), score: null,
    status: "Unreviewed", topic: "Collected content",
    indicators: [...new Set([...strings(metadata.iocs), ...strings(r.iocs), ...strings(r.detected_domains)])],
    observableTypes: types,
    attackCandidates: Array.isArray(r.attack_candidates) ? r.attack_candidates.filter((x): x is { technique_id: string; evidence_excerpt: string; status: string } => !!x && typeof x === "object" && typeof (x as Row).technique_id === "string") : [],
    forwardedFrom: channel ? `Telegram channel ${channel}${post ? ` / post ${post}` : ""}` : undefined,
    forwardHidden: hidden,
    aiRelevance: prediction?.profile==="v4" ? ({relevant:"CTI relevant",low_relevance:"Low relevance",not_evaluated:"Not evaluated",unavailable:"Unavailable"} as Record<string,string>)[String(prediction.label)] : undefined,
  };
}

// A Telegram post can arrive through both collectors. Keep one sighting and its evidence.
export function uniqueLiveSignals(rows: Signal[]): Signal[] {
  const byId = new Map<string, Signal>();
  for (const row of rows) {
    const old = byId.get(row.id);
    if (!old || row.platform !== "Telegram") {
      byId.set(row.id, row);
      continue;
    }
    const conflict = old.forwardedFrom && row.forwardedFrom && old.forwardedFrom !== row.forwardedFrom;
    const withheld = Boolean(conflict || old.forwardHidden || row.forwardHidden);
    byId.set(row.id, {
      ...row, text: row.text || old.text, title: row.title || old.title,
      forwardedFrom: withheld ? undefined : row.forwardedFrom || old.forwardedFrom,
      forwardHidden: withheld,
      aiRelevance: row.aiRelevance || old.aiRelevance,
      indicators: [...new Set([...old.indicators, ...row.indicators])],
      observableTypes: {...old.observableTypes, ...row.observableTypes},
      attackCandidates: row.attackCandidates?.length ? row.attackCandidates : old.attackCandidates,
    });
  }
  return Array.from(byId.values());
}

// Only match exact public index text. No record content leaves the browser.
export async function attachIndexedScores(rows: Signal[], predictions: unknown):Promise<Signal[]> {
  const document=predictions as {model?:string;values?:Record<string,{label:string;score:number}>};
  if(document?.model!=="Social v4 · SecureBERT ensemble" || !document.values || !globalThis.crypto?.subtle) return rows;
  const enc=new TextEncoder();
  const matched=rows.filter(r=>r.collectionKind==="Search index" && !r.aiRelevance &&
    ["Facebook","Instagram","X"].includes(r.platform));
  if (!matched.length) return rows;
  const byId=new Map<string,Signal>();
  await Promise.all(matched.map(async row=>{
    const bytes=await crypto.subtle.digest("SHA-256",enc.encode("indexed-v4\n"+row.text));
    const key=Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,"0")).join("");
    const result=document.values?.[key];
    if(!result || !Number.isFinite(result.score) || result.score<0 || result.score>1 ||
       result.label!==(result.score>=.53?"relevant":"low_relevance"))return;
    byId.set(row.id,{...row,aiScore:result.score,aiRelevance:result.label==="relevant"?"CTI relevant":"Low relevance"});
  }));
  return rows.map(r=>byId.get(r.id)??r);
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
