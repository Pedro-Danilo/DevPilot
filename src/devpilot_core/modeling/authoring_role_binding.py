"""Resolve exact model authorities from existing Gateway policy/catalogue.

Additional identities have no default grant. Competence and scope come from
hash-pinned server evidence, never fields supplied by a browser or a key.
"""
from pathlib import Path
from contextvars import ContextVar
from collections.abc import MutableMapping
from decimal import Decimal,ROUND_CEILING
from urllib.parse import urlsplit
import json,time,os
from devpilot_core.policy.authoring_budget import require,sha,digest

ROUTES=ContextVar('authoring_model_routes',default={})
# Bound by the authenticated ordinary coordinator for one operation only.
# None retains the exact historical workspace contract.
ARTIFACT_SCOPE=ContextVar('authoring_artifact_scope',default=None)

def scope_decision(policy,workspace,artifact_key=None,*,root=None):
    scope=ARTIFACT_SCOPE.get()
    key=artifact_key or (scope['artifact_key'] if scope and scope['artifact_key']['workspace_id']==workspace else None)
    if key is None:return policy.get('q2_scope_decisions',{}).get(workspace,{})
    decision=policy.get('artifact_scope_decisions',{}).get(workspace,{}).get(digest(key),{})
    if not decision and root is not None:
        from .external_catalogue import registered_scope
        decision=registered_scope(root,workspace,key)
    require(not decision or decision.get('artifact_key')==key,'E_ARTIFACT_MODE_SCOPE')
    return decision

class ContextModels(MutableMapping):
    def __init__(self,base):self.base=base
    def __getitem__(self,k):
        r=ROUTES.get().get(k)
        return (r['model_id'],r['host'],r['path'],r['secret_ref'],r['context_tokens']) if r else self.base[k]
    def __setitem__(self,k,v):self.base[k]=v
    def __delitem__(self,k):del self.base[k]
    def __iter__(self):return iter(dict.fromkeys([*self.base,*ROUTES.get()]))
    def __len__(self):return len(set(self.base)|set(ROUTES.get()))

def resolved_route(identity):return ROUTES.get().get(identity)
def canonical_model(identity):
    route=resolved_route(identity)
    if route:return route.get('canonical_model_id',route['model_id'])
    # Historical transport keys are retained only to read old exact receipts.
    from devpilot_core.modeling.authoring_e import MODELS
    return MODELS[identity][0]

def independent_models(first,second):
    return first is not None and second is not None and canonical_model(first)!=canonical_model(second)

def role_fingerprint(identity):
    route=resolved_route(identity)
    if route:
        return digest({k:route.get(k) for k in ('model_id','canonical_model_id','model_version','provider_id','access_route','transport','endpoint','secret_ref','roles','price_ref','price','max_input_tokens','max_output_tokens','context_tokens','proof_sha256')} | ({'technical_capacity_sha256':route['technical_capacity_sha256'],'technical_input_upper':route['technical_input_upper']} if route.get('technical_capacity_sha256') else {}))
    from devpilot_core.modeling.authoring_e import MODELS
    return digest({'legacy_receipt_identity':list(MODELS[identity])})
def provider_kind(identity):
    r=resolved_route(identity)
    return r['transport'] if r else 'openai-responses' if identity=='openai' else 'anthropic-messages'

PILOT_EXTENSION='LIMITED_REFINEMENT_PILOT_PENDING_MATERIAL/1'
# Separate prospective scope; the historical proofs and fingerprints stay immutable.
NEXT_DECISION='DEC-IE-I42-DEF-PILOT-20261214'
NEXT_FAMILIES={'stakeholders':('STAKEHOLDERS','mip.artifact.phase03.01'),
               'product-vision':('BUSINESS_ANALYSIS','mip.artifact.phase02.02'),
               'mvp-scope':('BUSINESS_ANALYSIS','mip.artifact.phase02.03')}
