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
        return digest({k:route.get(k) for k in ('model_id','canonical_model_id','model_version','provider_id','access_route','transport','endpoint','secret_ref','roles','price_ref','price','max_input_tokens','max_output_tokens','context_tokens','proof_sha256')})
    from devpilot_core.modeling.authoring_e import MODELS
    return digest({'legacy_receipt_identity':list(MODELS[identity])})
def provider_kind(identity):
    r=resolved_route(identity)
    return r['transport'] if r else 'openai-responses' if identity=='openai' else 'anthropic-messages'

def resolve_catalogue(root,catalog,policy,*,audit_only=False,include_configuration=True):
    from .external_catalogue import effective_policy
    if include_configuration:policy=effective_policy(root,policy)
    routes={};denied=[]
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
            require('product-vision' in proof['artifact_types'] and proof['competence_verified'] is True and proof['privacy_terms_verified'] is True and proof['license_verified'] is True and proof['retention_verified'] is True and proof['independent_evidence_refs'],'E_ROLE_GOVERNANCE_MISSING')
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
            routes[key]={**entry,'canonical_model_id':canonical_id,'key':key,'host':endpoint.hostname,'path':endpoint.path,'proof_sha256':sha(raw),'proof':proof,'freshness':'expired' if time.time()>=proof['expires_at'] else 'current','audit_only':audit_only}
        except (KeyError,StopIteration,ValueError,OSError,TypeError) as exc:reason=str(exc) if str(exc).startswith('E_') else 'E_ROLE_AUTHORITY_INCOMPLETE'
        if reason:denied.append({'id':mid or 'unknown','reason':reason})
    ROUTES.set(routes);return routes,denied

def cost_upper(identity,input_tokens,output_tokens):
    route=resolved_route(identity)
    if not route:return ((5*input_tokens+1)//2 if identity=='openai' else 2*input_tokens)+10*output_tokens
    require(output_tokens<=route['max_output_tokens'],'E_CONTEXT_OUTPUT_CAP')
    prices=route['price'];rates=[Decimal(str(prices[k])) for k in ('input_per_1k_usd','cache_read_per_1k_usd','cache_write_per_1k_usd') if k in prices]
    return int(((max(rates)*input_tokens+Decimal(str(prices['output_per_1k_usd']))*output_tokens)*1000).to_integral_value(rounding=ROUND_CEILING))

def mode_policy(root,workspace,requested,policy):
    decision=policy.get('q2_scope_decisions',{}).get(workspace,{})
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
