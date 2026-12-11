"""Prospective evidence cases: no provider network, no fabricated zero/retry."""
import json,sqlite3,time
import pytest
from devpilot_core.policy.authoring_budget import canonical,digest,sha
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.modeling.authoring_e import parse_response,NATIVE_PRICE_REF
from test_ie_int04_i01_e import openai

@pytest.mark.parametrize('known',[True,False])
def test_original_evidence_reconciliation_fences_expiry_and_unknown(tmp_path,known):
    db=tmp_path/'budget.sqlite';l=DurableAuthoringBudget(db,workspace='fixture',cap=100000)
    cy,bi,rq=map(digest,('cycle','binding','request'))
    l.reserve(cy,bi,{'AUTHOR':10000,'EVALUATOR_PRIMARY':20000})
    fence=l.claim(cy,'AUTHOR',rq,1000,binding=bi)
    with sqlite3.connect(db) as c:c.execute('UPDATE attempt_fences SET lease_expires=?',(int(time.time())-1,))
    with pytest.raises(ValueError,match='NO_RETRY'):l.claim(cy,'AUTHOR',rq,1000,binding=bi)
    with pytest.raises(ValueError,match='FENCE_STALE'):l.record(cy,'AUTHOR',rq,cost=10,raw=b'x',receipt=b'y',fence=fence+1)
    wire=json.loads(openai('Respuesta completa de prueba.'));wire['id']='fixture-original-response'
    if not known:wire['service_tier']='unrecognized-fixture-tier'
    raw=canonical(wire);parsed=parse_response('openai',raw)
    receipt={'provider':'openai','model':'gpt-6.1-sol','role':'AUTHOR','transport':'HTTPS_POST','request_sha256':rq,'wire_response_sha256':sha(raw),'price_ref':NATIVE_PRICE_REF,'provider_response_id':wire['id'],'raw_sha256':sha(parsed['text']),'cost_micro_usd':parsed['cost_micro_usd']}
    prior={**receipt,'wire_response_sha256':sha(b''),'raw_sha256':sha(b''),'provider_response_id':None,'cost_micro_usd':None,'finish':'UNKNOWN'}
    l.record(cy,'AUTHOR',rq,cost=None,raw=b'',receipt=canonical(prior),fence=fence)
    evidence={'authority':'OWNER_FROZEN_SOURCE','source_ids':['fixture-wire','fixture-receipt']}
    before=l.view()['held_or_settled_micro_usd']
    for bad in ({**receipt,'model':'invented-model'},{**receipt,'wire_response_sha256':'0'*64},{**receipt,'cost_micro_usd':0}):
        with pytest.raises(ValueError):l.reconcile_evidence(cy,'AUTHOR',actor='fixture-owner',reason='Original registered evidence only.',expected_request=rq,raw=raw,receipt=canonical(bad),evidence_ref=evidence)
        assert l.view()['held_or_settled_micro_usd']==before
    l.reconcile_evidence(cy,'AUTHOR',actor='fixture-owner',reason='Original registered evidence only.',expected_request=rq,raw=raw,receipt=canonical(receipt),evidence_ref=evidence)
    a=l.read_attempt(cy,'AUTHOR');assert a['status']==('SETTLED' if known else 'UNCERTAIN')
    assert a['cost']==parsed['cost_micro_usd']
    event=l.job_view(cy)['events'][-1];assert event['prior_receipt_sha256']==sha(canonical(prior))
    if not known:assert l.view()['held_or_settled_micro_usd']==before
    with pytest.raises(ValueError,match='NO_RETRY'):l.claim(cy,'AUTHOR',rq,1000,binding=bi)
    assert l.job_view(cy)['fences'][0]['expiry_never_allows_retry']

def test_dynamic_missing_cache_usage_is_unknown_never_zero():
    from devpilot_core.modeling.authoring_role_binding import ROUTES
    from devpilot_core.modeling.authoring_e import billing_projection
    route={'transport':'openai-responses','price_ref':'FIXTURE-KNOWN-RATE','price':{'input_per_1k_usd':.002,'output_per_1k_usd':.01,'cache_read_per_1k_usd':.0001,'cache_write_per_1k_usd':.004}}
    token=ROUTES.set({'fixture-cache':route})
    try:
        response={'service_tier':'default','usage':{'input_tokens':100,'output_tokens':20}}
        assert billing_projection('fixture-cache',response)['cost_micro_usd'] is None
        response['usage']['input_tokens_details']={'cached_tokens':0,'cache_write_tokens':0}
        assert billing_projection('fixture-cache',response)['cost_micro_usd']==400
        response['usage']['input_tokens_details']['cached_tokens']=101
        assert billing_projection('fixture-cache',response)['cost_micro_usd'] is None
    finally:ROUTES.reset(token)

