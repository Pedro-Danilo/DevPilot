"""I01: authenticated synthetic Product Vision entry, no provider egress.
Only an independently hash-bound staging act enables this seam. Historical
bootstrap approval is evidence of a completed action, not a fresh write grant.
"""
from __future__ import annotations
import base64
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import time
from devpilot_core.validation.authoring_identity import (
    ArtifactKey, AuthoringIntent, AuthoringAuthorityReader, StagingIntakeD,
    SourceRequest, sha, strict_json, require, _physical_d_path,
)
from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
from devpilot_core.rag.authoring_context import ProfileBinding, TaskBrief, Facet, EvidenceLink, ContextBudgetPlan
from devpilot_core.rag.context_pack_v2 import ContextPackV2Builder
from devpilot_core.modeling.authoring_d import AuthoringRequestD
from devpilot_core.modeling.catalog import ModelCapabilityCatalog
from devpilot_core.modeling.model_router_v2 import ModelRouterV2
from devpilot_core.modeling.budget import TokenBudgetPolicy, BudgetScopeLimit, BUDGET_SCOPES
from devpilot_core.policy.authoring_budget import DeferredSlotD
from devpilot_core.policy.cost_guard import CostGuard
from devpilot_core.approval.authenticated_binding import safe_session_binding_id
from devpilot_core.application.project_bootstrap_execution_service import BOOTSTRAP_TOOL_ID, BOOTSTRAP_ACTION
from devpilot_core.application.authoring_job_d import execute_claimed_d
from devpilot_core.workspace.project_entry_contracts import stable_sha256
from devpilot_core.cli_models import CommandResult, ExitCode, Finding, Severity

FLAG='DEVPILOT_IE_AUTHORING_D_ACT_SHA256'
OBS_FLAG='DEVPILOT_IE_I03_READONLY_SHA256'
_OBSERVATION=ContextVar('ie_i03_readonly_observation',default=None)
WORKSPACE='ie-pv-library-d'
PINS=('.devpilot/docs_governance/source_registry.json','.devpilot/docs_governance/documentation_authority_graph.json','.devpilot/workspaces/workspace_registry.json','.devpilot/identity/server_rbac_policy_catalog.json')
# Explicit synthetic fixture, not a semantic extraction or professional claim.
CLAUSES={
 'problem_definition':'La biblioteca vecinal registra préstamos en papel y pierde tiempo buscando existencias.',
 'target_beneficiaries':'Los beneficiarios son lectores y personal voluntario de la biblioteca.',
 'user_needs':'Los lectores necesitan consultar disponibilidad y el personal necesita registrar préstamos.',
 'value_proposition':'La propuesta es facilitar consultas y préstamos con información local actualizada.',
 'business_objectives':'El objetivo propuesto es reducir el trabajo manual sin sustituir decisiones del personal.',
 'success_measures':'Se propone medir tiempo de consulta y proporción de préstamos registrados.',
 'business_constraints':'El piloto debe funcionar localmente y no requiere servicios externos.',
 'privacy_and_safety':'No utilizar datos personales reales en este piloto ni transmitir fuentes.',
 'assumptions_unknowns':'El volumen real de préstamos y el presupuesto permanecen pendientes de decisión.',
 'source_traceability':'La descripción inicial sintética es la única fuente de este ensayo.'}
BUSINESS_NEED=' '.join(CLAUSES.values())


def enabled(): return bool(os.environ.get(FLAG))

def _utc(s):return datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)

def _read(p,cap=4_000_000):
    _physical_d_path(p)
    with p.open('rb') as f: raw=f.read(cap+1)
    require(len(raw)<=cap,'D_RUNTIME_SIZE_BLOCK');return raw

