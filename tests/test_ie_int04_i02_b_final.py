"""Consolidated B closure engineering: isolated synthetic evidence only.
No real provider, grant, workspace, Git or business decision is modified.
"""
from copy import deepcopy
from pathlib import Path
import json,time,shutil
import pytest
from devpilot_core.application import authoring_workspace_e as ws
from devpilot_core.modeling import external_catalogue as ec, authoring_e
from devpilot_core.policy.authoring_budget import canonical,sha,digest
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,freeze,e_spy,policy,SETTINGS
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def regroot(tmp_path):
    for rel in ('.devpilot/modeling/model_capability_catalog.json','.devpilot/modeling/external_provider_enablement_policy.json','docs/validation/artifact_profiles.json'):
        dst=tmp_path/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dst)
    return tmp_path

PREF={'author_route':'ie-authoring-openai','evaluator_route':'ie-authoring-anthropic','refiner_route':None,'strategy':'A0','refinement':False}

def test_preferences_review_commit_no_authority(regroot):
    root=regroot;before=ec.load(root);payload={'preferences':PREF,'workspace_id':'fixture','expected_revision':0}
    preview=ec.register(root,payload,'fixture-owner',workspace_id='fixture')
    assert preview['status']=='CONFIG_REVIEW_REQUIRED' and ec.load(root)==before
    with pytest.raises(ValueError,match='E_GATEWAY_PREFERENCE_WORKSPACE'):ec.register(root,payload,'fixture-owner',workspace_id='other')
    with pytest.raises(ValueError,match='E_GATEWAY_CONFIG_PLAN_STALE'):ec.register(root,{**payload,'confirmed':True,'expected_plan_sha256':'0'*64},'fixture-owner',workspace_id='fixture')
    done=ec.register(root,{**payload,'confirmed':True,'expected_plan_sha256':preview['plan_sha256']},'fixture-owner',workspace_id='fixture')
    assert done['status']=='CONFIG_REGISTERED_NOT_GRANTED' and done['model_calls']==0
    saved=ec.load(root);assert saved['bundle']['workspace_preferences']['fixture']==PREF and 'role_authorities' not in saved['bundle']
    with pytest.raises(ValueError,match='E_GATEWAY_CONFIG_STALE'):ec.register(root,payload,'fixture-owner',workspace_id='fixture')
    bad={**PREF,'evaluator_route':PREF['author_route']}
    with pytest.raises(ValueError,match='E_GATEWAY_PREFERENCE_INDEPENDENCE'):ec.register(root,{**payload,'expected_revision':1,'preferences':bad},'fixture-owner',workspace_id='fixture')


def test_preference_not_eligible_or_ambiguous_no_fallback():
    models=[{'id':'a','access_route':PREF['author_route'],'canonical_model_id':'A','author_eligible':True}, {'id':'j','access_route':PREF['evaluator_route'],'canonical_model_id':'J','evaluator_eligible':True}, {'id':'other','access_route':'other','canonical_model_id':'O','author_eligible':True,'evaluator_eligible':True}]
    for m in models:m.setdefault('author_eligible',False);m.setdefault('evaluator_eligible',False)
    options={'models':models,'workspace_preferences':PREF};assert ws.reusable_authoring_selection(options)['author']=='a'
    models[0]['author_eligible']=False;assert ws.reusable_authoring_selection(options)['author']==''
    models[0]['author_eligible']=True;models.append({**models[0],'id':'a-other-version'});assert ws.reusable_authoring_selection(options)['author']==''
    models.pop();models[1]['canonical_model_id']='A';assert ws.reusable_authoring_selection(options)['evaluator']==''


