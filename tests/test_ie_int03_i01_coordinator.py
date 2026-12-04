from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, time, base64
import pytest
from jsonschema import Draft202012Validator
from devpilot_core.application.governed_jobs import GovernedJobFramework, GovernedJobStore, GovernedJobConflict, GovernedJobPolicyBlock, governed_file_lock
from devpilot_core.application.governed_job_capability_registry import GovernedJobCapabilityRegistry
from devpilot_core.application.authoring_job_d import execute_claimed_d
from devpilot_core.policy.authoring_budget import sha
from test_ie_int02_i04_quality import integrated, sandbox, setup, build, ROWS
from test_ie_int02_i05_engine import inputs
from devpilot_core.policy.cost_guard import CostGuard
ROOT=Path(__file__).resolve().parents[1]
W='w'*64
@pytest.fixture
def fw(tmp_path):
    return GovernedJobFramework(ROOT,registry=GovernedJobCapabilityRegistry(ROOT),store=GovernedJobStore(tmp_path))
def plan(fw,**kw):
    data=dict(workspace_id='ws',actor_id='local-owner',act_sha256='a'*64,request_sha256='b'*64,idempotency_key='req',enabled=True);data.update(kw);return fw.plan_authoring_d(**data)
def claim(fw,j,**kw):
    data=dict(expected_revision=j['revision'],worker=W,lease_seconds=60);data.update(kw);return fw.claim_authoring_d(j['job_id'],**data)
def reservation():
    return {'reservation_id':'f'*32,'policy_sha256':'c'*64,'expires_at':int(time.time())+500,'attempts':[{'attempt_id':str(i),'role':r,'request_sha256':'b'*64,'route_sha256':'d'*64,'token_cap':500,'cap_usd':'0'} for i,r in enumerate(('AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY'))]}
def intent(fw,j,f):
    return fw.intent_authoring_d(j['job_id'],expected_revision=j['revision'],worker=W,fence=f,reservation=reservation())
def mock_receipt(raw=b'RAW\r\n',partial=False):
    return {'attempt_id':'0','request_sha256':'b'*64,'route_sha256':'d'*64,'reservation_id':'f'*32,'response_sha256':sha(raw) if raw is not None else None,'raw_bytes':raw,'transport':'NO_HTTP','retry_allowed':False,'usage_real':'UNKNOWN','role':'AUTHOR','capture_status':('CAPTURED_INCOMPLETE' if raw is not None else 'NO_BYTES_RECEIVED') if partial else 'CAPTURED_COMPLETE','status':'RESULT_UNCERTAIN' if partial else 'MOCK_COMPLETED_NOT_QUALITY','finish_reason':'TRUNCATED' if partial else 'MOCK_COMPLETE','capture_trusted_adapter':True}

def test_concurrent_duplicate_and_conflict(fw):
    with ThreadPoolExecutor(max_workers=8) as e: rows=list(e.map(lambda _:plan(fw),range(16)))
    assert len({r['job_id'] for r in rows})==1 and len(fw.store.list())==1
    with pytest.raises(GovernedJobConflict):plan(fw,request_sha256='c'*64)
    with pytest.raises(GovernedJobConflict):plan(fw,idempotency_key='different')
    Draft202012Validator(json.loads((ROOT/'docs/schemas/ui_governed_job_v2.schema.json').read_bytes())).validate(fw.store.list()[0])

def test_double_claim_and_revision(fw):
    j=plan(fw)
    def f(_):
        try:return claim(fw,j)
        except GovernedJobConflict:return None
    with ThreadPoolExecutor(max_workers=4) as e: rows=list(e.map(f,range(4)))
    assert sum(x is not None for x in rows)==1
    s,fence=next(x for x in rows if x is not None)
    with pytest.raises(GovernedJobConflict):fw.heartbeat_authoring_d(j['job_id'],expected_revision=s['revision'],worker='x'*64,fence=fence)
    with pytest.raises(GovernedJobConflict):fw.heartbeat_authoring_d(j['job_id'],expected_revision=0,worker=W,fence=fence)

@pytest.mark.parametrize('after_intent',[False,True])
def test_restart_fenced_before_after_intent(fw,monkeypatch,after_intent):
    j=plan(fw);s,f=claim(fw,j)
    if after_intent:s=intent(fw,s,f)
    old=fw.store.load(j['job_id']);monkeypatch.setattr('devpilot_core.application.governed_jobs.time.time',lambda:old['coordination']['lease_until']+1)
    fresh=GovernedJobFramework(ROOT,registry=fw.registry,store=GovernedJobStore(fw.store.root))
    result=fresh.recover_authoring_d(j['job_id'],expected_revision=s['revision'])
    assert result['phase']==('RESULT_UNCERTAIN' if after_intent else 'QUEUED')
    with pytest.raises(GovernedJobConflict):fw.heartbeat_authoring_d(j['job_id'],expected_revision=result['revision'],worker=W,fence=f)
    if after_intent:
        with pytest.raises(GovernedJobConflict):claim(fresh,result)
    else:
        _,f2=claim(fresh,result);assert f2>f

