import { frozenEvidencePanel } from '../components/FrozenAuthoringEvidence';
import { authoringActivity, withAuthoringActivity } from '../components/AuthoringActivity';
import { renderSafeMarkdown } from '../components/DocumentViewer';
import { localDiscoveryMessage, renderLocalDiscoveryConfig } from '../components/LocalDiscoveryConfig';
import { AuthoringSaveConfirmed, AuthoringSaveNotSent, renderAuthoringPolicy, renderResolvedAuthoringSources, authoringSourceLabel, ownerConstraintsHelp } from './AuthoringPolicyView';
import { armApprovalCenterArtifactReviewHandoff, DevPilotApiClient, DevPilotApiError } from '../api/client';
import type { AuthSessionContext, DevPilotApplicationResponse, PreCodeSemanticModel, PreCodeSemanticItem, PreCodeWizardProjection, PreCodeWizardStage, TechnologyDecisionProjection } from '../api/types';
import { renderCriticalPathGuidance, renderTechnicalDisclosure } from '../components/CriticalPathGuidance';

import { renderArchitectureWorkbench } from '../components/ArchitectureWorkbench';
import { PROJECT_CONTEXT_CHANGED } from '../components/ShellProjectContext';

const ROUTE_CONTRACT_ID = 'ui.pre-code-wizard';

