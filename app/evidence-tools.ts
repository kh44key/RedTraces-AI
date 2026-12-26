import type { Signal } from "./intelligence-data";

export function searchWatch(rows: Signal[], term: string) {
  const tokens = term.split(",").map(s => s.trim().toLowerCase()).filter(s=>s.length>=2).slice(0,10);
  if (!tokens.length) return [];
  return rows.filter(r => {
    const text = [r.title,r.text,r.source,...r.indicators].join(" ").toLowerCase();
    return tokens.some(t=>text.includes(t));
  });
}

export function evidenceGroups(rows: Signal[]) {
  const seen = new Map<string, {value:string;reports:number;sources:Set<string>;platforms:Set<string>;latest:string;example:Signal}>();
  for (const s of rows) {
    if (s.platform.startsWith("Dark")) continue;
    for (const value of new Set(s.indicators)) {
      if (!value || value.length>180 || /[@\s]/.test(value)) continue;
      const key = value.includes("/") ? value : value.toLowerCase();
      const entry=seen.get(key) ?? {value,reports:0,sources:new Set<string>(),platforms:new Set<string>(),latest:s.date,example:s};
      entry.reports++;
      entry.sources.add(s.source.toLowerCase());
      entry.platforms.add(s.platform);
      if ((Date.parse(s.date)||0)>(Date.parse(entry.latest)||0)) {entry.latest=s.date;entry.example=s;}
      seen.set(key,entry);
    }
  }
  return [...seen.values()].sort((a,b)=>b.platforms.size-a.platforms.size||b.sources.size-a.sources.size||b.reports-a.reports);
}

export function candidateArtifacts(rows:Signal[]) {
  const byValue = new Map<string,{example: Signal; count:number; value:string; type:string}>();
  for (const signal of rows) {
    if (signal.platform.startsWith("Dark") || signal.platform==="Telegram") continue;
    for (const value of new Set(signal.indicators)) {
      const type = signal.observableTypes?.[value]?.toLowerCase() || "";
      if (!/^[a-z0-9_.:-]{3,120}$/i.test(value) || !/^(ipv[46]|domains?|hashes|md5|sha1|sha256)$/.test(type)) continue;
      const rec=byValue.get(value) || {example:signal,count:0,value,type};
      rec.count++;
      byValue.set(value,rec);
    }
  }
  return [...byValue.values()].sort((a,b)=>b.count-a.count);
}

export function activity(rows:Signal[]) {
  const valid = (d:string|undefined) => {
    const t = Date.parse(d || "");
    return Number.isFinite(t) ? t : 0;
  };
  return rows.reduce((a,row)=>{
    a.published=Math.max(a.published,valid(row.publishedAt));
    a.collected=Math.max(a.collected,valid(row.receivedAt));
    a.origins.add(row.source);
    return a;
  },{published:0,collected:0,origins:new Set<string>()});
}
