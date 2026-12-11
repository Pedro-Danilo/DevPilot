"""Operational v8, native endpoints and disposable authorities; never inference."""
import json,time,copy
from pathlib import Path
from types import SimpleNamespace
import pytest
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from test_ie_int04_i01_focal_operations import policy,operation
from test_ie_int04_i01_residual_gateway import authorities
from test_ie_int04_i01_reintegration_gateway import spy_fixture
from test_mp132_r02_07_guided_semantic import _quality_vision
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e
from devpilot_core.policy.authoring_budget import canonical,sha,digest
from devpilot_core.modeling.authoring_role_binding import mode_policy

ROOT=Path(__file__).resolve().parents[1]
PROBE='/api/v1/settings/local-model-readiness/probe'


def limited_fixture(root,ws):
    proof=json.loads((ROOT/'docs/validation/DEC_IE_I41_SINGLE_BIBLIOTECA_20261210.json').read_bytes())
    proof.update(decision_id='FIXTURE-V8-NOT-REAL-AUTHORITY',workspace_id=ws,expires_at=int(time.time())+3600,fixture_only=True)
    path=root/'docs/validation/fixture_v8_single.json';path.write_bytes(canonical(proof))
    policy_path=root/workspace.legacy.POLICY;data=json.loads(policy_path.read_bytes())
    data['authoring_e_staging'].setdefault('q2_scope_decisions',{})[ws]={'single_scope_adjudication_ref':str(path.relative_to(root)).replace('\\','/'),'single_scope_adjudication_sha256':sha(path.read_bytes())}
    policy_path.write_bytes(canonical(data));return proof,path


def library_vision():
    # Explicit synthetic output for adapter plumbing, not a quality adjudication.
    return _quality_vision().replace('una empresa unipersonal de bienestar y cuidado personal','una biblioteca vecinal').replace('ventas','préstamos').replace('stock','existencias').replace('Los cosméticos y otros productos pueden tener restricciones de comercialización y publicidad','Los préstamos de libros pueden tener restricciones de privacidad y conservación de datos')


def local_spies(monkeypatch,calls,health_state=None):
    from devpilot_core.modeling.ollama_adapter import OllamaAdapter
    state=health_state if health_state is not None else {'ok':True}
    def health(self):
        calls.append(('tags',self.provider_config.endpoint))
        return SimpleNamespace(ok=state['ok'],data={'summary':{'availability':'available' if state['ok'] else 'unavailable','error_type':None if state['ok'] else 'connection_error'},'models':['mistral:7b','fixture-embed'] if state['ok'] else []})
    monkeypatch.setattr(OllamaAdapter,'health',health)
    monkeypatch.setattr(OllamaAdapter,'model_capabilities',lambda self,model:['embedding'] if model=='fixture-embed' else ['completion'])
    def post(self,path,payload,*,task):
        assert path=='/api/generate';calls.append(('generate',self.provider_config.endpoint,payload['model']))
        return SimpleNamespace(ok=True,metadata={'response':library_vision(),'done_reason':'stop','eval_count':250,'prompt_eval_count':200})
    monkeypatch.setattr(OllamaAdapter,'_post_json',post)


