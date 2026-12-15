"""Provider-specific authoring E transport. All live POSTs require a claimed
role in the durable ledger and an explicit server-side authorization. No SDK,
retry, redirect, proxies, tools, or monetary mid-flight cancellation.
"""
from dataclasses import dataclass,asdict
import http.client,json,os,ssl,time,re
from contextvars import ContextVar
E_EGRESS_HOST=ContextVar("ie_e_egress_host",default="")
from devpilot_core.policy.authoring_budget import require,sha,canonical,digest,hash_valid
from devpilot_core.policy import SecretGuard,PromptInjectionGuard,ToolInjectionGuard
from devpilot_core.validation.authoring_identity import strict_json
from devpilot_core.modeling.authoring_role_binding import ContextModels,resolved_route,provider_kind,cost_upper

MODELS={'openai':('gpt-6.1-sol','api.openai.com','/v1/responses','OPENAI_API_KEY',1050000),
        'anthropic':('claude-sonnet-5-5','api.anthropic.com','/v1/messages','ANTHROPIC_API_KEY',1000000)}
MODELS=ContextModels(MODELS)
PRICE_REF='STANDARD_2026-12-05:2-input-10-output-per-MTok:no-cache-no-tools'
WORKSPACE_PRICE_REF='COR05_STANDARD_CACHE_V1:2026-12-05:2-input-10-output-per-MTok:cache-adjusted'
NATIVE_PRICE_REF='STANDARD_2026-12-05:billing_projection/COR05_STANDARD_CACHE_V1:rate-derived-not-invoice'
REBIND_PRICE_REF='STANDARD_2026-12-12:COR05_STANDARD_CACHE_V1:native-exact-rebind'
def price_ref_for(auth):
    return auth.price_ref or (WORKSPACE_PRICE_REF if auth.data_class=='OWNER_AUTHORIZED_WORKSPACE_STAGING' else PRICE_REF)
# No long-context or nonstandard tier billing admitted here.
MAX_INPUT=128000
MAX_OUTPUT=64000
@dataclass(frozen=True)
class EAuthorization:
    workspace: str
    source_set_sha256: str
    binding_sha256: str
    role_providers: tuple[tuple[str,str],...]
    expires_at: int
    data_class: str
    enabled: bool
    price_ref: str | None = None
    def check(self,role,provider):
        require(self.enabled is True and self.data_class in ('OWNER_AUTHORIZED_B_STAGING','OWNER_AUTHORIZED_WORKSPACE_STAGING') and hash_valid(self.source_set_sha256) and hash_valid(self.binding_sha256) and bool(self.workspace) and type(self.expires_at) is int and time.time()<self.expires_at,'E_AUTHORIZATION_DENIED')
        require(len(dict(self.role_providers))==len(self.role_providers) and dict(self.role_providers).get(role)==provider and provider in MODELS,'E_ROLE_DENIED')

def q2_output_schema():
    row={'slot':{'type':'string'},'score':{'type':'integer'},'severity':{'type':'string','enum':['NONE','LOW','MEDIUM','HIGH','CRITICAL']},'kind':{'type':'string','enum':['QUOTE','OMISSION']},'quote':{'type':'string'},'reason':{'type':'string'},'finding':{'type':'string'}}
    props={k:{'type':'string'} for k in ('alias','commitment','rubric_version')}
    props['intent']={'type':'string','enum':['AUTHORING_PASS','WRONG_ARTIFACT_TYPE','REVIEW_REQUIRED']}
    for k in ('fidelity','coverage','authority','structural'):props[k]={'type':'string','enum':['PASS','REVIEW_REQUIRED']}
    props['rows']={'type':'array','items':{'type':'object','properties':row,'required':list(row),'additionalProperties':False}}
    return {'type':'object','properties':props,'required':list(props),'additionalProperties':False}

