"""Server-owned technical token addendum, bound to the existing SINGLE grant.

No global-policy write, monetary expansion, consent renewal or cycle identity.
The existing router, request serializer and durable per-role slots still apply.
"""
from dataclasses import replace
from pathlib import Path
from decimal import Decimal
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


def load_technical_scope(root,binding,auth):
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


def token_plan(root,binding,auth,author,caps,*,context_sha256):
    grant=load_technical_scope(root,binding,auth)
    if grant is None:return None
    from .authoring_e import MAX_INPUT
    from devpilot_core.application.authoring_engine_e import EVAL_CAP,REFINE_CAP
    proof=grant['proof'];roles={}
    require(proof['max_input_upper_per_role']<=MAX_INPUT and len(caps)<=proof['max_external_dispatches'],'E_TOKEN_SCOPE_PLAN_LIMIT')
    for role,provider in auth.role_providers:
        incoming=author.upper() if role=='AUTHOR' else MAX_INPUT
        outgoing=author.output_cap if role=='AUTHOR' else REFINE_CAP if role=='REFINER' else EVAL_CAP
        require(incoming<=proof['max_input_upper_per_role'] and outgoing<=proof['max_output_by_role'][role] and incoming+outgoing<=proof['max_theoretical_total_tokens_per_request'],'E_TOKEN_SCOPE_ROLE_ENVELOPE_EXCEEDED')
        roles[role]={'provider':provider,'input_upper':incoming,'output_upper':outgoing,'total_upper':incoming+outgoing,'cost_reserve_micro_usd':caps[role]}
    total=sum(r['total_upper'] for r in roles.values())
    require(total<=proof['max_theoretical_total_tokens_per_cycle'],'E_TOKEN_SCOPE_CYCLE_ENVELOPE_EXCEEDED')
    cycle=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':context_sha256,'strategy':binding['strategy'],'refinement':binding['refinement'],'caps':caps})
    return {'schema':'IE-E-TOKEN-PLAN/1','technical_sha256':grant['sha256'],'parent_sha256':grant['parent_sha256'],'authorization_sha256':auth.binding_sha256,'source_set_sha256':auth.source_set_sha256,'cycle':cycle,'roles':roles,'cycle_tokens_upper':total,'cycle_cost_reserve_micro_usd':sum(caps.values())}


def effective_budget(root,binding,auth,request,*,plan=None,access_route_id,provider_id,model_id,input_upper):
    """One immutable constructor for forecast and actual dispatch, both routes."""
    normal=TokenBudgetPolicy.load(root);cap=binding['cap_micro_usd']/1000000
    base={s:BudgetScopeLimit(normal.scopes[s].max_tokens,min(normal.scopes[s].max_cost_usd,cap) if normal.scopes[s].max_cost_usd is not None else cap) for s in BUDGET_SCOPES}
    if plan is None:return replace(normal,scopes=base),{}
    grant=load_technical_scope(root,binding,auth)
    require(grant and plan['technical_sha256']==grant['sha256'] and plan['parent_sha256']==grant['parent_sha256'] and plan['authorization_sha256']==auth.binding_sha256 and plan['source_set_sha256']==auth.source_set_sha256,'E_TOKEN_SCOPE_PLAN_BINDING')
    role=plan['roles'].get(request.role)
    require(role and role['provider']==request.provider and model_id==grant['parent']['model_roles'][request.role] and grant['access_routes'].get(provider_id)==access_route_id,'E_TOKEN_SCOPE_ROUTE_MISMATCH')
    require(input_upper<=role['input_upper'] and request.output_cap<=role['output_upper'],'E_TOKEN_SCOPE_ROLE_ENVELOPE_EXCEEDED')
    from .authoring_e import MODELS
    from .authoring_role_binding import resolved_route
    require(input_upper+request.output_cap<=MODELS[request.provider][4],'E_TOKEN_SCOPE_MODEL_CONTEXT_EXCEEDED')
    dynamic=resolved_route(request.provider)
    if dynamic:require(input_upper<=dynamic['max_input_tokens'] and request.output_cap<=dynamic['max_output_tokens'],'E_TOKEN_SCOPE_PROVIDER_ENVELOPE_EXCEEDED')
    from .catalog import ModelCapabilityCatalog
    model=next(m for m in ModelCapabilityCatalog(root).payload['models'] if m['model_id']==model_id and m['provider_id']==provider_id)
    require(model['context_window']['state']=='known' and input_upper+request.output_cap<=model['context_window']['tokens'],'E_TOKEN_SCOPE_MODEL_CONTEXT_EXCEEDED')
    ledger=Path(root)/'outputs/authoring_e'/auth.workspace/'budget.sqlite'
    if ledger.exists():
        from devpilot_core.validation.authoring_identity import _physical_d_path
        _physical_d_path(ledger)
        with sqlite3.connect(ledger.resolve().as_uri()+'?mode=ro',uri=True) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='limited_authority_cycles'").fetchone():
                consumed=db.execute('SELECT cycle,binding FROM limited_authority_cycles WHERE authority=? AND workspace=?',(grant['parent_sha256'],auth.workspace)).fetchone()
                require(consumed is None or consumed==(plan['cycle'],auth.binding_sha256),'E_SINGLE_AUTHORITY_CYCLE_CONSUMED')
    require(sum(r['total_upper'] for r in plan['roles'].values())==plan['cycle_tokens_upper']<=grant['proof']['max_theoretical_total_tokens_per_cycle'],'E_TOKEN_SCOPE_CYCLE_ENVELOPE_EXCEEDED')
    usage={}
    for scope in BUDGET_SCOPES:
        tokens=role['total_upper'] if scope=='request' else plan['cycle_tokens_upper']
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