def _live_session(service,principal,session,*,workspace=WORKSPACE):
    require(session.principal==principal and principal.auth_method=='human-session' and principal.actor_id=='local-owner' and 'owner' in service.rbac.canonical_roles(principal) and workspace in principal.workspace_scopes,'D_RUNTIME_AUTH_BLOCK')
    store=service.approval_auth_store
    require(store is not None,'D_RUNTIME_AUTH_BLOCK')
    live=store.find_session_by_authority(actor_id=principal.actor_id,created_at=session.created_at,rotation_counter=session.rotation_counter)
    ident=store.get_identity(principal.actor_id)
    require(live is not None and ident is not None and ident.status=='active' and not live.revoked_at and tuple(live.roles)==tuple(ident.roles)==tuple(principal.roles) and tuple(live.workspace_scopes)==tuple(ident.workspace_scopes)==tuple(principal.workspace_scopes),'D_RUNTIME_AUTH_BLOCK')
    now=datetime.now(timezone.utc)
    require(now<_utc(live.absolute_expires_at) and (now-_utc(live.last_seen_at)).total_seconds()<live.idle_timeout_seconds,'D_RUNTIME_AUTH_BLOCK')


def observation_enabled(): return bool(os.environ.get(OBS_FLAG))


def _observation_grant(root):
    raw=_read(root.parent/'c/restart_cor01/OBSERVATION_ACT.json',65536)
    a=strict_json(raw); now=int(time.time())
    require(sha(raw)==os.environ.get(OBS_FLAG) and set(a)=={'contract','root','workspace_id','actor_id','expires_at','i01_sha256','i02_sha256','job_id','frozen_sha256','raw_sha256','scope','model_calls','source_write'} and a['contract']=='IE-INT03-I03-READONLY/1' and a['root']==str(root) and root.name=='s' and a['workspace_id']==WORKSPACE and a['actor_id']=='local-owner' and a['scope']=='FROZEN_SUCCESSOR_OBSERVATION_ONLY' and type(a['model_calls']) is int and a['model_calls']==0 and a['source_write'] is False and type(a['expires_at']) is int and now<a['expires_at']<=now+3600,'I03_OBSERVATION_ACT_BLOCK')
    for name,flag,key in (('I01_RUNTIME_ACT.json',FLAG,'i01_sha256'),('I02_RUNTIME_ACT.json','DEVPILOT_IE_I02_ACT_SHA256','i02_sha256')):
        require(sha(_read(root.parent/'c'/name,65536))==a[key]==os.environ.get(flag),'I03_HISTORICAL_ACT_DRIFT')
    return a


def _act_time_valid(expires,hash_value,kind):
    now=int(time.time()); grant=_OBSERVATION.get()
    return type(expires) is int and (now<expires<=now+86400 or (grant is not None and now<grant['expires_at'] and grant[kind]==hash_value and expires<=now))


def _act(service):
    root=service.root;require(root.name=='s','D_RUNTIME_SCOPE_BLOCK')
    raw=_read(root.parent/'c/I01_RUNTIME_ACT.json',65536); h=sha(raw);a=strict_json(raw)
    require(h==os.environ.get(FLAG) and set(a)=={'contract','root','workspace_id','actor_id','expires_at','authority_pins','profile_sha256','catalog_sha256','business_need_sha256','route','max_calls','max_input_tokens','max_output_tokens','mock_context_window','source_write','external_http'} and a['contract']=='IE-INT03-I01-D-RUNTIME/1' and a['root']==str(root) and a['workspace_id']==WORKSPACE and a['actor_id']=='local-owner' and a['route']=='D/mock' and type(a['max_calls']) is int and a['max_calls']==1 and a['max_input_tokens']==6000 and a['max_output_tokens']==2000 and a['mock_context_window']==16384 and a['source_write'] is False and a['external_http'] is False and _act_time_valid(a['expires_at'],h,'i01_sha256') and a['business_need_sha256']==sha(BUSINESS_NEED.encode()),'D_RUNTIME_ACT_BLOCK')
    require(set(a['authority_pins'])==set(PINS),'D_RUNTIME_ACT_BLOCK')
    return a,h


