"""v6 occupied candidate transitions only; no historical corpus or provider HTTP."""
import os,json,sys,subprocess,time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from devpilot_core.application import authoring_workspace_e as w
from devpilot_core.modeling import authoring_e
from devpilot_core.interfaces.api.app import create_app
from devpilot_core.application.auth_service import AuthApplicationService
from test_ie_int04_i01_workspace_e import ROUTE

@pytest.fixture
def occupied(request,monkeypatch):
    meta=os.environ.get('I41_V6_FIXTURE')
    if not meta:
        root,target,c,h=request.getfixturevalue('workspace_runtime')
        from test_ie_int04_i01_focal_operations import policy
        assert c.post(ROUTE,json={'mode':'DEVPL_MOCK','content':''},headers=h).status_code==200
        assert c.post(ROUTE,json={'mode':'IE_E','e_action':'configure','e_policy':policy()},headers=h).status_code==200
    else:
        data=json.loads(Path(meta).read_bytes());root=Path(data['root']);target=root.parent/'w'/data['project_a']
        monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(target.parent));monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
        c=TestClient(create_app(root,api_token='fixture-only-token',auth_service=AuthApplicationService(root)))
        assert c.post('/api/v1/auth/login',headers={'origin':'http://127.0.0.1:5173'},json={'username':'fixture.owner','password':'C01OwnerPassword!2026'}).status_code==200
        h={'origin':'http://127.0.0.1:5173','X-DevPilot-CSRF':c.cookies['devpilot_csrf']}
    calls=[]
    def forbid(*args):calls.append(True);raise AssertionError('Provider dispatch forbidden')
    monkeypatch.setattr(authoring_e,'_https_post',forbid)
    service=c.app.state.application_service.pre_code_wizard;state=service._state_path(target.name);before=state.read_bytes()
    if json.loads(before)['stages']['product-vision']['status']!='DRAFT':
        d=json.loads(before);arch=d['abandoned_candidates'][0];d['stages']['product-vision']=arch['candidate'];d['semantic_model']=arch['semantic_snapshot'];d.pop('abandoned_candidates');state.write_text(json.dumps(d),encoding='utf-8')
    try:yield root,target,c,h,service,state,calls
    finally:state.write_bytes(before);assert calls==[]

def expected(c,h):
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code'];row=p['stages'][0]
    epoch=c.get('/api/v1/project-entry/workspaces',headers=h).json()['data']['epoch']
    return {'workspace_id':p['workspace_id'],'stage_id':'product-vision','content_sha256':row['content_sha256'],'revision':row['candidate_revision'],'epoch':epoch,'confirmed':True,'reason':'Explicit fixture candidate abandonment, no source write.'}

def abandon(c,h,e):return c.post(ROUTE,json={'mode':'MANUAL','draft_action':'abandon','expected_candidate':e},headers=h)

def test_occupied_guards_and_findings_history(occupied):
    root,target,c,h,service,state,calls=occupied;e=expected(c,h);before=state.read_bytes();raw=json.loads(before);original=raw['stages']['product-vision']
    assert original['status']=='DRAFT' and original['mode']=='DEVPL_MOCK'
    binding=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']['binding_sha256']
    assert c.post(ROUTE,json={'mode':'IE_E','e_binding':binding},headers=h).status_code==409
    assert c.post(ROUTE,json={'mode':'MANUAL','content':'Do not silently replace Mock.'},headers=h).status_code==409
    for field,value in [('workspace_id','foreign'),('epoch',e['epoch']+1),('content_sha256','f'*64),('revision','f'*64),('confirmed',False)]:
        assert abandon(c,h,{**e,field:value}).status_code==409
    assert abandon(c,{'origin':h['origin']},e).status_code==403
    for status in ['APPROVAL_REQUIRED','APPLIED','FROZEN']:
        d=json.loads(before);d['stages']['product-vision']['status']=status;state.write_text(json.dumps(d),encoding='utf-8');current=expected(c,h);assert abandon(c,h,current).status_code==409
    state.write_bytes(before)
    d=json.loads(before);d['stages']['product-vision']['approval_id']='fixture-pending-or-approved';state.write_text(json.dumps(d),encoding='utf-8');assert abandon(c,h,expected(c,h)).status_code==409
    state.write_bytes(before)
    # A review from the abandoned generation must never review a future candidate.
    bad={**e,'revision':'f'*64}
    assert c.post(ROUTE.rsplit('/draft',1)[0]+'/review',json={'expected_candidate':bad},headers=h).status_code==409
    assert state.read_bytes()==before
    # FINDINGS is eligible only while unapplied and without any pending plan.
    d=json.loads(before);d['stages']['product-vision']['status']='FINDINGS';state.write_text(json.dumps(d),encoding='utf-8');e=expected(c,h);r=abandon(c,h,e);assert r.status_code==200,r.text
    after=state.read_bytes();assert abandon(c,h,e).status_code==200 and state.read_bytes()==after
    saved=json.loads(after);arch=saved['abandoned_candidates'][-1];assert arch['candidate']['content'].encode()==original['content'].encode();assert saved['stages']['product-vision']['status']=='MISSING';assert saved['semantic_model']==raw['semantic_model']
    assert calls==[]

