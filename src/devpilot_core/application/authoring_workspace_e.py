"""Owner-bound, persisted profile-driven configuration for the normal runtime.
Uses the existing authority reader, context builder, E engine and budget ledger.
No pilot-specific env flag, workspace name, or automatic external invocation.
"""
from dataclasses import replace
from pathlib import Path
import os, time, re
from devpilot_core.policy.authoring_budget import require,sha,digest,canonical
from devpilot_core.validation.authoring_identity import ArtifactKey,AuthoringIntent,SourceRequest,AuthoringAuthorityReader,strict_json,_physical_d_path
from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
from devpilot_core.rag.authoring_context import ProfileBinding,TaskBrief,Facet,EvidenceLink,ContextBudgetPlan
from devpilot_core.rag.context_pack_v2 import ContextPackV2Builder
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from devpilot_core.modeling.authoring_e import EAuthorization,MODELS,WORKSPACE_PRICE_REF as PRICE_REF,NATIVE_PRICE_REF
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.policy import SecretGuard,PromptInjectionGuard,ToolInjectionGuard,PathGuard
from devpilot_core.workspace.project_entry_contracts import stable_sha256
from devpilot_core.workspace.manager import parse_project_yaml_metadata
from . import authoring_runtime_e as legacy, authoring_engine_e as engine

SCHEMA='IE-E-WORKSPACE/2'
DATA_CLASS='OWNER_AUTHORIZED_WORKSPACE_STAGING'

from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import asdict
_TARGET=ContextVar('workspace_authoring_target',default=None)

def selected_target(root=None,workspace=None):
    target=_TARGET.get()
    if target is not None:
        require(root is None or target['root']==str(Path(root).resolve()),'E_ARTIFACT_PLATFORM_MISMATCH')
        require(workspace is None or target['artifact_key']['workspace_id']==workspace,'E_ARTIFACT_WORKSPACE_MISMATCH')
    return target

def _descriptor(root,ws,stage,selection):
    from .pre_code_catalog import PreCodeCatalog
    binding=PreCodeCatalog(root).binding(stage,ws)
    key=ArtifactKey(ws,stage['semantic_type'],stage['mip_stage'],(stage['mip_artifact_ids'] or ['precode.'+stage['stage_id']])[0])
    value={'artifact_key':asdict(key),'catalog_selection':selection,
        'profile_id':stage['profile_id'],'profile_version':binding['profile_version'],'rubric_version':binding['rubric_version'],
        'profile_catalog_sha256':binding['catalog_sha256'],'stage_id':stage['stage_id'],'relative_path':stage['relative_path'],
        'dependency_profile_id':stage['dependency_profile_id'],'dependency_profile_version':stage['dependency_profile_version']}
    if stage.get('dependency_contract_sha256'):value['dependency_contract_sha256']=stage['dependency_contract_sha256']
    target={**value,'binding_sha256':digest(value),'root':str(Path(root).resolve()),'label':stage['label']}
    return target

@contextmanager
def operation_scope(service,principal,session,stage_id=None,*,require_current=True):
    """Resolve route identity against the server-selected catalog and stage.

    No target supplied by a document/policy can select another artifact. Context
    tokens are reset on all exits, including transport/recovery failures.
    """
    from .pre_code_catalog import SUCCESSOR_SCHEMA
    from devpilot_core.modeling.authoring_role_binding import ARTIFACT_SCOPE
    result=service.pre_code_wizard.status(effective_roles=list(service.rbac.canonical_roles(principal)),workspace_scopes=list(principal.workspace_scopes))
    require(result.ok,'E_ACTIVE_STAGE_UNAVAILABLE');projection=result.data['pre_code']
    if projection['catalog_kind']!='SUCCESSOR':
        require(stage_id in (None,'product-vision'),'E_ARTIFACT_STAGE_DENIED')
        token=_TARGET.set(None);roles=ARTIFACT_SCOPE.set(None)
    else:
        sid=stage_id or projection['current_stage_id'];catalog=service.pre_code_wizard.catalog
        stage=next((r for r in catalog['stages'] if r['stage_id']==sid),None)
        from .pre_code_blocks import common_stage
        require(common_stage(stage),'E_ARTIFACT_STAGE_DENIED')
        visible=next(r for r in projection['stages'] if r['stage_id']==sid)
        require(not require_current or sid==projection['current_stage_id'],'E_ARTIFACT_STAGE_SKIP_DENIED')
        require(require_current or sid==projection['current_stage_id'] or visible['status']=='FROZEN','E_ARTIFACT_STAGE_SKIP_DENIED')
        target=_descriptor(service.root,projection['workspace_id'],stage,projection['catalog_selection'])
        token=_TARGET.set(target);roles=ARTIFACT_SCOPE.set(target)
    try:
        scope(service,principal,session)
        yield selected_target()
    finally:
        _TARGET.reset(token);ARTIFACT_SCOPE.reset(roles)

def stage_id():return selected_target()['stage_id'] if selected_target() else 'product-vision'
def semantic_type():return selected_target()['artifact_key']['semantic_type'] if selected_target() else 'product-vision'

def validate_artifact_act(a):
    target=selected_target()
    if target:
        require(a.get('artifact_key')==target['artifact_key'] and a.get('artifact_binding_sha256')==target['binding_sha256'], 'E_ARTIFACT_BINDING_DRIFT')
        require(type(a.get('cycle_revision')) is int and a['cycle_revision']>=1,'E_ARTIFACT_REVISION_INVALID')
        require(a.get('response_safety_contract') in (None,'IE-E-RESPONSE-SAFETY/1'),'E_RESPONSE_SAFETY_CONTRACT')
        require(a.get('phase_reservation_contract') in (None,'IE-E-PHASE-RESERVATION/1'),'E_PHASE_CONTRACT_INVALID')
        if a.get('phase_reservation_contract'):
            from devpilot_core.modeling.authoring_capacity_profile import known_profile_hash
            require((a['refinement'] is True or known_profile_hash(a.get('technical_capacity_sha256'))) and a['mode']==engine.SINGLE,'E_PHASE_SCOPE')
    else:require('artifact_key' not in a,'E_ARTIFACT_BINDING_REQUIRED')


def source_version(service,principal,session,action,body):
    """Owner-confirmed intake successors; the atomic engineering state is the pointer.

    Version files and receipts are immutable. An interrupted write leaves an
    unreferenced proposal, never a half-activated pointer or overwritten FROZEN.
    """
    import difflib
    require(legacy._LOCK.acquire(blocking=False),'E_CYCLE_RUNNING')
    try:
        root,ws,target,_,_,_=scope(service,principal,session)
        repo=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG);state=repo.load(ws)
        sid=body.get('source_id','business-need')
        require(sid in {x['artifact_type'] for x in dependencies(root)['required_upstream']},'E_SOURCE_SET')
        if selected_target():require(sid in ('business-need','project-context','owner-constraints','owner-decision-register'),'E_DOCUMENT_SOURCE_REQUIRES_COMMON_WRITER')
        rows=[x for x in state.artifacts if x.get('artifact_id')==sid]
        require(len(rows)<=1,'E_SOURCE_AUTHORITY')
        if rows:
            row=rows[0];p=target/row['source_ref'];_physical_d_path(p)
            require(p.resolve().is_relative_to(target) and row.get('lifecycle')=='FROZEN','E_SOURCE_AUTHORITY')
            raw=legacy.read(p,24000);require(sha(raw)==row['fingerprint'],'E_SOURCE_DRIFT')
        else:
            require(sid=='business-need','E_SOURCE_MISSING')
            text=parse_project_yaml_metadata(target/'.devpilot/project.yaml').get('business_need')
            require(type(text) is str and text.strip(),'E_SOURCE_MISSING');raw=text.encode()
            row={'artifact_id':sid,'artifact_type':sid,'lifecycle':'FROZEN','source_ref':'.devpilot/project.yaml#business_need','fingerprint':sha(raw),'authority_rank':80,'namespace':'project'}
        text=raw.decode('utf-8');require(SecretGuard(root).scan_text(text,subject='source-history').effect.value=='allow','E_SOURCE_CONTENT_BLOCK');history=[]
        versions=root/'outputs'/'authoring_e'/ws/'source_versions'
        if versions.exists():
            _physical_d_path(versions)
            for p in sorted(versions.glob(sid+'-*.json')):
                receipt=strict_json(legacy.read(p,65536))
                if receipt['workspace_id']==ws:history.append(receipt)
        base={'workspace_id':ws,'source_id':sid,'sequence':state.sequence,'text':text,'sha256':sha(raw),'source_ref':row['source_ref'],'history':history,'model_calls':0}
        if action=='source_history':return base
        require(body.get('expected_sequence')==state.sequence and body.get('expected_sha256')==sha(raw),'E_SOURCE_STALE')
        new=body.get('text');reason=body.get('reason')
        require(type(new) is str and new.strip() and 0<len(new.encode())<=24000 and '\x00' not in new,'E_SOURCE_SIZE')
        require(type(reason) is str and 10<=len(reason.strip())<=1000,'E_SOURCE_REASON')
        for guard in (SecretGuard(root),PromptInjectionGuard(root),ToolInjectionGuard(root)):
            require(guard.scan_text(new+'\n'+reason,subject='source-successor').effect.value=='allow','E_SOURCE_CONTENT_BLOCK')
        newraw=new.encode();newsha=sha(newraw);require(newraw!=raw,'E_SOURCE_NO_OP')
        diff=''.join(difflib.unified_diff(text.splitlines(True),new.splitlines(True),fromfile=sid+'@'+sha(raw),tofile=sid+'@'+newsha))
        proposal={'workspace_id':ws,'source_id':sid,'prior_sha256':sha(raw),'successor_sha256':newsha,'prior_record':row,'sequence':state.sequence,'reason':reason,'actor_id':principal.actor_id,'text':new,'diff':diff}
        fingerprint=digest(proposal)
        if action=='source_preview':return base|{'proposal':proposal,'proposal_sha256':fingerprint,'diff':diff}
        require(action=='source_activate' and body.get('confirmed') is True and body.get('proposal_sha256')==fingerprint,'E_SOURCE_CONFIRMATION_REQUIRED')
        rel='docs/00_intake/versions/'+sid+'-'+newsha+'.txt';dest=target/rel
        dest.parent.mkdir(parents=True,exist_ok=True);_physical_d_path(dest.parent)
        require(PathGuard(target).evaluate(dest,action='write').effect.value=='allow','E_SOURCE_PATH_DENIED')
        if dest.exists():require(legacy.read(dest)==newraw,'E_SOURCE_VERSION_COLLISION')
        else:legacy._write_new(dest,newraw)
        # Preserve the exact original intake even before its first E configuration.
        oldrel='docs/00_intake/versions/'+sid+'-'+sha(raw)+'.txt';oldpath=target/oldrel
        if oldpath.exists():require(legacy.read(oldpath)==raw,'E_SOURCE_VERSION_COLLISION')
        else:legacy._write_new(oldpath,raw)
        updated={**row,'source_ref':rel,'fingerprint':newsha,'evidence_refs':['OWNER_SOURCE_SUCCESSOR:'+fingerprint]}
        artifacts=tuple(updated if x.get('artifact_id')==sid else x for x in state.artifacts)
        if not rows:artifacts=artifacts+(updated,)
        downstream=any(x.get('artifact_id') not in {d['artifact_type'] for d in dependencies(root)['required_upstream']} for x in state.artifacts)
        impact=source_impact(root,sid,state)
        wizard=service.pre_code_wizard._load_state(ws)
        stale_stages=[{'artifact_id':stage,'fingerprint':item.get('approved_sha256') or item.get('content_sha256'),'lifecycle':item.get('status'),'decision':'STALE_REVALIDATION_REQUIRED'} for stage,item in wizard.get('stages',{}).items() if stage in impact['affected_artifact_types'] and item.get('status')!='MISSING']
        impact['prior_artifacts'].extend(stale_stages)
        downstream=downstream or bool(stale_stages)
        receipt={**proposal,'impact':impact,'schema':'IE-E-SOURCE-SUCCESSOR/1','proposal_sha256':fingerprint,'original_snapshot_ref':oldrel,'successor_ref':rel,'activated_sequence':state.sequence+1,'model_calls':0,'invalidated':['policy','ContextPack','EvidencePack','Q0','Q1','Q2','downstream'],'timestamp':int(time.time())}
        versions.mkdir(parents=True,exist_ok=True);_physical_d_path(versions)
        rec=versions/(sid+'-'+fingerprint+'.json')
        if rec.exists():
            saved=strict_json(legacy.read(rec,65536))
            require({k:v for k,v in saved.items() if k!='timestamp'}=={k:v for k,v in receipt.items() if k!='timestamp'},'E_SOURCE_RECEIPT_DRIFT')
            receipt=saved
        else:legacy._write_new(rec,canonical(receipt))
        require(repo.load(ws)==state,'E_SOURCE_STALE')
        repo.save(replace(state,sequence=state.sequence+1,artifacts=artifacts,
            source_fingerprints=tuple(x for x in state.source_fingerprints if x.get('source_ref')!=row['source_ref'])+({'source_ref':rel,'sha256':newsha},),
            revalidation={'status':'REQUIRED' if downstream else 'NOT_REQUIRED','reason_codes':['SOURCE_SUCCESSOR_ACTIVATED'] if downstream else [],'impact':impact,'current_authorized_sources':{x['artifact_id']:x['fingerprint'] for x in artifacts if x.get('artifact_type') in {d['artifact_type'] for d in dependencies(root)['required_upstream']}}}),expected_sequence=state.sequence)
        return {'status':'SOURCE_SUCCESSOR_ACTIVE','receipt':receipt,'text':new,'sha256':newsha,'source_ref':rel,'sequence':state.sequence+1,'workspace_id':ws,'source_id':sid,'history':history+[receipt],'model_calls':0}
    finally:legacy._LOCK.release()

