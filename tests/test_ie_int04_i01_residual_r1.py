import json,os,subprocess,sys
from pathlib import Path
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from test_ie_int04_i01_focal_operations import policy,operation
from devpilot_core.policy.authoring_budget import sha,canonical
from devpilot_core.workspace.runtime_project_context import activate_project_runtime_context

def test_stable_acts_navigation_noop_legacy_reconfirm_and_consent(workspace_runtime):
    root,target,c,h=workspace_runtime
    r=c.post(ROUTE,json={'mode':'IE_E','e_action':'configure','e_policy':policy()},headers=h);assert r.status_code==200,r.text
    old=r.json()['data']['authoring_e']['binding_sha256'];act=root/'outputs/authoring_e'/target.name/'act.json';before=act.read_bytes()
    registry=root/'outputs/runtime/active_workspace_registry.json';raw=registry.read_bytes();epoch=json.loads(raw)['epoch']
    r=c.post('/api/v1/project-entry/workspaces/activate',json={'workspace_id':target.name,'expected_epoch':epoch},headers=h)
    assert r.status_code==200 and r.json()['data']['status']=='NOOP',r.text
    assert registry.read_bytes()==raw and act.read_bytes()==before
    # Navigation churn affecting only other rows/epoch is not authority drift.
    d=json.loads(raw);d['epoch']+=10;d['updated_at']='fixture navigation';d['workspaces'].append({'workspace_id':'unrelated','project_id':'unrelated'})
    registry.write_bytes(canonical(d))
    r=c.get('/api/v1/guided-sdlc/pre-code',headers=h);p=r.json()['data']['pre_code']['authoring_e'];assert p['status']=='READY_E',p
    assert p['binding_sha256']==old and act.read_bytes()==before
    # An actual material target entry mutation fails closed with a visible policy.
    d['workspaces'][0]['external_api_allowed']=True;registry.write_bytes(canonical(d))
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']
    assert p['status']=='AUTHORITY_DRIFT' and p['allowed_actions']==['reconfigure'] and not p['consent']['effective'],p
    registry.write_bytes(raw)
    # Legacy acts are not silently rewritten, TTL renewed, or billed again.
    legacy=json.loads(before);legacy['schema']='IE-E-WORKSPACE/1';legacy.pop('workspace_binding');act.write_bytes(canonical(legacy));legacy_raw=act.read_bytes()
    d=json.loads(raw);d['updated_at']='another navigation';registry.write_bytes(canonical(d))
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']
    assert p['status']=='RECONFIRM_REQUIRED' and act.read_bytes()==legacy_raw and not p['consent']['effective'],p
    new=policy();new['sources']={}
    r=c.post(ROUTE,json={'mode':'IE_E','e_action':'reconfigure','e_binding':sha(legacy_raw),'e_policy':{**new,'egress_confirmed':False}},headers=h);assert r.status_code==409
    r=c.post(ROUTE,json={'mode':'IE_E','e_action':'reconfigure','e_binding':sha(legacy_raw),'e_policy':new},headers=h);assert r.status_code==200,r.text
    a=json.loads(act.read_bytes());assert a['prior_binding']==sha(legacy_raw) and a['migration']['automatic'] is False
    assert act.with_name('act-'+sha(legacy_raw)+'.json').read_bytes()==legacy_raw
    binding=sha(act.read_bytes());r=operation(c,h,'revoke_consent',{'reason':'Revocación de prueba persistente y aislada.'},binding);assert r.status_code==200,r.text
    d=json.loads(registry.read_bytes());d['updated_at']='navigation after revocation';registry.write_bytes(canonical(d))
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e'];assert p['status']=='CONSENT_REVOKED' and p['consent']['revoked'] and not p['consent']['effective'],p
    assert c.post(ROUTE,json={'mode':'IE_E','e_binding':binding},headers=h).status_code==409

def test_kernel_fence_is_shared_across_processes_and_released(tmp_path):
    from devpilot_core.workspace.runtime_fence import runtime_fence
    code='from devpilot_core.workspace.runtime_fence import runtime_fence;from pathlib import Path;\nwith runtime_fence(Path(__import__("sys").argv[1]),exclusive=True):print("ACQUIRED")'
    with runtime_fence(tmp_path):
        p=subprocess.run([sys.executable,'-c',code,str(tmp_path)],capture_output=True,text=True)
        assert p.returncode!=0 and 'WORKSPACE_BUSY_CROSS_PROCESS' in p.stderr
    p=subprocess.run([sys.executable,'-c',code,str(tmp_path)],capture_output=True,text=True)
    assert p.returncode==0 and 'ACQUIRED' in p.stdout,p.stderr
