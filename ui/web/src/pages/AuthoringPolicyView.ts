import { DevPilotApiError } from '../api/client';
import type { PreCodeWizardProjection } from '../api/types';
import './authoring-policy.css';
type Projection=NonNullable<PreCodeWizardProjection['authoring_e']>;
const names:Record<string,string>={'business-need':'Necesidad de negocio','project-context':'Contexto del proyecto','owner-constraints':'Restricciones del Owner'};
function el<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;}
function field(label:string,control:HTMLElement){const n=el('label');const check=control instanceof HTMLInputElement&&control.type==='checkbox';n.className=check?'ae-check':'ae-field';if(check)n.append(control,el('span',label));else n.append(el('span',label),control);return n;}
/** Role authority and source bytes are resolved server-side; rendering cannot dispatch. */
export function renderAuthoringPolicy(e:Projection,savePolicy:(p:Record<string,unknown>)=>Promise<void>,onDirty:(changed?:boolean)=>void,showSourceSummary=true):HTMLElement{
 const form=el('form');form.className='ae-policy';form.dataset.authoringPolicy='true';
 form.append(el('h4','Configuración del documento'),el('p','SINGLE · Piloto sin calibrar. Un evaluador realiza la evaluación y la reevaluación. Guardar no ejecuta inferencias.'));
 const sources=el('div');if(showSourceSummary)sources.append(el('p',`Fuentes requeridas: ${e.source_resolution?.required??((e.confirmed_sources?.length??0)+(e.required_sources?.length??0))}. Verificadas: ${e.confirmed_sources?.length??0}. Pendientes: ${e.source_resolution?.pending??e.required_sources?.length??0}. ${e.source_resolution?.reason?'No verificadas: '+e.source_resolution.reason+'. Consulta Documentos; esta lectura no concede permisos.':'Se verifican sus bytes y autoridad antes de cada envío.'}`));
 const inputs:Record<string,HTMLTextAreaElement>={};
 for(const id of e.required_sources??[]){const input=el('textarea');input.rows=3;input.name=id;input.required=true;if(id==='business-need'&&e.business_need){input.value=e.business_need;input.readOnly=true;}inputs[id]=input;sources.append(field(names[id]??id,input));}
 if(e.confirmed_sources?.length){const a=el('a','Consultar fuentes e historial en Documentos');a.href='/workspace/documents';sources.append(a);}form.append(sources);
 const strategy=el('select');strategy.setAttribute('aria-label','Estrategia');for(const [id,label] of [['A0','A0 · Generación directa'],['B0-H','B0-H · Contexto y navegación automáticos']]){const o=el('option',label);o.value=id;strategy.append(o);}strategy.value=e.strategy??'A0';
 const author=el('select'),judge=el('select'),refiner=el('select');
 author.setAttribute('aria-label','Modelo autor');judge.setAttribute('aria-label','Evaluador y reevaluador');refiner.setAttribute('aria-label','Modelo refinador');
 const models=e.configuration_options?.models??[];
 function choices(select:HTMLSelectElement,role:'author_eligible'|'evaluator_eligible'|'refiner_eligible',selected?:string){
  const unique=new Map<string,typeof models[number]>();for(const m of models.filter(m=>Boolean(m[role]))){const identity=(m.canonical_model_id??m.model_id??m.id)+'@'+(m.model_version??'legacy');if(!unique.has(identity)||m.id===selected)unique.set(identity,m);}
  for(const m of unique.values()){const o=el('option',(m.display_name??m.id)+(m.credential_present?'':' · falta credencial'));o.value=m.id;select.append(o);}
  if(!select.options.length){const o=el('option','Sin rutas E configuradas: abre Model Gateway / Settings');o.value='';o.disabled=true;select.append(o);}
  select.value=selected&&Array.from(select.options).some(o=>o.value===selected)?selected:Array.from(select.options).find(o=>!o.disabled)?.value??select.options[0].value;
 }
 choices(author,'author_eligible',e.author);choices(judge,'evaluator_eligible',e.evaluator);choices(refiner,'refiner_eligible',e.refiner??e.author);
 const grid=el('div');grid.className='ae-grid';grid.append(field('Modelo autor',author),field('Evaluador / reevaluador',judge),field('Estrategia',strategy));form.append(grid);
 const refine=el('input');refine.type='checkbox';refine.checked=e.refinement??false;const refinerField=field('Refinador (autor por defecto)',refiner);form.append(field('Permitir un refinamiento focal y reevaluación completa',refine),refinerField);
 const cap=el('input');cap.type='number';cap.min='0.01';cap.max='100';cap.step='0.01';cap.setAttribute('aria-label','Límite opcional USD');cap.value=e.budget_advisory===false&&e.cap_micro_usd?String(e.cap_micro_usd/1e6):'';cap.placeholder='Sin límite personal adicional';form.append(field('Límite personal opcional (USD)',cap));
 const estimate=el('p'),correlation=el('p');estimate.setAttribute('role','status');form.append(estimate,correlation,el('p','El saldo del proveedor es desconocido. La estimación no es un cargo. Se conserva la reserva de cualquier envío incierto; no hay reintentos automáticos.'));
 const consent=el('input');consent.type='checkbox';consent.checked=e.consent?.effective===true;form.append(field('Confirmo las fuentes seleccionadas y el alcance de envío a estos modelos.',consent));
 const feedback=el('p');feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');const save=el('button','Guardar configuración (sin inferencias)');save.type='submit';form.append(feedback,save);
 const identity=(id:string)=>{const m=models.find(m=>m.id===id);return m?.canonical_model_id??m?.model_id??id;};
 let saveUnknown=false,submitting=false;
 const policyLocked=Boolean(e.configuration_read_only)||!e.allowed_actions.some(a=>['configure','reconfigure','new_cycle'].includes(a));
 const controls=el('fieldset');controls.disabled=policyLocked;controls.style.border='0';controls.style.padding='0';
 function update(){if(saveUnknown||submitting||policyLocked){save.disabled=true;return;}refinerField.hidden=!refine.checked;estimate.textContent=`2 llamadas base (autor + evaluación); máximo ${refine.checked?4:2}. El servidor calcula el techo técnico según tarifas y límites vigentes.`;
  for(const o of judge.options)o.disabled=!o.value||identity(o.value)===identity(author.value)||(refine.checked&&!models.find(m=>m.id===o.value)?.reeval_eligible);
  for(const o of refiner.options)o.disabled=!o.value||identity(o.value)===identity(judge.value);
  const a=models.find(m=>m.id===author.value),j=models.find(m=>m.id===judge.value);correlation.textContent=a&&j&&(a.provider_id??a.provider)===(j.provider_id??j.provider)?'Proveedor común: modelos distintos con riesgo de correlación. SINGLE sigue sin calibrar.':'';
  const missing=Object.values(inputs).some(x=>!x.value.trim());const invalidCap=cap.value!==''&&(!Number.isFinite(cap.valueAsNumber)||cap.valueAsNumber<.01||cap.valueAsNumber>100);
  const bad=!author.value||!judge.value||identity(author.value)===identity(judge.value)||author.selectedOptions[0]?.disabled||judge.selectedOptions[0]?.disabled||(refine.checked&&(!refiner.value||identity(refiner.value)===identity(judge.value)||refiner.selectedOptions[0]?.disabled));
  feedback.textContent=missing?'Completa los hechos de negocio que faltan.':invalidCap?'Introduce un límite entre 0,01 y 100 USD, o déjalo vacío.':bad?'La combinación requiere modelos distintos y autoridad efectiva. Configura las rutas en Model Gateway / Settings.':!consent.checked?'Confirma el alcance para guardar.':'Lista para guardar; no se enviará ninguna solicitud.';save.disabled=missing||invalidCap||Boolean(bad)||!consent.checked;
 }
 const snapshot=()=>JSON.stringify([strategy.value,author.value,judge.value,refiner.value,refine.checked,cap.value,consent.checked,Object.values(inputs).map(x=>x.value)]);const persisted=snapshot();
 let customRefiner=false;
 function changed(ev:Event){if(ev.target===refiner)customRefiner=true;if(ev.target===author&&!customRefiner){const same=Array.from(refiner.options).find(o=>identity(o.value)===identity(author.value));if(same)refiner.value=same.value;}if(ev.target!==consent)consent.checked=false;onDirty(saveUnknown||snapshot()!==persisted||!consent.checked);update();}form.addEventListener('input',changed);form.addEventListener('change',changed);
 form.addEventListener('submit',async ev=>{ev.preventDefault();update();if(save.disabled||controls.disabled||submitting)return;submitting=true;controls.disabled=true;save.disabled=true;try{await savePolicy({strategy:strategy.value,mode:'SINGLE_PILOT_UNCALIBRATED',author:author.value,evaluator:judge.value,...(refine.checked?{refiner:refiner.value}:{}),refinement:refine.checked,...(cap.value?{cap_micro_usd:Math.round(cap.valueAsNumber*1e6)}:{}),egress_confirmed:consent.checked,sources:Object.fromEntries(Object.entries(inputs).map(([id,n])=>[id,n.value]))});}catch(error){saveUnknown=!(error instanceof DevPilotApiError)||error.status===0||error.status===401||error.status>=500;onDirty(true);update();feedback.textContent=saveUnknown?'Estado de guardado desconocido: la respuesta no confirma si el servidor escribió la configuración. Conserva la selección y usa Consultar estado persistido antes de guardar o generar. Si la sesión venció, inicia sesión y consulta primero.':'Guardado rechazado por el servidor: '+error.message+'. Conserva la selección y consulta el estado persistido antes de reintentar.';feedback.dataset.authoringSaveState=saveUnknown?'UNKNOWN':'REJECTED';feedback.className='notice notice--block';feedback.setAttribute('role','alert');}});update();controls.append(...Array.from(form.childNodes));form.append(controls);return form;
}