NEXT_BASE_REFS={'docs/validation/IE_I42_ROLE_OPENAI.json','docs/validation/IE_I42_ROLE_ANTHROPIC.json'}

def _exact_next_key(key):
    if not key or key.get('workspace_id')!='i42-validacion':return False
    pair=NEXT_FAMILIES.get(key.get('semantic_type'))
    return bool(pair and key=={'workspace_id':'i42-validacion','semantic_type':key['semantic_type'],'stage':pair[0],'artifact_id':pair[1]})

def _pilot_key_matches(proof,key,root=None):
    if proof.get('decision_id') in ('DEC-IE-I43-BLOCK-20261215','DEC-IE-I44-OWNER-EQUIVALENCE-20261215'):
        from devpilot_core.application.pre_code_blocks import scope_key
        return root is not None and scope_key(root,key,block='I04' if proof['decision_id']=='DEC-IE-I44-OWNER-EQUIVALENCE-20261215' else 'I03')
    if proof.get('decision_id')==NEXT_DECISION:return _exact_next_key(key)
    return key=={'semantic_type':'business-case','workspace_id':'i42-validacion','artifact_id':'mip.artifact.phase02.01','stage':'BUSINESS_ANALYSIS'}


def _pilot_extension(root,policy,entry,proof,*,audit_only):
    """Owner admission, NOT verified empirical refinement competence. Preserve base proof.
    Only exact historical native roles in the one designated low-risk validation workspace/family.
    Scope/cost/consent of the cycle remain separately enforced by the ordinary engine.
    """
    admission=proof.get('pilot_admission',{})
    block=proof.get('decision_id') in ('DEC-IE-I43-BLOCK-20261215','DEC-IE-I44-OWNER-EQUIVALENCE-20261215')
    successor=proof.get('decision_id')==NEXT_DECISION
    if block:
        from devpilot_core.application.pre_code_blocks import load
        spec=load(root,block='I04' if proof['decision_id']=='DEC-IE-I44-OWNER-EQUIVALENCE-20261215' else 'I03');require(spec and spec['scope']=='E_LIMITED_PILOT' and entry in spec['role_authorities'],'E_ROLE_BLOCK_ADMISSION')
        families=[r['dependency']['artifact_type'] for r in spec['stages']]
    else:families=list(NEXT_FAMILIES) if successor else ['business-case']
    require(proof.get('competence_verified') is False and proof.get('qualification')==PILOT_EXTENSION
            and proof.get('artifact_types')==families and proof.get('workspace_ids')==['i42-validacion']
            and proof.get('all_owner_workspaces') is not True and proof.get('material_qualification_pending') is True
            and proof.get('decision_id') in ('DEC-IE-I42-REFINE-PILOT-20261213',NEXT_DECISION,'DEC-IE-I43-BLOCK-20261215','DEC-IE-I44-OWNER-EQUIVALENCE-20261215')
            and proof.get('data_classes')==['OWNER_AUTHORIZED_WORKSPACE_STAGING'],'E_ROLE_PILOT_ADMISSION_SCOPE')
    expected={'openai':('gpt-6.1-sol','AUTHOR','REFINER'),'anthropic':('claude-sonnet-5-5','EVALUATOR_PRIMARY','REEVAL_PRIMARY')}
    require(entry['provider_id'] in expected,'E_ROLE_PILOT_ADMISSION_SCOPE')
    model,base_role,extra_role=expected[entry['provider_id']]
    require(entry['model_id']==model and set(entry['roles'])=={base_role,extra_role} and set(proof['roles'])=={base_role,extra_role},'E_ROLE_PILOT_ADMISSION_SCOPE')
    native=policy.get('providers',{}).get(entry['provider_id'],{})
    require(native.get('model')==model and native.get('access_route')==entry['access_route'] and native.get('endpoint')==entry['endpoint'] and {base_role,extra_role}<=set(native.get('roles',[])),'E_ROLE_PILOT_LEGACY_SCOPE')
    parents=[r for r in policy['role_authorities'] if r.get('authority_ref')==admission.get('base_ref') and r.get('authority_sha256')==admission.get('base_sha256')]
    require(len(parents)==1,'E_ROLE_PILOT_BASE_MISSING');parent=parents[0]
    require(parent['roles']==[base_role] and all(entry.get(k)==parent.get(k) for k in ('model_id','model_version','provider_id','access_route','transport','endpoint','secret_ref','price_ref','price','context_tokens','max_input_tokens','max_output_tokens')),'E_ROLE_PILOT_BASE_DRIFT')
    base_path=Path(parent['authority_ref']);require(not base_path.is_absolute() and '..' not in base_path.parts and base_path.parts[:2]==('docs','validation'),'E_ROLE_PILOT_BASE_DRIFT')
    raw=(Path(root)/base_path).read_bytes();require(sha(raw)==parent['authority_sha256'],'E_ROLE_PILOT_BASE_DRIFT');base=json.loads(raw)
    require(base.get('status')=='APPROVED' and base.get('competence_verified') is True and 'business-case' in base.get('artifact_types',[]) and base.get('workspace_ids')==['i42-validacion'] and proof['expires_at']<=base['expires_at'] and (audit_only or time.time()<base['expires_at']),'E_ROLE_PILOT_BASE_DRIFT')
    require(admission.get('evidence_ref')==(spec['role_basis_ref'] if block else 'docs/validation/IE_I42_DEF_BASIS.json' if successor else 'docs/validation/IE_I42_REFINE_BASIS.json'),'E_ROLE_PILOT_EVIDENCE')
    if successor or block:require(admission.get('base_ref') in NEXT_BASE_REFS,'E_ROLE_PILOT_BASE_DRIFT')
    raw=(Path(root)/admission['evidence_ref']).read_bytes();require(sha(raw)==admission.get('evidence_sha256'),'E_ROLE_PILOT_EVIDENCE');record=json.loads(raw)
    if block:require(admission['evidence_sha256']==spec['role_basis_sha256'],'E_ROLE_BLOCK_ADMISSION')
    expected_scope={'workspace_ids':spec['workspace_ids'],'semantic_types':families} if block else {'workspace_id':'i42-validacion','semantic_types':families} if successor else {'workspace_id':'i42-validacion','semantic_type':'business-case'}
    require(record.get('decision_id')==proof['decision_id'] and record.get('material_refiner_verified') is False and record.get('scope')==expected_scope,'E_ROLE_PILOT_EVIDENCE')
    return parent['authority_sha256']

