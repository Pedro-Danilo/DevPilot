"""I03 scoped recovery on disposable D fixtures; no browser credit."""
import os, subprocess, sys, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_ie_int03_i01_runtime import runtime, ROUTE, ORIGIN, PASSWORD, create_app, AuthApplicationService
from test_ie_int03_i02_lifecycle import enable
from devpilot_core.application import authoring_lifecycle_d as lc
from devpilot_core.policy.authoring_budget import sha
from test_ie_int03_i01_coordinator import fw, plan, claim, W, ROOT, GovernedJobFramework, GovernedJobStore, GovernedJobConflict

def fresh(root):
    app=create_app(root,api_token='fixture-only-token',auth_service=AuthApplicationService(root));c=TestClient(app)
    r=c.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==200,r.text
    return c,{'origin':ORIGIN,'X-DevPilot-CSRF':str(c.cookies.get('devpilot_csrf') or '')},app.state.application_service

def view(c,h):
    r=c.get('/api/v1/guided-sdlc/pre-code',headers=h);assert r.status_code==200,r.text
    return r.json()['data']['pre_code']['authoring_d']

def action(c,h,name,ok=True):
    d=view(c,h);b=d['lifecycle_d'];j=d['job']
    r=c.post(ROUTE,json={'mode':'IE_D','content':'','d_action':name,'d_job_id':j['job_id'],'d_expected_revision':j['revision'],'d_expected_sha256':lc.fixture_sha(),'d_plan_hash':b.get('plan_hash'),'d_approval_id':b.get('approval_id'),'d_execution_id':b.get('execution_id')},headers=h)
    assert (r.status_code==200)==ok,(name,r.status_code,r.text)
    return r.json()['data']['authoring_d']['lifecycle_d'] if ok else None

def test_recreate_app_at_every_boundary(runtime,monkeypatch):
    root,target,c,h,svc=runtime;enable(root,monkeypatch)
    r=c.post(ROUTE,json={'mode':'IE_D','content':''},headers=h);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_d'];j=d['job']['job_id'];original=svc.governed_jobs.store.load(j)
    c,h,_=fresh(root);assert view(c,h)['job']['job_id']==j
    review=action(c,h,'review_fixture');c,h,_=fresh(root);assert view(c,h)['lifecycle_d']==review
    req=action(c,h,'request_approval');c,h,_=fresh(root);assert view(c,h)['lifecycle_d']==req
    app=action(c,h,'approve_plan');c,h,_=fresh(root);assert view(c,h)['lifecycle_d']==app
    a=action(c,h,'apply_plan');p=target/lc.DEST;stamp=p.stat().st_mtime_ns
    c,h,_=fresh(root);assert view(c,h)['lifecycle_d']==a;assert action(c,h,'apply_plan')['execution_id']==a['execution_id'];assert p.stat().st_mtime_ns==stamp
    frozen=action(c,h,'freeze_plan');c,h,_=fresh(root);assert view(c,h)['lifecycle_d']==frozen
    succ=action(c,h,'plan_successor');c,h,new=fresh(root);assert view(c,h)['lifecycle_d']==succ
    assert new.governed_jobs.store.load(j)==original and sha(p.read_bytes())==lc.fixture_sha() and p.stat().st_mtime_ns==stamp
    p.write_bytes(p.read_bytes()+b'\nDRIFT\n');state=view(c,h)['lifecycle_d'];assert state['status']=='BLOCK_EFFECT_DRIFT' and not state['allowed_actions'],state
    action(c,h,'freeze_plan',False)