@dataclass(frozen=True)
class ERequest:
    role: str
    provider: str
    system: str
    user: str
    output_cap: int
    source_set_sha256: str
    def payload(self):
        require(self.provider in MODELS and type(self.output_cap) is int and 64<=self.output_cap<=MAX_OUTPUT and hash_valid(self.source_set_sha256),'E_REQUEST_INVALID')
        require(all(type(x) is str and x.strip() for x in (self.system,self.user)),'E_REQUEST_INVALID')
        m=MODELS[self.provider][0]
        if provider_kind(self.provider)=='openai-responses':return {'model':m,'instructions':self.system,'input':self.user,'max_output_tokens':self.output_cap,'store':False,'tools':[],'truncation':'disabled','stream':False,'service_tier':'default'}
        payload={'model':m,'system':self.system,'messages':[{'role':'user','content':self.user}],'max_tokens':self.output_cap,'stream':False,'service_tier':'standard_only'}
        if self.role in ('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REEVAL_PRIMARY','REEVAL_SECONDARY'):
            payload['output_config']={'format':{'type':'json_schema','schema':q2_output_schema()}}
        return payload
    def upper(self):
        # Conservatively count serialized UTF-8 bytes + framing headroom;
        # NOT a verified tokenizer. Deny if above bounded standard tier.
        n=len(canonical(self.payload()))+2048
        from .authoring_capacity_profile import route_limit
        require(n<=route_limit(self.provider) and n+self.output_cap<=MODELS[self.provider][4],'E_CONTEXT_CAP')
        route=resolved_route(self.provider)
        if route:require(self.output_cap<=route['max_output_tokens'],'E_CONTEXT_CAP')
        return n
    def cap(self):return cost_upper(self.provider,self.upper(),self.output_cap)

def _count(v): return type(v) is int and v>=0

