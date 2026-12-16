"""I01 E pilot runtime: one authenticated UI operation on an isolated B workspace.
The act is produced by the local staging launcher, never from HTTP/LLM data.
Normal PRODUCT source state, router, provider enablement and budget ports are reused.
No publication or automatic approval; no duplicate paid call on restart.
"""
from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import os,time,json,threading,tempfile
from devpilot_core.policy.authoring_budget import require,sha,digest,canonical
from devpilot_core.validation.authoring_identity import (AuthoringAuthorityReader,ArtifactKey,AuthoringIntent,SourceRequest,strict_json,_physical_d_path)
from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
from devpilot_core.rag.authoring_context import ProfileBinding,TaskBrief,Facet,EvidenceLink,ContextBudgetPlan
from devpilot_core.rag.context_pack_v2 import ContextPackV2Builder
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from devpilot_core.modeling.authoring_e import EAuthorization,ERequest,MODELS,PRICE_REF,MAX_INPUT
from devpilot_core.modeling.external_provider_enablement import ExternalProviderEnablementService
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from . import authoring_engine_e as engine
from .authoring_runtime_d import PINS,_historical_bootstrap,_live_session
from devpilot_core.workspace.project_entry_contracts import stable_sha256

FLAG='DEVPILOT_IE_I41_E_ACT_SHA256'
RESUME_FLAG='DEVPILOT_IE_I41_COR05_SHA256'
WORKSPACE='ie-pv-b-e'
B0_SHA='0501197909e2c6ff35708199e4105014d1a43f89ff207efb410f7f2913fbaf17'
REG='outputs/runtime/active_workspace_registry.json'
PROFILE='docs/validation/artifact_profiles.json'
DEPENDENCY='docs/validation/product_definition_dependency_profiles.json'
CATALOG='.devpilot/modeling/model_capability_catalog.json'
POLICY='.devpilot/modeling/external_provider_enablement_policy.json'
SOURCE_IDS=('business-need','project-context','owner-constraints')
REQUIRED_PINS=(*PINS,PROFILE,DEPENDENCY,CATALOG,POLICY)
_LOCK=threading.Lock()

def enabled():return bool(os.environ.get(FLAG))

def read(path,limit=4_000_000):
    _physical_d_path(path);raw=path.read_bytes();require(len(raw)<=limit,'E_FILE_CAP');return raw

def _write_new(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True);_physical_d_path(path.parent)
    with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())

def source_bytes(b0):
    require(sha(b0)==B0_SHA,'E_B0_HASH_DRIFT')
    text=b0.decode('utf-8');parts=text.split('\\n\\n');require(len(parts)==4,'E_B0_SHAPE')
    # Exact excerpts, not paraphrases or fictitious generated predecessors.
    return {'business-need':b0,'project-context':parts[0].encode(),'owner-constraints':parts[3].encode()}

def bootstrap_text(b0):
    source_bytes(b0);return b0.decode('utf-8').replace('\\n','\n')

