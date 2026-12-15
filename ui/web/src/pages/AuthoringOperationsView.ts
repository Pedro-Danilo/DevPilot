import { DevPilotApiClient } from '../api/client';
import { renderSafeMarkdown } from '../components/DocumentViewer';
function el<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string):HTMLElementTagNameMap[K]{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;}
type Source={workspace_id:string;source_id:string;sequence:number;sha256:string;text:string;source_ref:string;history:unknown[];proposal_sha256?:string;diff?:string};
type Job={cycle:string;cancelled:boolean;attempts:{role:string;status:string;request_sha256:string;cost_micro_usd:number|null;cap_micro_usd:number}[]};
export function renderAuthoringOperations(client:DevPilotApiClient,binding:string|undefined,updated:()=>Promise<void>,workspaceId:string,sourceIds:string[]=[],models:{id:string;model_id?:string;display_name?:string}[]=[],sourcesOnly=false,stageId='product-vision',stageIds=['product-vision','scope','requirements','architecture','security','test-strategy','traceability']):HTMLElement{
  const host=el('section');host.className='ae-section ae-operations';host.dataset.authoringOperations='true';
  host.append(el('h4',sourcesOnly?'Fuentes del documento':'Fuentes, consentimiento y trabajos'),el('p','Estas acciones son locales. Una fuente sucesora invalida la evidencia dependiente. Cancelar conserva solicitudes enviadas y costos desconocidos.'));
  const feedback=el('p');feedback.setAttribute('role','status');host.append(feedback);
  async function call(action:string,body:Record<string,unknown>={},h=''){const r=await client.authoringOperation(action,body,h,stageId);if(!r.ok)throw new Error(r.message);return r.data.operation_result;}
  function action(label:string,run:()=>Promise<void>){const b=el('button',label);b.type='button';b.onclick=async()=>{b.disabled=true;try{await run();}catch(e){feedback.textContent=e instanceof Error?e.message:'Operación denegada';}finally{b.disabled=false;}};return b;}
  const sourceLabel=el('label','Fuente del proyecto');const sourceSelector=el('select');sourceSelector.setAttribute('aria-label','Fuente del proyecto');for(const id of sourceIds.length?sourceIds:['business-need','project-context','owner-constraints']){const option=el('option',id);option.value=id;sourceSelector.append(option);}sourceLabel.append(sourceSelector);host.append(sourceLabel);
  const source=el('div');host.append(action('Historial y corrección de fuente',async()=>{
    const current=await call('source_history',{source_id:sourceSelector.value}) as Source;source.replaceChildren();
    source.append(el('p',`${current.source_id} · ${current.source_ref} · SHA-256 ${current.sha256}`));
    const history=el('details');history.append(el('summary','Versiones y procedencia'),el('pre',JSON.stringify(current.history,null,2)));source.append(history);
    const label=el('label','Propuesta de fuente sucesora');const editor=el('textarea');editor.rows=14;editor.value=current.text;editor.setAttribute('aria-label','Texto de la fuente sucesora');editor.style.width='100%';label.append(editor);
    const reasonLabel=el('label','Motivo de la corrección');const reason=el('input');reason.setAttribute('aria-label','Motivo de la corrección');reasonLabel.append(reason);
    const diff=el('pre');diff.style.whiteSpace='pre-wrap';diff.dataset.sourceDiff='true';const confirmLabel=el('label');const confirm=el('input');confirm.type='checkbox';confirmLabel.append(confirm,el('span','Confirmo el diff y mi autoridad Owner para activar esta entrada.'));
    let proposal:Source|undefined;let reviewedText='';let reviewedReason='';
    const payload=()=>({source_id:current.source_id,expected_sequence:current.sequence,expected_sha256:current.sha256,text:editor.value,reason:reason.value});
    const activate=action('Confirmar y activar sucesora (sin generar)',async()=>{
      if(!confirm.checked||!proposal||editor.value!==reviewedText||reason.value!==reviewedReason)throw new Error('Revisa el diff vigente y confirma tu autoridad.');
      const r=await call('source_activate',{...payload(),confirmed:true,proposal_sha256:proposal.proposal_sha256}) as Source;
      feedback.textContent=`Fuente activada: ${r.sha256}. Se preservó el original; revisa nuevamente la política. No se generó ningún documento.`;activate.disabled=true;await updated();
    });activate.disabled=true;
    const preview=action('Comparar propuesta con fuente activa',async()=>{proposal=await call('source_preview',payload()) as Source;reviewedText=editor.value;reviewedReason=reason.value;diff.textContent=proposal.diff??'';activate.disabled=false;confirm.checked=false;});
    editor.oninput=()=>{proposal=undefined;activate.disabled=true;};reason.oninput=()=>{proposal=undefined;activate.disabled=true;};
    source.append(label,reasonLabel,preview,diff,confirmLabel,activate);
  }),source);
  if(sourcesOnly)return host;
  const successor=el('details');successor.append(el('summary','Preparar sucesor por revalidación de fuentes'),el('p','Conserva el artefacto anterior. Este plan crea un candidato separado pendiente de Review/Approval/Apply/Freeze; no publica ni hereda Q2.'));
  const stageLabel=el('label','Etapa afectada');const stage=el('select');for(const id of stageIds){const option=el('option',id);option.value=id;stage.append(option);}stageLabel.append(stage);
  const priorLabel=el('label','SHA-256 del documento anterior');const prior=el('input');priorLabel.append(prior);const successorLabel=el('label','Contenido completo del sucesor propuesto');const successorContent=el('textarea');successorContent.rows=12;successorLabel.append(successorContent);const successorReasonLabel=el('label','Motivo de revalidación');const successorReason=el('input');successorReasonLabel.append(successorReason);
  const successorConfirmLabel=el('label');const successorConfirm=el('input');successorConfirm.type='checkbox';successorConfirmLabel.append(successorConfirm,el('span','Confirmo este candidato sucesor y su revalidación independiente.'));const successorPlan=el('pre');successor.append(stageLabel,priorLabel,successorLabel,successorReasonLabel,successorConfirmLabel,action('Preparar plan y candidato de revalidación',async()=>{if(!successorConfirm.checked)throw new Error('Confirma el candidato.');successorPlan.textContent=JSON.stringify(await call('plan_source_revalidation',{stage_id:stage.value,expected_sha256:prior.value,content:successorContent.value,reason:successorReason.value,confirmed:true}),null,2);}),successorPlan);host.append(successor);
  if(binding){const reason=el('input');reason.placeholder='Motivo de revocación (mínimo 10 caracteres)';reason.setAttribute('aria-label','Motivo de revocación');host.append(reason,action('Revocar consentimiento guardado',async()=>{
    await call('revoke_consent',{reason:reason.value},binding);feedback.textContent='Consentimiento revocado en el servidor. Se conservan las respuestas recibidas; ninguna etapa nueva puede salir.';await updated();
  }));}
  const file=el('input');file.type='file';file.accept='.zip';file.setAttribute('aria-label','Expediente histórico ZIP');
  const imported=el('div');const inspection=el('details');inspection.append(el('summary','Expediente histórico · inspección sin activar'),el('p','El proyecto activo es sólo contexto de inspección. No prueba propiedad del candidato ni transfiere autoridad o costos al ledger vivo.'),file,action('Inspeccionar expediente histórico',async()=>{
    const f=file.files?.[0];if(!f||f.size>700000)throw new Error('Selecciona un ZIP de hasta 700 kB.');
    const bytes=new Uint8Array(await f.arrayBuffer());let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);
    const data=await call('inspect_history',{workspace_id:workspaceId,archive_base64:btoa(binary)}) as {receipt:Record<string,unknown>;raw:string;q1:unknown;q2:unknown};
    const article=el('article');renderSafeMarkdown(article,data.raw);
    imported.replaceChildren(el('p',String(data.receipt.status)),el('p',String(data.receipt.reason)),el('p',`Costo histórico: USD ${String(data.receipt.cost_usd)} · ${String(data.receipt.mode)} · revisión observada, no aprobación.`),article);
    const literal=el('details');literal.append(el('summary','RAW literal y hash (sin transformación)'),el('pre',data.raw));imported.append(literal);
    const q2=data.q2 as {rows?:{slot:string;score:number;severity:string}[]};
    const table=el('table');const header=el('tr');for(const text of ['Criterio','Nota','Severidad'])header.append(el('th',text));table.append(header);
    for(const row of q2.rows??[]){const tr=el('tr');for(const value of [row.slot,String(row.score),row.severity])tr.append(el('td',value));table.append(tr);}imported.append(table);
    const details=el('details');details.append(el('summary','Q1/Q2 y procedencia histórica'),el('pre',JSON.stringify({receipt:data.receipt,q1:data.q1,q2:data.q2},null,2)));imported.append(details);
    imported.append(action('Descargar expediente verificado JSON',async()=>{const bytes=new TextEncoder().encode(JSON.stringify(data,null,2));const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');const blob=new Blob([bytes],{type:'application/json'});const url=URL.createObjectURL(blob);const a=el('a');a.href=url;a.download='devpilot-historical-inspection.json';a.click();feedback.textContent='SHA-256 de los bytes descargados: '+hash;setTimeout(()=>URL.revokeObjectURL(url),1000);}));
    feedback.textContent='Inspección completa en sólo lectura. Ninguna llamada nueva ni transferencia de autoridad.';
  }),imported);host.append(inspection);
  const rebind=el('details');rebind.append(el('summary','Rebind histórico y DRAFT · requiere autoridad del dominio original'));
  rebind.append(el('p','El proyecto de destino debe tener la necesidad original exacta y las tres fuentes auténticas. El acto de origen no concede permisos actuales. La confirmación sólo importa un DRAFT; Review/Approval/Apply/Freeze son actos posteriores.'));
  const actLabel=el('label','Acto original SOURCE_ACT.json / I41_E_ACT.json');const actFile=el('input');actFile.type='file';actFile.accept='.json';actLabel.append(actFile);rebind.append(actLabel);
  const inputSources:Record<string,HTMLInputElement>={};
  for(const id of ['business-need','project-context','owner-constraints']){const label=el('label','Fuente original '+id);const input=el('input');input.type='file';input.accept='.txt,.md';inputSources[id]=input;label.append(input);rebind.append(label);}
  const rebindReasonLabel=el('label','Motivo del rebind histórico');const rebindReason=el('input');rebindReasonLabel.append(rebindReason);rebind.append(rebindReasonLabel);
  const confirmLabel=el('label');const confirmDomain=el('input');confirmDomain.type='checkbox';confirmLabel.append(confirmDomain,el('span','Confirmo mi autoridad Owner y que este destino corresponde al dominio histórico, no a Biblioteca ni a otro proyecto.'));rebind.append(confirmLabel);
  const rebindPreview=el('div');let rebindPayload:Record<string,unknown>|undefined;let rebindPlanHash='';
  const encoded=async(f:File)=>{let binary='';for(const byte of new Uint8Array(await f.arrayBuffer()))binary+=String.fromCharCode(byte);return btoa(binary);};
  const importButton=action('Confirmar rebind e importar DRAFT (sin egreso)',async()=>{
    if(!confirmDomain.checked||!rebindPayload||!rebindPlanHash)throw new Error('Revisa el plan y confirma dominio y autoridad.');
    const result=await call('confirm_history_rebind',{...rebindPayload,reason:rebindReason.value,confirmed:true,expected_plan_sha256:rebindPlanHash}) as {status:string};feedback.textContent=result.status;await updated();
  });importButton.disabled=true;
  rebind.append(action('Previsualizar plan de rebind',async()=>{
    if(!file.files?.[0]||!actFile.files?.[0])throw new Error('Selecciona el ZIP histórico y el acto original.');
    const act=JSON.parse(await actFile.files[0].text()) as {workspace_id:string};const sources:Record<string,string>={};
    for(const [id,input] of Object.entries(inputSources)){const source=input.files?.[0];if(!source||source.size>24000)throw new Error('Selecciona la fuente original '+id);sources[id]=await source.text();}
    rebindPayload={workspace_id:workspaceId,origin_workspace_id:act.workspace_id,archive_base64:await encoded(file.files[0]),source_act_base64:await encoded(actFile.files[0]),sources};
    const result=await call('preview_history_rebind',rebindPayload) as {status:string;plan_sha256:string;plan:unknown;draft_preview?:string};rebindPlanHash=result.plan_sha256??'';
    rebindPreview.replaceChildren(el('p',result.status),el('pre',JSON.stringify(result.plan,null,2)));if(result.draft_preview){const draft=el('details');draft.append(el('summary','DRAFT propuesto · RAW y envoltura'),el('pre',result.draft_preview));rebindPreview.append(draft);}confirmDomain.checked=false;importButton.disabled=!rebindPlanHash;
  }),rebindPreview,importButton);host.append(rebind);
  if(binding){const review=el('details');review.append(el('summary','Discrepancias DUAL y unblind gobernado'));
    const evidenceLabel=el('label','Source ID de evidencia independiente FROZEN');const evidence=el('input');evidenceLabel.append(evidence);
    const confirmLabel=el('label');const confirm=el('input');confirm.type='checkbox';confirmLabel.append(confirm,el('span','Confirmo la evidencia y mi autoridad. No se cambian notas, umbrales ni aprobaciones.'));
    const receipt=el('pre');review.append(evidenceLabel,confirmLabel,action('Validar resolución independiente',async()=>{if(!confirm.checked)throw new Error('Confirma autoridad y evidencia.');receipt.textContent=JSON.stringify(await call('resolve_discrepancy',{expected_binding:binding,confirmed:true,evidence_source_id:evidence.value}),null,2);}),action('Autorizar unblind tras resolución',async()=>{if(!confirm.checked)throw new Error('Confirma la autorización de unblind.');receipt.textContent=JSON.stringify(await call('authorize_unblind',{expected_binding:binding,confirmed:true}),null,2);}),receipt);host.append(review);}
  const jobs=el('div');host.append(action('Consultar trabajos y reservas',async()=>{
    const state=await call('jobs') as {workspace_id:string;jobs:Job[];reconciliation_sources?:{id:string;source_ref:string}[]};jobs.replaceChildren(el('h5','Trabajos del proyecto '+state.workspace_id));
    if(!state.jobs.length)jobs.append(el('p','No hay trabajos despachados.'));
    for(const job of state.jobs){const box=el('section');box.append(el('p',`Trabajo ${job.cycle} · ${job.cancelled?'Cancelado':'Persistido'}`));
      for(const a of job.attempts)box.append(el('p',`${a.role}: ${a.status} · costo ${a.cost_micro_usd===null?'UNKNOWN':(a.cost_micro_usd/1e6).toFixed(6)+' USD'} · reserva ${(a.cap_micro_usd/1e6).toFixed(6)} USD`));
      const reason=el('input');reason.placeholder='Motivo de revisión o cancelación';reason.setAttribute('aria-label','Motivo del trabajo');box.append(reason);
      if(!job.cancelled)box.append(action('Cancelar etapas no enviadas',async()=>{await call('cancel_job',{cycle:job.cycle,reason:reason.value});feedback.textContent='Cancelación registrada. Las reservas comprometidas se conservan; no se garantiza cancelar procesamiento del proveedor.';}));
      for(const a of job.attempts.filter(x=>['INTENT','UNCERTAIN','BOUNDED'].includes(x.status)))box.append(action('Registrar revisión de incertidumbre '+a.role,async()=>{
        await call('review_uncertainty',{cycle:job.cycle,role:a.role,expected_request:a.request_sha256,reason:reason.value});feedback.textContent='Revisión registrada, sin liquidación inventada y sin reintento. La reserva se mantiene.';
      }));
      for(const a of job.attempts.filter(x=>['INTENT','UNCERTAIN','BOUNDED'].includes(x.status))){const evidence=el('details');evidence.append(el('summary','Conciliar '+a.role+' mediante fuentes FROZEN registradas'));
        const responseLabel=el('label','Respuesta original registrada');const response=el('select');response.setAttribute('aria-label','Respuesta original registrada');const receiptLabel=el('label','Recibo original registrado');const receipt=el('select');receipt.setAttribute('aria-label','Recibo original registrado');
        for(const select of [response,receipt]){const empty=el('option',state.reconciliation_sources?.length?'Selecciona evidencia auténtica':'No hay evidencia FROZEN registrada');empty.value='';select.append(empty);for(const source of state.reconciliation_sources??[]){const option=el('option',source.id+' · '+source.source_ref);option.value=source.id;select.append(option);}}responseLabel.append(response);receiptLabel.append(receipt);
        const confirmLabel=el('label');const confirm=el('input');confirm.type='checkbox';confirmLabel.append(confirm,el('span','Confirmo procedencia y correspondencia con el intento; si falta prueba se conserva la reserva.'));
        evidence.append(responseLabel,receiptLabel,confirmLabel,action('Validar evidencia y conciliar intento',async()=>{if(!confirm.checked)throw new Error('Confirma la evidencia original.');await call('reconcile_job',{cycle:job.cycle,role:a.role,expected_request:a.request_sha256,response_source_id:response.value,receipt_source_id:receipt.value,reason:reason.value,confirmed:true});feedback.textContent='Evidencia validada. Consulta el estado: un costo UNKNOWN conserva la reserva, nunca se reintenta.';}));box.append(evidence);
      }
      const details=el('details');details.append(el('summary','Expert · recibos y snapshot'),el('pre',JSON.stringify(job,null,2)));box.append(details);jobs.append(box);
    }
    jobs.append(action('Exportar snapshot íntegro de trabajos',async()=>{const bytes=new TextEncoder().encode(JSON.stringify(state,null,2));const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');const url=URL.createObjectURL(new Blob([bytes],{type:'application/json'}));const a=el('a');a.href=url;a.download='devpilot-jobs-snapshot.json';a.click();feedback.textContent='SHA-256 de los bytes descargados: '+hash;setTimeout(()=>URL.revokeObjectURL(url),1000);}));
  }),jobs);return host;
}
