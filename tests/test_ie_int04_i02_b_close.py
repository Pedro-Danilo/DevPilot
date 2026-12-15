"""I42 closure: no real model, credentials, or real workspace writes."""
import json,time
from pathlib import Path
import pytest
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_role_binding import ROUTES,cost_upper
from devpilot_core.policy.authoring_budget import canonical
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,freeze,e_spy,policy,SETTINGS
from test_ie_int04_i02_b_final import PREF,write_proof,register_operation
from devpilot_core.modeling import external_catalogue as ec

@pytest.mark.parametrize('native', ['openai','anthropic'])
def test_exact_rebind_billing_reuses_native(native):
    base=authoring_e.MODELS.base[native]
    route={'provider_id':native,'model_id':base[0],'access_route':'ie-authoring-'+native,'endpoint':'https://'+base[1]+base[2],'transport':'openai-responses' if native=='openai' else 'anthropic-messages','price_ref':authoring_e.REBIND_PRICE_REF,'price':{'currency':'USD','state':'known','input_per_1k_usd':.002,'output_per_1k_usd':.01,'cache_read_per_1k_usd':.0001,'cache_write_per_1k_usd':.005 if native=='openai' else .004},'max_output_tokens':64000}
    response={'service_tier':'default','usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':10,'cache_write_tokens':20,'cache_write_tokens_details':{'ttl_30m_tokens':10,'ttl_12h_tokens':10}}}} if native=='openai' else {'service_tier':'standard','usage':{'input_tokens':100,'output_tokens':20,'cache_read_input_tokens':10,'cache_creation_input_tokens':20,'cache_creation':{'ephemeral_5m_input_tokens':10,'ephemeral_1h_input_tokens':10}}}
    expected=authoring_e.billing_projection(native,response);token=ROUTES.set({'test-route':route})
    try:
        assert authoring_e.billing_projection('test-route',response)==expected
        assert cost_upper('test-route',1000,1000)==(15000 if native=='openai' else 14000)
        route['price']['cache_write_per_1k_usd']=.001
        with pytest.raises(ValueError,match='E_REBIND_NATIVE_TARIFF_DRIFT'):authoring_e.billing_projection('test-route',response)
    finally:ROUTES.reset(token)

def test_successor_scope_with_original_token_policy(wizard_runtime,monkeypatch):
    root,target,c,h,need,_=wizard_runtime;calls=[];monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls));monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    initial=c.get(SETTINGS,headers=h);assert initial.status_code==200,initial.text
    d=initial.json()['data'];assert d['workspace_id']==target.name and d['authority_plan'] is None
    register_operation(c,h,{'workspace_id':target.name,'preferences':PREF})
    e=status(c,h)['authoring_e'];assert e['reusable_preferences'] and e['preference_needs_review'] and e['author']==e['evaluator']=='' and calls==[]
    for provider in ('openai','anthropic'):
        req=write_proof(root,provider,target.name); rp=root/req['authority_ref']; source=Path(__file__).resolve().parents[1]/'docs/validation'/('IE_I42_ROLE_'+provider.upper()+'.json'); body=json.loads(source.read_bytes()); body.update(workspace_ids=[target.name],expires_at=int(time.time())+3600,note='Isolated test clone only, no real authority'); rp.write_bytes(canonical(body)); register_operation(c,h,{'reuse_authority':req})
    token=root/'.devpilot/modeling/token_budget_policy.json';private=token.read_bytes()
    assert json.loads(private)['scopes']['request']['max_tokens']==8192
    e=status(c,h)['authoring_e'];assert e['reusable_preferences'] and not e['preference_needs_review'] and e['author'] and e['evaluator'] and calls==[]
    p=policy(c,h,need);p.pop('cap_micro_usd');assert p['author']==e['author'] and p['evaluator']==e['evaluator']
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':p})['data']['authoring_e'];assert configured['status']!='READY_E',configured
    assert not calls;plan=configured['authority_plan'];assert plan['cycle_revision']==2
    data=c.get(SETTINGS,headers=h).json()['data'];assert data['authority_plan']==plan
    proof={k:v for k,v in plan.items() if k in ('workspace_id','artifact_key','artifact_binding','source_set_sha256','cycle_revision','model_roles','role_binding_fingerprints','source_ids','strategy','max_refinements','max_external_dispatches')}
    proof.update(technical_token_scope='IE-E-SUCCESSOR-BOUNDED/1',schema='IE-ARTIFACT-SINGLE-SCOPE/1',status='ACCEPTED_LIMITED_SCOPE',artifact_type='discovery',risk='low',expires_at=int(time.time())+3600,dual_deferred_explicitly=True,calibration_accepted=False,max_initial_candidates=1,max_cycle_cost_usd='5',note='Synthetic isolated test only; never transfer to runtime')
    ref='docs/validation/fixture-cycle.json';(root/ref).write_bytes(canonical({**proof,'source_set_sha256':'0'*64}));rev=data['revision'];resp=c.post(SETTINGS,headers=h,json={'workspace_id':target.name,'scope_authority_ref':ref,'expected_revision':rev});assert resp.status_code==409,resp.text
    (root/ref).write_bytes(canonical({**proof,'role_binding_fingerprints':{k:'0'*64 for k in proof['role_binding_fingerprints']}}));resp=c.post(SETTINGS,headers=h,json={'workspace_id':target.name,'scope_authority_ref':ref,'expected_revision':rev});assert resp.status_code==409,resp.text
    (root/ref).write_bytes(canonical(proof));register_operation(c,h,{'workspace_id':target.name,'scope_authority_ref':ref})
    # Registration alone cannot authorize the prior revision.
    e=status(c,h)['authoring_e'];assert e['status']!='READY_E' and not calls
    post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']},409);assert not calls
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'reconfigure','e_binding':configured['binding_sha256'],'e_policy':{**p,'sources':{}}})['data']['authoring_e'];assert configured['status']=='READY_E',(configured.get('next_action'),configured.get('preflight_report'))
    assert configured['preflight_report']['token_plan']['roles']['AUTHOR']['output_upper']==24576
    assert token.read_bytes()==private
    res=post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e'];assert res['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',res
    assert len(calls)==2;rawsha=res['result']['fidelity']['raw_sha256'];binding=configured['binding_sha256']
    post(c,h,'discovery',{'mode':'IE_E','e_action':'review','e_binding':binding,'e_expected_sha256':rawsha});post(c,h,'discovery',{'mode':'IE_E','e_action':'transfer','e_binding':binding,'e_expected_sha256':rawsha});freeze(c,h,'discovery')
    e=status(c,h)['authoring_e'];assert e['reusable_preferences'] and e['author']==p['author'] and e['evaluator']==p['evaluator'] and e['status']=='CONFIGURE_E' and not e.get('network_enabled') and not e.get('consent',{}).get('effective') and len(calls)==2
    p2=policy(c,h,need);p2.pop('cap_micro_usd');configured2=post(c,h,'business-case',{'mode':'IE_E','e_action':'configure','e_policy':p2})['data']['authoring_e'];assert configured2['status']!='READY_E' and configured2['authority_plan']['artifact_key']['semantic_type']=='business-case' and 'reconfigure' in configured2['allowed_actions'] and len(calls)==2
    # No grant crosses artifact boundaries. Editing the approved bytes revokes
    # the registered reference by hash on subsequent inspection.
    key=proof['artifact_key'];assert ec.registered_scope(root,target.name,key)
    (root/ref).write_bytes(canonical({**proof,'risk':'high'}));assert not ec.registered_scope(root,target.name,key)
