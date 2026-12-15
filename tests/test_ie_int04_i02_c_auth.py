"""Isolated pilot admission and exact owner scope registration; zero provider calls."""
import json,time,shutil
from pathlib import Path
from copy import deepcopy
import pytest
from devpilot_core.modeling import external_catalogue as ec
from devpilot_core.modeling.catalog import ModelCapabilityCatalog
from devpilot_core.modeling.authoring_role_binding import resolve_catalogue,ROUTES
from devpilot_core.policy.authoring_budget import canonical,sha,digest
ROOT=Path(__file__).resolve().parents[1]
KEY={'workspace_id':'i42-validacion','semantic_type':'business-case','stage':'BUSINESS_ANALYSIS','artifact_id':'mip.artifact.phase02.01'}
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,freeze,policy,SETTINGS,e_spy
from test_ie_int04_i02_b_final import register_operation,PREF
from devpilot_core.modeling import authoring_e
@pytest.mark.parametrize('wizard_runtime',['i42-validacion'],indirect=True)
def test_authenticated_business_case_401_successor(wizard_runtime,monkeypatch):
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
        calls.append({'role':'AUTHOR','failure':401});raise ValueError('E_HTTP_STATUS_401')
    monkeypatch.setattr(authoring_e,'_https_post',refused)
    failed=post(c,h,'business-case',{'mode':'IE_E','e_binding':configured2['binding_sha256']})['data']['authoring_e']
    assert failed['status']=='E_PROVIDER_TRANSPORT_BLOCK',failed
    assert not failed['result'].get('raw') and not failed['result'].get('q1')
    assert len(calls)==3 and 'acknowledge_auth_rejection' in failed['allowed_actions']
    req={'confirmed':True,'expected_binding':failed['binding_sha256'],'expected_request':failed['result']['author_receipt']['request_sha256']}
    post(c,h,'business-case',{'mode':'IE_E','e_action':'acknowledge_auth_rejection','e_operation':req})
    closed=status(c,h)['authoring_e'];assert closed['status']=='E_PROVIDER_AUTH_REJECTED_HELD',closed
    rows=[x for x in closed['budget']['attempts'] if x['cycle']==failed['result']['cycle']]
    assert {x['status'] for x in rows}=={'REJECTED_HELD','RELEASED'} and 'new_cycle' in closed['allowed_actions']
    assert next(x for x in rows if x['role']=='AUTHOR')['cost_micro_usd'] is None
    post(c,h,'business-case',{'mode':'IE_E','e_action':'acknowledge_auth_rejection','e_operation':req})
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

@pytest.mark.parametrize('transport_error',['E_HTTP_STATUS_401','TimeoutError','E_HTTP_STATUS_429'])
def test_historical_reservations_and_rejection_scope(tmp_path,transport_error):
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    ledger=DurableAuthoringBudget(tmp_path/'ledger.sqlite',workspace=KEY['workspace_id'],cap=64000000)
    cycle='a'*64; binding='b'*64; req='c'*64
    caps={'AUTHOR':354600,'EVALUATOR_PRIMARY':386036,'REEVAL_PRIMARY':386036,'REFINER':441585}
    ledger.reserve(cycle,binding,caps);ledger.pin_job(cycle,{'artifact_key':KEY})
    token=ledger.claim(cycle,'AUTHOR',req,354600,binding=binding)
    rr={'role':'AUTHOR','request_sha256':req,'transport':'HTTPS_POST','transport_error':transport_error,'complete':False,'billing_status':'UNKNOWN','cost_micro_usd':None,'provider_response_id':None,'raw_sha256':sha(b''),'wire_response_sha256':sha(b''),'retry_allowed':False}
    receipt=canonical(rr);ledger.record(cycle,'AUTHOR',req,cost=None,raw=b'',receipt=receipt,fence=token)
    assert ledger.view()['held_or_settled_micro_usd']==1568257
    kw={'binding':binding,'expected_request':req,'expected_receipt':sha(receipt),'actor':'fixture-owner'}
    with pytest.raises(ValueError):ledger.acknowledge_author_auth_rejection(cycle,**{**kw,'expected_receipt':'d'*64})
    if transport_error!='E_HTTP_STATUS_401':
        with pytest.raises(ValueError):ledger.acknowledge_author_auth_rejection(cycle,**kw)
        assert ledger.view()['held_or_settled_micro_usd']==1568257
        with pytest.raises(ValueError):ledger.reserve('d'*64,'e'*64,caps)
        return
    event=ledger.acknowledge_author_auth_rejection(cycle,**kw)
    assert ledger.acknowledge_author_auth_rejection(cycle,**kw)==event
    assert ledger.view()['held_or_settled_micro_usd']==354600
    assert ledger.rejected_hold_for_artifact(KEY)==354600 and ledger.rejected_hold_for_artifact({**KEY,'artifact_id':'other'})==0
    assert ledger.read_attempt(cycle,'AUTHOR')['receipt']==receipt
    with pytest.raises(ValueError):ledger.claim(cycle,'AUTHOR',req,354600,binding=binding)
    assert ledger.reserve('d'*64,'e'*64,caps)
