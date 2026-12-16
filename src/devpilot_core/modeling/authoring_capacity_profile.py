"""Prospective technical admission; no authority to dispatch or spend.
Historical role proofs and source/descriptor pins remain immutable. A fresh
exact cycle grant must pin the derived role fingerprints before dispatch.
"""
from pathlib import Path
import json,time
from devpilot_core.policy.authoring_budget import require,sha
from devpilot_core.validation.authoring_identity import _physical_d_path

PROFILE_REF = "docs/validation/IE_I43_CAPACITY_V2.json"
PROFILE_SHA256 = "2f52fbcfc7a3d073d56a0c0b9aec46c2a7b45e839d0baad663d1017a0a116901"
ACCOUNTING = "SETTLED_RECEIPT_USAGE_PLUS_CURRENT_UPPER/1"


I04_PROFILE_REF="docs/validation/IE_I44_CAPACITY_V1.json"
I04_PROFILE_SHA256="0c0d0c8c11efa52e649aa0dfda177e39b1d47d9e53951d23be7f22705618790a"

def profile(root,key):
    from devpilot_core.application.pre_code_blocks import scope_key
    if key=={'workspace_id':'i42-validacion','semantic_type':'acceptance-scenarios','stage':'REQUIREMENTS','artifact_id':'precode.acceptance-scenarios'}:
        ref,want=PROFILE_REF,PROFILE_SHA256
    elif key and scope_key(root,key,block='I04'):
        ref,want=I04_PROFILE_REF,I04_PROFILE_SHA256
    else:return None
    path=Path(root).resolve()/ref
    if not path.is_file():
        require(ref!=I04_PROFILE_REF,'E_CAPACITY_PROFILE_MISSING');return None
    _physical_d_path(path);raw=path.read_bytes()
    require(sha(raw)==want,'E_CAPACITY_PROFILE_DRIFT');value=json.loads(raw)
    require(key in value['scope_keys'],'E_CAPACITY_PROFILE_SCOPE')
    require(value['schema']=='IE-E-CAPACITY-PROFILE/1' and value['accounting']==ACCOUNTING and value['no_dispatch_grant'] is True,'E_CAPACITY_PROFILE_INVALID')
    return value

def profile_hash(p):
    return sha(canonical_profile(p))

def canonical_profile(p):
    from devpilot_core.policy.authoring_budget import canonical
    return canonical(p)

def descriptor_pin(p,key):
    return p.get('parent_artifact_binding') or p['parent_artifact_bindings'][key['semantic_type']]

def known_profile_hash(h):return h in (PROFILE_SHA256,I04_PROFILE_SHA256)

def extend_route(root,key,route,*,audit_only=False):
    p=profile(root,key)
    if not p:return route
    rule=p['routes'].get(route['provider_id'])
    require(rule and rule['authority_sha256']==route['proof_sha256'] and rule['model_id']==route['model_id'] and rule['price_ref']==route['price_ref'],'E_CAPACITY_PROFILE_ROLE_DRIFT')
    require(audit_only or time.time()<min(p['expires_at'],route['proof']['expires_at']),'E_CAPACITY_PROFILE_EXPIRED')
    limit=rule['max_input']
    require(route['max_input_tokens']<=limit<=rule['standard_input_max'] and limit+route['max_output_tokens']<=route['context_tokens'],'E_CAPACITY_PROFILE_ENVELOPE')
    return {**route,'technical_input_upper':limit,'technical_capacity_sha256':profile_hash(p),'technical_accounting':ACCOUNTING}


def route_limit(provider):
    from .authoring_role_binding import resolved_route
    route=resolved_route(provider)
    return route.get('technical_input_upper',min(128000,route['max_input_tokens'])) if route else 128000


def extended(provider):
    from .authoring_role_binding import resolved_route
    route=resolved_route(provider)
    return bool(route and known_profile_hash(route.get('technical_capacity_sha256')))


def settled_usage(row,event):
    """Previous phase usage, never trust a browser or missing billing fields.
    For Anthropic cached input is additive; for OpenAI it is included in input.
    Unknown/inconsistent counts conservatively retain the whole prior envelope.
    An actual overrun is a block, not a reason to discard the receipt.
    """
    require(row['status']=='SETTLED' and row['receipt'] and event,'E_PHASE_PARENT_NOT_SETTLED')
    receipt=json.loads(row['receipt'])
    require(receipt.get('request_sha256')==event['request_sha256']==row['request'] and receipt.get('role')==event['kind'].removeprefix('PHASE_REQUEST_') and receipt.get('cost_micro_usd')==row['cost'],'E_PHASE_RECEIPT_BINDING')
    i,o=receipt.get('input_tokens'),receipt.get('output_tokens')
    def valid(n):return type(n) is int and n>=0
    require(row['raw'] is not None and receipt.get('wire_response_sha256')==sha(row['raw']),'E_PHASE_RECEIPT_WIRE_DRIFT')
    if not (valid(i) and valid(o)):return event['input_upper']+event['output_upper']
    model=receipt.get('model','')
    if model.startswith('claude-'):
        c,w=receipt.get('cached_tokens'),receipt.get('cache_write_tokens')
        if not(valid(c) and valid(w)):return event['input_upper']+event['output_upper']
        i+=c+w
    elif not model.startswith('gpt-'):return event['input_upper']+event['output_upper']
    require(i<=event['input_upper'] and o<=event['output_upper'],'E_PHASE_ACTUAL_TOKEN_OVERRUN')
    return i+o
