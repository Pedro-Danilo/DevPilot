from pathlib import Path
import json,time
import pytest
from devpilot_core.modeling.authoring_e import response_security_diagnostic,dispatch_e,EAuthorization,ERequest
from devpilot_core.policy.authoring_budget import canonical,sha
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
ROOT=Path(__file__).resolve().parents[1]
KEY={'workspace_id':'i42-validacion','semantic_type':'stakeholders','stage':'STAKEHOLDERS','artifact_id':'mip.artifact.phase03.01'}
H='a'*64;C='b'*64;R='c'*64

def test_safe_wire_and_escaped_credential():
    assert response_security_diagnostic(ROOT,canonical({'text':'Documento de negocio sin valores de acceso'}),'fixture-key') is None
    d=response_security_diagnostic(ROOT,b'{"text":"fixture-key"}','fixture-key');assert d['kind']=='EXACT_ACTIVE_CREDENTIAL'
    d=response_security_diagnostic(ROOT,b'{"text":"fixture-\\u006bey"}','fixture-key');assert d['kind']=='EXACT_ACTIVE_CREDENTIAL' and d['scope']=='DECODED_JSON'
    d=response_security_diagnostic(ROOT,canonical({'text':'sk-'+'x'*20}),'fixture-key');assert d['kind']=='SECRET_PATTERN_MATCH' and d['rule_ids'];assert 'x'*20 not in str(d)

@pytest.mark.parametrize('role,provider,var',[('AUTHOR','openai','OPENAI_API_KEY'),('EVALUATOR_PRIMARY','anthropic','ANTHROPIC_API_KEY'),('REFINER','openai','OPENAI_API_KEY'),('REEVAL_PRIMARY','anthropic','ANTHROPIC_API_KEY')])
def test_response_discarded_for_all_roles(tmp_path,monkeypatch,role,provider,var):
    monkeypatch.setenv(var,'fixture-key');req=ERequest(role,provider,'S','U',100,H);a=EAuthorization(KEY['workspace_id'],H,H,((role,provider),),int(time.time())+300,'OWNER_AUTHORIZED_B_STAGING',True)
    ledger=DurableAuthoringBudget(tmp_path/'ledger.db',workspace=KEY['workspace_id'],cap=64000000);caps={'AUTHOR':10000,'EVALUATOR_PRIMARY':10000,role: max(req.cap(),10000)};ledger.reserve(C,H,caps)
    payload=canonical({'text':'sk-'+'x'*20});result,receipt=dispatch_e(req,a,ledger,C,root=ROOT,post=lambda *_:payload)
    assert not result['complete'] and result['text']==b'' and receipt['transport_error']=='E_RESPONSE_SECRET_BLOCK'
    assert receipt['billing_status']=='UNKNOWN' and receipt['wire_response_sha256']==sha(b'') and receipt['response_security']['rule_ids']
    row=ledger.read_attempt(C,role);assert row['raw']==b'' and row['status']=='UNCERTAIN' and b'x'*20 not in row['receipt']
    with pytest.raises(ValueError):dispatch_e(req,a,ledger,C,root=ROOT,post=lambda *_:pytest.fail('retry'))

@pytest.mark.parametrize('err',['E_RESPONSE_SECRET_BLOCK','E_HTTP_STATUS_401','E_HTTP_STATUS_429','TimeoutError'])
def test_exact_historical_closure(tmp_path,err):
    l=DurableAuthoringBudget(tmp_path/'ledger.db',workspace=KEY['workspace_id'],cap=64000000);caps={'AUTHOR':368835,'EVALUATOR_PRIMARY':382240,'REFINER':436840,'REEVAL_PRIMARY':382240};l.reserve(C,H,caps);l.pin_job(C,{'artifact_key':KEY})
    token=l.claim(C,'AUTHOR',R,caps['AUTHOR'],binding=H);receipt=canonical(dict(role='AUTHOR',request_sha256=R,transport='HTTPS_POST',transport_error=err,complete=False,billing_status='UNKNOWN',cost_micro_usd=None,provider_response_id=None,raw_sha256=sha(b''),wire_response_sha256=sha(b''),retry_allowed=False));l.record(C,'AUTHOR',R,cost=None,raw=b'',receipt=receipt,fence=token);l.release_unused(C)
    kw=dict(binding=H,expected_request=R,expected_receipt=sha(receipt),actor='fixture-owner',expected_error='E_RESPONSE_SECRET_BLOCK')
    if err!='E_RESPONSE_SECRET_BLOCK':
        with pytest.raises(ValueError):l.acknowledge_author_auth_rejection(C,**kw)
        assert l.read_attempt(C,'AUTHOR')['status']=='UNCERTAIN';return
    with pytest.raises(ValueError):l.acknowledge_author_auth_rejection(C,**{**kw,'expected_receipt':'d'*64})
    ev=l.acknowledge_author_auth_rejection(C,**kw);assert ev==l.acknowledge_author_auth_rejection(C,**kw)
    assert ev['kind']=='RESPONSE_SECRET_REJECTION_HELD' and ev['provider_http_status'] is None and l.view()['held_or_settled_micro_usd']==368835 and l.rejected_hold_for_artifact(KEY)==368835
    assert l.read_attempt(C,'AUTHOR')['receipt']==receipt and l.read_attempt(C,'AUTHOR')['cost'] is None
    with pytest.raises(ValueError):l.claim(C,'AUTHOR',R,368835,binding=H)
    assert l.reserve('d'*64,'e'*64,caps)


