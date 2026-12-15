// Exercise the ordinary Settings component with fake DOM and API; no real requests.
import fs from 'node:fs';import vm from 'node:vm';import assert from 'node:assert/strict';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),ts=require('typescript');
class El{
 constructor(tag){this.tag=tag;this.textContent='';this.children=[];this.dataset={};this.style={};this.listeners={};this.disabled=false;this.value='';this.open=false;this.checked=false;}
 append(...nodes){this.children.push(...nodes)} replaceChildren(...nodes){this.children=nodes} setAttribute(){} addEventListener(k,f){this.listeners[k]=f;}
 get text(){return this.textContent+' '+this.children.map(x=>x.text).join(' ')}
 find(t){if(this.textContent===t)return this;for(const n of this.children){const x=n.find(t);if(x)return x;}}
}
const exports={},source=fs.readFileSync(new URL('../src/components/ExternalCatalogueSettings.ts',import.meta.url),'utf8');
vm.runInNewContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{exports,require:()=>({}),document:{createElement:t=>new El(t)}});
const routes=[{id:'ie-authoring-openai',model_id:'fixture-author',provider_id:'openai',canonical_model_id:'fixture-author'},{id:'ie-authoring-anthropic',model_id:'fixture-judge',provider_id:'anthropic',canonical_model_id:'fixture-judge'}];
let revision=0,stored={},calls=[];const client={externalCatalogue:async()=>({ok:true,data:{revision,bundle:stored,workspace_id:'fixture',technical_routes:routes,configuration_options:{semantic_type:'discovery',models:[{id:'a',historical_route:routes[0].id,configured_roles:['AUTHOR']},{id:'j',historical_route:routes[1].id,configured_roles:['EVALUATOR_PRIMARY']}]},authority_plan:null}}),registerExternalCatalogue:async p=>{calls.push(JSON.parse(JSON.stringify(p)));if(p.confirmed){revision++;stored={workspace_preferences:{fixture:p.preferences}};return {ok:true,data:{status:'CONFIG_REGISTERED_NOT_GRANTED'}}}return {ok:true,data:{plan:{preferences:p.preferences},plan_sha256:'fixture-hash'}}}};
const host=exports.renderExternalCatalogueSettings(client);host.open=true;host.listeners.toggle();await new Promise(r=>setTimeout(r,0));
assert.match(host.text,/Preferencias reutilizables/);assert.match(host.text,/Incorporar autoridad de rol existente/);assert.match(host.text,/Vincular autoridad material/);assert.equal(host.find('Verificar autoridad material existente').disabled,true);assert.equal(calls.length,0);
host.find('Revisar preferencias del proyecto').onclick();await new Promise(r=>setTimeout(r,0));assert.equal(calls.length,1);assert.equal(calls[0].preferences.author_route,'ie-authoring-openai');assert.equal(calls[0].preferences.evaluator_route,'ie-authoring-anthropic');assert.equal(calls[0].confirmed,undefined);
await host.find('Registrar configuración revisada').onclick();assert.equal(calls.length,2);assert.equal(calls[1].confirmed,true);assert.equal(calls[1].expected_plan_sha256,'fixture-hash');assert.match(host.text,/sin nueva autorización ni llamada/);
const policy=fs.readFileSync(new URL('../src/pages/AuthoringPolicyView.ts',import.meta.url),'utf8');assert.match(policy,/Preferencia no elegible/);assert.match(policy,/no se hereda consentimiento/);assert.match(policy,/authority_plan/);
console.log('PASS: ordinary Settings reusable preferences, review/confirm, scope unavailable before configuration; no inference.');
