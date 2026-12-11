"""Owner configuration overlay for the existing Gateway catalogue.

Registration is offline and grants neither competence nor egress. Effective
roles still require independently approved, hash-pinned server evidence and
the existing provider policy, source authority, consent and budget checks.
"""
from pathlib import Path
import json,os,tempfile,re
from copy import deepcopy
from devpilot_core.policy.authoring_budget import require,sha,digest,canonical
from devpilot_core.validation.authoring_identity import _physical_d_path,strict_json

REL=Path('outputs/settings/model_gateway_external_catalogue/current.json')
COLLECTIONS={'models':'model_id','access_routes':'access_route_id','providers':'provider_id'}

def load(root):
    p=Path(root)/REL
    if not p.is_file():return {'schema':'IE-E-GATEWAY-CONFIG/1','revision':0,'bundle':{},'bundle_sha256':digest({})}
    _physical_d_path(p);data=strict_json(p.read_bytes())
    require(data['schema']=='IE-E-GATEWAY-CONFIG/1' and type(data['revision']) is int and data['revision']>0 and digest(data['bundle'])==data['bundle_sha256'],'E_GATEWAY_CONFIG_DRIFT')
    return data

def merge(base,bundle):
    payload=deepcopy(base)
    for collection,key in COLLECTIONS.items():
        values={row[key]:row for row in payload[collection]}
        values.update({row[key]:row for row in bundle.get(collection,[])})
        payload[collection]=list(values.values())
    return payload

def effective_policy(root,policy):
    data=load(root);roles={digest(r):r for r in policy.get('role_authorities',[])}
    for row in data['bundle'].get('role_authorities',[]):roles[digest(row)]=row
    return {**policy,'role_authorities':list(roles.values())}

def _no_raw_credentials(value):
    if isinstance(value,dict):
        for k,v in value.items():
            require(k.lower() not in {'api_key','password','token','access_token','authorization','secret','client_secret','credential'},'E_GATEWAY_RAW_CREDENTIAL_DENIED')
            if k=='secret_ref':require(type(v) is str and re.fullmatch('[A-Z][A-Z0-9_]{2,79}',v),'E_GATEWAY_SECRET_REFERENCE')
            _no_raw_credentials(v)
    elif isinstance(value,list):
        for v in value:_no_raw_credentials(v)

def validate(root,bundle):
    from .catalog import ModelCapabilityCatalog
    from .authoring_role_binding import resolve_catalogue
    from devpilot_core.policy import SecretGuard
    require(type(bundle) is dict and set(bundle)<={'models','access_routes','providers','role_authorities'},'E_GATEWAY_CONFIG_FIELDS')
    raw=canonical(bundle);require(len(raw)<=262144,'E_GATEWAY_CONFIG_SIZE');_no_raw_credentials(bundle)
    require(SecretGuard(root).scan_text(raw.decode(),subject='gateway-external-configuration').effect.value=='allow','E_GATEWAY_CONFIG_SECRET')
    for key in COLLECTIONS:
        rows=bundle.get(key,[]);require(type(rows) is list and len(rows)<=64,'E_GATEWAY_CONFIG_ROWS')
        ids=[r.get(COLLECTIONS[key]) for r in rows];require(all(type(k) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}',k) for k in ids) and len(ids)==len(set(ids)),'E_GATEWAY_CONFIG_IDENTITIES')
    require(type(bundle.get('role_authorities',[])) is list and len(bundle.get('role_authorities',[]))<=64,'E_GATEWAY_CONFIG_ROLES')
    for model in bundle.get('models',[]):
        require(type(model.get('canonical_model_id')) is str and model['canonical_model_id'].strip() and type(model.get('model_version')) is str and model['model_version'].strip() and type(model.get('model_family')) is str and model['model_family'].strip(),'E_MODEL_IDENTITY_UNCERTAIN')
        require(model.get('cost',{}).get('state') in ('known','unknown'),'E_GATEWAY_TARIFF_STATE')
    for route in bundle.get('access_routes',[]):require(route.get('external_api') is True and route.get('locality')=='remote' and route.get('runtime_enabled') is False,'E_GATEWAY_EXTERNAL_DISABLED_ONLY')
    for provider in bundle.get('providers',[]):require(provider.get('external_api') is True and provider.get('runtime_enabled') is False,'E_GATEWAY_EXTERNAL_DISABLED_ONLY')
    base=strict_json((Path(root)/ModelCapabilityCatalog.DEFAULT_PATH).read_bytes())
    catalog=ModelCapabilityCatalog(root,payload=merge(base,bundle))
    # Validate declared authorities against server evidence. A model without a
    # declared authority is allowed to register but stays non-executable.
    policy=strict_json((Path(root)/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging']
    _,denied=resolve_catalogue(root,catalog,{**policy,'role_authorities':bundle.get('role_authorities',[])},include_configuration=False)
    require(not denied,'E_GATEWAY_AUTHORITY_INVALID')
    return {'models':[r['model_id'] for r in bundle.get('models',[])],'routes':[r['access_route_id'] for r in bundle.get('access_routes',[])],'authorities_verified':len(bundle.get('role_authorities',[])),'permissions_granted':False,'model_calls':0}

def register(root,body,actor):
    from devpilot_core.workspace.runtime_fence import runtime_fence
    root=Path(root)
    with runtime_fence(root,exclusive=True,name='model-gateway-catalogue'):
        current=load(root);require(body.get('expected_revision')==current['revision'],'E_GATEWAY_CONFIG_STALE')
        bundle=body.get('bundle');summary=validate(root,bundle)
        plan={'base_revision':current['revision'],'bundle_sha256':digest(bundle),'summary':summary,'actor':actor}
        plan_sha=digest(plan)
        if body.get('confirmed') is not True:return {'status':'CONFIG_REVIEW_REQUIRED','plan':plan,'plan_sha256':plan_sha}
        require(body.get('expected_plan_sha256')==plan_sha,'E_GATEWAY_CONFIG_PLAN_STALE')
        folder=(root/REL).parent;folder.mkdir(parents=True,exist_ok=True);_physical_d_path(folder)
        updated={'schema':'IE-E-GATEWAY-CONFIG/1','revision':current['revision']+1,'bundle':bundle,'bundle_sha256':digest(bundle),'prior_sha256':digest(current),'actor':actor,'permissions_granted':False}
        history=folder/(str(updated['revision'])+'-'+updated['bundle_sha256']+'.json')
        if history.exists():require(history.read_bytes()==canonical(updated),'E_GATEWAY_CONFIG_COLLISION')
        else:
            with history.open('xb') as f:f.write(canonical(updated));f.flush();os.fsync(f.fileno())
        fd,tmp=tempfile.mkstemp(prefix='.gateway-',dir=folder)
        try:
            with os.fdopen(fd,'wb') as f:f.write(canonical(updated));f.flush();os.fsync(f.fileno())
            require(load(root)==current,'E_GATEWAY_CONFIG_STALE');os.replace(tmp,root/REL)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        return {'status':'CONFIG_REGISTERED_NOT_GRANTED','revision':updated['revision'],'summary':summary,'model_calls':0,'restart_required':False}