def test_expired_tariff_available_for_audit_cannot_dispatch(tmp_path):
    from types import SimpleNamespace
    from devpilot_core.modeling.authoring_role_binding import ROUTES,resolve_catalogue
    from devpilot_core.modeling.external_provider_enablement import ExternalProviderEnablementService
    from devpilot_core.modeling.authoring_e import billing_projection
    price={'currency':'USD','state':'known','input_per_1k_usd':.002,'output_per_1k_usd':.01,'cache_read_per_1k_usd':.0001,'cache_write_per_1k_usd':.004}
    proof={'status':'APPROVED','model_id':'fixture-model','model_version':'v1','provider_id':'fixture-provider','expires_at':int(time.time())-1,'artifact_types':['product-vision'],'competence_verified':True,'privacy_terms_verified':True,'license_verified':True,'retention_verified':True,'independent_evidence_refs':['fixture-only'],'roles':['AUTHOR'],'price_ref':'FIXTURE-RATE-1','endpoint':'https://offline.invalid/responses','secret_ref':'FIXTURE_KEY','price':price,'workspace_ids':['fixture'],'data_classes':['OWNER_AUTHORIZED_WORKSPACE_STAGING']}
    (tmp_path/'docs').mkdir();file=tmp_path/'docs/proof.json';file.write_bytes(canonical(proof))
    entry={**{k:proof[k] for k in ('model_id','model_version','provider_id','endpoint','roles','secret_ref','price_ref','price')},'transport':'openai-responses','access_route':'fixture-route','context_tokens':10000,'max_output_tokens':1000,'max_input_tokens':5000,'authority_ref':'docs/proof.json','authority_sha256':sha(file.read_bytes())}
    catalogue=SimpleNamespace(payload={'models':[{'model_id':'fixture-model','provider_id':'fixture-provider','capabilities':{'text_generation':'supported','structured_output':'supported'}}]},access_route=lambda _:SimpleNamespace(model_id='fixture-model',provider_id='fixture-provider',external_api=True))
    token=ROUTES.set({})
    try:
        live,denied=resolve_catalogue(tmp_path,catalogue,{'role_authorities':[entry]});assert not live and denied
        audit,_=resolve_catalogue(tmp_path,catalogue,{'role_authorities':[entry]},audit_only=True);key=next(iter(audit));assert audit[key]['audit_only'] and audit[key]['freshness']=='expired'
        response={'usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':0,'cache_write_tokens':0}}}
        assert billing_projection(key,response)['cost_micro_usd']==400
        service=SimpleNamespace(root=tmp_path,policy={'authoring_e_staging':{'enabled':True,'runtime_default':False,'workspace_owner_scope_enabled':True}})
        with pytest.raises(ValueError,match='AUDIT_OR_EXPIRED_NO_DISPATCH'):
            ExternalProviderEnablementService.authorize_authoring_e_staging(service,request=SimpleNamespace(provider=key),authorization=None,binding={})
    finally:ROUTES.reset(token)

@pytest.mark.parametrize('failure',['timeout','429'])
def test_operational_transport_failure_retains_unknown_without_retry(tmp_path,monkeypatch,failure):
    from pathlib import Path
    from devpilot_core.modeling.authoring_e import ERequest,EAuthorization,dispatch_e
    root=Path(__file__).resolve().parents[1];binding=digest('binding');source=digest('source');cycle=digest('cycle')
    req=ERequest('AUTHOR','openai','Controlled fixture instructions','Literal fixture source.',100,source)
    auth=EAuthorization('fixture',source,binding,(('AUTHOR','openai'),),int(time.time())+120,'OWNER_AUTHORIZED_WORKSPACE_STAGING',True)
    ledger=DurableAuthoringBudget(tmp_path/'fault.sqlite',workspace='fixture',cap=100000)
    ledger.reserve(cycle,binding,{'AUTHOR':req.cap(),'EVALUATOR_PRIMARY':1000})
    monkeypatch.setenv('OPENAI_API_KEY','fixture-only-spy-value');calls=[]
    def fail(*args):
        calls.append(failure)
        if failure=='timeout':raise TimeoutError('fixture transport timeout')
        from urllib.error import HTTPError
        raise HTTPError('https://offline.invalid',429,'fixture rate limit',None,None)
    result,receipt=dispatch_e(req,auth,ledger,cycle,root=root,post=fail)
    assert result['cost_micro_usd'] is None and not result['complete'] and not receipt['retry_allowed']
    assert ledger.read_attempt(cycle,'AUTHOR')['status']=='UNCERTAIN'
    assert ledger.view()['held_or_settled_micro_usd']==req.cap()+1000
    with pytest.raises(ValueError,match='NO_RETRY'):dispatch_e(req,auth,ledger,cycle,root=root,post=fail)
    assert calls==[failure]

