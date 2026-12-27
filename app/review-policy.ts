import type {Signal} from "./intelligence-data";

export const reasons = ["Keep", "Repeat", "Low relevance", "Promotion", "Limited text"] as const;
type Disposition = (typeof reasons)[number];
export type Finding = {
  signal: Signal; score: number; reasons: [string, number][];
  outcome: Disposition; why: string; indexed: boolean;
};
const event = /\b(?:breach(?:es|ed)?|exfiltrat\w+|ransomware|malware|account takeover|phishing|compromis(?:e|ed)|exploit(?:ed|ation)|zero.day|cve-\d{4}-\d{4,}|botnet|stolen credentials|data leak|intrusion|ddos|backdoor)\b/i;
const promo = /\b(?:register (?:today|now)|reserve your seat|sign up now|free webinar|apply now|now hiring|book a demo|discount code|early bird|buy now)\b/i;
export function rankEvidence(rows:Signal[], now:number) {
  // The caller supplies newest first. Retain unmodified evidence, including every repeat.
  const texts = new Set<string>();
  const byId = new Map<string,Finding>();
  const observable = new Map<string,number>();
  const findings = rows.map(signal=>{
    const text = signal.text.normalize("NFKC").toLowerCase().replace(/\s+/gu," ").trim();
    const repeat = text.length>=32 && texts.has(text);
    if (text.length>=32) texts.add(text);
    const incident = event.test(text);
    const ai = signal.aiRelevance==="CTI relevant";
    const age = (now-Date.parse(signal.date))/86400000;
    const indexed = signal.collectionKind==="Search index";
    let outcome:Disposition="Keep", why="Retain for analyst review";
    if(repeat) {outcome="Repeat";why="Same normalized text appeared earlier in this selection";}
    else if([...text.replace(/https?:\/\/\S+/g,"")].length<12&&!ai&&!signal.indicators.length&&!incident) {
      outcome="Limited text";why="Under 12 characters of context outside URLs";
    } else if(signal.aiRelevance==="Low relevance") {
      outcome="Low relevance";why="Saved Social v4 decision below 0.53";
    } else if(promo.test(text)&&!incident&&!ai&&!signal.indicators.length){
      outcome="Promotion";why="Promotional language without incident or observable evidence";
    }
    const points:[string,number][]=[
      ["Incident language",incident?25:0],
      ["Saved AI match",ai?20:0],
      ["Observables",Math.min(15,signal.indicators.length*5)],
      ["ATT&CK candidates",Math.min(10,(signal.attackCandidates?.length??0)*5)],
      ["Collector severity",({critical:20,high:15,medium:8,moderate:8,low:3} as Record<string,number>)[signal.severity.toLowerCase()]??0],
      ["Recent observation",age>=0&&age<=7?10:age>=0&&age<=30?5:0],
      ["Repeat",repeat?-20:0],
      ["Review flag",outcome==="Low relevance"||outcome==="Promotion"?-10:0],
    ];
    const score=Math.max(0,Math.min(100,points.reduce((sum,[,n])=>sum+n,0)));
    const item:Finding={signal,score,reasons:points.filter(([,n])=>n!==0),outcome,why,indexed};
    byId.set(signal.id,item);
    for(const ioc of signal.indicators)observable.set(ioc,Math.max(observable.get(ioc)??0,score));
    return item;
  });
  findings.sort((a,b)=>b.score-a.score);
  return {byId,observable,findings};
}