@pytest.mark.parametrize('point',['before_send','after_intent','after_raw'])
def test_abrupt_worker_exit(fw,tmp_path,monkeypatch,point):
    marker=tmp_path/'child-ready';j=plan(fw)
    script='''import sys,os,time\nfrom pathlib import Path\nroot,store,marker,jid,point,guard=sys.argv[1:]\nsys.path[:0]=[str(Path(root)/'src'),str(Path(root)/'tests'),guard]\nfrom network_guard import NetworkGuard\ng=NetworkGuard().install()\nfrom test_ie_int03_i01_coordinator import *\nf=GovernedJobFramework(Path(root),registry=GovernedJobCapabilityRegistry(Path(root)),store=GovernedJobStore(Path(store)))\nj=f.store.coordinated_public(f.store.load(jid));s,token=claim(f,j)\nif point!='before_send':s=intent(f,s,token)\nif point=='after_raw':s=f.checkpoint_authoring_d(jid,expected_revision=s['revision'],worker=W,fence=token,receipt=mock_receipt(),candidate_id='d-1')\nwith open(marker,'xb') as out:out.write(b'READY');out.flush();os.fsync(out.fileno())\nwhile True:time.sleep(1)\n'''
    guard=os.environ.get('IE_I03_TEST_GUARD_ROOT');assert guard and (Path(guard)/'network_guard.py').is_file()
    proc=subprocess.Popen([sys.executable,'-I','-B','-X','utf8','-c',script,str(ROOT),str(fw.store.root),str(marker),j['job_id'],point,guard],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        deadline=time.monotonic()+30
        while not marker.is_file() and proc.poll() is None and time.monotonic()<deadline:time.sleep(.05)
        assert marker.is_file(),proc.communicate(timeout=3) if proc.poll() is not None else 'child boundary timeout'
    finally:
        if proc.poll() is None:proc.kill()
        proc.communicate(timeout=10)
    assert proc.returncode!=0
    old=fw.store.load(j['job_id']);new=GovernedJobFramework(ROOT,registry=fw.registry,store=GovernedJobStore(fw.store.root));state=new.store.coordinated_public(old)
    if point=='after_raw':
        assert state['phase']=='RAW_CAPTURED' and plan(new)==state and new.store.load(j['job_id'])==old
        return
    monkeypatch.setattr('devpilot_core.application.governed_jobs.time.time',lambda:old['coordination']['lease_until']+1)
    result=new.recover_authoring_d(j['job_id'],expected_revision=state['revision']);assert result['phase']==('QUEUED' if point=='before_send' else 'RESULT_UNCERTAIN')
    with pytest.raises(GovernedJobConflict):new.heartbeat_authoring_d(j['job_id'],expected_revision=result['revision'],worker=W,fence=old['coordination']['fence'])
    if point=='before_send':claim(new,result)
    else:
        with pytest.raises(GovernedJobConflict):claim(new,result)

def test_abrupt_writer_exit_after_write(runtime,monkeypatch):
    root,target,c,h,svc=runtime;enable(root,monkeypatch)
    r=c.post(ROUTE,json={'mode':'IE_D','content':''},headers=h);assert r.status_code==200,r.text
    j=r.json()['data']['authoring_d']['job']['job_id']; original=svc.governed_jobs.store.load(j)
    action(c,h,'review_fixture');action(c,h,'request_approval');approved=action(c,h,'approve_plan');p=target/lc.DEST;assert not p.exists()
    guard=os.environ.get('IE_I03_TEST_GUARD_ROOT');assert guard and (Path(guard)/'network_guard.py').is_file()
    script='''import sys,os\nfrom pathlib import Path\nsource,root,guard=sys.argv[1:]\nsys.path[:0]=[str(Path(source)/'src'),str(Path(source)/'tests'),guard]\nfrom network_guard import NetworkGuard\ng=NetworkGuard().install()\nfrom test_ie_int03_i03_recovery import fresh,action\nfrom devpilot_core.application.workspace_edit_execution_service import WorkspaceEditExecutionApplicationService as Writer\norig=Writer._atomic_write\ndef fault(target,payload,*,mode):\n    orig(target,payload,mode=mode)\n    if target.name=='product_vision.md':os._exit(71)\nWriter._atomic_write=staticmethod(fault)\nc,h,_=fresh(Path(root));action(c,h,'apply_plan')\nraise RuntimeError('expected abrupt writer exit')\n'''
    result=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',script,str(ROOT),str(root),guard],capture_output=True,timeout=90)
    assert result.returncode==71,(result.returncode,result.stdout,result.stderr)
    assert sha(p.read_bytes())==lc.fixture_sha();stamp=p.stat().st_mtime_ns
    c,h,new=fresh(root);state=view(c,h)['lifecycle_d'];assert state['status']=='BLOCK_APPLY_RESULT_UNCERTAIN' and state['recovery']['observation']=='PROPOSED_BYTES_PRESENT' and not state['allowed_actions'],state
    action(c,h,'apply_plan',False);action(c,h,'freeze_plan',False);assert p.stat().st_mtime_ns==stamp and new.governed_jobs.store.load(j)==original
    eid=state['recovery']['execution_id'];assert not new.workspace_edit_execution.get_execution(execution_id=eid).ok
    assert state['plan_hash']==approved['plan_hash']


def test_review_plan_full_fingerprint_drift(runtime,monkeypatch):
    import json
    from datetime import datetime, timedelta, timezone
    root,target,c,h,svc=runtime;enable(root,monkeypatch)
    r=c.post(ROUTE,json={'mode':'IE_D','content':''},headers=h);assert r.status_code==200,r.text
    review=action(c,h,'review_fixture');path=svc.artifact_reviews._record_path(review['review_id']);original=path.read_bytes()
    d=json.loads(original);d['plan']['expires_at']=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat();path.write_text(json.dumps(d),encoding='utf8')
    c,h,_=fresh(root);state=view(c,h)['lifecycle_d'];assert state['status']=='BLOCK_REVIEW_PLAN_UNVERIFIED' and not state['allowed_actions'],state
    action(c,h,'request_approval',False);assert not (target/lc.DEST).exists()
    # Restoring the exact bytes in this disposable fixture does not renew the TTL.
    path.write_bytes(original);c,h,_=fresh(root);assert view(c,h)['lifecycle_d']==review


def test_cor01_historical_readonly_after_expiry(runtime,monkeypatch):
    import json, time
    from devpilot_core.application import authoring_runtime_d as rt
    root,target,c,h,svc=runtime;enable(root,monkeypatch)
    # Expiration is simulated ONLY in this test via act-time function's clock.
    r=c.post(ROUTE,json={'mode':'IE_D','content':''},headers=h);assert r.status_code==200,r.text
    for name in ('review_fixture','request_approval','approve_plan','apply_plan','freeze_plan','plan_successor'):action(c,h,name)
    before=view(c,h);job=before['job'];assert before['lifecycle_d']['status']=='FROZEN'
    p=target/lc.DEST;stamp=p.stat().st_mtime_ns;old=svc.governed_jobs.store.load(job['job_id'])
    a1=root.parent/'c/I01_RUNTIME_ACT.json';a2=root.parent/'c/I02_RUNTIME_ACT.json'
    oldbytes=(a1.read_bytes(),a2.read_bytes());expires=max(json.loads(x)['expires_at'] for x in oldbytes)
    # Simulate time only in the authoring authority module, not the system clock or auth session.
    from types import SimpleNamespace
    future=expires+1
    monkeypatch.setattr(rt,'time',SimpleNamespace(time=lambda:future))
    assert view(c,h)['status']=='BLOCK'
    folder=root.parent/'c/restart_cor01';folder.mkdir();grant={'contract':'IE-INT03-I03-READONLY/1','root':str(root),'workspace_id':rt.WORKSPACE,'actor_id':'local-owner','expires_at':future+1200,'i01_sha256':sha(oldbytes[0]),'i02_sha256':sha(oldbytes[1]),'job_id':job['job_id'],'frozen_sha256':lc.fixture_sha(),'raw_sha256':job['raw_sha256'],'scope':'FROZEN_SUCCESSOR_OBSERVATION_ONLY','model_calls':0,'source_write':False}
    f=folder/'OBSERVATION_ACT.json';f.write_text(json.dumps(grant),encoding='utf8');monkeypatch.setenv(rt.OBS_FLAG,sha(f.read_bytes()))
    c,h,new=fresh(root);assert view(c,h)==before
    assert c.post(ROUTE,json={'mode':'IE_D','content':''},headers=h).status_code!=200
    action(c,h,'apply_plan',False);action(c,h,'freeze_plan',False)
    assert p.stat().st_mtime_ns==stamp and new.governed_jobs.store.load(job['job_id'])==old and (a1.read_bytes(),a2.read_bytes())==oldbytes
    f.write_text(json.dumps(dict(grant,job_id='job_'+'0'*32)),encoding='utf8');monkeypatch.setenv(rt.OBS_FLAG,sha(f.read_bytes()));assert view(c,h)['status']=='BLOCK'
    # A grant never authorizes direct commands even while historical acts are live.
    f.write_text(json.dumps(dict(grant,expires_at=int(time.time())+1200)),encoding='utf8');monkeypatch.setenv(rt.OBS_FLAG,sha(f.read_bytes()));monkeypatch.setattr(rt,'time',time)
    assert view(c,h)==before
    assert c.post(ROUTE,json={'mode':'IE_D','content':''},headers=h).status_code!=200
    action(c,h,'apply_plan',False);action(c,h,'freeze_plan',False)
    # Actual expired deadline logic tested directly; no global clock modification.
    assert not rt._act_time_valid(1,grant['i01_sha256'],'i01_sha256')
    token=rt._OBSERVATION.set(grant)
    try:assert rt._act_time_valid(1,grant['i01_sha256'],'i01_sha256') and not rt._act_time_valid(1,'x'*64,'i01_sha256')
    finally:rt._OBSERVATION.reset(token)