# Authenticated synthetic end-to-end case; local run exceeded the execution limit.
from copy import deepcopy
from devpilot_core.modeling import external_catalogue as ec
from devpilot_core.policy.authoring_budget import digest
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,freeze,policy,SETTINGS,e_spy
from test_ie_int04_i02_b_final import register_operation,PREF
from devpilot_core.modeling import authoring_e
@pytest.mark.parametrize('wizard_runtime',['i42-validacion'],indirect=True)
def test_authenticated_secret_successor(wizard_runtime,monkeypatch):
    root,target,c,h,need,_=wizard_runtime;calls=[]
    monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls));monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    register_operation(c,h,{'workspace_id':target.name,'preferences':PREF})
    for provider in ('openai','anthropic'):
        register_operation(c,h,{'reuse_authority':{'route_id':'ie-authoring-'+provider,'authority_ref':'docs/validation/IE_I42_ROLE_'+provider.upper()+'.json'}})
    p=policy(c,h,need);p.pop('cap_micro_usd');configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':p})['data']['authoring_e'];plan=configured['authority_plan']
    proof={k:plan[k] for k in ('workspace_id','artifact_key','artifact_binding','source_set_sha256','cycle_revision','model_roles','role_binding_fingerprints','source_ids','strategy','max_refinements','max_external_dispatches')};proof.update(schema='IE-ARTIFACT-SINGLE-SCOPE/1',status='ACCEPTED_LIMITED_SCOPE',artifact_type='discovery',risk='low',expires_at=int(time.time())+3600,dual_deferred_explicitly=True,calibration_accepted=False,max_initial_candidates=1,max_cycle_cost_usd='1',technical_token_scope='IE-E-SUCCESSOR-BOUNDED/1')
    ref='docs/validation/fixture-flow-discovery.json';(root/ref).write_bytes(canonical(proof));register_operation(c,h,{'workspace_id':target.name,'scope_authority_ref':ref})
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'reconfigure','e_binding':configured['binding_sha256'],'e_policy':{**p,'sources':{}}})['data']['authoring_e'];assert configured['status']=='READY_E',configured
    res=post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e'];assert res['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',res
    assert len(calls)==2;rawsha=res['result']['fidelity']['raw_sha256'];binding=configured['binding_sha256']
    post(c,h,'discovery',{'mode':'IE_E','e_action':'review','e_binding':binding,'e_expected_sha256':rawsha});post(c,h,'discovery',{'mode':'IE_E','e_action':'transfer','e_binding':binding,'e_expected_sha256':rawsha});freeze(c,h,'discovery')
    frozen=target/'docs/00_product/problem_statement.md';frozen_hash=sha(frozen.read_bytes());b=deepcopy(ec.load(root)['bundle'])
    for row in list(b['role_authorities']):
        r='docs/validation/IE_I42_REFINE_'+row['provider_id'].upper()+'.json';raw=(root/r).read_bytes();b['role_authorities'].append({**row,'roles':json.loads(raw)['roles'],'authority_ref':r,'authority_sha256':sha(raw)})
    register_operation(c,h,{'bundle':b});e=status(c,h)['authoring_e'];assert e['status']=='CONFIGURE_E' and e['reusable_preferences'];assert any(m.get('refiner_eligible') for m in e['configuration_options']['models'])
    p=policy(c,h,need);p.pop('cap_micro_usd');p.update(refinement=True,refiner=p['author']);configured=post(c,h,'business-case',{'mode':'IE_E','e_action':'configure','e_policy':p})['data']['authoring_e'];plan=configured['authority_plan'];assert plan['max_external_dispatches']==4
    data=c.get(SETTINGS,headers=h).json()['data'];assert data['authority_plan']==plan and data['authority_plan_sha256']==configured['authority_plan_sha256']==digest(plan)
    request={'plan_sha256':digest(plan),'max_micro_usd':2000000,'expires_at':int(time.time())+3600,'ordinary_risk_confirmed':True,'data_authorized':True,'dual_sample_not_required':True}
    register_operation(c,h,{'workspace_id':target.name,'issue_scope':request});configured2=post(c,h,'business-case',{'mode':'IE_E','e_action':'reconfigure','e_binding':configured['binding_sha256'],'e_policy':{**p,'sources':{}}})['data']['authoring_e'];assert configured2['status']=='READY_E',configured2
    assert len(calls)==2 and sha(frozen.read_bytes())==frozen_hash

    def refused(identity,body,key):
        calls.append({'role':'AUTHOR','failure':'secret'});return canonical({'text':'sk-'+'x'*20})
    monkeypatch.setattr(authoring_e,'_https_post',refused)
    failed=post(c,h,'business-case',{'mode':'IE_E','e_binding':configured2['binding_sha256']})['data']['authoring_e']
    assert failed['status']=='E_RESPONSE_SECRET_BLOCK',failed
    assert not failed['result'].get('raw') and not failed['result'].get('q1')
    assert len(calls)==3 and 'acknowledge_secret_rejection' in failed['allowed_actions']
    req={'confirmed':True,'security_review_confirmed':True,'expected_binding':failed['binding_sha256'],'expected_request':failed['result']['author_receipt']['request_sha256']}
    post(c,h,'business-case',{'mode':'IE_E','e_action':'acknowledge_secret_rejection','e_operation':req})
    closed=status(c,h)['authoring_e'];assert closed['status']=='E_RESPONSE_SECRET_REJECTED_HELD',closed
    rows=[x for x in closed['budget']['attempts'] if x['cycle']==failed['result']['cycle']]
    assert {x['status'] for x in rows}=={'REJECTED_HELD','RELEASED'} and 'new_cycle' in closed['allowed_actions']
    assert next(x for x in rows if x['role']=='AUTHOR')['cost_micro_usd'] is None
    post(c,h,'business-case',{'mode':'IE_E','e_action':'acknowledge_secret_rejection','e_operation':req})
    new=post(c,h,'business-case',{'mode':'IE_E','e_action':'new_cycle','e_operation':{'confirmed':True,'expected_binding':closed['binding_sha256'],'reason':'Fixture: nuevo ciclo tras comprobar credencial','policy':{**p,'sources':{}}}})['data']['operation_result']
    assert new['status']=='E_PREFLIGHT_BLOCK',new
    plan=new['authority_plan'];assert plan['cycle_revision']>2
    request.update(plan_sha256=digest(plan),max_micro_usd=plan['reserve_micro_usd'],expires_at=int(time.time())+3600)
    register_operation(c,h,{'workspace_id':target.name,'issue_scope':request})
    ready=post(c,h,'business-case',{'mode':'IE_E','e_action':'reconfigure','e_binding':new['binding_sha256'],'e_policy':{**p,'sources':{}}})['data']['authoring_e'];assert ready['status']=='READY_E',ready
    monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls))
    success=post(c,h,'business-case',{'mode':'IE_E','e_binding':ready['binding_sha256']})['data']['authoring_e'];assert success['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',success
    rawsha=success['result']['fidelity']['raw_sha256'];binding=ready['binding_sha256']
    post(c,h,'business-case',{'mode':'IE_E','e_action':'review','e_binding':binding,'e_expected_sha256':rawsha});post(c,h,'business-case',{'mode':'IE_E','e_action':'transfer','e_binding':binding,'e_expected_sha256':rawsha});freeze(c,h,'business-case')
    assert sha(frozen.read_bytes())==frozen_hash and len(calls)==5