def test_process_fence_denies_transition_race(occupied,tmp_path):
    root,target,c,h,service,state,calls=occupied;e=expected(c,h);before=state.read_bytes();ready=tmp_path/'ready';stop=tmp_path/'stop'
    key='authoring-'+w.sha(target.name.encode())[:24]
    code='from pathlib import Path;from devpilot_core.workspace.runtime_fence import runtime_fence;import time,sys\nr=Path(sys.argv[2]);s=Path(sys.argv[3])\nwith runtime_fence(Path(sys.argv[1]),exclusive=True,name=sys.argv[4]):\n r.write_text("locked")\n while not s.exists():time.sleep(.05)'
    process=subprocess.Popen([sys.executable,'-c',code,str(root),str(ready),str(stop),key],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+20
        while not ready.exists():assert time.monotonic()<deadline;time.sleep(.05)
        assert abandon(c,h,e).status_code==409
        assert c.post(ROUTE.rsplit('/draft',1)[0]+'/review',headers=h).status_code==409
        assert state.read_bytes()==before
    finally:stop.write_text('done');process.wait(timeout=10)

def test_uncertain_hold_and_expired_summary(occupied,tmp_path,monkeypatch):
    root,target,c,h,service,state,calls=occupied
    act,db,result=w.paths(root,target.name);original_act=act.read_bytes();a=json.loads(original_act)
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    fake_db=tmp_path/'unknown.sqlite';ledger=DurableAuthoringBudget(fake_db,workspace=target.name,cap=a['cap_micro_usd']);cycle=w.digest('v6-cycle');binding=w.digest('v6-binding');req=w.digest('v6-request')
    ledger.reserve(cycle,binding,{'AUTHOR':100,'EVALUATOR_PRIMARY':200});ledger.claim(cycle,'AUTHOR',req,100,binding=binding);before=ledger.view();e=expected(c,h)
    with monkeypatch.context() as patch:
        patch.setattr(w,'paths',lambda *_:(act,fake_db,result))
        denied=abandon(c,h,e);assert denied.status_code==409 and 'DRAFT_ABANDON_JOB_UNRESOLVED' in denied.text,denied.text
    assert ledger.view()['held_or_settled_micro_usd']==before['held_or_settled_micro_usd']==300
    # Expire the actual immutable act by advancing only its clock. Mutating its
    # bytes would correctly invalidate the sealed result binding instead.
    from types import SimpleNamespace
    with monkeypatch.context() as patch:
        patch.setattr(w,'time',SimpleNamespace(time=lambda:a['expires_at']+1))
        before_state=state.read_bytes();p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']
        assert p['status']=='EXPIRED' and p['author'] and p['evaluator'] and len(p['confirmed_sources'])==3,p
        assert not p['network_enabled'] and not p['consent']['effective'] and state.read_bytes()==before_state
    assert act.read_bytes()==original_act


def test_abandon_write_fault_recovers_atomically(occupied,monkeypatch):
    root,target,c,h,service,state,calls=occupied;e=expected(c,h);before=state.read_bytes();a=json.loads(w.paths(root,target.name)[0].read_bytes());actor=a['actor_id']
    args={'stage_id':'product-vision','expected':e,'actor':actor,'actor_role':'owner','session_principal':actor,'effective_roles':['owner'],'workspace_scopes':[target.name]}
    import devpilot_core.application.pre_code_wizard_service as module
    replace=module.os.replace
    def fail(source,dest):
        if Path(dest)==state:raise OSError('CONTROLLED_BEFORE_ATOMIC_REPLACE')
        return replace(source,dest)
    with monkeypatch.context() as patch:
        patch.setattr(module.os,'replace',fail)
        with pytest.raises(OSError):service.abandon_draft(**args)
    assert state.read_bytes()==before
    result=service.abandon_draft(**args);assert result.ok,result.to_dict()
    after=state.read_bytes();assert service.abandon_draft(**args).ok and state.read_bytes()==after
    assert len(json.loads(after)['abandoned_candidates'])==1