def test_native_local_discovery_and_draft_with_negatives(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime;calls=[];state={'ok':True};local_spies(monkeypatch,calls,state)
    from devpilot_core.modeling.providers import ProviderRegistry
    assert not ProviderRegistry.load(root).get('ollama').enabled
    config_before=(root/'.devpilot/providers.yaml.example').read_bytes();project_before=(target/'.devpilot/project.yaml').read_bytes()
    r=c.post(PROBE,headers=h);assert r.status_code==200,r.text
    row=next(x for x in r.json()['data']['providers'] if x['provider_id']=='ollama')
    assert row['healthy'] and row['document_authoring_allowed'] and not row['generation_route_enabled']
    assert row['generation_models']==['mistral:7b'] and not any(x[0]=='generate' for x in calls)
    assert c.post(PROBE,headers={'origin':h['origin']}).status_code==403
    from devpilot_core.identity.server_rbac import ServerRBACEnforcer
    with monkeypatch.context() as patch:
        patch.setattr(ServerRBACEnforcer,'canonical_roles',lambda *_:('viewer',))
        assert c.post(ROUTE,headers=h,json={'mode':'LOCAL_MODEL','model':'mistral:7b','content':''}).status_code==403
    for model in ['not-installed','fixture-embed']:
        r=c.post(ROUTE,headers=h,json={'mode':'LOCAL_MODEL','model':model,'content':''});assert r.status_code>=400,r.text
    assert not any(x[0]=='generate' for x in calls)
    state['ok']=False;r=c.post(ROUTE,headers=h,json={'mode':'LOCAL_MODEL','model':'mistral:7b','content':''});assert r.status_code>=400 and not any(x[0]=='generate' for x in calls)
    state['ok']=True
    # An existing Owner opt-in resolves identically for health and generation.
    opt=root/'outputs/settings/local_discovery_opt_in.json';opt.parent.mkdir(parents=True,exist_ok=True)
    opt.write_bytes(canonical({'schema':'LOCAL-DISCOVERY-OPT-IN/1','provider_id':'ollama','endpoint':'http://127.0.0.1:11435','inference_enabled':False}));opt_before=opt.read_bytes()
    override=root/'.devpilot/providers.yaml'
    override.write_text('providers:\n  - provider_id: mock\n    kind: mock\n    enabled: true\n  - provider_id: ollama\n    kind: local\n    enabled: false\n    endpoint: http://192.0.2.1:11434\n')
    count=len(calls);r=c.post(PROBE,headers=h);assert r.status_code==200
    assert next(x for x in r.json()['data']['providers'] if x['provider_id']=='ollama')['discovery_status']=='ENDPOINT_DENIED'
    assert len(calls)==count
    r=c.post(ROUTE,headers=h,json={'mode':'LOCAL_MODEL','model':'mistral:7b','content':''});assert r.status_code>=400 and len(calls)==count
    # Fixture-only removal of our temporary override; preserve the Owner opt-in.
    override.unlink()
    r=c.post(ROUTE,headers=h,json={'mode':'LOCAL_MODEL','model':'mistral:7b','content':''});assert r.status_code==200,r.text
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['stages'][0]
    assert p['status']=='DRAFT' and p['mode']=='LOCAL_MODEL' and p['draft_content']
    assert p['candidate_content_binding']['status']=='PASS'
    again=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['stages'][0]
    assert again['draft_content']==p['draft_content'] and again['content_sha256']==p['content_sha256']
    r=c.post(ROUTE,headers=h,json={'mode':'LOCAL_MODEL','model':'mistral:7b','content':p['draft_content']});assert r.status_code==200,r.text
    assert [x for x in calls if x[0]=='generate']==[('generate','http://127.0.0.1:11435','mistral:7b')]
    assert not ProviderRegistry.load(root).get('ollama').enabled and not override.exists() and opt.read_bytes()==opt_before
    assert (target/'.devpilot/project.yaml').read_bytes()==project_before and (root/'.devpilot/providers.yaml.example').read_bytes()==config_before


def test_expired_reconfigure_ready_dispatch_and_one_vertical(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime;authorities(root,target.name);calls=[]
    monkeypatch.setattr(authoring_e,'_https_post',spy_fixture(root,calls,{'refine':True}))
    p={**policy(),'cap_micro_usd':2000000,'refinement':True,'refiner':'gpt-6.1-sol'}
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':p});assert r.status_code==200,r.text
    act,db,result=workspace.paths(root,target.name);old=act.read_bytes();old_data=json.loads(old)
    proof,path=limited_fixture(root,target.name)
    rbac=root/'.devpilot/identity/server_rbac_policy_catalog.json';rbac.write_bytes(rbac.read_bytes()+b'\n')
    with monkeypatch.context() as patch:
        patch.setattr(workspace,'time',SimpleNamespace(time=lambda:old_data['expires_at']+1))
        expired=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']
    assert expired['status']=='EXPIRED' and expired['source_resolution']['verified']==3 and calls==[]
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'reconfigure','e_binding':sha(old),'e_policy':{**p,'sources':{}}});assert r.status_code==200,r.text
    ready=r.json()['data']['authoring_e'];assert ready['status']=='READY_E' and ready['consent']['effective'] and 'generate' in ready['allowed_actions'] and ready['reserve_micro_usd']<=2000000,ready
    assert sha(act.read_bytes())!=sha(old) and act.with_name('act-'+sha(old)+'.json').read_bytes()==old and calls==[]
    assert json.loads(act.read_bytes())['limited_authority_sha256']==sha(path.read_bytes())
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':ready['binding_sha256']});assert r.status_code==200,r.text
    evaluated=r.json()['data']['authoring_e'];assert [x['role'] for x in calls]==['AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY']
    assert c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':ready['binding_sha256']}).status_code==200 and len(calls)==4
    raw_sha=evaluated['result']['fidelity']['raw_sha256'];base={'mode':'IE_E','e_binding':ready['binding_sha256'],'e_expected_sha256':raw_sha}
    assert c.post(ROUTE,headers=h,json={**base,'e_action':'review'}).status_code==200
    assert c.post(ROUTE,headers=h,json={**base,'e_action':'transfer'}).status_code==200
    stage=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['stages'][0]
    assert stage['status']=='DRAFT' and stage['derivation']['schema']=='IE-E-TRANSFER/1' and len(calls)==4
    current=act.read_bytes();sealed=result.read_bytes()
    assert operation(c,h,'new_cycle',{'confirmed':True,'expected_binding':sha(current),'reason':'Second candidate must require a new explicit decision.','policy':{**p,'sources':{}}}).status_code==409
    assert act.read_bytes()==current and result.read_bytes()==sealed and len(calls)==4
    from devpilot_core.modeling import limited_single_authority as limited
    monkeypatch.setattr(limited,'time',SimpleNamespace(time=lambda:proof['expires_at']+1))
    denied=operation(c,h,'new_cycle',{'confirmed':True,'expected_binding':sha(current),'reason':'Expired authority cannot archive or replace the completed candidate.','policy':{**p,'sources':{}}})
    assert denied.status_code==409 and act.read_bytes()==current and result.read_bytes()==sealed and len(calls)==4