def stage_inputs(root,b0,*,cap_micro_usd,strategy='A0',refinement=True):
    """Local-only input materialization after standard Owner-approved bootstrap.
    Called once by launcher; no HTTP inputs, no source overwrite, no network.
    FROZEN here means Owner-authorized *input snapshot*, not authored deliverable.
    """
    require(root.name=='s' and strategy in ('A0','B0-H') and type(refinement) is bool and type(cap_micro_usd) is int and 0<cap_micro_usd<=100_000_000,'E_STAGE_SCOPE')
    target=root.parent/'w'/WORKSPACE;_physical_d_path(target)
    reg=read(root/REG);require(strict_json(reg).get('active_workspace_id')==WORKSPACE,'E_ACTIVE_WORKSPACE')
    receipt_raw=read(target/'.devpilot/bootstrap-execution.json');receipt=strict_json(receipt_raw)
    require(receipt.get('execution_hash')==stable_sha256({k:v for k,v in receipt.items() if k!='execution_hash'}),'E_BOOTSTRAP_RECEIPT')
    require(read(target/'README.md').decode().rstrip().endswith(bootstrap_text(b0).rstrip()),'E_BOOTSTRAP_B0_DRIFT')
    repo=WorkspaceEngineeringStateRepository(root,registry_path=REG);state=repo.load(WORKSPACE)
    require(not state.artifacts and not state.source_fingerprints and state.sequence==0,'E_INPUT_STATE_NOT_FRESH')
    sources=source_bytes(b0);folder=target/'docs'/'00_intake';folder.mkdir(parents=True,exist_ok=False)
    rows=[];fps=[];records={}
    for sid,raw in sorted(sources.items()):
        rel='docs/00_intake/'+sid+'.txt';_write_new(target/rel,raw);h=sha(raw)
        rows.append({'artifact_id':sid,'artifact_type':sid,'lifecycle':'FROZEN','source_ref':rel,'fingerprint':h,'authority_rank':80,'namespace':'project','evidence_refs':['I41_OWNER_INTAKE:'+receipt['approval_id']]})
        fps.append({'source_ref':rel,'sha256':h});records[sid]={'source_ref':rel,'sha256':h,'provenance':'B0 literal original' if sid=='business-need' else 'B0 exact excerpt','parent_sha256':B0_SHA}
    state=replace(state,sequence=1,artifacts=tuple(rows),source_fingerprints=tuple(fps));repo.save(state,expected_sequence=0)
    # The immutable local act is an explicit staging scope, separate from a
    # generic provider enablement flag or historic bootstrap write approval.
    act={'schema':'IE-I41-E-STAGING/1','root':str(root),'workspace_id':WORKSPACE,'target':str(target),'actor_id':'local-owner','created_at':int(time.time()),'expires_at':int(time.time())+86400,'registry_sha256':sha(reg),'bootstrap_sha256':sha(receipt_raw),'authority_pins':{p:sha(read(root/p)) for p in REQUIRED_PINS},'source_state_sequence':state.sequence,'sources':records,'business_need_sha256':B0_SHA,'strategy':strategy,'refinement':refinement,'cap_micro_usd':cap_micro_usd,'external_http':True,'source_write':False,'data_class':'OWNER_AUTHORIZED_B_STAGING','mode':engine.SINGLE,'models':{k:v[0] for k,v in MODELS.items()},'price_ref':PRICE_REF,'scope':'one candidate; single uncalibrated pilot; no publication'}
    raw=canonical(act);_write_new(root.parent/'c'/'I41_E_ACT.json',raw);return sha(raw)

def continuation(root,binding):
    marker=os.environ.get(RESUME_FLAG)
    if not marker:return None
    raw=read(root.parent/'c'/'COR05_CONTINUATION.json',65536);r=strict_json(raw)
    require(sha(raw)==marker and r['schema']=='I41-COR05/1' and r['binding']==binding and r['root']==str(root) and r['no_author'] is True and r['cap_micro_usd']==2000000,'E_CONTINUATION_SCOPE')
    require(type(r['created_at']) is int and type(r['expires_at']) is int and r['created_at']<=time.time()<r['expires_at'] and r['expires_at']-r['created_at']<=86400,'E_CONTINUATION_EXPIRED')
    return r

def load_act(root,*,allow_expired=False):
    require(root.name=='s','E_STAGE_SCOPE');raw=read(root.parent/'c'/'I41_E_ACT.json',65536);a=strict_json(raw);h=sha(raw)
    require(h==os.environ.get(FLAG) and a['schema']=='IE-I41-E-STAGING/1' and a['root']==str(root) and a['workspace_id']==WORKSPACE and a['target']==str(root.parent/'w'/WORKSPACE) and a['actor_id']=='local-owner' and a['mode']==engine.SINGLE and a['external_http'] is True and a['source_write'] is False and a['business_need_sha256']==B0_SHA and a['models']=={k:v[0] for k,v in MODELS.items()} and a['price_ref']==PRICE_REF and a['data_class']=='OWNER_AUTHORIZED_B_STAGING','E_ACT_DENIED')
    require(type(a['created_at']) is int and type(a['expires_at']) is int and a['created_at']<=time.time() and a['expires_at']-a['created_at']<=86400 and (allow_expired or time.time()<a['expires_at'] or continuation(root,h) is not None),'E_ACT_EXPIRED')
    require(set(a['authority_pins'])==set(REQUIRED_PINS) and all(sha(read(root/p))==v for p,v in a['authority_pins'].items()),'E_AUTHORITY_DRIFT')
    require(sha(read(root/REG))==a['registry_sha256'] and strict_json(read(root/REG)).get('active_workspace_id')==WORKSPACE,'E_ACTIVE_WORKSPACE')
    return a,h

