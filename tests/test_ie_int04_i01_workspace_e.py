"""Authenticated PRODUCT bootstrap + E runtime; provider HTTPS replaced by a spy."""
from pathlib import Path
import json,os
import pytest
from fastapi.testclient import TestClient
from devpilot_core.application import authoring_runtime_e as runtime
from devpilot_core.application.auth_service import AuthApplicationService
from devpilot_core.interfaces.api.app import create_app
from devpilot_core.workspace.runtime_project_context import bind_persisted_project_runtime
from devpilot_core.modeling import authoring_e
from devpilot_core.policy.authoring_budget import sha
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _platform,_intake,PASSWORD
from test_ie_int04_i01_e import openai,claude
ORIGIN='http://127.0.0.1:5173';ROUTE='/api/v1/guided-sdlc/pre-code/stages/product-vision/draft'

@pytest.fixture
def workspace_runtime(tmp_path,monkeypatch):
    b0path=os.environ.get('DEVPILOT_I41_B0_TEST_PATH')
    if b0path:b0=Path(b0path).read_bytes()
    else:
        b0='Empresa de ventas a domicilio.\\n\\nNecesita registrar productos y ventas.\\n\\nLa IA propone recomendaciones.\\n\\nEl propietario autoriza las decisiones sensibles.'.encode();monkeypatch.setattr(runtime,'B0_SHA',sha(b0))
    root=_platform(tmp_path).rename(tmp_path/'s');parent=tmp_path/'w';parent.mkdir();target=parent/'arbitrary-pv-project'
    # Explicit token authority for this disposable operational fixture. The
    # industrial private policy is never raised or written by the test suite.
    token_policy=root/'.devpilot/modeling/token_budget_policy.json';token_data=json.loads(token_policy.read_bytes())
    for limits in token_data['scopes'].values():limits.update(max_tokens=1000000,max_cost_usd=100)
    token_policy.write_text(json.dumps(token_data),encoding='utf-8')
    monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(parent))
    for name in (runtime.FLAG,'DEVPILOT_IE_AUTHORING_D_ACT_SHA256','DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH'):monkeypatch.delenv(name,raising=False)
    auth=AuthApplicationService(root);app=create_app(root,api_token='fixture-only-token',auth_service=auth);client=TestClient(app)
    r=client.post('/api/v1/auth/bootstrap/owner',json={'username':'fixture.owner','display_name':'Fixture Owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==201,r.text
    h={'origin':ORIGIN,'X-DevPilot-CSRF':str(client.cookies.get('devpilot_csrf') or '')}
    payload=_intake(target);payload.update(project_id=target.name,project_name='Biblioteca de barrio',business_need='Registrar préstamos y existencias.')
    # Replay the pre-rollout bootstrap contract in this disposable fixture.
    # New v2 intakes now pin the successor catalog; this test covers native I01.
    from unittest.mock import patch
    from devpilot_core.application.pre_code_catalog import PreCodeCatalog
    original_pin=PreCodeCatalog.pin
    with patch.object(PreCodeCatalog,'pin',lambda self,version: None if version=='2.0.0' else original_pin(self,version)):
        r=client.post('/api/v1/project-entry/dry-run',json={'intake':payload},headers=h);assert r.status_code==200,r.text
        dry=r.json()['data']['dry_run'];exact={'intake':payload,'expected_plan_hash':dry['plan_hash'],'expected_preimage_hash':dry['preimage_hash']}
        r=client.post('/api/v1/project-entry/execution-approval-request',json={**exact,'reason':'I41 isolated B inputs','ttl_minutes':30},headers=h);assert r.status_code==200,r.text
        aid=r.json()['data']['approval']['approval_id'];r=client.post(f'/api/v1/approvals/{aid}/approve',json={'reason':'Approve exact B bootstrap'},headers=h);assert r.status_code==200,r.text
        r=client.post('/api/v1/project-entry/execute',json={**exact,'approval_id':aid,'dependency_mode':'defer-network'},headers=h);assert r.status_code==200,r.text
    receipt=json.loads((target/'.devpilot/bootstrap-execution.json').read_bytes())
    assert 'pre_code_catalog_selection' not in receipt
    assert bind_persisted_project_runtime(root).applied
    # Explicit authority fixture for operational SINGLE tests. This is local to
    # the disposable backend and is not a contractual decision for the product.
    from devpilot_core.policy.authoring_budget import canonical
    import time
    proof=root/'docs/validation/fixture_single_scope.json';proof.write_bytes(canonical({'status':'ACCEPTED_LIMITED_SCOPE','workspace_id':target.name,'dual_deferred_explicitly':True,'calibration_accepted':False,'expires_at':int(time.time())+3600,'fixture_only':True}))
    policy_path=root/runtime.POLICY;data=json.loads(policy_path.read_bytes());data['authoring_e_staging'].setdefault('q2_scope_decisions',{})[target.name]={'single_scope_adjudication_ref':'docs/validation/fixture_single_scope.json','single_scope_adjudication_sha256':sha(proof.read_bytes())};policy_path.write_bytes(canonical(data))
    monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    app=create_app(root,api_token='fixture-only-token',auth_service=auth);client=TestClient(app)
    r=client.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==200,r.text
    h={'origin':ORIGIN,'X-DevPilot-CSRF':str(client.cookies.get('devpilot_csrf') or '')}
    return root,target,client,h

@pytest.mark.parametrize('strategy',['A0','B0-H'])
def test_native_workspace_e(workspace_runtime,monkeypatch,strategy):
    root,target,c,h=workspace_runtime;calls=[]
    profile=json.loads((root/runtime.PROFILE).read_bytes());row=next(x for x in profile['authoring_bindings']['bindings'] if x['semantic_type']=='product-vision')
    raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(row['required_headings']))
    def spy(provider,body,key):
        calls.append(provider);data=json.loads(body)
        if provider=='openai':return openai(raw)
        packet=json.loads(data['messages'][0]['content']);res={k:packet[k] for k in ('alias','commitment','rubric_version')};res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta documentada número 0.',reason='Fixture únicamente',finding='') for s in packet['rubric_slots']]);return claude(json.dumps(res,ensure_ascii=False))
    monkeypatch.setattr(authoring_e,'_https_post',spy)
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h);assert p.status_code==200,p.text
    projection=p.json()['data']['pre_code']
    assert projection['catalog_kind']=='LEGACY' and projection['current_stage_id']=='product-vision' and len(projection['stages'])==7
    d=projection['authoring_e'];assert d['status']=='CONFIGURE_E',d
    policy={'strategy':strategy,'mode':'SINGLE_PILOT_UNCALIBRATED','author':'gpt-6.1-sol','evaluator':'claude-sonnet-5-5','refinement':False,'cap_micro_usd':3000000,'sources':{'business-need':'Registrar préstamos y existencias.','project-context':'Biblioteca de barrio.','owner-constraints':'No automatizar decisiones sensibles.'},'egress_confirmed':True}
    if strategy=='B0-H':
        policy['evidence_links']=[{'obligation':o,'source_id':'business-need','quote':'Registrar préstamos y existencias.'} for o in row['obligations']]
    config={'mode':'IE_E','e_action':'configure','e_policy':policy}
    assert c.post(ROUTE,json=config,headers={'origin':ORIGIN}).status_code==403
    assert c.post(ROUTE,json={**config,'e_policy':{**policy,'mode':'DUAL'}},headers=h).status_code==409
    assert calls==[]
    r=c.post(ROUTE,json=config,headers=h);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_e'];assert d['status']=='READY_E',d;assert calls==[]
    assert c.post(ROUTE,json=config,headers=h).status_code==409
    first=d['binding_sha256'];new_policy={**policy,'sources':{},'cap_micro_usd':4000000};r=c.post(ROUTE,json={'mode':'IE_E','e_action':'reconfigure','e_binding':first,'e_policy':new_policy},headers=h);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_e'];assert d['status']=='READY_E' and d['cap_micro_usd']==4000000 and d['binding_sha256']!=first and calls==[]
    binding=d['binding_sha256'];gen={'mode':'IE_E','e_binding':binding}
    assert c.post(ROUTE,json={**gen,'e_binding':'f'*64},headers=h).status_code==409
    r=c.post(ROUTE,json=gen,headers=h);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_e'];assert d['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',d;assert calls==['openai','anthropic']
    assert c.post(ROUTE,json=gen,headers=h).status_code==200 and calls==['openai','anthropic']
    r=c.post(ROUTE,json={**gen,'e_action':'review','e_expected_sha256':sha(raw.encode())},headers=h);assert r.status_code==200,r.text
    assert r.json()['data']['authoring_e']['owner_review']['status']=='REVIEW_OBSERVED_NOT_APPROVED' and calls==['openai','anthropic']
    assert c.post(ROUTE,json={**gen,'e_action':'transfer','e_expected_sha256':'0'*64},headers=h).status_code==409
    r=c.post(ROUTE,json={**gen,'e_action':'transfer','e_expected_sha256':sha(raw.encode())},headers=h);assert r.status_code==200,r.text
    status=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']
    stage=next(x for x in status['stages'] if x['stage_id']=='product-vision');assert stage['status']=='DRAFT' and stage['content_sha256']==stage['derivation']['draft_sha256'] and stage['draft_content'].encode()[stage['derivation']['metadata_prefix_bytes']:]==raw.encode() and stage['derivation']['candidate_sha256']==sha(raw.encode()),stage
    assert stage['derivation']['quality_scope']=='E_OPERATIONAL_PILOT_WITH_FINDINGS' and calls==['openai','anthropic']
    assert c.post(ROUTE,json={**gen,'e_action':'transfer','e_expected_sha256':sha(raw.encode())},headers=h).status_code==200
    review=c.post(ROUTE.rsplit('/',1)[0]+'/review',headers=h);assert review.status_code==200,review.text
    assert review.json()['data']['review']['status']=='APPROVAL_REQUIRED',review.text
    r=c.post(ROUTE.rsplit('/',1)[0]+'/approval-request',json={'reason':'Approve fixture only'},headers=h);assert r.status_code==200,r.text
    aid=r.json()['data']['pre_code']['approval_id'];r=c.post(f'/api/v1/approvals/{aid}/approve',json={'reason':'Approve fixture only'},headers=h);assert r.status_code==200,r.text
    r=c.post(ROUTE.rsplit('/',1)[0]+'/apply',headers=h);assert r.status_code==200,r.text
    binding_review=r.json()['data']['pre_code'];r=c.post(ROUTE.rsplit('/',1)[0]+'/freeze',json={'review_id':binding_review['review_id'],'execution_id':binding_review['execution_id']},headers=h);assert r.status_code==200,r.text
    assert (target/'docs/00_product/product_vision.md').read_bytes()==stage['draft_content'].encode() and calls==['openai','anthropic']
