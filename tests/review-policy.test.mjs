import test from "node:test";
import assert from "node:assert/strict";
import {rankEvidence} from "../app/review-policy.ts";
import {normalizeLiveSignal,attachIndexedScores} from "../app/live-data.ts";

test("local inference requires matching public lead, checkpoint and numeric score",async()=>{
  const text="Example public advisory";
  const lead=normalizeLiveSignal({text,author_id:"serper-public-index"},"X",0);
  const direct=normalizeLiveSignal({text,id:3},"Facebook",0);
  const {createHash}=await import("node:crypto");
  const key=createHash("sha256").update("indexed-v4\n"+text).digest("hex");
  const artifact={model:"Social v4 · SecureBERT ensemble",values:{[key]:{label:"low_relevance",score:.4}}};
  const [positive,untouched]=await attachIndexedScores([lead,direct],artifact);
  assert.equal(positive.aiRelevance,"Low relevance");
  assert.equal(positive.aiScore,.4);
  assert.equal(untouched.aiScore,undefined);
  artifact.values[key].score=.7;
  assert.equal((await attachIndexedScores([lead],artifact))[0].aiScore,undefined);
});
const now=Date.parse("2026-01-12T18:00:00Z");
const item=(id,text,options={})=>({...normalizeLiveSignal({id,text,posted_at:"2026-01-11"},"Reddit",0),...options});

test("explicit factors, capped evidence and correct observable inheritance",()=>{
  const row=item(1,"Ransomware incident reported",{
    aiRelevance:"CTI relevant",severity:"Critical",indicators:["a","b","c","d"],
    attackCandidates:[{}, {}, {}]
  });
  const report=rankEvidence([row,item(2,"background",{indicators:["a"]})],now);
  assert.equal(report.findings[0].score,100);
  assert.equal(report.observable.get("a"),100);
  assert.equal(report.observable.has("missing"),false);
  assert.equal(row.score,null);
});
test("retain evidence and mark only subsequent copies of substantial normalized text",()=>{
  const text="New security research on vulnerability response";
  const rows=[item(1,text),item(2,"  "+text.toUpperCase()),item(3,""),item(4,"")];
  const {byId,findings}=rankEvidence(rows,now);
  assert.deepEqual([...byId.values()].map(d=>d.outcome),["Keep","Repeat","Limited text","Limited text"]);
  assert.equal(findings.length,4);
  assert.ok(findings.every(d=>d.score>=0));
});
test("absent model decisions cannot become low-relevance predictions",()=>{
  const raw="Register today for our company event";
  const rows=[item(1,raw),item(2,raw+" on malware"),item(3,"More information available",{aiRelevance:"Low relevance"}),item(4,"Background text",{aiRelevance:"Not evaluated"})];
  assert.deepEqual([...rankEvidence(rows,now).byId.values()].map(r=>r.outcome),["Promotion","Keep","Low relevance","Keep"]);
});
test("index leads keep provenance and do not receive points for future timestamps",()=>{
  const s=normalizeLiveSignal({text:"Topic information",tweet_date:"2030-01-01",author_id:"serper-public-index"},"Instagram",0);
  assert.equal(s.collectionKind,"Search index");
  assert.equal(rankEvidence([s],now).findings[0].score,0);
  assert.equal(normalizeLiveSignal({metadata:{provider:"serper"}},"Facebook",0).collectionKind,"Search index");
});
