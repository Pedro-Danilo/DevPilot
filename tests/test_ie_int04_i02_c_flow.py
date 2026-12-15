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
@pytest.fixture
def pilot(tmp_path):
    for rel in ('.devpilot/modeling/model_capability_catalog.json','.devpilot/modeling/external_provider_enablement_policy.json','docs/validation/artifact_profiles.json',*['docs/validation/'+x for x in ('IE_I42_ROLE_OPENAI.json','IE_I42_ROLE_ANTHROPIC.json','IE_I42_REFINE_OPENAI.json','IE_I42_REFINE_ANTHROPIC.json','IE_I42_REFINE_BASIS.json')]):
        dest=tmp_path/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dest)
    b={}
    for p in ('openai','anthropic'):b=ec.adopt_role_reference(tmp_path,b,{'route_id':'ie-authoring-'+p,'authority_ref':'docs/validation/IE_I42_ROLE_'+p.upper()+'.json'})
    for r in list(b['role_authorities']):
        ref='docs/validation/IE_I42_REFINE_'+r['provider_id'].upper()+'.json';raw=(tmp_path/ref).read_bytes();b['role_authorities'].append({**r,'authority_ref':ref,'authority_sha256':sha(raw),'roles':json.loads(raw)['roles']})
    return tmp_path,b

def test_exact_pilot_admission_and_historical_identity(pilot):
    root,b=pilot;summary=ec.validate(root,b);assert summary['authorities_verified']==2 and summary['provisional_authorities']==2
    p=json.loads((root/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging'];cat=ModelCapabilityCatalog(root)
    def resolve(key,rows):return resolve_catalogue(root,cat,{**p,'role_authorities':rows},include_configuration=False,artifact_key=key)
    routes,denied=resolve(KEY,b['role_authorities']);assert not denied and len(routes)==2
    assert {role for r in routes.values() for role in r['roles']}=={'AUTHOR','REFINER','EVALUATOR_PRIMARY','REEVAL_PRIMARY'}
    assert all(r['proof']['competence_verified'] is False for r in routes.values())
    oldkey={**KEY,'semantic_type':'discovery','stage':'PROBLEM_DISCOVERY','artifact_id':'mip.artifact.phase01.01'}
    old,_=resolve(oldkey,b['role_authorities'][:2]);after,_=resolve(oldkey,b['role_authorities']);assert old==after
    for key in ({**KEY,'workspace_id':'other'},{**KEY,'artifact_id':'wrong'}):
        r,_=resolve(key,b['role_authorities']);assert all('REFINER' not in v['roles'] and 'REEVAL_PRIMARY' not in v['roles'] for v in r.values())
    duplicate=deepcopy(b['role_authorities']);duplicate.append(duplicate[-1]);r,denied=resolve(KEY,duplicate);assert denied and not any('REEVAL_PRIMARY' in v['roles'] for v in r.values())
    path=root/'docs/validation/IE_I42_REFINE_BASIS.json';path.write_bytes(path.read_bytes()+b' ');r,denied=resolve(KEY,b['role_authorities']);assert denied and all(len(v['roles'])==1 for v in r.values());ROUTES.set({})

def test_owner_scope_exact_preview_commit_and_guards(pilot):
    root,b=pilot;before=ec.load(root)
    plan={'workspace_id':KEY['workspace_id'],'artifact_key':KEY,'artifact_binding':'a'*64,'source_set_sha256':'b'*64,'cycle_revision':2,'model_roles':{'AUTHOR':'gpt-6.1-sol','EVALUATOR_PRIMARY':'claude-sonnet-5-5','REFINER':'gpt-6.1-sol','REEVAL_PRIMARY':'claude-sonnet-5-5'},'role_binding_fingerprints':{x:'c'*64 for x in ('AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY')},'source_ids':['discovery','project-context','owner-constraints'],'strategy':'A0','max_refinements':1,'max_external_dispatches':4,'reserve_micro_usd':1500000,'remaining_micro_usd':63000000}
    request={'workspace_id':KEY['workspace_id'],'expected_revision':0,'issue_scope':{'plan_sha256':digest(plan),'max_micro_usd':1600000,'expires_at':int(time.time())+3600,'ordinary_risk_confirmed':True,'data_authorized':True,'dual_sample_not_required':True}}
    def run(r=request,p=plan):return ec.register(root,r,'fixture-owner',workspace_id=KEY['workspace_id'],authority_plan=p)
    for k,v in [('plan_sha256','0'*64),('max_micro_usd',1400000),('max_micro_usd',2000001),('expires_at',int(time.time())-1),('ordinary_risk_confirmed',False),('dual_sample_not_required',False),('data_authorized',False)]:
        with pytest.raises(ValueError):run({**request,'issue_scope':{**request['issue_scope'],k:v}})
    preview=run();assert ec.load(root)==before and not list((root/'docs/validation').glob('IE_UI_SCOPE*'))
    with pytest.raises(ValueError):run({**request,'confirmed':True,'expected_plan_sha256':'0'*64})
    saved=run({**request,'confirmed':True,'expected_plan_sha256':preview['plan_sha256']});assert saved['model_calls']==0 and saved['revision']==1
    scope=ec.registered_scope(root,KEY['workspace_id'],KEY);assert scope['cycle_revision']==2
    proof=json.loads((root/scope['single_scope_adjudication_ref']).read_bytes());assert proof['max_cycle_cost_usd']=='1.600000' and proof['owner_actor']=='fixture-owner'
    with pytest.raises(ValueError,match='E_GATEWAY_CONFIG_STALE'):run()
    assert not ec.registered_scope(root,KEY['workspace_id'],{**KEY,'artifact_id':'other'})

from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,freeze,policy,SETTINGS,e_spy
from test_ie_int04_i02_b_final import register_operation,PREF
from devpilot_core.modeling import authoring_e
@pytest.mark.parametrize('wizard_runtime',['i42-validacion'],indirect=True)
def test_authenticated_business_case_scope_after_discovery(wizard_runtime,monkeypatch):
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