def prepare(service,principal,session,*,allow_expired=False):
    root=service.root;_live_session(service,principal,session,workspace=WORKSPACE);a,h=load_act(root,allow_expired=allow_expired)
    target=Path(a['target']);context=service.ui_workspace_context.resolve()
    require(context.valid and context.active_workspace_id==WORKSPACE and context.active_workspace_root==target,'E_ACTIVE_WORKSPACE')
    receipt_raw=read(target/'.devpilot/bootstrap-execution.json');require(sha(receipt_raw)==a['bootstrap_sha256'],'E_BOOTSTRAP_RECEIPT')
    receipt=strict_json(receipt_raw);_historical_bootstrap(service,principal,receipt,target,workspace=WORKSPACE)
    reader=AuthoringAuthorityReader(root,authority_pins={p:a['authority_pins'][p] for p in PINS},enabled=True,runtime_registry_sha256=a['registry_sha256'],runtime_workspace_root=target)
    state=reader.repository.load(WORKSPACE);require(state.sequence==a['source_state_sequence'],'E_SOURCE_STATE_DRIFT')
    deps=next(x for x in strict_json(read(root/DEPENDENCY))['profiles'] if x['profile_id']=='product-vision-inputs')
    require(set(x['artifact_type'] for x in deps['required_upstream'])==set(SOURCE_IDS),'E_DEPENDENCY_DRIFT')
    require(set(a['sources'])==set(SOURCE_IDS),'E_SOURCE_SET')
    for dep in deps['required_upstream']:
        sid=dep['artifact_type'];match=[r for r in state.artifacts if r.get('artifact_id')==sid]
        require(len(match)==1 and match[0].get('authority_rank',0)>=dep['min_authority_rank'] and match[0].get('lifecycle')==dep['required_lifecycle'] and match[0].get('namespace')==dep['namespace'] and match[0].get('source_ref')==a['sources'][sid]['source_ref'],'E_DEPENDENCY_AUTHORITY')
    requests=tuple(SourceRequest(WORKSPACE,sid,a['sources'][sid]['sha256'],state.sequence) for sid in SOURCE_IDS)
    meta,raw=reader._authorize_sources_snapshot(principal,WORKSPACE,requests,max_total_bytes=24000)
    require(raw==source_bytes(raw['business-need']),'E_SOURCE_PROVENANCE')
    from devpilot_core.modeling.budget import estimate_text_tokens
    require(sum(estimate_text_tokens(b.decode()) for b in raw.values())<=deps['max_context_tokens'],'E_UPSTREAM_BUDGET')
    require(read(target/'README.md').decode().rstrip().endswith(bootstrap_text(raw['business-need']).rstrip()),'E_BOOTSTRAP_B0_DRIFT')
    row=next(x for x in strict_json(read(root/PROFILE))['authoring_bindings']['bindings'] if x['semantic_type']=='product-vision')
    key=ArtifactKey(WORKSPACE,'product-vision',row['stage'],'ie-pv-b-e-1')
    profile=ArtifactProfileRegistry(root).resolve_authoring(key,catalog_sha256=a['authority_pins'][PROFILE],profile_version=row['profile_version'],rubric_version=row['rubric']['version'],enabled=True)
    # Q0 gives navigation only. Unknown targets/metrics remain proposals.
    facets=tuple(Facet(o,'primary',o not in ('success_measures','assumptions_unknowns')) for o in profile.obligations)
    parts=raw['business-need'].decode().split('\\n\\n');by_obligation={'problem_definition':1,'target_beneficiaries':0,'user_needs':1,'value_proposition':1,'business_objectives':2,'business_constraints':3,'privacy_and_safety':3,'source_traceability':0}
    links=[]
    for o,n in by_obligation.items():
        q=parts[n];start=raw['business-need'].index(q.encode());links.append(EvidenceLink(o,'primary','business-need',start,start+len(q.encode()),q,'FACT'))
    brief=TaskBrief('ie-pv-b-e-brief',AuthoringIntent('product-vision','CREATE_NEW_DOCUMENT',profile.obligations,('No inventar aprobaciones, datos de mercado, costos, metas cuantitativas ni hechos no documentados.',),profile.profile_version),'Redactar Product Vision profesional del dominio B','Owner',('Cubrir cada obligación con evidencia o propuesta explícitamente identificada.','Proponer indicadores sin inventar valores.','Preservar advisory-by-default, privacidad y autoridad del propietario.'),SOURCE_IDS,facets,('OWNER-DECISIONS-PENDING',))
    ctx=ContextPackV2Builder(root).build_authoring(authority=reader,principal=principal,key=key,binding=ProfileBinding(profile.catalog_sha256,profile.profile_version,profile.rubric_version),brief=brief,requests=requests,links=tuple(links),budget=ContextBudgetPlan(100000,50000,engine.AUTHOR_CAP,h),enabled=True)
    roles=[('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic')]
    if a['refinement']:roles.extend([('REFINER','openai'),('REEVAL_PRIMARY','anthropic')])
    recovery=continuation(root,h)
    auth=EAuthorization(WORKSPACE,meta['source_set_sha256'],h,tuple(roles),recovery['expires_at'] if recovery else a['expires_at'],a['data_class'],True)
    return a,h,ctx,auth

