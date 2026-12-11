import os,json,time,sys,socket,subprocess,threading
from pathlib import Path
from dataclasses import replace
import urllib.request,urllib.error
from types import SimpleNamespace
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from test_ie_int04_i01_focal_operations import policy,operation
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.policy.authoring_budget import canonical,sha
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.modeling.authoring_e import parse_response,NATIVE_PRICE_REF
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _intake,PASSWORD

class LocalHttpClient:
    def __init__(self,url,cookies,headers):
        self.url=url;self.headers={**headers,'Cookie':'; '.join(k+'='+v for k,v in cookies.items())};self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(self,path,body=None,timeout=30):
        headers=dict(self.headers)
        if body is not None:headers['Content-Type']='application/json'
        request=urllib.request.Request(self.url+path,data=canonical(body) if body is not None else None,headers=headers,method='POST' if body is not None else 'GET')
        try:
            with self.opener.open(request,timeout=timeout) as response:status=response.status;raw=response.read()
        except urllib.error.HTTPError as error:status=error.code;raw=error.read()
        return SimpleNamespace(status_code=status,text=raw.decode(),json=lambda:json.loads(raw))
    def get(self,path,timeout=30):return self.request(path,timeout=timeout)
    def post(self,path,json,timeout=30):return self.request(path,json,timeout)
    def close(self):pass

def bootstrap_second(root,target,c,h):
    b=target.parent/'worker-project-b';intake=_intake(b);intake.update(project_id=b.name,project_name='Proyecto B workers fixture',business_need='Organizar turnos en una asociación vecinal.')
    r=c.post('/api/v1/project-entry/dry-run',headers=h,json={'intake':intake});assert r.status_code==200,r.text;dry=r.json()['data']['dry_run'];exact={'intake':intake,'expected_plan_hash':dry['plan_hash'],'expected_preimage_hash':dry['preimage_hash']}
    r=c.post('/api/v1/project-entry/execution-approval-request',headers=h,json={**exact,'reason':'Second disposable worker fixture','ttl_minutes':30});assert r.status_code==200,r.text;aid=r.json()['data']['approval']['approval_id']
    assert c.post('/api/v1/approvals/'+aid+'/approve',headers=h,json={'reason':'Disposable bootstrap only'}).status_code==200
    r=c.post('/api/v1/project-entry/execute',headers=h,json={**exact,'approval_id':aid,'dependency_mode':'defer-network'});assert r.status_code==200,r.text
    assert c.post('/api/v1/auth/login',headers={'origin':h['origin']},json={'username':'fixture.owner','password':PASSWORD}).status_code==200
    h={**h,'X-DevPilot-CSRF':c.cookies['devpilot_csrf']};data=c.get('/api/v1/project-entry/workspaces',headers=h).json()['data']
    r=c.post('/api/v1/project-entry/workspaces/activate',headers=h,json={'workspace_id':target.name,'expected_epoch':data['epoch']});assert r.status_code==200,r.text
    return b,{**h,'X-DevPilot-CSRF':c.cookies['devpilot_csrf']}