def resolve_catalogue(root,catalog,policy,*,audit_only=False,include_configuration=True,artifact_key=None):
    from .external_catalogue import effective_policy
    if include_configuration:policy=effective_policy(root,policy)
    scope=ARTIFACT_SCOPE.get();key=artifact_key or (scope['artifact_key'] if scope else None)
    semantic=key['semantic_type'] if key else None
    artifact_scope_key=key
    from devpilot_core.application.pre_code_blocks import block_for_key
    block_key=block_for_key(root,artifact_scope_key) if artifact_scope_key else None
    if block_key and include_configuration:
        spec=block_key;policy={**policy,'role_authorities':[*policy.get('role_authorities',[]),*spec['role_authorities']]}
    known={r['semantic_type'] for r in json.loads((Path(root)/'docs/validation/artifact_profiles.json').read_bytes())['authoring_bindings']['bindings']}
    routes={};denied=[];extensions={};ambiguous=set();parents={}
    for entry in policy.get('role_authorities',[]):
        mid=entry.get('model_id');reason=None
        try:
            model=next(m for m in catalog.payload['models'] if m['model_id']==mid and m['provider_id']==entry['provider_id'])
            route=catalog.access_route(entry['access_route'])
            require(route and route.model_id==mid and route.provider_id==entry['provider_id'] and route.external_api,'E_ROLE_ROUTE_INVALID')
            require(entry['transport'] in ('openai-responses','anthropic-messages'),'E_TRANSPORT_NOT_SUPPORTED')
            path=Path(entry['authority_ref']);require(not path.is_absolute() and '..' not in path.parts and path.parts[0] in ('.devpilot','docs'),'E_ROLE_AUTHORITY_PATH')
            evidence=Path(root)/path
            for p in (evidence,*evidence.parents):
                if p==Path(root).parent:break
                require(not p.is_symlink() and not getattr(p,'is_junction',lambda:False)(),'E_ROLE_AUTHORITY_PATH')
            raw=evidence.read_bytes();require(sha(raw)==entry['authority_sha256'],'E_ROLE_COMPETENCE_DRIFT');proof=json.loads(raw)
            require(proof['status']=='APPROVED' and proof['model_id']==mid and proof['model_version']==entry['model_version'] and proof['provider_id']==entry['provider_id'] and (audit_only or time.time()<proof['expires_at']),'E_ROLE_COMPETENCE_EXPIRED_OR_MISSING')
            is_extension=proof.get('qualification')==PILOT_EXTENSION
            if is_extension and artifact_scope_key is not None and not _pilot_key_matches(proof,artifact_scope_key,root):
                continue
            parent_sha=_pilot_extension(root,policy,entry,proof,audit_only=audit_only) if is_extension else None
            # A historical parent can support identity validation without granting its role in a new family.
            parent_only=not is_extension and (_exact_next_key(artifact_scope_key) or block_key) and entry['authority_ref'] in NEXT_BASE_REFS and semantic not in proof.get('artifact_types',[])
            require(type(proof['artifact_types']) is list and bool(proof['artifact_types']) and set(proof['artifact_types'])<=known and (semantic is None or semantic in proof['artifact_types'] or parent_only) and (proof['competence_verified'] is True or is_extension) and proof['privacy_terms_verified'] is True and proof['license_verified'] is True and proof['retention_verified'] is True and proof['independent_evidence_refs'],'E_ROLE_GOVERNANCE_MISSING')
            require(set(entry['roles'])<=set(proof['roles']) and proof['price_ref']==entry['price_ref'] and proof['endpoint']==entry['endpoint'] and proof['secret_ref']==entry['secret_ref'],'E_ROLE_AUTHORITY_SCOPE')
            endpoint=urlsplit(entry['endpoint']);require(endpoint.scheme=='https' and endpoint.hostname and not endpoint.username and not endpoint.password and endpoint.port in (None,443) and not endpoint.query and not endpoint.fragment,'E_ROLE_ENDPOINT')
            require(all(model['capabilities'].get(c) in ('supported','supported-model-output-only') for c in ('text_generation','structured_output')),'E_ROLE_CAPABILITY')
            require(audit_only or model.get('cost',{}).get('state')=='known','E_CATALOG_TARIFF_UNKNOWN')
            price=entry['price'];require(price['currency']=='USD' and price['state']=='known' and all(Decimal(str(price[k])).is_finite() and Decimal(str(price[k]))>0 for k in ('input_per_1k_usd','output_per_1k_usd')),'E_ROLE_TARIFF_UNKNOWN')
            require(audit_only or all(k not in model.get('cost',{}) or Decimal(str(model['cost'][k]))==Decimal(str(price[k])) for k in ('input_per_1k_usd','output_per_1k_usd','cache_read_per_1k_usd','cache_write_per_1k_usd')),'E_ROLE_CATALOG_TARIFF_DRIFT')
            require(all(Decimal(str(price[k])).is_finite() and Decimal(str(price[k]))>=0 for k in ('cache_read_per_1k_usd','cache_write_per_1k_usd')),'E_ROLE_CACHE_TARIFF_UNKNOWN')
            require(proof['price']==price and entry['context_tokens']>entry['max_output_tokens']>0 and entry['max_input_tokens']>0,'E_ROLE_LIMIT_OR_TARIFF_DRIFT')
            key='route-'+digest({'provider':entry['provider_id'],'model':mid,'version':entry['model_version'],'route':entry['access_route']})[:24]
            canonical_id=model.get('canonical_model_id',mid)
            require(type(canonical_id) is str and canonical_id.strip() and canonical_id==proof.get('canonical_model_id',mid),'E_MODEL_IDENTITY_UNCERTAIN')
            if model.get('model_version') is not None:require(model['model_version']==entry['model_version'],'E_MODEL_VERSION_DRIFT')
            if model.get('model_family') is not None:require(model['model_family']==proof.get('model_family'),'E_MODEL_FAMILY_UNCERTAIN')
            resolved={**entry,'canonical_model_id':canonical_id,'key':key,'host':endpoint.hostname,'path':endpoint.path,'proof_sha256':sha(raw),'proof':proof,'freshness':'expired' if time.time()>=proof['expires_at'] else 'current','audit_only':audit_only}
            if is_extension:
                if artifact_scope_key is not None:
                    if key in extensions:ambiguous.add(key)
                    require(key not in extensions,'E_ROLE_PILOT_DUPLICATE')
                    extensions[key]=(parent_sha,resolved)
            elif parent_only:parents[key]=resolved
            else:routes[key]=resolved
        except (KeyError,StopIteration,ValueError,OSError,TypeError) as exc:reason=str(exc) if str(exc).startswith('E_') else 'E_ROLE_AUTHORITY_INCOMPLETE'
        if reason:denied.append({'id':mid or 'unknown','reason':reason})
    for route_key,(parent_sha,extension) in extensions.items():
        base=routes.get(route_key) or parents.get(route_key) or {}
        if route_key not in ambiguous and base.get('proof_sha256')==parent_sha:routes[route_key]=extension
        else:denied.append({'id':extension['model_id'],'reason':'E_ROLE_PILOT_BASE_DRIFT'})
    from .authoring_capacity_profile import extend_route
    routes={k:extend_route(root,artifact_scope_key,v,audit_only=audit_only) for k,v in routes.items()}
    ROUTES.set(routes);return routes,denied