def preflight_routes(root,a,ctx,auth,*,include_report=False):
    limited=None
    if a.get('schema') in ('IE-E-WORKSPACE/1','IE-E-WORKSPACE/2'):
        from devpilot_core.modeling.authoring_role_binding import mode_policy
        effective=mode_policy(root,auth.workspace,a['mode'],strict_json(read(root/POLICY))['authoring_e_staging'],binding=a)
        require(effective['allowed'],'E_REINFORCED_REVIEW_REQUIRED' if effective.get('prospective_amendment') else 'E_Q2_MODE_REQUIRED_DUAL_NO_DOWNGRADE')
        require(effective.get('execution_authorized',False),effective.get('authority_error') or 'E_MATERIAL_AUTHORITY_NOT_PRESENT')
        from devpilot_core.modeling.limited_single_authority import enforce_limited_scope
        limited=enforce_limited_scope(root,a,ctx,auth,effective)
    roles=dict(auth.role_providers)
    author,caps=engine.plan(ctx,root=Path(a['root']),strategy=a['strategy'],refinement=a['refinement'],author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],mode=a.get('mode',engine.SINGLE),secondary_provider=roles.get('EVALUATOR_SECONDARY'),refiner_provider=roles.get('REFINER'),phased=bool(a.get('phase_reservation_contract')))
    from devpilot_core.modeling.authoring_token_scope import reservation_minimum
    minimum=reservation_minimum(root,caps,phased=bool(a.get('phase_reservation_contract')),key=a.get('artifact_key'))
    require(minimum<=a['cap_micro_usd'],'E_INSUFFICIENT_CYCLE_BUDGET')
    if limited:require(minimum<=limited['max_micro_usd'] and max(caps.values())<=limited['max_micro_usd'],'E_SINGLE_COST_CAP_EXCEEDED')
    from devpilot_core.modeling.authoring_token_scope import token_plan,ERoutePreflightDenied
    try:budget_plan=token_plan(root,a,auth,author,caps,context_sha256=sha(ctx.common)) if limited else None
    except (ValueError,OSError,KeyError) as exc:
        report={'roles':[{'role':r,'allowed':False,'stage':'technical-authority','reason':str(exc) if str(exc).startswith('E_') else 'E_TOKEN_SCOPE_INVALID'} for r,_ in auth.role_providers]}
        raise ERoutePreflightDenied(report) from None
    phased=bool(a.get('phase_reservation_contract'))
    if phased:require(budget_plan and limited,'E_PHASE_GRANT_INVALID')
    if budget_plan and (phased or a.get('artifact_descriptor',{}).get('dependency_contract_sha256') or a.get('artifact_key',{}).get('semantic_type') in ('product-vision','mvp-scope')):
        from devpilot_core.modeling.authoring_token_scope import check_successor_q2_capacity
        check_successor_q2_capacity(ctx,tuple((role,name) for role,name in auth.role_providers if not phased or role=='EVALUATOR_PRIMARY'),budget_plan)
    provider=ExternalProviderEnablementService(root);rows=[]
    for role,name in auth.role_providers:
        future=role!='AUTHOR'
        probe=author if not future else ERequest(role,name,'Preflight envelope only','No network',engine.REFINE_CAP if role=='REFINER' else engine.EVAL_CAP,auth.source_set_sha256)
        incoming=budget_plan['roles'][role]['input_upper'] if budget_plan and future else MAX_INPUT if future else author.upper()
        try:
            secret=os.environ.get(MODELS[name][3],'')
            require(bool(secret) and not any(c.isspace() for c in secret),'E_CREDENTIAL_UNAVAILABLE')
            route=provider.authorize_authoring_e_staging(request=probe,authorization=auth,binding=a,token_plan=(budget_plan|{'probe':True}) if phased else budget_plan,envelope_input_upper=incoming if future else None)
            rows.append({'role':role,'allowed':True,'stage':'complete','reason':'all-route-guards-pass','access_route_id':route['access_route_id'],'input_upper':incoming,'output_upper':probe.output_cap,'cost_reserve_micro_usd':caps[role]})
        except ERoutePreflightDenied as exc:rows.extend(exc.report['roles'])
        except (ValueError,OSError,KeyError) as exc:rows.append({'role':role,'allowed':False,'stage':'preflight','reason':str(exc) if str(exc).startswith('E_') else 'E_PREFLIGHT_INVALID'})
    report={'schema':'IE-E-ROUTE-PREFLIGHT/1','roles':rows,'all_stages_compatible':all(r['allowed'] for r in rows),'cycle_cost_reserve_micro_usd':minimum,'cycle_authorized_max_micro_usd':limited['max_micro_usd'] if limited else a['cap_micro_usd'],'token_plan':budget_plan,'network_calls':0}
    if not report['all_stages_compatible']:raise ERoutePreflightDenied(report)
    return (caps,budget_plan,report) if include_report else caps

