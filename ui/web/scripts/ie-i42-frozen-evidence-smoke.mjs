import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { createHash, webcrypto } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
if(!globalThis.crypto)Object.defineProperty(globalThis,'crypto',{value:webcrypto});
const { frozenQuality }=createRequire(import.meta.url)(resolve(process.argv[2]));
const hash=v=>createHash('sha256').update(v).digest('hex');
const raw='Documento evaluado, sin datos empresariales.\n';
const candidate=hash(raw), binding=hash('binding'), resultHash=hash('result'), draftHash=hash('draft'), cycle=hash('cycle');
const stage={status:'FROZEN',stage_id:'scope',approval_id:'approval',approved_sha256:draftHash,content_sha256:draftHash,derivation:{schema:'IE-E-TRANSFER/1',stage_id:'scope',artifact_key:{workspace_id:'fixture'},candidate_sha256:candidate,result_sha256:resultHash,binding,draft_sha256:draftHash,cycle,quality_scope:'E_OPERATIONAL_PILOT_WITH_FINDINGS'}};
const result={cycle,raw,status:stage.derivation.quality_scope,fidelity:{raw_sha256:candidate},q1:{raw_sha256:candidate,status:'REVIEW_REQUIRED',findings:[]},q2:{raw_sha256:candidate,rows:[{slot:'x',score:4,severity:'NONE'},{slot:'y',score:5,severity:'NONE'}]},adjudication:{raw_sha256:candidate,thresholds_satisfied:true,mode:'SINGLE_PILOT_UNCALIBRATED'},author_receipt:{model:'author'},q2_receipt:{model:'judge'},strategy:'A0',budget:{attempts:[{status:'SETTLED',cost_micro_usd:55},{status:'RELEASED',cost_micro_usd:null}]}};
const review={binding,candidate_sha256:candidate,result_sha256:resultHash,status:'REVIEW_OBSERVED_NOT_APPROVED'};
const packet={schema:'IE-E-RESULT-EXPORT/1',workspace_id:'fixture',binding,result,owner_review:review,model_calls:0,export_does_not_grant_authority:true};
let count=0;
let q=await frozenQuality(stage,'fixture',packet);assert.equal(q.judges[0].mean,4.5);assert.equal(q.cost,55);count++;
for(const mutate of [
 (s,p)=>{s.status='DRAFT'},(s,p)=>{s.approved_sha256=hash('other')},(s,p)=>{p.workspace_id='other'},(s,p)=>{p.binding=hash('other')},(s,p)=>{p.result.cycle=hash('other')},(s,p)=>{p.owner_review.result_sha256=hash('other')},(s,p)=>{p.result.raw+='tampered'},(s,p)=>{p.result.q2.raw_sha256=hash('other')},(s,p)=>{p.result.adjudication.thresholds_satisfied=false},(s,p)=>{p.result.q2.rows[0].score=6},(s,p)=>{p.result.q2.rows[1].slot='x'},(s,p)=>{p.result.q2.rows=[]},(s,p)=>{p.model_calls=1}
]){const s=structuredClone(stage),p=structuredClone(packet);mutate(s,p);await assert.rejects(frozenQuality(s,'fixture',p));count++;}
const refined=structuredClone(packet), rs=structuredClone(stage);const child=raw+'corrección focal\n', childHash=hash(child);rs.derivation.candidate_sha256=childHash;refined.result.child=child;refined.result.fidelity.raw_sha256=childHash;refined.result.child_q1={...result.q1,raw_sha256:childHash};refined.result.child_q2={...result.q2,raw_sha256:childHash,rows:[{slot:'x',score:4}]};refined.result.child_adjudication={...result.adjudication,raw_sha256:childHash};refined.result.reeval_receipt={model:'judge'};refined.owner_review.candidate_sha256=childHash;assert.equal((await frozenQuality(rs,'fixture',refined)).judges[0].mean,4);count++;
const revised=structuredClone(packet),ss=structuredClone(stage);ss.derivation.result_sha256=hash('successor');ss.derivation.cycle=hash('child-cycle');revised.same_raw_evaluation={...structuredClone(result),cycle:ss.derivation.cycle,q2:{...result.q2,rows:[{slot:'x',score:5}]}};revised.same_raw_owner_review={...review,result_sha256:ss.derivation.result_sha256};assert.equal((await frozenQuality(ss,'fixture',revised)).judges[0].mean,5);count++;
const dual=structuredClone(packet);dual.result.adjudication.mode='DUAL';dual.result.reports={EVALUATOR_SECONDARY:{...result.q2,rows:[{slot:'x',score:4},{slot:'y',score:4}]}};dual.result.evaluation_receipts={EVALUATOR_SECONDARY:{model:'judge2'}};q=await frozenQuality(stage,'fixture',dual);assert.deepEqual(q.judges.map(j=>j.mean),[4.5,4]);count++;
// Optional literal capture, used only offline during audit. No private fixture ships.
if(process.argv[3]){const base=resolve(process.argv[3]);const read=p=>JSON.parse(readFileSync(resolve(base,p),'utf8'));const states=read('wizard_state.json');for(const [id,semantic,mean] of [['discovery','discovery',4.3],['business-case','business-case',4.1],['stakeholders','stakeholders',4.2],['product-vision','product-vision',4],['scope','mvp-scope',4]]){const s=states.stages[id],r=read(`authoring/${semantic}/result.json`),v=read(`authoring/${semantic}/owner_review.json`);const p={schema:'IE-E-RESULT-EXPORT/1',workspace_id:'i42-validacion',binding:r.binding,result:r.result,owner_review:v,model_calls:0,export_does_not_grant_authority:true};assert.equal((await frozenQuality(s,'i42-validacion',p)).judges[0].mean,mean);count++;}}
console.log(`PASS: ${count} frozen quality cases`);
