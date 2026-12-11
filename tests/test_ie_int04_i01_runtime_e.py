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
def e_runtime(tmp_path,monkeypatch):
    b0path=os.environ.get('DEVPILOT_I41_B0_TEST_PATH')
    if b0path:b0=Path(b0path).read_bytes()
    else:
        b0='Empresa de ventas a domicilio.\\n\\nNecesita registrar productos y ventas.\\n\\nLa IA propone recomendaciones.\\n\\nEl propietario autoriza las decisiones sensibles.'.encode();monkeypatch.setattr(runtime,'B0_SHA',sha(b0))
    root=_platform(tmp_path).rename(tmp_path/'s');parent=tmp_path/'w';parent.mkdir();target=parent/runtime.WORKSPACE
    monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(parent))
    for name in (runtime.FLAG,'DEVPILOT_IE_AUTHORING_D_ACT_SHA256','DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH'):monkeypatch.delenv(name,raising=False)
    auth=AuthApplicationService(root);app=create_app(root,api_token='fixture-only-token',auth_service=auth);client=TestClient(app)
    r=client.post('/api/v1/auth/bootstrap/owner',json={'username':'fixture.owner','display_name':'Fixture Owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==201,r.text
    h={'origin':ORIGIN,'X-DevPilot-CSRF':str(client.cookies.get('devpilot_csrf') or '')}
    payload=_intake(target);payload.update(project_id=runtime.WORKSPACE,project_name='Dominio B E',business_need=runtime.bootstrap_text(b0))
    r=client.post('/api/v1/project-entry/dry-run',json={'intake':payload},headers=h);assert r.status_code==200,r.text
    dry=r.json()['data']['dry_run'];exact={'intake':payload,'expected_plan_hash':dry['plan_hash'],'expected_preimage_hash':dry['preimage_hash']}
    r=client.post('/api/v1/project-entry/execution-approval-request',json={**exact,'reason':'I41 isolated B inputs','ttl_minutes':30},headers=h);assert r.status_code==200,r.text
    aid=r.json()['data']['approval']['approval_id'];r=client.post(f'/api/v1/approvals/{aid}/approve',json={'reason':'Approve exact B bootstrap'},headers=h);assert r.status_code==200,r.text
    r=client.post('/api/v1/project-entry/execute',json={**exact,'approval_id':aid,'dependency_mode':'defer-network'},headers=h);assert r.status_code==200,r.text
    assert bind_persisted_project_runtime(root).applied
    act=runtime.stage_inputs(root,b0,cap_micro_usd=3000000,refinement=False);monkeypatch.setenv(runtime.FLAG,act)
    monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    app=create_app(root,api_token='fixture-only-token',auth_service=auth);client=TestClient(app)
    r=client.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==200,r.text
    h={'origin':ORIGIN,'X-DevPilot-CSRF':str(client.cookies.get('devpilot_csrf') or '')}
    return root,target,client,h,act

def test_real_product_runtime_e_spy(e_runtime,monkeypatch):
    root,target,c,h,act=e_runtime;calls=[]
    profile=json.loads((root/runtime.PROFILE).read_bytes());row=next(x for x in profile['authoring_bindings']['bindings'] if x['semantic_type']=='product-vision')
    raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(row['required_headings']))
    def spy(provider,body,key):
        calls.append(provider);data=json.loads(body)
        if provider=='openai':return openai(raw)
        packet=json.loads(data['messages'][0]['content']);res={k:packet[k] for k in ('alias','commitment','rubric_version')};res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta documentada número 0.',reason='Fixture únicamente',finding='') for s in packet['rubric_slots']]);return claude(json.dumps(res,ensure_ascii=False))
    monkeypatch.setattr(authoring_e,'_https_post',spy)
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h);assert p.status_code==200,p.text
    d=p.json()['data']['pre_code']['authoring_e'];assert d['status']=='READY_E',json.dumps(d)
    assert c.post(ROUTE,json={'mode':'IE_E','e_binding':act},headers={'origin':ORIGIN}).status_code==403
    assert c.post(ROUTE,json={'mode':'IE_E','e_binding':'f'*64},headers=h).status_code==409
    assert c.post(ROUTE,json={'mode':'IE_E','content':'foreign','e_binding':act},headers=h).status_code==403
    assert calls==[]
    r=c.post(ROUTE,json={'mode':'IE_E','e_binding':act},headers=h);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_e'];assert d['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',d;assert calls==['openai','anthropic'];assert d['result']['author_receipt']['route']['model_id']=='gpt-6.1-sol';assert d['result']['q2_receipt']['route']['model_id']=='claude-sonnet-5-5';assert not d['professional_verified']
    assert d['result']['fidelity']['raw_sha256']==sha(raw.encode())
    r=c.post(ROUTE,json={'mode':'IE_E','e_binding':act},headers=h);assert r.status_code==200 and calls==['openai','anthropic']
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h);assert p.json()['data']['pre_code']['authoring_e']['result']==d['result']
    assert c.post(ROUTE,json={'mode':'IE_E','e_binding':act,'e_action':'review','e_expected_sha256':'f'*64},headers=h).status_code==409
    review=c.post(ROUTE,json={'mode':'IE_E','e_binding':act,'e_action':'review','e_expected_sha256':sha(raw.encode())},headers=h);assert review.status_code==200,review.text
    assert review.json()['data']['authoring_e']['owner_review']['status']=='REVIEW_OBSERVED_NOT_APPROVED' and calls==['openai','anthropic']
    assert not (target/'docs/00_product/product_vision.md').exists()
    (target/'docs/00_intake/business-need.txt').write_text('tampered',encoding='utf-8')
    assert c.post(ROUTE,json={'mode':'IE_E','e_binding':act},headers=h).status_code==409
    assert calls==['openai','anthropic']