class LiveDispatch:
    def __init__(self,service,principal,session,workspace_mode=False):self.service=service;self.principal=principal;self.session=session;self.workspace_mode=workspace_mode
    def limited_authority(self,auth):
        if not self.workspace_mode:return None
        from .authoring_workspace_e import prepare as workspace_prepare
        from devpilot_core.modeling.authoring_role_binding import mode_policy
        from devpilot_core.modeling.limited_single_authority import enforce_limited_scope
        a,_,ctx,actual=workspace_prepare(self.service,self.principal,self.session)
        require(auth==actual,'E_LIVE_BINDING_DRIFT')
        effective=mode_policy(self.service.root,auth.workspace,a['mode'],strict_json(read(self.service.root/POLICY))['authoring_e_staging'],binding=a)
        require(effective['allowed'] and effective['execution_authorized'],effective.get('authority_error') or 'E_MATERIAL_AUTHORITY_NOT_PRESENT')
        grant=enforce_limited_scope(self.service.root,a,ctx,actual,effective)
        _,plan,_=preflight_routes(self.service.root,a,ctx,actual,include_report=True)
        if grant and plan:grant={**grant,'token_scope_snapshot':plan}
        return grant
    def authorize(self,request,auth):
        if self.workspace_mode:
            from .authoring_workspace_e import prepare as workspace_prepare
            a,h,ctx,actual=workspace_prepare(self.service,self.principal,self.session)
        else:a,h,ctx,actual=prepare(self.service,self.principal,self.session)
        require(auth==actual and request.source_set_sha256==actual.source_set_sha256,'E_LIVE_BINDING_DRIFT')
        from devpilot_core.modeling.authoring_continuation_scope import check_dispatch
        check_dispatch(self.service.root,auth,request)
        plan=None
        if self.workspace_mode:_,plan,_=preflight_routes(self.service.root,a,ctx,actual,include_report=True)
        require(self.workspace_mode or not continuation(self.service.root,h) or request.role!='AUTHOR','E_RESUME_NEVER_AUTHOR')
        return ExternalProviderEnablementService(self.service.root).authorize_authoring_e_staging(request=request,authorization=actual,binding=a,token_plan=plan)

def private_paths(root):
    path=root/'outputs'/'ie_i41_e';path.mkdir(parents=True,exist_ok=True);_physical_d_path(path)
    for f in (path/'budget.sqlite',path/'result.json'):
        if f.exists() or f.is_symlink():_physical_d_path(f)
    return path/'budget.sqlite',path/'result.json'

def _load_result(path,binding):
    if not path.is_file():return None
    result=strict_json(read(path,8_000_000));require(result['binding']==binding and result['result_sha256']==digest(result['result']),'E_RESULT_DRIFT');return result['result']

