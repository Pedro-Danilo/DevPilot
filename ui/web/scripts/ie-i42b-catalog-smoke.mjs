// Execute the actual private stepper renderer in a disposable DOM fixture.
// No API, active workspace, production browser profile or provider is consulted.
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),ts=require('typescript');
const read=(p)=>fs.readFileSync(new URL('../'+p,import.meta.url),'utf8');
const source=read('src/pages/PreCodeWizardView.ts');
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.textContent='';this.className='';}
  setAttribute(k,v){this.attributes[k]=v;} append(...children){this.children.push(...children);}
  get text(){return this.textContent+this.children.map(x=>x.text).join(' ');}
}
const exports={};
const code=ts.transpileModule(source+'\nexports.testStepper=stageStepper;',{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
vm.runInNewContext(code,{exports,require:()=>({}),document:{createElement:t=>new Element(t)}});
const catalog=(name)=>JSON.parse(fs.readFileSync(new URL('../../../.devpilot/gsdlc/'+name,import.meta.url),'utf8'));
const legacy=catalog('pre_code_wizard_catalog.json'),successor=catalog('pre_code_wizard_catalog_v2.json');
const entryExports={};
const entryAst=ts.createSourceFile('ProjectEntryDryRunView.ts',read('src/pages/ProjectEntryDryRunView.ts'),ts.ScriptTarget.ES2022,true);
const entryFunction=entryAst.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='buildIntake');
assert.ok(entryFunction);
const entryCode=ts.transpileModule(entryFunction.getFullText(entryAst)+'\nexports.testIntake=buildIntake;',{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
vm.runInNewContext(entryCode,{exports:entryExports,require:()=>({})});
const need='Un taller registra pedidos.\nRequisito: conservar el historial.\nEl cliente escribe "urgente" y rutas C:\\datos.\nModel policy es una etiqueta legítima del dominio.';
const intake=entryExports.testIntake('CREATE_NEW','i42b-new-intake','Taller de prueba B','D:/fixture/i42b-new-intake','','',need,'mock-no-api',true);
assert.equal(intake.business_need,need);
assert.equal(intake.model_policy.baseline,'mock-no-api');
assert.equal(intake.model_policy.external_api,'approval-provenance-only');
assert.equal(intake.business_need.includes('approval-provenance-only'),false);
assert.equal(intake.business_need.match(/Model policy/g).length,1);
const nodes=[];
for(const [name,cat,currentIndex] of [['Legacy',legacy,1],['Sucesor',successor,2]]){
  const stages=cat.stages.map((s,i)=>({...s,status:s.operative===false?'PLANNED':i<currentIndex?'FROZEN':'MISSING'}));
  const node=exports.testStepper(stages,stages[currentIndex].stage_id);
  assert.equal(node.children.length,name==='Legacy'?7:15);
  const all=[];const walk=n=>{all.push(n);n.children.forEach(walk);};walk(node);
  assert.equal(all.filter(n=>n.attributes['aria-current']==='step').length,1);
  assert.equal(all.filter(n=>n.tag==='button'||n.tag==='a').length,0);
  assert.match(node.text,/Completada/);assert.match(node.text,/Actual/);assert.match(node.text,/Pendiente/);
  if(name==='Sucesor')assert.match(node.text,/Prevista · bloqueada/);
  assert.doesNotMatch(node.text,/Intentar abrir/);
  nodes.push({name,node});
}
assert.ok(!source.includes('onBlockedAttempt')&&!source.includes('skipFeedback')&&!source.includes('skip-probe'));
assert.ok(source.includes('preCode.stages.map')&&source.includes('${preCode.stages.length} etapas'));
const escape=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const html=n=>{
  const attrs={...n.attributes,...Object.fromEntries(Object.entries(n.dataset).map(([k,v])=>['data-'+k,v]))};
  if(n.className)attrs.class=n.className;
  return '<'+n.tag+Object.entries(attrs).map(([k,v])=>' '+k+'="'+escape(v)+'"').join('')+'>'+escape(n.textContent)+n.children.map(html).join('')+'</'+n.tag+'>';
};
if(process.argv[2]){
  const folder=path.resolve(process.argv[2]);fs.mkdirSync(folder,{recursive:true});
  const css=read('src/design-tokens.css')+read('src/styles.css').replace('@import "./design-tokens.css";','');
  const markup='<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'+css+'body{padding:20px}section{margin:0 auto 24px;max-width:1180px}h2{margin:0 0 12px}</style><title>I42-B fixture local</title><body>'+nodes.map(({name,node})=>'<section><h2>'+name+' · fixture sin workspace real</h2>'+html(node)+'</section>').join('')+'<script>document.documentElement.dataset.overflow=String(document.documentElement.scrollWidth>innerWidth);</script></body></html>';
  fs.writeFileSync(path.join(folder,'catalog-fixture.html'),markup,'utf8');
  fs.writeFileSync(path.join(folder,'intake-fixture.json'),JSON.stringify(intake,null,2)+'\n','utf8');
}
console.log(JSON.stringify({status:'PASS',legacy:7,successor:15,actual_renderer:true,actual_ui_intake_builder:true,typed_need_preserved:true,model_policy_separated:true,aria_current:true,inert_controls:0,model_calls:0,network_calls:0}));