def scope(service,principal,session):
    root=service.root.resolve();c=service.ui_workspace_context.resolve()
    require(c.valid and c.active_workspace_id and c.active_workspace_root,'E_ACTIVE_WORKSPACE')
    ws=c.active_workspace_id;target=c.active_workspace_root.resolve()
    require(re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',ws) and ws not in ('.','..'),'E_WORKSPACE_INVALID')
    # A new catalog must never fall through to the retained I01/PV consent.
    selection_path=root/'outputs/pre_code_wizard/gsdlc_05_e'/ws/'state.json'
    from .pre_code_catalog import PreCodeCatalog,LEGACY_SCHEMA
    catalogs=PreCodeCatalog(root)
    if selection_path.is_file():
        selection_state=strict_json(legacy.read(selection_path,8_000_000));catalog=catalogs.for_state(selection_state)
    else:catalog=catalogs.load(catalogs.bootstrap_selection(ws,target))
    if catalog['schema_id']!=LEGACY_SCHEMA:
        require(selected_target(root,ws) is not None,'E_ARTIFACT_BINDING_REQUIRED')
    require(re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',ws) and ws not in ('.','..'),'E_WORKSPACE_INVALID')
    legacy._live_session(service,principal,session,workspace=ws)
    _physical_d_path(target);require(target!=root and not root.is_relative_to(target) and not target.is_relative_to(root),'E_WORKSPACE_SEPARATE_REQUIRED')
    rr=legacy.read(root/legacy.REG);require(strict_json(rr).get('active_workspace_id')==ws,'E_ACTIVE_WORKSPACE')
    rc=legacy.read(target/'.devpilot/bootstrap-execution.json');r=strict_json(rc)
    require(r.get('execution_hash')==stable_sha256({k:v for k,v in r.items() if k!='execution_hash'}),'E_BOOTSTRAP_RECEIPT')
    legacy._historical_bootstrap(service,principal,r,target,workspace=ws)
    return root,ws,target,rr,rc,r

def paths(root,ws):
    target=selected_target(root,ws)
    base=root/'outputs'/'authoring_e'/ws
    p=base/'artifacts'/digest(target['artifact_key']) if target else base
    for q in (p.parent.parent,p.parent,p,p/'act.json',base/'budget.sqlite',p/'result.json',p/'owner_review.json'):
        if q.exists() or q.is_symlink():_physical_d_path(q)
    return p/'act.json',base/'budget.sqlite',p/'result.json'

def consent_revoked(act_path,binding):
    marker=act_path.with_name('consent-revoked-'+binding+'.json')
    if marker.exists():
        receipt=strict_json(legacy.read(marker,65536))
        require(receipt.get('binding')==binding and receipt.get('revoked') is True,'E_CONSENT_RECEIPT_DRIFT')
        return True
    return False

def job_operation(service,principal,session,action,body):
    root,ws,_,_,_,_=scope(service,principal,session);act,db,_=paths(root,ws)
    # Resolve exact retained tariff evidence for read/reconciliation only, even
    # after its execution permission expires. Audit routes cannot dispatch.
    from .model_gateway_settings_service import ModelGatewaySettingsService
    from devpilot_core.modeling.authoring_role_binding import resolve_catalogue
    if not db.exists():
        from .historical_authoring_import import export_integrity
        payload={'workspace_id':ws,'jobs':[],'model_calls':0}
        return payload|{'export_integrity':export_integrity(payload)}
    a=strict_json(legacy.read(act,65536));validate_artifact_act(a);ledger=DurableAuthoringBudget(db,workspace=ws,cap=a['cap_micro_usd'])
    policy=strict_json(legacy.read(root/legacy.POLICY))['authoring_e_staging']
    snapshot=a.get('gateway_snapshot')
    if snapshot:
        from devpilot_core.modeling.catalog import ModelCapabilityCatalog
        from devpilot_core.modeling.external_catalogue import merge
        require(digest(snapshot['bundle'])==snapshot['sha256'],'E_GATEWAY_SNAPSHOT_DRIFT')
        catalogue=ModelCapabilityCatalog(root,payload=merge(strict_json(legacy.read(root/legacy.CATALOG)),snapshot['bundle']))
        resolve_catalogue(root,catalogue,{**policy,'role_authorities':snapshot['bundle']['role_authorities']},audit_only=True,include_configuration=False)
    else:resolve_catalogue(root,ModelGatewaySettingsService(root).catalog,policy,audit_only=True)
    view=ledger.view();cycles=sorted({r['cycle'] for r in view['attempts']})
    if action in ('cancel_job','review_uncertainty','reconcile_job'):
        require(body.get('cycle') in cycles and ledger.job_view(body['cycle'])['binding']==sha(legacy.read(act,65536)),'E_CYCLE_UNKNOWN')
        reason=body.get('reason');require(type(reason) is str and SecretGuard(root).scan_text(reason).effect.value=='allow','E_JOB_REASON_REQUIRED')
        if action=='cancel_job':ledger.cancel(body['cycle'],actor=principal.actor_id,reason=reason)
        elif action=='review_uncertainty':ledger.review_uncertainty(body['cycle'],role=body.get('role'),actor=principal.actor_id,reason=reason,expected_request=body.get('expected_request'))
        else:
            require(body.get('confirmed') is True,'E_RECONCILE_CONFIRM_REQUIRED')
            state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
            ids=(body.get('response_source_id'),body.get('receipt_source_id'));require(len(set(ids))==2 and all(type(x) is str for x in ids),'E_RECONCILE_EVIDENCE_REQUIRED')
            requests=[]
            for sid in ids:
                rows=[r for r in state.artifacts if r.get('artifact_id')==sid]
                require(len(rows)==1 and rows[0].get('authority_rank',0)>=80,'E_RECONCILE_EVIDENCE_REQUIRED')
                requests.append(SourceRequest(ws,sid,rows[0]['fingerprint'],state.sequence))
            target=service.ui_workspace_context.resolve().active_workspace_root;rr=legacy.read(root/legacy.REG)
            reader=AuthoringAuthorityReader(root,authority_pins={p:sha(legacy.read(root/p)) for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(rr),runtime_workspace_root=target)
            meta,evidence=reader._authorize_sources_snapshot(principal,ws,tuple(requests),max_total_bytes=4_000_000)
            require(sha(legacy.read(root/legacy.POLICY))==a['authority_pins'][legacy.POLICY],'E_RECONCILE_PRICE_AUTHORITY_DRIFT')
            role_field={'AUTHOR':'author_model','REFINER':'refiner_model' if a.get('refiner_model') else 'author_model','EVALUATOR_PRIMARY':'evaluator_model','REEVAL_PRIMARY':'evaluator_model','EVALUATOR_SECONDARY':'secondary_evaluator','REEVAL_SECONDARY':'secondary_evaluator'}.get(body.get('role'))
            receipt=strict_json(evidence[ids[1]]);provider=receipt.get('provider');selected=a.get(role_field) if role_field else None
            require(selected is not None and provider in a['models'] and receipt.get('model')==a['models'][provider] and selected in (provider,a['models'][provider]),'E_RECONCILE_ORIGIN_MODEL_DRIFT')
            ledger.reconcile_evidence(body['cycle'],body.get('role'),actor=principal.actor_id,reason=reason,expected_request=body.get('expected_request'),raw=evidence[ids[0]],receipt=evidence[ids[1]],evidence_ref={'authority':'OWNER_FROZEN_SOURCE','source_set_sha256':meta['source_set_sha256'],'source_ids':ids,'state_sequence':state.sequence})
    if action=='reconcile_job' and body.get('role')=='AUTHOR':
        # Preserve an empty timeout projection before reconstructing the exact
        # received candidate from sealed evidence. This performs no dispatch.
        _,_,result_path=paths(root,ws);received=ledger.read_attempt(body['cycle'],'AUTHOR')
        if received['status']=='SETTLED' and result_path.is_file():
            previous=legacy.read(result_path,8_000_000);projected=strict_json(previous);candidate=projected.get('result',{})
            if projected.get('binding')==sha(legacy.read(act,65536)) and candidate.get('cycle')==body['cycle'] and candidate.get('status')=='E_REVIEW_OR_RECONCILIATION_REQUIRED' and not candidate.get('raw'):
                folder=act.parent/'reconciliation_projection_history';folder.mkdir(parents=True,exist_ok=True);_physical_d_path(folder)
                archived=folder/(sha(previous)+'.json')
                if archived.exists():require(legacy.read(archived,8_000_000)==previous,'E_RECONCILIATION_HISTORY_DRIFT')
                os.replace(result_path,archived)

    cycles=[c for c in cycles if ledger.job_view(c)['binding']==sha(legacy.read(act,65536))]
    jobs=[ledger.job_view(c)|{'attempts':ledger.view(c)['attempts']} for c in cycles]
    historical=[]
    for archive in sorted(act.parent.glob('history/*/result.json')):
        _physical_d_path(archive);record=strict_json(legacy.read(archive,8_000_000))
        require(record['result_sha256']==digest(record['result']),'E_RESULT_DRIFT');historical.append(record)
    engineering=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
    reconciliation_sources=[{'id':r['artifact_id'],'source_ref':r['source_ref']} for r in engineering.artifacts if r.get('lifecycle')=='FROZEN' and r.get('authority_rank',0)>=80 and r.get('namespace')=='project' and str(r.get('source_ref','')).endswith('.json')]
    payload={'workspace_id':ws,'jobs':jobs,'historical_results':historical,'reconciliation_sources':reconciliation_sources,'budget':ledger.view(),'model_calls':0,'next_action':'Los INTENT/UNKNOWN conservan la reserva. Revisar evidencia; nunca reintentar ni suponer costo cero.'}
    payload=SecretGuard(root).redact(payload).value
    from .historical_authoring_import import export_integrity
    return payload|{'export_integrity':export_integrity(payload)}

def export_result(service,principal,session):
    from .historical_authoring_import import export_integrity
    root,ws,target,_,_,_=scope(service,principal,session);act,db,path=paths(root,ws)
    raw=legacy.read(act,65536);a=strict_json(raw);binding=sha(raw)
    require(a['actor_id']==principal.actor_id and a['root']==str(root) and a['target']==str(target) and a['workspace_id']==ws,'E_ACT_IDENTITY_DENIED')
    validate_artifact_act(a)
    result=legacy._load_result(path,binding);require(result is not None,'E_RESULT_MISSING')
    review_path=path.with_name('owner_review.json');review=strict_json(legacy.read(review_path,65536)) if review_path.exists() else None
    if review:require(review['binding']==binding and review['result_sha256']==digest(result),'E_REVIEW_DRIFT')
    payload={'schema':'IE-E-RESULT-EXPORT/1','binding':binding,'workspace_id':ws,'result':result,'budget':DurableAuthoringBudget(db,workspace=ws,cap=a['cap_micro_usd'],read_only=True).view(),'owner_review':review,'export_does_not_grant_authority':True,'model_calls':0}
    extra=path.with_name('same-raw-evaluation.json')
    if extra.exists():
        additional=legacy._load_result(extra,binding)
        require(additional['historical_result_sha256']==digest(result) and additional['raw']==result['raw'],'E_SAME_RAW_RESULT_DRIFT')
        rp=path.with_name('same-raw-owner-review.json');new_review=strict_json(legacy.read(rp,65536)) if rp.exists() else None
        if new_review:require(new_review['binding']==binding and new_review['result_sha256']==digest(additional),'E_REVIEW_DRIFT')
        payload.update(same_raw_evaluation=additional,same_raw_owner_review=new_review)
    payload=SecretGuard(root).redact(payload).value
    return payload|{'export_integrity':export_integrity(payload)}

def role_authority_operation(service,principal,session,body,*,confirm=False):
    """Request governance or confirm an already proven exact role authority.

    Neither action edits policy, establishes competence, grants a new provider
    permission, nor replaces per-cycle egress consent.
    """
    from .model_gateway_settings_service import ModelGatewaySettingsService
    root,ws,_,_,_,_=scope(service,principal,session)
    catalogue=ModelGatewaySettingsService(root).catalog
    model=body.get('model_id');roles=body.get('roles');reason=body.get('reason')
    require(model in {m['model_id'] for m in catalogue.payload['models']} and type(roles) is list and roles and len(roles)==len(set(roles)) and set(roles)<={'AUTHOR','REFINER','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REEVAL_PRIMARY','REEVAL_SECONDARY'},'E_ROLE_REQUEST_INVALID')
    require(type(reason) is str and 10<=len(reason.strip())<=1000 and SecretGuard(root).scan_text(reason).effect.value=='allow','E_ROLE_REQUEST_REASON')
    request={'schema':'IE-E-ROLE-AUTHORITY-REQUEST/1','workspace_id':ws,'actor_id':principal.actor_id,'model_id':model,'roles':sorted(roles),'profile':semantic_type(),'artifact_key':selected_target()['artifact_key'] if selected_target() else None,'data_class':DATA_CLASS,'catalogue_sha256':sha(legacy.read(root/legacy.CATALOG)),'policy_sha256':sha(legacy.read(root/legacy.POLICY)),'reason':reason,'permissions_granted':False,'model_calls':0}
    fingerprint=digest(request);folder=root/'outputs/authoring_role_requests'/ws;folder.mkdir(parents=True,exist_ok=True);_physical_d_path(folder)
    path=folder/(fingerprint+'.json')
    if not confirm:
        if not path.exists():legacy._write_new(path,canonical(request))
        else:require(legacy.read(path)==canonical(request),'E_ROLE_REQUEST_DRIFT')
        return {'status':'REQUEST_REQUIRES_GOVERNANCE','request_sha256':fingerprint,'request':request,'required_evidence':['Exact model/version/endpoint/roles competence authority','Independent profile evidence','Privacy/license/retention and data class scope','Known versioned input/output/cache tariff','Existing Gateway and provider permission'],'permissions_granted':False,'next_action':'La autoridad competente debe aportar evidencia server-side aprobada. Después confirma esa autoridad y guarda un nuevo consentimiento de ciclo.'}
    require(body.get('confirmed') is True and body.get('request_sha256')==fingerprint and path.is_file() and legacy.read(path)==canonical(request),'E_ROLE_REQUEST_STALE')
    configuration_options(root)
    from devpilot_core.modeling.authoring_role_binding import ROUTES
    eligible=[r for r in ROUTES.get().values() if r['model_id']==model and set(roles)<=set(r['roles']) and (ws in r['proof'].get('workspace_ids',[]) or r['proof'].get('all_owner_workspaces') is True) and DATA_CLASS in r['proof'].get('data_classes',[])]
    require(len(eligible)==1,'E_ROLE_GOVERNANCE_EVIDENCE_REQUIRED_NO_GRANT')
    selected=eligible[0];receipt={'schema':'IE-E-ROLE-AUTHORITY-CONFIRMATION/1','request_sha256':fingerprint,'workspace_id':ws,'actor_id':principal.actor_id,'model_id':model,'model_version':selected['model_version'],'route_id':selected['access_route'],'competence_sha256':selected['proof_sha256'],'roles':sorted(roles),'authority_expires_at':selected['proof']['expires_at'],'permissions_granted':False,'cycle_egress_consent':False,'model_calls':0}
    marker=path.with_name(fingerprint+'-confirmed.json')
    if not marker.exists():legacy._write_new(marker,canonical(receipt))
    else:require(legacy.read(marker)==canonical(receipt),'E_ROLE_CONFIRMATION_DRIFT')
    return {'status':'EXISTING_AUTHORITY_CONFIRMED','receipt':receipt,'next_action':'Configura la combinación y confirma separadamente las fuentes y el envío. No se ejecutó ninguna llamada.'}

def acknowledge_auth_rejection(service,principal,session,body,*,expected_error='E_HTTP_STATUS_401'):
    require(selected_target() is not None and body.get('confirmed') is True,'E_AUTH_REJECTION_CONFIRM_REQUIRED')
    root,ws,_,_,_,_=scope(service,principal,session);act,db,path=paths(root,ws)
    raw=legacy.read(act,65536);a=strict_json(raw);binding=sha(raw);validate_artifact_act(a)
    require(a['actor_id']==principal.actor_id and body.get('expected_binding')==binding,'E_ACT_STALE')
    res=legacy._load_result(path,binding);require(res and not res.get('raw') and res.get('status') in ('Q1_BLOCK','E_PROVIDER_TRANSPORT_BLOCK'),'E_AUTH_REJECTION_NO_RAW_REQUIRED')
    rr=res.get('author_receipt',{});require(expected_error in ('E_HTTP_STATUS_401','E_RESPONSE_SECRET_BLOCK') and rr.get('transport_error')==expected_error and rr.get('request_sha256')==body.get('expected_request'),'E_AUTH_REJECTION_RECEIPT')
    ledger=DurableAuthoringBudget(db,workspace=ws,cap=a['cap_micro_usd'])
    row=ledger.read_attempt(res['cycle'],'AUTHOR');job=ledger.job_view(res['cycle']);require(job['binding']==binding and (job.get('pins') or {}).get('artifact_key')==a['artifact_key'],'E_RECONCILE_BINDING')
    require(row['receipt'] and strict_json(row['receipt'])==rr,'E_AUTH_REJECTION_RESULT_DRIFT')
    if expected_error=='E_RESPONSE_SECRET_BLOCK':require(body.get('security_review_confirmed') is True,'E_RESPONSE_SECURITY_REVIEW_REQUIRED')
    return ledger.acknowledge_author_auth_rejection(res['cycle'],binding=binding,expected_request=body['expected_request'],expected_receipt=sha(row['receipt']),actor=principal.actor_id,expected_error=expected_error)

def terminal_quality_replaceable(result):
    """A new candidate is distinct from retry/recovery; critical, authority or
    security cases need their own reinforced decision, never this ordinary path."""
    if not result or result.get('status')!='REVIEW_REQUIRED' or not result.get('raw') or result.get('transport_diagnostic'):return False
    verdict=result.get('child_adjudication') or result.get('adjudication',{})
    report=result.get('child_q2') or result.get('q2',{})
    allowed={'MEAN_BELOW_4','MATERIAL_BELOW_4','INDIVIDUAL_BELOW_3','MEDIUM_REVIEW_REQUIRED','FIDELITY_REVIEW_REQUIRED','Q2_QUOTE_LOCATION_REVIEW_REQUIRED'}
    return bool(verdict.get('reasons') and not verdict.get('thresholds_satisfied') and set(verdict['reasons'])<=allowed and report.get('intent')=='AUTHORING_PASS' and all(report.get(k)=='PASS' for k in ('authority','coverage','structural')) and report.get('rows') and all(row['severity'] not in ('HIGH','CRITICAL') for row in report['rows']))

def new_cycle(service,principal,session,body):
    require(body.get('confirmed') is True and type(body.get('reason')) is str and len(body['reason'].strip())>=10,'E_SUCCESSOR_CONFIRM_REQUIRED')
    require(legacy._LOCK.acquire(blocking=False),'E_CYCLE_RUNNING')
    archived=[];act=None;old=None
    try:
        root,ws,_,_,_,_=scope(service,principal,session);act,db,result=paths(root,ws)
        from devpilot_core.modeling.authoring_role_binding import mode_policy
        from devpilot_core.modeling.limited_single_authority import limited_scope_consumed
        effective=mode_policy(root,ws,engine.SINGLE,strict_json(legacy.read(root/legacy.POLICY))['authoring_e_staging'])
        grant=effective.get('limited_authority')
        prior_act=strict_json(legacy.read(act,65536));prior_binding=sha(legacy.read(act,65536))
        prior_result=legacy._load_result(result,prior_binding) if result.exists() else None
        rejected=False
        if selected_target() and prior_result and not prior_result.get('raw') and prior_result.get('author_receipt',{}).get('transport_error') in ('E_HTTP_STATUS_401','E_RESPONSE_SECRET_BLOCK') and db.exists():
            history_ledger=DurableAuthoringBudget(db,workspace=ws,cap=prior_act['cap_micro_usd'],read_only=True)
            rejected=history_ledger.read_attempt(prior_result['cycle'],'AUTHOR')['status']=='REJECTED_HELD'
        if selected_target() and prior_result and prior_result.get('raw') and prior_result.get('status') not in ('E_OPERATIONAL_PILOT_WITH_FINDINGS','E_DUAL_QUALITY_ACCEPTED'):
            require(terminal_quality_replaceable(prior_result) and grant and grant['proof']['cycle_revision']==prior_act['cycle_revision']+1 and grant['proof']['source_set_sha256']==prior_act['source_snapshot']['source_set_sha256'] and grant['proof']['artifact_binding']==prior_act['artifact_binding_sha256'],'E_QUALITY_SUCCESSOR_AUTHORITY_REQUIRED')
            state=service.pre_code_wizard.status(effective_roles=list(service.rbac.canonical_roles(principal)),workspace_scopes=list(principal.workspace_scopes));require(state.ok and any(x['stage_id']==stage_id() and x['status']=='MISSING' for x in state.data['pre_code']['stages']),'E_QUALITY_SUCCESSOR_STAGE')
            current=project(service,principal,session);require('new_cycle' in current.get('allowed_actions',[]) and not current.get('reviewed_refinement_plan'),'E_QUALITY_SUCCESSOR_PENDING_REPAIR')
        if not rejected:
            if prior_act.get('limited_authority_sha256'):
                require(effective['execution_authorized'],effective.get('authority_error') or 'E_REINFORCED_REVIEW_REQUIRED')
            require(not grant or not limited_scope_consumed(root,ws,grant['sha256']),'E_SINGLE_AUTHORITY_CYCLE_CONSUMED')
        old=legacy.read(act,65536);binding=sha(old);require(body.get('expected_binding')==binding,'E_ACT_STALE')
        a=strict_json(old);policy=body.get('policy');require(type(policy) is dict and (policy.get('cap_micro_usd')==a['cap_micro_usd'] or 'cap_micro_usd' not in policy and (selected_target() is not None or a.get('budget_advisory') is True)),'E_SUCCESSOR_REQUIRES_EXISTING_PROJECT_CAP')
        if db.exists():
            ledger=DurableAuthoringBudget(db,workspace=ws,cap=a['cap_micro_usd'])
            require(all(x['status'] in ('SETTLED','RELEASED','REJECTED_HELD') for x in ledger.view()['attempts']),'E_SUCCESSOR_UNKNOWN_HOLD_NO_RETRY')
        history=act.parent/'history'/binding;history.mkdir(parents=True,exist_ok=True);_physical_d_path(history)
        intent={'schema':'IE-E-CYCLE-SUCCESSOR-INTENT/1','prior_binding':binding,'workspace_id':ws,'actor_id':principal.actor_id,'reason':body['reason'],'policy_sha256':digest(policy),'automatic_retry':False}
        intent_path=history/('intent-'+digest(policy)+'.json')
        if not intent_path.exists():legacy._write_new(intent_path,canonical(intent))
        else:require(strict_json(legacy.read(intent_path))==intent,'E_SUCCESSOR_INTENT_DRIFT')
        for p in (result,act.with_name('owner_review.json')):
            if p.exists():
                dest=history/p.name
                if dest.exists():require(legacy.read(dest,8_000_000)==legacy.read(p,8_000_000),'E_SUCCESSOR_HISTORY_DRIFT')
                else:legacy._write_new(dest,legacy.read(p,8_000_000))
                archived.append((p,legacy.read(p,8_000_000)));os.replace(p,dest)
        _configure(service,principal,session,policy,expected_binding=binding,successor=True)
        new=sha(legacy.read(act,65536));receipt={'schema':'IE-E-CYCLE-SUCCESSOR/1','prior_binding':binding,'new_binding':new,'workspace_id':ws,'actor_id':principal.actor_id,'reason':body['reason'],'consent':'NEW_EXPLICIT','prior_evaluations_reused':False,'prior_costs_preserved':True}
        legacy._write_new(act.with_name('successor-'+new+'.json'),canonical(receipt))
        return project(service,principal,session)
    except BaseException:
        # The act is the commit pointer. A failure projecting a committed act
        # must never put the old result back underneath the new binding.
        committed=act is not None and old is not None and act.exists() and legacy.read(act,65536)!=old
        if not committed:
            for p,raw in archived:
                if not p.exists():legacy._write_new(p,raw)
        raise
    finally:legacy._LOCK.release()

def source_impact(root,source_id,state):
    profiles=strict_json(legacy.read(root/legacy.DEPENDENCY))
    profiles=profiles.get('variants',[]) if selected_target() else profiles['profiles']
    if selected_target():
        from .pre_code_blocks import load_all
        for block in load_all(root):
            if selected_target()['artifact_key']['workspace_id'] in block['workspace_ids']:
                profiles=profiles+[row['dependency'] for row in block['stages']]
    affected={source_id};changed=True
    while changed:
        changed=False
        for profile in profiles:
            if profile['artifact_type'] not in affected and any(d['artifact_type'] in affected for d in profile['required_upstream']):
                affected.add(profile['artifact_type']);changed=True
    from .pre_code_authority import STAGE_TYPES
    from .pre_code_catalog import PreCodeCatalog
    catalogs=PreCodeCatalog(root)
    catalogue=catalogs.effective(catalogs.load(selected_target()['catalog_selection'] if selected_target() else None),selected_target()['artifact_key']['workspace_id'] if selected_target() else None)
    stages=[s['stage_id'] for s in sorted(catalogue['stages'],key=lambda s:s['order']) if STAGE_TYPES.get(s['stage_id'],s['stage_id']) in affected-{source_id}]
    # Historical technical dependencies are already defined by the wizard.
    # An affected Product Definition invalidates the downstream technical chain.
    if stages:
        if catalogue.get('block_capability'):
            impacted=set(stages)
            for s in sorted(catalogue['stages'],key=lambda s:s['order']):
                if any(p in impacted for p in s['depends_on']):impacted.add(s['stage_id'])
            stages=[s['stage_id'] for s in sorted(catalogue['stages'],key=lambda s:s['order']) if s['stage_id'] in impacted]
        else:stages += [s['stage_id'] for s in sorted(catalogue['stages'],key=lambda s:s['order']) if s['order']>=4]
    return {'source_id':source_id,'affected_artifact_types':sorted((affected-{source_id})|set(stages)),
        'topological_stage_ids':stages,
        'graph_sha256':sha(legacy.read(root/legacy.DEPENDENCY)),
        'prior_artifacts':[{'artifact_id':r.get('artifact_id'),'fingerprint':r.get('fingerprint'),'lifecycle':r.get('lifecycle'),'decision':'STALE_REVALIDATION_REQUIRED'} for r in state.artifacts if r.get('artifact_type') in affected-{source_id}],
        'frozen_source_overwritten':False,'new_generation':False,'successor_required':True}

def plan_source_revalidation(service,principal,session,body,*,quality_receipt=None):
    """Bind a separate candidate to the current source graph and common lifecycle.

    Preview is pure. Confirmation authorizes a deterministic batch; review,
    approval, apply and freeze remain separate existing commands for each row.
    """
    from copy import deepcopy
    from .frozen_successor import FrozenSuccessorPlanner,DependencyNode
    from .artifact_lifecycle_service import ArtifactLifecycleService
    from .pre_code_authority import source_binding,STAGE_TYPES
    from devpilot_core.cli_models import CommandResult
    root,ws,target,_,_,_=scope(service,principal,session)
    svc=service.pre_code_wizard;state=svc._load_state(ws)
    revalidation=state.get('upstream_revalidation',{})
    require(not revalidation.get('impact',{}).get('graph_sha256') or revalidation['impact']['graph_sha256']==sha(legacy.read(root/legacy.DEPENDENCY)),'E_REVALIDATION_GRAPH_STALE')
    require(revalidation.get('status') in ('REQUIRED','IN_PROGRESS'),'E_REVALIDATION_NOT_REQUIRED')
    binding=source_binding(root,revalidation)
    affected=set(revalidation.get('impact',{}).get('affected_artifact_types',[]))
    stages=[s['stage_id'] for s in svc._stages if (s['stage_id'] in affected or STAGE_TYPES.get(s['stage_id']) in affected) and state['stages'][s['stage_id']]['status']!='MISSING']
    plan_body={'workspace_id':ws,'source_binding':binding,'stages':stages,'mode':'DEVPL_MOCK','model_calls':0,'approval_apply_freeze_separate':True}
    batch_sha=digest(plan_body)
    if body.get('preview') is True:return {'status':'BATCH_CONFIRM_REQUIRED','plan':plan_body,'batch_sha256':batch_sha,'model_calls':0}
    stage=body.get('stage_id') or next((sid for sid in stages if state['stages'][sid].get('upstream_revalidation_required')),None)
    row=state.get('stages',{}).get(stage)
    require(row and stage in stages,'E_REVALIDATION_NOT_REQUIRED')
    # Idempotent retries return the immutable receipt already committed to this
    # row, including after review/apply or publication of this same candidate.
    if row.get('source_revalidation_binding')==binding and row.get('successor_receipt'):
        return strict_json(legacy.read(root/row['successor_receipt'],1500000))
    require(row.get('upstream_revalidation_required'),'E_REVALIDATION_NOT_REQUIRED')
    reason=body.get('reason','Regeneración topológica del lote confirmado tras cambio de fuente.')
    require(body.get('confirmed') is True and type(reason) is str and len(reason.strip())>=10,'E_REVALIDATION_CONFIRM_REQUIRED')
    if 'batch_sha256' in body:require(body['batch_sha256']==batch_sha,'E_REVALIDATION_BATCH_STALE')
    require(svc._current_stage(state)['stage_id']==stage,'E_REVALIDATION_TOPOLOGICAL_ORDER')
    # Every earlier affected document must have its new official FROZEN pointer.
    upstream={}
    for sid in stages[:stages.index(stage)]:
        r=state['stages'][sid]
        require(r['status']=='FROZEN' and not r.get('upstream_revalidation_required') and r.get('source_revalidation_binding')==binding,'E_REVALIDATION_UPSTREAM_STALE')
        p=target/svc._stage_descriptor(state,sid)['relative_path'];_physical_d_path(p)
        require(sha(legacy.read(p,1000000))==r['approved_sha256'],'E_REVALIDATION_UPSTREAM_DRIFT');upstream[sid]=r['approved_sha256']
    original=row.get('artifact') or {};require(row['status']=='FROZEN' and original.get('artifact_id'),'E_REVALIDATION_ORIGINAL_REQUIRED')
    rel=svc._stage_descriptor(state,stage)['relative_path'];path=target/rel;_physical_d_path(path)
    prior=legacy.read(path,1000000).decode();require(sha(prior.encode())==row.get('approved_sha256'),'E_REVALIDATION_FROZEN_DRIFT')
    if 'expected_sha256' in body:require(body['expected_sha256']==sha(prior.encode()),'E_REVALIDATION_STALE_OR_NO_CHANGE')
    professional=(row.get('derivation') or {}).get('schema')=='IE-E-TRANSFER/1'
    require(not professional or quality_receipt is not None,'E_REVALIDATION_NEW_E_QUALITY_REQUIRED')
    content=body.get('content');mode='IMPORT';derivation=quality_receipt
    if content is None:
        # Existing deterministic generation and semantic validation are reused;
        # no inherited professional verdict is attached to this new hash.
        require(not professional,'E_REVALIDATION_NEW_E_QUALITY_REQUIRED')
        if stage=='product-vision':state['semantic_model']=None
        semantic=svc._ensure_semantic_model(stage_id=stage,workspace_id=ws,workspace_root=target,state=state,submitted=None)
        require(not isinstance(semantic,CommandResult),'E_REVALIDATION_SEMANTIC_INPUT_REQUIRED')
        generated=svc._derive_local_proposal(stage_id=stage,workspace_id=ws,workspace_root=target,state=state)
        require(not isinstance(generated,CommandResult),'E_REVALIDATION_GENERATION_BLOCK')
        content,derivation=generated;mode='DEVPL_MOCK'
    require(type(content) is str and content.strip() and len(content.encode())<=1000000,'E_REVALIDATION_CONTENT')
    for guard in (SecretGuard(root),PromptInjectionGuard(root),ToolInjectionGuard(root)):
        require(guard.scan_text(content+'\n'+reason).effect.value=='allow','E_SOURCE_CONTENT_BLOCK')
    require(prior!=content,'E_REVALIDATION_STALE_OR_NO_CHANGE')
    suffix=digest({'content':content,'source_binding':binding,'prior':sha(prior.encode())})[:20]
    successor_id=stage+'-successor-'+suffix
    # Keep the registered basename so the same professional artifact profile
    # and validators remain applicable at the distinct immutable location.
    successor_path=str(Path(rel).parent/'successors'/suffix/Path(rel).name).replace('\\','/')
    plan=FrozenSuccessorPlanner().plan(original_record=original,original_content=prior,successor_content=content,successor_id=successor_id,successor_path=successor_path,change_kind='SEMANTIC',change_topics=('source_change',),reason=reason,nodes=(DependencyNode(original['artifact_id'],'other',rel),),edges=())
    roles=list(service.rbac.canonical_roles(principal));require(bool(roles),'E_OWNER_ROLE')
    draft=ArtifactLifecycleService(root).create_draft(artifact_id=successor_id,relative_path=successor_path,content=content,source_type='AGENT_ASSISTED' if mode=='DEVPL_MOCK' or professional else 'IMPORT',base_commit=original['provenance']['base_commit'],actor=principal.actor_id,actor_role=roles[0],session_principal=principal.actor_id,reviewer=principal.actor_id,reviewer_role=roles[0],source_label='Source revalidation successor',source_reference='SOURCE_REVALIDATION:'+suffix)
    require(draft.ok and draft.data['artifact']['profile_id']==original['profile_id'],'E_REVALIDATION_LIFECYCLE_BLOCK')
    artifact=draft.data['artifact'];artifact['provenance']['artifact_version']=plan['successor']['artifact_version']
    receipt={'schema':'IE-E-REVALIDATION-CANDIDATE/2','workspace_id':ws,'stage_id':stage,'prior_sha256':sha(prior.encode()),'successor_sha256':sha(content.encode()),'successor_content':content,'source_revalidation':revalidation,'source_binding':binding,'batch_sha256':batch_sha,'plan':plan,'artifact':artifact,'status':'REVIEW_REQUIRED','approval_required':True,'published':False,'prior_frozen_preserved':True,'q2_inherited':False,'model_calls':0}
    record=root/'outputs/source_revalidation'/ws/(suffix+'.json');record.parent.mkdir(parents=True,exist_ok=True);_physical_d_path(record.parent)
    if record.exists():require(legacy.read(record,1500000)==canonical(receipt),'E_REVALIDATION_COLLISION')
    else:legacy._write_new(record,canonical(receipt))
    destination=target/successor_path;destination.parent.mkdir(parents=True,exist_ok=True);_physical_d_path(destination.parent)
    require(not destination.exists() and PathGuard(target).evaluate(destination,action='write').effect.value=='allow','E_REVALIDATION_DESTINATION')
    history=deepcopy(row.get('frozen_history',[]));previous=deepcopy(row);previous.pop('frozen_history',None);history.append(previous)
    # Commit the candidate pointer only after the immutable receipt exists.
    row.update({'status':'DRAFT','mode':mode,'content':content,'content_sha256':sha(content.encode()),'base_sha256':'0'*64,'artifact':artifact,'derivation':derivation,'review_id':None,'plan_id':None,'plan_hash':None,'diff':None,'execution_id':None,'approval_id':None,'approved_sha256':None,'findings':[],'validation':{},'upstream_revalidation_required':False,'source_revalidation_binding':binding,'successor_upstream':upstream,'effective_relative_path':successor_path,'successor_receipt':record.relative_to(root).as_posix(),'frozen_history':history,'active_pointer':previous.get('active_pointer') or {'relative_path':rel,'sha256':sha(prior.encode()),'artifact_id':original['artifact_id']}})
    state['status']='IN_PROGRESS';svc._write_state(ws,state)
    return receipt


def revoke_consent(service,principal,session,*,expected_binding,reason):
    root,ws,_,_,_,_=scope(service,principal,session);act,_,_=paths(root,ws)
    require(sha(legacy.read(act,65536))==expected_binding,'E_ACT_STALE')
    require(type(reason) is str and 10<=len(reason.strip())<=1000,'E_CONSENT_REASON_REQUIRED')
    require(SecretGuard(root).scan_text(reason).effect.value=='allow','E_SOURCE_CONTENT_BLOCK')
    marker=act.with_name('consent-revoked-'+expected_binding+'.json')
    receipt={'schema':'IE-E-CONSENT-REVOCATION/1','workspace_id':ws,'binding':expected_binding,'actor_id':principal.actor_id,'revoked':True,'reason':reason,'timestamp':int(time.time()),'model_calls':0,'inflight_response_preserved':True}
    try:legacy._write_new(marker,canonical(receipt))
    except FileExistsError:require(consent_revoked(act,expected_binding),'E_CONSENT_RECEIPT_DRIFT')
    return {'status':'CONSENT_REVOKED','binding_sha256':expected_binding,'network_enabled':False,'receipt':strict_json(legacy.read(marker,65536))}

def dependencies(root):
    target=selected_target(root)
    if target:
        if target.get('dependency_contract_sha256'):
            from .pre_code_blocks import dependency
            return dependency(root,target)
        rows=[x for x in strict_json(legacy.read(root/legacy.DEPENDENCY)).get('variants',[]) if x['profile_id']==target['dependency_profile_id'] and x['profile_version']==target['dependency_profile_version'] and x['artifact_type']==target['artifact_key']['semantic_type']]
        require(len(rows)==1,'E_DEPENDENCY_DRIFT');return rows[0]
    rows=[x for x in strict_json(legacy.read(root/legacy.DEPENDENCY))['profiles'] if x['artifact_type']=='product-vision']
    require(len(rows)==1,'E_DEPENDENCY_DRIFT');return rows[0]

# The successor E profile defines a token limit, not a 24 KiB aggregate
# source limit. Keep legacy/D/local intake boundaries unchanged. The estimator
# uses ceil(UTF-8 bytes / 4); the exact prompt and wire limits remain separate.
def _upstream_byte_limit(root, *, external=False):
    target=selected_target()
    if target and target.get('dependency_contract_sha256'):
        return min(200000,4*dependencies(root)['max_context_tokens'])
    if not external or not target:
        return 24000
    tokens=dependencies(root)['max_context_tokens']
    require(type(tokens) is int and tokens>0,'E_CONTEXT_PROFILE_BUDGET_INVALID')
    return min(100000,4*tokens)


def _validate_upstream_budget(root, sources, *, external=False):
    from devpilot_core.modeling.budget import estimate_text_tokens
    require(sum(map(len,sources.values()))<=_upstream_byte_limit(root,external=external)
            and sum(estimate_text_tokens(raw.decode('utf-8')) for raw in sources.values())<=dependencies(root)['max_context_tokens'],
            'E_UPSTREAM_BUDGET')


def consent_projection(act_path,a,binding,*,authority_valid):
    revoked=consent_revoked(act_path,binding);expired=time.time()>=a['expires_at']
    return {'effective':bool(authority_valid and not revoked and not expired),'historically_confirmed':True,
        'revoked':revoked,'expired':expired,'binding':binding,'expires_at':a['expires_at'],
        'new_confirmation_required':not authority_valid or revoked or expired}

def diagnose_act(root,ws,target,rr,rc,a,*,actor_id):
    """Boolean diagnostics only; no keys, source text, cookies or ledger data."""
    from devpilot_core.workspace.runtime_project_context import workspace_authority_binding
    clauses={'schema':a.get('schema') in (SCHEMA,'IE-E-WORKSPACE/1'),'platform_identity':a.get('root')==str(root),
        'workspace_identity':a.get('workspace_id')==ws and a.get('target')==str(target),'actor_identity':a.get('actor_id')==actor_id,
        'bootstrap':a.get('bootstrap_sha256')==sha(rc),'legacy_registry_hash':a.get('registry_sha256')==sha(rr),
        'model_identities':all(k in MODELS and MODELS[k][0]==v for k,v in a.get('models',{}).items()),'price_ref':a.get('price_ref') in (PRICE_REF,NATIVE_PRICE_REF),
        'scope':a.get('data_class')==DATA_CLASS and a.get('external_http') is True and a.get('source_write') is False,
        'unexpired':time.time()<a.get('expires_at',0),'pins':set(a.get('authority_pins',{}))==set(legacy.REQUIRED_PINS) and all((root/p).is_file() and sha(legacy.read(root/p))==v for p,v in a.get('authority_pins',{}).items())}
    try:clauses['workspace_binding']=a.get('workspace_binding')==workspace_authority_binding(root,target,ws,rr)
    except (ValueError,OSError,RuntimeError):clauses['workspace_binding']=False
    try:
        state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
        clauses['source_sequence']=state.sequence==a.get('source_state_sequence') or ('source_snapshot' in a and state.sequence>=a.get('source_state_sequence',0))
        clauses['source_hashes']=all(any(r.get('artifact_id')==sid and r.get('source_ref')==m['source_ref'] and r.get('fingerprint')==m['sha256'] for r in state.artifacts) and sha(legacy.read(target/m['source_ref']))==m['sha256'] for sid,m in a.get('sources',{}).items())
    except (ValueError,RuntimeError,OSError,KeyError):clauses['source_sequence']=clauses['source_hashes']=False
    return clauses

def blocked_projection(base,service,principal,ws,error):
    # Caller already validated scope; do not substitute a browser identity.
    root=service.root;context=service.ui_workspace_context.resolve();target=context.active_workspace_root
    act,db,result=paths(root,ws);a=strict_json(legacy.read(act,65536));h=sha(legacy.read(act,65536))
    require(a.get('workspace_id')==ws and a.get('root')==str(root) and a.get('target')==str(target) and a.get('actor_id')==principal.actor_id,'E_ACT_IDENTITY_DENIED')
    diag=diagnose_act(root,ws,target,legacy.read(root/legacy.REG),legacy.read(target/'.devpilot/bootstrap-execution.json'),a,actor_id=principal.actor_id)
    consent=consent_projection(act,a,h,authority_valid=False)
    capacity=any(k in error for k in ('ENVELOPE_INSUFFICIENT','E_CONTEXT_CAP','E_UPSTREAM_BUDGET','E_CONTEXT_OR_ROUTE_CAP','E_Q2_CAPACITY','CONTEXT_INSUFFICIENT','E_INSUFFICIENT_CYCLE_BUDGET','E_PHASE_ROLE_ENVELOPE'))
    status='CONSENT_REVOKED' if consent['revoked'] else 'EXPIRED' if consent['expired'] else 'E_PREFLIGHT_BLOCK' if capacity else 'SOURCE_CHANGED' if 'SOURCE' in error or 'E_DEPENDENCY_AUTHORITY' in error else 'RECONFIRM_REQUIRED' if 'RECONFIRM' in error else 'AUTHORITY_DRIFT' 
    state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
    ids=[x['artifact_type'] for x in dependencies(root)['required_upstream']];present={r.get('artifact_id') for r in state.artifacts}
    res=legacy._load_result(result,h) if result.exists() else None
    spent=False
    if db.exists():
        ledger=DurableAuthoringBudget(db,workspace=ws,cap=a['cap_micro_usd'],read_only=True)
        spent=ledger.has_binding(h) if selected_target() else True
    unspent=not spent and not result.exists()
    actions=['reconfigure'] if unspent else ['inspect']
    # A broken preflight is never sufficient evidence for proposing a new cycle.
    # Existing attempts, including empty reservations, require ordinary recovery.
    confirmed=[];source_reason=None
    try:
        reader=AuthoringAuthorityReader(root,authority_pins={p:sha(legacy.read(root/p)) for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(legacy.read(root/legacy.REG)),runtime_workspace_root=target)
        requests=tuple(SourceRequest(ws,sid,a['sources'][sid]['sha256'],state.sequence) for sid in ids)
        _,values=reader._authorize_sources_snapshot(principal,ws,requests,max_total_bytes=_upstream_byte_limit(root,external=True))
        confirmed=[{'id':sid,'sha256':sha(raw),'source_ref':a['sources'][sid]['source_ref']} for sid,raw in values.items()]
    except Exception as exc:source_reason=legacy.safe_error(exc)
    prior_models=a.get('models',{})
    return base|{'status':status,'workspace_id':ws,'binding_sha256':h,'network_enabled':False,'consent':consent,
        'historical_authority_verified':False,'live_source_read_only':True,'authority_pin_drift':[p for p,v in a['authority_pins'].items() if not (root/p).is_file() or sha(legacy.read(root/p))!=v],'confirmed_sources':confirmed,'source_resolution':{'required':len(ids),'verified':len(confirmed),'pending':len(ids)-len(confirmed),'reason':source_reason},'strategy':a.get('strategy'),'author':a.get('author_model') or prior_models.get('openai') or '', 'evaluator':a.get('evaluator_model') or prior_models.get('anthropic') or '','secondary_evaluator':a.get('secondary_evaluator'),
        'mode':a.get('mode'),'refinement':a.get('refinement'),'refiner':a.get('refiner_model',a.get('author_model')),'budget_advisory':a.get('budget_advisory',False),'cap_micro_usd':a.get('cap_micro_usd'),
        'required_sources':[sid for sid in ids if sid not in present],'source_ids':ids,'obligations':profile_row(root)['obligations'],
        'evidence_links':a.get('evidence_links',[]),'allowed_actions':actions,
        'authority_diagnostics':diag,'configuration_read_only':not unspent,'result':res,'preflight_reason':legacy.safe_error(ValueError(error)),
        'next_action':'La configuración anterior se conserva. '+(legacy.safe_error(ValueError(error))+'. ' if capacity else '')+('Revisa capacidad y reconfirma fuentes y consentimiento para un acto sucesor sin consumo.' if unspent else 'Consulta recibos e histórico; una etapa pendiente exige rebind gobernado, nunca reintento del intento enviado.') }

def _successor_project_cap(root,ws,act_path,db):
    # Read an existing aggregate cap; absence does not create a ledger.
    import sqlite3
    from contextlib import closing
    from decimal import Decimal,ROUND_FLOOR
    if db.exists() or db.is_symlink():
        _physical_d_path(db)
        with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as c:
            row=c.execute('SELECT cap FROM budget WHERE workspace=?',(ws,)).fetchone()
        require(row and type(row[0]) is int and 0<row[0]<=100_000_000,'E_BUDGET_POLICY_CHANGED')
        return row[0],True
    if act_path.exists() or act_path.is_symlink():
        _physical_d_path(act_path);prior=strict_json(legacy.read(act_path,65536));cap=prior.get('cap_micro_usd')
        require(prior.get('workspace_id')==ws and type(cap) is int and 0<cap<=100_000_000,'E_BUDGET_POLICY_CHANGED')
        return cap,True
    from devpilot_core.modeling.budget import TokenBudgetPolicy
    normal=TokenBudgetPolicy.load(root);value=normal.scopes['workspace'].max_cost_usd
    require(normal.currency=='USD' and value is not None,'E_WORKSPACE_TECHNICAL_CAP_REQUIRED')
    amount=Decimal(str(value));require(amount.is_finite() and amount>0,'E_WORKSPACE_TECHNICAL_CAP_REQUIRED')
    cap=min(100_000_000,int((amount*1000000).to_integral_value(rounding=ROUND_FLOOR)))
    require(cap>0,'E_WORKSPACE_TECHNICAL_CAP_REQUIRED');return cap,False


def validate_policy(body,root,*,project_cap=None):
    body=dict(body) if type(body) is dict else body
    if type(body) is dict and selected_target():
        require(project_cap is not None,'E_WORKSPACE_TECHNICAL_CAP_REQUIRED')
        cap,locked=project_cap
        if 'cap_micro_usd' not in body:
            body['cap_micro_usd']=cap;body['budget_advisory']=True
        else:
            require(type(body['cap_micro_usd']) is int and (body['cap_micro_usd']==cap if locked else 0<body['cap_micro_usd']<=cap),'E_BUDGET_POLICY_CHANGED')
            body['budget_advisory']=False
    elif type(body) is dict and 'cap_micro_usd' not in body:
        body['cap_micro_usd']=100_000_000
        body['budget_advisory']=True
    elif type(body) is dict:
        body['budget_advisory']=body.get('budget_advisory') is True and body.get('cap_micro_usd')==100_000_000
    fields={'strategy','mode','author','evaluator','refinement','cap_micro_usd','sources','egress_confirmed'}
    require(type(body) is dict and fields<=set(body) and set(body)<=fields|{'evidence_links','secondary_evaluator','budget_advisory','refiner'},'E_POLICY_INVALID')
    require(body['egress_confirmed'] is True and body['strategy'] in ('A0','B0-H') and type(body['refinement']) is bool and type(body['cap_micro_usd']) is int and 0<body['cap_micro_usd']<=100_000_000,'E_POLICY_INVALID')
    require(body['mode'] in (engine.SINGLE,'DUAL'),'E_DUAL_OR_CALIBRATION_NOT_ELIGIBLE')
    _role_providers(root,body['author'],body['evaluator'],body['refinement'],mode=body['mode'],secondary=body.get('secondary_evaluator'),refiner_model=body.get('refiner'))
    require(type(body['sources']) is dict and type(body.get('evidence_links',[])) is list and len(body.get('evidence_links',[]))<=32,'E_SOURCE_SET');require(body['strategy']=='B0-H' or not body.get('evidence_links'),'E_A0_NO_NAVIGATION_LINKS');return body

def profile_row(root):
    return next(x for x in strict_json(legacy.read(root/legacy.PROFILE))['authoring_bindings']['bindings'] if x['semantic_type']==semantic_type())

def navigation_links(rows,obligations,sources,*,strategy):
    if strategy=='A0':return (),tuple(Facet(o,'primary',False) for o in obligations)
    if not rows:
        # Source navigation only: whole, verified source spans. This does not
        # claim semantic coverage; Q2 must judge every obligation independently.
        spans=[]
        for sid,raw in sources.items():
            quote=next((line for line in raw.decode().splitlines() if line.strip()),'')[:200]
            require(bool(quote),'E_NAVIGATION_SOURCE_EMPTY');start=raw.index(quote.encode())
            spans.append((sid,start,start+len(quote.encode()),quote))
        links=tuple(EvidenceLink(o,'primary',sid,start,end,quote,'FACT')
                    for o in obligations for sid,start,end,quote in spans)
        return links,tuple(Facet(o,'primary',o not in {'success_measures','assumptions_unknowns'}) for o in obligations)
    # An Owner-selected span navigates a source assertion; it does not approve
    # a claim or prove semantic coverage. No invented matches or citations.
    links=[];seen=set()
    for r in rows:
        require(type(r) is dict and set(r)=={'obligation','source_id','quote'} and r['obligation'] in obligations and r['source_id'] in sources and type(r['quote']) is str and r['quote'].strip(),'E_NAVIGATION_INVALID')
        o=r['obligation'];sid=r['source_id'];q=r['quote'].encode();raw=sources[sid];require(o not in seen and raw.count(q)==1,'E_NAVIGATION_SPAN_INVALID');seen.add(o);start=raw.index(q);links.append(EvidenceLink(o,'primary',sid,start,start+len(q),r['quote'],'FACT'))
    critical=set(obligations)-{'success_measures','assumptions_unknowns'}
    require(critical<=seen,'E_NAVIGATION_CRITICAL_FACETS_MISSING')
    return tuple(links),tuple(Facet(o,'primary',o in critical) for o in obligations)

def _bootstrap_source_texts(target,ws,receipt):
    """Read the exact approved typed intake; never infer unrecorded business facts.

    scope() validates the historical approval and receipt. This helper additionally
    checks the physical metadata against its original inventory. GET does not write.
    """
    require(receipt.get('project_id')==ws and receipt.get('entry_mode')=='CREATE_NEW'
            and receipt.get('status')=='PASS' and receipt.get('target_root')==str(target),
            'E_INTAKE_BOOTSTRAP_IDENTITY')
    path=target/'.devpilot/project.yaml'
    raw=legacy.read(path,65536)
    pins=[x for x in receipt.get('target_inventory',[]) if x.get('path')=='.devpilot/project.yaml']
    require(len(pins)==1 and pins[0].get('sha256')==sha(raw) and pins[0].get('bytes')==len(raw),'E_INTAKE_METADATA_DRIFT')
    metadata=parse_project_yaml_metadata(path)
    require(legacy.read(path,65536)==raw,'E_INTAKE_METADATA_DRIFT')
    require(metadata.get('project_id')==ws and metadata.get('business_need_encoding')=='json-string-v1','E_INTAKE_METADATA_IDENTITY')
    # The bootstrap writer emits a JSON quoted project_name. Decode it exactly
    # (the general legacy metadata parser does not unescape all JSON strings).
    import json
    name_lines=[line.split(':',1)[1].strip() for line in raw.decode('utf-8').splitlines() if line.startswith('project_name:')]
    require(len(name_lines)==1,'E_INTAKE_METADATA_IDENTITY')
    name=json.loads(name_lines[0]);need=metadata.get('business_need')
    require(type(need) is str and need.strip() and type(name) is str and name.strip(),'E_INTAKE_METADATA_INCOMPLETE')
    # Deterministic projection of approved typed fields, not a new business decision.
    context={'project_id':ws,'project_name':name}
    for key in ('project_type','miasi_required','standards','technology_decision_status','stack','project_constraints'):
        if key in metadata:context[key]=metadata[key]
    return {'business-need':need,'project-context':json.dumps(context,ensure_ascii=False,sort_keys=True,indent=2)},sha(raw)


def _configuration_source_plan(root,ws,target,rr,receipt,principal,state,*,external=False):
    """One source resolver for the ordinary D/E configuration path.

    Existing FROZEN authority wins; never replace it from metadata. Missing
    upstream documents cannot be supplied as free text. Automatic intake bytes
    are materialized only in the existing explicit configuration transaction.
    """
    deps=dependencies(root)['required_upstream'];ids=[x['artifact_type'] for x in deps]
    existing={}
    for sid in ids:
        rows=[x for x in state.artifacts if x.get('artifact_id')==sid]
        require(len(rows)<=1,'E_SOURCE_AUTHORITY')
        if rows:existing[sid]=rows[0]
    automatic={};pin=None;confirmed=[];missing=[];blocked=[]
    if selected_target() and any(s in ids and s not in existing for s in ('business-need','project-context')):
        texts,pin=_bootstrap_source_texts(target,ws,receipt)
        automatic={sid:texts[sid] for sid in ids if sid in texts and sid not in existing}
        for sid,text in automatic.items():
            require(text.strip() and len(text.encode())<=24000 and not any(ord(c)<32 and c not in '\n\r\t' for c in text),'E_SOURCE_SIZE')
            for guard in (SecretGuard(root),PromptInjectionGuard(root),ToolInjectionGuard(root)):
                require(guard.scan_text(text,subject='owner-intake').effect.value=='allow','E_SOURCE_CONTENT_BLOCK')
            confirmed.append({'id':sid,'text':text,'sha256':sha(text.encode()),'source_ref':'.devpilot/project.yaml','state':'BOOTSTRAP_VERIFIED_PENDING_REGISTRATION'})
    requests=[]
    for dep in deps:
        sid=dep['artifact_type'];row=existing.get(sid)
        if sid in automatic:continue
        if row is None:
            if selected_target() and sid not in ('business-need','project-context','owner-constraints','owner-decision-register'):
                blocked.append(sid)
            else:missing.append(sid)
            continue
        require(row.get('authority_rank',0)>=dep['min_authority_rank'] and row.get('lifecycle')==dep['required_lifecycle'] and row.get('namespace')==dep['namespace'],'E_DEPENDENCY_AUTHORITY')
        requests.append(SourceRequest(ws,sid,row['fingerprint'],state.sequence))
    if requests:
        reader=AuthoringAuthorityReader(root,authority_pins={p:sha(legacy.read(root/p)) for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(rr),runtime_workspace_root=target)
        _,values=reader._authorize_sources_snapshot(principal,ws,tuple(requests),max_total_bytes=_upstream_byte_limit(root,external=external))
        _validate_upstream_budget(root,values,external=external)
        for sid,raw in values.items():
            row=existing[sid];confirmed.append({'id':sid,'text':raw.decode('utf-8'),'sha256':row['fingerprint'],'source_ref':row['source_ref'],'state':'REGISTERED_FROZEN'})
    return {'ids':ids,'automatic':automatic,'metadata_sha256':pin,'confirmed':confirmed,'missing':missing,'blocked':blocked}


def _configuration_source_projection(plan):
    return {'required_sources':plan['missing'],'source_ids':plan['ids'],'confirmed_sources':plan['confirmed'],
            'source_resolution':{'required':len(plan['ids']),'verified':len(plan['confirmed']),
                'pending':len(plan['missing'])+len(plan['blocked']),
                'reason':('Faltan documentos upstream FROZEN: '+', '.join(plan['blocked'])) if plan['blocked'] else None}}


def _configure_sources(root,ws,target,rr,r,principal,body,*,external=False):
    deps=dependencies(root);ids=tuple(x['artifact_type'] for x in deps['required_upstream'])
    repo=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG);state=repo.load(ws)
    # Existing source authority is reused, not overwritten. For a fresh workspace,
    # explicit Owner-confirmed input snapshots are the only allowed new writes.
    existing={x.get('artifact_id'):x for x in state.artifacts}
    submitted=dict(body['sources']);automatic={};metadata_pin=None;verified_existing={}
    if selected_target():
        plan=_configuration_source_plan(root,ws,target,rr,r,principal,state,external=external)
        require(not plan['blocked'],'E_FROZEN_UPSTREAM_REQUIRED')
        automatic=plan['automatic'];metadata_pin=plan['metadata_sha256']
        verified_existing={x['id']:x['text'].encode() for x in plan['confirmed'] if x['state']=='REGISTERED_FROZEN'}
        # Older clients may echo exact derived bytes, never substitute them.
        require(all(submitted.get(sid,text)==text for sid,text in automatic.items()),'E_AUTOMATIC_INTAKE_MISMATCH')
        submitted.update(automatic)
    require(set(submitted)==set(ids)-set(existing),'E_SOURCE_SET')
    if 'business-need' in submitted:
        metadata=parse_project_yaml_metadata(target/'.devpilot/project.yaml')
        require(submitted['business-need']==metadata.get('business_need'),'E_BUSINESS_NEED_MUST_MATCH_PROJECT_ENTRY')
    rows=[];fps=[];records={};planned=[];source_data={}
    for dep in deps['required_upstream']:
        sid=dep['artifact_type'];row=existing.get(sid)
        if row is None:
            if selected_target():require(sid in ('business-need','project-context','owner-constraints','owner-decision-register'),'E_FROZEN_UPSTREAM_REQUIRED')
            text=submitted[sid];require(type(text) is str and text.strip() and len(text.encode())<=24000 and not any(ord(c)<32 and c not in '\n\r\t' for c in text),'E_SOURCE_SIZE')
            raw=text.encode();rel='docs/00_intake/'+sid+'.txt';p=target/rel
            require(not p.is_symlink() and (not p.exists() or legacy.read(p)==raw),'E_SOURCE_EXISTS_NO_OVERWRITE')
            require(PathGuard(target).evaluate(p,action='write').effect.value=='allow','E_SOURCE_PATH_DENIED')
            for guard in (SecretGuard(root),PromptInjectionGuard(root),ToolInjectionGuard(root)):
                require(guard.scan_text(text,subject='owner-intake').effect.value=='allow','E_SOURCE_CONTENT_BLOCK')
            h=sha(raw);planned.append((p,raw));row={'artifact_id':sid,'artifact_type':sid,'lifecycle':'FROZEN','source_ref':rel,'fingerprint':h,'authority_rank':80,'namespace':'project','evidence_refs':['OWNER_UI_INTAKE:'+r['approval_id']]}
            if sid in automatic:
                row['evidence_refs'].append('BOOTSTRAP_METADATA_SHA256:'+metadata_pin)
                row['evidence_refs'].append('BOOTSTRAP_TYPED_PROJECTION/1:'+sid)
            rows.append(row);fps.append({'source_ref':rel,'sha256':h})
        require(row.get('authority_rank',0)>=dep['min_authority_rank'] and row.get('lifecycle')==dep['required_lifecycle'] and row.get('namespace')==dep['namespace'],'E_DEPENDENCY_AUTHORITY')
        records[sid]={'source_ref':row['source_ref'],'sha256':row['fingerprint']}
        if sid in submitted:source_data[sid]=submitted[sid].encode()
        elif sid in verified_existing:source_data[sid]=verified_existing[sid]
        else:
            # Resolve existing FROZEN content through the canonical reader.
            reader=AuthoringAuthorityReader(root,authority_pins={p:sha(legacy.read(root/p)) for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(rr),runtime_workspace_root=target)
            _,values=reader._authorize_sources_snapshot(principal,ws,(SourceRequest(ws,sid,row['fingerprint'],state.sequence),),max_total_bytes=_upstream_byte_limit(root,external=external));source_data.update(values)
    # Validate all inputs before materializing. Existing paths and partial failures
    # are never overwritten on retry; recovery is explicit.
    _validate_upstream_budget(root,source_data,external=external)
    navigation_links(body.get('evidence_links',[]),profile_row(root)['obligations'],source_data,strategy=body['strategy'])
    if metadata_pin is not None:
        require(sha(legacy.read(target/'.devpilot/project.yaml',65536))==metadata_pin,'E_INTAKE_METADATA_DRIFT')
    for p,raw in planned:
        for parent in (p.parent,p.parent.parent):
            if parent.exists() or parent.is_symlink():_physical_d_path(parent)
        p.parent.mkdir(parents=True,exist_ok=True);_physical_d_path(p.parent)
        if not p.exists():legacy._write_new(p,raw)
        else:require(legacy.read(p)==raw,'E_SOURCE_EXISTS_NO_OVERWRITE')
    if rows:
        repo.save(replace(state,sequence=state.sequence+1,artifacts=state.artifacts+tuple(rows),source_fingerprints=state.source_fingerprints+tuple(fps)),expected_sequence=state.sequence);state=repo.load(ws)
    return state,records,source_data,ids

def configure(service,principal,session,body,*,expected_binding=None):
    require(legacy._LOCK.acquire(blocking=False),'E_CYCLE_RUNNING')
    try:return _configure(service,principal,session,body,expected_binding=expected_binding)
    finally:legacy._LOCK.release()

def _configure(service,principal,session,body,*,expected_binding=None,successor=False):
    root,ws,target,rr,rc,r=scope(service,principal,session)
    act_path,db,result=paths(root,ws);require(successor or (not result.exists() and (selected_target() is not None or not db.exists())),'E_EXISTING_JOB_NO_REPLACE')
    body=validate_policy(body,root,project_cap=_successor_project_cap(root,ws,act_path,db) if selected_target() else None)
    if selected_target() and db.exists():DurableAuthoringBudget(db,workspace=ws,cap=body['cap_micro_usd'],read_only=True)
    old_raw=None
    if act_path.exists():
        require(expected_binding is not None,'E_EXISTING_JOB_NO_REPLACE')
        old_raw=legacy.read(act_path,65536);prior=strict_json(old_raw)
        require(expected_binding==sha(old_raw),'E_ACT_STALE')
        if selected_target() and db.exists() and not successor:
            view=DurableAuthoringBudget(db,workspace=ws,cap=body['cap_micro_usd'],read_only=True).view()
            require(not DurableAuthoringBudget(db,workspace=ws,cap=body['cap_micro_usd'],read_only=True).has_binding(sha(old_raw)),'E_EXISTING_JOB_NO_REPLACE')
        require(prior['actor_id']==principal.actor_id and prior['workspace_id']==ws and prior['root']==str(root) and prior['target']==str(target),'E_ACT_DRIFT')
        # New explicit consent may supersede an unspent act after a confirmed
        # source successor. A ledger/result can never be rebound this way.
        # Explicit successor authorization, not an in-place repair. Validate
        # current sources and permissions below; old bytes and markers persist.
    else:require(expected_binding is None,'E_ACT_STALE')
    state,records,source_data,ids=_configure_sources(root,ws,target,rr,r,principal,body,external=True)
    a={'schema':SCHEMA,'root':str(root),'target':str(target),'workspace_id':ws,'actor_id':principal.actor_id,'created_at':int(time.time()),'expires_at':int(time.time())+86400,'registry_sha256':sha(rr),'bootstrap_sha256':sha(rc),'authority_pins':{p:sha(legacy.read(root/p)) for p in legacy.REQUIRED_PINS},'source_state_sequence':state.sequence,'sources':records,'evidence_links':body.get('evidence_links',[]),'strategy':body['strategy'],'author_model':body['author'],'evaluator_model':body['evaluator'],'refiner_model':body.get('refiner',body['author']) if body['refinement'] else None,'budget_advisory':body.get('budget_advisory',False),'mode':body['mode'],'secondary_evaluator':body.get('secondary_evaluator'),'refinement':body['refinement'],'cap_micro_usd':body['cap_micro_usd'],'external_http':True,'source_write':False,'data_class':DATA_CLASS,'models':{k:v[0] for k,v in MODELS.items()},'price_ref':NATIVE_PRICE_REF}
    from devpilot_core.workspace.runtime_project_context import workspace_authority_binding
    a['workspace_binding']=workspace_authority_binding(root,target,ws,rr)
    descriptor=selected_target(root,ws)
    if descriptor:
        a['artifact_key']=descriptor['artifact_key'];a['artifact_binding_sha256']=descriptor['binding_sha256']
        a['artifact_descriptor']={k:v for k,v in descriptor.items() if k not in ('root','label','binding_sha256')}
        a['cycle_revision']=(strict_json(old_raw).get('cycle_revision',0)+1) if old_raw else 1
        a['response_safety_contract']='IE-E-RESPONSE-SAFETY/1'
        from devpilot_core.modeling.authoring_capacity_profile import profile,profile_hash,descriptor_pin
        cap_profile=profile(root,a['artifact_key'])
        if cap_profile:
            require(a['artifact_binding_sha256']==descriptor_pin(cap_profile,a['artifact_key']),'E_CAPACITY_PROFILE_DESCRIPTOR_DRIFT')
            a['technical_capacity_sha256']=profile_hash(cap_profile)
        if (body['refinement'] or cap_profile) and body['mode']==engine.SINGLE:a['phase_reservation_contract']='IE-E-PHASE-RESERVATION/1'

    snapshot_reader=AuthoringAuthorityReader(root,authority_pins={p:sha(legacy.read(root/p)) for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(rr),runtime_workspace_root=target)
    source_snapshot,_=snapshot_reader._authorize_sources_snapshot(principal,ws,tuple(SourceRequest(ws,sid,records[sid]['sha256'],state.sequence) for sid in ids),max_total_bytes=_upstream_byte_limit(root,external=True))
    a['source_snapshot']=source_snapshot
    a['model_binding_version']=2
    selected=dict(_role_providers(root,body['author'],body['evaluator'],body['refinement'],mode=body['mode'],secondary=body.get('secondary_evaluator'),refiner_model=body.get('refiner')))
    a['models']={provider:MODELS[provider][0] for provider in set(selected.values())}
    from devpilot_core.modeling.authoring_role_binding import role_fingerprint
    a['role_binding_fingerprints']={role:role_fingerprint(provider) for role,provider in selected.items()}
    from .model_gateway_settings_service import ModelGatewaySettingsService
    from devpilot_core.modeling.authoring_role_binding import resolved_route
    catalogue=ModelGatewaySettingsService(root).catalog.payload
    mids=set(a['models'].values());providers={r['provider_id'] for r in catalogue['models'] if r['model_id'] in mids}
    retained={'models':[r for r in catalogue['models'] if r['model_id'] in mids], 'providers':[r for r in catalogue['providers'] if r['provider_id'] in providers], 'access_routes':[r for r in catalogue['access_routes'] if r['model_id'] in mids], 'role_authorities':[]}
    authority_fields={'model_id','model_version','provider_id','transport','access_route','endpoint','roles','secret_ref','price_ref','price','context_tokens','max_input_tokens','max_output_tokens','authority_ref','authority_sha256'}
    for provider in sorted(set(selected.values())):
        route=resolved_route(provider)
        if route:retained['role_authorities'].append({k:v for k,v in route.items() if k in authority_fields})
    a['gateway_snapshot']={'bundle':retained,'sha256':digest(retained),'purpose':'AUDIT_AND_RECONCILIATION_ONLY_NO_DISPATCH_GRANT'}
    from devpilot_core.modeling.authoring_role_binding import mode_policy
    material=mode_policy(root,ws,body['mode'],strict_json(legacy.read(root/legacy.POLICY))['authoring_e_staging'],binding=a).get('limited_authority')
    if material and 'model_roles' in material['proof']:
        a['limited_authority_sha256']=material['sha256']
        a['expires_at']=min(a['expires_at'],material['proof']['expires_at'])
    a['consent']={'confirmed':True,'decision':'OWNER_EXPLICIT','at':a['created_at'],'expires_at':a['expires_at']}
    if old_raw is not None:
        a['prior_binding']=sha(old_raw)
        a['migration']={'from_schema':strict_json(old_raw)['schema'],'to_schema':SCHEMA,'automatic':False,'prior_sha256':sha(old_raw)}
    if old_raw is None:legacy._write_new(act_path,canonical(a))
    else:
        # Unspent policy revisions are immutable audit records; do not renew
        # grants tied to attempts or mutate frozen sources. Atomic replacement.
        old_path=act_path.with_name('act-'+sha(old_raw)+'.json')
        if old_path.exists():require(legacy.read(old_path)==old_raw,'E_POLICY_ARCHIVE_DRIFT')
        else:legacy._write_new(old_path,old_raw)
        import tempfile
        fd,tmp=tempfile.mkstemp(prefix='.act-',dir=act_path.parent)
        try:
            with os.fdopen(fd,'wb') as f:f.write(canonical(a));f.flush();os.fsync(f.fileno())
            require((successor or not result.exists() and (selected_target() is not None or not db.exists())) and legacy.read(act_path)==old_raw,'E_EXISTING_JOB_NO_REPLACE');os.replace(tmp,act_path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    return project(service,principal,session)

def _prepare_context(root,ws,target,rr,a,h,principal,*,allow_audit_source_additions=False):
    reader=AuthoringAuthorityReader(root,authority_pins={p:a['authority_pins'][p] for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(rr),runtime_workspace_root=target)
    state=reader.repository.load(ws);require(state.sequence==a['source_state_sequence'] or ((allow_audit_source_additions or 'source_snapshot' in a) and state.sequence>=a['source_state_sequence']),'E_SOURCE_STATE_DRIFT')
    if 'source_snapshot' in a:reader._unchanged_source_revision=(a['source_snapshot'],a['source_state_sequence'])
    deps=dependencies(root);ids=tuple(x['artifact_type'] for x in deps['required_upstream']);require(set(ids)==set(a['sources']),'E_SOURCE_SET')
    for dep in deps['required_upstream']:
        sid=dep['artifact_type'];matches=[x for x in state.artifacts if x.get('artifact_id')==sid];require(len(matches)==1 and matches[0].get('authority_rank',0)>=dep['min_authority_rank'] and matches[0].get('lifecycle')==dep['required_lifecycle'] and matches[0].get('namespace')==dep['namespace'] and matches[0].get('source_ref')==a['sources'][sid]['source_ref'],'E_DEPENDENCY_AUTHORITY')
    requests=tuple(SourceRequest(ws,sid,a['sources'][sid]['sha256'],state.sequence) for sid in ids)
    external=a['schema']!='IE-D-WORKSPACE/1'
    meta,sources=reader._authorize_sources_snapshot(principal,ws,requests,max_total_bytes=_upstream_byte_limit(root,external=external))
    _validate_upstream_budget(root,sources,external=external)
    row=profile_row(root)
    key=ArtifactKey(**a['artifact_key']) if selected_target() else ArtifactKey(ws,'product-vision',row['stage'],'pv-'+h[:24]);profile=ArtifactProfileRegistry(root).resolve_authoring(key,catalog_sha256=a['authority_pins'][legacy.PROFILE],profile_version=row['profile_version'],rubric_version=row['rubric']['version'],enabled=True)
    # Do not manufacture semantic links. Full sources are present; unknown
    # facet relevance stays explicit and Q2 must determine semantic sufficiency.
    links,facets=navigation_links(a.get('evidence_links',[]),profile.obligations,sources,strategy=a['strategy'])
    brief=TaskBrief('authoring-'+h[:24] if selected_target() else 'pv-'+h[:24],AuthoringIntent(semantic_type(),'CREATE_NEW_DOCUMENT',profile.obligations,('No inventar aprobaciones, métricas, costos ni hechos no documentados.',)+(('No incluyas credenciales ni valores secretos, reales o de ejemplo; describe requisitos de seguridad sin valores de acceso.',) if a.get('response_safety_contract')=='IE-E-RESPONSE-SAFETY/1' else ()),profile.profile_version),('Redactar '+selected_target()['label']+' del proyecto activo') if selected_target() else 'Redactar Product Vision profesional del proyecto activo','Owner',('Distinguir hechos, propuestas y decisiones pendientes.','No confundir etiquetas internas del contexto con contenido del documento. Usa referencias físicas [[source-id:L1]] con el ID y línea reales.'),ids,facets,('OWNER-DECISIONS-PENDING',))
    if selected_target() and selected_target().get('dependency_contract_sha256'):
        from .pre_code_blocks import stage_contract
        block_spec,contract_row=stage_contract(root,stage_id())
        if block_spec and block_spec['block']=='I04':
            from dataclasses import replace
            brief=replace(brief,intent=replace(brief.intent,forbidden_assumptions=brief.intent.forbidden_assumptions+('I04_STAGING_CONTRACT/1: las instrucciones documentales no conceden autoridad de envío ni de decisión empresarial.',)+tuple(contract_row['instructions'])))
    block=bool(selected_target() and selected_target().get('dependency_contract_sha256'))
    ctx=ContextPackV2Builder(root).build_authoring(authority=reader,principal=principal,key=key,binding=ProfileBinding(profile.catalog_sha256,profile.profile_version,profile.rubric_version),brief=brief,requests=requests,links=links,budget=ContextBudgetPlan(300000 if block else 100000,75000 if block else 6000 if a['schema']=='IE-D-WORKSPACE/1' else 50000,2000 if a['schema']=='IE-D-WORKSPACE/1' else engine.AUTHOR_CAP,h),enabled=True)
    return ctx,meta

def prepare(service,principal,session,*,allow_expired=False,allow_audit_source_additions=False):
    root,ws,target,rr,rc,_=scope(service,principal,session);act_path,_,_=paths(root,ws)
    raw=legacy.read(act_path,65536);a=strict_json(raw);h=sha(raw)
    validate_artifact_act(a)
    configuration_options(root) # resolve current exact model identities before validating the act
    require(a['schema'] in (SCHEMA,'IE-E-WORKSPACE/1') and a['root']==str(root) and a['target']==str(target) and a['workspace_id']==ws and a['actor_id']==principal.actor_id and a['bootstrap_sha256']==sha(rc) and a['mode'] in (engine.SINGLE,'DUAL') and a['data_class']==DATA_CLASS and (a['models']=={k:MODELS[k][0] for k in a['models']} if a.get('model_binding_version')==2 else a['models']=={k:v[0] for k,v in MODELS.items()}) and a['price_ref'] in (PRICE_REF,NATIVE_PRICE_REF) and a['external_http'] is True and a['source_write'] is False,'E_AUTHORITY_DRIFT')
    from devpilot_core.workspace.runtime_project_context import workspace_authority_binding
    if a['schema']==SCHEMA:
        require(a.get('workspace_binding')==workspace_authority_binding(root,target,ws,rr),'E_WORKSPACE_REGISTRATION_DRIFT')
    else:require(a['registry_sha256']==sha(rr),'E_RECONFIRM_REQUIRED_LEGACY_REGISTRY')
    from devpilot_core.modeling.authoring_continuation_scope import effective_expiry
    expiry=effective_expiry(root,a,h)
    duration=a['expires_at']-a['created_at']
    require(a['created_at']<=time.time() and (0<duration<=86400 if a.get('limited_authority_sha256') else duration==86400) and (allow_expired or time.time()<expiry),'E_ACT_EXPIRED')
    require(set(a['authority_pins'])==set(legacy.REQUIRED_PINS) and all(sha(legacy.read(root/p))==v for p,v in a['authority_pins'].items()),'E_AUTHORITY_DRIFT')
    ctx,meta=_prepare_context(root,ws,target,rr,a,h,principal,allow_audit_source_additions=allow_audit_source_additions)
    roles=_role_providers(root,a.get('author_model',MODELS['openai'][0]),a.get('evaluator_model',MODELS['anthropic'][0]),a['refinement'],mode=a['mode'],secondary=a.get('secondary_evaluator'),refiner_model=a.get('refiner_model'))
    if 'role_binding_fingerprints' in a:
        from devpilot_core.modeling.authoring_role_binding import role_fingerprint
        require(a['role_binding_fingerprints']=={role:role_fingerprint(provider) for role,provider in roles},'E_MODEL_ROLE_BINDING_DRIFT_RECONFIRM_REQUIRED')
    revoked=consent_revoked(act_path,h)
    require(allow_expired or not revoked,'E_CONSENT_REVOKED')
    return a,h,ctx,EAuthorization(ws,meta['source_set_sha256'],h,tuple(roles),expiry,DATA_CLASS,not revoked,price_ref=a['price_ref'])

def _role_providers(root,author_model,evaluator_model,refinement,*,mode=engine.SINGLE,secondary=None,refiner_model=None):
    """Resolve exact role assignment from the pinned server policy; never widen it."""
    opts=configuration_options(root)['models']
    author=next((m for m in opts if m['id']==author_model and m['author_eligible']),None)
    judge=next((m for m in opts if m['id']==evaluator_model and m['evaluator_eligible']),None)
    from devpilot_core.modeling.authoring_role_binding import independent_models
    require(author and judge and independent_models(author['provider'],judge['provider']),'E_ROLE_NOT_ELIGIBLE')
    roles=[('AUTHOR',author['provider']),('EVALUATOR_PRIMARY',judge['provider'])]
    if refinement:
        require(mode==engine.SINGLE or not any(m.get('pilot_refinement_pending') for m in (author,judge)),'E_ROLE_PILOT_SINGLE_ONLY')
        refiner=next((m for m in opts if m['id']==(refiner_model or author_model) and m['refiner_eligible']),None)
        require(refiner and judge['reeval_eligible'] and independent_models(refiner['provider'],judge['provider']),'E_REFINEMENT_ROLE_NOT_ELIGIBLE')
        roles.extend([('REFINER',refiner['provider']),('REEVAL_PRIMARY',judge['provider'])])
    else:require(refiner_model is None,'E_REFINER_WITHOUT_REFINEMENT')
    if mode=='DUAL':
        second=next((m for m in opts if m['id']==secondary and m.get('secondary_eligible')),None)
        from devpilot_core.modeling.authoring_role_binding import canonical_model
        require(second and len({canonical_model(m['provider']) for m in (author,judge,second)})==3,'E_DUAL_THREE_DISTINCT_MODELS_REQUIRED')
        roles.append(('EVALUATOR_SECONDARY',second['provider']))
        if refinement:
            require(independent_models(refiner['provider'],second['provider']),'E_REFINEMENT_ROLE_NOT_ELIGIBLE')
            require(second.get('secondary_reeval_eligible'),'E_REFINEMENT_ROLE_NOT_ELIGIBLE')
            roles.append(('REEVAL_SECONDARY',second['provider']))
    else:require(secondary is None,'E_ROLE_NOT_ELIGIBLE')
    return roles

def configuration_options(root):
    if selected_target() is not None:return _configuration_options(root)
    from .ui_workspace_context import UiWorkspaceContextResolver
    from .pre_code_catalog import PreCodeCatalog,SUCCESSOR_SCHEMA
    from devpilot_core.modeling.authoring_role_binding import ARTIFACT_SCOPE
    context=UiWorkspaceContextResolver(root).resolve()
    if not context.valid:return _configuration_options(root)
    ws=context.active_workspace_id;catalogs=PreCodeCatalog(root)
    path=Path(root)/'outputs/pre_code_wizard/gsdlc_05_e'/ws/'state.json'
    state=strict_json(legacy.read(path,8_000_000)) if path.is_file() else {}
    selection=state.get('catalog_selection') if state else catalogs.bootstrap_selection(ws,context.active_workspace_root)
    catalog=catalogs.effective(catalogs.load(selection),ws)
    if catalog['schema_id']!=SUCCESSOR_SCHEMA:return _configuration_options(root)
    stage=next((s for s in sorted(catalog['stages'],key=lambda r:r['order']) if state.get('stages',{}).get(s['stage_id'],{}).get('status')!='FROZEN'),None)
    if not stage or 'IE_E' not in stage.get('allowed_modes',[]):return {'models':[],'evaluation_modes':[],'reason':'FAMILY_EXTENSION_NOT_ENABLED','token_policy_loaded':True,'normal_gateway_constructed':True}
    target=_descriptor(root,ws,stage,selection);token=_TARGET.set(target);roles=ARTIFACT_SCOPE.set(target)
    try:return _configuration_options(root)
    finally:_TARGET.reset(token);ARTIFACT_SCOPE.reset(roles)

def _configuration_options(root):
    """Display capability and authorization separately, without resolving secret values."""
    policy=strict_json(legacy.read(root/legacy.POLICY))['authoring_e_staging']
    from devpilot_core.application.model_gateway_settings_service import ModelGatewaySettingsService
    gateway=ModelGatewaySettingsService(root)
    model_rows={r['model_id']:r for r in gateway.catalog.payload['models']}
    from devpilot_core.modeling.authoring_role_binding import resolve_catalogue
    dynamic,denied=resolve_catalogue(root,gateway.catalog,policy)
    active=strict_json(legacy.read(root/legacy.REG)).get('active_workspace_id') if (root/legacy.REG).is_file() else ''
    entries=[]
    for provider,row in policy.get('providers',{}).items():
        if provider not in MODELS.base:continue
        model=MODELS[provider]
        matches=row.get('model')==model[0] and row.get('model') in model_rows and model_rows[row['model']].get('model_version') is None and any(r.external_api and r.model_id==row['model'] for r in (gateway.catalog.access_route(x['access_route_id']) for x in gateway.catalog.payload['access_routes']))
        if selected_target():
            # Preserve discovery of the exact historical technical route; a
            # successor may only execute with independently scoped role proof.
            route=gateway.catalog.access_route(row['access_route']) if row.get('access_route') in {r['access_route_id'] for r in gateway.catalog.payload['access_routes']} else None
            configured=bool(route and route.external_api and route.model_id==model[0] and route.provider_id==provider and row.get('model')==model[0] and row.get('endpoint')=='https://'+model[1]+model[2])
            if configured and not any(r['provider_id']==provider and r['model_id']==model[0] and r['access_route']==row['access_route'] for r in dynamic.values()):
                entries.append({'id':model[0],'provider':provider,'provider_id':provider,
                    'historical_route':row['access_route'],'access_route':row['access_route'],'configured_roles':list(row.get('roles',[])),
                    'author_eligible':False,'evaluator_eligible':False,'refiner_eligible':False,'reeval_eligible':False,
                    'secondary_eligible':False,'secondary_reeval_eligible':False,
                    'credential_present':bool(os.environ.get(model[3],'').strip()) and not any(c.isspace() for c in os.environ.get(model[3],'')),
                    'eligibility_reason':'E_ARTIFACT_COMPETENCE_EVIDENCE_REQUIRED'})
            continue
        entries.append({'id':model[0],'provider':provider,
                        'author_eligible':matches and 'AUTHOR' in row.get('roles',[]),
                        'evaluator_eligible':matches and 'EVALUATOR_PRIMARY' in row.get('roles',[]),
                        'refiner_eligible':matches and 'REFINER' in row.get('roles',[]),
                        'reeval_eligible':matches and 'REEVAL_PRIMARY' in row.get('roles',[]),
                        'secondary_eligible':matches and 'EVALUATOR_SECONDARY' in row.get('roles',[]),
                        'secondary_reeval_eligible':matches and 'REEVAL_SECONDARY' in row.get('roles',[]),
                        'credential_present':bool(os.environ.get(model[3],'').strip()) and not any(c.isspace() for c in os.environ.get(model[3],''))})
    for key,route in dynamic.items():
        scoped=active in route['proof'].get('workspace_ids',[]) or route['proof'].get('all_owner_workspaces') is True
        roles=route['roles'] if scoped and DATA_CLASS in route['proof'].get('data_classes',[]) and (selected_target() is not None or 'product-vision' in route['proof']['artifact_types']) else []
        entries.append({'id':key,'provider':key,'provider_id':route['provider_id'],'model_id':route['model_id'],'access_route':route['access_route'],
            'model_version':route['model_version'],'canonical_model_id':route['canonical_model_id'],'display_name':route['model_id']+' / '+route['model_version'],
            'author_eligible':'AUTHOR' in roles,'evaluator_eligible':'EVALUATOR_PRIMARY' in roles,
            'refiner_eligible':'REFINER' in roles,'reeval_eligible':'REEVAL_PRIMARY' in roles,
            'secondary_eligible':'EVALUATOR_SECONDARY' in roles,'secondary_reeval_eligible':'REEVAL_SECONDARY' in roles,
            'credential_present':bool(os.environ.get(route['secret_ref'])),'secret_reference':route['secret_ref'],
            'price_ref':route['price_ref'],'cost':route['price'],'competence_evidence_sha256':route['proof_sha256'],
            'pilot_refinement_pending':route['proof'].get('material_qualification_pending') is True,
            'eligibility_reason':'Autoridad por modelo/version/rol y evidencia server-side verificadas.' if roles else 'E_ROLE_AUTHORITY_WORKSPACE_OR_DATA_CLASS_DENIED'})
    for entry in entries:
        if entry['id'] in dynamic:continue
        metadata=model_rows.get(entry['id'],{})
        entry.update({'canonical_model_id':metadata.get('canonical_model_id',entry['id']),'model_id':entry['id'],'provider_id':metadata.get('provider_id',entry['provider']),'capabilities':metadata.get('capabilities',{}),'context_window':metadata.get('context_window'),
            'cost':metadata.get('cost',{}),'freshness':metadata.get('freshness','unknown'),
            'evidence_refs':metadata.get('evidence_refs',[]),'price_ref':NATIVE_PRICE_REF,
            'eligibility_reason':entry.get('eligibility_reason','Autorización por rol comprobada contra política server-side; la credencial no concede permisos.')})
    for mid,row in model_rows.items():
        if row.get('model_class')!='professional-authoring-e-pilot' and not any(r.get('external_api') is True and r.get('model_id')==mid and r.get('locality')=='remote' for r in gateway.catalog.payload['access_routes']):continue
        if any(e['id']==mid or e.get('model_id')==mid for e in entries):continue
        entries.append({'id':mid,'provider':row.get('provider_id'),'author_eligible':False,'evaluator_eligible':False,
            'refiner_eligible':False,'reeval_eligible':False,'credential_present':False,'capabilities':row.get('capabilities',{}),
            'cost':row.get('cost',{}),'context_window':row.get('context_window'),'freshness':row.get('freshness','unknown'),
            'evidence_refs':row.get('evidence_refs',[]),'eligibility_reason':'E_TRANSPORT_OR_ROLE_NOT_AUTHORIZED'})
    for entry in entries:
        if not entry['author_eligible'] and not entry['evaluator_eligible'] and not entry.get('secondary_eligible'):
            failure=next((r for r in denied if r['id']==entry['id']),None)
            if failure:entry['eligibility_reason']=failure['reason']
    from devpilot_core.modeling.authoring_role_binding import mode_policy
    active=strict_json(legacy.read(root/legacy.REG)).get('active_workspace_id') if (root/legacy.REG).is_file() else ''
    effective=mode_policy(root,active,engine.SINGLE,policy)
    from devpilot_core.modeling.external_catalogue import load as load_external,technical_routes
    config=load_external(root)
    return {'models':entries,'workspace_id':active,'semantic_type':semantic_type(),'technical_routes':technical_routes(root,config['bundle']),'workspace_preferences':config['bundle'].get('workspace_preferences',{}).get(active) if selected_target() else None,'denied_authorities':denied,'catalog_sha256':sha(legacy.read(root/'.devpilot/modeling/model_capability_catalog.json')),
        'token_policy_loaded':True,'normal_gateway_constructed':True,'effective_mode_policy':effective,'evaluation_modes':[
        {'id':engine.SINGLE,'eligible':effective['allowed'],'reason':'Piloto operacional no calibrado' if effective['allowed'] else 'I01 requiere DUAL material o adjudicación explícita de alcance; no hay downgrade'},
        {'id':'DUAL','eligible':any(a['id']!=b['id'] and a['id']!=c['id'] and b['id']!=c['id'] for a in entries if a['author_eligible'] for b in entries if b['evaluator_eligible'] for c in entries if c.get('secondary_eligible')),'reason':'Requiere tres identidades distintas y segundo evaluador autorizado; no hay downgrade'},
        {'id':'SINGLE_CALIBRATED','eligible':False,'reason':'Calibración no acreditada'}]}

def bound_attempts(ctx,auth,a,ledger):
    roles=dict(auth.role_providers)
    _,caps=engine.plan(ctx,root=Path(a['root']),strategy=a['strategy'],refinement=a['refinement'],author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],mode=a['mode'],secondary_provider=roles.get('EVALUATOR_SECONDARY'),refiner_provider=roles.get('REFINER'),phased=bool(a.get('phase_reservation_contract')))
    cycle=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':sha(ctx.common),'strategy':a['strategy'],'refinement':a['refinement'],'caps':caps})
    rows=[r for r in ledger.view()['attempts'] if r['cycle']==cycle] if ledger else []
    if ledger:
        cycles={r['cycle'] for r in ledger.view()['attempts']}
        for c in cycles:
            job=ledger.job_view(c);extra=(job.get('pins') or {}).get('same_raw')
            linked=extra and extra['parent_cycle']==cycle and c==digest({'parent_cycle':cycle,'same_raw_decision_sha256':extra['decision_sha256']})
            require(c==cycle or job['binding']!=auth.binding_sha256 or linked,'E_EXISTING_CYCLE_DRIFT')
    if rows and a.get('phase_reservation_contract'):
        phase=ledger.phase_state(cycle);plan=phase['PHASE_PLAN'];by={x['role']:x for x in rows}
        require(plan and plan['caps']==caps and plan['binding']==auth.binding_sha256 and plan['authority']==a.get('limited_authority_sha256'),'E_PHASE_PLAN_DRIFT')
        require({'AUTHOR','EVALUATOR_PRIMARY'}<=set(by)<=set(caps) and all(by[k]['cap_micro_usd']==caps[k] for k in ('AUTHOR','EVALUATOR_PRIMARY')),'E_EXISTING_CYCLE_DRIFT')
        for role in set(by)-{'AUTHOR','EVALUATOR_PRIMARY'}:
            event=phase['PHASE_REQUEST_'+role];require(event and by[role]['cap_micro_usd']==event['cost_upper_micro_usd']<=caps[role] and by[role]['request_sha256'] in (None,event['request_sha256']),'E_PHASE_REQUEST_DRIFT')
    else:require(not rows or (len(rows)==len(caps) and {x['role']:x['cap_micro_usd'] for x in rows}==caps and all(x['cycle']==cycle for x in rows)),'E_EXISTING_CYCLE_DRIFT')
    return rows

PHASE_CAPACITY_BLOCKS = frozenset(('E_PHASE_INPUT_RESERVE','E_PHASE_AGGREGATE_TOKEN_CAP','E_PHASE_SUPPLEMENTAL_BUDGET'))

def resumable_job(root,a,ctx,auth,ledger,result):
    """Replay exact reconciled receipts and continue only undispatched stages.

    All wire/request bindings are checked again by the common engine. Unknown,
    partial or dispatched-without-receipt attempts never become retryable.
    """
    if ledger is None:return None
    phased=bool(a.get('phase_reservation_contract'))
    resumable_statuses=('E_REVIEW_OR_RECONCILIATION_REQUIRED','E_REFINEMENT_CONFIRM_REQUIRED','E_PROVIDER_TRANSPORT_BLOCK','E_BILLING_RECONCILIATION_REQUIRED') if phased else ('E_REVIEW_OR_RECONCILIATION_REQUIRED',)
    if result is not None and (result.get('status') not in resumable_statuses or result.get('diagnostic') in PHASE_CAPACITY_BLOCKS or str(result.get('diagnostic','')).startswith(('E_LOCATOR_REVIEW_','E_REFINEMENT_','E_CHILD_Q1_'))):return None
    roles=dict(auth.role_providers);req,caps=engine.plan(ctx,root=Path(a['root']),strategy=a['strategy'],refinement=a['refinement'],author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],mode=a['mode'],secondary_provider=roles.get('EVALUATOR_SECONDARY'),refiner_provider=roles.get('REFINER'),phased=bool(a.get('phase_reservation_contract')))
    cycle=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':sha(ctx.common),'strategy':a['strategy'],'refinement':a['refinement'],'caps':caps})
    rows=[r for r in ledger.view()['attempts'] if r['cycle']==cycle]
    if phased:
        rows=bound_attempts(ctx,auth,a,ledger)
        if not rows:return None
    elif len(rows)!=len(caps) or any(x['cycle']!=cycle or x['cap_micro_usd']!=caps.get(x['role']) for x in rows):return None
    states={x['role']:x['status'] for x in rows}
    if states.get('AUTHOR')!='SETTLED' or any(v not in ('RESERVED','SETTLED','RELEASED') for v in states.values()):return None
    if states.get('EVALUATOR_PRIMARY')=='RELEASED':return None
    from devpilot_core.modeling.authoring_e import request_fingerprint,ERequest
    stored=engine._result(ledger,cycle,'AUTHOR',request_fingerprint(req,auth))
    if stored is None or not stored[0]['complete']:return None
    raw=stored[0]['text'];q=engine.quality.q1_e(raw,ctx,completed=True,root=root)
    if not q['eligible_for_q2']:return None
    if result is not None:
        require(result.get('cycle')==cycle and result.get('raw','').encode()==raw and result.get('fidelity',{}).get('raw_sha256')==sha((result.get('child') or result.get('raw','')).encode()),'E_RESUME_RAW_DRIFT')
    packet,qreq=engine.quality.evaluation_request(raw,ctx,cycle=cycle,role='EVALUATOR_PRIMARY',provider=roles['EVALUATOR_PRIMARY'],auth=auth,stored_request=ledger.read_attempt(cycle,'EVALUATOR_PRIMARY')['request'])
    require(qreq.cap()<=caps['EVALUATOR_PRIMARY'],'E_RESUME_Q2_BUDGET')
    return cycle

def resumable_q2(root,a,ctx,auth,ledger,result):
    """Compatibility query for the original AUTHOR -> undispatched Q2 seam."""
    if ledger is None:return None
    rows=ledger.view()['attempts']
    if any(x['status']!='RESERVED' for x in rows if x['role']!='AUTHOR'):return None
    return resumable_job(root,a,ctx,auth,ledger,result)

from . import authoring_same_raw_e as same_raw

def operation_active(root,workspace):
    """Probe the existing kernel fence without acquiring mutation authority."""
    from devpilot_core.workspace.runtime_fence import runtime_fence
    try:
        if not (Path(root)/'outputs/runtime/fences'/('authoring-'+sha(workspace.encode())[:24]+'.lock')).is_file():return False
        with runtime_fence(root,name='authoring-'+sha(workspace.encode())[:24]):pass
        return False
    except RuntimeError as exc:
        if str(exc)=='WORKSPACE_BUSY_CROSS_PROCESS':return True
        raise

def reusable_authoring_selection(options):
    """Preferences are hints, never an eligibility/consent/authority grant."""
    models=options['models'];pref=options.get('workspace_preferences')
    def ident(m):return m.get('canonical_model_id',m.get('model_id',m['id']))
    def unique(route,role,exclude=None,reeval=False):
        choices=[m for m in models if m.get('access_route')==route and m.get(role) and (not reeval or m.get('reeval_eligible')) and ident(m)!=exclude]
        return choices[0] if len(choices)==1 else None
    if pref:
        a=unique(pref['author_route'],'author_eligible');j=unique(pref['evaluator_route'],'evaluator_eligible',ident(a) if a else None,reeval=pref['refinement'])
        f=unique(pref['refiner_route'],'refiner_eligible',ident(j) if j else None) if pref['refinement'] else None
        return {'author':a['id'] if a else '', 'evaluator':j['id'] if j else '', 'refiner':f['id'] if f else '', 'strategy':pref['strategy'],'refinement':pref['refinement'],'reusable_preferences':True,'preference_needs_review':not(a and j and (not pref['refinement'] or f))}
    a=next((m for m in models if m['author_eligible']),None)
    j=next((m for m in models if m['evaluator_eligible'] and (a is None or ident(m)!=ident(a))),None)
    return {'author':a['id'] if a else '', 'evaluator':j['id'] if j else ''}

def project(service,principal,session):
    base=engine.readiness_projection();ws=None
    try:
        root,ws,target,rr,rc,r=scope(service,principal,session);act,db,path=paths(root,ws)
        if operation_active(root,ws):
            h=sha(legacy.read(act,65536)) if act.exists() else None
            res=legacy._load_result(path,h) if h and path.exists() else None
            return base|{'status':'E_CYCLE_RUNNING','workspace_id':ws,'binding_sha256':h,'result':res,'configuration_read_only':True,'allowed_actions':[],'next_action':'Operación en curso. Consulta el estado persistido; no reenvíes ni cambies la configuración. Recovery conserva cancelación y conciliación.'}
        options=configuration_options(root)
        base=base|{'configuration_options':options}|reusable_authoring_selection(options)
        if selected_target():
            project_cap,cap_locked=_successor_project_cap(root,ws,act,db)
            base=base|{'project_budget_cap_micro_usd':project_cap,'project_budget_cap_locked':cap_locked}
        if not act.exists():
            state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
            ids=[x['artifact_type'] for x in dependencies(root)['required_upstream']];existing={x.get('artifact_id') for x in state.artifacts}
            if selected_target():
                plan=_configuration_source_plan(root,ws,target,rr,r,principal,state,external=True)
                return base|_configuration_source_projection(plan)|{'status':'CONFIGURE_E','allowed_actions':[] if plan['blocked'] else ['configure'],'obligations':profile_row(root)['obligations'],'workspace_id':ws,'next_action':'Fuentes del intake recuperadas sin escritura. Completa sólo hechos materiales pendientes; guardar confirma el alcance, no llama a modelos.'}
            return base|{'status':'CONFIGURE_E','allowed_actions':['configure'],'required_sources':[x for x in ids if x not in existing],'source_ids':ids,'obligations':profile_row(root)['obligations'],'business_need':parse_project_yaml_metadata(target/'.devpilot/project.yaml').get('business_need'),'workspace_id':ws,'next_action':'Confirma fuentes, política y egreso desde la UI. No se llama a modelos al guardar.'}
        a,h,ctx,auth=prepare(service,principal,session,allow_expired=True);roles=dict(auth.role_providers);author_request,caps=engine.plan(ctx,root=Path(a['root']),strategy=a['strategy'],refinement=a['refinement'],author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],mode=a['mode'],secondary_provider=roles.get('EVALUATOR_SECONDARY'),refiner_provider=roles.get('REFINER'),phased=bool(a.get('phase_reservation_contract')));res,selected=same_raw.current_result(path,h,ctx)
        _,_,ep=engine.quality.context_parts(ctx)
        confirmed_sources=[{'id':x['meta']['source_id'],'text':x['literal_source_data'],'sha256':a['sources'][x['meta']['source_id']]['sha256'],'source_ref':a['sources'][x['meta']['source_id']]['source_ref'],'state':'REGISTERED_FROZEN'} for x in ep['sources']]
        ledger=DurableAuthoringBudget(db,workspace=ws,cap=a['cap_micro_usd'],read_only=True) if db.exists() else None;budget=ledger.view() if ledger else None
        rows=bound_attempts(ctx,auth,a,ledger);uncertain=any(x['status'] in ('INTENT','UNCERTAIN','BOUNDED') for x in rows)
        cancelled=bool(rows and ledger.job_view(rows[0]['cycle'])['cancelled'])
        resume=None;preflight_error=None;preflight_report=None;destination_problem=None
        phased=bool(a.get('phase_reservation_contract'))
        projection_only=bool(rows and (not phased or len(rows)==4 or (len(rows)==2 and res is None and all(x['status']=='SETTLED' for x in rows))) and all(x['status'] in ('SETTLED','RELEASED') for x in rows))
        if not uncertain and (time.time()<a['expires_at'] or projection_only) and not path.with_name('owner_review.json').exists():
            try:resume=resumable_job(root,a,ctx,auth,ledger,res)
            except Exception as exc:preflight_error=legacy.safe_error(exc)
        projection_only=projection_only and bool(resume)
        ready=(not res or bool(resume)) and not uncertain and not preflight_error and (time.time()<a['expires_at'] or projection_only) and (auth.enabled or projection_only) and not cancelled
        if ready and not projection_only:
            try:
                destination=service.pre_code_wizard.destination_preflight(workspace_id=ws,workspace_root=target,stage_id=stage_id())
                if not destination.ok:destination_problem=_lifecycle_block_code('E_DESTINATION_PREFLIGHT_BLOCK',destination)
                require(not destination_problem,destination_problem)
                _,_,preflight_report=legacy.preflight_routes(root,a,ctx,auth,include_report=True)
            except Exception as exc:
                ready=False;preflight_report=getattr(exc,'report',None);preflight_error=str(exc) if preflight_report else legacy.safe_error(exc)
        status='CONSENT_REVOKED' if not auth.enabled and not projection_only else 'READY_RESULT_REBUILD_NO_EGRESS' if ready and projection_only else 'READY_Q2_RESUME_NO_AUTHOR' if ready and resume else res['status'] if res else ('RECONCILIATION_REQUIRED' if uncertain else 'READY_E' if ready else 'E_PREFLIGHT_BLOCK' if preflight_error else 'E_ACT_EXPIRED')
        if ready and phased and res and res.get('status')=='E_REFINEMENT_CONFIRM_REQUIRED' and not projection_only:
            status='READY_REFINEMENT_NO_AUTHOR'
            base['phase_preview']=res['phase_preview']
        if cancelled:status='JOB_CANCELLED_HOLDS_RETAINED' if uncertain else 'JOB_CANCELLED' 
        # Result and review are read-only after expiry; no new spend.
        review=None;rp=same_raw.review_path(selected)
        if rp.exists():
            review=strict_json(legacy.read(rp,65536));require(res and review['binding']==h and review['result_sha256']==digest(res) and review['candidate_sha256']==res['fidelity']['raw_sha256'],'E_REVIEW_DRIFT')
        actions=['generate'] if ready else ['review'] if res and res.get('raw') and not review else []
        if not res and not rows and (not db.exists() or selected_target() and not ledger.has_binding(h)):actions.append('reconfigure')
        rejected_author=bool(selected_target() and res and not res.get('raw') and res.get('author_receipt',{}).get('transport_error') in ('E_HTTP_STATUS_401','E_RESPONSE_SECRET_BLOCK') and any(r['role']=='AUTHOR' and r['status']=='REJECTED_HELD' for r in rows))
        if rejected_author and all(r['status'] in ('REJECTED_HELD','RELEASED') for r in rows):actions.append('new_cycle')
        elif ledger and rows and all(r['status'] in ('SETTLED','RELEASED') for r in rows):
            from devpilot_core.modeling.limited_single_authority import limited_scope_consumed
            if not a.get('limited_authority_sha256') or not limited_scope_consumed(root,ws,a['limited_authority_sha256']):actions.append('new_cycle')
        if selected_target() and res and not res.get('raw') and any(r['role']=='AUTHOR' and r['status']=='UNCERTAIN' for r in rows):
            err=res.get('author_receipt',{}).get('transport_error')
            if err=='E_HTTP_STATUS_401':actions.append('acknowledge_auth_rejection')
            elif err=='E_RESPONSE_SECRET_BLOCK' and all(r['role']=='AUTHOR' or r['status'] in ('RESERVED','RELEASED') for r in rows):actions.append('acknowledge_secret_rejection')
        if review and res['status'] in ('E_OPERATIONAL_PILOT_WITH_FINDINGS','E_DUAL_QUALITY_ACCEPTED') and budget and all(x['status'] in ('SETTLED','RELEASED') for x in rows):
            destination=service.pre_code_wizard.destination_preflight(workspace_id=ws,workspace_root=target,stage_id=stage_id())
            if destination.ok:actions.append('transfer')
            else:
                destination_problem=_lifecycle_block_code('E_DESTINATION_PREFLIGHT_BLOCK',destination)
                base['next_action']=destination_problem
        base=base|{'consent':consent_projection(act,a,h,authority_valid=True),'authority_diagnostics':diagnose_act(root,ws,target,rr,rc,a,actor_id=principal.actor_id)}
        base['configuration_read_only']=bool(rows or res or uncertain or ledger and ledger.has_binding(h)) and not rejected_author
        # Only a configured, unspent exact cycle can be proposed for a future
        # independent material act. This read never grants or renews consent.
        from devpilot_core.modeling.authoring_token_scope import block_capacity,reservation_minimum,BLOCK_CAPACITY_CONTRACT,BLOCK_REQUEST_MAX
        minimum=reservation_minimum(root,caps,phased=phased,key=a.get('artifact_key'))
        block=block_capacity(root,a.get('artifact_key'))
        capacity_block=bool(destination_problem)
        if block and not rows and not res and budget and minimum>min(budget['remaining_micro_usd'],max(0,2000000-ledger.rejected_hold_for_artifact(a['artifact_key']))):
            capacity_block=True;ready=False;status='E_PREFLIGHT_BLOCK';preflight_error='E_INSUFFICIENT_CYCLE_BUDGET';actions=[x for x in actions if x!='generate']
        if ledger and ledger.has_binding(h) and not rows:
            capacity_block=True;ready=False;status='E_PREFLIGHT_BLOCK';preflight_error='E_CYCLE_RECONCILIATION_REQUIRED';actions=[x for x in actions if x!='generate']
        if selected_target() and (semantic_type() in ('product-vision','mvp-scope') or selected_target().get('dependency_contract_sha256')) and not rows and not res and a['mode']==engine.SINGLE:
            from devpilot_core.modeling.authoring_token_scope import successor_refinement_input_upper,phase_role_input_upper,check_successor_q2_capacity,ERoutePreflightDenied,evaluation_capacity_scenarios
            future={role:(provider,engine.REFINE_CAP if role=='REFINER' else engine.EVAL_CAP) for role,provider in auth.role_providers if role!='AUTHOR'}
            inputs=phase_role_input_upper(root,author_request,future) if phased else {role:successor_refinement_input_upper(root,author_request,future) for role in future}
            forecast_plan={'roles':{role:{'input_upper':inputs[role],'output_upper':out,'cost_reserve_micro_usd':caps[role]} for role,(_,out) in future.items()}}
            # The sensitivity analysis does not enlarge a grant or block a cycle
            # because an optional larger scenario does not fit.
            base['capacity_forecast']=evaluation_capacity_scenarios(ctx,auth.role_providers,forecast_plan)
            try:check_successor_q2_capacity(ctx,tuple((role,name) for role,name in auth.role_providers if not phased or role=='EVALUATOR_PRIMARY'),forecast_plan)
            except ERoutePreflightDenied as exc:
                # Keep reconfigure available. No proposal of an inadequate material act.
                capacity_block=True;ready=False;status='E_PREFLIGHT_BLOCK';preflight_error=str(exc);preflight_report=exc.report
                actions=[x for x in actions if x!='generate']
        if selected_target() and not rows and not res and a['mode']==engine.SINGLE and 'reconfigure' in actions and not capacity_block:
            base['authority_plan']={'workspace_id':ws,'artifact_key':a['artifact_key'],'artifact_binding':a['artifact_binding_sha256'],
                'source_set_sha256':auth.source_set_sha256,'cycle_revision':a['cycle_revision']+1,'model_roles':{role:MODELS[route][0] for role,route in auth.role_providers},
                'role_binding_fingerprints':a['role_binding_fingerprints'],'source_ids':list(a['sources']),'strategy':a['strategy'],'max_refinements':int(a['refinement']),
                'max_external_dispatches':2+2*int(a['refinement']),'reserve_micro_usd':minimum,'remaining_micro_usd':min(budget['remaining_micro_usd'],max(0,2000000-ledger.rejected_hold_for_artifact(a['artifact_key']))) if budget and ledger.rejected_hold_for_artifact(a['artifact_key']) else budget['remaining_micro_usd'] if budget else a['cap_micro_usd']}
            if block:
                base['authority_plan'].update(capacity_contract=BLOCK_CAPACITY_CONTRACT,request_cost_ceiling_micro_usd=BLOCK_REQUEST_MAX,role_reserve_micro_usd=caps,initial_reserve_micro_usd=caps['AUTHOR']+caps['EVALUATOR_PRIMARY'])
                if a.get('technical_capacity_sha256'):base['authority_plan']['technical_capacity_sha256']=a['technical_capacity_sha256']
            base['authority_plan_sha256']=digest(base['authority_plan'])
        if res and ledger:
            evaluation=same_raw.preview(root,a,h,ctx,auth,ledger,legacy._load_result(path,h))
            base['same_raw_evaluation']=evaluation
            base['result_sha256']=digest(res)
            if res.get('same_raw_decision_sha256'):
                base['next_action']='Reevaluación adicional recibida. Registra una revisión nueva del dictamen; no equivale a aprobación.' if not review else 'Revisión adicional registrada. Crear DRAFT sólo si los umbrales y el servidor lo permiten; luego siguen validación y aprobación comunes.'
            if evaluation['allowed']:actions.append('reevaluate_same_raw')
            if any(x['status'] not in ('SETTLED','RELEASED','REJECTED_HELD') for x in budget['attempts']):
                actions=[x for x in actions if x not in ('review','transfer','new_cycle')]
        if res and not (res.get('child_adjudication') or res.get('adjudication',{})).get('thresholds_satisfied'):
            base['next_action']='Conserva el candidato y consulta RAW/JSON y hallazgos. No se permite crear DRAFT con calidad insuficiente; revisión observada no es aprobación. Una reevaluación del mismo RAW requiere decisión focal adicional.'
            if base.get('same_raw_evaluation'):base['next_action']=base['same_raw_evaluation']['reason']+' Conserva RAW/JSON; no se permite transferir con calidad insuficiente.'
        if res and res.get('diagnostic') in PHASE_CAPACITY_BLOCKS:
            base['next_action']='Capacidad suplementaria insuficiente ('+res['diagnostic']+'). Conserva RAW y recibos; requiere revisión de capacidad y calidad, no reintento.'
            actions=[x for x in actions if x not in ('generate','new_cycle','transfer')]
        if res and res.get('author_receipt',{}).get('transport_error'):
            err=res['author_receipt']['transport_error']
            if err=='E_RESPONSE_SECRET_BLOCK':
                status='E_RESPONSE_SECRET_REJECTED_HELD' if rejected_author else 'E_RESPONSE_SECRET_BLOCK'
                base['next_action']='SecretGuard local descartó la respuesta AUTHOR; no existe candidato evaluable. '+('Retención conservada. Prepara un nuevo ciclo independiente sólo tras revisar el incidente de seguridad.' if rejected_author else 'Revisa las fuentes y cualquier posible exposición de credenciales; conserva la evidencia y usa Cerrar intento bloqueado por seguridad. No reenvíes ni desactives SecretGuard.')
            else:
                status='E_PROVIDER_AUTH_REJECTED_HELD' if rejected_author else 'E_PROVIDER_TRANSPORT_BLOCK'
                base['next_action']='El proveedor rechazó o no completó la solicitud AUTHOR ('+str(err)+'). No existe candidato evaluable. '+('Retención conservada; prepara un nuevo ciclo con autorización nueva, sin repetir el anterior.' if rejected_author else 'Revisa credenciales y acceso del proveedor. Conserva el recibo y no reenvíes el intento.')
        elif res and res.get('transport_diagnostic'):
            base['next_action']=('Respuesta bloqueada por SecretGuard en ' if res['transport_diagnostic']=='E_RESPONSE_SECRET_BLOCK' else 'Fallo de transporte en ')+str(res.get('failed_role'))+': '+str(res['transport_diagnostic'])+'. Conserva el candidato existente y usa Recovery; no regeneres.'
        elif time.time()>=a['expires_at'] and not projection_only and not res:status='EXPIRED'
        if res and ledger and not review and not cancelled and not uncertain and auth.enabled:
            from . import authoring_reviewed_continuation as rc
            try:
                repair=rc.preview(root,a,h,ctx,auth,ledger,res)
                if repair:
                    status='READY_REVIEWED_REFINEMENT_NO_AUTHOR';ready=False;preflight_error=None;actions=['generate'];base['reviewed_refinement_plan']=repair
                    base['next_action']='Revisa las dos rectificaciones verificadas y confirma una continuación limitada a REFINER y REEVAL; conserva AUTHOR y Q2 originales.'
            except (ValueError,OSError,KeyError,TypeError) as exc:
                base['next_action']='Reparación no admisible: '+legacy.safe_error(exc)+'. Conserva candidato y recibos; no reintentes.';actions=[x for x in actions if x not in ('generate','transfer')];ready=False
        if res and not (res.get('child_adjudication') or res.get('adjudication',{})).get('thresholds_satisfied') and not base.get('reviewed_refinement_plan') and status not in ('READY_REFINEMENT_NO_AUTHOR','READY_Q2_RESUME_NO_AUTHOR','READY_RESULT_REBUILD_NO_EGRESS'):
            base['quality_disposition']='REFINEMENT_EXHAUSTED' if res.get('child_adjudication') else 'NO_AUTOMATIC_REFINEMENT'
            base['next_action']=(base.get('next_action') or '')+' No aprobar ni congelar. Si el defecto no admite reparación focal, o el hijo no supera Q2, se requiere una nueva decisión de ciclo; sin reintento automático.'
            # Ordinary replacement is a separate paid cycle, not an automatic
            # retry. Exact new authority precedes the successor form.
            if block and terminal_quality_replaceable(res) and not cancelled and rows and all(x['status'] in ('SETTLED','RELEASED') for x in rows) and all(x['status'] in ('SETTLED','RELEASED','REJECTED_HELD') for x in budget['attempts']) and not base.get('same_raw_evaluation',{}).get('allowed') and a['mode']==engine.SINGLE:
                from devpilot_core.modeling.external_catalogue import registered_scope
                from devpilot_core.modeling.limited_single_authority import limited_scope_consumed
                grant=registered_scope(root,ws,a['artifact_key']);revision=a['cycle_revision']+1
                remaining=min(budget['remaining_micro_usd'],2000000-ledger.rejected_hold_for_artifact(a['artifact_key']))
                if remaining>=minimum:
                    if grant and grant.get('cycle_revision')==revision and grant.get('source_set_sha256')==auth.source_set_sha256 and grant.get('artifact_binding')==a['artifact_binding_sha256'] and not limited_scope_consumed(root,ws,grant['single_scope_adjudication_sha256']):
                        actions=['new_cycle'];base['next_action']+=' Autorización nueva registrada: prepara el candidato sucesor con consentimiento nuevo.'
                    else:
                        actions=['authorize_quality_successor'];base['authority_plan']={'workspace_id':ws,'artifact_key':a['artifact_key'],'artifact_binding':a['artifact_binding_sha256'],'source_set_sha256':auth.source_set_sha256,'cycle_revision':revision,'model_roles':{role:MODELS[route][0] for role,route in auth.role_providers},'role_binding_fingerprints':a['role_binding_fingerprints'],'source_ids':list(a['sources']),'strategy':a['strategy'],'max_refinements':int(a['refinement']),'max_external_dispatches':2+2*int(a['refinement']),'reserve_micro_usd':minimum,'remaining_micro_usd':remaining,'capacity_contract':BLOCK_CAPACITY_CONTRACT,'request_cost_ceiling_micro_usd':BLOCK_REQUEST_MAX,'role_reserve_micro_usd':caps,'initial_reserve_micro_usd':caps['AUTHOR']+caps['EVALUATOR_PRIMARY']}
                        if a.get('technical_capacity_sha256'):base['authority_plan']['technical_capacity_sha256']=a['technical_capacity_sha256']
                        base['authority_plan_sha256']=digest(base['authority_plan']);base['next_action']+=' Si decides reemplazar el candidato, revisa y registra una nueva autorización; no se reutilizará Q2.'

        return base|{'cycle_authorized_max_micro_usd':preflight_report.get('cycle_authorized_max_micro_usd') if preflight_report and ready and preflight_report.get('all_stages_compatible') else None,'preflight_report':preflight_report,'status':status,'workspace_id':ws,'author':a.get('author_model',MODELS[roles['AUTHOR']][0]),'evaluator':a.get('evaluator_model',MODELS[roles['EVALUATOR_PRIMARY']][0]),'strategy':a['strategy'],'mode':a['mode'],'secondary_evaluator':a.get('secondary_evaluator'),'binding_sha256':h,'source_set_sha256':auth.source_set_sha256,'reserve_micro_usd':preflight_report.get('cycle_authorized_max_micro_usd',minimum) if block and ready and preflight_report else minimum if block else sum(caps.values()),'cap_micro_usd':a['cap_micro_usd'],'remaining_micro_usd':budget['remaining_micro_usd'] if budget else a['cap_micro_usd'],'refinement':a['refinement'],'refiner':a.get('refiner_model',a.get('author_model')),'budget_advisory':a.get('budget_advisory',False),'base_estimate_micro_usd':caps['AUTHOR']+caps['EVALUATOR_PRIMARY'],'budget_status':('EXISTING_RESERVATION_Q2' if resume else 'RESERVATION_READY') if ready else status,'network_enabled':ready and not projection_only,'allowed_actions':actions,'result':res,'budget':budget,'owner_review':review,'required_sources':[],'confirmed_sources':confirmed_sources,'source_ids':list(a['sources']),'obligations':profile_row(root)['obligations'],'evidence_links':a.get('evidence_links',[]),'next_action':('Continuar las etapas pendientes; no se repetirán recibos conciliados.' if resume else 'Continuar el trabajo persistido sin repetir llamadas conciliadas.' if rows else 'Configuración guardada. Puedes generar un candidato cuando hayas revisado las fuentes y la reserva.') if ready else preflight_error or base.get('next_action') or 'Consultar evidencia y revisar.'}
    except Exception as e:
        if ws and paths(service.root,ws)[0].is_file():
            try:return blocked_projection(base,service,principal,ws,str(e))
            except (OSError,ValueError,RuntimeError,KeyError):pass
        reason=legacy.safe_error(e)
        if ws and selected_target() and reason in ('CONTEXT_INSUFFICIENT: BUDGET','E_UPSTREAM_BUDGET','E_CONTEXT_CAP'):
            try:
                act_path,_,_=paths(service.root,ws)
                ids=[d['artifact_type'] for d in dependencies(service.root)['required_upstream']]
                return base|{'status':'E_PREFLIGHT_BLOCK','workspace_id':ws,'source_ids':ids,
                    'required_sources':[],'source_resolution':{'required':len(ids),'verified':0,'pending':len(ids),
                    'reason':'La admisión contextual no terminó; no significa ausencia de documentos.'},
                    'configuration_read_only':True,'allowed_actions':[],'configuration_saved':act_path.is_file(),
                    'next_action':reason}
            except (OSError,ValueError,RuntimeError,KeyError):pass
        return base|{'status':'E_PREFLIGHT_BLOCK','next_action':reason,'workspace_id':ws}

def command(service,principal,session,*,expected_binding,phase_confirmation=None):
    require(legacy._LOCK.acquire(blocking=False),'E_CYCLE_RUNNING')
    try:
        current=service.pre_code_wizard.status(effective_roles=list(service.rbac.canonical_roles(principal)),workspace_scopes=list(principal.workspace_scopes))
        require(current.ok,'E_ACTIVE_STAGE_UNAVAILABLE')
        stage=next(r for r in current.data['pre_code']['stages'] if r['stage_id']==stage_id())
        require(stage['status']=='MISSING' or stage['status']=='FROZEN' and stage.get('upstream_revalidation_required') or (stage.get('derivation') or {}).get('binding')==expected_binding,'E_EXISTING_DRAFT_ABANDON_REQUIRED_BEFORE_AUTHOR')
        a,h,ctx,auth=prepare(service,principal,session,allow_expired=True);require(h==expected_binding,'E_ACT_STALE');root=service.root;_,db,path=paths(root,auth.workspace)
        prior=legacy._load_result(path,h);ledger=DurableAuthoringBudget(db,workspace=auth.workspace,cap=a['cap_micro_usd']) if db.exists() else None
        if isinstance(phase_confirmation,dict) and phase_confirmation.get('reviewed_continuation') is True:
            from . import authoring_reviewed_continuation as rc
            require(stage['status']=='MISSING' and ledger and prior,'E_LOCATOR_REVIEW_STAGE')
            return rc.execute(service,principal,session,a,h,ctx,auth,ledger,prior,path,phase_confirmation)
        phased=bool(a.get('phase_reservation_contract'));continue_refinement=False
        if phase_confirmation is not None:
            require(phased and prior and prior.get('status')=='E_REFINEMENT_CONFIRM_REQUIRED' and phase_confirmation=={'confirmed':True,'expected_result_sha256':digest(prior),'expected_phase':prior['phase_preview']},'E_PHASE_CONFIRM_STALE')
            continue_refinement=True
        elif phased and prior and prior.get('status')=='E_REFINEMENT_CONFIRM_REQUIRED':
            # Reconstruct only when all four receipts are terminal; never use a
            # repeated initial POST as approval for a new external dispatch.
            existing=bound_attempts(ctx,auth,a,ledger)
            if len(existing)!=4 or any(row['status']!='SETTLED' for row in existing):return project(service,principal,session)
        resume=resumable_job(root,a,ctx,auth,ledger,prior) if not path.with_name('owner_review.json').exists() else None
        if prior is not None and not resume:
            if selected_target():require(prior.get('status') in ('E_OPERATIONAL_PILOT_WITH_FINDINGS','E_DUAL_QUALITY_ACCEPTED'),'E_ATTEMPT_ALREADY_RECORDED_READ_ONLY')
            return project(service,principal,session)
        current_rows=bound_attempts(ctx,auth,a,ledger)
        require(not ledger or not ledger.has_binding(auth.binding_sha256) or bool(current_rows),'E_CYCLE_RECONCILIATION_REQUIRED')
        projection_only=bool(resume and current_rows and (not phased or len(current_rows)==4 or (len(current_rows)==2 and prior is None and all(x['status']=='SETTLED' for x in current_rows))) and all(x['status'] in ('SETTLED','RELEASED') for x in current_rows))
        require(time.time()<a['expires_at'] or projection_only,'E_ACT_EXPIRED')
        if not projection_only:
            destination=service.pre_code_wizard.destination_preflight(workspace_id=auth.workspace,workspace_root=Path(a['target']),stage_id=stage_id())
            require(destination.ok,_lifecycle_block_code('E_DESTINATION_PREFLIGHT_BLOCK',destination))
            require(auth.enabled,'E_CONSENT_REVOKED');legacy.preflight_routes(root,a,ctx,auth)
        ledger=ledger or DurableAuthoringBudget(db,workspace=auth.workspace,cap=a['cap_micro_usd'])
        if selected_target():
            held=ledger.rejected_hold_for_artifact(a['artifact_key'])
            if held:
                roles=dict(auth.role_providers);_,planned=engine.plan(ctx,root=root,strategy=a['strategy'],refinement=a['refinement'],author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],mode=a['mode'],secondary_provider=roles.get('EVALUATOR_SECONDARY'),refiner_provider=roles.get('REFINER'),phased=bool(a.get('phase_reservation_contract')))
                from devpilot_core.modeling.authoring_token_scope import reservation_minimum,block_capacity
                if block_capacity(root,a.get('artifact_key')):
                    grant=legacy.LiveDispatch(service,principal,session,workspace_mode=True).limited_authority(auth)
                    require(grant and held+grant['max_micro_usd']<=2000000,'E_REJECTED_HOLD_ARTIFACT_CAP')
                else:require(held+reservation_minimum(root,planned,phased=phased,key=a.get('artifact_key'))<=2000000,'E_REJECTED_HOLD_ARTIFACT_CAP')
        require(not any(x['status'] in ('INTENT','UNCERTAIN','BOUNDED') for x in bound_attempts(ctx,auth,a,ledger)),'E_ATTEMPT_RECONCILIATION_REQUIRED')
        prior_raw=legacy.read(path,8_000_000) if prior is not None else None
        if prior_raw is not None:
            archive=path.with_name('result-'+sha(prior_raw)+'.json')
            if archive.exists():require(legacy.read(archive,8_000_000)==prior_raw,'E_RESULT_ARCHIVE_DRIFT')
            else:legacy._write_new(archive,prior_raw)
        result=engine.run(ctx,ledger,auth,root=root,strategy=a['strategy'],refinement=a['refinement'],live=legacy.LiveDispatch(service,principal,session,workspace_mode=True),reuse_author=bool(resume),mode=a['mode'],phased=phased,continue_refinement=continue_refinement,replay_only=projection_only)
        text=result.get('child') or result.get('raw','');result['fidelity']={'render_kind':'literal-text','raw_sha256':sha(text.encode()),'render_sha256':sha(text.encode()),'owner_review':'PENDING'}
        if prior_raw is not None:
            import tempfile
            result['prior_result_sha256']=digest(prior)
            fd,tmp=tempfile.mkstemp(prefix='.result-',dir=path.parent)
            try:
                with os.fdopen(fd,'wb') as f:f.write(canonical({'binding':h,'result_sha256':digest(result),'result':result}));f.flush();os.fsync(f.fileno())
                require(legacy.read(path,8_000_000)==prior_raw,'E_RESULT_DRIFT');os.replace(tmp,path)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        else:legacy._write_new(path,canonical({'binding':h,'result_sha256':digest(result),'result':result}))
        return project(service,principal,session)
    finally:legacy._LOCK.release()

def review(service,principal,session,*,expected_binding,expected_sha256,expected_result_sha256=None):
    a,h,ctx,auth=prepare(service,principal,session,allow_expired=True);require(h==expected_binding,'E_ACT_STALE');_,_,path=paths(service.root,auth.workspace);res,selected=same_raw.current_result(path,h,ctx)
    require(res and (res.get('child') or res.get('raw','')).strip() and res['fidelity']['raw_sha256']==expected_sha256,'E_REVIEW_RAW_DRIFT')
    if a.get('phase_reservation_contract'):require(res.get('status')!='E_REFINEMENT_CONFIRM_REQUIRED','E_PHASE_CONFIRM_PENDING')
    if selected.name==same_raw.RESULT_NAME:require(expected_result_sha256==digest(res),'E_REVIEW_RESULT_STALE')
    rp=same_raw.review_path(selected)
    if not rp.exists():legacy._write_new(rp,canonical({'binding':h,'candidate_sha256':expected_sha256,'result_sha256':digest(res),'actor_id':principal.actor_id,'status':'REVIEW_OBSERVED_NOT_APPROVED','timestamp':int(time.time()),'source_write_allowed':False,'model_calls':0}))
    return project(service,principal,session)


def _lifecycle_block_code(prefix,outcome):
    # Expose only the safe, stable internal finding identifier. Never include
    # document content, credentials, paths or unconstrained exception text.
    code=next((f.id for f in outcome.findings if f.severity.value in ('block','fail','error')
               and re.fullmatch(r'[A-Z0-9_]{1,80}',f.id)),None)
    return prefix+(' : '+code if code else '')


def transfer(service,principal,session,*,expected_binding,expected_sha256):
    """Transfer exact reviewed candidate into existing normal DRAFT lifecycle.
    The deterministic metadata envelope is separate from the evaluated RAW.
    No approval, apply, freeze, or provider invocation is implicit.
    """
    require(legacy._LOCK.acquire(blocking=False),'E_CYCLE_RUNNING')
    try:
        a,h,ctx,auth=prepare(service,principal,session,allow_expired=True)
        require(h==expected_binding,'E_ACT_STALE')
        _,db,path=paths(service.root,auth.workspace);res,selected=same_raw.current_result(path,h,ctx)
        require(res and res['status'] in ('E_OPERATIONAL_PILOT_WITH_FINDINGS','E_DUAL_QUALITY_ACCEPTED'),'E_QUALITY_NOT_ACCEPTED')
        verdict=res.get('child_adjudication') or res.get('adjudication') or {}
        require(verdict.get('thresholds_satisfied') is True and verdict.get('professional_full_acceptance') is False,'E_QUALITY_NOT_ACCEPTED')
        text=res.get('child') or res.get('raw','');raw_sha=sha(text.encode())
        require(text.strip() and raw_sha==expected_sha256==res['fidelity']['raw_sha256']==verdict['raw_sha256'],'E_REVIEW_RAW_DRIFT')
        review=strict_json(legacy.read(same_raw.review_path(selected),65536))
        require(review['binding']==h and review['candidate_sha256']==raw_sha and review['result_sha256']==digest(res) and review['actor_id']==principal.actor_id,'E_REVIEW_DRIFT')
        ledger=DurableAuthoringBudget(db,workspace=auth.workspace,cap=a['cap_micro_usd']);rows=bound_attempts(ctx,auth,a,ledger)
        require(bool(rows) and all(x['status'] in ('SETTLED','RELEASED') for x in rows),'E_BILLING_RECONCILIATION_REQUIRED')
        svc=service.pre_code_wizard;state=svc._load_state(auth.workspace);row=svc._stage_state(state,stage_id())
        # The evaluated body must not be changed to satisfy administrative metadata.
        # A model-supplied frontmatter is not authority for lifecycle/Owner.
        from datetime import datetime,timezone
        require(not text.startswith('---\n') and not text.startswith('---\r\n'),'E_MODEL_FRONTMATTER_REVIEW_REQUIRED')
        date=datetime.fromtimestamp(a['created_at'],timezone.utc).date().isoformat()
        prefix=('---\ntitle: "'+(selected_target()['label'] if selected_target() else 'Product Vision')+'"\ndoc_id: "'+(semantic_type().upper()+'-' if selected_target() else 'PV-')+raw_sha[:20].upper()+'"\nstatus: "draft"\nversion: "1.0.0"\nowner: "'+principal.actor_id+'"\nupdated: "'+date+'"\n---\n')
        draft_text=prefix+text;draft_sha=sha(draft_text.encode())
        require(draft_text[len(prefix):]==text,'E_ENVELOPE_BODY_DRIFT')
        receipt={'schema':'IE-E-TRANSFER/1','binding':h,'result_sha256':digest(res),'candidate_sha256':raw_sha,'draft_sha256':draft_sha,'metadata_prefix_sha256':sha(prefix.encode()),'metadata_prefix_bytes':len(prefix.encode()),'quality_scope':res['status'],'source_set_sha256':auth.source_set_sha256,'owner_approved':False}
        if selected_target():receipt.update(artifact_key=a['artifact_key'],artifact_binding_sha256=a['artifact_binding_sha256'],stage_id=stage_id(),cycle=res['cycle'],cycle_revision=a['cycle_revision'])
        if selected_target() and selected_target().get('dependency_contract_sha256'):
            receipt['dependency_contract_sha256']=selected_target()['dependency_contract_sha256'];receipt['source_pins']=a['sources']
        if row.get('status')=='FROZEN' and row.get('upstream_revalidation_required'):
            plan_source_revalidation(service,principal,session,{'stage_id':stage_id(),'content':draft_text,'confirmed':True,'reason':'Sucesor profesional con nueva evaluación completa del candidato actual.'},quality_receipt=receipt)
            return project(service,principal,session)
        if row.get('status')!='MISSING':
            require(row.get('content_sha256')==draft_sha and row.get('derivation')==receipt,'E_EXISTING_DRAFT_NO_REPLACE')
            return project(service,principal,session)
        roles=list(service.rbac.canonical_roles(principal));require(bool(roles),'E_OWNER_ROLE')
        outcome=svc.save_draft(stage_id=stage_id(),content=draft_text,mode='IMPORT',actor=principal.actor_id,actor_role=roles[0],session_principal=principal.actor_id,effective_roles=roles,workspace_scopes=list(principal.workspace_scopes),e_import_receipt=receipt)
        require(outcome.ok,_lifecycle_block_code('E_LIFECYCLE_DRAFT_BLOCK',outcome))
        require(outcome.data['stage']['content_sha256']==draft_sha,'E_LIFECYCLE_RAW_DRIFT')
        return project(service,principal,session)
    finally:legacy._LOCK.release()


def _workspace_fenced(function):
    from functools import wraps
    @wraps(function)
    def wrapped(service,*args,**kwargs):
        from devpilot_core.workspace.runtime_fence import runtime_fence
        context=service.ui_workspace_context.resolve()
        require(context.valid and context.active_workspace_id,'E_ACTIVE_WORKSPACE')
        name='authoring-'+sha(context.active_workspace_id.encode())[:24]
        # Own a kernel context handle for the synchronous operation lifetime,
        # even if a disconnected browser releases its middleware task earlier.
        with runtime_fence(service.root,name='context',independent=True):
            with runtime_fence(service.root,exclusive=True,name=name):
                return function(service,*args,**kwargs)
    return wrapped

# Revocation/cancellation intentionally remain concurrently callable: a response
# already sent may finish while the next stage is denied by its live recheck.
source_version=_workspace_fenced(source_version)
review=_workspace_fenced(review)
configure=_workspace_fenced(configure)
command=_workspace_fenced(command)
transfer=_workspace_fenced(transfer)
new_cycle=_workspace_fenced(new_cycle)
acknowledge_auth_rejection=_workspace_fenced(acknowledge_auth_rejection)
plan_source_revalidation=_workspace_fenced(plan_source_revalidation)
export_result=_workspace_fenced(export_result)
role_authority_operation=_workspace_fenced(role_authority_operation)

@_workspace_fenced
def same_raw_evaluation_operation(service,principal,session,body):
    return same_raw.execute(service,principal,session,body)

@_workspace_fenced
def historical_rebind_operation(service,principal,session,body,*,confirm=False):
    from .historical_authoring_import import rebind_history
    return rebind_history(service,principal,session,body,confirm=confirm)

@_workspace_fenced
def discrepancy_operation(service,principal,session,body,*,unblind=False):
    # Registering independent evidence advances the source sequence. This
    # read-only adjudication seam still verifies every bound input byte/path;
    # the exception is never used by dispatch or generation.
    a,h,ctx,auth=prepare(service,principal,session,allow_expired=True,allow_audit_source_additions=True)
    require(body.get('expected_binding')==h and body.get('confirmed') is True,'E_DISCREPANCY_CONFIRM_REQUIRED')
    act,db,path=paths(service.root,auth.workspace);result=legacy._load_result(path,h)
    require(result and result.get('mode')=='DUAL','E_DUAL_REPORTS_REQUIRED')
    ledger=DurableAuthoringBudget(db,workspace=auth.workspace,cap=a['cap_micro_usd'])
    rows=ledger.view(result['cycle'])['attempts'];require(all(r['status'] in ('SETTLED','RELEASED') for r in rows),'E_BILLING_RECONCILIATION_REQUIRED')
    verdict=result.get('child_adjudication') or result.get('adjudication') or {};discrepancies=verdict.get('discrepancies') or []
    record=path.with_name('discrepancy-'+digest(result)+'.json')
    if unblind:
        resolution=strict_json(legacy.read(record,65536));require(resolution['status']=='EVIDENCE_RECONCILED_NO_SCORE_CHANGE' and resolution['result_sha256']==digest(result),'E_UNBLIND_RESOLUTION_REQUIRED')
        marker=record.with_name(record.stem+'-unblind.json')
        receipt={'schema':'IE-E-UNBLIND/1','binding':h,'result_sha256':digest(result),'resolution_sha256':sha(legacy.read(record)),'actor_id':principal.actor_id,'authorized':True,'model_calls':0}
        if not marker.exists():legacy._write_new(marker,canonical(receipt))
        else:require(strict_json(legacy.read(marker))==receipt,'E_UNBLIND_RECEIPT_DRIFT')
        return {'status':'UNBLIND_AUTHORIZED','receipt':receipt,'identities':dict(auth.role_providers),'quality_status_unchanged':result['status']}
    sid=body.get('evidence_source_id');require(type(sid) is str,'E_DISCREPANCY_INDEPENDENT_EVIDENCE_REQUIRED')
    reader=AuthoringAuthorityReader(service.root,authority_pins={p:a['authority_pins'][p] for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(legacy.read(service.root/legacy.REG)),runtime_workspace_root=service.ui_workspace_context.resolve().active_workspace_root)
    state=reader.repository.load(auth.workspace);matches=[r for r in state.artifacts if r.get('artifact_id')==sid]
    require(len(matches)==1 and matches[0].get('authority_rank',0)>=80,'E_DISCREPANCY_INDEPENDENT_EVIDENCE_REQUIRED')
    meta,sources=reader._authorize_sources_snapshot(principal,auth.workspace,(SourceRequest(auth.workspace,sid,matches[0]['fingerprint'],state.sequence),),max_total_bytes=65536)
    evidence=strict_json(sources[sid]);require(evidence.get('binding')==h and evidence.get('result_sha256')==digest(result) and evidence.get('independent_reviewer') and evidence['independent_reviewer'] not in set(dict(auth.role_providers).values()),'E_DISCREPANCY_EVIDENCE_BINDING')
    require(all(v.get('thresholds_satisfied') is True for v in verdict.get('report_verdicts',{}).values()) and verdict.get('report_verdicts'),'E_DISCREPANCY_CANNOT_OVERRIDE_FAILED_REPORT')
    required={d['slot'] for d in discrepancies};resolutions=evidence.get('resolutions',[])
    require({r.get('slot') for r in resolutions}==required and all(type(r.get('reason')) is str and len(r['reason'])>=10 and r.get('quote') and (result.get('child') or result['raw']).count(r['quote'])==1 for r in resolutions),'E_DISCREPANCY_EVIDENCE_INCOMPLETE')
    receipt={'schema':'IE-E-DISCREPANCY/1','status':'EVIDENCE_RECONCILED_NO_SCORE_CHANGE','binding':h,'result_sha256':digest(result),'independent_source_set_sha256':meta['source_set_sha256'],'resolutions':resolutions,'actor_id':principal.actor_id,'model_calls':0,'quality_status_unchanged':result['status'],'owner_approved':False}
    if not record.exists():legacy._write_new(record,canonical(receipt))
    else:require(strict_json(legacy.read(record,65536))==receipt,'E_DISCREPANCY_RECEIPT_DRIFT')
    return receipt

def d_act_path(root,ws):return paths(root,ws)[0].with_name('d-act.json')

@_workspace_fenced
def configure_d(service,principal,session,body):
    root,ws,target,rr,rc,r=scope(service,principal,session)
    require(selected_target() is not None,'D_ARTIFACT_SCOPE_REQUIRED')
    require(type(body) is dict and set(body)<= {'sources','strategy'} and type(body.get('sources')) is dict and body.get('strategy','A0') in ('A0','B0-H'),'D_CONFIGURATION_INVALID')
    path=d_act_path(root,ws)
    if path.exists():return project_d(service,principal,session)
    state,records,_,ids=_configure_sources(root,ws,target,rr,r,principal,{'sources':body['sources'],'strategy':body.get('strategy','A0')})
    reader=AuthoringAuthorityReader(root,authority_pins={p:sha(legacy.read(root/p)) for p in legacy.PINS},enabled=True,runtime_registry_sha256=sha(rr),runtime_workspace_root=target)
    snapshot,_=reader._authorize_sources_snapshot(principal,ws,tuple(SourceRequest(ws,s,records[s]['sha256'],state.sequence) for s in ids),max_total_bytes=_upstream_byte_limit(root))
    descriptor=selected_target();now=int(time.time())
    from devpilot_core.workspace.runtime_project_context import workspace_authority_binding
    a={'schema':'IE-D-WORKSPACE/1','root':str(root),'workspace_id':ws,'target':str(target),'actor_id':principal.actor_id,
        'created_at':now,'expires_at':now+86400,'workspace_binding':workspace_authority_binding(root,target,ws,rr),'bootstrap_sha256':sha(rc),
        'artifact_key':descriptor['artifact_key'],'artifact_binding_sha256':descriptor['binding_sha256'],'cycle_revision':1,
        'authority_pins':{p:sha(legacy.read(root/p)) for p in legacy.REQUIRED_PINS},'source_state_sequence':state.sequence,
        'sources':records,'source_snapshot':snapshot,'strategy':body.get('strategy','A0'),'evidence_links':[],
        'external_http':False,'source_write':False,'quality_scope':'D_DIAGNOSTIC_ONLY_Q2_PENDING'}
    legacy._write_new(path,canonical(a));return project_d(service,principal,session)

def project_local(service,principal,session):
    root,ws,target,rr,_,receipt=scope(service,principal,session)
    state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
    plan=_configuration_source_plan(root,ws,target,rr,receipt,principal,state)
    pending=bool(plan['missing'] or plan['automatic'] or plan['blocked'])
    return _configuration_source_projection(plan)|{'status':'CONFIGURE_LOCAL' if pending else 'READY_LOCAL',
        'allowed_actions':[] if plan['blocked'] else ['configure'] if pending else ['generate'],
        'external_calls':0,'professional_verified':False}

@_workspace_fenced
def configure_local(service,principal,session,body):
    root,ws,target,rr,_,receipt=scope(service,principal,session)
    require(selected_target() is not None and type(body) is dict and set(body)=={'sources'}
            and type(body['sources']) is dict,'LOCAL_SOURCE_CONFIGURATION_INVALID')
    require('owner' in service.rbac.canonical_roles(principal),'LOCAL_OWNER_REQUIRED')
    _configure_sources(root,ws,target,rr,receipt,principal,{'sources':body['sources'],'strategy':'A0'})
    return project_local(service,principal,session)

def local_context(service,principal,session):
    """Read inside the ordinary wizard mutation fence, with authenticated context."""
    root,ws,target,rr,_,receipt=scope(service,principal,session)
    state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
    plan=_configuration_source_plan(root,ws,target,rr,receipt,principal,state)
    require(not (plan['automatic'] or plan['missing'] or plan['blocked']),'LOCAL_CONFIRM_SOURCES_REQUIRED')
    row=profile_row(root)
    descriptor=selected_target(root,ws)
    require(descriptor is not None,'LOCAL_ARTIFACT_SCOPE_REQUIRED')
    return {'artifact_key':descriptor['artifact_key'],'artifact_binding_sha256':descriptor['binding_sha256'],
            'profile_version':descriptor['profile_version'],'rubric_version':descriptor['rubric_version'],
            'profile_catalog_sha256':descriptor['profile_catalog_sha256'],'label':descriptor['label'],
            'headings':row['required_headings'],'obligations':row['obligations'],
            'sources':{x['id']:{'source_ref':x['source_ref'],'sha256':x['sha256'],'text':x['text']} for x in plan['confirmed']},
            'max_context_tokens':dependencies(root)['max_context_tokens']}

def prepare_d(service,principal,session):
    root,ws,target,rr,rc,_=scope(service,principal,session);require(selected_target() is not None,'D_ARTIFACT_SCOPE_REQUIRED')
    raw=legacy.read(d_act_path(root,ws),65536);a=strict_json(raw);h=sha(raw);validate_artifact_act(a)
    from devpilot_core.workspace.runtime_project_context import workspace_authority_binding
    require(a['schema']=='IE-D-WORKSPACE/1' and a['root']==str(root) and a['workspace_id']==ws and a['target']==str(target) and a['actor_id']==principal.actor_id and a['external_http'] is False and a['source_write'] is False and a['workspace_binding']==workspace_authority_binding(root,target,ws,rr) and a['bootstrap_sha256']==sha(rc),'D_AUTHORITY_DRIFT')
    require(set(a['authority_pins'])==set(legacy.REQUIRED_PINS) and all(sha(legacy.read(root/p))==v for p,v in a['authority_pins'].items()),'D_AUTHORITY_DRIFT')
    ctx,_=_prepare_context(root,ws,target,rr,a,h,principal)
    from devpilot_core.modeling.model_router_v2 import ModelRouterV2
    from devpilot_core.modeling.catalog import ModelCapabilityCatalog
    from devpilot_core.modeling.budget import TokenBudgetPolicy
    from devpilot_core.policy.cost_guard import CostGuard
    from devpilot_core.modeling.authoring_d import AuthoringRequestD
    from devpilot_core.policy.authoring_budget import DeferredSlotD
    router=ModelRouterV2(ModelCapabilityCatalog(root));policy=TokenBudgetPolicy.load(root)
    ledger=CostGuard().authoring_reservation_d(policy,workspace_id=ws)
    plan=ctx.a0 if a['strategy']=='A0' else ctx.b0
    request=AuthoringRequestD.from_prompt_plan(plan,workspace_id=ws,principal_ref=principal.actor_id,role='AUTHOR',artifact_id=a['artifact_key']['artifact_id'],profile_version=profile_row(root)['profile_version'],attempt_id='author-'+h)
    slots=tuple(DeferredSlotD('judge-'+h+'-'+str(i),role,ws,principal.actor_id,request.artifact_id,request.profile_version,request.source_set_sha256,request.request_sha256,request.role,4000,2000,'0') for i,role in enumerate(('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY')))
    router.route_authoring_d(request,policy)
    return a,h,ctx,router,policy,ledger,request,slots

def project_d(service,principal,session):
    root,ws,target,rr,_,receipt=scope(service,principal,session)
    path=d_act_path(root,ws)
    if not path.exists():
        state=WorkspaceEngineeringStateRepository(root,registry_path=legacy.REG).load(ws)
        try:
            plan=_configuration_source_plan(root,ws,target,rr,receipt,principal,state)
            return _configuration_source_projection(plan)|{'status':'CONFIGURE_D','workspace_id':ws,'stage_id':stage_id(),'allowed_actions':[] if plan['blocked'] else ['configure'],'source_write_allowed':False,'professional_verified':False,'external_calls':0,'next_action':'Fuentes verificadas por el servidor; completa sólo los hechos pendientes.'}
        except (ValueError,OSError,KeyError,TypeError) as exc:
            return {'status':'D_PREFLIGHT_BLOCK','workspace_id':ws,'stage_id':stage_id(),'allowed_actions':[],'source_write_allowed':False,'professional_verified':False,'external_calls':0,'next_action':legacy.safe_error(exc)}
    from .authoring_runtime_d import _projection
    try:
        prepared=prepare_d(service,principal,session);result=_projection(service,prepared[1],principal,prepared)
        result['binding_sha256']=prepared[1];result['stage_id']=stage_id()
        return result
    except (ValueError,OSError,KeyError,TypeError) as exc:
        return {'status':'D_PREFLIGHT_BLOCK','workspace_id':ws,'stage_id':stage_id(),'binding_sha256':sha(legacy.read(path,65536)),'allowed_actions':[],'source_write_allowed':False,'professional_verified':False,'external_calls':0,'next_action':legacy.safe_error(exc)}

@_workspace_fenced
def command_d(service,principal,session,*,action='generate',job_id='',revision=None):
    from .authoring_job_d import execute_claimed_d
    prepared=prepare_d(service,principal,session);a,h,ctx,router,policy,ledger,request,slots=prepared
    fw=service.governed_jobs
    if action in ('cancel','recover'):
        projection=project_d(service,principal,session);job=projection.get('job')
        require(job and job['job_id']==job_id and type(revision) is int,'D_JOB_BINDING_DRIFT')
        if action=='cancel':fw.cancel_authoring_d(job_id,expected_revision=revision,actor_id=principal.actor_id)
        else:fw.recover_authoring_d(job_id,expected_revision=revision)
    else:
        require(action=='generate' and time.time()<a['expires_at'],'D_ACTION_OR_EXPIRY_DENIED')
        current=service.pre_code_wizard.status(effective_roles=list(service.rbac.canonical_roles(principal)),workspace_scopes=list(principal.workspace_scopes)).data['pre_code']
        require(next(s for s in current['stages'] if s['stage_id']==stage_id())['status']=='MISSING','D_DRAFT_OCCUPIED')
        root,ws,target,_,_,_=scope(service,principal,session)
        destination=service.pre_code_wizard.destination_preflight(workspace_id=ws,workspace_root=target,stage_id=stage_id())
        require(destination.ok,_lifecycle_block_code('D_DESTINATION_PREFLIGHT_BLOCK',destination))
        job=fw.plan_authoring_d(workspace_id=a['workspace_id'],actor_id=principal.actor_id,act_sha256=h,request_sha256=request.request_sha256,idempotency_key='artifact-d-'+h,enabled=True)
        def recheck():require(prepare_d(service,principal,session)[1]==h,'D_LIVE_BINDING_DRIFT')
        execute_claimed_d(fw,job,ctx,router,ledger,policy,request,slots,author_ref=principal.actor_id,expires_at=min(a['expires_at'],int(time.time())+300),authorize_dispatch=recheck)
    return project_d(service,principal,session)

@_workspace_fenced
def transfer_d(service,principal,session,*,expected_binding,expected_sha256):
    a,h,ctx,_,_,_,_,_=prepare_d(service,principal,session);require(h==expected_binding,'D_ACT_STALE')
    projection=project_d(service,principal,session);text=projection.get('raw');review=projection.get('review_d') or {}
    require(projection['status']=='RAW_CAPTURED' and type(text) is str and sha(text.encode())==expected_sha256 and review.get('status')!='BLOCK','D_RAW_OR_REVIEW_BLOCK')
    require(not text.startswith('---'),'D_MODEL_FRONTMATTER_DENIED')
    prefix='---\ntitle: "'+selected_target()['label']+'"\ndoc_id: "D-'+expected_sha256[:20].upper()+'"\nstatus: "draft"\nversion: "1.0.0"\nowner: "'+principal.actor_id+'"\nupdated: "'+time.strftime('%Y-%m-%d',time.gmtime(a['created_at']))+'"\n---\n'
    content=prefix+text;receipt={'schema':'IE-D-TRANSFER/1','binding':h,'artifact_key':a['artifact_key'],'artifact_binding_sha256':a['artifact_binding_sha256'],'stage_id':stage_id(),'candidate_sha256':expected_sha256,'draft_sha256':sha(content.encode()),'metadata_prefix_bytes':len(prefix.encode()),'quality_scope':'D_DIAGNOSTIC_ONLY_Q2_PENDING','owner_approved':False}
    wizard=service.pre_code_wizard;state=wizard._load_state(a['workspace_id']);row=wizard._stage_state(state,stage_id())
    if row['status']!='MISSING':
        require(row.get('derivation')==receipt and row.get('content_sha256')==receipt['draft_sha256'],'D_DRAFT_NO_REPLACE');return project_d(service,principal,session)
    roles=list(service.rbac.canonical_roles(principal))
    outcome=wizard.save_draft(stage_id=stage_id(),content=content,mode='IMPORT',actor=principal.actor_id,actor_role=roles[0],session_principal=principal.actor_id,effective_roles=roles,workspace_scopes=list(principal.workspace_scopes),e_import_receipt=receipt)
    require(outcome.ok,_lifecycle_block_code('D_COMMON_LIFECYCLE_BLOCK',outcome));return project_d(service,principal,session)