def recovery_ready(root,h,result,ledger):
    r=continuation(root,h)
    if not r or not result or result.get('status')!='Q1_BLOCK':return False
    require(digest(result)==r['prior_result_sha256'] and result['cycle']==r['cycle'] and sha(result['raw'].encode())==r['raw_sha256'],'E_RECOVERY_RAW_DRIFT')
    rows={x['role']:x for x in ledger.view(r['cycle'])['attempts']}
    return rows['AUTHOR']['status'] in ('SETTLED','BOUNDED') and rows['EVALUATOR_PRIMARY']['status']=='RESERVED' and all(x['status']=='RESERVED' for k,x in rows.items() if k!='AUTHOR')

def project(service,principal,session):
    base=engine.readiness_projection()
    try:
        a,h,ctx,auth=prepare(service,principal,session,allow_expired=True);_,caps=engine.plan(ctx,root=Path(a['root']),strategy=a['strategy'],refinement=a['refinement'])
        db,path=private_paths(service.root);result=_load_result(path,h);budget=None
        if db.exists():budget=DurableAuthoringBudget(db,workspace=WORKSPACE,cap=a['cap_micro_usd']).view()
        spent_or_held=budget['held_or_settled_micro_usd'] if budget else 0;rows=budget['attempts'] if budget else []
        remaining=a['cap_micro_usd']-spent_or_held
        uncertain=any(x['status'] in ('INTENT','UNCERTAIN') for x in rows)
        ready=not result and not uncertain and time.time()<a['expires_at'] and (bool(rows) or remaining>=sum(caps.values())) and all(os.environ.get(v[3]) for v in MODELS.values())
        resume=bool(db.exists() and recovery_ready(service.root,h,result,DurableAuthoringBudget(db,workspace=WORKSPACE,cap=a['cap_micro_usd'])))
        if resume:
            r=continuation(service.root,h)
            l=DurableAuthoringBudget(db,workspace=WORKSPACE,cap=a['cap_micro_usd']);row=l.read_attempt(r['cycle'],'AUTHOR')
            from devpilot_core.modeling.authoring_e import parse_response
            response=parse_response('openai',row['raw']);require(response['complete'] and sha(response['text'])==r['raw_sha256'],'E_RESUME_CONTENT')
            q1=engine.quality.q1_e(response['text'],ctx,completed=True,root=service.root)
            # Verify that the actual paid candidate is admissible and the
            # complete Q2 packet fits its original reserved request ceiling.
            require(q1['eligible_for_q2'],'E_RESUME_Q1_MATERIAL_BLOCK')
            packet,req=engine.quality.evaluation_request(response['text'],ctx,cycle=r['cycle'],role='EVALUATOR_PRIMARY',provider='anthropic',auth=auth,stored_request=l.read_attempt(r['cycle'],'EVALUATOR_PRIMARY')['request'])
            require(req.cap()<=l.read_attempt(r['cycle'],'EVALUATOR_PRIMARY')['cap'] and bool(os.environ.get('ANTHROPIC_API_KEY')),'E_RESUME_Q2_PREFLIGHT')
            LiveDispatch(service,principal,session).authorize(req,auth)
            result=result|{'q1':q1,'status':'READY_Q2_RESUME_NO_AUTHOR','prior_q1_status':'Q1_BLOCK'}
        if ready:preflight_routes(service.root,a,ctx,auth)
        review=None
        review_path=path.with_name('owner_review.json')
        if review_path.exists():
            review=strict_json(read(review_path,65536));require(result is not None and review['binding']==h and review['candidate_sha256']==result['fidelity']['raw_sha256'] and review['result_sha256']==digest(result),'E_REVIEW_DRIFT')
        status='READY_Q2_RESUME_NO_AUTHOR' if resume else result['status'] if result else ('RECONCILIATION_REQUIRED' if uncertain else ('READY_E' if ready else 'E_PREFLIGHT_REQUIRED'))
        return base|{'status':status,'workspace_id':WORKSPACE,'strategy':a['strategy'],'network_enabled':ready or resume,'allowed_actions':['generate'] if ready or resume else (['review'] if result and result.get('child',result.get('raw','')).strip() and not review else []),'owner_review':review,'binding_sha256':h,'source_set_sha256':auth.source_set_sha256,'reserve_micro_usd':sum(x['cap_micro_usd'] for x in rows) if resume else sum(caps.values()),'cap_micro_usd':a['cap_micro_usd'],'remaining_micro_usd':remaining,'budget_status':'EXISTING_RESERVATION_Q2' if resume else 'RESERVATION_READY' if ready else status,'refinement':a['refinement'],'result':result,'budget':budget,'next_action':'COR05: continuar evaluación del RAW existente. El botón Generar y evaluar NO llamará a AUTHOR.' if resume else 'Generar y evaluar un candidato real, sin publicación ni aprobación automática.' if ready else 'Consultar estado y evidencia; no repetir una inferencia incierta.'}
    except Exception as e:
        return base|{'status':'E_PREFLIGHT_BLOCK','next_action':safe_error(e)}

