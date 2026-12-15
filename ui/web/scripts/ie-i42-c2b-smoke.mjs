// Reuse existing source help renderer; no actual Ollama/network/runtime actions.
import fs from 'node:fs';import vm from 'node:vm';import assert from 'node:assert/strict';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),ts=require('typescript');
class El { constructor(tag){this.tag=tag;this.textContent='';this.children=[];}append(...nodes){this.children.push(...nodes);}get text(){return this.textContent+' '+this.children.map(x=>x.text).join(' ');} }
const exports={};const source=fs.readFileSync(new URL('../src/pages/AuthoringPolicyView.ts',import.meta.url),'utf8');
vm.runInNewContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{exports,require:()=>({}),document:{createElement:t=>new El(t)}});
assert.match(exports.ownerConstraintsHelp('LOCAL').text,/confirmar fuentes para autoría local \(sin inferencia\)/);
const wizard=fs.readFileSync(new URL('../src/pages/PreCodeWizardView.ts',import.meta.url),'utf8');
assert.ok(wizard.includes("ownerConstraintsHelp('LOCAL')"));assert.ok(wizard.includes('renderResolvedAuthoringSources(localSources.confirmed_sources)'));assert.ok(wizard.includes("localSources?.status!=='READY_LOCAL'"));assert.ok(wizard.includes("mode:'LOCAL_MODEL',content:'',e_action:'configure'"));
console.log('PASS C2B: shared help, source projection, confirmation and READY_LOCAL wiring; no inference.');
