"""Server-owned technical token addendum, bound to the existing SINGLE grant.

No global-policy write, monetary expansion, consent renewal or cycle identity.
The existing router, request serializer and durable per-role slots still apply.
"""
from dataclasses import replace
from pathlib import Path
from decimal import Decimal
from contextlib import closing
import json,sqlite3,time
from devpilot_core.policy.authoring_budget import require,sha,canonical,digest,AuthoringDenied
from .budget import TokenBudgetPolicy,BudgetScopeLimit,BudgetScopeUsage,BUDGET_SCOPES,TokenBudgetEnforcer

REGISTRY='.devpilot/modeling/authoring_e_token_scope_registry.json'


class ERoutePreflightDenied(AuthoringDenied):
    def __init__(self,report):
        self.report=report
        failed=next((r for r in report.get('roles',[]) if not r.get('allowed')),report)
        detail=failed.get('budget') or {}
        message='E_ROUTE_DENIED: '+str(failed.get('role','CYCLE'))+' · '+str(failed.get('stage','preflight'))+' · '+str(failed.get('reason','guard-blocked'))
        if detail:message+=' · '+str(detail.get('scope'))+' · estimación '+str(detail.get('estimated'))+' · límite '+str(detail.get('limit'))
        super().__init__(message)


def _pinned(root,reference,fingerprint):
    from devpilot_core.validation.authoring_identity import _physical_d_path
    ref=Path(reference)
    require(not ref.is_absolute() and '..' not in ref.parts and ref.parts[0] in ('docs','.devpilot'),'E_TOKEN_SCOPE_PATH')
    path=Path(root)/ref;_physical_d_path(path);raw=path.read_bytes()
    require(len(raw)<=65536 and sha(raw)==fingerprint,'E_TOKEN_SCOPE_HASH_MISMATCH')
    return json.loads(raw)


SUCCESSOR_TECHNICAL_SCOPE='IE-E-SUCCESSOR-BOUNDED/1'
BLOCK_CAPACITY_CONTRACT='IE-E-BLOCK-CAPACITY/1'
BLOCK_REQUEST_MAX=1_000_000

def block_capacity(root,key=None):
    from .authoring_role_binding import ARTIFACT_SCOPE
    from devpilot_core.application.pre_code_blocks import scope_key
    target=ARTIFACT_SCOPE.get()
    return bool(root is not None and scope_key(root,key if key is not None else target['artifact_key'] if target else None))

def reservation_minimum(root,caps,*,phased=False,key=None):
    return sum(caps[k] for k in ('AUTHOR','EVALUATOR_PRIMARY')) if phased and block_capacity(root,key) else sum(caps.values())

def request_ceiling(root,policy):
    limit=policy.scopes['request'].max_cost_usd
    normal=int(Decimal(str(limit))*1000000) if limit is not None else 10**18
    return BLOCK_REQUEST_MAX if block_capacity(root) else normal