def write_proof(root,provider,workspace,*,fixture_only=False):
    # Synthetic contract data in the disposable test root only. The positive
    # branch deliberately omits the fixture-only flag to exercise approved
    # evidence parsing; no such evidence is installed in PRODUCT.
    native=authoring_e.MODELS.base[provider];route=next(r for r in ec.technical_routes(root) if r['id']=='ie-authoring-'+provider)
    price={**route['cost'],'currency':'USD','cache_read_per_1k_usd':0.0001,'cache_write_per_1k_usd':0.004}
    proof={'status':'APPROVED','note':'Synthetic isolated test only; never transfer to runtime','model_id':native[0],'provider_id':provider,'canonical_model_id':native[0],'model_version':'fixture-v1','model_family':'fixture-'+provider,'transport':'openai-responses' if provider=='openai' else 'anthropic-messages','access_route':route['id'],'endpoint':'https://'+native[1]+native[2],'secret_ref':native[3],'roles':['AUTHOR','REFINER'] if provider=='openai' else ['EVALUATOR_PRIMARY','REEVAL_PRIMARY'],'price_ref':'FIXTURE-PRICE-'+provider,'price':price,'context_tokens':200000,'max_input_tokens':120000,'max_output_tokens':64000,'artifact_types':['discovery','business-case'],'expires_at':int(time.time())+3600,'competence_verified':True,'privacy_terms_verified':True,'license_verified':True,'retention_verified':True,'independent_evidence_refs':['fixture-independent'],'workspace_ids':[workspace],'data_classes':[ws.DATA_CLASS]}
    if fixture_only:proof['fixture_only']=True
    ref='docs/validation/fixture-'+provider+'.json';(root/ref).write_bytes(canonical(proof));return {'route_id':route['id'],'authority_ref':ref}


def test_existing_reference_path_and_fixture_rejection(regroot):
    with pytest.raises(ValueError,match='E_GATEWAY_PROOF_PATH'):ec.adopt_role_reference(regroot,{}, {'route_id':PREF['author_route'],'authority_ref':'../../secret.json'})
    req=write_proof(regroot,'openai','fixture',fixture_only=True)
    with pytest.raises(ValueError,match='E_GATEWAY_FIXTURE_NOT_AUTHORITY'):ec.adopt_role_reference(regroot,{},req)
    req=write_proof(regroot,'openai','fixture');row=ec.adopt_role_reference(regroot,{},req)['role_authorities'][0]
    assert row['access_route']==req['route_id'] and row['authority_sha256']==sha((regroot/req['authority_ref']).read_bytes())
    proof=json.loads((regroot/req['authority_ref']).read_bytes());proof['endpoint']='https://wrong.invalid/v1/responses';(regroot/req['authority_ref']).write_bytes(canonical(proof))
    with pytest.raises(ValueError,match='E_GATEWAY_REUSE_NATIVE_TRANSPORT_DRIFT'):ec.adopt_role_reference(regroot,{},req)


def register_operation(c,h,payload):
    revision=c.get(SETTINGS,headers=h).json()['data']['revision'];request={**payload,'expected_revision':revision}
    r=c.post(SETTINGS,headers=h,json=request);assert r.status_code==200,r.text
    review=r.json()['data'];assert review['status']=='CONFIG_REVIEW_REQUIRED'
    r=c.post(SETTINGS,headers=h,json={**request,'confirmed':True,'expected_plan_sha256':review['plan_sha256']});assert r.status_code==200,r.text
    assert r.json()['data']['status']=='CONFIG_REGISTERED_NOT_GRANTED';return r.json()['data']