def _historical_bootstrap(service,principal,receipt,target,*,workspace=WORKSPACE):
    # Validate historical identity, exact scope and timing, even when the old
    # session was revoked *after* bootstrap by active-workspace reconciliation.
    # Never reuse the approval to authorize another filesystem operation.
    record=service.approvals.service.store.get(receipt['approval_id'])
    require(record is not None and record.status=='approved' and record.decided_by==principal.actor_id and record.actor==principal.actor_id and record.tool_id==BOOTSTRAP_TOOL_ID and record.action==BOOTSTRAP_ACTION and record.subject==workspace,'D_BOOTSTRAP_AUTH_BLOCK')
    scope=record.scope
    expected={'actor_id':principal.actor_id,'tool_id':BOOTSTRAP_TOOL_ID,'action':BOOTSTRAP_ACTION,'subject':workspace,'plan_hash':receipt['plan_hash'],'preimage_hash':receipt['preimage_hash'],'target_root':str(target),'entry_mode':'CREATE_NEW'}
    require(all(scope.get(k)==v for k,v in expected.items()),'D_BOOTSTRAP_AUTH_BLOCK')
    b=record.metadata.get('authenticated_approval_binding',{});created=b.get('session_created_at','');rotation=b.get('session_rotation_counter',-1)
    require(b.get('actor_id')==principal.actor_id and b.get('role_at_decision')=='owner' and b.get('allowed') is True and type(rotation) is int and rotation>=0 and b.get('session_binding_id')==safe_session_binding_id(principal.actor_id,created,rotation),'D_BOOTSTRAP_AUTH_BLOCK')
    old=service.approval_auth_store.find_session_by_authority(actor_id=principal.actor_id,created_at=created,rotation_counter=rotation)
    done=_utc(receipt['completed_at']);decision=_utc(record.decision_at)
    require(old is not None and 'owner' in old.roles and _utc(old.created_at)<=decision<=done<_utc(record.expires_at) and done<_utc(old.absolute_expires_at) and (old.revoked_at is None or done<=_utc(old.revoked_at)) and done<=datetime.now(timezone.utc),'D_BOOTSTRAP_AUTH_BLOCK')


def _prepare(service,principal,session,*,parent_hash=None):
    _live_session(service,principal,session);a,h=_act(service);root=service.root;target=root.parent/'w'/WORKSPACE
    rr=_read(root/'outputs/runtime/active_workspace_registry.json');reg=strict_json(rr)
    require(reg['active_workspace_id']==WORKSPACE,'D_RUNTIME_SCOPE_BLOCK')
    raw=_read(target/'README.md',65536);rc=_read(target/'.devpilot/bootstrap-execution.json');receipt=strict_json(rc)
    require(receipt.get('execution_hash')==stable_sha256({k:v for k,v in receipt.items() if k!='execution_hash'}),'D_BOOTSTRAP_AUTH_BLOCK')
    _historical_bootstrap(service,principal,receipt,target)
    require(raw.decode('utf-8').rstrip().endswith(BUSINESS_NEED) and all(raw.count(v.encode())==1 for v in CLAUSES.values()),'D_FIXTURE_REQUIRED')
    permit=StagingIntakeD(WORKSPACE,target,target.parent,sha(rr),sha(rc),sha(raw),receipt['approval_id'],receipt['plan_hash'],principal.actor_id,h)
    reader=AuthoringAuthorityReader(root,authority_pins=a['authority_pins'],enabled=True,staging_intake=permit)
    state=reader.repository.load(WORKSPACE)
    catalog_path=root/'docs/validation/artifact_profiles.json';catalog_raw=_read(catalog_path);require(sha(catalog_raw)==a['profile_sha256'],'D_RUNTIME_PROFILE_BLOCK')
    row=next(x for x in strict_json(catalog_raw)['authoring_bindings']['bindings'] if x['semantic_type']=='product-vision')
    key=ArtifactKey(WORKSPACE,'product-vision',row['stage'],'ie-pv-d-1')
    profile=ArtifactProfileRegistry(root).resolve_authoring(key,catalog_sha256=a['profile_sha256'],profile_version=row['profile_version'],rubric_version=row['rubric']['version'],enabled=True)
    require(set(profile.obligations)==set(CLAUSES),'D_FIXTURE_PROFILE_BLOCK')
    facets=tuple(Facet(o,'primary',True) for o in profile.obligations);links=[]
    for o in profile.obligations:
        q=CLAUSES[o];start=raw.index(q.encode());links.append(EvidenceLink(o,'primary','project-intake',start,start+len(q.encode()),q,'FACT'))
    brief=TaskBrief('ie-pv-d-brief',AuthoringIntent('product-vision','REFINE_EXISTING_DOCUMENT' if parent_hash else 'CREATE_NEW_DOCUMENT',profile.obligations,('No afirmar decisiones ni calidad profesional',),profile.profile_version,parent_hash),'Preparar Product Vision del ensayo sintético','Owner',('Conservar todas las obligaciones y fuentes','No aprobar ni congelar'),('project-intake',),facets,('OWNER-DECISIONS-PENDING',))
    ctx=ContextPackV2Builder(root).build_authoring(authority=reader,principal=principal,key=key,binding=ProfileBinding(profile.catalog_sha256,profile.profile_version,profile.rubric_version),brief=brief,requests=(SourceRequest(WORKSPACE,'project-intake',sha(raw),state.sequence),),links=tuple(links),budget=ContextBudgetPlan(100000,6000,2000,h),enabled=True)
    base=ModelCapabilityCatalog(root);require(sha(_read(base.source_path))==a['catalog_sha256'],'D_RUNTIME_CATALOG_BLOCK')
    payload=deepcopy(base.payload)
    for model in payload['models']:
        if model['model_id']=='mock-deterministic-v1':model['context_window']['tokens']=16384
    router=ModelRouterV2(ModelCapabilityCatalog(root,payload=payload));policy=TokenBudgetPolicy({x:BudgetScopeLimit(100000,0.0) for x in BUDGET_SCOPES},policy_id='I01-D-synthetic-16384')
    ledger=CostGuard().authoring_reservation_d(policy,workspace_id=WORKSPACE)
    req=AuthoringRequestD.from_prompt_plan(ctx.a0,workspace_id=WORKSPACE,principal_ref=principal.actor_id,role='AUTHOR',artifact_id=key.artifact_id,profile_version=profile.profile_version,attempt_id='ie-pv-d-author')
    slots=tuple(DeferredSlotD('ie-pv-d-judge-'+str(i),role,WORKSPACE,req.principal_ref,req.artifact_id,req.profile_version,req.source_set_sha256,req.request_sha256,req.role,6000,2000,'0') for i,role in enumerate(('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY')))
    return a,h,ctx,router,policy,ledger,req,slots