def cost_upper(identity,input_tokens,output_tokens):
    route=resolved_route(identity)
    if not route:return ((5*input_tokens+1)//2 if identity=='openai' else 2*input_tokens)+10*output_tokens
    require(output_tokens<=route['max_output_tokens'],'E_CONTEXT_OUTPUT_CAP')
    prices=route['price'];rates=[Decimal(str(prices[k])) for k in ('input_per_1k_usd','cache_read_per_1k_usd','cache_write_per_1k_usd') if k in prices]
    return int(((max(rates)*input_tokens+Decimal(str(prices['output_per_1k_usd']))*output_tokens)*1000).to_integral_value(rounding=ROUND_CEILING))

def mode_policy(root,workspace,requested,policy,*,artifact_key=None,binding=None):
    scope=ARTIFACT_SCOPE.get()
    artifact_key=artifact_key or (scope['artifact_key'] if scope and scope['artifact_key']['workspace_id']==workspace else None)
    decision=scope_decision(policy,workspace,artifact_key,root=root)
    if artifact_key is not None:
        reasons=[]
        if not decision:reasons.append('ARTIFACT_MODE_AUTHORITY_MISSING')
        if decision.get('risk') not in ('low','medium'):reasons.append('RISK_OR_REINFORCED_SCOPE')
        if any(decision.get(k) for k in ('sample_required','experimental','calibration_drift','material_uncertainty')):reasons.append('RISK_OR_REINFORCED_SCOPE')
        from .authoring_continuation_scope import scope_valid
        valid=bool(decision and type(decision.get('expires_at')) is int and (time.time()<decision['expires_at'] or scope_valid(decision)))
        if scope:valid=valid and decision.get('artifact_binding')==scope['binding_sha256']
        if binding:
            valid=valid and decision.get('artifact_binding')==binding.get('artifact_binding_sha256') and decision.get('source_set_sha256')==binding.get('source_snapshot',{}).get('source_set_sha256') and decision.get('cycle_revision')==binding.get('cycle_revision')
        grant=None;error=None
        try:
            from .limited_single_authority import load_limited_single
            grant=load_limited_single(root,workspace,policy,artifact_key=artifact_key)
        except (ValueError,OSError,KeyError,TypeError) as exc:error=str(exc) if str(exc).startswith('E_') else 'E_SINGLE_AUTHORITY_INVALID'
        required='DUAL' if reasons else 'SINGLE_PILOT_UNCALIBRATED'
        allowed=requested=='DUAL' or requested==required
        execution=valid and allowed and (decision.get('dual_authorized') is True if requested=='DUAL' else grant is not None and not reasons)
        return {'limited_authority':grant if requested!='DUAL' else None,'authority_error':error,'requested':requested,'required':required,'allowed':allowed,'reasons':reasons,'calibrated':False,'material_authorization':execution,'execution_authorized':execution,'ordinary_mode':'SINGLE_PILOT_UNCALIBRATED','prospective_amendment':False,'authority_state':'ARTIFACT_SCOPE_PRESENT' if execution else 'ARTIFACT_SCOPE_NOT_AUTHORIZED','dual_material':'REQUIRED_FOR_REINFORCED_SCOPE'}

    # Absence never grants the contractual SINGLE exception. Technical
    # configuration remains inspectable; live execution is separately denied.
    reasons=[]
    if decision.get('risk') in ('high','critical') or decision.get('sample_required') or decision.get('experimental') or decision.get('calibration_drift'):reasons.append('RISK_OR_REINFORCED_SCOPE')
    single_authorized=False;limited_authority=None;authority_error=None
    try:
        from .limited_single_authority import load_limited_single
        limited_authority=load_limited_single(root,workspace,policy)
        single_authorized=limited_authority is not None
    except (KeyError,ValueError,OSError,TypeError) as exc:
        authority_error=str(exc) if str(exc).startswith('E_SINGLE_') else 'E_SINGLE_AUTHORITY_INVALID'
    amendment=False
    try:
        data=json.loads((Path(root)/'.devpilot/modeling/i01_single_ux_policy_v5.json').read_bytes())
        ref=Path(data['amendment_ref']);require(not ref.is_absolute() and '..' not in ref.parts and ref.parts[0]=='docs','E_MODE_AUTHORITY_PATH')
        amendment=data['schema']=='IE-I01-SINGLE-UX/1' and data['ordinary_mode']=='SINGLE_PILOT_UNCALIBRATED' and data['material_authorization_granted'] is False and sha((Path(root)/ref).read_bytes())==data['amendment_sha256']
    except (OSError,ValueError,KeyError,TypeError):pass
    if not single_authorized and not amendment:reasons.append('I01_DUAL_MATERIAL_REQUIRED')
    required='DUAL' if reasons else 'SINGLE_PILOT_UNCALIBRATED'
    material=single_authorized
    allowed=requested=='DUAL' or requested==required
    if limited_authority and 'model_roles' in limited_authority['proof']:
        allowed=requested==required=='SINGLE_PILOT_UNCALIBRATED'
    return {'limited_authority':limited_authority,'authority_error':authority_error,'requested':requested,'required':required,'allowed':allowed,'reasons':reasons,'calibrated':False,'material_authorization':material,'execution_authorized':allowed and (requested=='DUAL' or material),'ordinary_mode':'SINGLE_PILOT_UNCALIBRATED','prospective_amendment':amendment,'authority_state':'LIMITED_SCOPE_AUTHORITY_PRESENT' if material else 'MATERIAL_AUTHORITY_NOT_PRESENT','dual_material':'DEFERRED_NO_EVIDENCE' if amendment else 'ORIGINAL_CONTRACT'}
