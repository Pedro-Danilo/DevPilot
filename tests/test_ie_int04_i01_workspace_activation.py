import json,os
from fastapi.testclient import TestClient
from devpilot_core.application.ui_workspace_context import UiWorkspaceContextResolver
from devpilot_core.workspace.runtime_project_context import activate_project_runtime_context
from devpilot_core.application.auth_service import AuthApplicationService
from devpilot_core.interfaces.api.app import create_app
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _platform,PASSWORD

ORIGIN='http://127.0.0.1:5173'
def project(path,pid):
    (path/'.devpilot').mkdir(parents=True)
    (path/'.devpilot/project.yaml').write_text('project_id: '+pid+'\nproject_name: '+pid+'\n',encoding='utf-8')
    (path/'.devpilot/workspace-registration.json').write_text(json.dumps({'workspace_id':pid,'project_id':pid,'root_path':str(path.resolve())}))

def test_two_sessions_epoch_scope_and_no_restart(tmp_path,monkeypatch):
    platform=_platform(tmp_path);a=tmp_path/'a';b=tmp_path/'b';project(a,'fixture-a');project(b,'fixture-b')
    monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(tmp_path))
    for k in ('DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH'):monkeypatch.delenv(k,raising=False)
    activate_project_runtime_context(platform,b,allowed_roots=(tmp_path,))
    activate_project_runtime_context(platform,a,allowed_roots=(tmp_path,))
    auth=AuthApplicationService(platform);auth.bootstrap_owner(username='fixture.owner',display_name='Fixture',password=PASSWORD)
    # Fixture authority uses the existing audited auth service, never SQL edits.
    auth.reconcile_active_workspace_scope('fixture-b')
    app=create_app(platform,api_token='fixture-only-token',auth_service=auth)
    clients=[TestClient(app),TestClient(app)]
    def login(c):
        r=c.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==200,r.text
        return {'origin':ORIGIN,'X-DevPilot-CSRF':c.cookies['devpilot_csrf']}
    h=login(clients[0]);h2=login(clients[1]);pid=os.getpid()
    view=clients[0].get('/api/v1/project-entry/workspaces').json()['data'];assert len(view['workspaces'])==2
    url='/api/v1/project-entry/workspaces/activate'
    body={'workspace_id':'fixture-b','expected_epoch':view['epoch']}
    assert clients[0].post(url,json=body,headers={'origin':ORIGIN}).status_code==403
    assert clients[0].post(url,json={**body,'expected_epoch':0},headers=h).status_code==409
    assert clients[0].post(url,json={**body,'workspace_id':'foreign'},headers=h).status_code==403
    assert clients[0].post(url,json=body,headers=h).status_code==200
    assert clients[1].get('/api/v1/project-entry/workspaces',headers=h2).status_code==401
    assert clients[0].get('/api/v1/guided-sdlc/pre-code',headers=h).status_code==200
    h=login(clients[0]);view=clients[0].get('/api/v1/project-entry/workspaces').json()['data'];assert view['active_workspace_id']=='fixture-b'
    assert UiWorkspaceContextResolver(platform).resolve().active_workspace_root==b.resolve()
    assert clients[0].post(url,json={'workspace_id':'fixture-a','expected_epoch':view['epoch']},headers=h).status_code==200
    assert os.getpid()==pid and UiWorkspaceContextResolver(platform).resolve().active_workspace_root==a.resolve()
    assert UiWorkspaceContextResolver(platform).resolve().active_workspace_id=='fixture-a' # fresh resolver simulates restart

def test_activation_failure_preserves_prior_and_environment(tmp_path,monkeypatch):
    platform=tmp_path/'platform';platform.mkdir();a=tmp_path/'a';project(a,'fixture-a')
    before=dict(os.environ)
    activate_project_runtime_context(platform,a,allowed_roots=(tmp_path,))
    path=platform/'outputs/runtime/active_workspace_registry.json';raw=path.read_bytes()
    bad=tmp_path/'bad';project(bad,'../escape')
    import pytest
    with pytest.raises(RuntimeError):activate_project_runtime_context(platform,bad,allowed_roots=(tmp_path,))
    assert path.read_bytes()==raw and dict(os.environ)==before
