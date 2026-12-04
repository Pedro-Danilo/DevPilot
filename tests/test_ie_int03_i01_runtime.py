"""API integration with actual bootstrap, approval, auth and PRODUCT mock.
TestClient is NOT browser or Windows acceptance.
"""
import json,time,subprocess
import pytest
from fastapi.testclient import TestClient
from devpilot_core.application.authoring_runtime_d import FLAG,WORKSPACE,PINS,BUSINESS_NEED,_prepare
from devpilot_core.validation.authoring_identity import sha
from devpilot_core.modeling.catalog import ModelCapabilityCatalog
from devpilot_core.interfaces.api.app import create_app
from devpilot_core.application.auth_service import AuthApplicationService
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _platform,_intake,_activate,PASSWORD
from devpilot_core.workspace.runtime_project_context import bind_persisted_project_runtime

ORIGIN='http://127.0.0.1:5173'
ROUTE='/api/v1/guided-sdlc/pre-code/stages/product-vision/draft'

def make_act(root):
    a={'contract':'IE-INT03-I01-D-RUNTIME/1','root':str(root),'workspace_id':WORKSPACE,'actor_id':'local-owner','expires_at':int(time.time())+3600,'authority_pins':{p:sha((root/p).read_bytes()) for p in PINS},'profile_sha256':sha((root/'docs/validation/artifact_profiles.json').read_bytes()),'catalog_sha256':sha(ModelCapabilityCatalog(root).source_path.read_bytes()),'business_need_sha256':sha(BUSINESS_NEED.encode()),'route':'D/mock','max_calls':1,'max_input_tokens':6000,'max_output_tokens':2000,'mock_context_window':16384,'source_write':False,'external_http':False}
    raw=json.dumps(a,sort_keys=True).encode();(root.parent/'c').mkdir(exist_ok=True);(root.parent/'c/I01_RUNTIME_ACT.json').write_bytes(raw);return sha(raw)

@pytest.fixture
def runtime(tmp_path,monkeypatch):
    root=_platform(tmp_path).rename(tmp_path/'s');parent=tmp_path/'w';parent.mkdir();target=parent/WORKSPACE
    monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(parent))
    monkeypatch.delenv(FLAG,raising=False)
    for name in ['DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH']:monkeypatch.delenv(name,raising=False)
    auth=AuthApplicationService(root);app=create_app(root,api_token='fixture-only-token',auth_service=auth);client=TestClient(app)
    r=client.post('/api/v1/auth/bootstrap/owner',json={'username':'fixture.owner','display_name':'Fixture Owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==201,r.text
    headers={'origin':ORIGIN,'X-DevPilot-CSRF':str(client.cookies.get('devpilot_csrf') or '')}
    payload=_intake(target);payload.update(project_id=WORKSPACE,project_name='Biblioteca vecinal D',business_need=BUSINESS_NEED)
    r=client.post('/api/v1/project-entry/dry-run',json={'intake':payload},headers=headers);assert r.status_code==200,r.text
    dry=r.json()['data']['dry_run'];exact={'intake':payload,'expected_plan_hash':dry['plan_hash'],'expected_preimage_hash':dry['preimage_hash']}
    r=client.post('/api/v1/project-entry/execution-approval-request',json={**exact,'reason':'D fixture exact bootstrap','ttl_minutes':30},headers=headers);assert r.status_code==200,r.text
    aid=r.json()['data']['approval']['approval_id'];r=client.post(f'/api/v1/approvals/{aid}/approve',json={'reason':'Approve synthetic bootstrap'},headers=headers);assert r.status_code==200,r.text
    r=client.post('/api/v1/project-entry/execute',json={**exact,'approval_id':aid,'dependency_mode':'defer-network'},headers=headers);assert r.status_code==200,r.text
    assert target.is_dir()
    assert bind_persisted_project_runtime(root).applied
    act=make_act(root);monkeypatch.setenv(FLAG,act)
    app=create_app(root,api_token='fixture-only-token',auth_service=auth);client=TestClient(app)
    r=client.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==200,r.text
    headers={'origin':ORIGIN,'X-DevPilot-CSRF':str(client.cookies.get('devpilot_csrf') or '')}
    return root,target,client,headers,app.state.application_service

def test_runtime_http_common_mock_and_reload(runtime):
    root,target,client,h,svc=runtime
    before=subprocess.check_output(['git','-C',str(target),'status','--porcelain=v1','-z']);assert before==b''
    p=client.get('/api/v1/guided-sdlc/pre-code',headers=h);assert p.status_code==200,p.text
    assert p.json()['data']['pre_code']['authoring_d']['status']=='READY',p.text
    r=client.post(ROUTE,json={'mode':'IE_D','content':''},headers=h);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_d'];assert d['status']=='RAW_CAPTURED' and '[mock-deterministic]' in d['raw'] and not d['professional_verified']
    j=d['job']['job_id'];assert len(svc.governed_jobs.store.list())==1
    r=client.post(ROUTE,json={'mode':'IE_D','content':''},headers=h);assert r.status_code==200 and r.json()['data']['authoring_d']==d
    p=client.get('/api/v1/guided-sdlc/pre-code',headers=h);assert p.json()['data']['pre_code']['authoring_d']==d
    assert not (target/'docs/00_product/product_vision.md').exists() and subprocess.check_output(['git','-C',str(target),'status','--porcelain=v1','-z'])==before
    assert svc.governed_jobs.store.load(j)['coordination']['checkpoint']['raw_sha256']==sha(d['raw'].encode())

def test_runtime_denies_legacy_csrf_tamper_and_flag(runtime,monkeypatch):
    root,target,client,h,svc=runtime
    assert client.post(ROUTE,json={'mode':'IE_D','content':''},headers={'origin':ORIGIN}).status_code==403
    assert client.post(ROUTE,json={'mode':'DEVPL_MOCK','content':''},headers=h).status_code==403
    assert client.post(ROUTE,json={'mode':'IE_D','content':'foreign'},headers=h).status_code==403
    assert client.post(ROUTE.replace('product-vision','architecture'),json={'mode':'IE_D','content':''},headers=h).status_code==403
    assert not svc.governed_jobs.store.list()
    (target/'README.md').write_text('tampered',encoding='utf-8')
    assert client.post(ROUTE,json={'mode':'IE_D','content':''},headers=h).status_code==403
    monkeypatch.delenv(FLAG)
    assert client.post(ROUTE,json={'mode':'IE_D','content':''},headers=h).status_code==403
    assert not svc.governed_jobs.store.list()