@pytest.mark.parametrize('raw,partial',[(b'RAW\r\n',False),(b'partial\r\n',True),(None,True)])
def test_checkpoint_exact_and_private(fw,raw,partial):
    j=plan(fw);s,f=claim(fw,j);s=intent(fw,s,f);out=fw.checkpoint_authoring_d(j['job_id'],expected_revision=s['revision'],worker=W,fence=f,receipt=mock_receipt(raw,partial),candidate_id='d-1')
    r=fw.store.load(j['job_id']);cp=r['coordination']['checkpoint'];assert (None if cp['raw_b64'] is None else base64.b64decode(cp['raw_b64']))==raw
    assert out['phase']==('RESULT_UNCERTAIN' if partial else 'RAW_CAPTURED') and 'raw_b64' not in json.dumps(out)
    assert plan(fw)==out
    r['coordination']['checkpoint']['raw_sha256']='a'*64
    with pytest.raises(GovernedJobConflict):fw.store.coordinated_public(r)
    with pytest.raises(GovernedJobPolicyBlock):fw.store.save(r)
    with pytest.raises(GovernedJobPolicyBlock):fw.complete(j['job_id'],status='pass')

@pytest.mark.parametrize('field,value',[('request_sha256','a'*64),('response_sha256','a'*64),('transport','HTTP'),('attempt_id','other'),('role','REFINER')])
def test_receipt_tamper(fw,field,value):
    j=plan(fw);s,f=claim(fw,j);s=intent(fw,s,f);r=mock_receipt();r[field]=value
    with pytest.raises(GovernedJobPolicyBlock):fw.checkpoint_authoring_d(j['job_id'],expected_revision=s['revision'],worker=W,fence=f,receipt=r,candidate_id='d-1')
    assert fw.store.load(j['job_id'])['coordination']['phase']=='ATTEMPT_INTENT'

def test_cancel_request_not_cancelled(fw):
    j=plan(fw);s,f=claim(fw,j);s=intent(fw,s,f)
    with pytest.raises(GovernedJobPolicyBlock):fw.cancel_authoring_d(j['job_id'],expected_revision=s['revision'],actor_id='other')
    s=fw.cancel_authoring_d(j['job_id'],expected_revision=s['revision'],actor_id='local-owner');assert s['status']=='cancel-requested'
    s=fw.checkpoint_authoring_d(j['job_id'],expected_revision=s['revision'],worker=W,fence=f,receipt=mock_receipt(),candidate_id='d-1');assert s['status']=='error' and s['phase']=='RAW_CAPTURED'

def test_queue_cancel_no_send(fw):
    j=plan(fw);s=fw.cancel_authoring_d(j['job_id'],expected_revision=j['revision'],actor_id='local-owner');assert s['status']=='cancelled'
    with pytest.raises(GovernedJobConflict):claim(fw,s)

def test_lock_is_not_deleted_by_age(fw):
    p=fw.store.runtime_root/'lock-test'
    with governed_file_lock(p):
        with pytest.raises(GovernedJobConflict):
            with governed_file_lock(p,timeout_seconds=.1):pass
    assert p.exists()
    with governed_file_lock(p):pass

def test_actual_engine_d_durable_intent(fw,integrated,monkeypatch):
    ctx,router,policy,_,mode,req,slots=inputs(integrated)
    ledger=CostGuard().authoring_reservation_d(policy,workspace_id=req.workspace_id)
    j=plan(fw,workspace_id=req.workspace_id,request_sha256=req.request_sha256)
    from devpilot_core.modeling.mock_adapter import MockModelAdapter
    orig=MockModelAdapter.generate
    def observed(self,request):
        r=fw.store.load(j['job_id']);assert r['coordination']['phase']=='ATTEMPT_INTENT' and len(r['coordination']['reservation']['attempts'])==3
        return orig(self,request)
    monkeypatch.setattr(MockModelAdapter,'generate',observed)
    out=execute_claimed_d(fw,j,ctx,router,ledger,policy,req,slots,author_ref='owner',expires_at=int(time.time())+300)
    assert out['phase']=='RAW_CAPTURED' and len(mode['calls'])==1
    assert execute_claimed_d(fw,plan(fw,workspace_id=req.workspace_id,request_sha256=req.request_sha256),ctx,router,ledger,policy,req,slots,author_ref='owner',expires_at=int(time.time())+300)==out
    assert len(mode['calls'])==1

def test_kernel_lock_released_after_process_exit(fw,tmp_path):
    import subprocess,sys,time
    lock=fw.store.runtime_root/'process-test.lock';marker=tmp_path/'acquired'
    code='import sys,time; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from devpilot_core.application.governed_jobs import governed_file_lock; p=Path(sys.argv[2]); m=Path(sys.argv[3]);\nwith governed_file_lock(p):\n m.touch();time.sleep(90)'
    proc=subprocess.Popen([sys.executable,'-I','-B','-c',code,str(ROOT/'src'),str(lock),str(marker)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        end=time.monotonic()+10
        while not marker.exists() and time.monotonic()<end:
            assert proc.poll() is None;time.sleep(.05)
        assert marker.exists()
        with pytest.raises(GovernedJobConflict):
            with governed_file_lock(lock,timeout_seconds=.1):pass
    finally:
        proc.kill();proc.wait(timeout=10)
    with governed_file_lock(lock,timeout_seconds=2):pass
    assert lock.exists()