def billing_projection(provider,d):
    """Standard rate calculation, never invoice settlement. Explicit unknowns
    are separate from response completion. Integer tenths of micro-USD."""
    route=resolved_route(provider)
    if route and route.get('price_ref')==REBIND_PRICE_REF:
        # Reuse the exact I01 billing algorithm (TTL-specific cache writes,
        # missing usage and tier checks). The registered cache-write price is
        # a conservative reservation ceiling, not a single invoice rate.
        native=route.get('provider_id');base=MODELS.base.get(native)
        expected={'currency':'USD','state':'known','input_per_1k_usd':.002,
                  'output_per_1k_usd':.01,'cache_read_per_1k_usd':.0001,
                  'cache_write_per_1k_usd':.005 if native=='openai' else .004}
        require(native in ('openai','anthropic') and base and provider!=native and
                resolved_route(native) is None and route.get('model_id')==base[0] and
                route.get('access_route')=='ie-authoring-'+native and
                route.get('endpoint')=='https://'+base[1]+base[2] and
                route.get('transport')==('openai-responses' if native=='openai' else 'anthropic-messages') and
                route.get('price')==expected,'E_REBIND_NATIVE_TARIFF_DRIFT')
        return billing_projection(native,d)
    if route:
        from decimal import Decimal,ROUND_CEILING
        usage=d.get('usage') or {};i=usage.get('input_tokens');o=usage.get('output_tokens')
        unknown={'input_tokens':i,'output_tokens':o,'cost_micro_usd':None,'billing_status':'UNKNOWN','billing_reason':'DYNAMIC_USAGE_OR_TARIFF_UNKNOWN','billing_revision':route['price_ref'],'provider_response_id':d.get('id')}
        if not (_count(i) and _count(o)):return unknown
        details=usage.get('input_tokens_details') or {}
        if not isinstance(details,dict):return unknown
        cached=details.get('cached_tokens') if provider_kind(provider)=='openai-responses' else usage.get('cache_read_input_tokens')
        writes=details.get('cache_write_tokens') if provider_kind(provider)=='openai-responses' else usage.get('cache_creation_input_tokens')
        price=route['price']
        if not (_count(cached) and _count(writes)) or (cached and 'cache_read_per_1k_usd' not in price) or (writes and 'cache_write_per_1k_usd' not in price):return unknown
        if provider_kind(provider)=='openai-responses' and cached+writes>i:return unknown
        if d.get('service_tier',usage.get('service_tier','standard')) not in ('standard','default',None):return unknown
        plain=i-cached-writes if provider_kind(provider)=='openai-responses' else i
        cost=(Decimal(str(price['input_per_1k_usd']))*plain+Decimal(str(price['output_per_1k_usd']))*o+Decimal(str(price.get('cache_read_per_1k_usd',0)))*cached+Decimal(str(price.get('cache_write_per_1k_usd',0)))*writes)*1000
        return unknown|{'cached_tokens':cached,'cache_write_tokens':writes,'cost_micro_usd':int(cost.to_integral_value(rounding=ROUND_CEILING)),'billing_status':'RATE_DERIVED','billing_reason':'VERSIONED_MODEL_SPECIFIC_RATE'}
    usage=d.get('usage');usage=usage if isinstance(usage,dict) else {}
    i,o=usage.get('input_tokens'),usage.get('output_tokens')
    known=_count(i) and _count(o)
    tier=d.get('service_tier') if provider_kind(provider)=='openai-responses' else usage.get('service_tier')
    details=usage.get('input_tokens_details');details=details if isinstance(details,dict) else {}
    cached=details.get('cached_tokens') if provider_kind(provider)=='openai-responses' else usage.get('cache_read_input_tokens',0)
    writes=details.get('cache_write_tokens') if provider_kind(provider)=='openai-responses' else usage.get('cache_creation_input_tokens',0)
    # Never export arbitrary provider fields. Actual tier, numeric usage and
    # reason codes only. Missing counts are not silently converted to zero.
    p={'input_tokens':i if _count(i) else None,'output_tokens':o if _count(o) else None,'cached_tokens':cached if _count(cached) else None,'cache_write_tokens':writes if _count(writes) else None,'service_tier':tier if tier in (None,'auto','default','standard','flex','priority','scale','fast','ultrafast','batch') else 'OTHER','cost_micro_usd':None,'billing_status':'UNKNOWN','billing_reason':'USAGE_UNKNOWN','billing_revision':'COR05_STANDARD_CACHE_V1','cost_upper_micro_usd':None}
    if not known:return p
    if provider_kind(provider)=='openai-responses':
        # default/standard are the actual standard tier. No inference of a
        # nonstandard rate from a requested tier or a rounded account balance.
        if tier not in ('default','standard'):p['billing_reason']='TIER_NOT_ESTABLISHED';return p
        if not (_count(cached) and _count(writes) and cached+writes<=i):
            p['billing_reason']='CACHE_USAGE_UNKNOWN'
            # Missing (not invalid) details may be safely bounded by the
            # highest standard input rate (12h writes), with no exact cost claim.
            if i<=272000 and (cached is None or (_count(cached) and cached<=i)) and (writes is None or (_count(writes) and writes<=i)) and (cached is None or writes is None):
                p.update(billing_status='BOUNDED',cost_upper_micro_usd=5*i+10*o)
            return p
        if i>272000:p['billing_reason']='LONG_CONTEXT_RATE_UNSUPPORTED';return p
        ttl=details.get('cache_write_tokens_details');ttl12=0
        if ttl is not None:
            if not isinstance(ttl,dict) or not all(_count(ttl.get(k,0)) for k in ('ttl_30m_tokens','ttl_12h_tokens')) or sum(ttl.get(k,0) for k in ('ttl_30m_tokens','ttl_12h_tokens'))!=writes:p['billing_reason']='CACHE_TTL_UNKNOWN';return p
            ttl12=ttl.get('ttl_12h_tokens',0)
        p['cache_write_12h_tokens']=ttl12
        # 30m default, 12h billed at 5 USD/MTok when explicitly reported.
        tenth=20*(i-cached-writes)+cached+25*(writes-ttl12)+50*ttl12+100*o
    else:
        # standard_only on outbound request. Standard tier may be omitted by
        # older envelopes. Explicit nonstandard tier/region is not guessed.
        if tier not in (None,'standard'):p['billing_reason']='TIER_NOT_ESTABLISHED';return p
        if d.get('inference_geo') not in (None,'global') or usage.get('inference_geo') not in (None,'global'):p['billing_reason']='REGIONAL_RATE_UNSUPPORTED';return p
        if not (_count(cached) and _count(writes)):p['billing_reason']='CACHE_USAGE_UNKNOWN';return p
        ttl=usage.get('cache_creation');ttl1=0
        if writes:
            if not isinstance(ttl,dict) or not all(_count(ttl.get(k)) for k in ('ephemeral_5m_input_tokens','ephemeral_1h_input_tokens')) or sum(ttl[k] for k in ('ephemeral_5m_input_tokens','ephemeral_1h_input_tokens'))!=writes:p['billing_reason']='CACHE_TTL_UNKNOWN';return p
            ttl1=ttl['ephemeral_1h_input_tokens']
        tenth=20*i+cached+25*(writes-ttl1)+40*ttl1+100*o
    p.update(cost_micro_usd=(tenth+9)//10,billing_status='RATE_DERIVED',billing_reason='STANDARD_USAGE_PRICED')
    return p

def parse_response(provider,raw):
    d=strict_json(raw);require(isinstance(d,dict) and d.get('model')==MODELS[provider][0],'E_RESPONSE_MODEL_MISMATCH')
    billing=billing_projection(provider,d)
    chunks=[];invalid=False
    if provider_kind(provider)=='openai-responses':
        items=d.get('output');invalid=not isinstance(items,list)
        for item in items if isinstance(items,list) else []:
            if not isinstance(item,dict):invalid=True;continue
            if item.get('type')=='reasoning':continue
            if item.get('type')!='message' or item.get('role','assistant')!='assistant' or item.get('status','completed')!='completed':invalid=True;continue
            parts=item.get('content');invalid=invalid or not isinstance(parts,list)
            for p in parts if isinstance(parts,list) else []:
                if isinstance(p,dict) and p.get('type')=='output_text' and isinstance(p.get('text'),str):chunks.append(p['text'])
                else:invalid=True
        finish=d.get('status');complete=finish=='completed' and not invalid and not d.get('error') and not d.get('incomplete_details')
    else:
        items=d.get('content');invalid=not isinstance(items,list)
        for p in items if isinstance(items,list) else []:
            if isinstance(p,dict) and p.get('type')=='text' and isinstance(p.get('text'),str):chunks.append(p['text'])
            elif not isinstance(p,dict) or p.get('type') not in ('thinking','redacted_thinking'):invalid=True
        finish=d.get('stop_reason');complete=finish=='end_turn' and not invalid
    text=''.join(chunks).encode();complete=bool(complete and text.strip() and len(text)<=1_000_000)
    ident=d.get('id');ident=ident if isinstance(ident,str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,180}',ident) else None
    return billing|{'complete':complete,'text':text,'finish':finish if finish in ('completed','incomplete','failed','end_turn','max_tokens','stop_sequence','refusal','model_context_window_exceeded') else 'UNKNOWN','provider_response_id':ident}

def _https_post(provider,body,key):
    # Fixed hosts/paths, default verified TLS, http.client does not redirect or
    # retry POSTs. No system proxy. Bounded read; transport failures are uncertain.
    _,host,path,_,_=MODELS[provider]
    headers={'Content-Type':'application/json','Accept':'application/json'}
    if provider_kind(provider)=='openai-responses':headers['Authorization']='Bearer '+key
    else:headers.update({'x-api-key':key,'anthropic-version':'2023-06-01'})
    c=http.client.HTTPSConnection(host,443,timeout=300,context=ssl.create_default_context())
    token=E_EGRESS_HOST.set(host)
    try:
        c.request('POST',path,body=body,headers=headers);r=c.getresponse()
        require(r.status==200,'E_HTTP_STATUS_'+str(r.status))
        require('application/json' in r.getheader('Content-Type','').lower(),'E_HTTP_CONTENT_TYPE')
        raw=r.read(4_000_001);require(len(raw)<=4_000_000,'E_RESPONSE_TOO_LARGE');return raw
    finally:
        c.close();E_EGRESS_HOST.reset(token)

def request_fingerprint(request,authorization):
    return digest({'binding':authorization.binding_sha256,'role':request.role,'provider':request.provider,'payload_sha256':sha(canonical(request.payload())),'price_ref':resolved_route(request.provider)['price_ref'] if resolved_route(request.provider) else price_ref_for(authorization)})

def response_security_diagnostic(root, raw, key):
    """No unsafe value or matched substring leaves this function. Preserve the
    existing wire scan and also scan decoded JSON strings (including escapes).
    A blocked response is discarded; these codes are diagnostic, not waivers.
    """
    from devpilot_core.policy.secrets import _load_cached_guard_pattern_catalog
    guard=SecretGuard(root)
    def inspect(text, scope):
        if key and key in text:
            return {'kind':'EXACT_ACTIVE_CREDENTIAL','scope':scope,'rule_ids':[]}
        decision=guard.scan_text(text,subject='E-response')
        if decision.effect.value!='block':return None
        if decision.rule_id=='POLICY_GUARD_PATTERN_CATALOG_INVALID_BLOCKED':
            return {'kind':'CATALOG_INVALID','scope':scope,'rule_ids':[]}
        catalog=_load_cached_guard_pattern_catalog(guard.root,guard.catalog_path)
        ids=sorted({rule.rule_id for rule in catalog.secret_value_patterns
                    if re.fullmatch(r'[A-Z0-9_]{1,100}',rule.rule_id) and rule.compiled.search(text)})
        return {'kind':'SECRET_PATTERN_MATCH','scope':scope,'rule_ids':ids[:32]}
    text=raw.decode('utf-8')
    blocked=inspect(text,'WIRE')
    if blocked:return blocked
    decoded=strict_json(raw) # malformed envelopes are not safe to retain
    stack=[decoded]
    while stack:
        value=stack.pop()
        if isinstance(value,dict):stack.extend(value.keys());stack.extend(value.values())
        elif isinstance(value,list):stack.extend(value)
        elif isinstance(value,str):
            blocked=inspect(value,'DECODED_JSON')
            if blocked:return blocked
    return None

def dispatch_e(request,authorization,ledger,cycle,*,root,post=None,live=None):
    require(type(request) is ERequest and type(authorization) is EAuthorization,'E_REQUEST_INVALID')
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    require(type(ledger) is DurableAuthoringBudget and authorization.workspace==ledger.workspace and request.source_set_sha256==authorization.source_set_sha256,'E_SCOPE_MISMATCH')
    authorization.check(request.role,request.provider)
    # Until canonical source authority is integrated, caller-constructed grants
    # cannot authorize live network. Tests explicitly supply a transport spy.
    route=None
    if post is None:
        from devpilot_core.application.authoring_runtime_e import LiveDispatch
        require(type(live) is LiveDispatch,'E_LIVE_RUNTIME_NOT_ENABLED')
        route=live.authorize(request,authorization)
    else:
        require(live is None,'E_TEST_LIVE_MIX_DENIED')
    body=canonical(request.payload());upper=request.cap()
    for g in (SecretGuard(root),PromptInjectionGuard(root),ToolInjectionGuard(root)):
        # Instructions are controlled by PRODUCT; the user packet is literal data.
        require(g.scan_text(request.user,subject='E-authoring-egress').effect.value!='block','E_EGRESS_GUARD')
    # Resolve only the provider-specific local reference, not all environment.
    key=os.environ.get(MODELS[request.provider][3],'')
    require(bool(key) and not any(c.isspace() for c in key),'E_CREDENTIAL_UNAVAILABLE')
    request_hash=request_fingerprint(request,authorization)
    fencing_token=ledger.claim(cycle,request.role,request_hash,upper,binding=authorization.binding_sha256)
    raw=b'';result=None;security=None;response_scanned=False
    try:
        raw=(post or _https_post)(request.provider,body,key)
        require(type(raw) is bytes and len(raw)<=4_000_000,'E_RESPONSE_INVALID')
        # Never persist an echoed credential or recognizable secret.
        security=response_security_diagnostic(root,raw,key)
        require(security is None,'E_RESPONSE_SECRET_BLOCK')
        response_scanned=True
        result=parse_response(request.provider,raw)
    except Exception as exc:
        # No raw exception text/headers/secret. Unsafe bytes are not retained.
        if not response_scanned:raw=b''
        result={'complete':False,'text':b'','finish':'UNKNOWN','cost_micro_usd':None,'input_tokens':None,'output_tokens':None,'provider_response_id':None,'transport_error':str(exc) if re.fullmatch(r'E_[A-Z0-9_]{1,100}',str(exc)) else type(exc).__name__,'billing_status':'UNKNOWN'}
    if security is not None:result['response_security']=security
    receipt={k:v for k,v in result.items() if k!='text'}|{'role':request.role,'provider':request.provider,'model':MODELS[request.provider][0],'request_sha256':request_hash,'wire_response_sha256':sha(raw),'raw_sha256':sha(result['text']),'price_ref':resolved_route(request.provider)['price_ref'] if resolved_route(request.provider) else price_ref_for(authorization),'retry_allowed':False,'transport':'TEST_SPY' if post is not None else 'HTTPS_POST','route':route}
    receipt['fencing_token']=fencing_token
    ledger.record(cycle,request.role,request_hash,cost=result['cost_micro_usd'],raw=raw,receipt=canonical(receipt),fence=fencing_token)
    return result,receipt
