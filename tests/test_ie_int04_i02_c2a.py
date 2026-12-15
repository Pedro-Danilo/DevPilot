"""C2A: existing route discovery and distinct project/cycle budget limits.
All external transports in authenticated tests are fake; no live credentials.
"""
from pathlib import Path
import json
import shutil
import pytest
from devpilot_core.application import authoring_workspace_e as ws
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_role_binding import ARTIFACT_SCOPE, ROUTES
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,install_roles,policy,authorize_family,e_spy,freeze,principal

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def scope_tokens(tmp_path):
    root=tmp_path/'static'
    shutil.copytree(ROOT/'.devpilot/modeling',root/'.devpilot/modeling')
    shutil.copyfile(ROOT/'.devpilot/providers.yaml.example',root/'.devpilot/providers.yaml.example')
    (root/'docs/validation').mkdir(parents=True)
    shutil.copyfile(ROOT/'docs/validation/artifact_profiles.json',root/'docs/validation/artifact_profiles.json')
    scope={'root':str(root),'artifact_key':{'workspace_id':'i42-fixture','semantic_type':'discovery'}}
    a=ws._TARGET.set(scope);b=ARTIFACT_SCOPE.set(scope);c=ROUTES.set({})
    try:yield root
    finally:ROUTES.reset(c);ARTIFACT_SCOPE.reset(b);ws._TARGET.reset(a)


def test_known_historical_routes_not_executable(scope_tokens,monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','fixture-not-a-key');monkeypatch.delenv('ANTHROPIC_API_KEY',raising=False)
    rows=ws._configuration_options(scope_tokens)['models'];historical={r['provider']:r for r in rows if r.get('historical_route')}
    assert set(historical)=={'openai','anthropic'}
    assert historical['openai']['configured_roles']==['AUTHOR','REFINER']
    assert historical['anthropic']['configured_roles']==['EVALUATOR_PRIMARY','REEVAL_PRIMARY']
    assert historical['openai']['credential_present'] and not historical['anthropic']['credential_present']
    assert all(not r['author_eligible'] and not r['evaluator_eligible'] and r['eligibility_reason']=='E_ARTIFACT_COMPETENCE_EVIDENCE_REQUIRED' for r in historical.values())
    assert 'fixture-not-a-key' not in json.dumps(rows)
    with pytest.raises(ValueError,match='E_ROLE_NOT_ELIGIBLE'):
        ws._role_providers(scope_tokens,historical['openai']['id'],historical['anthropic']['id'],False)


def test_optional_cap_is_policy_derived_and_existing_cap_is_not_changed(tmp_path,scope_tokens,monkeypatch):
    monkeypatch.setattr(ws,'_role_providers',lambda *a,**kw:[])
    act=tmp_path/'act.json';db=tmp_path/'budget.sqlite';workspace='i42-fixture'
    body={'strategy':'A0','mode':ws.engine.SINGLE,'author':'a','evaluator':'b','refinement':False,'sources':{},'egress_confirmed':True}
    base,locked=ws._successor_project_cap(scope_tokens,workspace,act,db)
    assert (base,locked)==(64_000_000,False) and not db.exists()
    normalized=ws.validate_policy(body,scope_tokens,project_cap=(base,locked))
    assert normalized['cap_micro_usd']==base and normalized['budget_advisory'] is True and 'cap_micro_usd' not in body
    for bad in (None,True,0,base+1):
        with pytest.raises(ValueError,match='E_BUDGET_POLICY_CHANGED'):
            ws.validate_policy({**body,'cap_micro_usd':bad},scope_tokens,project_cap=(base,False))
    assert ws.validate_policy({**body,'cap_micro_usd':2_000_000},scope_tokens,project_cap=(base,False))['cap_micro_usd']==2_000_000
    act.write_text(json.dumps({'workspace_id':workspace,'cap_micro_usd':2_000_000}))
    assert ws._successor_project_cap(scope_tokens,workspace,act,db)==(2_000_000,True)
    ledger=DurableAuthoringBudget(db,workspace=workspace,cap=2_000_000);before=db.read_bytes()
    assert ws._successor_project_cap(scope_tokens,workspace,act,db)==(2_000_000,True)
    assert ws.validate_policy(body,scope_tokens,project_cap=(2_000_000,True))['cap_micro_usd']==2_000_000
    with pytest.raises(ValueError,match='E_BUDGET_POLICY_CHANGED'):
        ws.validate_policy({**body,'cap_micro_usd':base},scope_tokens,project_cap=(2_000_000,True))
    assert db.read_bytes()==before
    with pytest.raises(ValueError,match='E_SINGLE_RESERVATION_SCOPE'):
        ledger.reserve('a'*64,'b'*64,{'AUTHOR':101,'EVALUATOR_PRIMARY':100},limited_authority={'sha256':'c'*64,'max_micro_usd':200,'max_dispatches':2})
    assert ledger.view()['attempts']==[]


def test_authenticated_existing_routes_and_optional_cap_with_separate_cycle_authority(wizard_runtime,monkeypatch):
    root,target,c,h,need,_=wizard_runtime
    monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    calls=[];monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls))
    p=status(c,h)['authoring_e'];assert p['project_budget_cap_micro_usd']==64_000_000 and not p['project_budget_cap_locked']
    known=[m for m in p['configuration_options']['models'] if m.get('historical_route')]
    assert len(known)==2 and not any(m['author_eligible'] or m['evaluator_eligible'] for m in known)
    install_roles(wizard_runtime)
    # Fixture widens token envelopes only; use the real workspace cost limit.
    token=root/'.devpilot/modeling/token_budget_policy.json';data=json.loads(token.read_bytes());data['scopes']['workspace']['max_cost_usd']=64;token.write_text(json.dumps(data))
    body=policy(c,h,need);body.pop('cap_micro_usd')
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':body})['data']['authoring_e']
    assert configured['status']!='READY_E' and not calls
    db=root/'outputs/authoring_e'/target.name/'budget.sqlite';assert not db.exists()
    post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']},409);assert not calls
    # Authority is synthetic, only for this isolated test, with $5 cycle max.
    configured=authorize_family(wizard_runtime,'discovery',body,configured)
    assert configured['status']=='READY_E',configured
    assert configured['cap_micro_usd']==64_000_000 and configured['reserve_micro_usd']<=5_000_000
    result=post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e']
    assert result['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',result
    assert len(calls)==2 and result['budget']['cap_micro_usd']==64_000_000
    rawsha=result['result']['fidelity']['raw_sha256'];binding=configured['binding_sha256']
    post(c,h,'discovery',{'mode':'IE_E','e_action':'review','e_binding':binding,'e_expected_sha256':rawsha})
    post(c,h,'discovery',{'mode':'IE_E','e_action':'transfer','e_binding':binding,'e_expected_sha256':rawsha})
    freeze(c,h,'discovery');before=db.read_bytes();n=status(c,h)['authoring_e'];assert n['project_budget_cap_locked'] and n['project_budget_cap_micro_usd']==64_000_000
    assert db.read_bytes()==before and len(calls)==2