def _successor_technical_scope(root,binding,auth):
    """Derive a bounded envelope ONLY from an exact, explicit successor act.

    This generalizes the v9 technical exception without altering the global
    TokenBudgetPolicy, author/evaluator identity, consent or monetary caps.
    No implicit authority from a role proof, preference or catalog selection.
    """
    from .limited_single_authority import load_limited_single
    from .authoring_role_binding import resolved_route,role_fingerprint
    from .authoring_e import MODELS,MAX_INPUT
    from devpilot_core.application.authoring_engine_e import AUTHOR_CAP,EVAL_CAP,REFINE_CAP
    from devpilot_core.validation.authoring_identity import _physical_d_path
    key=binding['artifact_key'];policy=json.loads((Path(root)/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging']
    parent=load_limited_single(root,auth.workspace,policy,artifact_key=key)
    if parent is None or 'technical_token_scope' not in parent['proof']:return None
    original=parent['proof'];parent_hash=parent['sha256']
    require(original['technical_token_scope']==SUCCESSOR_TECHNICAL_SCOPE,'E_TOKEN_SCOPE_SUCCESSOR_SCHEMA')
    require(parent_hash==binding.get('limited_authority_sha256') and key==original['artifact_key'] and key['workspace_id']==auth.workspace==binding['workspace_id'] and key['semantic_type']==original['artifact_type'],'E_TOKEN_SCOPE_PARENT_MISMATCH')
    require(original['risk'] in ('low','medium') and not any(original.get(k) for k in ('sample_required','experimental','calibration_drift','material_uncertainty')),'E_TOKEN_SCOPE_SUCCESSOR_RISK')
    require(original['artifact_binding']==binding['artifact_binding_sha256'] and original['source_set_sha256']==auth.source_set_sha256==binding['source_snapshot']['source_set_sha256'] and original['cycle_revision']==binding['cycle_revision'],'E_TOKEN_SCOPE_BINDING_MISMATCH')
    require(binding['mode']=='SINGLE_PILOT_UNCALIBRATED' and original['strategy']==binding['strategy'] and original['max_initial_candidates']==1 and int(binding['refinement'])<=original['max_refinements']<=1,'E_TOKEN_SCOPE_CYCLE_LIMIT')
    from .authoring_continuation_scope import valid_consent
    require(auth.enabled and auth.data_class==binding['data_class'] and ((auth.expires_at==binding['expires_at'] and time.time()<auth.expires_at<=original['expires_at'] and binding['consent']['confirmed'] is True and binding['consent']['expires_at']==auth.expires_at) or valid_consent(root,binding,auth,original)),'E_TOKEN_SCOPE_CONSENT_INVALID')
    require(set(original['source_ids'])==set(binding['sources']) and 0<int(Decimal(str(original['max_cycle_cost_usd']))*1000000)<=binding['cap_micro_usd'],'E_TOKEN_SCOPE_MONETARY_OR_SOURCE_LIMIT')
    act=Path(root)/'outputs/authoring_e'/auth.workspace/'artifacts'/digest(key)/'act.json';_physical_d_path(act);raw=act.read_bytes()
    require(sha(raw)==auth.binding_sha256 and json.loads(raw)==binding and binding['root']==str(Path(root).resolve()),'E_TOKEN_SCOPE_BINDING_MISMATCH')
    expected={'AUTHOR','EVALUATOR_PRIMARY'}|({'REFINER','REEVAL_PRIMARY'} if binding['refinement'] else set())
    require(set(dict(auth.role_providers))==expected and len(auth.role_providers)==len(expected)==original['max_external_dispatches'],'E_TOKEN_SCOPE_ROLE_MODEL_MISMATCH')
    require(original['role_binding_fingerprints']==binding['role_binding_fingerprints']=={role:role_fingerprint(route) for role,route in auth.role_providers},'E_TOKEN_SCOPE_ROLE_BINDING_DRIFT')
    from .authoring_capacity_profile import route_limit,extended,profile,profile_hash,descriptor_pin
    output={};role_routes={};input_limits={}
    for role,identity in auth.role_providers:
        auth.check(role,identity);route=resolved_route(identity)
        limit=AUTHOR_CAP if role=='AUTHOR' else REFINE_CAP if role=='REFINER' else EVAL_CAP
        incoming=route_limit(identity)
        require(route and not route.get('audit_only') and role in route['roles'] and original['model_roles'].get(role)==MODELS[identity][0] and incoming>=MAX_INPUT and route['max_output_tokens']>=limit and route['context_tokens']>=incoming+limit,'E_TOKEN_SCOPE_PROVIDER_ENVELOPE_EXCEEDED')
        output[role]=limit;role_routes[role]=route['access_route'];input_limits[role]=incoming
    proof={'max_input_upper_per_role':max(input_limits.values()),'max_output_by_role':output,'max_theoretical_total_tokens_per_request':max(input_limits[r]+output[r] for r in output),'max_theoretical_total_tokens_per_cycle':sum(input_limits.values())+sum(output.values()),'max_external_dispatches':len(output)}
    if any(extended(p) for _,p in auth.role_providers):
        capacity=profile(root,key);require(descriptor_pin(capacity,key)==binding['artifact_binding_sha256'],'E_CAPACITY_PROFILE_DESCRIPTOR_DRIFT')
        require(all(extended(p) for _,p in auth.role_providers) and original.get('technical_capacity_sha256')==binding.get('technical_capacity_sha256')==profile_hash(capacity) and phased_binding(binding),'E_CAPACITY_PROFILE_RECONFIRM_REQUIRED')
        proof.update(technical_capacity_sha256=profile_hash(capacity),max_input_by_role=input_limits)
    return {'proof':proof,'parent':original,'sha256':digest({'schema':SUCCESSOR_TECHNICAL_SCOPE,'parent':parent_hash,'proof':proof,'role_routes':role_routes}),'parent_sha256':parent_hash,'role_access_routes':role_routes,'access_routes':{}}


def load_technical_scope(root,binding,auth):
    if binding.get('artifact_key') is not None:return _successor_technical_scope(root,binding,auth)
    path=Path(root)/REGISTRY
    if not path.exists():return None
    from devpilot_core.validation.authoring_identity import _physical_d_path
    from .limited_single_authority import load_limited_single
    _physical_d_path(path);registry=json.loads(path.read_bytes())
    require(registry.get('schema')=='IE-E-TOKEN-SCOPE-REGISTRY/1','E_TOKEN_SCOPE_REGISTRY_INVALID')
    parent_hash=binding.get('limited_authority_sha256')
    entries=[r for r in registry['decisions'] if r['parent_sha256']==parent_hash]
    if not entries:return None
    require(len(entries)==1,'E_TOKEN_SCOPE_REGISTRY_AMBIGUOUS');entry=entries[0]
    policy=json.loads((Path(root)/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging']
    parent=load_limited_single(root,auth.workspace,policy)
    require(parent and parent['sha256']==parent_hash==entry['parent_sha256'],'E_TOKEN_SCOPE_PARENT_MISMATCH')
    parent_ref=policy['q2_scope_decisions'][auth.workspace]['single_scope_adjudication_ref']
    require(parent_ref==entry['parent_ref'],'E_TOKEN_SCOPE_PARENT_MISMATCH')
    proof=_pinned(root,entry['technical_ref'],entry['technical_sha256']);original=parent['proof']
    native_routes={p:r['access_route'] for p,r in policy['providers'].items() if r['model'] in set(original['model_roles'].values())}
    require(entry['access_routes']==native_routes,'E_TOKEN_SCOPE_ROUTE_MISMATCH')
    require(proof['status']=='AUTHORIZED_LIMITED_TECHNICAL_SCOPE' and proof['parent_sha256']==parent_hash and proof['parent_decision_id']==original['decision_id'],'E_TOKEN_SCOPE_PARENT_MISMATCH')
    require(time.time()<proof['expires_at']<=original['expires_at'],'E_TOKEN_SCOPE_EXPIRED')
    require(proof['workspace_id']==auth.workspace==binding['workspace_id'] and proof['artifact_type']==original['artifact_type']=='product-vision' and proof['mode']==binding['mode']=='SINGLE_PILOT_UNCALIBRATED' and proof['strategy']==binding['strategy']=='A0','E_TOKEN_SCOPE_IDENTITY_MISMATCH')
    require(proof['max_initial_candidates']==original['max_initial_candidates']==1 and proof['max_refinements']<=original['max_refinements']<=1 and proof['max_external_dispatches']<=original['max_external_dispatches']<=4,'E_TOKEN_SCOPE_CYCLE_LIMIT')
    require(0<binding['cap_micro_usd']<=int(Decimal(str(proof['max_cycle_cost_usd']))*1000000)<=int(Decimal(str(original['max_cycle_cost_usd']))*1000000),'E_TOKEN_SCOPE_MONETARY_LIMIT')
    require(auth.expires_at==binding['expires_at']<=proof['expires_at'] and auth.enabled and time.time()<auth.expires_at and binding.get('consent',{}).get('confirmed') is True and binding['consent']['expires_at']==binding['expires_at'] and auth.data_class==binding['data_class'],'E_TOKEN_SCOPE_CONSENT_INVALID')
    require(set(binding['sources'])==set(original['source_ids']),'E_TOKEN_SCOPE_SOURCE_MISMATCH')
    require(binding.get('source_snapshot',{}).get('source_set_sha256')==auth.source_set_sha256,'E_TOKEN_SCOPE_SOURCE_MISMATCH')
    act=Path(root)/'outputs/authoring_e'/auth.workspace/'act.json';_physical_d_path(act);raw=act.read_bytes()
    require(sha(raw)==auth.binding_sha256 and json.loads(raw)==binding and binding['root']==str(Path(root).resolve()),'E_TOKEN_SCOPE_BINDING_MISMATCH')
    from .authoring_e import MODELS
    for role,provider in auth.role_providers:
        require(original['model_roles'].get(role)==MODELS[provider][0] and role in proof['max_output_by_role'],'E_TOKEN_SCOPE_ROLE_MODEL_MISMATCH')
    return {'proof':proof,'parent':original,'sha256':entry['technical_sha256'],'parent_sha256':parent_hash,'access_routes':entry['access_routes']}


def successor_refinement_input_upper(root,author,future):
    """Common conservative envelope for a new four-role successor cycle.

    Preserve request/day/workspace caps, output ceilings and hard monetary
    ceilings. The exact input limit is enforced again before each dispatch.
    No automatic truncation; insufficient envelopes fail closed.
    """
    from .authoring_e import MAX_INPUT
    from .authoring_role_binding import cost_upper
    policy=TokenBudgetPolicy.load(root)
    aggregate=min(policy.scopes[s].max_tokens for s in ('day','workspace'))
    outputs=sum(output for _,output in future.values())
    hi=min(MAX_INPUT,(aggregate-author.upper()-author.output_cap-outputs)//len(future))
    def micro(scope):
        cost=policy.scopes[scope].max_cost_usd
        return int(Decimal(str(cost))*1000000) if cost is not None else 10**18
    request_limit=request_ceiling(root,policy);cycle_limit=min(micro(s) for s in BUDGET_SCOPES if s!='request')
    def fits(n):
        caps=[cost_upper(provider,n,output) for provider,output in future.values()]
        return author.cap()<=request_limit and all(v<=request_limit for v in caps) and author.cap()+sum(caps)<=cycle_limit
    require(hi>=4096 and fits(4096),'E_TOKEN_SCOPE_REFINEMENT_ENVELOPE_INSUFFICIENT')
    lo=4096
    while lo<hi:
        middle=(lo+hi+1)//2
        if fits(middle):lo=middle
        else:hi=middle-1
    return lo


PHASE_CONTRACT='IE-E-PHASE-RESERVATION/1'

def phased_binding(binding):
    return binding.get('phase_reservation_contract')==PHASE_CONTRACT

def phase_role_input_upper(root,author,future):
    """Initial Q2 can use the two-role envelope; optional roles are bounded
    individually. Actual cumulative usage is checked before each dispatch."""
    from .authoring_e import MAX_INPUT
    from .authoring_role_binding import cost_upper
    policy=TokenBudgetPolicy.load(root)
    max_cost=request_ceiling(root,policy)
    from .authoring_capacity_profile import extended,route_limit
    is_extended=extended(author.provider)
    if is_extended:
        require(all(extended(p) for p,_ in future.values()),'E_CAPACITY_PROFILE_MIXED_ROUTES')
        require(author.cap()<=max_cost,'E_PHASE_ROLE_ENVELOPE')
    result={} if is_extended else {'EVALUATOR_PRIMARY':successor_refinement_input_upper(root,author,{'EVALUATOR_PRIMARY':future['EVALUATOR_PRIMARY']})}
    for role,(provider,output) in future.items():
        if role in result:continue
        lo=0;hi=route_limit(provider) if is_extended else MAX_INPUT
        if is_extended:hi=min(hi,phase_token_limit(root)-output)
        while lo<hi:
            mid=(lo+hi+1)//2
            if cost_upper(provider,mid,output)<=max_cost:lo=mid
            else:hi=mid-1
        require(lo>=4096,'E_PHASE_ROLE_ENVELOPE');result[role]=lo
    return result


def phase_token_limit(root):
    p=TokenBudgetPolicy.load(root)
    from .authoring_continuation_scope import limit
    return limit(root,min(p.scopes[k].max_tokens for k in ('day','workspace')),p.scopes['workspace'].max_tokens)


def token_plan(root,binding,auth,author,caps,*,context_sha256):
    grant=load_technical_scope(root,binding,auth)
    if grant is None:return None
    from .authoring_e import MAX_INPUT
    from devpilot_core.application.authoring_engine_e import EVAL_CAP,REFINE_CAP
    proof=grant['proof'];roles={}
    from .authoring_capacity_profile import route_limit,known_profile_hash
    require(proof['max_input_upper_per_role']<=max(route_limit(p) for _,p in auth.role_providers) and len(caps)<=proof['max_external_dispatches'],'E_TOKEN_SCOPE_PLAN_LIMIT')
    future_input=MAX_INPUT
    if not phased_binding(binding) and 'role_access_routes' in grant and (binding['refinement'] or binding.get('artifact_key',{}).get('semantic_type') in ('product-vision','mvp-scope') or binding.get('artifact_descriptor',{}).get('dependency_contract_sha256')):
        future_input=successor_refinement_input_upper(root,author,{role:(provider,REFINE_CAP if role=='REFINER' else EVAL_CAP) for role,provider in auth.role_providers if role!='AUTHOR'})
    phase=phased_binding(binding)
    if phase:
        require('role_access_routes' in grant and binding['mode']=='SINGLE_PILOT_UNCALIBRATED' and (binding['refinement'] or known_profile_hash(proof.get('technical_capacity_sha256'))),'E_PHASE_SCOPE')
        phase_inputs=phase_role_input_upper(root,author,{role:(provider,REFINE_CAP if role=='REFINER' else EVAL_CAP) for role,provider in auth.role_providers if role!='AUTHOR'})
    for role,provider in auth.role_providers:
        incoming=author.upper() if role=='AUTHOR' else phase_inputs[role] if phase else future_input
        outgoing=author.output_cap if role=='AUTHOR' else REFINE_CAP if role=='REFINER' else EVAL_CAP
        require(incoming<=proof.get('max_input_by_role',{}).get(role,proof['max_input_upper_per_role']) and outgoing<=proof['max_output_by_role'][role] and incoming+outgoing<=proof['max_theoretical_total_tokens_per_request'],'E_TOKEN_SCOPE_ROLE_ENVELOPE_EXCEEDED')
        roles[role]={'provider':provider,'input_upper':incoming,'output_upper':outgoing,'total_upper':incoming+outgoing,'cost_reserve_micro_usd':caps[role]}
    if block_capacity(root,binding.get('artifact_key')):
        parent=grant['parent']
        require(parent.get('capacity_contract')==BLOCK_CAPACITY_CONTRACT and parent.get('role_reserve_micro_usd')==caps and parent.get('request_cost_ceiling_micro_usd')==BLOCK_REQUEST_MAX and all(v<=BLOCK_REQUEST_MAX for v in caps.values()),'E_BLOCK_CAPACITY_RECONFIRM_REQUIRED')
    total=sum(r['total_upper'] for r in roles.values())
    require(total<=proof['max_theoretical_total_tokens_per_cycle'],'E_TOKEN_SCOPE_CYCLE_ENVELOPE_EXCEEDED')
    cycle=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':context_sha256,'strategy':binding['strategy'],'refinement':binding['refinement'],'caps':caps})
    return {'schema':'IE-E-TOKEN-PLAN/1','technical_sha256':grant['sha256'],'parent_sha256':grant['parent_sha256'],'authorization_sha256':auth.binding_sha256,'source_set_sha256':auth.source_set_sha256,'cycle':cycle,'roles':roles,'cycle_tokens_upper':total,'cycle_cost_reserve_micro_usd':reservation_minimum(root,caps,phased=phase,key=binding.get('artifact_key')),**({'phase_contract':PHASE_CONTRACT} if phase else {})}


def phase_request_forecast(request, reservation):
    """Measure the real wire builder against the existing reservation only.

    No authorization, ledger mutation, tokenizer equivalence or capacity grant.
    Use the actual RAW and request when available; synthetic scenarios are
    only forecasts. Existing execution guards remain authoritative.
    """
    from devpilot_core.policy.authoring_budget import AuthoringDenied
    row={'role':request.role,'input_limit':reservation['input_upper'],
         'output_upper':request.output_cap,'cost_limit_micro_usd':reservation.get('cost_reserve_micro_usd'),
         'model_calls':0,'allowed':False}
    # Report the same wire-bound calculation even when upper() denies.
    from .authoring_capacity_profile import route_limit
    row.update(input_upper=len(canonical(request.payload()))+2048,route_input_limit=route_limit(request.provider))
    try:
        incoming=request.upper();cost=request.cap()
    except (AuthoringDenied,ValueError):
        return row|{'reason':'E_CONTEXT_OR_ROUTE_CAP'}
    row.update(input_upper=incoming,cost_upper_micro_usd=cost)
    if incoming>row['input_limit']:return row|{'reason':'E_Q2_CAPACITY_FORECAST'}
    if reservation.get('output_upper') is not None and request.output_cap>reservation['output_upper']:
        return row|{'reason':'E_PHASE_OUTPUT_RESERVE'}
    if row['cost_limit_micro_usd'] is not None and cost>row['cost_limit_micro_usd']:
        return row|{'reason':'E_PHASE_COST_RESERVE'}
    return row|{'allowed':True,'reason':'WITHIN_EXISTING_ROLE_RESERVATION'}


def evaluation_capacity_forecast(raw,ctx,roles,plan):
    from devpilot_core.application.authoring_quality_e import evaluation_request
    result=[]
    for role,provider in roles:
        if role not in ('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REEVAL_PRIMARY','REEVAL_SECONDARY'):continue
        _,request=evaluation_request(raw,ctx,cycle='0'*64,role=role,provider=provider,auth=None)
        row=phase_request_forecast(request,plan['roles'][role])
        from .authoring_capacity_profile import extended
        from .authoring_role_binding import ARTIFACT_SCOPE
        scope=ARTIFACT_SCOPE.get()
        if extended(provider) and scope and scope.get('root'):
            row['prior_settled_tokens_max']=max(0,phase_token_limit(Path(scope['root']))-row['input_upper']-request.output_cap)
        result.append(row)
    return result


def representative_raw(size):
    # ASCII with realistic line framing; this is not a content/quality test.
    unit=b'Context capacity fixture. Document content is not evaluated.\n'
    return (unit*((size+len(unit)-1)//len(unit)))[:size]


def evaluation_capacity_scenarios(ctx,roles,plan,*,sizes=(16384,21504,32768,49152)):
    """Read-only sensitivity analysis. No implication of future RAW upper bound."""
    return [{'raw_bytes':size,'roles':evaluation_capacity_forecast(representative_raw(size),ctx,roles,plan)} for size in sizes]


def check_successor_q2_capacity(ctx,roles,plan):
    """Extended scope requires a 48 KiB scenario; legacy minimum is 16 KiB."""
    from .authoring_capacity_profile import extended
    size=49152 if any(extended(p) for _,p in roles) else 16384
    for row in evaluation_capacity_forecast(representative_raw(size),ctx,roles,plan):
        if not row['allowed']:
            reason=row['reason']
            # Preserve the public error contract for the original input guard.
            budget={'scope':'role-input','estimated':row.get('input_upper'),'limit':row.get('route_input_limit') if reason=='E_CONTEXT_OR_ROUTE_CAP' else row['input_limit']} if reason in ('E_Q2_CAPACITY_FORECAST','E_CONTEXT_OR_ROUTE_CAP') else None
            raise ERoutePreflightDenied({'roles':[{'role':row['role'],'allowed':False,'stage':'context-capacity','reason':reason,'budget':budget}]})


def effective_budget(root,binding,auth,request,*,plan=None,access_route_id,provider_id,model_id,input_upper):
    """One immutable constructor for forecast and actual dispatch, both routes."""
    normal=TokenBudgetPolicy.load(root);cap=binding['cap_micro_usd']/1000000
    base={s:BudgetScopeLimit(normal.scopes[s].max_tokens,min(normal.scopes[s].max_cost_usd,cap) if normal.scopes[s].max_cost_usd is not None else cap) for s in BUDGET_SCOPES}
    if plan is None:return replace(normal,scopes=base),{}
    grant=load_technical_scope(root,binding,auth)
    require(grant and plan['technical_sha256']==grant['sha256'] and plan['parent_sha256']==grant['parent_sha256'] and plan['authorization_sha256']==auth.binding_sha256 and plan['source_set_sha256']==auth.source_set_sha256,'E_TOKEN_SCOPE_PLAN_BINDING')
    role=plan['roles'].get(request.role)
    expected_route=grant['role_access_routes'].get(request.role) if 'role_access_routes' in grant else grant['access_routes'].get(provider_id)
    require(role and role['provider']==request.provider and model_id==grant['parent']['model_roles'][request.role] and expected_route==access_route_id,'E_TOKEN_SCOPE_ROUTE_MISMATCH')
    require(input_upper<=role['input_upper'] and request.output_cap<=role['output_upper'],'E_TOKEN_SCOPE_ROLE_ENVELOPE_EXCEEDED')
    from .authoring_e import MODELS
    from .authoring_role_binding import resolved_route
    require(input_upper+request.output_cap<=MODELS[request.provider][4],'E_TOKEN_SCOPE_MODEL_CONTEXT_EXCEEDED')
    dynamic=resolved_route(request.provider)
    from .authoring_capacity_profile import route_limit,settled_usage,known_profile_hash
    if dynamic:require(input_upper<=route_limit(request.provider) and request.output_cap<=dynamic['max_output_tokens'],'E_TOKEN_SCOPE_PROVIDER_ENVELOPE_EXCEEDED')
    from .catalog import ModelCapabilityCatalog
    model=next(m for m in ModelCapabilityCatalog(root).payload['models'] if m['model_id']==model_id and m['provider_id']==provider_id)
    require(model['context_window']['state']=='known' and input_upper+request.output_cap<=model['context_window']['tokens'],'E_TOKEN_SCOPE_MODEL_CONTEXT_EXCEEDED')
    ledger=Path(root)/'outputs/authoring_e'/auth.workspace/'budget.sqlite'
    if ledger.exists():
        from devpilot_core.validation.authoring_identity import _physical_d_path
        _physical_d_path(ledger)
        with closing(sqlite3.connect(ledger.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='limited_authority_cycles'").fetchone():
                consumed=db.execute('SELECT cycle,binding FROM limited_authority_cycles WHERE authority=? AND workspace=?',(grant['parent_sha256'],auth.workspace)).fetchone()
                require(consumed is None or consumed==(plan['cycle'],auth.binding_sha256),'E_SINGLE_AUTHORITY_CYCLE_CONSUMED')
    require(sum(r['total_upper'] for r in plan['roles'].values())==plan['cycle_tokens_upper']<=grant['proof']['max_theoretical_total_tokens_per_cycle'],'E_TOKEN_SCOPE_CYCLE_ENVELOPE_EXCEEDED')
    usage={}
    if block_capacity(root,binding.get('artifact_key')):
        parent=grant['parent'];ceiling=parent.get('request_cost_ceiling_micro_usd')
        require(parent.get('capacity_contract')==BLOCK_CAPACITY_CONTRACT and ceiling==BLOCK_REQUEST_MAX and parent.get('role_reserve_micro_usd')=={k:v['cost_reserve_micro_usd'] for k,v in plan['roles'].items()},'E_BLOCK_CAPACITY_RECONFIRM_REQUIRED')
        maximum=float(Decimal(str(parent['max_cycle_cost_usd'])))
        require(0<maximum<=2 and role['cost_reserve_micro_usd']<=ceiling,'E_BLOCK_CAPACITY_COST')
        for scope in BUDGET_SCOPES:
            cost=min(ceiling/1000000,maximum,cap) if scope=='request' else min(base[scope].max_cost_usd,maximum)
            base[scope]=BudgetScopeLimit(base[scope].max_tokens,cost)
    if phased_binding(binding):
        require(plan.get('phase_contract')==PHASE_CONTRACT,'E_PHASE_PLAN_BINDING')
        prior_tokens=0;prior_cost=0
        if not plan.get('probe'):
            from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
            db=DurableAuthoringBudget(ledger,workspace=auth.workspace,cap=binding['cap_micro_usd'],read_only=True)
            phases=db.phase_state(plan['cycle']);order=('AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY')
            current=phases['PHASE_REQUEST_'+request.role]
            from .authoring_e import request_fingerprint
            require(current and current['request_sha256']==request_fingerprint(request,auth) and current['input_upper']==input_upper and current['output_upper']==request.output_cap and current['cost_upper_micro_usd']==request.cap(),'E_PHASE_REQUEST_BINDING')
            for previous in order[:order.index(request.role)]:
                event=phases['PHASE_REQUEST_'+previous];row=db.read_attempt(plan['cycle'],previous)
                require(event and row['status']=='SETTLED','E_PHASE_PARENT_NOT_SETTLED')
                prior_tokens+=settled_usage(row,event) if known_profile_hash(grant['proof'].get('technical_capacity_sha256')) else event['input_upper']+event['output_upper'];prior_cost+=row['cost']
        current_tokens=input_upper+request.output_cap
        for scope in BUDGET_SCOPES:
            tokens=role['total_upper'] if scope=='request' else prior_tokens+current_tokens
            if scope in ('day','workspace'):
                from .authoring_continuation_scope import limit
                tokens=min(tokens,limit(root,base[scope].max_tokens,base['workspace'].max_tokens) if scope=='day' else base[scope].max_tokens)
            base[scope]=BudgetScopeLimit(tokens,base[scope].max_cost_usd)
            if scope!='request':usage[scope]=BudgetScopeUsage(prior_tokens,prior_cost/1000000)
        return replace(normal,scopes=base,policy_id='IE-E-TECHNICAL-TOKENS/1:'+grant['sha256']),usage
    for scope in BUDGET_SCOPES:
        tokens=role['total_upper'] if scope=='request' else plan['cycle_tokens_upper']
        if 'role_access_routes' in grant and scope in ('day','workspace'):tokens=min(tokens,base[scope].max_tokens)
        base[scope]=BudgetScopeLimit(tokens,base[scope].max_cost_usd)
        if scope!='request':usage[scope]=BudgetScopeUsage(plan['cycle_tokens_upper']-role['total_upper'],(plan['cycle_cost_reserve_micro_usd']-role['cost_reserve_micro_usd'])/1000000)
    return replace(normal,scopes=base,policy_id='IE-E-TECHNICAL-TOKENS/1:'+grant['sha256']),usage


def route_failure(request,route,policy,usage):
    failed=next((r for r in route.decision_trace if not r.eligible),None)
    record={'role':request.role,'allowed':False,'stage':failed.rejected_at if failed else 'route','reason':failed.reasons[0] if failed and failed.reasons else route.blocked_reason,'access_route_id':failed.access_route_id if failed else None}
    if failed and failed.estimate:
        estimate=failed.estimate;decision=TokenBudgetEnforcer(policy).evaluate(estimate,usage=usage)
        if decision.blocked_scope:
            scope=decision.blocked_scope;values=decision.projected[scope];is_tokens=decision.reason=='hard-token-budget-exceeded'
            record['budget']={'scope':scope,'kind':'tokens' if is_tokens else 'USD','estimated':values['tokens'] if is_tokens else values['cost_usd'],'limit':values['token_limit'] if is_tokens else values['cost_limit_usd'],'input_upper':estimate.input_tokens,'output_upper':estimate.output_tokens}
    return record
