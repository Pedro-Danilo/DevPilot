import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import * as nodeModule from 'node:module';
import { webcrypto, createHash } from 'node:crypto';

const require=createRequire(import.meta.url);
let ts;try{ts=require('typescript');}catch(error){if(error.code!=='MODULE_NOT_FOUND'||!nodeModule.stripTypeScriptTypes)throw error;}
const transpile=(source)=>ts
  ? ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
  : nodeModule.stripTypeScriptTypes(source,{mode:'transform'});
const read=(p)=>fs.readFileSync(new URL(p,import.meta.url),'utf8');
const labels=[
  'Autorizar refinamiento sobre el candidato existente','Preparar plan/diff de documentos de Architecture',
  'Solicitar approval para materializar ADRs','Verificar approval y materializar ADRs',
  'Recuperar dictamen desde recibo (sin inferencias)','Revisar lote de sucesores afectados',
  'Confirmar lote y preparar siguiente sucesor','Consultar estado persistido','Exportar resultado JSON',
  'Evaluar MIASI y recalcular readiness','Abandonar borrador y elegir otro modo','Confirmar fuentes para D',
  'Generar diagnóstico D','Crear DRAFT diagnóstico para revisión','Consultar modelos instalados',
  'Confirmar fuentes para autoría local (sin inferencia)','Guardar decisiones y regenerar propuesta',
  'Regenerar propuesta desde decisiones guardadas','Guardar edición e invalidar plan',
];
class El{
  constructor(tag){this.tag=tag;this.attrs={};this.children=[];this.disabled=false;this.textContent='';this.classList={add(){}};this.listeners={};this.dataset={};this.style={};}
  setAttribute(k,v){this.attrs[k]=v;}
  removeAttribute(k){delete this.attrs[k];}
  append(...x){this.children.push(...x);}
  replaceChildren(...x){this.children=x;}
  closest(){return host;}
  insertAdjacentElement(_,el){this.adjacent=el;}
  remove(){this.removed=true;}
  addEventListener(k,v){this.listeners[k]=v;}
}
const host=new El('section');
const context=vm.createContext({document:{createElement:t=>new El(t)},crypto:webcrypto,TextEncoder,URL,Blob,setTimeout});
const source=(path,content)=>new vm.SourceTextModule(transpile(content??read(path)),{context,identifier:path});
const tick=()=>new Promise(r=>setImmediate(r));
const collect=(e)=>[e,...e.children.flatMap(collect)];
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
// Structural guard: independent of LF, CRLF, indentation or spacing after the callback.
// Only asserts the two cleanup clauses; never treats source substring as runtime proof.
const guards=[
  /finally\s*\{\s*busy\s*=\s*false\s*;?\s*\}\s*\}\s*\)\s*;\s*actions\s*\.\s*append\s*\(\s*generate\s*\)/,
  /finally\s*\{\s*busy\s*=\s*false\s*;?\s*\}\s*\}\s*\)\s*;\s*panel\s*\.\s*append\s*\(\s*evaluate\s*\)/,
];
const wizardOriginal=read('../src/pages/PreCodeWizardView.ts');
for(const guard of guards){
  const m=wizardOriginal.match(guard);assert.ok(m,'Missing busy release in expected callback');
  const mutated=wizardOriginal.slice(0,m.index)+m[0].replace(/busy\s*=\s*false/,'busy=true')+wizardOriginal.slice(m.index+m[0].length);
  assert.equal(guard.test(mutated),false,'Negative: must reject removed busy release');
}
const lf=s=>s.replace(/\r\n/g,'\n');
const crlf=s=>lf(s).replace(/\n/g,'\r\n');
let total=0;
for(const [representation,convert] of [['LF',lf],['CRLF',crlf]]){
  const wizard=convert(wizardOriginal);
  for(const guard of guards)assert.ok(guard.test(wizard),representation+' busy release');
  // Run actual functions (including the real progress renderer). No backend or model.
  const mod=new Map();
  mod.set('../src/components/OperationalPatterns.ts',source('../src/components/OperationalPatterns.ts',convert(read('../src/components/OperationalPatterns.ts'))));
  mod.set('../src/components/AuthoringActivity.ts',source('../src/components/AuthoringActivity.ts',convert(read('../src/components/AuthoringActivity.ts'))));
  mod.set('../src/components/FrozenAuthoringEvidence.ts',source('../src/components/FrozenAuthoringEvidence.ts',convert(read('../src/components/FrozenAuthoringEvidence.ts'))));
  mod.set('../src/pages/PreCodeWizardView.ts',source('../src/pages/PreCodeWizardView.ts',wizard+'\nexport {button};\n'));
  // Non-executed imports in the wizard UI are stubs. A call to them fails.
  const stubs={
    '../components/FrozenAuthoringEvidence':['frozenEvidencePanel'],
    '../components/DocumentViewer':['renderSafeMarkdown'],
    '../components/LocalDiscoveryConfig':['localDiscoveryMessage','renderLocalDiscoveryConfig'],
    './AuthoringPolicyView':['AuthoringSaveConfirmed','AuthoringSaveNotSent','renderAuthoringPolicy','renderResolvedAuthoringSources','authoringSourceLabel','ownerConstraintsHelp'],
    '../api/client':['armApprovalCenterArtifactReviewHandoff','DevPilotApiClient','DevPilotApiError'],
    '../components/CriticalPathGuidance':['renderCriticalPathGuidance','renderTechnicalDisclosure'],
    '../components/ArchitectureWorkbench':['renderArchitectureWorkbench'],
    '../components/ShellProjectContext':['PROJECT_CONTEXT_CHANGED'],
  };
  const linker=(specifier,ref)=>{
    if(specifier==='./OperationalPatterns')return mod.get('../src/components/OperationalPatterns.ts');
    if(specifier==='./AuthoringActivity'||specifier==='../components/AuthoringActivity')return mod.get('../src/components/AuthoringActivity.ts');
    if(specifier==='../components/FrozenAuthoringEvidence')return mod.get('../src/components/FrozenAuthoringEvidence.ts');
    const names=stubs[specifier];assert.ok(names,'Unexpected import '+specifier+' from '+ref.identifier);
    return new vm.SyntheticModule(names,function(){for(const n of names)this.setExport(n,()=>{throw Error('Unexpected non-fixture call: '+n);});},{context});
  };
  const root=mod.get('../src/pages/PreCodeWizardView.ts');await root.link(linker);await root.evaluate();
  const {button}=root.namespace;
  const {withAuthoringActivity}=mod.get('../src/components/AuthoringActivity.ts').namespace;
  const {frozenEvidencePanel}=mod.get('../src/components/FrozenAuthoringEvidence.ts').namespace;
  const buttonDeclaration=wizard.search(/\bfunction\s+button\s*\(/);assert.ok(buttonDeclaration>=0);
  for(const label of labels){
    assert.ok(wizard.slice(0,buttonDeclaration).includes(label),'Label absent from actual wizard handlers: '+label);
    const pending=deferred();let count=0;
    const b=button(label,()=>{count++;return pending.promise;});
    b.listeners.click();assert.equal(b.attrs['aria-busy'],'true',label);
    const progress=collect(b.adjacent).find(x=>x.tag==='progress');assert.ok(progress,label);
    assert.equal(progress.attrs.value,undefined,label);assert.equal(b.adjacent.attrs.role,'status');
    assert.notEqual(b.textContent,label);
    b.listeners.click();assert.equal(count,1,label);
    pending.resolve();await tick();
    assert.equal(b.textContent,label);assert.equal(b.attrs['aria-busy'],undefined);assert.equal(b.adjacent.removed,true);
    total++;
  }
  const b=new El('button');b.textContent='Original';
  await assert.rejects(withAuthoringActivity(b,'Error',()=>{throw Error('fixture');}));
  assert.equal(b.attrs['aria-busy'],undefined);assert.equal(b.adjacent.removed,true);
  let count=0;await withAuthoringActivity(b,'Recovery',()=>{count++;b.disabled=true;});
  assert.equal(count,1);assert.equal(b.disabled,true);assert.equal(b.textContent,'Original');
  // Actual frozen read-only control. An invalid packet must yield an error and release
  // the activity; a second read must be possible without any write or dispatch.
  const raw='fixture RAW',rawHash=createHash('sha256').update(raw).digest('hex'),binding='a'.repeat(64),resultHash='b'.repeat(64),draftHash='c'.repeat(64),cycle='fixture-cycle',qualityScope='fixture-quality';
  const stage={stage_id:'architecture',label:'Architecture',status:'FROZEN',relative_path:'fixture',approval_id:'fixture-approval',approved_sha256:draftHash,content_sha256:draftHash,
    derivation:{schema:'IE-E-TRANSFER/1',artifact_key:{workspace_id:'fixture'},stage_id:'architecture',binding,result_sha256:resultHash,candidate_sha256:rawHash,draft_sha256:draftHash,cycle,quality_scope:qualityScope}};
  const validPacket={schema:'IE-E-RESULT-EXPORT/1',workspace_id:'fixture',binding,model_calls:0,export_does_not_grant_authority:true,
    result:{cycle,raw,fidelity:{raw_sha256:rawHash},q1:{raw_sha256:rawHash,status:'PASS'},adjudication:{raw_sha256:rawHash,thresholds_satisfied:true,mode:'SINGLE_PILOT_UNCALIBRATED'},status:qualityScope,q2:{raw_sha256:rawHash,rows:[{slot:'fixture',score:4}]},q2_receipt:{model:'fixture'},author_receipt:{model:'fixture'},budget:{attempts:[{status:'SETTLED',cost_micro_usd:1}]},strategy:'fixture'},
    owner_review:{status:'REVIEW_OBSERVED_NOT_APPROVED',result_sha256:resultHash,candidate_sha256:rawHash,binding}};
  let reads=0,pending=deferred();
  const panel=frozenEvidencePanel([stage],'fixture',()=>{reads++;return pending.promise;});
  const query=collect(panel).find(x=>x.tag==='button'&&x.textContent==='Consultar dictámenes Q1/Q2');assert.ok(query);
  const first=query.onclick();assert.equal(query.attrs['aria-busy'],'true');assert.equal(query.disabled,true);
  assert.ok(collect(query.adjacent).some(x=>x.tag==='progress'));await query.onclick();assert.equal(reads,1);
  pending.resolve({});await first;
  assert.equal(query.disabled,false);assert.equal(query.textContent,'Consultar dictámenes Q1/Q2');
  assert.equal(query.adjacent.removed,true);assert.ok(collect(panel).some(x=>x.textContent.includes('no corresponde exactamente')));
  pending=deferred();const second=query.onclick();pending.reject(vm.runInContext('new Error("fixture network")',context));await second;
  assert.equal(reads,2);assert.equal(query.disabled,false);assert.equal(query.attrs['aria-busy'],undefined);
  assert.ok(collect(panel).some(x=>x.textContent==='fixture network'));
  pending=deferred();const third=query.onclick();pending.resolve(validPacket);await third;
  assert.equal(reads,3);assert.equal(query.disabled,false);assert.equal(query.attrs['aria-busy'],undefined);
  assert.ok(collect(panel).some(x=>x.textContent==='Architecture · FROZEN · Q2 4.00/5'));
  assert.ok(collect(panel).some(x=>x.textContent==='Exportar expediente JSON'));
  console.log('PASS: '+representation+'; 19 labels, actual DOM renderer, frozen read/error/retry/success, same-scope duplicate exclusion, cleanup.');
}
console.log('PASS: '+total+' label checks (19 x LF/CRLF) and busy-release negatives; '+(ts?'TypeScript compiler':'native type stripper (local fixture)')+'; zero API.');