def test_two_api_workers_inflight_crash_no_duplicate_and_original_evidence(workspace_runtime,tmp_path):
    root,target,c,h=workspace_runtime;b,h=bootstrap_second(root,target,c,h)
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':policy()});assert r.status_code==200,r.text;binding=r.json()['data']['authoring_e']['binding_sha256']
    control=tmp_path/'worker-control';control.mkdir();(control/'control.json').write_bytes(canonical({'phase':'first'}))
    ports=[]
    for _ in range(2):
        with socket.socket() as listener:listener.bind(('127.0.0.1',0));ports.append(listener.getsockname()[1])
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP','PATH','PATHEXT','COMSPEC','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS','HOMEDRIVE','HOMEPATH'}}
    env.update(PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parents[1]/'src'),str(Path(__file__).parent)]),DEVPILOT_ALLOWED_WORKSPACE_ROOTS=str(target.parent),OPENAI_API_KEY='spy-key-a',ANTHROPIC_API_KEY='spy-key-b',PYTHONIOENCODING='utf-8')
    processes=[];clients=[];responses=[]
    def wait_file(name):
        deadline=time.monotonic()+45
        while not (control/name).exists():
            assert time.monotonic()<deadline,'Controlled worker never entered POST';time.sleep(.05)
    def call(client):
        try:responses.append(client.post(ROUTE,json={'mode':'IE_E','e_binding':binding},timeout=120))
        except (urllib.error.URLError,ConnectionError,TimeoutError):responses.append(None)
    try:
        worker=Path(__file__).parent/'helpers/i01_api_worker.py'
        for port in ports:
            processes.append(subprocess.Popen([sys.executable,str(worker),str(root),str(port),str(control)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
            client=LocalHttpClient('http://127.0.0.1:'+str(port),dict(c.cookies),h);clients.append(client)
            deadline=time.monotonic()+30
            while True:
                try:
                    if client.get('/api/v1/health',timeout=1).status_code==200:break
                except (urllib.error.URLError,ConnectionError,TimeoutError):pass
                assert time.monotonic()<deadline,'Worker API startup failed';time.sleep(.05)
        registry=root/workspace.legacy.REG;prior_registry=registry.read_bytes();thread=threading.Thread(target=call,args=(clients[0],));thread.start();wait_file('entered-first')
        d=clients[1].get('/api/v1/project-entry/workspaces').json()['data']
        switch=clients[1].post('/api/v1/project-entry/workspaces/activate',json={'workspace_id':b.name,'expected_epoch':d['epoch']});assert switch.status_code==409,switch.text
        duplicate=clients[1].post(ROUTE,json={'mode':'IE_E','e_binding':binding});assert duplicate.status_code==409,duplicate.text
        assert registry.read_bytes()==prior_registry
        (control/'release-first').write_text('release',encoding='utf-8');thread.join(60);assert not thread.is_alive() and responses[-1].status_code==200
        act,db,result_path=workspace.paths(root,target.name);ledger=DurableAuthoringBudget(db,workspace=target.name,cap=policy()['cap_micro_usd']);assert [r['status'] for r in ledger.view()['attempts']]==['SETTLED','SETTLED']
        successor=policy();successor['sources']={};r=operation(c,h,'new_cycle',{'confirmed':True,'expected_binding':binding,'reason':'Explicit crash fixture cycle, no real calls.','policy':successor});assert r.status_code==200,r.text;binding=r.json()['data']['operation_result']['binding_sha256']
        (control/'control.json').write_bytes(canonical({'phase':'crash'}));thread=threading.Thread(target=call,args=(clients[0],));thread.start();wait_file('entered-crash')
        processes[0].terminate();processes[0].wait(timeout=10);thread.join(15);assert not thread.is_alive()
        # Crash releases the kernel lock, never the durable INTENT or spend hold.
        retry=clients[1].post(ROUTE,json={'mode':'IE_E','e_binding':binding});assert retry.status_code in (200,409),retry.text
        logs=[json.loads(line) for path in control.glob('calls-*.jsonl') for line in path.read_bytes().splitlines()]
        assert [x['role'] for x in logs].count('AUTHOR')==2 and len(logs)==3,logs
        current=operation(c,h,'jobs').json()['data']['operation_result'];job=next(j for j in current['jobs'] if j['binding']==binding);author=next(a for a in job['attempts'] if a['role']=='AUTHOR');assert author['status']=='INTENT'
        wire=(control/'wire-crash.json').read_bytes();parsed=parse_response('openai',wire);receipt={k:v for k,v in parsed.items() if k!='text'}|{'provider':'openai','model':json.loads(wire)['model'],'role':'AUTHOR','transport':'HTTPS_POST','request_sha256':author['request_sha256'],'wire_response_sha256':sha(wire),'raw_sha256':sha(parsed['text']),'price_ref':NATIVE_PRICE_REF,'retry_allowed':False}
        repo=workspace.WorkspaceEngineeringStateRepository(root,registry_path=workspace.legacy.REG);state=repo.load(target.name);rows=[];fingerprints=[]
        for sid,raw in [('fixture-original-wire',wire),('fixture-original-receipt',canonical(receipt))]:
            relative='docs/validation/'+sid+'.json';p=target/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);rows.append({'artifact_id':sid,'artifact_type':'authoring-original-evidence','lifecycle':'FROZEN','source_ref':relative,'fingerprint':sha(raw),'authority_rank':80,'namespace':'project','evidence_refs':['CONTROLLED_ORIGINAL_TRANSPORT_FIXTURE']});fingerprints.append({'source_ref':relative,'sha256':sha(raw)})
        repo.save(replace(state,sequence=state.sequence+1,artifacts=state.artifacts+tuple(rows),source_fingerprints=state.source_fingerprints+tuple(fingerprints)),expected_sequence=state.sequence)
        # Leave the native UNKNOWN fixture for an actual browser reconciliation
        # and resume, rather than substituting an API result for UI evidence.
        if os.environ.get('I41_TEST_EVIDENCE_DIR'):
            (Path(os.environ['I41_TEST_EVIDENCE_DIR'])/'C_WORKERS_FIXTURE.json').write_text(json.dumps({'root':str(root),'target':str(target),'project_b':b.name,'binding':binding,'cycle':job['cycle'],'role':'AUTHOR','expected_request':author['request_sha256'],'wire_source':'fixture-original-wire','receipt_source':'fixture-original-receipt','worker_pids':[p.pid for p in processes],'inflight_activation_status':switch.status_code,'inflight_duplicate_status':duplicate.status_code,'crash_retry_status':retry.status_code,'calls':logs,'external_posts':0,'original_act_sha256':sha(act.read_bytes()),'original_act_expiry':json.loads(act.read_bytes())['expires_at']},ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        for client in clients:client.close()
        for process in processes:
            if process.poll() is None:process.terminate()
            process.wait(timeout=10)
