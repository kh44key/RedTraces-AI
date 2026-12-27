import test from 'node:test';
import assert from 'node:assert/strict';
import { apiRows, normalizeLiveSignal, indicatorsFromSignals, canonicalPlatform, uniqueLiveSignals } from '../app/live-data.ts';
import { filterPeriod } from '../app/intelligence-data.ts';
test('supports real collector response envelopes, rejecting malformed rows',()=>{
  assert.deepEqual(apiRows({items:[null,{id:1}]}),[{id:1}]);
  assert.deepEqual(apiRows({alerts:[{id:2}]}),[{id:2}]);
  assert.deepEqual(apiRows(null),[]);
});
test('normalizes SQL UTC timestamps, JSON fields and source metadata without inventing scores',()=>{
  const s=normalizeLiveSignal({channel:'research',message_id:3,text:'CVE-2026-12345',message_date:'2026-10-01 09:00:00',detected_domains:'["test.example"]',metadata:{iocs:{CVE:['CVE-2026-12345']},forward_origin:{channel_id:'123',message_id:2}}},'Telegram',0);
  assert.equal(s.date,'2026-10-01T09:00:00Z');
  assert.equal(s.source,'research');assert.equal(s.score,null);
  assert.deepEqual(s.indicators,['CVE-2026-12345','test.example']);
  assert.equal(s.forwardedFrom,'Telegram channel 123 / post 2');
});
test('Telegram hidden or malformed headers never yield an inferred source',()=>{
  for (const forward_origin of [undefined,{status:"hidden_or_unavailable",channel_id:201},{channel_id:-5},{channel_id:"name"}]) {
    const row=normalizeLiveSignal({metadata:{forwards:999,forward_origin}},'Telegram',0);
    assert.equal(row.forwardedFrom,undefined);
    assert.equal(row.forwardHidden,forward_origin?.status==="hidden_or_unavailable");
  }
});
test('the same post from two stores keeps its visible forward evidence and its AI label',()=>{
  const primary=normalizeLiveSignal({source:"@TESTnews",id:"database-row",metadata:{message_id:42,forward_origin:{channel_id:201,message_id:1}}},"Telegram",0);
  const legacy=normalizeLiveSignal({channel:"testnews",message_id:42,metadata:{ai_relevance:{profile:"v4",label:"relevant"}}},"Telegram",1);
  const combined=uniqueLiveSignals([primary,legacy]);
  assert.equal(combined.length,1);
  assert.equal(combined[0].forwardedFrom,"Telegram channel 201 / post 1");
  assert.equal(combined[0].aiRelevance,"CTI relevant");
  assert.equal(uniqueLiveSignals([primary,{...legacy,forwardHidden:true}])[0].forwardedFrom,undefined);
  assert.equal(uniqueLiveSignals([primary,{...legacy,forwardedFrom:"Telegram channel 202"}])[0].forwardedFrom,undefined);
});
test('counts distinct message sightings without duplicating store records or inventing confidence',()=>{
  const s=normalizeLiveSignal({channel:'research',text:'news',metadata:{iocs:{Domain:['test.example','test.example']}}},'Telegram',0);
  const rows=indicatorsFromSignals([s,{...s,id:'second'}],[]);
  assert.equal(rows.length,1);assert.equal(rows[0].sightings,2);assert.equal(rows[0].confidence,null);
  assert.equal(indicatorsFromSignals([s],rows).length,1);
});
test('all-data range retains historical or undated records without changing dates',()=>{
  const rows=[{date:''},{date:'2000-01-01'}];assert.deepEqual(filterPeriod(rows,0),rows);
});
test('Telegram handle casing does not split one source into two',()=>{
  const a=normalizeLiveSignal({channel:'BleepingComputer',message_id:1},'Telegram',0);
  const b=normalizeLiveSignal({channel:'@bleepingcomputer',message_id:1},'Telegram',0);
  assert.equal(a.source,b.source);assert.equal(a.id,b.id);
});
test('canonicalizes collector platform names for one consistent dashboard filter',()=>{
  assert.equal(canonicalPlatform('reddit'),'Reddit');
  assert.equal(canonicalPlatform('darkweb'),'Dark web');
  assert.equal(canonicalPlatform('autodiscovery'),'Auto-discovery');
  assert.equal(canonicalPlatform('twitter'),'X');
});

import {activity,searchWatch,evidenceGroups,candidateArtifacts} from '../app/evidence-tools.ts';
test("watch terms are literal, case-insensitive and match real source fields",()=>{
 const rows=[normalizeLiveSignal({raw_text:"A [research] alert",source:"Daily News"},"Reddit",0)];
 assert.equal(searchWatch(rows,"News,Other").length,1);
 assert.equal(searchWatch(rows,"[research]").length,1);
 assert.equal(searchWatch(rows," , ").length,0);
});
test("one reported value per source record, without actor inferences",()=>{
 const rows=["First","Second"].map((source,i)=>normalizeLiveSignal({source,metadata:{iocs:{domains:["unit.invalid","unit.invalid"]}}},"Reddit",i));
 const g=evidenceGroups(rows)[0];
 assert.equal(g.sources.size,2);assert.equal(g.reports,2);
 assert.equal(candidateArtifacts(rows).length,1);
 assert.equal(candidateArtifacts([{...rows[0],platform:"Dark web"}]).length,0);
});
test("intake dates and historical publication dates stay separate",()=>{
 const row=normalizeLiveSignal({posted_at:"2023-05-01T12:00:00Z",collected_at:"2026-01-01T12:00:00Z"},"Reddit",0);
 const a=activity([row]);assert.ok(a.collected>a.published); assert.equal(activity([]).published,0);
});