def test_authenticated_consolidated_preferences_roles_scope_and_next_family(wizard_runtime,monkeypatch):
    root,target,c,h,need,_=wizard_runtime;calls=[];monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls));monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    initial=c.get(SETTINGS,headers=h);assert initial.status_code==200,initial.text
    d=initial.json()['data'];assert d['workspace_id']==target.name and d['authority_plan'] is None
    register_operation(c,h,{'workspace_id':target.name,'preferences':PREF})
    e=status(c,h)['authoring_e'];assert e['reusable_preferences'] and e['preference_needs_review'] and e['author']==e['evaluator']=='' and calls==[]
    for provider in ('openai','anthropic'):
        register_operation(c,h,{'reuse_authority':write_proof(root,provider,target.name)})
    # Same authority proof/route, now eligible; no fixture widening of model
    # window needed, but token fixture's workspace caps are intentionally set
    # to the existing integration-test envelope to test the ordinary route.
    token=root/'.devpilot/modeling/token_budget_policy.json';data=json.loads(token.read_bytes())
    for sc in data['scopes'].values():sc.update(max_tokens=1000000,max_cost_usd=64)
    token.write_bytes(canonical(data))
    e=status(c,h)['authoring_e'];assert e['reusable_preferences'] and not e['preference_needs_review'] and e['author'] and e['evaluator'] and calls==[]
    p=policy(c,h,need);p.pop('cap_micro_usd');assert p['author']==e['author'] and p['evaluator']==e['evaluator']
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':p})['data']['authoring_e'];assert configured['status']!='READY_E',configured
    assert not calls;plan=configured['authority_plan'];assert plan['cycle_revision']==2
    data=c.get(SETTINGS,headers=h).json()['data'];assert data['authority_plan']==plan
    proof={k:v for k,v in plan.items() if k in ('workspace_id','artifact_key','artifact_binding','source_set_sha256','cycle_revision','model_roles','role_binding_fingerprints','source_ids','strategy','max_refinements','max_external_dispatches')}
    proof.update(schema='IE-ARTIFACT-SINGLE-SCOPE/1',status='ACCEPTED_LIMITED_SCOPE',artifact_type='discovery',risk='low',expires_at=int(time.time())+3600,dual_deferred_explicitly=True,calibration_accepted=False,max_initial_candidates=1,max_cycle_cost_usd='5',note='Synthetic isolated test only; never transfer to runtime')
    ref='docs/validation/fixture-cycle.json';(root/ref).write_bytes(canonical({**proof,'source_set_sha256':'0'*64}));rev=data['revision'];resp=c.post(SETTINGS,headers=h,json={'workspace_id':target.name,'scope_authority_ref':ref,'expected_revision':rev});assert resp.status_code==409,resp.text
    (root/ref).write_bytes(canonical({**proof,'role_binding_fingerprints':{k:'0'*64 for k in proof['role_binding_fingerprints']}}));resp=c.post(SETTINGS,headers=h,json={'workspace_id':target.name,'scope_authority_ref':ref,'expected_revision':rev});assert resp.status_code==409,resp.text
    (root/ref).write_bytes(canonical(proof));register_operation(c,h,{'workspace_id':target.name,'scope_authority_ref':ref})
    # Registration alone cannot authorize the prior revision.
    e=status(c,h)['authoring_e'];assert e['status']!='READY_E' and not calls
    post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']},409);assert not calls
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'reconfigure','e_binding':configured['binding_sha256'],'e_policy':{**p,'sources':{}}})['data']['authoring_e'];assert configured['status']=='READY_E',configured
    res=post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e'];assert res['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',res
    assert len(calls)==2;rawsha=res['result']['fidelity']['raw_sha256'];binding=configured['binding_sha256']
    post(c,h,'discovery',{'mode':'IE_E','e_action':'review','e_binding':binding,'e_expected_sha256':rawsha});post(c,h,'discovery',{'mode':'IE_E','e_action':'transfer','e_binding':binding,'e_expected_sha256':rawsha});freeze(c,h,'discovery')
    e=status(c,h)['authoring_e'];assert e['reusable_preferences'] and e['author']==p['author'] and e['evaluator']==p['evaluator'] and e['status']=='CONFIGURE_E' and not e.get('network_enabled') and not e.get('consent',{}).get('effective') and len(calls)==2
    p2=policy(c,h,need);p2.pop('cap_micro_usd');configured2=post(c,h,'business-case',{'mode':'IE_E','e_action':'configure','e_policy':p2})['data']['authoring_e'];assert configured2['status']!='READY_E' and configured2['authority_plan']['artifact_key']['semantic_type']=='business-case' and 'reconfigure' in configured2['allowed_actions'] and len(calls)==2
    # No grant crosses artifact boundaries. Editing the approved bytes revokes
    # the registered reference by hash on subsequent inspection.
    key=proof['artifact_key'];assert ec.registered_scope(root,target.name,key)
    (root/ref).write_bytes(canonical({**proof,'risk':'high'}));assert not ec.registered_scope(root,target.name,key)