def test_scope_negatives_and_no_unproved_material_reference(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime;authorities(root,target.name);calls=[]
    monkeypatch.setattr(authoring_e,'_https_post',lambda *args:calls.append(True))
    proof,path=limited_fixture(root,target.name)
    p={**policy(),'cap_micro_usd':2000000}
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':p});assert r.status_code==200,r.text
    act=workspace.paths(root,target.name)[0]
    service=c.app.state.application_service
    # Obtain the actual disposable session principal through the same auth port.
    from devpilot_core.modeling.limited_single_authority import enforce_limited_scope
    from devpilot_core.modeling.authoring_e import EAuthorization
    from devpilot_core.validation.authoring_identity import ArtifactKey
    from devpilot_core.application.authoring_engine_e import quality
    a=json.loads(act.read_bytes());effective=mode_policy(root,target.name,a['mode'],json.loads((root/workspace.legacy.POLICY).read_bytes())['authoring_e_staging'])
    auth=EAuthorization(target.name,'a'*64,sha(act.read_bytes()),(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic')),int(time.time())+3600,workspace.DATA_CLASS,True)
    monkeypatch.setattr(quality,'context_parts',lambda ctx:({'key':{'semantic_type':'product-vision'}},{},{}))
    assert enforce_limited_scope(root,a,None,auth,effective)
    for changed,code in [({'strategy':'B0-H'},'STRATEGY'),({'mode':'DUAL'},'MODE'),({'cap_micro_usd':2000001},'COST'),({'limited_authority_sha256':'f'*64},'RECONFIRM')]:
        with pytest.raises(ValueError,match=code):enforce_limited_scope(root,{**a,**changed},None,auth,effective)
    wrong=copy.deepcopy(effective);wrong['limited_authority']['proof']['model_roles']['AUTHOR']='fixture-other-version'
    with pytest.raises(ValueError,match='MODEL_ROLE'):enforce_limited_scope(root,a,None,auth,wrong)
    wrong=copy.deepcopy(effective);wrong['limited_authority']['proof']['artifact_type']='scope'
    with pytest.raises(ValueError,match='ARTIFACT'):enforce_limited_scope(root,a,None,auth,wrong)
    for field,value,code in [('workspace_id','another-fixture','WORKSPACE'),('source_ids',['business-need'],'SOURCE'),('max_initial_candidates',2,'CANDIDATE'),('max_external_dispatches',1,'DISPATCH')]:
        wrong=copy.deepcopy(effective);wrong['limited_authority']['proof'][field]=value
        with pytest.raises(ValueError,match=code):enforce_limited_scope(root,a,None,auth,wrong)
    policy_path=root/workspace.legacy.POLICY;data=json.loads(policy_path.read_bytes());entry=data['authoring_e_staging']['q2_scope_decisions'][target.name]
    entry['risk']='high';assert not mode_policy(root,target.name,a['mode'],data['authoring_e_staging'])['allowed'];entry.pop('risk')
    assert not mode_policy(root,target.name,'DUAL',data['authoring_e_staging'])['execution_authorized']
    for flag in ['sample_required','experimental','calibration_drift']:
        entry[flag]=True;assert not mode_policy(root,target.name,a['mode'],data['authoring_e_staging'])['execution_authorized'];entry.pop(flag)
    changed={**proof,'expires_at':int(time.time())-1};path.write_bytes(canonical(changed));entry['single_scope_adjudication_sha256']=sha(path.read_bytes())
    assert not mode_policy(root,target.name,a['mode'],data['authoring_e_staging'])['execution_authorized']
    entry.clear();entry['material_authorization_ref']='unproved-pointer'
    assert not mode_policy(root,target.name,a['mode'],data['authoring_e_staging'])['execution_authorized']
    assert calls==[]


def test_limited_ledger_atomic_one_cycle(tmp_path):
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    ledger=DurableAuthoringBudget(tmp_path/'fixture.sqlite',workspace='fixture',cap=2000000)
    caps={'AUTHOR':100,'EVALUATOR_PRIMARY':200};grant={'sha256':'a'*64,'max_micro_usd':2000000,'max_dispatches':4}
    assert ledger.reserve(digest('one'),digest('binding'),caps,limited_authority=grant)
    assert not ledger.reserve(digest('one'),digest('binding'),caps,limited_authority=grant)
    with pytest.raises(ValueError,match='CYCLE_CONSUMED'):ledger.reserve(digest('two'),digest('new-binding'),caps,limited_authority=grant)
    assert len(ledger.view()['attempts'])==2


def test_model_metadata_transport_never_calls_inference(monkeypatch):
    from devpilot_core.modeling.providers import DEFAULT_PROVIDER_CONFIGS
    from devpilot_core.modeling import ollama_adapter as module
    seen=[]
    def metadata(request,payload,**kwargs):
        seen.append((request.full_url,request.method,json.loads(payload)))
        return 200,{'capabilities':['embedding']}
    monkeypatch.setattr(module,'_json_request',metadata)
    config=next(c for c in DEFAULT_PROVIDER_CONFIGS if c.provider_id=='ollama')
    assert module.OllamaAdapter(config).model_capabilities('fixture-embed')==['embedding']
    assert seen==[('http://localhost:11434/api/show','POST',{'model':'fixture-embed','verbose':False})]


def test_scope_expiry_rechecked_before_next_dispatch(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime;authorities(root,target.name);proof,path=limited_fixture(root,target.name)
    p={**policy(),'cap_micro_usd':2000000,'refinement':True,'refiner':'gpt-6.1-sol'}
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':p});assert r.status_code==200,r.text
    ready=r.json()['data']['authoring_e'];assert ready['status']=='READY_E'
    from devpilot_core.modeling import limited_single_authority as limited
    calls=[];spy=spy_fixture(root,calls,{'refine':True})
    def expires_after_author(*args):
        response=spy(*args)
        monkeypatch.setattr(limited,'time',SimpleNamespace(time=lambda:proof['expires_at']+1))
        return response
    monkeypatch.setattr(authoring_e,'_https_post',expires_after_author)
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':ready['binding_sha256']})
    assert [x['role'] for x in calls]==['AUTHOR'],r.text
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    ledger=DurableAuthoringBudget(workspace.paths(root,target.name)[1],workspace=target.name,cap=2000000)
    rows={x['role']:x for x in ledger.view()['attempts']}
    assert rows['AUTHOR']['status']=='SETTLED' and rows['EVALUATOR_PRIMARY']['status']!='INTENT'
    # An expired proof cannot dispatch another stage or start a fresh cycle.
    c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':ready['binding_sha256']})
    assert len(calls)==1
