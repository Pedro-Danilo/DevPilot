// Execute actual ShellProjectContext.ts in an isolated DOM/API fixture.
// Only projectStatus and recoveryStatus can be called: no mutation/egress ports.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),ts=require('typescript');
const read=(n)=>fs.readFileSync(new URL('../'+n,import.meta.url),'utf8');
class Element {
  constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.textContent='';}
  setAttribute(){} append(...xs){this.children.push(...xs)} replaceChildren(...xs){this.children=[...xs]}
  get text(){return this.textContent+this.children.map(x=>x.text).join(' ')}
}
const pending=[],calls=[];
class Api {
  projectStatus(){calls.push('projectStatus');return new Promise(resolve=>pending.push(resolve))}
  recoveryStatus(){calls.push('recoveryStatus');return Promise.resolve({ok:true,data:{recovery:{state:'IDLE'}}})}
}
const exports={};
const code=ts.transpileModule(read('src/components/ShellProjectContext.ts'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
vm.runInNewContext(code,{exports,require:(n)=>{
  if(n==='../api/client')return {DevPilotApiClient:Api};
  if(n==='../ux/navigationPresentation')return {navigationPathFromServerTarget:()=>null};
  throw new Error('Unexpected module: '+n);
},document:{createElement:n=>new Element(n)},Promise});
const ok=(project,stage)=>({ok:true,data:{read_only:true,actor_neutral:true,network_used:false,external_api_used:false,mutations_performed:false,project_status:{project_id:project,current_step:stage,blockers:[]},next_action:{explanation:stage}}});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const view=exports.renderShellProjectContext(()=> 'test-token');
assert.equal(view.element.dataset.authorityState,'loading');
pending.shift()(ok('library','Product Vision MISSING'));await tick();
assert.match(view.element.text,/Product Vision MISSING/);
view.refresh();assert.equal(view.element.dataset.authorityState,'loading');assert.doesNotMatch(view.element.text,/MISSING/);
pending.shift()(ok('library','MVP Scope'));await tick();assert.match(view.element.text,/MVP Scope/);
// Race: older project response cannot repaint a more recent context.
view.refresh();view.refresh();const old=pending.shift(),fresh=pending.shift();fresh(ok('new-project','Discovery'));await tick();old(ok('old-project','Product Vision MISSING'));await tick();
assert.match(view.element.text,/new-project/);assert.doesNotMatch(view.element.text,/old-project/);
view.refresh();pending.shift()({ok:false});await tick();assert.equal(view.element.dataset.authorityState,'unavailable-fail-closed');assert.doesNotMatch(view.element.text,/new-project/);
const main=read('src/main.ts'),wizard=read('src/pages/PreCodeWizardView.ts');
assert.ok(main.includes('shell.addEventListener(PROJECT_CONTEXT_CHANGED, context.refresh)'));
assert.ok(wizard.includes('host.dispatchEvent(new Event(PROJECT_CONTEXT_CHANGED, { bubbles: true }))'));
assert.ok(wizard.includes('await load(`${stage.label} FROZEN; siguiente etapa habilitada.`)'));
assert.ok(wizard.includes('window.location.reload()'));
assert.equal(calls.filter(x=>x==='projectStatus').length,5);assert.equal(calls.filter(x=>x==='recoveryStatus').length,5);
console.log(JSON.stringify({status:'PASS',cases:['initial','refresh','out_of_order','fail_closed','wizard_wiring','workspace_reload'],read_calls:calls.length,mutations:0}));