def _projection(service,h,principal,prepared):
    workspace=prepared[6].workspace_id
    jobs=service.governed_jobs;rows=[r for r in jobs.store.list() if r.get('workspace_id')==workspace and r.get('coordination',{}).get('act_sha256')==h]
    require(len(rows)<=1,'D_RUNTIME_JOB_CONFLICT')
    data={'enabled':True,'workspace_id':workspace,'status':'READY' if not rows else 'EXISTING_JOB','allowed_actions':['generate'] if not rows else ['inspect'],'job':None,'raw':None,'professional_verified':False,'source_write_allowed':False,'next_action':'Generate D RAW' if not rows else 'Inspect existing attempt; no automatic retry'}
    if rows:
        r=rows[0];c=r['coordination'];require(c['actor_sha256']==sha(principal.actor_id.encode()),'D_RUNTIME_AUTH_BLOCK')
        if r['status'] in ('running','cancel-requested') and c['lease_until'] is not None and time.time()>=c['lease_until']:
            data['recovery_required']=True
        data['job']=jobs.store.coordinated_public(r);data['status']=c['phase'];data['allowed_actions']=data['job']['allowed_actions']
        if c['phase']=='QUEUED':data['allowed_actions']=['inspect','generate','cancel']
        if data.get('recovery_required'):data['allowed_actions']=['inspect','recover'];data['next_action']='Recover expired lease; no replay after intent'
        if c.get('checkpoint') and c['checkpoint']['raw_b64'] is not None:
            data['raw']=base64.b64decode(c['checkpoint']['raw_b64'],validate=True).decode('utf-8')
        if c['phase']=='RAW_CAPTURED':
            from devpilot_core.modeling.authoring_d import select_d
            _,_,ctx,router,policy,_,req,_=prepared
            # No model invocation, no second store, no approval. The route is
            # recomputed from server authority rather than accepted from UI.
            try:
                data['review_d']=service.artifact_reviews.inspect_persisted_authoring_d(
                    record=r,context=ctx,request=req,route=select_d(router,req,policy),
                    actor_id=principal.actor_id,act_sha256=h,enabled=True)
            except (ValueError,KeyError,TypeError,AttributeError,IndexError,StopIteration):
                data['review_d']={'schema':'IE-I02-CHECKPOINT-REVIEW/1','status':'BLOCK',
                                  'q1_status':'NOT_VERIFIED','q2_status':'Q2_PENDING','findings':[],
                                  'approval_allowed':False,'freeze_allowed':False,'source_write_allowed':False,
                                  'professional_verified':False,'owner_approved':False}

    from .authoring_lifecycle_d import enabled as i02_enabled, projection as i02_projection
    if i02_enabled():
        lifecycle=i02_projection(service,principal,data)
        data['lifecycle_d']=lifecycle
        # Job state and document state are distinct. Expose the next action
        # from the authenticated lifecycle projection, not a stale RAW hint.
        if data['status']=='RAW_CAPTURED':
            actions=lifecycle.get('allowed_actions',[])
            data['next_action']=('Document: '+lifecycle['status']+'; next: '+', '.join(actions)) if actions else ('Document: '+lifecycle['status']+'; inspect persisted evidence; no automatic replay')
    return data


