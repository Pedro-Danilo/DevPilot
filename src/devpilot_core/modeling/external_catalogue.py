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


PREFERENCE_ROLES=('author_route','evaluator_route','refiner_route')

def technical_routes(root,bundle=None):
    from .catalog import ModelCapabilityCatalog
    base=strict_json((Path(root)/ModelCapabilityCatalog.DEFAULT_PATH).read_bytes())
    data=merge(base,load(root)['bundle'] if bundle is None else bundle)
    models={m['model_id']:m for m in data['models']}
    return [{'id':row['access_route_id'],'model_id':row['model_id'],'provider_id':row['provider_id'],
             'canonical_model_id':models[row['model_id']].get('canonical_model_id',row['model_id']),
             'model_version':models[row['model_id']].get('model_version'),
             'context_window':models[row['model_id']].get('context_window'),
             'cost':models[row['model_id']].get('cost',{})}
            for row in data['access_routes'] if row.get('external_api') is True and row.get('locality')=='remote'
            and row['model_id'] in models and models[row['model_id']].get('capabilities',{}).get('text_generation') in ('supported','supported-model-output-only')
            and models[row['model_id']].get('capabilities',{}).get('structured_output') in ('supported','supported-model-output-only')]

def validate_preferences(root,bundle):
    values=bundle.get('workspace_preferences',{})
    require(type(values) is dict and len(values)<=256,'E_GATEWAY_PREFERENCES')
    routes={r['id']:r for r in technical_routes(root,bundle)}
    for ws,p in values.items():
        require(type(ws) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',ws) and ws not in ('.','..'),'E_GATEWAY_PREFERENCE_WORKSPACE')
        require(type(p) is dict and set(p)=={'author_route','evaluator_route','refiner_route','strategy','refinement'},'E_GATEWAY_PREFERENCES')
        require(p['strategy'] in ('A0','B0-H') and type(p['refinement']) is bool,'E_GATEWAY_PREFERENCES')
        a,j,f=(p[k] for k in PREFERENCE_ROLES)
        require(type(a) is str and type(j) is str and a in routes and j in routes,'E_GATEWAY_PREFERENCE_ROUTE')
        require(routes[a]['canonical_model_id']!=routes[j]['canonical_model_id'],'E_GATEWAY_PREFERENCE_INDEPENDENCE')
        require((not p['refinement'] and f is None) or (p['refinement'] and type(f) is str and f in routes and routes[f]['canonical_model_id']!=routes[j]['canonical_model_id']),'E_GATEWAY_PREFERENCE_INDEPENDENCE')
    return values

def _approved_reference(root,ref):
    require(type(ref) is str and len(ref)<=300 and '\\' not in ref and ':' not in ref,'E_GATEWAY_PROOF_PATH')
    rel=Path(ref)
    require(not rel.is_absolute() and '..' not in rel.parts and len(rel.parts)>=3 and tuple(rel.parts[:2]) in (('docs','validation'),('.devpilot','modeling')) and rel.suffix=='.json','E_GATEWAY_PROOF_PATH')
    path=Path(root).resolve()/rel;_physical_d_path(path)
    require(path.is_file() and path.stat().st_size<=65536,'E_GATEWAY_PROOF_SIZE')
    raw=path.read_bytes();proof=strict_json(raw)
    require(type(proof) is dict and proof.get('fixture_only') is not True,'E_GATEWAY_FIXTURE_NOT_AUTHORITY')
    return proof,sha(raw)

def adopt_role_reference(root,bundle,request):
    """Materialize a registration row from exact existing server evidence.

    No new model, endpoint, role, tariff, credential or proof is manufactured.
    The same validate/resolve_catalogue used by advanced registration is final.
    """
    require(type(request) is dict and set(request)=={'route_id','authority_ref'},'E_GATEWAY_REUSE_REQUEST')
    route=next((r for r in technical_routes(root,bundle) if r['id']==request['route_id']),None)
    require(route is not None,'E_GATEWAY_REUSE_ROUTE_UNKNOWN')
    proof,h=_approved_reference(root,request['authority_ref'])
    require(proof.get('status')=='APPROVED' and proof.get('model_id')==route['model_id'] and proof.get('provider_id')==route['provider_id'],'E_GATEWAY_REUSE_IDENTITY')
    require(proof.get('access_route')==route['id'],'E_GATEWAY_REUSE_ROUTE_PROOF_REQUIRED')
    fields=('model_id','provider_id','model_version','transport','endpoint','roles','secret_ref','price_ref','price','context_tokens','max_input_tokens','max_output_tokens')
    require(all(k in proof for k in fields) and all(type(proof.get(k)) is str and proof[k].strip() for k in ('model_version','model_family','price_ref','secret_ref','endpoint','transport')),'E_GATEWAY_REUSE_PROOF_INCOMPLETE')
    require(type(proof.get('roles')) is list and bool(proof['roles']) and all(type(role) is str for role in proof['roles']) and len(set(proof['roles']))==len(proof['roles']) and set(proof['roles'])<={'AUTHOR','REFINER','EVALUATOR_PRIMARY','REEVAL_PRIMARY','EVALUATOR_SECONDARY','REEVAL_SECONDARY'},'E_GATEWAY_REUSE_ROLES')
    row={k:proof[k] for k in fields};row.update(access_route=route['id'],authority_ref=request['authority_ref'],authority_sha256=h)
    require(all(type(row[k]) is int and row[k]>0 for k in ('context_tokens','max_input_tokens','max_output_tokens')) and row['max_input_tokens']+row['max_output_tokens']<=row['context_tokens'],'E_GATEWAY_REUSE_LIMITS')
    window=route.get('context_window') or {};require(window.get('state')=='known' and row['context_tokens']<=window.get('tokens',0),'E_GATEWAY_REUSE_LIMITS')
    require(proof.get('canonical_model_id')==route['canonical_model_id'] and (route['model_version'] is None or route['model_version']==row['model_version']),'E_GATEWAY_REUSE_IDENTITY')
    # Native I01 transports must retain their exact known endpoint/secret ref.
    from .authoring_e import MODELS
    native=MODELS.base.get(route['provider_id'])
    if native and native[0]==route['model_id']:
        require(row['endpoint']=='https://'+native[1]+native[2] and row['secret_ref']==native[3] and row['transport']==('openai-responses' if route['provider_id']=='openai' else 'anthropic-messages'),'E_GATEWAY_REUSE_NATIVE_TRANSPORT_DRIFT')
    old=bundle.get('role_authorities',[])
    # Refuse ambiguous role proofs for the same route/version; replacement is
    # explicit through the existing advanced registration, not silent merge.
    matching=[x for x in old if x.get('access_route')==row['access_route'] and x.get('model_version')==row['model_version']]
    require(not matching or matching==[row],'E_GATEWAY_REUSE_CONFLICT_REVIEW_ADVANCED')
    return {**bundle,'role_authorities':old if matching else [*old,row]}

def scope_reference(root,ref):
    proof,h=_approved_reference(root,ref)
    return _scope_value(proof,ref,h)

def _scope_value(proof,ref,h):
    key=proof.get('artifact_key')
    require(proof.get('schema')=='IE-ARTIFACT-SINGLE-SCOPE/1' and proof.get('status')=='ACCEPTED_LIMITED_SCOPE' and type(key) is dict and set(key)=={'workspace_id','semantic_type','stage','artifact_id'},'E_GATEWAY_SCOPE_PROOF')
    from devpilot_core.validation.authoring_identity import ArtifactKey
    ArtifactKey(**key)
    require(proof.get('workspace_id')==key['workspace_id'] and proof.get('artifact_type')==key['semantic_type'],'E_GATEWAY_SCOPE_PROOF')
    require(proof.get('risk') in ('low','medium') and not any(proof.get(k) for k in ('sample_required','experimental','calibration_drift','material_uncertainty')),'E_GATEWAY_SCOPE_REINFORCED')
    import time
    from .authoring_continuation_scope import proof_valid
    require(type(proof.get('expires_at')) is int and (time.time()<proof['expires_at'] or proof_valid(h,key,proof['expires_at'])) and proof.get('dual_deferred_explicitly') is True and proof.get('calibration_accepted') is False,'E_GATEWAY_SCOPE_EXPIRED_OR_MODE')
    require(all(type(proof.get(k)) is str and re.fullmatch('[a-f0-9]{64}',proof[k]) for k in ('artifact_binding','source_set_sha256')) and type(proof.get('cycle_revision')) is int and proof['cycle_revision']>0,'E_GATEWAY_SCOPE_BINDING')
    fingerprints=proof.get('role_binding_fingerprints');require(type(fingerprints) is dict and bool(fingerprints) and all(type(k) is str and type(v) is str and re.fullmatch('[a-f0-9]{64}',v) for k,v in fingerprints.items()),'E_GATEWAY_SCOPE_ROLE_BINDINGS')
    if 'technical_token_scope' in proof:
        from .authoring_token_scope import SUCCESSOR_TECHNICAL_SCOPE
        require(proof['technical_token_scope']==SUCCESSOR_TECHNICAL_SCOPE,'E_TOKEN_SCOPE_SUCCESSOR_SCHEMA')
    require(proof.get('strategy') in ('A0','B0-H') and proof.get('max_initial_candidates')==1 and type(proof.get('max_refinements')) is int and 0<=proof['max_refinements']<=1 and type(proof.get('max_external_dispatches')) is int and proof['max_external_dispatches']==2+2*proof['max_refinements'],'E_GATEWAY_SCOPE_LIMITS')
    from decimal import Decimal,InvalidOperation
    try:cap=Decimal(str(proof.get('max_cycle_cost_usd')))
    except InvalidOperation:raise ValueError('E_GATEWAY_SCOPE_LIMITS') from None
    require(cap.is_finite() and 0<cap<=100 and cap*1000000==(cap*1000000).to_integral_value() and type(proof.get('model_roles')) is dict and type(proof.get('source_ids')) is list and bool(proof['source_ids']),'E_GATEWAY_SCOPE_LIMITS')
    return {'artifact_key':key,'artifact_binding':proof['artifact_binding'],'source_set_sha256':proof['source_set_sha256'],'cycle_revision':proof['cycle_revision'],'expires_at':proof['expires_at'],'risk':proof['risk'],'single_scope_adjudication_ref':ref,'single_scope_adjudication_sha256':h}

def registered_scope(root,workspace,key):
    stored=load(root)['bundle'].get('artifact_scope_refs',{}).get(workspace,{}).get(digest(key))
    if not stored:return {}
    # Re-read the approved proof for every execution; expiry/drift fail closed.
    try:
        current=scope_reference(root,stored['single_scope_adjudication_ref'])
        require(current==stored and current['artifact_key']==key,'E_GATEWAY_SCOPE_DRIFT')
        return current
    except (ValueError,KeyError,TypeError,OSError,RuntimeError):return {}

def validate(root,bundle):
    from .catalog import ModelCapabilityCatalog
    from .authoring_role_binding import resolve_catalogue
    from devpilot_core.policy import SecretGuard
    require(type(bundle) is dict and set(bundle)<={'models','access_routes','providers','role_authorities','workspace_preferences','artifact_scope_refs'},'E_GATEWAY_CONFIG_FIELDS')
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
    validate_preferences(root,bundle)
    # Scope references can only be created by the dedicated, context-bound
    # registration action, not by advanced JSON import. Existing refs may be
    # retained unchanged (including expired ones; execution rechecks them).
    return {'models':[r['model_id'] for r in bundle.get('models',[])],'routes':[r['access_route_id'] for r in bundle.get('access_routes',[])],'authorities_verified':sum(_approved_reference(root,r['authority_ref'])[0].get('competence_verified') is True for r in bundle.get('role_authorities',[])), 'provisional_authorities':sum(_approved_reference(root,r['authority_ref'])[0].get('material_qualification_pending') is True for r in bundle.get('role_authorities',[])),'permissions_granted':False,'model_calls':0}

def _owner_scope_plan(root,workspace_id,authority_plan,request,actor):
    """Preview the exact bounded Owner act; only the authenticated settings route supplies the plan.
    This is deliberately limited to ordinary SINGLE of the five I02 families of the pilot.
    No API call, no source mutation, no DUAL/sample/risk bypass; the grant still needs reconfiguration and preflight.
    """
    import time
    from .authoring_token_scope import SUCCESSOR_TECHNICAL_SCOPE
    require(type(request) is dict and set(request)=={'plan_sha256','max_micro_usd','expires_at','ordinary_risk_confirmed','data_authorized','dual_sample_not_required'},'E_UI_SCOPE_REQUEST')
    from devpilot_core.application.pre_code_blocks import scope_key
    require(type(authority_plan) is dict and authority_plan.get('workspace_id')==workspace_id and (scope_key(root,authority_plan.get('artifact_key')) or (workspace_id=='i42-validacion' and authority_plan['artifact_key']['semantic_type'] in ('business-case','stakeholders','product-vision','mvp-scope'))),'E_UI_SCOPE_PILOT_ONLY')
    require(request['plan_sha256']==digest(authority_plan),'E_GATEWAY_SCOPE_PLAN_DRIFT')
    policy=strict_json((Path(root)/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging']
    from .authoring_role_binding import scope_decision
    sealed=scope_decision(policy,workspace_id,authority_plan['artifact_key'])
    require(not sealed,'E_UI_SCOPE_SEALED_DECISION_REQUIRED')
    previous=registered_scope(root,workspace_id,authority_plan['artifact_key'])
    require(not previous or previous.get('cycle_revision',0)<authority_plan['cycle_revision'],'E_UI_SCOPE_ALREADY_REGISTERED')
    require(all(request[k] is True for k in ('ordinary_risk_confirmed','data_authorized','dual_sample_not_required')),'E_UI_SCOPE_CONFIRMATION_REQUIRED')
    cap=request['max_micro_usd'];expiry=request['expires_at'];now=time.time()
    require(type(cap) is int and 0<authority_plan['reserve_micro_usd']<=cap<=min(2_000_000,authority_plan['remaining_micro_usd']),'E_GATEWAY_SCOPE_COST')
    require(type(expiry) is int and now<expiry<=now+86400,'E_UI_SCOPE_EXPIRY')
    fields=('workspace_id','artifact_key','artifact_binding','source_set_sha256','cycle_revision','model_roles','role_binding_fingerprints','source_ids','strategy','max_refinements','max_external_dispatches')
    proof={k:authority_plan[k] for k in fields}
    proof.update(schema='IE-ARTIFACT-SINGLE-SCOPE/1',status='ACCEPTED_LIMITED_SCOPE',artifact_type=proof['artifact_key']['semantic_type'],risk='low',expires_at=expiry,dual_deferred_explicitly=True,calibration_accepted=False,max_initial_candidates=1,max_cycle_cost_usd=f'{cap//1000000}.{cap%1000000:06d}',technical_token_scope=SUCCESSOR_TECHNICAL_SCOPE,decision_id='UI-OWNER-'+digest({'plan':authority_plan,'request':request,'actor':actor})[:24],owner_actor=actor,owner_confirmation=request,reserve_at_decision_micro_usd=authority_plan['reserve_micro_usd'],scope_note='Owner authenticated; ordinary pilot only; no DUAL sample, material uncertainty or sensitive data; no automatic retry; no document approval or model dispatch by registration.')
    if scope_key(root,authority_plan['artifact_key']):
        from .authoring_token_scope import BLOCK_CAPACITY_CONTRACT,BLOCK_REQUEST_MAX
        caps=authority_plan.get('role_reserve_micro_usd');initial=authority_plan.get('initial_reserve_micro_usd')
        require(authority_plan.get('capacity_contract')==BLOCK_CAPACITY_CONTRACT and authority_plan.get('request_cost_ceiling_micro_usd')==BLOCK_REQUEST_MAX and type(caps) is dict and set(caps)==set(proof['model_roles']) and all(type(v) is int and 0<v<=BLOCK_REQUEST_MAX for v in caps.values()) and initial==sum(caps[k] for k in ('AUTHOR','EVALUATOR_PRIMARY'))==authority_plan['reserve_micro_usd'] and cap>=initial,'E_BLOCK_CAPACITY_PLAN_INVALID')
        proof.update(capacity_contract=BLOCK_CAPACITY_CONTRACT,request_cost_ceiling_micro_usd=BLOCK_REQUEST_MAX,role_reserve_micro_usd=caps,initial_reserve_micro_usd=initial)
        from .authoring_capacity_profile import profile,profile_hash,descriptor_pin
        capacity=profile(root,authority_plan['artifact_key'])
        if capacity:
            require(authority_plan.get('artifact_binding')==descriptor_pin(capacity,authority_plan['artifact_key']),'E_CAPACITY_PROFILE_DESCRIPTOR_DRIFT')
            require(authority_plan.get('technical_capacity_sha256')==profile_hash(capacity),'E_CAPACITY_PROFILE_RECONFIRM_REQUIRED')
            proof['technical_capacity_sha256']=profile_hash(capacity)
    raw=canonical(proof);h=sha(raw);ref='docs/validation/IE_UI_SCOPE_'+h[:24]+'.json' 
    return proof,raw,ref,_scope_value(proof,ref,h)

def register(root,body,actor,*,workspace_id=None,authority_plan=None):
    from devpilot_core.workspace.runtime_fence import runtime_fence
    root=Path(root)
    with runtime_fence(root,exclusive=True,name='model-gateway-catalogue'):
        current=load(root);require(body.get('expected_revision')==current['revision'],'E_GATEWAY_CONFIG_STALE')
        operations=[k for k in ('bundle','preferences','reuse_authority','scope_authority_ref','issue_scope') if body.get(k) is not None]
        require(len(operations)==1,'E_GATEWAY_CONFIG_OPERATION')
        operation=operations[0];bundle=deepcopy(current['bundle']);new_proof=None
        if operation=='preferences':
            require(type(workspace_id) is str and bool(workspace_id) and body.get('workspace_id')==workspace_id,'E_GATEWAY_PREFERENCE_WORKSPACE')
            bundle.setdefault('workspace_preferences',{})[workspace_id]=body['preferences']
            validate_preferences(root,bundle)
            summary={'workspace_id':workspace_id,'preferences':body['preferences'],'permissions_granted':False,'model_calls':0}
        elif operation=='reuse_authority':
            bundle=adopt_role_reference(root,bundle,body['reuse_authority']);summary=validate(root,bundle)
        elif operation=='scope_authority_ref':
            require(type(authority_plan) is dict and authority_plan.get('workspace_id')==workspace_id and body.get('workspace_id')==workspace_id,'E_GATEWAY_SCOPE_PLAN_REQUIRED')
            entry=scope_reference(root,body['scope_authority_ref']);proof,proof_hash=_approved_reference(root,body['scope_authority_ref'])
            require(proof_hash==entry['single_scope_adjudication_sha256'],'E_GATEWAY_SCOPE_DRIFT')
            require(all(proof.get(k)==authority_plan.get(k) for k in ('artifact_key','artifact_binding','source_set_sha256','cycle_revision','model_roles','role_binding_fingerprints','source_ids','strategy','max_refinements','max_external_dispatches')),'E_GATEWAY_SCOPE_PLAN_DRIFT')
            from decimal import Decimal
            require(Decimal(str(proof['max_cycle_cost_usd']))*1000000>=authority_plan['reserve_micro_usd'] and Decimal(str(proof['max_cycle_cost_usd']))*1000000<=authority_plan['remaining_micro_usd'],'E_GATEWAY_SCOPE_COST')
            refs=bundle.setdefault('artifact_scope_refs',{}).setdefault(workspace_id,{})
            require(len(refs)<64 or digest(entry['artifact_key']) in refs,'E_GATEWAY_SCOPE_LIMIT')
            refs[digest(entry['artifact_key'])]=entry
            summary={'existing_scope_reference':entry,'permissions_granted':False,'model_calls':0,'requires_new_cycle_confirmation':True}
        elif operation=='issue_scope':
            require(body.get('workspace_id')==workspace_id,'E_GATEWAY_SCOPE_PLAN_REQUIRED')
            proof,raw,ref,entry=_owner_scope_plan(root,workspace_id,authority_plan,body['issue_scope'],actor)
            refs=bundle.setdefault('artifact_scope_refs',{}).setdefault(workspace_id,{})
            require(len(refs)<64 or digest(entry['artifact_key']) in refs,'E_GATEWAY_SCOPE_LIMIT')
            refs[digest(entry['artifact_key'])]=entry
            summary={'owner_scope':entry,'proof':proof,'permissions_granted':False,'model_calls':0,'requires_new_cycle_confirmation':True}
            new_proof=(ref,raw,entry)
        else:
            bundle=deepcopy(body['bundle']);require(type(bundle) is dict,'E_GATEWAY_CONFIG_FIELDS')
            for k in ('artifact_scope_refs','workspace_preferences'):
                if k in current['bundle'] and k not in bundle:bundle[k]=current['bundle'][k]
            require(bundle.get('artifact_scope_refs',{})==current['bundle'].get('artifact_scope_refs',{}),'E_GATEWAY_SCOPE_REFERENCE_PROTECTED')
            summary=validate(root,bundle)
        require(len(canonical(bundle))<=262144,'E_GATEWAY_CONFIG_SIZE')
        plan={'base_revision':current['revision'],'bundle_sha256':digest(bundle),'summary':summary,'actor':actor,'operation':operation}
        plan_sha=digest(plan)
        if body.get('confirmed') is not True:return {'status':'CONFIG_REVIEW_REQUIRED','plan':plan,'plan_sha256':plan_sha}
        require(body.get('expected_plan_sha256')==plan_sha,'E_GATEWAY_CONFIG_PLAN_STALE')
        if new_proof:
            # The exact confirmed proof is append-only. A crash before registry commit leaves an inert
            # document; repeating the same confirmed plan is safe while its revision remains current.
            ref,raw,entry=new_proof;path=root/ref;_physical_d_path(path.parent)
            require(not path.is_symlink() and not getattr(path,'is_junction',lambda:False)(),'E_GATEWAY_PROOF_PATH')
            if path.exists():require(path.read_bytes()==raw,'E_GATEWAY_SCOPE_DRIFT')
            else:
                with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
            require(scope_reference(root,ref)==entry,'E_GATEWAY_SCOPE_DRIFT')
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
