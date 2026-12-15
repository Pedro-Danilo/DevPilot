// Exercise the actual reusable renderer; no provider, API or project writes.
import fs from 'node:fs';import vm from 'node:vm';import assert from 'node:assert/strict';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),ts=require('typescript');
class El { constructor(tag){this.tag=tag;this.textContent='';this.children=[];this.open=false;}append(...nodes){this.children.push(...nodes);}get text(){return this.textContent+' '+this.children.map(x=>x.text).join(' ');} }
const exports={};const source=fs.readFileSync(new URL('../src/pages/AuthoringPolicyView.ts',import.meta.url),'utf8');
const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
vm.runInNewContext(code,{exports,require:()=>({}),document:{createElement:t=>new El(t)}});
const historical={id:'fixture-model',historical_route:'fixture-route',configured_roles:['AUTHOR'],credential_present:true,author_eligible:false,evaluator_eligible:false};
const details=exports.renderKnownAuthoringRoutes([historical]);assert.equal(details.tag,'details');assert.equal(details.open,true);assert.match(details.text,/fixture-route/);assert.match(details.text,/no permite generar/);assert.match(details.text,/referencia de credencial presente/);
assert.equal(exports.renderKnownAuthoringRoutes([{...historical,author_eligible:true}]),null);
assert.equal(exports.renderKnownAuthoringRoutes([{id:'unregistered',author_eligible:false,evaluator_eligible:false}]),null);
assert.match(exports.ownerConstraintsHelp('D').text,/confirmar fuentes para D/);assert.match(exports.ownerConstraintsHelp('E').text,/guardar configuración/);assert.match(exports.ownerConstraintsHelp('E').text,/No se llama a modelos/);
const wizard=fs.readFileSync(new URL('../src/pages/PreCodeWizardView.ts',import.meta.url),'utf8');assert.ok(wizard.includes("ownerConstraintsHelp('D')"));assert.ok(source.includes("models.filter(m=>Boolean(m[role]))"));
console.log('PASS C2A: known routes descriptive only; shared source help; no dispatch.');