def project(service,principal,session):
    token=None
    try:
        _live_session(service,principal,session)
        grant=_observation_grant(service.root) if observation_enabled() else None
        if grant is not None: token=_OBSERVATION.set(grant)
        a,h=_act(service)
        prepared=_prepare(service,principal,session)
        data=_projection(service,h,principal,prepared)
        if grant is not None:
            j=data.get('job') or {}; l=data.get('lifecycle_d') or {}; successor=l.get('successor') or {}
            require(data['status']=='RAW_CAPTURED' and j.get('job_id')==grant['job_id'] and j.get('raw_sha256')==grant['raw_sha256'] and l.get('status')=='FROZEN' and l.get('frozen_sha256')==grant['frozen_sha256'] and successor.get('status')=='REVIEW_REQUIRED' and not l.get('allowed_actions') and data.get('source_write_allowed') is False,'I03_OBSERVATION_SCOPE_BLOCK')
        return data
    except Exception:
        return {'enabled':True,'status':'BLOCK','allowed_actions':[],'job':None,'raw':None,'next_action':'D act, scope or source evidence invalid; no legacy fallback','professional_verified':False,'source_write_allowed':False}
    finally:
        if token is not None: _OBSERVATION.reset(token)


def command(service,principal,session,*,action,stage_id,job_id='',expected_revision=None):
    try:
        require(not observation_enabled(),'I03_OBSERVATION_MUTATION_DENIED')
        require(stage_id=='product-vision' and action in ('generate','cancel','recover'),'D_RUNTIME_ACTION_BLOCK')
        prepared=_prepare(service,principal,session)
        a,h,ctx,router,policy,ledger,req,slots=prepared
        fw=service.governed_jobs
        if action in ('cancel','recover'):
            p=_projection(service,h,principal,prepared);require(p['job'] is not None and p['job']['job_id']==job_id and type(expected_revision) is int,'D_RUNTIME_ACTION_BLOCK')
            if action=='cancel':fw.cancel_authoring_d(job_id,expected_revision=expected_revision,actor_id=principal.actor_id)
            else:fw.recover_authoring_d(job_id,expected_revision=expected_revision)
        else:
            require(not job_id and expected_revision is None,'D_RUNTIME_ACTION_BLOCK')
            job=fw.plan_authoring_d(workspace_id=WORKSPACE,actor_id=principal.actor_id,act_sha256=h,request_sha256=req.request_sha256,idempotency_key='pv-d-'+h,enabled=True)
            # The synchronous server thread is the bounded D worker. No detached
            # task or separate runtime store. Duplicate calls return same record.
            def recheck():
                latest=_prepare(service,principal,session)
                require(latest[1]==h and latest[6].request_sha256==req.request_sha256,'D_RUNTIME_BINDING_DRIFT')
            execute_claimed_d(fw,job,ctx,router,ledger,policy,req,slots,author_ref=principal.actor_id,expires_at=min(a['expires_at'],int(time.time())+300),authorize_dispatch=recheck)
        return CommandResult('guided pre-code D',True,ExitCode.PASS,'D attempt state recorded; no professional approval.',data={'authoring_d':_projection(service,h,principal,prepared)},findings=[])
    except Exception:
        return CommandResult('guided pre-code D',False,ExitCode.BLOCK,'D authoring blocked; inspect existing state, no retry or legacy fallback.',data={},findings=[Finding('IE_I01_D_RUNTIME_BLOCK','Authorization, binding or execution not confirmed.',Severity.BLOCK)])