export function renderPreCodeWizardView(tokenProvider: () => string | null, session: AuthSessionContext): HTMLElement {
  const host=document.createElement('section'); host.className='pre-code-wizard'; host.dataset.routeContractId=ROUTE_CONTRACT_ID;
  const title=document.createElement('div'); title.className='panel pre-code-wizard__intro';
  const h=document.createElement('h2'); h.textContent='Pre-code guiado';
  const p=document.createElement('p'); p.textContent='Completa las etapas del catálogo de este proyecto. DevPilot conserva orden, validación, approval, apply y freeze server-side.';
  title.append(p); host.append(title);
  const body=document.createElement('div'); body.className='pre-code-wizard__body'; host.append(body);
  const client=()=>new DevPilotApiClient({token:tokenProvider()});
  const chooser=document.createElement('section');chooser.className='panel';title.append(chooser);
  void client().registeredWorkspaces().then(r=>{
    const label=document.createElement('label');label.textContent='Proyecto activo (un contexto a la vez): ';
    const select=document.createElement('select');select.setAttribute('aria-label','Proyecto activo');
    for(const row of r.data.workspaces){const o=document.createElement('option');o.value=row.workspace_id;o.textContent=row.name;select.append(o);}
    select.value=r.data.active_workspace_id??'';
    const activate=document.createElement('button');activate.textContent='Activar proyecto';
    const note=document.createElement('p');note.setAttribute('role','status');
    activate.onclick=async()=>{if(editorDirty()&&!window.confirm('Hay edición sin guardar. ¿Descartarla y cambiar de proyecto?'))return;activate.disabled=true;try{const outcome=await client().activateWorkspace(select.value,r.data.epoch);if(outcome.data.reauthentication_required){window.location.assign('/login?reason=required&return=%2Fpre-code');return;}window.location.reload();}catch(e){note.textContent=errorText(e);activate.disabled=false;}};
    select.disabled=activate.disabled=host.dataset.authoringRunning==='true';label.append(select);chooser.append(label,activate,note);
  }).catch(()=>{chooser.textContent='La selección de proyecto requiere una sesión Owner y proyectos registrados dentro de su alcance.';});
  void load();

  async function ensureLiveHumanSession(feedback: HTMLElement): Promise<boolean> {
    try {
      await client().authSession();
      return true;
    } catch (error) {
      await renderGovernedError(feedback,error);
      return false;
    }
  }

  async function renderGovernedError(feedback: HTMLElement, error: unknown): Promise<void> {
    if(error instanceof DevPilotApiError && error.status===401){
      setFeedback(feedback,'block','BLOCK: la sesión humana local ya no es válida. El estado server-side se conserva. Vuelve a iniciar sesión como Owner, recupera el contexto del proyecto y reanuda esta misma etapa; no repitas DRAFT, approval ni apply ya completados.');
      return;
    }
    if(error instanceof DevPilotApiError && error.status===0){
      try {
        const health=await client().health();
        const auth=await client().authSessionStatus();
        if(health.ok && !auth.authenticated){
          setFeedback(feedback,'block',`BLOCK: la API local responde, pero la sesión humana está ${auth.state}. Vuelve a iniciar sesión como Owner y reanuda la etapa actual; no repitas operaciones ya completadas.`);
          return;
        }
        if(health.ok){
          setFeedback(feedback,'block','BLOCK: la API local responde, pero la operación no pudo confirmar la sesión/transporte. Recarga una sola vez; si persiste, conserva el estado y reporta la evidencia.');
          return;
        }
      } catch {
        // Fall through to the bounded API-down message below.
      }
    }
    setFeedback(feedback,'block',errorText(error));
  }

  async function load(message?: string, preserveOnError=false): Promise<boolean> {
    // A message is supplied by successful governed operations; the shell
    // re-reads the authoritative server state, never a client-predicted state.
    if (message) host.dispatchEvent(new Event(PROJECT_CONTEXT_CHANGED, { bubbles: true }));
    if(!preserveOnError)body.replaceChildren(statusBox('loading','Cargando estado server-authoritative…'));
    try {
      const response=await client().preCodeStatus();
      if(!response.ok) throw new Error(response.message);
      render(response.data.pre_code,message);return true;
    } catch(error) {
      if(preserveOnError)return false;
      if(error instanceof DevPilotApiError && error.status===403){
        body.replaceChildren(statusBox('block','BLOCK: la API local está disponible, pero RBAC/policy denegó el acceso a Pre-code (HTTP 403). DevPilot no mutó el proyecto. Conserve esta evidencia; no reingrese contenido por fuera del producto.'));
        return false;
      }
      const text=error instanceof DevPilotApiError && error.status===0 ? 'API/transporte local no disponible. El wizard falla cerrado: ninguna acción mutante queda habilitada.' : error instanceof Error ? error.message : 'No fue posible cargar el wizard.';
      body.replaceChildren(statusBox('block',text));
      if(error instanceof DevPilotApiError&&error.status===401){const login=document.createElement('a');login.href='/login?reason=required&return=%2Fpre-code';login.textContent='Iniciar sesión y recuperar Pre-code';body.append(login);}return false;
    }
  }

  const selectedModes=new Map<string,string>();
  let editorDirty=()=>false;
  function origin(stage:PreCodeWizardStage){const schema=(stage.derivation as {schema?:string}|null)?.schema;return schema==='IE-E-TRANSFER/1'?'IE_E':schema==='IE-D-TRANSFER/1'?'IE_D':stage.mode??'';}
  function modeKey(p:PreCodeWizardProjection,s:PreCodeWizardStage){return `pre-code-mode:${p.workspace_id}:${s.stage_id}:${s.status==='MISSING'?'MISSING':s.candidate_revision??s.content_sha256}`;}
  function chosen(key:string){try{return selectedModes.get(key)??sessionStorage.getItem(key)??undefined;}catch{return selectedModes.get(key);}}
  function selectMode(key:string,value:string){selectedModes.set(key,value);try{sessionStorage.setItem(key,value);}catch{/* local selection only */}}
  function modeOptions(select:HTMLSelectElement,stage:PreCodeWizardStage){for(const value of stage.allowed_modes as string[]){const o=document.createElement('option');o.value=value;o.textContent=value==='DEVPL_MOCK'?'Mock determinístico · diagnóstico sin API':value==='MANUAL'?'Manual':value==='IE_D'?'D · diagnóstico sin API':value==='IE_E'?'Modelo externo · autoría y calidad':value==='LOCAL_MODEL'?'Modelo local · asistente de redacción':'Importar archivo local';select.append(o);}}

  function render(preCode: PreCodeWizardProjection, message?: string): void {
    body.replaceChildren();
    host.dataset.authoringRunning=String(preCode.authoring_e?.status==='E_CYCLE_RUNNING');
    for(const c of chooser.querySelectorAll<HTMLButtonElement|HTMLSelectElement>('button,select'))c.disabled=host.dataset.authoringRunning==='true';
    delete host.dataset.dVertical;
    const partial=(preCode as PreCodeWizardProjection & {segmented_progress?:{completed:number;total:number;model:string;status:string}}).segmented_progress;
    const summary=document.createElement('section'); summary.className='panel pre-code-wizard__summary'; summary.dataset.status=preCode.status;
    const currentStage=preCode.stages.find((row)=>row.stage_id===preCode.current_stage_id);
    p.textContent=preCode.stages.map(stage=>stage.label).join(' → ')+'. Orden y disponibilidad del catálogo del servidor.';
    const sh=document.createElement('h3'); sh.textContent='Preparación antes de programar';
    const version=document.createElement('p');version.textContent=`Catálogo ${preCode.catalog_version??'legacy'} · ${preCode.readiness.operative_stages_total??preCode.stages.length} etapas operativas · ${preCode.readiness.planned_stages_total??0} previstas`;summary.append(version);
    const sp=document.createElement('p'); sp.textContent=`${preCode.readiness.mandatory_stages_frozen}/${preCode.readiness.mandatory_stages_total} etapas listas. ${currentStage ? `Ahora: ${currentStage.label}.` : preCode.status==='PRE_CODE_READY' ? 'Baseline Pre-code completo; Planning es el siguiente checkpoint.' : 'Baseline documental completo; falta resolver MIASI/readiness.'}`;
    const technical=renderTechnicalDisclosure('Ver readiness y controles técnicos',`Estado: ${preCode.status} · Readiness estricta: ${preCode.readiness.status} · MIASI: ${preCode.miasi.status} · gate ${preCode.miasi.gate_status} · riesgo ${preCode.miasi.risk_level}.`);
    technical.classList.add('pre-code-wizard__technical');
    summary.append(sh,sp,technical);
    if(preCode.readiness.planned_stages_total){const planned=document.createElement('p');planned.textContent=`${preCode.readiness.operative_stages_total} etapas operativas; ${preCode.readiness.planned_stages_total} previstas y todavía bloqueadas. El progreso documental no acredita el cierre global de MIPSoftware.`;summary.append(planned);}
    const successors=preCode.stages.filter(s=>s.relative_path.includes('/successors/'));
    if(successors.length){const versions=document.createElement('details');versions.dataset.successorPointers='true';const label=document.createElement('summary');label.textContent='Versiones documentales vigentes';const list=document.createElement('ul');for(const s of successors){const item=document.createElement('li');item.textContent=`${s.label} · sucesor ${s.status} · ${s.relative_path}`;list.append(item);}versions.append(label,list);summary.append(versions);}
    if(partial && partial.status==='IN_PROGRESS'){
      const progress=document.createElement('p');progress.className='notice notice--info';progress.dataset.preCodeSegmentProgress='true';
      const artifact=currentStage?.stage_id==='architecture'?'Architecture':'Requirements';
      progress.textContent=`${artifact}: ${partial.completed}/${partial.total} unidades guardadas con ${partial.model}. No existe nuevo DRAFT hasta completar la secuencia; nunca reintentes una llamada con resultado incierto.`;
      summary.append(progress);
    }
    if(partial?.status==='LEGACY_REQUIRES_RECONCILIATION' && currentStage?.stage_id==='architecture'){
      const progress=document.createElement('p');progress.className='notice notice--warning';progress.dataset.preCodeLegacyProgress='true';
      progress.textContent='Architecture C03 quedó interrumpida. El plan anterior y sus recibos permanecen intactos. C04 sólo abrirá un plan sucesor tras tu acción explícita si no existe trabajo ya completado.';
      summary.append(progress);
    }
    if(partial?.status==='LEGACY_COMPLETE_REVIEW' && currentStage?.stage_id==='architecture'){
      const progress=document.createElement('p');progress.className='notice notice--warning';progress.dataset.preCodeLegacyProgress='true';
      progress.textContent='Architecture C04 conserva diez unidades completadas y un DRAFT original inmutable. C05 exige revisar y corregir su semántica; no se reejecutará el modelo para reemplazarlo automáticamente.';
      summary.append(progress);
    }
    if(message){ const m=document.createElement('p'); m.className='notice notice--'+(message.startsWith('Configuración guardada')&&preCode.authoring_e?.status!=='READY_E'?'block':'pass'); m.setAttribute('role','status'); m.textContent=message; summary.append(m); }
    const currentStatus=currentStage?.status ?? 'UNKNOWN';
    const allCatalogFrozen=preCode.readiness.mandatory_stages_frozen===preCode.readiness.mandatory_stages_total;
    const atC03Boundary=!currentStage && allCatalogFrozen && preCode.status!=='PRE_CODE_READY';
    const nextAction=preCode.status==='PRE_CODE_READY'
      ? 'Pre-code está READY. La siguiente frontera gobernada es Planning/Roadmap.'
      : atC03Boundary
        ? 'Confirma la aplicabilidad MIASI del producto y deja que DevPilot recalcule readiness estricta.'
        : currentStatus==='APPROVAL_REQUIRED'
          ? 'Revisa el diff y solicita/verifica el approval antes de aplicar.'
          : currentStatus==='APPLIED'
            ? 'Congela la etapa aplicada para habilitar la siguiente.'
            : currentStatus==='FROZEN'
              ? 'Continúa con la siguiente etapa disponible.'
              : preCode.authoring_e?.status==='E_CYCLE_RUNNING'?'Espera la respuesta o consulta estado persistido; no reenvíes.':preCode.authoring_e?.allowed_actions.includes('review')?'Revisa el candidato y su Q2; registra la revisión.':preCode.authoring_e?.allowed_actions.includes('transfer')?'Crea el DRAFT gobernado a partir del RAW evaluado.':preCode.authoring_e?.status==='READY_E'?'Revisa y genera el ciclo autorizado.': 'Completa el contenido de la etapa actual y valida antes de pedir approval.';
    const guide=renderCriticalPathGuidance({
      eyebrow:`Pre-code · ${preCode.stages.length} etapas`,
      title:currentStage ? `Etapa ${currentStage.order}: ${currentStage.label}` : preCode.status==='PRE_CODE_READY' ? 'Pre-code listo' : 'Boundary C-03 · MIASI/readiness',
      summary:atC03Boundary ? 'Los documentos del catálogo ya están FROZEN. MIPSoftware sigue siendo el estándar transversal; este perfil Pre-code acredita su slice gobernado y MIASI/readiness decide si puede avanzar a Planning, sin afirmar que todas las fases del registry MIPSoftware global hayan sido ejecutadas.' : 'Cada etapa conserva la misma secuencia gobernada: draft → validar/diff → approval → apply → freeze.',
      steps:[],
      nextAction,
      blocker:preCode.readiness.status==='PASS' ? 'Sin blocker de readiness para este milestone.' : atC03Boundary ? 'MIASI debe quedar evaluado y el gate debe PASS antes de declarar PRE_CODE_READY.' : 'La etapa actual debe completar sus gates antes de avanzar.',
      approvalEffect:'El approval autoriza únicamente el plan/diff actual; no salta validación ni freeze.',
      recoveryHref:'/recovery',
    });
    // R02-08: an advisory, read-only audit of the first three FROZEN stages.
    // Never use its result to grant authority or silently reopen a FROZEN.
    const coverage=(preCode as PreCodeWizardProjection & {product_definition_coverage?: {
      result?:string;scope_capability_ids?:string[];untraced_scope_ids?:string[];
      findings?:Array<{rule_id:string;severity:string;observed:string;remediation:string}>;
      reference_evidence?:Array<{capability_id:string;scope_ref:string;scope_excerpt:string;requirement_rf:string|null;requirement_ref:string|null;requirement_excerpt:string;origin_verified:boolean;semantic_verified:boolean}>;
      cross_artifact_links?:Array<unknown>;
      limitations?:string[];model_calls?:number;automatic_semantic_approval?:boolean;
    }|null}).product_definition_coverage;
    let coveragePanel:HTMLElement|null=null;
    if(coverage){
      const pane=document.createElement('section');pane.className='panel';pane.dataset.productDefinitionCoverage='true';
      const head=document.createElement('h3');head.textContent='Cobertura y coherencia de Product Definition';
      const state=document.createElement('p');state.className='notice notice--info';
      state.textContent=`Auditoría de solo lectura · ${coverage.result??'REVIEW_REQUIRED'} · ${coverage.scope_capability_ids?.length??0} capacidades · ${coverage.untraced_scope_ids?.length??0} sin RF de origen · 0 llamadas al modelo.`;
      pane.append(head,state);
      const guided=document.createElement('div');guided.className='guided-only';guided.dataset.coverageGuided='true';
      const explanation=document.createElement('p');explanation.textContent='DevPilot comprueba si cada capacidad del MVP tiene un requisito relacionado. Esto no demuestra que ambos textos signifiquen lo mismo. La revisión no cambia los documentos ya aprobados ni impide avanzar por Architecture.';
      guided.append(explanation);
      const next=document.createElement('p');next.textContent='Para revisar las dudas, abre Documentos y compara Vision, MVP Scope y Requirements. La aplicabilidad de IA se decidirá mediante MIASI en su checkpoint, no aquí.';
      guided.append(next);
      const docLink=document.createElement('a');docLink.href='/workspace/documents';docLink.textContent='Abrir Documentos para comparar las fuentes →';guided.append(docLink);
      const shortList=document.createElement('ul');
      for(const finding of (coverage.findings??[]).slice(0,8)){
        const li=document.createElement('li');li.textContent=finding.rule_id==='CROSS_ARTIFACT_SEMANTICS_UNPROVEN'?'Pendiente: revisar que Vision, Scope y Requirements describan la misma solución.':finding.rule_id==='PRODUCT_AI_APPLICABILITY_UNVERIFIED'?'Pendiente: determinar en MIASI si el producto entregado incluye IA; usar IA para redactar documentos no implica que el producto la incorpore.':`${finding.rule_id}: ${finding.observed}`;shortList.append(li);
      }
      guided.append(shortList);pane.append(guided);
      const expert=document.createElement('div');expert.className='expert-only';expert.dataset.coverageExpert='true';
      const explanationExpert=document.createElement('p');explanationExpert.textContent='Evidencia literal Scope → RF: presencia comprobada por Origen en el RF, equivalencia semántica NO certificada. Vision → Scope carece todavía de un dictamen semántico vinculado.';
      expert.append(explanationExpert);
      const rows=coverage.reference_evidence??[];
      if(rows.length){
        const list=document.createElement('ol');list.dataset.coverageReferenceEvidence='true';
        for(const ref of rows){
          const li=document.createElement('li');
          const title=document.createElement('strong');title.textContent=`${ref.capability_id} → ${ref.requirement_rf??'SIN RF'} · ${ref.origin_verified?'origen literal verificado':'falta origen'} · semántica pendiente`;
          const scope=document.createElement('p');scope.textContent=`${ref.scope_ref}: ${ref.scope_excerpt}`;
          const req=document.createElement('p');req.textContent=`${ref.requirement_ref??'Sin RF'}: ${ref.requirement_excerpt||'Sin comportamiento asociado'}`;
          li.append(title,scope,req);list.append(li);
        }
        expert.append(list);
      }
      const findings=coverage.findings??[];
      if(findings.length){
        const h=document.createElement('h4');h.textContent='Hallazgos técnicos y remediación';const items=document.createElement('ul');items.dataset.productDefinitionFindings='true';
        for(const issue of findings.slice(0,12)){
          const item=document.createElement('li');item.textContent=`${issue.severity} · ${issue.rule_id}: ${issue.observed}. Siguiente acción: ${issue.remediation}`;items.append(item);
        }
        expert.append(h,items);
      }
      const d=document.createElement('a');d.href='/workspace/documents';d.textContent='Consultar fuentes originales en Documentos →';expert.append(d);
      pane.append(expert);coveragePanel=pane;
    }
    body.append(summary);
    if(coveragePanel)body.append(foldPreCodeSection('Cobertura y coherencia de Product Definition',coveragePanel,'coverage',false));
    body.append(guide,stageStepper(preCode.stages,preCode.current_stage_id));
    if(preCode.authoring_block_plan){
      const plan=preCode.authoring_block_plan;
      const panel=document.createElement('div');
      const note=document.createElement('p');note.textContent=plan.note;panel.append(note);
      for(const family of plan.families){
        const card=document.createElement('section');card.className='card';
        const heading=document.createElement('h4');heading.textContent=`${family.label} — ${family.status}`;
        const details=document.createElement('p');details.textContent=`Perfil: ${family.profile}. Fuentes verificadas: ${family.known_bytes.toLocaleString('es-CO')} bytes; futuras: ${family.future_sources}. Proyección de volumen (no costo): ${family.estimated_source_bytes.map(n=>n.toLocaleString('es-CO')).join(' / ')} bytes. E: ${family.professional_execution}. El volumen de fuentes no determina por sí solo la admisión: se comprueba el serializador, cada ruta y la capacidad acumulada antes de cada despacho.`;
        const list=document.createElement('ul');for(const source of family.sources){const li=document.createElement('li');li.textContent=`${source.source_id}: ${source.status}${source.bytes===undefined?'':` (${source.bytes} bytes)`}`;list.append(li);}
        card.append(heading,details,list);
        for(const scenario of family.wire_scenarios??[]){const line=document.createElement('p');line.textContent=`Candidato hipotético ${scenario.future_document_bytes.toLocaleString('es-CO')} B: fuentes + candidato ${scenario.source_plus_candidate_bytes.toLocaleString('es-CO')} B — ${scenario.status==='EXCEEDS_WIRE_LOWER_BOUND'?'EXCEDE envolvente; no autorizar':'requiere preflight exacto'}`;card.append(line);}
        panel.append(card);
      }
      body.append(foldPreCodeSection('Plan prospectivo del bloque '+plan.block,panel,'block-plan',false));
    }
    const frozenEvidence=frozenEvidencePanel(preCode.stages,preCode.workspace_id,async id=>{const response=await client().authoringOperation('export_result',{},'',id);if(!response.ok)throw new Error(response.message);return response.data.operation_result;});
    if(frozenEvidence)body.append(frozenEvidence);
    if(currentStage?.professional_status?.startsWith('PLANNED_') && currentStage.operative!==false && !currentStage.allowed_modes.includes('IE_E'))body.append(statusBox('info',currentStage.availability_reason??'La modalidad externa profesional aún no está habilitada para esta familia. Se mantienen las modalidades históricas.'));
    if(currentStage?.operative===false){body.append(statusBox('info',currentStage.availability_reason??'Etapa prevista; su contrato operativo y autorización están pendientes.'));return;}
    const architecture=preCode.stages.find(row=>row.stage_id==='architecture');
    const commonArchitecture=architecture?.professional_status==='I04_STAGING_ONLY' || architecture?.professional_status==='E_LIMITED_PILOT' || architecture?.professional_status==='I04_OFFLINE_FIXTURE';
    if(currentStage?.professional_status==='I04_STAGING_ONLY'){body.append(statusBox('info',currentStage.availability_reason??'I04: preparación común; generación y publicación no autorizadas.'));return;}
    if(architecture && !commonArchitecture && (preCode.current_stage_id==='architecture' || architecture.status!=='MISSING')){
      body.append(renderArchitectureWorkbench({projection:preCode,session,client,refresh:async message=>{await load(message);},
        lifecycle:preCode.current_stage_id==='architecture'?stageEditor(architecture,preCode,true):undefined,
        companion:preCode.architecture_adr_bundle?.required && !preCode.architecture_adr_bundle.ready?renderArchitectureAdrGate(preCode.architecture_adr_bundle):undefined}));
    }
    if(!currentStage && preCode.readiness.mandatory_stages_frozen===preCode.readiness.mandatory_stages_total && preCode.status!=='PRE_CODE_READY') {
      body.append(renderC03ReadinessGate(preCode));
      return;
    }
    if(preCode.status==='PRE_CODE_READY'){
      const done=document.createElement('section'); done.className='panel pre-code-wizard__done'; done.dataset.preCodeReady='true';
      const dh=document.createElement('h3'); dh.textContent='PRE_CODE_READY';
      const dp=document.createElement('p'); dp.textContent=`Las ${preCode.stages.length} etapas del catálogo están FROZEN; se conservan los gates globales MIP/MIASI y las obligaciones pendientes.`;
      done.append(dh,dp); body.append(done); return;
    }
    const stage=preCode.stages.find((row)=>row.stage_id===preCode.current_stage_id);
    if(!stage){ body.append(statusBox('block','BLOCK: no existe current stage determinístico.')); return; }
    const adrGate=preCode.architecture_adr_bundle;
    if(adrGate?.required && !adrGate.ready){
      if(commonArchitecture)body.append(renderArchitectureAdrGate(adrGate,true));
      if(stage.order>4) return;
    }
    if(stage.stage_id==='architecture' && !commonArchitecture) return;
    const editor=stageEditor(stage,preCode);
    if(stage.upstream_revalidation_required){
      const stale=document.createElement('section');stale.className='panel';stale.dataset.sourceRevalidation='true';const note=document.createElement('p');note.textContent='Una fuente cambió. El documento FROZEN anterior se conserva; prepara un sucesor antes de continuar.';const output=document.createElement('p');output.setAttribute('role','status');
      const prepare=button('Revisar lote de sucesores afectados',async()=>{try{const r=await client().authoringOperation('plan_source_revalidation',{preview:true},'',preCode.current_stage_id??'product-vision');const plan=r.data.operation_result as {batch_sha256:string;plan:{stages:string[]}};output.textContent=`Orden de regeneración: ${plan.plan.stages.join(' → ')}. Generación determinística, sin inferencias; cada documento requiere revisión, aprobación, aplicación y freeze.`;const confirm=button('Confirmar lote y preparar siguiente sucesor',async()=>{if(!await ensureLiveHumanSession(output))return;confirm.disabled=true;try{await client().authoringOperation('plan_source_revalidation',{confirmed:true,batch_sha256:plan.batch_sha256},'',preCode.current_stage_id??'product-vision');await load();}catch(error){await renderGovernedError(output,error);confirm.disabled=false;}});stale.append(confirm);}catch(error){await renderGovernedError(output,error);}});stale.append(note,prepare,output);body.append(stale);
    }
    if(preCode.advisor){

    }
    body.append(editor);
  }

  function externalCandidate(preCode: PreCodeWizardProjection): HTMLElement {
      const e=preCode.authoring_e!;
      const usd=(n:number|undefined)=>n===undefined?'pendiente de configurar':`USD ${(n/1000000).toFixed(4)}`;
      const panel=document.createElement('section');panel.className='panel';panel.dataset.authoringE='true';
      const heading=document.createElement('h3');heading.textContent='Modelo externo · '+(preCode.stages.find(s=>s.stage_id===preCode.current_stage_id)?.label??'artefacto actual');
      const state=document.createElement('p');state.textContent=`${e.status==='READY_E'?'READY_E: configuración guardada y todas las etapas compatibles.':e.status==='E_PREFLIGHT_BLOCK'?(e.binding_sha256||(e as typeof e & {configuration_saved?:boolean}).configuration_saved?'Configuración guardada · generación bloqueada (E_PREFLIGHT_BLOCK).':'Preparación bloqueada · no se acredita una configuración guardada (E_PREFLIGHT_BLOCK).'):e.status==='DRAFT_OCCUPIED'?'Etapa ocupada: E pendiente de abandono explícito del borrador anterior.':e.status==='EXPIRED'?'Consentimiento vencido: se conserva la configuración; requiere confirmación explícita antes de cualquier nuevo envío.':e.status==='CONSENT_REVOKED'?'Consentimiento revocado: no se permite nuevo envío.':e.status} · ${e.mode} · ${e.initial_candidates} candidato inicial`;
      state.dataset.authoringEState='true';state.className='notice notice--'+(e.status==='READY_E'?'pass':e.status==='E_PREFLIGHT_BLOCK'?'block':'info');state.setAttribute('role',e.status==='E_PREFLIGHT_BLOCK'?'alert':'status');
      const modelLabel=(id:string)=>id?(e.configuration_options?.models.find(m=>m.id===id)?.display_name??id):'Identidad anterior no verificable';
      const roles=document.createElement('p');roles.textContent=`Autor: ${modelLabel(e.author)} · Evaluador: ${modelLabel(e.evaluator)}`;
      const budget=document.createElement('p');budget.textContent=`Reserva conservadora inicial (autor + evaluación): ${usd(e.base_estimate_micro_usd)} · ${e.cycle_authorized_max_micro_usd!=null?`máximo del ciclo autorizado: ${usd(e.cycle_authorized_max_micro_usd)}`:e.result?"ciclo ejecutado; consulta recibos abajo":"máximo del ciclo pendiente de verificación"}. Saldo del proveedor desconocido. Los cargos parciales pueden existir; no se consulta al proveedor.`;
      const sourceSummary=document.createElement('p');sourceSummary.dataset.sourceSummary='true';sourceSummary.textContent=`Fuentes requeridas: ${e.source_resolution?.required??e.source_ids?.length??((e.confirmed_sources?.length??0)+(e.required_sources?.length??0))}. Verificadas: ${e.confirmed_sources?.length??'pendiente de lectura'}. Pendientes: ${e.source_resolution?.pending??e.required_sources?.length??'por comprobar'}. ${e.source_resolution?.reason??'Su lectura no renueva consentimiento ni permite envíos.'}`;

      const inlineAuthority=!!(e.status!=='READY_E'&&e.authority_plan&&(e.allowed_actions.includes('authorize_quality_successor')||e.allowed_actions.includes('reconfigure')&&!e.configuration_read_only)&&(preCode.authoring_block_plan?.families.some(f=>f.stage_id===preCode.current_stage_id)||preCode.workspace_id==='i42-validacion'&&['business-case','stakeholders','product-vision','scope','mvp-scope'].includes(preCode.current_stage_id??'')));
      const next=document.createElement('p');const explanations:Record<string,string>={E_Q2_MODE_REQUIRED_DUAL_NO_DOWNGRADE:inlineAuthority?'Siguiente paso: en Autorizar siguiente ciclo en Pre-code revisa el plan y el costo. Si realmente es de riesgo bajo y no exige DUAL, confirma el alcance, pulsa Revisar autorización de ciclo y luego Registrar autorización revisada. Después confirma las fuentes y guarda una vez; verifica READY_E. Si exige DUAL, detente.':'No hay autorización SINGLE aplicable ni plan inline disponible. Si DUAL es obligatorio no continúes en SINGLE. Consulta las guardas y Recovery.',E_MATERIAL_AUTHORITY_NOT_PRESENT:inlineAuthority?'Falta vincular autoridad material. Si acabas de registrarla para este plan exacto, confirma las fuentes y guarda una vez; si no, revisa y registra la autorización en Pre-code. Comprueba READY_E.':'Falta autoridad material limitada. Consulta Model Gateway / Settings.','CONTEXT_INSUFFICIENT: BUDGET':'El contenido de las fuentes supera la capacidad contextual admitida. No faltan necesariamente documentos. No modifiques ni recortes fuentes FROZEN; no cambies el límite en USD. Requiere revisar la capacidad del perfil antes de configurar.',E_UPSTREAM_BUDGET:'Las fuentes exceden el límite contextual del perfil. No se autoriza recortar evidencia ni aumentar el gasto para resolverlo.',E_CONTEXT_CAP:'La solicitud serializada supera la capacidad técnica de la ruta. No se permite generar; revisa el plan de contexto y los límites del modelo.',E_REINFORCED_REVIEW_REQUIRED:'Este caso requiere revisión reforzada por riesgo o incertidumbre. No se autoriza aceptación ordinaria SINGLE ni se exige contratar otro modelo desde este flujo.'};next.textContent=(e.status==='E_PREFLIGHT_BLOCK'?'No generes todavía. Revisa las causas por rol y consulta el estado persistido después de resolverlas. Guardar no equivale a READY_E; no repitas el guardado si el acto vigente sigue válido. ':'')+(e.next_action?.includes('E_Q2_CAPACITY_FORECAST')?'La reserva por rol no admite una evaluación Q2 con un candidato de tamaño representativo. No se ejecutó autoría. Si procede y no es obligatorio refinar, desmarca refinamiento, revisa el nuevo plan de dos llamadas y autorízalo explícitamente. Si se requiere refinamiento o DUAL, detente: requiere una solución de capacidad.':explanations[e.next_action]??e.next_action);
      panel.append(heading,state,roles,budget,sourceSummary,next);
      const forecast=(e as typeof e & {capacity_forecast?:{raw_bytes:number;roles:{role:string;allowed:boolean;reason:string;input_upper?:number;input_limit:number;cost_upper_micro_usd?:number;cost_limit_micro_usd?:number;prior_settled_tokens_max?:number}[]}[]}).capacity_forecast;
      if(forecast?.length){const details=document.createElement('details');details.dataset.capacityForecast='true';const title=document.createElement('summary');title.textContent='Capacidad Q2 / reevaluación: escenarios de tamaño';const note=document.createElement('p');note.textContent='Estimaciones conservadoras del serializador real, no conteo exacto de tokens ni autorización. Los escenarios mayores son informativos; la solicitud efectiva se verifica antes de cada despacho. No mide la calidad ni garantiza que el refinamiento quepa. En el perfil de capacidad ampliada, las fases siguientes dependen también de tokens realmente conciliados y del saldo; no se suma una autorización implícita.';details.append(title,note);const table=document.createElement('table');const head=table.insertRow();for(const label of ['RAW (KiB)','Rol','Entrada / reserva','Costo / reserva','Resultado']){const th=document.createElement('th');th.textContent=label;head.append(th);}for(const scenario of forecast)for(const role of scenario.roles){const row=table.insertRow();for(const text of [(scenario.raw_bytes/1024).toFixed(0),role.role,`${role.input_upper??'—'} / ${role.input_limit}`,`${usd(role.cost_upper_micro_usd)} / ${usd(role.cost_limit_micro_usd)}`,role.allowed?(role.prior_settled_tokens_max!==undefined?`Compatible por rol; uso anterior máximo ${role.prior_settled_tokens_max}`:'Compatible'):role.reason])row.insertCell().textContent=text;}details.append(table);panel.append(details);}

      if(inlineAuthority&&['E_Q2_MODE_REQUIRED_DUAL_NO_DOWNGRADE','E_MATERIAL_AUTHORITY_NOT_PRESENT'].includes(e.next_action)){const jump=button('Ir a autorización del siguiente ciclo',()=>{const target=panel.querySelector<HTMLElement>('[data-owner-scope-inline]');target?.scrollIntoView({block:'start'});target?.querySelector<HTMLInputElement>('input')?.focus();});panel.append(jump);}
      if(e.status==='E_CYCLE_RUNNING')panel.append(authoringActivity('Ciclo profesional en curso','Estado confirmado por el servidor. No se conoce el avance interno exacto; consulta Recovery o estado persistido.'));
      const preflight=(e as typeof e & {preflight_report?:{roles:Array<{role:string;allowed:boolean;stage:string;reason:string;access_route_id?:string;input_upper?:number;output_upper?:number;cost_reserve_micro_usd?:number;budget?:{scope:string;kind:string;estimated:number;limit:number}}>;all_stages_compatible?:boolean}}).preflight_report;
      if(preflight?.roles?.length){
        const diagnostic=document.createElement('div');diagnostic.dataset.authoringEPreflight='true';diagnostic.className='notice notice--'+(preflight.all_stages_compatible?'info':'block');
        diagnostic.setAttribute('role',preflight.all_stages_compatible?'status':'alert');
        const label=document.createElement('p');label.textContent=preflight.all_stages_compatible?'Preflight: todas las etapas compatibles, sin inferencias.':'Preflight bloqueado: no se permite generar. Causas verificadas por etapa:';
        const table=document.createElement('table');table.style.width='100%';table.style.overflowWrap='anywhere';const header=table.insertRow();
        for(const title of ['Rol','Etapa / razón','Scope','Estimación / límite']){const th=document.createElement('th');th.textContent=title;header.append(th);}
        for(const r of preflight.roles){const row=table.insertRow();const b=r.budget;for(const value of [r.role,`${r.stage} · ${r.allowed?'compatible':r.reason}`,b?.scope??r.access_route_id??'—',b?`${b.kind==='USD'?'USD ':''}${b.estimated} / ${b.limit}${b.kind==='tokens'?' tokens':''}`:r.input_upper!==undefined?`Entrada ≤ ${r.input_upper}; salida ≤ ${r.output_upper??'—'}; reserva ${usd(r.cost_reserve_micro_usd)}`:'—'])row.insertCell().textContent=value;}
        diagnostic.append(label,table);panel.append(diagnostic);
      }
      const live=e as typeof e & {historical_authority_verified?:boolean;authority_pin_drift?:string[]};
      if(live.historical_authority_verified===false){const diagnosis=document.createElement('p');diagnosis.dataset.authorityDiagnosis='true';diagnosis.textContent=`Acto histórico no verificado. Pins que requieren revinculación: ${(live.authority_pin_drift??[]).join(', ')||'sin discrepancia de pins; consulta diagnóstico de autoridad'}. Las fuentes vigentes se consultan con la autoridad actual. Reconfirmar crea un sucesor sólo si la sesión Owner y las guardas lo permiten; no renueva autoridad material.`;panel.append(diagnosis);}
      if(e.status==='DRAFT_OCCUPIED')return panel;
      const feedback=document.createElement('p');feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');
      const actions=document.createElement('div');actions.className='ae-actions';let dirty=false,busy=false;let generate:HTMLButtonElement|undefined;
      const lock=(changed=true)=>{dirty=changed;if(generate)generate.disabled=dirty||busy;for(const control of panel.querySelectorAll<HTMLButtonElement>('[data-owner-scope-inline] button'))if(changed)control.disabled=true;feedback.textContent=dirty?'Hay cambios sin guardar o consentimiento revocado. Guarda la política o consulta el estado persistido antes de generar.':'Se mantiene la política persistida. Puedes continuar con sus permisos vigentes.';};
      if(e.configuration_options||e.binding_sha256){
        const successor=e.allowed_actions.includes('new_cycle');const form=renderAuthoringPolicy(successor?{...e,consent:{effective:false,historically_confirmed:true,revoked:e.consent?.revoked??false,expired:false,new_confirmation_required:true}}:e,async policy=>{if(busy)throw new AuthoringSaveNotSent('Otra operación está en curso');busy=true;try{try{await client().authSession();}catch(error){throw new AuthoringSaveNotSent(errorText(error));}const r=successor?await client().authoringOperation('new_cycle',{policy,expected_binding:e.binding_sha256,confirmed:true,reason:'Nuevo candidato explícitamente confirmado desde el wizard, sin reutilizar calidad anterior.'},'',preCode.current_stage_id??'product-vision'):await client().preCodeDraft(preCode.current_stage_id??'product-vision',{mode:'IE_E',content:'',e_action:e.allowed_actions.includes('reconfigure')?'reconfigure':'configure',e_binding:e.allowed_actions.includes('reconfigure')?e.binding_sha256:undefined,e_policy:policy});if(!r.ok)throw new DevPilotApiError(r.message,409,r);const envelope=r.data as {authoring_e?:{status?:string;next_action?:string;authority_plan?:unknown};operation_result?:{status?:string;next_action?:string;authority_plan?:unknown}};const saved=envelope.authoring_e??envelope.operation_result;const savedMessage=saved?.status==='READY_E'?'Configuración guardada: READY_E. Consentimiento vigente y preflight satisfecho; no se ejecutaron inferencias.':saved?.authority_plan&&['E_Q2_MODE_REQUIRED_DUAL_NO_DOWNGRADE','E_MATERIAL_AUTHORITY_NOT_PRESENT'].includes(saved?.next_action??'')?'Configuración guardada. Siguiente paso: revisar y registrar autorización en Pre-code si procede SINGLE. Luego confirmar fuentes, guardar una vez y verificar READY_E. No generar aún.':`Configuración guardada; preflight pendiente: ${saved?.next_action??saved?.status??'consulta el estado persistido'}. No generar hasta resolverlo.`;if(!await load(savedMessage,true)){lock(true);setFeedback(feedback,'block','El servidor confirmó el guardado. No repitas la escritura; no se pudo actualizar la vista. Consulta estado persistido o inicia sesión.');throw new AuthoringSaveConfirmed('El servidor confirmó el guardado; sólo falta recuperar la vista');}}catch(error){lock(true);throw error;}finally{busy=false;}},lock,false);
        if(!successor&&(e.configuration_read_only||!e.allowed_actions.some(a=>['configure','reconfigure'].includes(a)))){for(const control of form.querySelectorAll<HTMLInputElement|HTMLButtonElement|HTMLTextAreaElement|HTMLSelectElement>('input,button,textarea,select'))control.disabled=true;}if(successor){const next=document.createElement('details');const label=document.createElement('summary');label.textContent='Preparar un nuevo candidato con calidad propia';next.append(label,form);panel.append(next);}else panel.append(form);
      }
      if(inlineAuthority&&e.authority_plan){
        const scopePanel=document.createElement('section');scopePanel.className='ae-section';scopePanel.dataset.ownerScopeInline='true';
        const h=document.createElement('h4');h.textContent=e.allowed_actions.includes('authorize_quality_successor')?'Autorizar nuevo candidato — conservar el anterior':'Autorizar siguiente ciclo en Pre-code';
        const note=document.createElement('p');note.textContent='Sólo piloto SINGLE de riesgo bajo, datos autorizados y sin obligación de muestra DUAL. Revisa el plan exacto. No genera ni aprueba el documento.';
        const plan=e.authority_plan;const reserve=Number(plan.reserve_micro_usd);const remaining=Number(plan.remaining_micro_usd);
        const conditional=plan.capacity_contract==='IE-E-BLOCK-CAPACITY/1';const cap=document.createElement('input');cap.type='number';cap.min='0.01';cap.max=String(Math.min(2000000,remaining)/1000000);cap.step='0.000001';cap.value=String(Math.min(conditional?2000000:Math.ceil(reserve/10000)*10000,Math.min(2000000,remaining))/1000000);cap.setAttribute('aria-label','Máximo autorizado del ciclo en USD');
        const l=document.createElement('label');l.textContent='Máximo autorizado del ciclo (USD) · '+(conditional?'reserva inicial '+usd(reserve)+'; roles suplementarios condicionales, límite por solicitud USD 1,00':'techo del plan '+usd(reserve))+' · vigencia 1 hora';l.append(cap);
        const accept=document.createElement('input');accept.type='checkbox';const al=document.createElement('label');al.className='ae-check';al.append(accept,document.createTextNode('Confirmo riesgo bajo, ausencia de incertidumbre material o muestra DUAL exigible, y derechos y autorización de envío de las fuentes a las rutas indicadas.'));
        const preview=document.createElement('pre');preview.textContent=JSON.stringify(plan,null,2);const details=document.createElement('details');const su=document.createElement('summary');su.textContent='Consultar plan exacto y fuentes del ciclo';details.append(su,preview);
        const result=document.createElement('p');result.setAttribute('role','status');if(reserve>Math.min(2000000,remaining))result.textContent='El techo del plan excede el presupuesto disponible; no autorices este ciclo.';let pending:Record<string,unknown>|undefined;let proofHash='';
        const confirm=button('Registrar autorización revisada',async()=>{if(!pending||!proofHash||!accept.checked||dirty||busy)return;busy=true;confirm.disabled=true;check.disabled=true;try{
          if(!await ensureLiveHumanSession(result))return;
          const response=await client().registerExternalCatalogue({...pending,confirmed:true,expected_plan_sha256:proofHash});if(!response.ok)throw new Error(response.message);
          pending=undefined;proofHash='';await load('Autoridad registrada sin inferencias. Confirma el alcance y guarda una vez la revisión siguiente; después comprueba READY_E.');
        }catch(error){pending=undefined;proofHash='';await renderGovernedError(result,error);result.append(document.createTextNode(' Consulta estado persistido antes de repetir.'));}finally{busy=false;} });confirm.disabled=true;
        const check=button('Revisar autorización de ciclo',async()=>{if(dirty||busy||!accept.checked)return;busy=true;confirm.disabled=true;pending=undefined;proofHash='';try{
          if(!await ensureLiveHumanSession(result))return;
          const gateway=await client().externalCatalogue();if(!gateway.ok||!gateway.data.authority_plan)throw new Error('Plan actual no disponible; consulta estado persistido.');
          // Hash canonicalization is generated by server in the exact preview (see authority_plan_sha256).
          const hash=gateway.data.authority_plan_sha256;if(!hash||hash!==e.authority_plan_sha256)throw new Error('El plan cambió; consulta estado persistido.');
          const max=Math.round(cap.valueAsNumber*1e6);if(!Number.isSafeInteger(max)||max<reserve||max>Math.min(2e6,remaining))throw new Error('El máximo debe cubrir el techo del plan sin superar USD 2 ni el disponible.');
          const request={expected_revision:gateway.data.revision,workspace_id:preCode.workspace_id,issue_scope:{plan_sha256:hash,max_micro_usd:max,expires_at:Math.floor(Date.now()/1000)+3600,ordinary_risk_confirmed:true,data_authorized:true,dual_sample_not_required:true}};
          const response=await client().registerExternalCatalogue(request);if(!response.ok)throw new Error(response.message);proofHash=String(response.data.plan_sha256??'');if(!proofHash)throw new Error('La API no devolvió revisión exacta.');pending=request;preview.textContent=JSON.stringify(response.data.plan,null,2);details.open=true;confirm.disabled=false;result.textContent='Plan revisado, sin escrituras ni inferencias. Comprueba el importe y confirma.';
        }catch(error){await renderGovernedError(result,error);}finally{busy=false;} });
        const invalidate=()=>{pending=undefined;proofHash='';confirm.disabled=true;check.disabled=!accept.checked||reserve>Math.min(2000000,remaining);};accept.addEventListener('change',invalidate);cap.addEventListener('input',invalidate);check.disabled=true;
        // Pending edits invalidate the persisted plan, not just the generation button.
        scopePanel.append(h,note,l,al,details,check,confirm,result);panel.append(scopePanel);
      }
      if(e.allowed_actions.includes('generate')&&e.binding_sha256){
        generate=button(e.status==='READY_RESULT_REBUILD_NO_EGRESS'?'Reconstruir resultado desde recibos (sin inferencias)':['READY_REFINEMENT_NO_AUTHOR','READY_REVIEWED_REFINEMENT_NO_AUTHOR'].includes(e.status)?'Autorizar refinamiento sobre el candidato existente':e.status==='READY_Q2_RESUME_NO_AUTHOR'?'Continuar etapas pendientes (sin regenerar AUTHOR)':'Revisar y generar',async()=>{
          const reviewed=e.status==='READY_REVIEWED_REFINEMENT_NO_AUTHOR';const phase=reviewed?e.reviewed_refinement_plan:e.status==='READY_REFINEMENT_NO_AUTHOR'?e.result?.phase_preview as Record<string,unknown>|undefined:undefined;
          if((reviewed||e.status==='READY_REFINEMENT_NO_AUTHOR')&&(!phase||!e.result_sha256)){feedback.textContent='La evidencia de refinamiento no está disponible; consulta el estado.';return;}
          const confirmation=reviewed&&phase?`Confirmo nuevamente el envío limitado a REFINER y REEVAL del mismo candidato. Rectificaciones: ${JSON.stringify(phase.targets)}. Cota adicional ${usd(Number(phase.additional_cost_upper_micro_usd))}; máximo total del ciclo ${usd(Number(phase.max_cycle_micro_usd))}; excepción técnica exclusiva de este ciclo: ${phase.max_cycle_units} unidades conservadoras (antes 262144), proyección ${phase.projected_units}. Consentimiento válido una hora; sin repetir AUTHOR/Q2. ¿Autorizar?`:phase?`Autorizar el refinamiento del RAW ya evaluado, sin repetir AUTHOR. Reserva del refinador: ${usd(Number(phase.refiner_cost_upper_micro_usd))}; techo de reevaluación: ${usd(Number(phase.reeval_cost_ceiling_micro_usd))}. Reevaluación sólo si Q1 permite continuar; reserva exacta antes de enviar. ¿Continuar?`:e.status==='READY_RESULT_REBUILD_NO_EGRESS'?'Reconstruir desde recibos, sin inferencias. ¿Continuar?':`Confirmar el ciclo ${e.mode}: máximo ${e.refinement?4:2} llamadas. Techo autorizado ${usd(e.reserve_micro_usd)}. Para el nuevo refinamiento por fases se solicita otra confirmación antes de REFINER. Saldo del proveedor desconocido. ¿Continuar?`;
          if(!window.confirm(confirmation))return;
          if(dirty||busy||!generate)return;busy=true;generate.disabled=true;host.dataset.authoringRunning='true';for(const c of host.querySelectorAll<HTMLInputElement|HTMLButtonElement|HTMLSelectElement|HTMLTextAreaElement>('input,button,select,textarea')){if(c.textContent!=='Consultar estado persistido')c.disabled=true;}for(const f of panel.querySelectorAll('form fieldset')) (f as HTMLFieldSetElement).disabled=true;
          if(!await ensureLiveHumanSession(feedback)){busy=false;generate.disabled=true;return;}
          feedback.textContent='Ciclo autorizado en curso. No reenvíes; puedes consultar el estado persistido.';
          try{const r=await client().preCodeDraft(preCode.current_stage_id??'product-vision',{mode:'IE_E',content:'',e_binding:e.binding_sha256,...(phase?{e_operation:{confirmed:true,expected_result_sha256:e.result_sha256,expected_phase:phase,...(reviewed?{reviewed_continuation:true}:{})}}:{})});if(!r.ok)throw new Error(r.message);await load();}
          catch(error){await renderGovernedError(feedback,error);feedback.append(document.createTextNode(' Consulta el estado antes de cualquier nueva acción.'));}
          finally{busy=false;}
        });actions.append(generate);
      }
      panel.append(actions);
      const reevaluation=e.same_raw_evaluation;
      if(reevaluation){
        const note=document.createElement('p');note.dataset.sameRawEvaluation='true';note.textContent=`Reevaluación del mismo RAW: ${reevaluation.status}. ${reevaluation.reason}${reevaluation.additional_cost_upper_micro_usd===undefined?'':` Costo adicional máximo: ${usd(reevaluation.additional_cost_upper_micro_usd)}.`}`;panel.append(note);
        if(reevaluation.allowed&&e.allowed_actions.includes('reevaluate_same_raw')){
          const evaluate=button(reevaluation.status==='REBUILD_NO_EGRESS'?'Recuperar dictamen desde recibo (sin inferencias)':'Reevaluar una vez el mismo RAW con evidencia v2',async()=>{
            if(busy||!reevaluation.decision_sha256||!e.binding_sha256)return;
            if(!window.confirm(`Una evaluación integral adicional por Claude Sonnet 5.5. Mismo RAW; sin AUTHOR ni REFINER. Costo adicional máximo ${usd(reevaluation.additional_cost_upper_micro_usd)}. No se garantiza PASS. ¿Confirmar?`))return;
            busy=true;for(const c of host.querySelectorAll<HTMLInputElement|HTMLButtonElement|HTMLSelectElement|HTMLTextAreaElement>('input,button,select,textarea'))if(c.textContent!=='Consultar estado persistido')c.disabled=true;
            if(!await ensureLiveHumanSession(feedback)){busy=false;return;}
            try{const r=await client().authoringOperation('reevaluate_same_raw',{confirmed:true,expected_binding:e.binding_sha256,decision_sha256:reevaluation.decision_sha256,raw_sha256:(e.result?.fidelity as {raw_sha256?:string})?.raw_sha256},e.binding_sha256,preCode.current_stage_id??'product-vision');if(!r.ok)throw new Error(r.message);await load();}catch(error){await renderGovernedError(feedback,error);feedback.append(document.createTextNode(' Consulta el estado persistido; no repitas el envío.'));}finally{busy=false;}
          });panel.append(evaluate);
        }
      }
      if(e.result){
        const authorReceipt=e.result.author_receipt as {transport_error?:string;request_sha256?:string;model?:string;response_security?:{kind:string;scope:string;rule_ids:string[]}}|undefined;
        const transportError=authorReceipt?.transport_error??(e.result.transport_diagnostic as string|undefined);
        if(transportError){const alert=document.createElement('p');alert.className='notice notice--block';alert.setAttribute('role','alert');alert.textContent=`${transportError==='E_RESPONSE_SECRET_BLOCK'?'Respuesta descartada por SecretGuard local':'Fallo de transporte del proveedor'}: ${transportError}. ${authorReceipt?.transport_error?'No existe candidato disponible; Q1/Q2 no acreditan calidad.':'Conserva el candidato existente; no lo regeneres.'} El costo del envío incierto permanece retenido.`;panel.append(alert);}
        const securityBlock=transportError==='E_RESPONSE_SECRET_BLOCK';
        if(securityBlock&&authorReceipt?.response_security){const d=document.createElement('p');d.textContent='Diagnóstico sin contenido: '+authorReceipt.response_security.kind+' · '+authorReceipt.response_security.scope+' · '+(authorReceipt.response_security.rule_ids??[]).join(', ');panel.append(d);}
        const rejectionAction=securityBlock?'acknowledge_secret_rejection':'acknowledge_auth_rejection';
        if(e.allowed_actions.includes(rejectionAction)&&authorReceipt?.request_sha256&&e.binding_sha256){const close=button(securityBlock?'Cerrar intento bloqueado por seguridad y conservar retención':'Cerrar intento HTTP 401 y conservar retención',async()=>{
          if(busy||!window.confirm(securityBlock?'Confirma que revisaste el incidente y las fuentes, y atendiste cualquier posible exposición de credenciales. La respuesta descartada no se recupera; se conserva la reserva completa. No se desactiva SecretGuard ni se reintenta.':'Confirma cerrar el intento rechazado, conservar su reserva íntegra (costo desconocido) y liberar sólo llamadas no despachadas. No genera ni reintenta.'))return;
          busy=true;close.disabled=true;const activity=authoringActivity('Cerrando intento rechazado','Sin inferencias. Conserva el recibo y el límite retenido.');close.insertAdjacentElement('afterend',activity);
          try{if(!await ensureLiveHumanSession(feedback))return;const r=await client().authoringOperation(rejectionAction,{confirmed:true,security_review_confirmed:securityBlock,expected_binding:e.binding_sha256,expected_request:authorReceipt.request_sha256},e.binding_sha256,preCode.current_stage_id??'product-vision');if(!r.ok)throw new Error(r.message);await load(securityBlock?'Intento de seguridad cerrado sin reenvío. Reserva conservada. Prepara un nuevo ciclo independiente tras revisar el incidente.':'Intento cerrado sin reenvío. Conserva la retención y prepara un nuevo ciclo sólo después de verificar el proveedor.');}catch(error){await renderGovernedError(feedback,error);}finally{activity.remove();busy=false;}});panel.append(close);}
        const raw=document.createElement('pre');raw.className='authoring-d-raw';raw.dataset.authoringERaw='true';raw.textContent=String(e.result.child??e.result.raw??'');
        const disclosure=(label:string,child:HTMLElement)=>{const d=document.createElement('details');const summary=document.createElement('summary');summary.textContent=label;d.append(summary,child);panel.append(d);return d;};
        const q2=(e.result.child_q2??e.result.q2) as {rows?:{slot:string;score:number;severity:string;finding:string;reason:string;quote:string}[]}|undefined;
        const q1=(e.result.child_q1??e.result.q1) as {eligible_for_q2?:boolean;findings?:unknown[]}|undefined;
        const adjudication=(e.result.child_adjudication??e.result.adjudication) as {thresholds_satisfied?:boolean;reasons?:string[]}|undefined;
        const overview=document.createElement('p');const rows=q2?.rows??[];overview.textContent=`Q1: ${q1?.eligible_for_q2?'Admisible a Q2':'No acreditado'} · Q2: ${rows.length?(rows.reduce((sum,r)=>sum+r.score,0)/rows.length).toFixed(2)+'/5':'Pendiente'} · Adjudicación: ${adjudication?.thresholds_satisfied?'Umbrales satisfechos':'Pendiente / revisar'}`;if(!authorReceipt?.transport_error)panel.append(overview);
        if(e.result.historical_evaluation){const prior=e.result.historical_evaluation as {q2?:{rows?:{score:number}[]};cost_micro_usd?:number};const r=prior.q2?.rows??[];const p=document.createElement('p');p.dataset.historicalEvaluation='true';p.textContent=`Evaluación original conservada: ${r.length?(r.reduce((s,v)=>s+v.score,0)/r.length).toFixed(2)+'/5':'consultar JSON'}. Costo histórico ${usd(prior.cost_micro_usd)}. El dictamen adicional se muestra arriba y requiere revisión nueva; no se elige la nota mayor.`;panel.append(p);const history=document.createElement('pre');history.textContent=JSON.stringify(e.result.historical_evaluation,null,2);disclosure('Evaluación histórica intacta',history);}
        const spending=(e.budget??e.result.budget) as {attempts?:Array<{cycle?:string;cost_micro_usd?:number;status?:string}>;held_or_settled_micro_usd?:number}|undefined;
        if(spending){const cost=document.createElement('p');cost.dataset.authoringECost='true';const amounts=(spending.attempts??[]).filter(a=>a.cycle===e.result?.cycle&&a.status==='SETTLED'&&typeof a.cost_micro_usd==='number');cost.textContent=`Costo registrado del ciclo en recibos: ${amounts.length?'USD '+(amounts.reduce((sum,a)=>sum+(a.cost_micro_usd??0),0)/1e6).toFixed(6):'pendiente de conciliación'}. Total retenido o cargado en ledger: ${spending.held_or_settled_micro_usd===undefined?'no disponible':'USD '+(spending.held_or_settled_micro_usd/1e6).toFixed(6)}. Saldo externo desconocido; consulta Detalle económico para los importes por intento.`;panel.append(cost);}
        const table=document.createElement('table');const header=table.insertRow();for(const name of ['Criterio','Nota','Severidad','Hallazgo / fundamento']){const th=document.createElement('th');th.textContent=name;header.append(th);}for(const r of rows){const tr=table.insertRow();for(const v of [r.slot,String(r.score),r.severity,r.finding||r.reason])tr.insertCell().textContent=v;}
        const documentView=document.createElement('article');documentView.className='document-viewer__content';documentView.dataset.authoringEDocument='true';renderSafeMarkdown(documentView,raw.textContent??'');
        const identity=document.createElement('p');identity.dataset.authoringECandidateIdentity='true';identity.textContent=`${e.result.child?'Candidato refinado · evaluación propia':'Candidato original'} · SHA-256 ${(e.result.fidelity as {raw_sha256?:string}|undefined)?.raw_sha256??'no acreditado'}. ${e.allowed_actions.includes('transfer')?'Puedes crear el DRAFT gobernado y continuar con validación, approval, apply y freeze.':'Conserva el candidato y consulta sus hallazgos. Crear DRAFT requiere umbrales satisfechos y permiso del servidor.'}`;if(raw.textContent?.trim()){panel.append(identity,documentView);disclosure('Documento RAW (texto literal)',raw);disclosure('Calidad y hallazgos',table).open=true;}
        if(!transportError&&!adjudication?.thresholds_satisfied){const reasons=document.createElement('p');reasons.dataset.authoringEQualityReasons='true';reasons.textContent='Umbral de media: 4.0/5; se mantienen las demás guardas ECO. Criterios insuficientes: '+rows.filter(r=>r.score<4||r.severity!=='NONE').map(r=>r.slot+': '+r.score+'/5 ('+r.severity+')').join('; ')+'. Razones: '+(adjudication?.reasons??[]).join(', ')+'. '+e.next_action;panel.append(reasons);}
        const review=document.createElement('pre');review.className='authoring-d-raw';review.dataset.authoringEReview='true';review.textContent=JSON.stringify({status:e.result.status,q1,q2,adjudication,fidelity:e.result.fidelity,budget:spending,delta:e.result.delta},null,2);disclosure('Evidencia técnica (Expert)',review);
        const download=button('Exportar resultado JSON',async()=>{try{const response=await client().authoringOperation('export_result',{},'',preCode.current_stage_id??'product-vision');if(!response.ok)throw new Error(response.message);const bytes=new TextEncoder().encode(JSON.stringify(response.data.operation_result,null,2));const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))).map(x=>x.toString(16).padStart(2,'0')).join('');const blob=new Blob([bytes],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='devpilot-authoring-result.json';a.click();feedback.textContent='SHA-256 de los bytes descargados: '+hash;setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){await renderGovernedError(feedback,error);}});panel.append(download);
      }
      if(e.result&&e.allowed_actions.includes('review')&&e.binding_sha256){
        const confirmReview=button('Registrar revisión del candidato (sin aprobar)',async()=>{
          const f=e.result?.fidelity as {raw_sha256?:string}|undefined;
          if(!f?.raw_sha256||!await ensureLiveHumanSession(feedback))return;
          confirmReview.disabled=true;
          try{const r=await client().preCodeDraft(preCode.current_stage_id??'product-vision',{mode:'IE_E',content:'',e_binding:e.binding_sha256,e_action:'review',e_expected_sha256:f.raw_sha256,e_operation:{expected_result_sha256:e.result_sha256}});if(!r.ok)throw new Error(r.message);await load();}catch(error){await renderGovernedError(feedback,error);}
        });panel.append(confirmReview);
      }
      if(e.result&&e.allowed_actions.includes('transfer')&&e.binding_sha256){
        const move=button('Crear DRAFT gobernado: RAW intacto + metadatos (sin aprobar)',async()=>{const f=e.result?.fidelity as {raw_sha256?:string}|undefined;if(!f?.raw_sha256||!await ensureLiveHumanSession(feedback))return;move.disabled=true;try{const r=await client().preCodeDraft(preCode.current_stage_id??'product-vision',{mode:'IE_E',content:'',e_binding:e.binding_sha256,e_action:'transfer',e_expected_sha256:f.raw_sha256});if(!r.ok)throw new Error(r.message);await load('DRAFT gobernado creado; revisa antes de solicitar aprobación.');}catch(error){await renderGovernedError(feedback,error);feedback.append(document.createTextNode(' Consulta estado persistido antes de repetir la transferencia. No regeneres el candidato.'));}});panel.append(move);
      }
      if(e.owner_review){const p=document.createElement('p');p.textContent='Revisión registrada; no implica aprobación ni escritura documental.';panel.append(p);}
      if(e.budget){const d=document.createElement('details');const t=document.createElement('summary');t.textContent='Detalle económico';const b=document.createElement('pre');b.className='authoring-d-raw';b.textContent=JSON.stringify(e.budget,null,2);d.append(t,b);panel.append(d);}
      if(e.budget||e.status.includes('RECONCILIATION')||e.status.includes('CANCELLED')){const jobs=document.createElement('a');jobs.href='/recovery?authoring=jobs';jobs.textContent='Revisar trabajo, cancelación y conciliación en Recovery';actions.append(jobs);}
      actions.append(button('Consultar estado persistido',async()=>{if(busy)return;busy=true;try{await client().authSession();if(!await load('Estado persistido recuperado; verifica las fuentes y la política.',true))setFeedback(feedback,'block','No se pudo consultar el estado. Conserva el formulario y no repitas la operación.');}catch(error){await renderGovernedError(feedback,error);if(error instanceof DevPilotApiError&&error.status===401){const a=document.createElement('a');a.href='/login?reason=required&return=%2Fpre-code';a.textContent=' Iniciar sesión y recuperar Pre-code';feedback.append(a);}}finally{busy=false;}}));panel.append(feedback);return panel;
    }

  function foldPreCodeSection(title: string, content: HTMLElement, name: string, expanded: boolean): HTMLElement {
    // Reuse the already designed accordion-card surface. The state is local to
    // this render: no sessionStorage/localStorage or stale cross-project flags.
    const card=document.createElement('details');card.className='story-code-section';
    card.dataset.preCodeSectionCard=name;card.open=expanded;
    const summary=document.createElement('summary');summary.className='story-code-section__summary';
    summary.textContent=title;
    const inner=document.createElement('div');inner.className='story-code-section__body';
    const redundant=content.querySelector(':scope > h3');if(redundant)redundant.remove();
    inner.append(content);card.append(summary,inner);return card;
  }

  function renderC03ReadinessGate(preCode: PreCodeWizardProjection): HTMLElement {
    const section=document.createElement('section'); section.className='panel pre-code-c03-readiness'; section.dataset.c03Readiness='true';
    const h=document.createElement('h3'); h.textContent='Paso 13 · MIASI/MIPSoftware + Pre-code readiness';
    const p=document.createElement('p'); p.textContent='Las etapas documentales del catálogo están FROZEN y fueron ejecutadas bajo el perfil Pre-code gobernado por MIPSoftware. El estado formal del registry MIPSoftware global es una proyección distinta y todavía no está mapeado fase por fase; para cerrar este perfil falta clasificar explícitamente si el producto incorpora capacidades AI/agentic.';
    const state=document.createElement('p'); state.className='notice notice--info'; state.textContent=`MIASI ${preCode.miasi.status} · gate ${preCode.miasi.gate_status} · strict readiness ${preCode.readiness.status}. Esta decisión escribe solo runtime de DevPilot; no modifica documentos del proyecto.`;
    const feedback=document.createElement('div'); feedback.setAttribute('role','status'); feedback.setAttribute('aria-live','polite');
    const form=document.createElement('div'); form.className='pre-code-c03-readiness__form';
    const label=document.createElement('label'); label.textContent='¿El producto inventory-sales-local-greenfield usa capacidades AI/agentic?';
    const select=document.createElement('select'); select.setAttribute('aria-label','Aplicabilidad MIASI del producto');
    const no=document.createElement('option'); no.value='no'; no.textContent='No · producto sin AI/agents/RAG';
    const yes=document.createElement('option'); yes.value='yes'; yes.textContent='Sí · el producto incorpora AI/agentic'; select.append(no,yes);
    const riskLabel=document.createElement('label'); riskLabel.textContent='Riesgo declarado';
    const risk=document.createElement('select'); risk.setAttribute('aria-label','Riesgo MIASI');
    for(const value of ['low','medium','medium_high','high','critical']){const o=document.createElement('option');o.value=value;o.textContent=value;risk.append(o);}
    const capabilities=document.createElement('input'); capabilities.type='text'; capabilities.placeholder='Capacidades AI separadas por coma (solo si aplica)'; capabilities.setAttribute('aria-label','Capacidades MIASI');
    capabilities.disabled=true; risk.disabled=true;
    select.addEventListener('change',()=>{const ai=select.value==='yes';capabilities.disabled=!ai;risk.disabled=!ai;if(!ai){capabilities.value='';risk.value='low';}});
    const submit=button('Evaluar MIASI y recalcular readiness',async()=>{
      if(!await ensureLiveHumanSession(feedback))return;
      const declared=select.value==='yes';
      const caps=declared?capabilities.value.split(',').map(x=>x.trim()).filter(Boolean):[];
      try{const r=await client().preCodeMiasiApplicability({declared_ai_usage:declared,capabilities:caps,risk_level:(declared?risk.value:'low') as 'low'|'medium'|'medium_high'|'high'|'critical',evidence_refs:['owner-confirmed:13-C-03']});if(!r.ok)throw new Error(formatFindings(r));await load(declared?'MIASI evaluada. Revisa controles faltantes antes de avanzar.':'MIASI NOT_APPLICABLE confirmada por el Owner; readiness estricta fue reevaluada.');}catch(e){await renderGovernedError(feedback,e);}
    });
    const disclosure=renderTechnicalDisclosure('Qué cambia y qué no cambia','La decisión se guarda como evidencia runtime local del workspace a través de la API gobernada. No edita estándares, no ejecuta modelos/agentes/RAG ni usa red externa; el registry MIPSoftware conserva autoridad separada.');
    form.append(label,select,riskLabel,risk,capabilities,submit); section.append(h,p,state,form,feedback,disclosure); return section;
  }

  function renderArchitectureAdrGate(gate: NonNullable<PreCodeWizardProjection['architecture_adr_bundle']>, proposalsOnly=false): HTMLElement {
    const section=document.createElement('section'); section.className='panel pre-code-adr-gate'; section.dataset.architectureAdrGate='true'; section.dataset.status=gate.status;
    const h=document.createElement('h3'); h.textContent=proposalsOnly?'Propuestas ADR · materialización gobernada':'ADRs de Architecture · materialización gobernada';
    const p=document.createElement('p'); p.textContent=proposalsOnly?'Publica las propuestas ADR con un approval de archivos independiente. No selecciona tecnologías ni adopta decisiones arquitectónicas.':'Architecture ya está FROZEN. Sus decisiones ADR deben materializarse como documentos standalone antes de comenzar Security. Este paso no reinterpreta ni cambia las decisiones aprobadas.';
    const list=document.createElement('ul');
    for(const adr of gate.adrs??[]){const li=document.createElement('li');li.textContent=`${adr.adr_id} · ${adr.title} → ${adr.relative_path} · ${adr.source_state??'PENDIENTE'}`;list.append(li);}
    const feedback=document.createElement('div'); feedback.setAttribute('role','status'); feedback.setAttribute('aria-live','polite');
    section.append(h,p,list,feedback);
    if(gate.status==='REQUIRED' || gate.status==='BLOCK'){
      section.append(button('Preparar plan/diff de documentos de Architecture',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const r=await client().preCodeArchitectureAdrsPrepare();if(!r.ok)throw new Error(formatFindings(r));await load('Plan multiarchivo preparado sin escribir source. Revisa rutas/hashes y solicita approval.');}catch(e){await renderGovernedError(feedback,e);}}));
    } else if(gate.status==='PLANNED'){
      const meta=document.createElement('p'); meta.textContent=`Plan ${gate.plan_id??'n/a'} · hash ${gate.plan_hash??'n/a'}. Paths exactos: ${(gate.exact_paths??[]).join(', ')}`; section.append(meta);
      section.append(button('Solicitar approval para materializar ADRs',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const r=await client().preCodeArchitectureAdrsApprovalRequest();if(!r.ok)throw new Error(formatFindings(r));await load('Approval ADR solicitado. Abre Approval Center dirigido, decide y vuelve a verificar/aplicar.');}catch(e){await renderGovernedError(feedback,e);}}));
    } else if(gate.status==='APPROVAL_PENDING' && gate.approval_id){
      const approvalId=String(gate.approval_id); armApprovalCenterArtifactReviewHandoff(session,approvalId);
      const a=document.createElement('p'); a.textContent=`Approval ADR: ${approvalId}`; section.append(a);
      const open=document.createElement('button'); open.type='button'; open.className='button-link'; open.textContent='Abrir Approval Center dirigido ↗'; open.addEventListener('click',()=>{armApprovalCenterArtifactReviewHandoff(session,approvalId);globalThis.open(`/approvals?handoff=artifact-review&approval_id=${encodeURIComponent(approvalId)}`,'_blank','noopener,noreferrer');}); section.append(open);
      section.append(button('Verificar approval y materializar ADRs',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const shown=await client().showApproval(approvalId);const status=String((shown.data as Record<string,unknown>)?.['approval']&&((shown.data as Record<string,unknown>)['approval'] as Record<string,unknown>)['status']||'');if(status!=='approved'){setFeedback(feedback,'block',`Approval todavía está ${status||'pending'}. No se escriben ADRs.`);return;}const r=await client().preCodeArchitectureAdrsApply();if(!r.ok)throw new Error(formatFindings(r));await load('ADRs standalone materializados con approval exacto. Security queda habilitada.');}catch(e){await renderGovernedError(feedback,e);}}));
    }
    return section;
  }

  function renderPreCodeActionGuide(stage: PreCodeWizardStage, preCode: PreCodeWizardProjection, editor: HTMLElement): HTMLElement {
    const section=document.createElement('section'); section.className='panel pre-code-action-guide'; section.dataset.preCodeActionGuide='true';
    const title=document.createElement('h3'); title.textContent='Rutas para esta etapa';
    const copy=document.createElement('p'); copy.textContent='Las tarjetas muestran rutas y acciones disponibles; el selector Modo de autoría controla cómo se produce el DRAFT de esta etapa.';
    section.append(title,copy);
    const actions=preCode.advisor?.actions ?? [];

    const authoring=actionGroup('Cómo crear el DRAFT');
    if((stage.allowed_modes as string[]).includes('LOCAL_MODEL')) authoring.append(simpleActionCard('Generar propuesta con IA local','Un candidato Markdown trazable, sin publicar ni aprobar automáticamente.','RECOMENDADO',true,()=>selectAuthoringMode(editor,'LOCAL_MODEL')));
    if(stage.allowed_modes.includes('DEVPL_MOCK')){
      const c02=['architecture','security','test-strategy','traceability'].includes(stage.stage_id);
      authoring.append(simpleActionCard(c02?'DevPilot local · grounding ContextPack':'Referencia determinística (diagnóstico)',c02?'Genera un baseline técnico trazable desde artefactos FROZEN y ContextPack v2 local como grounding suplementario. No ejecuta LLM ni API externa; el Owner revisa/edita y aprueba.':'Genera una propuesta determinística desde Project Context y artefactos FROZEN, sin red ni API externa.','DIAGNÓSTICO',true,()=>selectAuthoringMode(editor,'DEVPL_MOCK')));
    }
    const manual=actions.find((row)=>row.kind==='MANUAL');
    if(stage.allowed_modes.includes('MANUAL')) authoring.append(simpleActionCard('Manual / Paste','Escribe o pega el contenido dentro del editor gobernado de esta etapa.',manual?.availability ?? 'AVAILABLE',manual?.executable ?? true,()=>selectAuthoringMode(editor,'MANUAL')));
    const imported=actions.find((row)=>row.kind==='UPLOAD_IMPORT');
    if(stage.allowed_modes.includes('IMPORT')) authoring.append(simpleActionCard('Importar archivo local','Carga Markdown local dentro del mismo wizard; no escribe source hasta approval/apply.',imported?.availability ?? 'AVAILABLE',imported?.executable ?? true,()=>selectAuthoringMode(editor,'IMPORT')));

    const auxiliary=actionGroup('Herramientas auxiliares');
    const external=actions.find((row)=>row.kind==='EXTERNAL_EDITOR');
    auxiliary.append(simpleActionCard('Abrir Documentos / preparar edición externa','DevPilot abre el workbench documental; no lanza ni controla un editor externo. Al regresar, la reconciliación sigue siendo obligatoria.',external?.availability ?? 'UNAVAILABLE',Boolean(external?.executable && external?.navigation_target),()=>{if(external?.navigation_target)globalThis.location.assign(external.navigation_target);}));
    const validation=actions.find((row)=>row.kind==='TYPED_OPERATION');
    auxiliary.append(simpleActionCard('Validar artefacto actual','El gate canónico es “Validar y preparar diff” dentro del editor. Se habilita después de materializar un DRAFT.',stage.status==='MISSING'?'DISPONIBLE DESPUÉS DE DRAFT':(validation?.availability ?? 'AVAILABLE'),false));

    const advanced=actionGroup('IA avanzada');
    for(const kind of ['AGENT','RAG'] as const){
      const action=actions.find((row)=>row.kind===kind);
      const label=kind==='AGENT'?'Agent':'RAG';
      const reasons=action?.disabled_reasons?.map((row)=>row.message).join(' · ') || 'Esta ruta avanzada no es necesaria para el baseline determinístico.';
      const c02Note=stage.order>=4?(kind==='AGENT'?'Los agentes de análisis/review no conceden permisos para publicar.':'El diseño técnico utiliza contexto local verificado; una ruta RAG/agent independiente no tiene autoridad de publicación.'):'';
      advanced.append(simpleActionCard(label,action?.availability==='AVAILABLE'?(action.purpose || 'Ruta agentic gobernada.'):`${c02Note} ${reasons}`.trim(),action?.availability ?? 'UNAVAILABLE',false));
    }
    section.append(authoring,auxiliary,advanced);
    return section;
  }

  function actionGroup(label:string):HTMLElement{
    const group=document.createElement('section'); group.className='pre-code-action-guide__group';
    const h=document.createElement('h4'); h.textContent=label; group.append(h); return group;
  }

  function simpleActionCard(label:string,purpose:string,status:string,enabled:boolean,onClick?:()=>void):HTMLElement{
    const card=document.createElement('article'); card.className='pre-code-action-guide__card'; card.dataset.status=status;
    const h=document.createElement('h5'); h.textContent=label; const badge=document.createElement('span'); badge.className='step-action-card__badge'; badge.textContent=status;
    const p=document.createElement('p'); p.textContent=purpose; card.append(h,badge,p);
    if(onClick){const b=document.createElement('button'); b.type='button'; b.textContent=label.startsWith('Abrir Documentos')?'Abrir Documentos / preparar edición externa':'Usar esta ruta'; b.disabled=!enabled; b.addEventListener('click',()=>onClick()); card.append(b);}
    return card;
  }

  function selectAuthoringMode(editor:HTMLElement,value:'DEVPL_MOCK'|'MANUAL'|'IMPORT'|'LOCAL_MODEL'):void{
    const mode=editor.querySelector<HTMLSelectElement>('[data-pre-code-authoring-mode]');
    if(!mode || !Array.from(mode.options).some((row)=>row.value===value))return;
    mode.value=value; mode.dispatchEvent(new Event('change'));
    if(value==='IMPORT') editor.querySelector<HTMLInputElement>('[data-pre-code-authoring-file]')?.click();
    else editor.querySelector<HTMLTextAreaElement>('[data-pre-code-authoring-content]')?.focus();
  }

  function semanticAdvancedDetails(model: PreCodeSemanticModel): HTMLElement {
    const details=document.createElement('details'); details.className='pre-code-semantic-details'; details.dataset.preCodeSemanticAdvanced='true';
    const summary=document.createElement('summary'); summary.textContent='Ver análisis de DevPilot';
    const intro=document.createElement('p'); intro.className='muted'; intro.textContent='Detalle avanzado para auditoría. No necesitas revisar esta estructura para completar el flujo normal.';
    const pre=document.createElement('pre'); pre.textContent=JSON.stringify(model,null,2);
    details.append(summary,intro,pre); return details;
  }

  function decisionQuestions(model: PreCodeSemanticModel, stageId: string): PreCodeSemanticItem[] {
    const order:Record<string,number>={'product-vision':1,'scope':2,'requirements':3};
    const current=order[stageId]??3;
    return (model.open_questions??[]).filter((item)=>{
      if(item.status==='REJECTED' || !item.critical)return false;
      const required=order[item.required_stage??'requirements']??3;
      if(required>current)return false;
      return !(item.status==='CONFIRMED' && Boolean((item.decision??'').trim()));
    });
  }

  function semanticDecisionInbox(model: PreCodeSemanticModel, stageId: string): { element: HTMLElement; read: () => PreCodeSemanticModel } | null {
    const draft=JSON.parse(JSON.stringify(model)) as PreCodeSemanticModel;
    const questions=decisionQuestions(draft,stageId);
    if(!questions.length)return null;
    const host=document.createElement('section'); host.className='pre-code-decision-inbox'; host.dataset.preCodeDecisionInbox='true';
    const h=document.createElement('h4'); h.textContent=`Decisiones pendientes (${questions.length})`;
    const p=document.createElement('p'); p.textContent='DevPilot ya preparó el documento. Responde solo estas decisiones porque son necesarias para que la etapa actual pueda quedar verificable; no necesitas revisar el modelo interno.';
    host.append(h,p);
    for(const item of questions){
      const row=document.createElement('div'); row.className='pre-code-decision-inbox__item'; row.dataset.semanticItemId=item.id;
      const label=document.createElement('label'); label.textContent=item.statement; label.htmlFor=`decision-${stageId}-${item.id}`;
      const impact=document.createElement('p'); impact.className='muted'; impact.textContent=`Afecta ${item.required_stage??stageId}. Fuente: ${item.source_excerpt??'Project Context'}.`;
      const input=document.createElement('input'); input.type='text'; input.id=`decision-${stageId}-${item.id}`; input.value=item.decision??''; input.placeholder='Escribe la decisión del Owner';
      input.addEventListener('input',()=>{item.decision=input.value;if(input.value.trim()){item.status='CONFIRMED';item.owner_confirmed=true;}else{item.status='OPEN';item.owner_confirmed=false;}});
      row.append(label,impact,input); host.append(row);
    }
    return {element:host,read:()=>draft};
  }

  function stageEditor(stage: PreCodeWizardStage, preCode: PreCodeWizardProjection, canonicalSurface=false): HTMLElement {
    const section=document.createElement('section'); section.className='panel pre-code-stage'; section.dataset.stageId=stage.stage_id; section.dataset.stageStatus=stage.status;
    const heading=document.createElement('h3'); heading.textContent=`${stage.order}. ${stage.label}`;
    const path=document.createElement('p'); path.className='muted'; path.textContent=`Destino gobernado: ${stage.relative_path} · Estado ${stage.status}`;
    section.append(heading,path);
    const feedback=document.createElement('div'); feedback.dataset.preCodeStageFeedback='true'; feedback.setAttribute('role','status'); feedback.setAttribute('aria-live','polite'); section.append(feedback);
    if(preCode.current_stage_id===stage.stage_id&&preCode.authoring_e?.status==='E_CYCLE_RUNNING'){section.append(externalCandidate(preCode));editorDirty=()=>false;return section;}
    const activeOrigin=origin(stage),key=modeKey(preCode,stage);
    const requested=chosen(key)??(activeOrigin||(stage.status==='MISSING'&&preCode.current_stage_id===stage.stage_id&&preCode.authoring_e?.reusable_preferences?'IE_E':'MANUAL'));
    const effectiveMode=(stage.allowed_modes as string[]).includes(requested)?requested:'MANUAL';
    const occupied=stage.status!=='MISSING';
    if(occupied&&effectiveMode!==activeOrigin&&['DRAFT','FINDINGS'].includes(stage.status)){
      const label=document.createElement('label');label.textContent='Modo de autoría';const select=document.createElement('select');select.setAttribute('aria-label','Modo de autoría');modeOptions(select,stage);select.value=effectiveMode;
      select.onchange=()=>{selectMode(key,select.value);section.replaceWith(stageEditor(stage,preCode,canonicalSurface));};label.append(select);section.append(label);
      const previous=document.createElement('section');previous.dataset.priorCandidate='true';previous.className='notice notice--info';
      const note=document.createElement('p');note.textContent=`Borrador anterior: ${activeOrigin} · ${stage.status}. El selector no cambia su origen ni sus bytes. Continúa con él o abandónalo antes de crear otro candidato; no se enviará ninguna solicitud al modelo.`;
      previous.append(note,button('Continuar con el borrador anterior',async()=>{selectMode(key,activeOrigin);section.replaceWith(stageEditor(stage,preCode,canonicalSurface));}));
      previous.append(button('Abandonar borrador y elegir otro modo',async()=>{
        if(!window.confirm('Se archivarán el borrador exacto, su procedencia y decisiones históricas. No se publica ni se elimina fuente; los recibos y costos permanecen. ¿Confirmar abandono?'))return;
        try{const registered=await client().registeredWorkspaces();const expected={workspace_id:preCode.workspace_id,stage_id:stage.stage_id,content_sha256:stage.content_sha256,revision:stage.candidate_revision,epoch:registered.data.epoch,confirmed:true,reason:'Abandono explícito del candidato para elegir otra modalidad desde Pre-code.'};
          const result=await client().preCodeDraft(stage.stage_id,{mode:'MANUAL',content:'',draft_action:'abandon',expected_candidate:expected});if(!result.ok)throw new Error(result.message);
          selectMode(`pre-code-mode:${preCode.workspace_id}:${stage.stage_id}:MISSING`,effectiveMode);await load('Borrador archivado. La misma etapa está lista para otro candidato.');
        }catch(error){await renderGovernedError(feedback,error);}
      }));section.append(previous);
      if(effectiveMode==='IE_E'&&preCode.authoring_e){const e=preCode.authoring_e;section.append(externalCandidate({...preCode,authoring_e:{...e,status:'DRAFT_OCCUPIED',next_action:'Continúa con el borrador anterior o abandónalo explícitamente antes de generar con E. Se conservan la configuración, los recibos y los costos.',configuration_read_only:true,allowed_actions:[]}}));}
      editorDirty=()=>false;return section;
    }
    if(effectiveMode==='IE_D'&&stage.status==='MISSING'&&preCode.catalog_kind==='SUCCESSOR'){
      const select=document.createElement('select');select.setAttribute('aria-label','Modo de autoría');modeOptions(select,stage);select.value=effectiveMode;select.onchange=()=>{selectMode(key,select.value);section.replaceWith(stageEditor(stage,preCode,canonicalSurface));};section.append(select);
      const d=preCode.authoring_d as unknown as {status:string;required_sources?:string[];confirmed_sources?:{id:string;sha256:string;source_ref:string;text?:string;state?:string}[];source_resolution?:{reason?:string|null};binding_sha256?:string;raw?:string;review_d?:unknown;allowed_actions?:string[];next_action?:string};
      const note=document.createElement('p');note.textContent='Diagnóstico D sin API. La captura RAW no acredita calidad profesional; review, approval, apply y freeze siguen explícitos.';section.append(note);if(d?.next_action){const reason=document.createElement('p');reason.textContent=d.next_action;reason.setAttribute('role','status');section.append(reason);}
      const fields:Record<string,HTMLTextAreaElement>={};
      if(d?.confirmed_sources?.length)section.append(renderResolvedAuthoringSources(d.confirmed_sources));
      if(d?.source_resolution?.reason){const reason=document.createElement('p');reason.textContent=d.source_resolution.reason;reason.setAttribute('role','status');section.append(reason);}
      for(const sid of d?.required_sources??[]){const label=document.createElement('label');label.textContent=authoringSourceLabel(sid);const input=document.createElement('textarea');input.setAttribute('aria-label',sid);input.required=true;if(sid==='owner-constraints')input.placeholder='Restricciones empresariales adicionales conocidas; indica explícitamente si aún no se han definido.';fields[sid]=input;label.append(input);section.append(label);if(sid==='owner-constraints')section.append(ownerConstraintsHelp('D'));}
      const run=button(d?.status==='CONFIGURE_D'?'Confirmar fuentes para D':'Generar diagnóstico D',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const body=d?.status==='CONFIGURE_D'?{mode:'IE_D' as const,content:'',e_action:'configure' as const,e_policy:{sources:Object.fromEntries(Object.entries(fields).map(([id,input])=>[id,input.value])),strategy:'A0'}}:{mode:'IE_D' as const,content:''};const result=await client().preCodeDraft(stage.stage_id,body);if(!result.ok)throw new Error(result.message);await load();}catch(error){await renderGovernedError(feedback,error);}});run.disabled=!(d?.allowed_actions??[]).includes(d?.status==='CONFIGURE_D'?'configure':'generate');section.append(run);
      if(d?.raw){const raw=document.createElement('pre');raw.textContent=d.raw;section.append(raw);section.append(button('Crear DRAFT diagnóstico para revisión',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(d.raw!)))).map(v=>v.toString(16).padStart(2,'0')).join('');const result=await client().preCodeDraft(stage.stage_id,{mode:'IE_D',content:'',e_action:'transfer',e_binding:d.binding_sha256,e_expected_sha256:digest});if(!result.ok)throw new Error(result.message);await load('DRAFT diagnóstico creado; requiere validación y decisión explícita.');}catch(error){await renderGovernedError(feedback,error);}}));}
      editorDirty=()=>false;return section;
    }
    const inbox=preCode.semantic_model && activeOrigin==='DEVPL_MOCK' && effectiveMode==='DEVPL_MOCK' && stage.status!=='MISSING' ? semanticDecisionInbox(preCode.semantic_model,stage.stage_id) : null;

    if(!canonicalSurface && ['MISSING','DRAFT','FINDINGS'].includes(stage.status)){
      const form=document.createElement('div'); form.className='pre-code-stage__editor';
      const modeLabel=document.createElement('label'); modeLabel.textContent='Modo de autoría';
      const mode=document.createElement('select'); mode.dataset.preCodeAuthoringMode='true'; mode.setAttribute('aria-label','Modo de autoría');
      modeOptions(mode,stage);mode.value=effectiveMode;
      let cleanFields:Array<[HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement,string|boolean]>=[];
      const isDirty=()=>cleanFields.some(([n,value])=>n instanceof HTMLInputElement&&n.type==='checkbox'?n.checked!==value:n.value!==value);
      mode.addEventListener('change',event=>{event.stopImmediatePropagation();const wanted=mode.value;
        if(isDirty()&&!window.confirm('Hay edición sin guardar. ¿Descartarla y cambiar de modalidad?')){mode.value=effectiveMode;return;}
        selectMode(key,wanted);editorDirty=()=>false;section.replaceWith(stageEditor(stage,preCode,canonicalSurface));
      });
      // R02-07/COR192: the dropdown is populated through existing Owner-gated
      // local readiness. Never accept an arbitrary model name or remote endpoint.
      const modelLabel=document.createElement('label'); modelLabel.textContent='Modelo Ollama instalado';modelLabel.htmlFor=`pre-code-model-${stage.stage_id}`;
      const modelInput=document.createElement('select'); modelInput.setAttribute('aria-label','Modelo local instalado');modelInput.id=`pre-code-model-${stage.stage_id}`; modelInput.dataset.r0207Model='true';
      const modelNotice=document.createElement('p'); modelNotice.setAttribute('role','status'); modelNotice.setAttribute('aria-live','polite');
      const reloadModels=button('Consultar modelos instalados',async()=>{await loadInstalledModels();}); reloadModels.type='button';
      const modelControls=document.createElement('div');modelControls.className='pre-code-model-controls';modelControls.style.display='flex';modelControls.style.flexWrap='wrap';modelControls.style.gap='0.75rem';modelControls.style.alignItems='center';
      modelInput.style.minWidth='min(100%, 19rem)';modelInput.style.flex='1 1 19rem';reloadModels.className='button-link';
      modelControls.append(modelInput,reloadModels);
      const modelPanel=document.createElement('div');modelPanel.append(modelLabel,modelControls,modelNotice);modelPanel.hidden=mode.value!=='LOCAL_MODEL';
      let modelProbeBusy=false;let localGenerationEnabled=false;
      const setModelOptions=(models:string[], selected?:string)=>{
        modelInput.replaceChildren();const choice=document.createElement('option');choice.value='';choice.textContent='Selecciona un modelo instalado';modelInput.append(choice);
        for(const name of models){const option=document.createElement('option');option.value=name;option.textContent=name;modelInput.append(option);}
        modelInput.value=(selected&&models.includes(selected))?selected:(models.length===1?models[0]:'');
        save.disabled=!correlationOK || draftBusy || (mode.value==='LOCAL_MODEL' && stage.status==='MISSING' && (!modelInput.value||!localGenerationEnabled||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5&&localSources?.status!=='READY_LOCAL')));
      };
      async function loadInstalledModels():Promise<void>{
        if(modelProbeBusy)return;modelProbeBusy=true;reloadModels.disabled=true;modelInput.disabled=true;
        modelNotice.textContent='Consultando Ollama local, sin inferencia ni API externa…';
        const previous=modelInput.value;
        try{
          const reply=await client().probeLocalModelReadiness();
          if(!reply.ok)throw new Error(formatFindings(reply));
          const providers=(reply.data as {providers?:any[]}).providers??[];
          const ollama=providers.find((item)=>item.provider_id==='ollama');
          const names=ollama?.healthy===true?(ollama.generation_models??ollama.models??[]).filter((s)=>/^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,99}$/.test(s)).slice(0,32):[];
          localGenerationEnabled=ollama?.document_authoring_allowed===true;
          setModelOptions([...new Set<string>(names)],previous||String((stage.derivation as {model?:string}|null)?.model??''));
          if(!previous)for(const entry of cleanFields)if(entry[0]===modelInput)entry[1]=modelInput.value;
          modelNotice.textContent=localDiscoveryMessage(ollama);
          reloadModels.hidden=false;
        }catch(error){setModelOptions([]);reloadModels.hidden=false;modelNotice.textContent='BLOCK: '+(error instanceof Error?error.message:'No fue posible consultar Ollama.');}
        finally{modelProbeBusy=false;reloadModels.disabled=false;modelInput.disabled=false;}
      }
      modelInput.addEventListener('change',()=>{save.disabled=!correlationOK || draftBusy || (mode.value==='LOCAL_MODEL' && stage.status==='MISSING' && (!modelInput.value||!localGenerationEnabled||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5&&localSources?.status!=='READY_LOCAL')));});

      modelPanel.append(renderLocalDiscoveryConfig(client()));
      const localSources=preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5?preCode.authoring_local:undefined;
      if(mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'&&preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5){
        const info=document.createElement('p');info.textContent='Autoría local por perfil. Las fuentes se reutilizan; confirmar no ejecuta modelos ni publica documentos.';modelPanel.append(info);
        if(localSources?.confirmed_sources?.length)modelPanel.append(renderResolvedAuthoringSources(localSources.confirmed_sources));
        if(localSources?.source_resolution?.reason){const p=document.createElement('p');p.textContent=localSources.source_resolution.reason;modelPanel.append(p);}
        const fields:Record<string,HTMLTextAreaElement>={};
        for(const sid of localSources?.required_sources??[]){const label=document.createElement('label');label.textContent=authoringSourceLabel(sid);const input=document.createElement('textarea');input.required=true;input.setAttribute('aria-label',sid);label.append(input);fields[sid]=input;modelPanel.append(label);if(sid==='owner-constraints')modelPanel.append(ownerConstraintsHelp('LOCAL'));}
        if(localSources?.status!=='READY_LOCAL'){
          const confirm=button('Confirmar fuentes para autoría local (sin inferencia)',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const r=await client().preCodeDraft(stage.stage_id,{mode:'LOCAL_MODEL',content:'',e_action:'configure',e_policy:{sources:Object.fromEntries(Object.entries(fields).map(([id,input])=>[id,input.value]))}});if(!r.ok)throw new Error(r.message);await load('Fuentes registradas. Selecciona el modelo local cuando esté disponible.');}catch(error){await renderGovernedError(feedback,error);}});
          confirm.disabled=!(localSources?.allowed_actions??[]).includes('configure');modelPanel.append(confirm);
        }
      }
      const textLabel=document.createElement('label'); textLabel.htmlFor=`pre-code-${stage.stage_id}`; textLabel.textContent='Propuesta del artefacto';
      const textarea=document.createElement('textarea'); textarea.dataset.preCodeAuthoringContent='true'; textarea.id=`pre-code-${stage.stage_id}`; textarea.rows=20; textarea.spellcheck=false; textarea.value=stage.draft_content??'';
      // Correlate the editor with the server-authoritative candidate receipt.
      // Never call a near-identical generation a successful semantic refinement.
      const binding=(stage as PreCodeWizardStage & {candidate_content_binding?: {
        status?:string;reason?:string;visible_sha256?:string;candidate_sha256?:string;
        candidate_path?:string;owner_edited?:boolean;model?:string
      }}).candidate_content_binding;
      const active=document.createElement('div'); active.dataset.preCodeActiveCandidate='true';
      active.setAttribute('role','status'); active.setAttribute('aria-live','polite');
      const localDraft=String(stage.mode)==='LOCAL_MODEL'&&stage.status!=='MISSING';
      const correlationOK=!localDraft || binding?.status==='PASS';
      const short=(v?:string)=>v?`${v.slice(0,12)}…`: 'no disponible';
      active.className=correlationOK?'notice notice--info':'notice notice--block';
      if(localDraft){
        active.textContent=correlationOK
          ? `Candidato activo verificado · ${binding?.candidate_path??'sin ruta'} · modelo ${binding?.model??'desconocido'} · SHA Markdown ${short(binding?.visible_sha256)} · origen ${short(binding?.candidate_sha256)}${binding?.owner_edited?' · edición Owner':''}`
          : `BLOCK: Markdown/editor y procedencia no concuerdan (${binding?.reason??'sin recibo'}). No validar, aprobar ni generar otra alternativa hasta reconciliar el estado.`;
        form.append(active);
      }
      const nearDuplicate=Boolean((stage.derivation as {near_duplicate_predecessor?:boolean}|null)?.near_duplicate_predecessor);
      if(nearDuplicate){
        const warning=document.createElement('p');warning.className='notice notice--warning';
        warning.dataset.preCodeNearDuplicate='true';
        warning.textContent='La nueva alternativa es casi idéntica a la anterior: se conservó su trazabilidad, pero no demuestra una mejora semántica. Considera revisar/editar el Markdown en lugar de repetir la inferencia.';
        form.append(warning);
      }
      textarea.placeholder=mode.value==='DEVPL_MOCK'?(stage.status==='MISSING'?'Pulsa “Generar propuesta con DevPilot”. DevPilot mostrará primero el DRAFT completo.':'Revisa y edita directamente la propuesta completa si lo necesitas.'):'Escribe o pega aquí el contenido del artefacto. No incluyas secretos.';
      const fileLabel=document.createElement('label'); fileLabel.textContent='Archivo local para IMPORT';
      const file=document.createElement('input'); file.dataset.preCodeAuthoringFile='true'; file.type='file'; file.accept='.md,text/markdown,text/plain'; file.hidden=mode.value!=='IMPORT'; fileLabel.hidden=file.hidden;
      let draftBusy=false;
      const nearButtonStatus=document.createElement('span'); nearButtonStatus.dataset.preCodeDraftProgress='true';
      nearButtonStatus.setAttribute('role','status'); nearButtonStatus.setAttribute('aria-live','polite');
      nearButtonStatus.style.marginLeft='0.75rem'; nearButtonStatus.style.fontWeight='600';
      const segmentProgress=(preCode as PreCodeWizardProjection & {segmented_progress?:{
        completed:number;total:number;model:string;status:string
      }}).segmented_progress;
      // COR208: Each HTTP request is one bounded inference on the server, but a
      // single Owner gesture drives the sequence. Persisted checkpoints stay
      // authoritative and survive reload; never maintain hidden local receipts.
      const segmentMeter=document.createElement('progress');
      segmentMeter.dataset.preCodeSegmentMeter='true';
      segmentMeter.max=segmentProgress?.total || 1;
      segmentMeter.value=segmentProgress?.completed || 0;
      segmentMeter.style.width='min(100%, 19rem)';
      segmentMeter.style.verticalAlign='middle';
      const segmentMeterBox=document.createElement('div');
      segmentMeterBox.dataset.preCodeSegmentMeterBox='true';
      segmentMeterBox.style.margin='0.65rem 0';
      segmentMeterBox.hidden=!['requirements','architecture'].includes(stage.stage_id)||!segmentProgress||['LEGACY_REQUIRES_RECONCILIATION','LEGACY_COMPLETE_REVIEW'].includes(segmentProgress.status||'');
      segmentMeterBox.append(segmentMeter);
      if(stage.stage_id==='requirements' && segmentProgress?.status==='IN_PROGRESS'){
        nearButtonStatus.textContent=`Requirements: ${segmentProgress.completed}/${segmentProgress.total} unidades conservadas. Una acción continúa la secuencia.`;
      }else if(stage.stage_id==='requirements' && segmentProgress?.status==='COMPLETE'){
        nearButtonStatus.textContent=`Requirements: ${segmentProgress.completed}/${segmentProgress.total} unidades completas; revisar DRAFT ensamblado.`;
      }else if(stage.stage_id==='architecture' && segmentProgress?.status==='IN_PROGRESS'){
        nearButtonStatus.textContent=`Architecture: ${segmentProgress.completed}/${segmentProgress.total} unidades conservadas; continúa sólo las pendientes.`;
      }else if(stage.stage_id==='architecture' && segmentProgress?.status==='COMPLETE'){
        nearButtonStatus.textContent=`Architecture: ${segmentProgress.completed}/${segmentProgress.total} unidades completas; revisa el DRAFT ensamblado.`;
      }else if(stage.stage_id==='architecture' && segmentProgress?.status==='BLOCK'){
        nearButtonStatus.textContent=`Architecture: ${segmentProgress.completed}/${segmentProgress.total} unidades previas; generación bloqueada. Sólo una alternativa sucesora explícita puede conservar las completadas.`;
      }
      const setSegmentMeter=(completed:number,total:number,artifact='Requirements'):void=>{
        segmentMeterBox.hidden=false;segmentMeter.max=total;segmentMeter.value=completed;
        nearButtonStatus.textContent=`${artifact}: ${completed}/${total} unidades conservadas. Continuando automáticamente…`;
      };
      async function runRequirementsSequence(model:string):Promise<void>{
        // No autonomous retries; at most 12 Scope capabilities and one global
        // unit. A failed or uncertain response stops immediately, preserving
        // server-side checkpoints. On refresh, the Owner explicitly resumes.
        const limit=13;
        let previous=segmentProgress?.status==='IN_PROGRESS'?segmentProgress.completed:0;
        // A completed old 6-unit profile is not the active COR209 plan.
        // Do not announce an old denominator while a new profile is loading.
        let activeTotal=segmentProgress?.status==='IN_PROGRESS'?segmentProgress.total:undefined;
        if(segmentProgress?.status==='IN_PROGRESS' && segmentProgress.model!==model){
          throw new Error(`BLOCK: existe una secuencia parcial con ${segmentProgress.model}. Selecciona ese modelo antes de reanudar; no crees otro plan accidental.`);
        }
        for(let i=0;i<limit;i++){
          nearButtonStatus.textContent=`⏳ Generando Requirements: unidad ${previous+1} de ${activeTotal ?? 'total por confirmar'}…`;
          const result=await client().preCodeDraft(stage.stage_id,{mode:'LOCAL_MODEL',content:'',semantic_model:null,model});
          if(!result.ok)throw new Error(formatFindings(result));
          const seg=(result.data as {segmented_progress?:{
            completed:number;total:number;model?:string;status?:string
          }}|undefined)?.segmented_progress;
          if(!seg){
            await load('Requirements ensamblado como un único DRAFT Markdown; revisa íntegramente el contenido antes de validar.');
            return;
          }
          if(!Number.isInteger(seg.completed)||!Number.isInteger(seg.total)||seg.total<1||seg.total>limit||
              seg.completed<=previous||seg.completed>=seg.total||seg.model!==model||seg.status!=='IN_PROGRESS'){
            throw new Error('BLOCK: progreso segmentado inconsistente. Verifica el estado persistido antes de reanudar.');
          }
          previous=seg.completed;
          activeTotal=seg.total;
          setSegmentMeter(seg.completed,seg.total);
        }
        throw new Error('BLOCK: se alcanzó el límite finito de unidades; conserva checkpoints y revisa el plan.');
      }
      async function runArchitectureSequence(model:string, regenerate=false):Promise<void>{
        // Ten short, receipt-backed units; output tokens and inference timeout
        // are bounded on the server. No retry on network or HTTP uncertainty.
        const limit=10;
        const resumable=['IN_PROGRESS','BLOCK'].includes(segmentProgress?.status||'');
        let previous=resumable?segmentProgress!.completed:0;
        if(resumable && segmentProgress?.model!==model){
          throw new Error(`BLOCK: Architecture conserva unidades anteriores con ${segmentProgress.model}; selecciona el mismo modelo.`);
        }
        for(let i=0;i<limit;i++){
          nearButtonStatus.textContent=`⏳ Architecture: generando unidad ${previous+1} de ${limit}; no cierres ni recargues.`;
          const result=await client().preCodeDraft(stage.stage_id,{mode:'LOCAL_MODEL',content:'',semantic_model:null,model,regenerate});
          if(!result.ok)throw new Error(formatFindings(result));
          const seg=(result.data as {segmented_progress?:{
            completed:number;total:number;model?:string;status?:string
          }}|undefined)?.segmented_progress;
          if(!seg){
            await load('Architecture ensamblado en un DRAFT Markdown; revisa cada decisión, ausencia de secciones y trazabilidad antes del diff.');
            return;
          }
          if(!Number.isInteger(seg.completed)||seg.total!==limit||seg.completed<=previous||
              seg.completed>=limit||seg.model!==model||seg.status!=='IN_PROGRESS'){
            throw new Error('BLOCK: progreso Architecture inconsistente; conservar recibos y detener inferencia.');
          }
          previous=seg.completed;
          setSegmentMeter(previous,limit,'Architecture');
        }
        throw new Error('BLOCK: se agotó el límite de Architecture sin recibir un DRAFT; conservar evidencia.');
      }
      function setDraftBusy(value:boolean,inference=false):void{
        draftBusy=value; save.disabled=!correlationOK || value || Boolean(inbox) || (mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'&&(!modelInput.value||!localGenerationEnabled||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5&&localSources?.status!=='READY_LOCAL')));
        alternative.disabled=value || !modelInput.value;
        // A server-side review must never race with an unfinished inference or save.
        review.disabled=value || !correlationOK || stage.status==='MISSING' || Boolean(inbox);
        mode.disabled=value; modelInput.disabled=value; textarea.readOnly=value;
        save.setAttribute('aria-busy',String(value)); alternative.setAttribute('aria-busy',String(value));
        nearButtonStatus.textContent=value?(inference?'⏳ Generando documento con el modelo local. No vuelvas a pulsar; puede tardar varios minutos.':'⏳ Guardando revisión del DRAFT…'):'';
        if(value){save.textContent=inference?'Generando…':'Guardando…';alternative.textContent='Generando…';}
        else{updateSaveLabel();alternative.textContent='Crear alternativa mejorada con modelo local';}
      }
      const save=button(mode.value==='DEVPL_MOCK'?(stage.status==='MISSING'?'Generar propuesta con DevPilot':'Guardar revisión del Owner'):mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'?'Generar DRAFT con modelo local':'Guardar DRAFT',async()=>{
        if(draftBusy)return;
        setDraftBusy(true,mode.value==='LOCAL_MODEL'&&stage.status==='MISSING');
        setFeedback(feedback,'loading',mode.value==='DEVPL_MOCK'?(stage.status==='MISSING'?'Generando propuesta completa desde el contexto gobernado; sin red ni API externa…':'Guardando revisión del Owner sin escribir source…'):'Guardando DRAFT sin escribir source…');
        if(!await ensureLiveHumanSession(feedback)){setDraftBusy(false);return;}
        try{
          const devpilot=mode.value==='DEVPL_MOCK';
          if(mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'&&(!modelInput.value||!localGenerationEnabled||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5&&localSources?.status!=='READY_LOCAL'))){setFeedback(feedback,'block','Confirma las fuentes requeridas y selecciona un modelo Ollama disponible antes de generar.');return;}
          if(mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'&&stage.stage_id==='architecture'){
            await runArchitectureSequence(modelInput.value.trim());return;
          }
          const r=await client().preCodeDraft(stage.stage_id,{mode:mode.value as 'MANUAL'|'IMPORT'|'DEVPL_MOCK'|'LOCAL_MODEL',content:devpilot?(stage.status==='MISSING'?'':textarea.value):mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'?'':textarea.value,semantic_model:null,model:mode.value==='LOCAL_MODEL'?modelInput.value.trim():''});
          if(!r.ok) throw new Error(formatFindings(r));
          const seg=(r.data as {segmented_progress?:{completed:number;total:number}}|undefined)?.segmented_progress;
          if(seg){await load(`PASS: Requirements ${seg.completed}/${seg.total} unidades validadas. No se ha publicado DRAFT ni escrito source. Pulsa una vez para continuar.`);return;}
          await load(mode.value==='LOCAL_MODEL'?(stage.status==='MISSING'?'Propuesta Ollama registrada como DRAFT. Revisa contenido, calidad y procedencia antes del diff.':'Revisión humana de propuesta local guardada; plan previo invalidado.') : devpilot?(stage.status==='MISSING'?'Propuesta completa generada como DRAFT. Revísala; source todavía no fue mutado.':'Revisión del Owner guardada como DRAFT gobernado. Cualquier plan anterior quedó invalidado.'):'DRAFT persistido server-side; source todavía no fue mutado.');
        }catch(e){await renderGovernedError(feedback,e);}
        finally{setDraftBusy(false);}
      });
      const alternative=button('Crear alternativa mejorada con modelo local',async()=>{
        if(draftBusy)return;
        if((!modelInput.value||!localGenerationEnabled||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5&&localSources?.status!=='READY_LOCAL'))){setFeedback(feedback,'block','Selecciona un modelo instalado.');return;}
        if(textarea.value!==String(stage.draft_content??'')){
          setFeedback(feedback,'block','Hay cambios sin guardar en el Markdown. Guarda la revisión humana antes de generar una alternativa.');return;
        }
        if(!window.confirm(stage.stage_id==='requirements'?'Se conservará el DRAFT anterior. DevPilot generará automáticamente las unidades pendientes, con un máximo finito de 13 solicitudes y sin reintentos ante BLOCK. Mantén abierta esta pestaña. ¿Iniciar o reanudar?':stage.stage_id==='architecture'?'Se conservarán el DRAFT C04 y sus 10 recibos. Si existe un plan C06 BLOCK, se verificarán sus unidades completas y se copiarán sin repetir Ollama; la unidad fallida sólo se solicitará en un plan sucesor explícito. No se aprobará ni escribirá FROZEN. Puede tardar varios minutos. ¿Continuar?':'Se conservará el candidato Markdown original. Se solicitará una alternativa con el modelo seleccionado, sin aprobar ni escribir el documento FROZEN. ¿Continuar?'))return;
        setDraftBusy(true,true);
        setFeedback(feedback,'loading',stage.stage_id==='requirements'?'Generación segmentada automática en curso. Checkpoints persistentes; no cerrar ni recargar la página.':'Ollama genera una alternativa Markdown. La versión anterior permanece inmutable…');
        try{
          if(!await ensureLiveHumanSession(feedback))return;
          if(stage.stage_id==='requirements'){
            await runRequirementsSequence(modelInput.value.trim());
          }else if(stage.stage_id==='architecture'){
            await runArchitectureSequence(modelInput.value.trim(),true);
          }else{
            const result=await client().preCodeDraft(stage.stage_id,{mode:'LOCAL_MODEL',content:'',semantic_model:null,model:modelInput.value.trim()});
            if(!result.ok)throw new Error(formatFindings(result));
            await load('Alternativa nueva conservada como DRAFT Markdown. Revisa las diferencias antes de aprobar; el original sigue inmutable.');
          }
        }catch(error){
          nearButtonStatus.textContent='BLOCK: secuencia detenida. Checkpoints anteriores conservados; no se hicieron reintentos.';
          await renderGovernedError(feedback,error);
        }
        finally{setDraftBusy(false);}
      });
      alternative.hidden=!(mode.value==='LOCAL_MODEL'&&stage.status==='DRAFT'&&(['product-vision','scope','requirements','architecture'].includes(stage.stage_id)||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5)));
      if(!correlationOK){alternative.disabled=true;save.disabled=true;}
      setModelOptions([]);
      const updateSaveLabel=()=>{alternative.hidden=!(mode.value==='LOCAL_MODEL'&&stage.status==='DRAFT'&&(['product-vision','scope','requirements','architecture'].includes(stage.stage_id)||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5)));modelPanel.hidden=mode.value!=='LOCAL_MODEL';file.hidden=mode.value!=='IMPORT';fileLabel.hidden=file.hidden;textarea.placeholder=mode.value==='DEVPL_MOCK'?(stage.status==='MISSING'?'Pulsa “Generar propuesta con DevPilot”. DevPilot mostrará primero el DRAFT completo.':'Revisa y edita directamente la propuesta completa si lo necesitas.'):'Escribe o pega aquí el contenido del artefacto. No incluyas secretos.';save.textContent=mode.value==='DEVPL_MOCK'?(stage.status==='MISSING'?'Generar propuesta con DevPilot':'Guardar revisión del Owner'):mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'?'Generar DRAFT con modelo local':'Guardar DRAFT';save.disabled=!correlationOK || (mode.value==='LOCAL_MODEL'&&stage.status==='MISSING'&&(!modelInput.value||!localGenerationEnabled||(preCode.catalog_kind==='SUCCESSOR'&&stage.order<=5&&localSources?.status!=='READY_LOCAL')));if(!correlationOK)alternative.disabled=true;};
      mode.addEventListener('change',()=>{updateSaveLabel();});
      file.addEventListener('change',async()=>{ const selected=file.files?.[0]; if(selected) textarea.value=await selected.text(); });
      const review=button('Validar y preparar diff',async()=>{
        if(draftBusy){setFeedback(feedback,'block','Espera a que termine la generación o el guardado antes de validar.');return;}
        if(!correlationOK){setFeedback(feedback,'block','El editor no coincide con el recibo de candidato. No se solicitó revisión.');return;}
        setFeedback(feedback,'loading','Ejecutando validadores y plan inmutable…');
        if(!await ensureLiveHumanSession(feedback)) return; try{ const r=await client().preCodeReview(stage.stage_id,{workspace_id:preCode.workspace_id,content_sha256:stage.content_sha256,revision:stage.candidate_revision}); if(!r.ok){ setFeedback(feedback,'block',formatFindings(r)); return; } await load('Validación PASS; plan/diff inmutable listo para approval.'); }catch(e){await renderGovernedError(feedback,e);}
      });
      review.disabled=!correlationOK || stage.status==='MISSING' || Boolean(inbox);
      if(inbox) review.title='Resuelve y guarda las decisiones pendientes antes de validar el DRAFT.';
      form.append(modeLabel,mode,modelPanel,fileLabel,file,textLabel,textarea);
      if(inbox){
        form.append(inbox.element);
        form.append(button('Guardar decisiones y regenerar propuesta',async()=>{
          setFeedback(feedback,'loading','Guardando únicamente las decisiones pendientes y regenerando la propuesta afectada…');
          if(!await ensureLiveHumanSession(feedback)) return;
          try{const r=await client().preCodeDraft(stage.stage_id,{mode:'DEVPL_MOCK',content:'',semantic_model:inbox.read()});if(!r.ok) throw new Error(formatFindings(r));await load('Decisiones guardadas. DevPilot regeneró el DRAFT; revisa el documento completo antes de validar.');}catch(e){await renderGovernedError(feedback,e);}
        }));
      }
      if(inbox){ save.disabled=true; save.title='Primero guarda las decisiones pendientes y revisa el DRAFT regenerado.'; }
      const regenerate=button('Regenerar propuesta desde decisiones guardadas',async()=>{
        if(!await ensureLiveHumanSession(feedback))return;
        const accepted=window.confirm('DevPilot reemplazará el DRAFT actual por una nueva propuesta determinística usando las decisiones semánticas ya guardadas. El source del proyecto no cambia hasta approval/apply. ¿Continuar?');
        if(!accepted){setFeedback(feedback,'info','Regeneración cancelada; el DRAFT actual se conserva.');return;}
        setFeedback(feedback,'loading','Regenerando DRAFT desde el Semantic Model y decisiones gobernadas…');
        try{const r=await client().preCodeDraft(stage.stage_id,{mode:'DEVPL_MOCK',content:'',semantic_model:null});if(!r.ok)throw new Error(formatFindings(r));await load('DRAFT regenerado desde las decisiones guardadas. Revísalo antes de validar.');}catch(e){await renderGovernedError(feedback,e);}
      });
      const c01SemanticStage=stage.order<=3;
      regenerate.hidden=!(c01SemanticStage && stage.status==='DRAFT' && mode.value==='DEVPL_MOCK' && !inbox);
      mode.addEventListener('change',()=>{regenerate.hidden=!(c01SemanticStage && stage.status==='DRAFT' && mode.value==='DEVPL_MOCK' && !inbox);});
      form.append(save,alternative,nearButtonStatus,segmentMeterBox,regenerate,review);
      const external=preCode.current_stage_id===stage.stage_id&&preCode.authoring_e&&activeOrigin!=='IE_E'?externalCandidate(preCode):null;
      if(external)form.append(external);
      const updateMode=()=>{const isExternal=mode.value==='IE_E'&&activeOrigin!=='IE_E';
        if(external)external.hidden=!isExternal;
        for(const node of [textLabel,textarea,save])node.hidden=isExternal;
        review.hidden=isExternal&&stage.status==='MISSING';
        if(isExternal){modelPanel.hidden=true;file.hidden=true;fileLabel.hidden=true;alternative.hidden=true;regenerate.hidden=true;segmentMeterBox.hidden=true;}
      };
      mode.addEventListener('change',updateMode);updateMode();if(activeOrigin==='IE_E'||activeOrigin==='IE_D'){save.hidden=true;textarea.readOnly=true;}section.append(form);if(mode.value==='LOCAL_MODEL')void loadInstalledModels();cleanFields=Array.from(form.querySelectorAll<HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement>('input,textarea,select')).filter(n=>n!==mode).map(n=>[n,n instanceof HTMLInputElement&&n.type==='checkbox'?n.checked:n.value]);editorDirty=isDirty;
      if(preCode.semantic_model&&activeOrigin==='DEVPL_MOCK')section.append(semanticAdvancedDetails(preCode.semantic_model));
      if(stage.derivation){
        const d=stage.derivation as typeof stage.derivation & {owner_revision?: {candidate_path?:string};candidate_path?:string;quality_receipt?: {disposition?:string;checks?:Array<{rule_id:string;status:string;message:string}>}}; const provenance=document.createElement('div'); provenance.className='notice notice--info'; provenance.dataset.preCodeDerivation='true';
        const rag=Boolean(d.rag_execution_used);
        const imported=d as typeof d & {schema?:string;candidate_sha256?:string;draft_sha256?:string;quality_scope?:string;binding?:string};
        provenance.textContent=imported.schema==='IE-E-TRANSFER/1'
          ? `Candidato E transferido · RAW SHA-256 ${imported.candidate_sha256} · DRAFT SHA-256 ${imported.draft_sha256} · alcance ${imported.quality_scope} · recibo ${imported.binding}. La transferencia agrega metadatos administrativos y no ejecuta inferencias. Los costos del candidato permanecen en el resultado E y su ledger; revisión humana obligatoria.`
          : `Candidato Markdown · archivo ${d.owner_revision?.candidate_path??d.candidate_path??"DRAFT"} · provider ${d.provider??'devpilot-local'} · modelo ${d.model??'deterministic-semantic-model-template-v3'} · RAG local ${rag?'sí':'no'}${d.rag_grounding_status?` (${d.rag_grounding_status})`:''} · LLM ejecutado ${d.model_execution_used?'sí':'no'} · agente ejecutado ${d.agent_execution_used?'sí':'no'} · red ${d.network_used?'sí':'no'} · API externa ${d.external_api_used?'sí':'no'} · costo USD ${String(d.cost_usd??0)} · edición Owner ${d.owner_edited?'sí':'no'} · revisión humana obligatoria.`;
        section.append(provenance);
        if(stage.stage_id==='architecture' && d.quality_receipt){
          const quality=d.quality_receipt as {disposition?:string;checks?:Array<{rule_id:string;status:string;message:string}>};
          const box=document.createElement('section');box.className='notice notice--warning';box.dataset.architectureProfileReview='true';
          const heading=document.createElement('strong');heading.textContent=`Perfil Architecture v1.0.0 · ${quality.disposition??'REVIEW_REQUIRED'}`;
          const summary=document.createElement('p');summary.textContent='Estructura y procedencia no certifican calidad profesional. Revisa drivers, alternativas, trazabilidad, riesgos y decisiones materiales antes del approval.';
          box.append(heading,summary);
          const checks=(quality.checks??[]).filter(item=>item.status!=='PASS');
          if(checks.length){const ul=document.createElement('ul');for(const item of checks){const li=document.createElement('li');li.textContent=`${item.status} · ${item.rule_id}: ${item.message}`;ul.append(li);}box.append(ul);}
          section.append(box);
        }
        if(stage.stage_id==='architecture' && Array.isArray(d.decision_summary) && d.decision_summary.length){
          const decisions=document.createElement('section'); decisions.className='pre-code-architecture-decisions'; decisions.dataset.architectureDecisionSummary='true';
          const dh=document.createElement('h4'); dh.textContent='Decisiones incluidas en Architecture';
          const dc=document.createElement('p'); dc.textContent='Estas decisiones forman parte del DRAFT. Aprobar el plan/diff de Architecture aprueba también estas decisiones; puedes editar o rechazar el DRAFT antes del approval.';
          const ul=document.createElement('ul');
          for(const item of d.decision_summary){const li=document.createElement('li');li.textContent=`${item.adr_id} · ${item.title}: ${item.decision}${item.selection_basis?` · base ${item.selection_basis}`:''}`;ul.append(li);}
          decisions.append(dh,dc,ul); section.append(decisions);
        }
      }
      if(stage.findings?.length){ const findings=document.createElement('ul'); findings.className='pre-code-findings'; for(const row of stage.findings){const li=document.createElement('li'); li.textContent=`${String(row['id']??'finding')}: ${String(row['message']??'')}`; findings.append(li);} section.append(findings); }
    }

    if(stage.status==='APPROVAL_REQUIRED'){
      const plan=document.createElement('div'); plan.className='pre-code-plan'; plan.dataset.planId=stage.plan_id??''; plan.dataset.planHash=stage.plan_hash??'';
      const text=document.createElement('p'); text.textContent=`Plan ${stage.plan_id ?? 'n/a'} listo. Approval requerido antes de apply.`; plan.append(text);
      const comparison=document.createElement('p'); comparison.className='notice notice--info'; const isNew=!stage.base_sha256 || /^0{64}$/.test(stage.base_sha256); comparison.textContent=isNew?'Comparando: baseline vacío → DRAFT propuesto. Archivo nuevo; todo el diff representa contenido a crear.':'Comparando: source actual → DRAFT propuesto. El approval autoriza exactamente este preimage y esta propuesta.'; plan.append(comparison);
      const meta=document.createElement('dl'); meta.className='pre-code-plan__meta';
      for(const [label,value] of [['Plan hash',stage.plan_hash??'n/a'],['Base SHA-256',stage.base_sha256??'n/a'],['Proposed SHA-256',stage.content_sha256??'n/a'],['Diff SHA-256',stage.diff?.sha256??'n/a'],['Cambio',`${stage.diff?.additions??0} adiciones · ${stage.diff?.deletions??0} eliminaciones · ${stage.diff?.hunks??0} hunks`]]){
        const dt=document.createElement('dt'); dt.textContent=label; const dd=document.createElement('dd'); dd.textContent=String(value); meta.append(dt,dd);
      }
      plan.append(meta);
      if(stage.diff?.content){ const diff=document.createElement('pre'); diff.className='pre-code-plan__diff'; diff.dataset.diffSha256=stage.diff.sha256; diff.textContent=stage.diff.content; plan.append(diff); const warning=document.createElement('p'); warning.className='muted'; warning.textContent='Si cambia el DRAFT o una decisión semántica, este plan/diff deja de representar el cambio aprobado y debe generarse de nuevo.'; plan.append(warning); }
      if(!canonicalSurface && (stage.mode==='DEVPL_MOCK'||(stage.mode as string)==='LOCAL_MODEL') && stage.draft_content){
        const edit=document.createElement('details'); edit.className='pre-code-plan-edit';
        const es=document.createElement('summary'); es.textContent='Editar propuesta antes de aprobar';
        const ep=document.createElement('p'); ep.className='muted'; ep.textContent='Guardar una edición invalida este plan/diff y obliga a validar de nuevo.';
        const et=document.createElement('textarea'); et.rows=18; et.value=stage.draft_content; et.setAttribute('aria-label','Editar DRAFT antes de approval');
        edit.append(es,ep,et,button('Guardar edición e invalidar plan',async()=>{if(!await ensureLiveHumanSession(feedback))return;try{const r=await client().preCodeDraft(stage.stage_id,{mode:stage.mode as 'DEVPL_MOCK'|'LOCAL_MODEL',content:et.value,semantic_model:null});if(!r.ok)throw new Error(formatFindings(r));await load('Edición guardada. El plan anterior fue invalidado; vuelve a validar y revisar el nuevo diff.');}catch(e){await renderGovernedError(feedback,e);}}));
        plan.append(edit);
      }
      if(!stage.approval_id){
        const renewalNote=document.createElement('p');renewalNote.className='notice notice--info';
        renewalNote.textContent='El plan vence a los 30 minutos desde su creación (o al reiniciar la API). Si transcurrió tiempo o viste UOC004_PLAN_EXPIRED_BLOCK/PLAN_NOT_FOUND_BLOCK, renueva aquí. Se preservan el DRAFT Owner, Technology, ADR y T1/T2; no se escribe source.';plan.append(renewalNote);
        const renew=button('Renovar plan/diff sin editar contenido',async()=>{
          setFeedback(feedback,'loading','Revalidando el mismo DRAFT Owner y preparando un plan de 30 minutos…');
          if(!await ensureLiveHumanSession(feedback))return;
          try{const r=await client().preCodeReview(stage.stage_id,{workspace_id:preCode.workspace_id,content_sha256:stage.content_sha256,revision:stage.candidate_revision});if(!r.ok)throw new Error(formatFindings(r));await load('Plan revalidado sin editar contenido. Comprueba diff/hash y solicita approval dentro de 30 minutos.');}
          catch(e){await renderGovernedError(feedback,e);}
        });renew.dataset.preCodeRenewPlan='true';plan.append(renew);
        plan.append(button('Solicitar approval',async()=>{ if(!await ensureLiveHumanSession(feedback)) return; try{const r=await client().preCodeApprovalRequest(stage.stage_id); if(!r.ok) throw new Error(formatFindings(r)); const approvalId=String(((r.data as Record<string,unknown>)?.['pre_code'] as Record<string,unknown>|undefined)?.['approval_id']??''); if(!approvalId) throw new Error('La API no devolvió Approval ID.'); armApprovalCenterArtifactReviewHandoff(session,approvalId); await load(`Approval solicitado: ${approvalId}. Abre Approval Center dirigido y decide con un rol autorizado.`);}catch(e){await renderGovernedError(feedback,e);} }));
      } else {
        const approvalId=String(stage.approval_id); armApprovalCenterArtifactReviewHandoff(session,approvalId);
        const a=document.createElement('p'); a.textContent=`Approval: ${approvalId}`; plan.append(a);
        const open=document.createElement('button'); open.type='button'; open.className='button-link'; open.textContent='Abrir Approval Center dirigido ↗'; open.addEventListener('click',()=>{armApprovalCenterArtifactReviewHandoff(session,approvalId); globalThis.open(`/approvals?handoff=artifact-review&approval_id=${encodeURIComponent(approvalId)}`,'_blank','noopener,noreferrer');}); plan.append(open);
        plan.append(button('Verificar approval y aplicar',async()=>{ if(!await ensureLiveHumanSession(feedback)) return; try{const shown=await client().showApproval(approvalId); const status=String((shown.data as Record<string,unknown>)?.['approval'] && ((shown.data as Record<string,unknown>)['approval'] as Record<string,unknown>)['status'] || ''); if(status!=='approved'){setFeedback(feedback,'block',`Approval todavía está ${status||'pending'}. No se aplica source.`);return;} const r=await client().preCodeApply(stage.stage_id); if(!r.ok) throw new Error(formatFindings(r)); await load('Apply aprobado completado. Freeze es el siguiente gate.');}catch(e){await renderGovernedError(feedback,e);} }));
      }
      section.append(plan);
      if(preCode.semantic_model&&activeOrigin==='DEVPL_MOCK')section.append(semanticAdvancedDetails(preCode.semantic_model));
    }
    if(stage.status==='APPLIED'){
      const reviewId=String(stage.review_id??''), executionId=String(stage.execution_id??'');
      const freeze=button('Freeze y avanzar',async()=>{ if(!await ensureLiveHumanSession(feedback)) return; try{const r=await client().preCodeFreeze(stage.stage_id,{review_id:reviewId,execution_id:executionId}); if(!r.ok) throw new Error(formatFindings(r)); await load(`${stage.label} FROZEN; siguiente etapa habilitada.`);}catch(e){await renderGovernedError(feedback,e);} });
      freeze.disabled=!reviewId||!executionId; section.append(freeze);
    }
    return section;
  }

  return host;
}
function stageStepper(stages: PreCodeWizardStage[], currentId: string|null|undefined): HTMLElement {
  const nav=document.createElement('ol'); nav.className='pre-code-stepper'; nav.setAttribute('aria-label','Etapas obligatorias de pre-code');
  const current=stages.find((row)=>row.stage_id===currentId);
  for(const stage of stages){
    const li=document.createElement('li'); li.dataset.status=stage.status; li.dataset.current=stage.stage_id===currentId?'true':'false';
    li.dataset.operative=String(stage.operative!==false);
    if(stage.stage_id===currentId)li.setAttribute('aria-current','step');
    const state=stage.operative===false?'Prevista · bloqueada':stage.status==='FROZEN'?'Completada · FROZEN':stage.stage_id===currentId?`Actual · ${stage.status}`:current && stage.order>current.order?`Pendiente · ${stage.status}`:stage.status;
    const label=document.createElement('span'); label.textContent=`${stage.order}. ${stage.label} · ${state}`; li.append(label);
    nav.append(li);
  }
  return nav;
}
function button(label:string,handler:()=>Promise<void>|void):HTMLButtonElement{const b=document.createElement('button');b.type='button';b.textContent=label;
 const progress:Record<string,string>={'Revisar y generar':'Generación y evaluación profesional','Registrar revisión del candidato (sin aprobar)':'Registrando revisión','Crear DRAFT gobernado: RAW intacto + metadatos (sin aprobar)':'Creando DRAFT gobernado','Validar y preparar diff':'Validando y preparando diff','Solicitar approval':'Registrando solicitud de approval','Verificar approval y aplicar':'Verificando approval y aplicando','Freeze y avanzar':'Congelando y verificando siguiente etapa','Revisar autorización de ciclo':'Revisando autorización exacta','Registrar autorización revisada':'Registrando autoridad','Renovar plan/diff sin editar contenido':'Renovando plan/diff','Continuar etapas pendientes (sin regenerar AUTHOR)':'Recuperando ciclo','Reconstruir resultado desde recibos (sin inferencias)':'Recuperando recibos','Reevaluar una vez el mismo RAW con evidencia v2':'Reevaluando RAW',"Autorizar refinamiento sobre el candidato existente":"Refinamiento y reevaluación en curso","Preparar plan/diff de documentos de Architecture":"Preparando plan y diff de propuestas ADR","Solicitar approval para materializar ADRs":"Registrando solicitud de approval de propuestas ADR","Verificar approval y materializar ADRs":"Verificando approval y materializando propuestas ADR","Recuperar dictamen desde recibo (sin inferencias)":"Recuperando dictamen desde recibo","Revisar lote de sucesores afectados":"Revisando sucesores afectados","Confirmar lote y preparar siguiente sucesor":"Preparando siguiente sucesor","Consultar estado persistido":"Consultando estado persistido","Exportar resultado JSON":"Consultando expediente para exportar","Evaluar MIASI y recalcular readiness":"Evaluando aplicabilidad MIASI","Abandonar borrador y elegir otro modo":"Registrando abandono del borrador","Confirmar fuentes para D":"Confirmando fuentes para diagnóstico","Generar diagnóstico D":"Generando diagnóstico sin API","Crear DRAFT diagnóstico para revisión":"Creando DRAFT diagnóstico","Consultar modelos instalados":"Consultando modelos instalados","Confirmar fuentes para autoría local (sin inferencia)":"Confirmando fuentes locales","Guardar decisiones y regenerar propuesta":"Guardando decisiones y preparando propuesta","Regenerar propuesta desde decisiones guardadas":"Preparando propuesta sucesora","Guardar edición e invalidar plan":"Guardando edición e invalidando plan"};
 b.addEventListener('click',()=>void(progress[label]?withAuthoringActivity(b,progress[label],handler):handler()));return b;}
function statusBox(kind:string,text:string):HTMLElement{const div=document.createElement('div');div.className=`notice notice--${kind}`;div.dataset.status=kind.toUpperCase();div.textContent=text;return div;}
function setFeedback(host:HTMLElement,kind:string,text:string):void{host.replaceChildren(statusBox(kind,text));}
function errorText(error:unknown):string{return error instanceof Error?error.message:'Error local no clasificado.';}
function formatFindings(response:DevPilotApplicationResponse<unknown>):string{const rows=(response.findings??[]).map((x)=>`${x.id}: ${x.message}`);return rows.length?rows.join(' · '):response.message;}