def safe_error(exc):
    import re
    s=str(exc);return s if re.fullmatch(r'[A-Z0-9_ :.-]{1,120}',s) else type(exc).__name__+' — verificar identidad, fuentes y autorización local.'

def command(service,principal,session,*,expected_binding):
    # One synchronous UI request; duplicate concurrent clicks never launch
    # another call. The durable attempt ledger also protects process restart.
    require(_LOCK.acquire(blocking=False),'E_CYCLE_RUNNING')
    try:
        a,h,ctx,auth=prepare(service,principal,session);require(expected_binding==h,'E_ACT_STALE')
        db,path=private_paths(service.root);result=_load_result(path,h)
        ledger=DurableAuthoringBudget(db,workspace=WORKSPACE,cap=a['cap_micro_usd'])
        require(not continuation(service.root,h) or result is not None,'E_RESUME_ORIGINAL_RESULT_REQUIRED')
        resume=bool(result is not None and recovery_ready(service.root,h,result,ledger))
        if result is not None and not resume:return project(service,principal,session)
        if not resume:preflight_routes(service.root,a,ctx,auth)
        if resume:
            r=continuation(service.root,h);require(not path.with_name('owner_review.json').exists(),'E_RECOVERY_REVIEW_ALREADY_EXISTS')
            backup=path.with_name('result.cor04.json');prior=path.read_bytes()
            if backup.exists():require(backup.read_bytes()==prior,'E_RECOVERY_PREIMAGE_DRIFT')
            else:_write_new(backup,prior)
        result=engine.run(ctx,ledger,auth,root=service.root,strategy=a['strategy'],refinement=a['refinement'],live=LiveDispatch(service,principal,session),resume_cycle=r['cycle'] if resume else None)
        # Raw shown as literal text; never run/render provider instructions or
        # infer approval. Preserve exact UTF-8 hash and parent lineage.
        text=result.get('child') or result.get('raw','');result['fidelity']={'render_kind':'literal-text','raw_sha256':sha(text.encode()),'render_sha256':sha(text.encode()),'owner_review':'PENDING'}
        data=canonical({'binding':h,'result_sha256':digest(result),'result':result})
        fd,temp=tempfile.mkstemp(dir=path.parent,prefix='result-',suffix='.tmp')
        try:
            with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
            require((resume and path.read_bytes()==prior) or (not resume and not path.exists()),'E_RESULT_ALREADY_EXISTS');os.replace(temp,path)
        finally:
            if os.path.exists(temp):os.unlink(temp)
        return project(service,principal,session)
    finally:_LOCK.release()


def review(service,principal,session,*,expected_binding,expected_sha256):
    # Acknowledgement of exact rendered bytes, never acceptance of business
    # decisions or permission to apply/freeze. No provider calls.
    a,h,ctx,auth=prepare(service,principal,session,allow_expired=True)
    require(h==expected_binding,'E_ACT_STALE');db,path=private_paths(service.root);result=_load_result(path,h)
    require(result is not None and result.get('child',result.get('raw','')).strip() and result['fidelity']['raw_sha256']==expected_sha256,'E_REVIEW_RAW_DRIFT')
    rp=path.with_name('owner_review.json');receipt={'binding':h,'candidate_sha256':expected_sha256,'result_sha256':digest(result),'actor_id':principal.actor_id,'status':'REVIEW_OBSERVED_NOT_APPROVED','timestamp':int(time.time()),'source_write_allowed':False,'model_calls':0}
    if not rp.exists():_write_new(rp,canonical(receipt))
    return project(service,principal,session)
