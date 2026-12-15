"""B-CONT ordinary API chains; synthetic authorities/transports, zero external calls."""
from pathlib import Path
from dataclasses import replace
from copy import deepcopy
import json,time,os,hashlib,sqlite3
import pytest
from fastapi.testclient import TestClient
from devpilot_core.application import authoring_workspace_e as ws
from devpilot_core.modeling import authoring_e
from devpilot_core.policy.authoring_budget import canonical,sha,digest
from devpilot_core.modeling.authoring_role_binding import provider_kind,ARTIFACT_SCOPE
from devpilot_core.identity.auth_models import SESSION_COOKIE_NAME
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i01_reintegration_gateway import configuration_fixture,register,SETTINGS
from test_ie_int04_i01_e import openai,claude
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import PASSWORD

BASE='/api/v1/guided-sdlc/pre-code';FIVE=('discovery','business-case','stakeholders','product-vision','scope')
def save(name,value):
    folder=os.environ.get('I42BC_TEST_EVIDENCE')
    if folder:
        p=Path(folder)/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(canonical(value))
def status(c,h):
    r=c.get(BASE,headers=h);assert r.status_code==200,r.text
    return r.json()['data']['pre_code']
def post(c,h,stage,body,expected=200):
    r=c.post(BASE+'/stages/'+stage+'/draft',headers=h,json={'content':'',**body});assert r.status_code==expected,r.text
    return r.json()
def principal(runtime):
    root,target,c,h,need,auth=runtime
    return auth.resolve(c.cookies.get(SESSION_COOKIE_NAME),touch=False).principal
def source_inputs(c,h,need,mode):
    projection=status(c,h);required=projection['authoring_d' if mode=='IE_D' else 'authoring_e'].get('required_sources',[])
    inputs={'business-need':need,'project-context':'Taller sintético. Requisito: conservar el historial.',
        'owner-constraints':'No enviar datos reales. Requisito: conservar el historial.',
        'owner-decision-register':'DEC-FIX-001: Owner sintético prioriza conservar historial; decisión explícita sólo para esta prueba.'}
    return {k:inputs[k] for k in required if k in inputs}
def freeze(c,h,stage):
    path=BASE+'/stages/'+stage
    r=c.post(path+'/review',headers=h);assert r.status_code==200 and r.json()['ok'],r.text
    r=c.post(path+'/approval-request',headers=h,json={'reason':'Aprobación explícita de bytes exclusivamente de fixture B-CONT'});assert r.status_code==200,r.text
    aid=r.json()['data']['pre_code']['approval_id']
    r=c.post('/api/v1/approvals/'+aid+'/approve',headers=h,json={'reason':'Fixture sintética; ninguna decisión real'});assert r.status_code==200,r.text
    r=c.post(path+'/apply',headers=h);assert r.status_code==200 and r.json()['ok'],r.text
    bound=r.json()['data']['pre_code'];r=c.post(path+'/freeze',headers=h,json={'review_id':bound['review_id'],'execution_id':bound['execution_id']});assert r.status_code==200 and r.json()['ok'],r.text
    return bound
def install_roles(runtime):
    root,target,c,h,_,_=runtime;bundle,_=configuration_fixture(root,target.name)
    bundle={k:v for k,v in bundle.items()}
    for entry in bundle['role_authorities']:
        p=root/entry['authority_ref'];proof=json.loads(p.read_bytes());proof['artifact_types']=['discovery','business-case','stakeholders','product-vision','mvp-scope'];p.write_bytes(canonical(proof));entry['authority_sha256']=sha(p.read_bytes())
    current=c.get(SETTINGS,headers=h);assert current.status_code==200,current.text
    revision=current.json()['data']['revision'];register(c,h,bundle,revision)
    token=root/'.devpilot/modeling/token_budget_policy.json';policy=json.loads(token.read_bytes())
    for scope in policy['scopes'].values():scope.update(max_tokens=1000000,max_cost_usd=100)
    token.write_bytes(canonical(policy))
    return bundle
def policy(c,h,need,*,cap=5000000):
    e=status(c,h)['authoring_e'];models=e['configuration_options']['models']
    a=next(m for m in models if m['author_eligible']);j=next(m for m in models if m['evaluator_eligible'] and m.get('canonical_model_id')!=a.get('canonical_model_id'))
    return {'strategy':'A0','mode':'SINGLE_PILOT_UNCALIBRATED','author':a['id'],'evaluator':j['id'],'refinement':False,
        'cap_micro_usd':cap,'sources':source_inputs(c,h,need,'IE_E'),'egress_confirmed':True}
def authorize_family(runtime,stage,policy_body,configured):
    root,target,c,h,_,auth=runtime;service=c.app.state.application_service;p=principal(runtime)
    session=auth.resolve(c.cookies.get(SESSION_COOKIE_NAME),touch=False)
    with ws.operation_scope(service,p,session,stage):
        descriptor=deepcopy(ws.selected_target());act_path,_,_=ws.paths(root,target.name);act=json.loads(act_path.read_bytes())
        models=act['models'];roles=dict(ws._role_providers(root,policy_body['author'],policy_body['evaluator'],False))
    expiry=int(time.time())+3600;revision=act['cycle_revision']+1
    proof={'schema':'IE-ARTIFACT-SINGLE-SCOPE/1','status':'ACCEPTED_LIMITED_SCOPE','fixture_only':True,'workspace_id':target.name,
        'artifact_key':descriptor['artifact_key'],'artifact_type':descriptor['artifact_key']['semantic_type'],'artifact_binding':descriptor['binding_sha256'],
        'source_set_sha256':act['source_snapshot']['source_set_sha256'],'cycle_revision':revision,'source_ids':list(act['sources']),
        'dual_deferred_explicitly':True,'calibration_accepted':False,'expires_at':expiry,'strategy':'A0','max_initial_candidates':1,
        'max_refinements':0,'max_external_dispatches':2,'max_cycle_cost_usd':'5','model_roles':{r:models[v] for r,v in roles.items()}}
    rel='docs/validation/fixture-family-'+stage+'.json';(root/rel).write_bytes(canonical(proof))
    path=root/ws.legacy.POLICY;data=json.loads(path.read_bytes());dec={'artifact_key':descriptor['artifact_key'],'artifact_binding':descriptor['binding_sha256'],
        'source_set_sha256':proof['source_set_sha256'],'cycle_revision':revision,'expires_at':expiry,'risk':'low',
        'single_scope_adjudication_ref':rel,'single_scope_adjudication_sha256':sha((root/rel).read_bytes())}
    data['authoring_e_staging'].setdefault('artifact_scope_decisions',{}).setdefault(target.name,{})[digest(descriptor['artifact_key'])]=dec;path.write_bytes(canonical(data))
    body={**policy_body,'sources':{}}
    result=post(c,h,stage,{'mode':'IE_E','e_action':'reconfigure','e_binding':configured['binding_sha256'],'e_policy':body})['data']['authoring_e']
    save('authority/'+stage+'.json',{'descriptor':descriptor,'proof':proof,'decision':dec})
    return result
def e_spy(root,calls,fault=None):
    def transport(identity,body,key):
        row=ws.profile_row(root);wire=json.loads(body);user=wire['input'] if provider_kind(identity)=='openai-responses' else wire['messages'][0]['content']
        packet=json.loads(user) if user.startswith('{') else {}
        role='EVALUATOR_PRIMARY' if 'alias' in packet else 'AUTHOR';calls.append({'family':row['semantic_type'],'role':role})
        if fault=='uncertain':raise TimeoutError('fixture after dispatch')
        if role=='AUTHOR':
            raw='\n'.join('## '+v+'\nPropuesta controlada '+str(i)+'.' for i,v in enumerate(row['required_headings']))
            answer=openai(raw)
            if fault=='partial':answer=answer.replace(b'"completed"',b'"incomplete"')
            return answer
        response={**{k:packet[k] for k in ('alias','commitment','rubric_version')},'intent':'AUTHORING_PASS','fidelity':'PASS','coverage':'PASS','authority':'PASS','structural':'PASS',
            'rows':[{'slot':s,'score':4,'severity':'NONE','kind':'QUOTE','quote':'Cita inexistente' if fault=='quote' else 'Propuesta controlada 0.','reason':'Transporte fake de fixture, sin crédito profesional','finding':''} for s in packet['rubric_slots']]}
        answer=json.loads(claude(json.dumps(response,ensure_ascii=False)))
        if fault!='usage':answer['usage'].update(cache_read_input_tokens=0,cache_creation_input_tokens=0)
        return canonical(answer)
    return transport

def test_new_project_pin_read_only_restart_and_no_skip(wizard_runtime):
    root,target,c,h,need,auth=wizard_runtime
    receipt=json.loads((target/'.devpilot/bootstrap-execution.json').read_bytes());assert receipt['pre_code_catalog_selection']['version']=='2.0.0'
    service=c.app.state.application_service;path=service.pre_code_wizard._state_path(target.name);assert not path.exists()
    before={p.relative_to(root).as_posix():sha(p.read_bytes()) for p in (root/'outputs').rglob('*') if p.is_file() and p.suffix not in ('.lock','.db') and not p.name.endswith(('-wal','-shm'))}
    state=status(c,h);assert state['catalog_version']=='2.0.0' and state['current_stage_id']=='discovery' and len(state['stages'])==15
    assert not path.exists()
    from devpilot_core.policy.authoring_budget import AuthoringDenied
    with pytest.raises(AuthoringDenied,match='E_ARTIFACT_BINDING_REQUIRED'):
        ws.scope(service,principal(wizard_runtime),auth.resolve(c.cookies.get(SESSION_COOKIE_NAME),touch=False))
    after={p.relative_to(root).as_posix():sha(p.read_bytes()) for p in (root/'outputs').rglob('*') if p.is_file() and p.suffix not in ('.lock','.db') and not p.name.endswith(('-wal','-shm'))};assert before==after
    assert state['readiness']['planned_stages_total']==5 and not state['readiness']['pre_code_ready']
    post(c,h,'scope',{'mode':'IE_D'},409);post(c,h,'domain-rules',{'mode':'IE_E'},409)
    from devpilot_core.application.pre_code_boundary import load_pre_code_boundary
    assert load_pre_code_boundary(root,target.name)['mandatory_stages_total']==15
    save('NEW_PIN.json',{'receipt_pin':receipt['pre_code_catalog_selection'],'status':state,'GET_state_created':path.exists()})

def test_ordinary_d_five_chain(wizard_runtime,monkeypatch):
    root,target,c,h,need,auth=wizard_runtime;calls=[]
    from devpilot_core.modeling.mock_adapter import MockModelAdapter
    # Explicit synthetic mock capacity in this disposable runtime only; never
    # expand the production catalog or silently bypass router window guards.
    path=root/ws.legacy.CATALOG;catalog=json.loads(path.read_bytes())
    next(m for m in catalog['models'] if m['model_id']=='mock-deterministic-v1')['context_window']['tokens']=16384
    path.write_bytes(canonical(catalog))
    original=MockModelAdapter.generate
    def mock(adapter,request):
        row=ws.profile_row(root);calls.append(row['semantic_type'])
        text='\n'.join('## '+v+'\nPropuesta diagnóstica '+str(i)+'.' for i,v in enumerate(row['required_headings']))
        return replace(original(adapter,request),content=text,metadata={'finish_reason':'MOCK_COMPLETE'})
    monkeypatch.setattr(MockModelAdapter,'generate',mock)
    for stage in FIVE:
        configured=post(c,h,stage,{'mode':'IE_D','e_action':'configure','e_policy':{'sources':source_inputs(c,h,need,'IE_D'),'strategy':'A0'}})['data']['authoring_d']
        result=post(c,h,stage,{'mode':'IE_D'})['data']['authoring_d'];assert result['status']=='RAW_CAPTURED',result
        count=len(calls);assert post(c,h,stage,{'mode':'IE_D'})['data']['authoring_d']['raw']==result['raw'] and len(calls)==count
        rawsha=sha(result['raw'].encode());post(c,h,stage,{'mode':'IE_D','e_action':'transfer','e_binding':result['binding_sha256'],'e_expected_sha256':'0'*64},409)
        post(c,h,stage,{'mode':'IE_D','e_action':'transfer','e_binding':result['binding_sha256'],'e_expected_sha256':rawsha})
        projected=status(c,h);draft=next(s for s in projected['stages'] if s['stage_id']==stage)
        assert draft['status']=='DRAFT' and draft['derivation']['schema']=='IE-D-TRANSFER/1' and not draft['derivation']['owner_approved']
        assert draft['draft_content'].encode()[draft['derivation']['metadata_prefix_bytes']:]==result['raw'].encode()
        assert not (target/draft['relative_path']).exists()
        bound=freeze(c,h,stage);save('families/'+stage+'-D.json',{'result':result,'draft':draft,'writer':bound,'external_calls':0})
    assert len(calls)==5
    projected=status(c,h);assert projected['current_stage_id']=='requirements' and projected['readiness']['mandatory_stages_frozen']==5 and not projected['readiness']['pre_code_ready']

def test_ordinary_e_five_chain_and_shared_cap(wizard_runtime,monkeypatch):
    root,target,c,h,need,auth=wizard_runtime;install_roles(wizard_runtime);calls=[]
    monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls));bindings=[];folders=[]
    for stage in FIVE:
        body=policy(c,h,need);configured=post(c,h,stage,{'mode':'IE_E','e_action':'configure','e_policy':body})['data']['authoring_e']
        assert configured['status']!='READY_E' and calls==[x for x in calls]
        count=len(calls);post(c,h,stage,{'mode':'IE_E','e_binding':configured['binding_sha256']},409);assert len(calls)==count
        configured=authorize_family(wizard_runtime,stage,body,configured);assert configured['status']=='READY_E',configured
        if bindings:post(c,h,stage,{'mode':'IE_E','e_binding':bindings[0]},409)
        result=post(c,h,stage,{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e']
        assert result['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',result
        assert len(calls)==count+2 and not result['result']['adjudication']['professional_full_acceptance']
        bindings.append(configured['binding_sha256']);rawsha=result['result']['fidelity']['raw_sha256']
        again=post(c,h,stage,{'mode':'IE_E','e_binding':bindings[-1]})['data']['authoring_e'];assert len(calls)==count+2 and again['result']==result['result']
        service=c.app.state.application_service;session=auth.resolve(c.cookies.get(SESSION_COOKIE_NAME),touch=False)
        with ws.operation_scope(service,principal(wizard_runtime),session,stage):
            act,db,rpath=ws.paths(root,target.name);folders.append(str(act.parent));before=sha(db.read_bytes())
        status(c,h);assert sha(db.read_bytes())==before
        post(c,h,stage,{'mode':'IE_E','e_action':'review','e_binding':bindings[-1],'e_expected_sha256':rawsha})
        post(c,h,stage,{'mode':'IE_E','e_action':'transfer','e_binding':bindings[-1],'e_expected_sha256':rawsha})
        draft=next(s for s in status(c,h)['stages'] if s['stage_id']==stage);assert draft['derivation']['artifact_key']['semantic_type']==('mvp-scope' if stage=='scope' else stage)
        bound=freeze(c,h,stage);save('families/'+stage+'-E.json',{'projection':result,'draft':draft,'writer':bound,'external_calls':0,'external_charge_usd':0})
    assert len(set(folders))==5 and len(calls)==10
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    ledger=DurableAuthoringBudget(root/'outputs/authoring_e'/target.name/'budget.sqlite',workspace=target.name,cap=5000000,read_only=True)
    view=ledger.view();assert len(view['attempts'])==10 and len({r['cycle'] for r in view['attempts']})==5 and view['held_or_settled_micro_usd']>0
    assert status(c,h)['current_stage_id']=='requirements';save('SHARED_BUDGET.json',{'view':view,'calls_simulated':calls,'bindings':bindings,'folders':folders,'external_charge_usd':0})

@pytest.mark.parametrize('fault',['partial','quote','uncertain','usage'])
def test_ordinary_e_material_transport_negatives(wizard_runtime,monkeypatch,fault):
    root,target,c,h,need,auth=wizard_runtime;install_roles(wizard_runtime);calls=[]
    monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls,fault));body=policy(c,h,need)
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':body})['data']['authoring_e'];configured=authorize_family(wizard_runtime,'discovery',body,configured)
    result=post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e']
    assert result['status']!='E_OPERATIONAL_PILOT_WITH_FINDINGS' and 'transfer' not in result['allowed_actions']
    count=len(calls);post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']},409 if fault!='quote' else 200);assert len(calls)==count
    save('negative-'+fault+'.json',{'projection':result,'calls_simulated':calls,'automatic_retry':False,'external_calls':0})

def relogin(root,auth):
    from devpilot_core.interfaces.api.app import create_app
    c=TestClient(create_app(root,api_token='fixture-only-token',auth_service=auth));origin='http://127.0.0.1:5173'
    r=c.post('/api/v1/auth/login',headers={'origin':origin},json={'username':'fixture.owner','password':PASSWORD});assert r.status_code==200,r.text
    return c,{'origin':origin,'X-DevPilot-CSRF':c.cookies.get('devpilot_csrf')}

def bootstrap_second(root,auth,c,h,target,need,*,legacy=False):
    from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _intake
    payload=_intake(target);payload.update(project_id=target.name,project_name='Segundo proyecto sintético',business_need=need)
    if legacy:
        # Faithful pre-rollout typed-runtime fixture: the server selector had no
        # successor pin. Do not remove a pin from any existing receipt/state.
        from unittest.mock import patch
        from devpilot_core.application.pre_code_catalog import PreCodeCatalog
        original=PreCodeCatalog.pin
        with patch.object(PreCodeCatalog,'pin',lambda self,version:None if version=='2.0.0' else original(self,version)):
            return bootstrap_second(root,auth,c,h,target,need,legacy=False)
    r=c.post('/api/v1/project-entry/dry-run',headers=h,json={'intake':payload});assert r.status_code==200 and r.json()['ok'],r.text
    plan=r.json()['data']['dry_run'];exact={'intake':payload,'expected_plan_hash':plan['plan_hash'],'expected_preimage_hash':plan['preimage_hash']}
    r=c.post('/api/v1/project-entry/execution-approval-request',headers=h,json={**exact,'reason':'Crear segundo workspace exclusivamente de fixture'});assert r.status_code==200,r.text
    aid=r.json()['data']['approval']['approval_id'];assert c.post('/api/v1/approvals/'+aid+'/approve',headers=h,json={'reason':'Aprobar sólo fixture'}).status_code==200
    r=c.post('/api/v1/project-entry/execute',headers=h,json={**exact,'approval_id':aid,'dependency_mode':'defer-network'});assert r.status_code==200 and r.json()['ok'],r.text
    return relogin(root,auth)

def test_two_workspaces_restart_and_legacy_no_pin(wizard_runtime):
    root,target,c,h,need,auth=wizard_runtime
    first=post(c,h,'discovery',{'mode':'IE_D','e_action':'configure','e_policy':{'sources':source_inputs(c,h,need,'IE_D')}})['data']['authoring_d']
    firstpath=root/'outputs/authoring_e'/target.name/'artifacts'/digest({'workspace_id':target.name,'semantic_type':'discovery','stage':'PROBLEM_DISCOVERY','artifact_id':'mip.artifact.phase01.01'})/'d-act.json'
    original=firstpath.read_bytes();binding=sha(original)
    second=target.parent/'second-i42b';c,h=bootstrap_second(root,auth,c,h,second,need)
    assert status(c,h)['workspace_id']==second.name and status(c,h)['current_stage_id']=='discovery'
    post(c,h,'discovery',{'mode':'IE_D','e_action':'configure','e_policy':{'sources':source_inputs(c,h,need,'IE_D')}})
    post(c,h,'discovery',{'mode':'IE_D','e_action':'transfer','e_binding':binding,'e_expected_sha256':'a'*64},409)
    c,h=relogin(root,auth);assert status(c,h)['catalog_version']=='2.0.0'
    assert firstpath.read_bytes()==original
    registry=c.get('/api/v1/project-entry/workspaces',headers=h).json()['data']
    r=c.post('/api/v1/project-entry/workspaces/activate',headers=h,json={'workspace_id':target.name,'expected_epoch':registry['epoch']});assert r.status_code==200,r.text
    c,h=relogin(root,auth);assert status(c,h)['authoring_d']['binding_sha256']==binding
    historic=target.parent/'legacy-i42b';c,h=bootstrap_second(root,auth,c,h,historic,need,legacy=True)
    receipt=json.loads((historic/'.devpilot/bootstrap-execution.json').read_bytes());assert 'pre_code_catalog_selection' not in receipt
    projected=status(c,h);assert projected['catalog_kind']=='LEGACY' and len(projected['stages'])==7 and projected['current_stage_id']=='product-vision'
    c,h=relogin(root,auth);assert status(c,h)['catalog_kind']=='LEGACY'
    save('ISOLATION_AND_LEGACY.json',{'first_workspace':target.name,'second_workspace':second.name,'old_act_unchanged':True,'legacy_projection':projected,'external_calls':0})

@pytest.mark.parametrize('reason',['high','sample_required','experimental','material_uncertainty','calibration_drift'])
def test_profile_mode_never_downgrades_or_inherits_i01(tmp_path,reason):
    from devpilot_core.modeling.authoring_role_binding import mode_policy
    key={'workspace_id':'ws-a','semantic_type':'discovery','stage':'PROBLEM_DISCOVERY','artifact_id':'mip.artifact.phase01.01'}
    descriptor={'artifact_key':key,'binding_sha256':'a'*64};token=ARTIFACT_SCOPE.set(descriptor)
    try:
        old={'q2_scope_decisions':{'ws-a':{'risk':'low'}}}
        assert not mode_policy(tmp_path,'ws-a','SINGLE_PILOT_UNCALIBRATED',old)['execution_authorized']
        decision={'artifact_key':key,'artifact_binding':'a'*64,'risk':'low','expires_at':int(time.time())+300}
        if reason=='high':decision['risk']='high'
        else:decision[reason]=True
        policy={'artifact_scope_decisions':{'ws-a':{digest(key):decision}}}
        effective=mode_policy(tmp_path,'ws-a','SINGLE_PILOT_UNCALIBRATED',policy)
        assert effective['required']=='DUAL' and not effective['allowed'] and not effective['execution_authorized']
    finally:ARTIFACT_SCOPE.reset(token)

def test_read_only_ledger_never_initializes_or_reprices(tmp_path):
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    from devpilot_core.policy.authoring_budget import AuthoringDenied
    path=tmp_path/'budget.sqlite'
    with pytest.raises(AuthoringDenied):DurableAuthoringBudget(path,workspace='ws',cap=200,read_only=True)
    assert not path.exists()
    ledger=DurableAuthoringBudget(path,workspace='ws',cap=200);ledger.reserve('a'*64,'b'*64,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});before=path.read_bytes()
    inspect=DurableAuthoringBudget(path,workspace='ws',cap=200,read_only=True);inspect.view();inspect.job_view('a'*64);inspect.read_attempt('a'*64,'AUTHOR')
    assert path.read_bytes()==before
    with pytest.raises(AuthoringDenied):inspect.cancel('a'*64,actor='Owner',reason='Una inspección no muta el ledger')
    with pytest.raises(AuthoringDenied):DurableAuthoringBudget(path,workspace='ws',cap=201,read_only=True)

@pytest.mark.parametrize('guard',['cap','consent'])
def test_ordinary_e_cap_and_consent_do_not_dispatch(wizard_runtime,monkeypatch,guard):
    root,target,c,h,need,auth=wizard_runtime;install_roles(wizard_runtime);calls=[]
    monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls));body=policy(c,h,need,cap=1 if guard=='cap' else 5000000)
    post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':{**body,'egress_confirmed':False}},409)
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':body})['data']['authoring_e'];configured=authorize_family(wizard_runtime,'discovery',body,configured)
    if guard=='cap':assert configured['status']!='READY_E'
    else:
        assert configured['status']=='READY_E'
        post(c,h,'discovery',{'mode':'IE_E','e_action':'revoke_consent','e_binding':configured['binding_sha256'],'e_operation':{'reason':'Revocación explícita exclusivamente de fixture'}})
    post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']},409)
    assert not calls
    assert not (root/'outputs/authoring_e'/target.name/'budget.sqlite').exists()
    save('negative-'+guard+'.json',{'status':status(c,h)['authoring_e'],'external_calls':0,'ledger_initialized':False})

def test_ordinary_recovery_rejects_cross_cycle_and_retains_shared_hold(wizard_runtime,monkeypatch):
    root,target,c,h,need,auth=wizard_runtime;install_roles(wizard_runtime);calls=[]
    monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    monkeypatch.setattr(authoring_e,'_https_post',e_spy(root,calls));body=policy(c,h,need)
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':body})['data']['authoring_e'];configured=authorize_family(wizard_runtime,'discovery',body,configured)
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    path=root/'outputs/authoring_e'/target.name/'budget.sqlite';ledger=DurableAuthoringBudget(path,workspace=target.name,cap=5000000)
    foreign_cycle='c'*64;foreign_binding='d'*64
    # A synthetic sibling reservation, not an upstream document, grant, receipt,
    # or positive chain candidate. Its hold must count without becoming ours.
    ledger.reserve(foreign_cycle,foreign_binding,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});before=path.read_bytes()
    for action in ('cancel_job','review_uncertainty','reconcile_job'):
        post(c,h,'discovery',{'mode':'IE_E','e_action':action,'e_operation':{'cycle':foreign_cycle,'role':'AUTHOR','reason':'Prueba adversarial de binding cruzado','confirmed':True}},409)
    jobs=post(c,h,'discovery',{'mode':'IE_E','e_action':'jobs'})['data']['operation_result']
    assert jobs['jobs']==[] and jobs['budget']['held_or_settled_micro_usd']==200
    assert path.read_bytes()==before and calls==[]
    c,h=relogin(root,auth);assert status(c,h)['authoring_e']['binding_sha256']==configured['binding_sha256']
    post(c,h,'discovery',{'mode':'IE_E','e_action':'revoke_consent','e_binding':foreign_binding,'e_operation':{'reason':'No revocar otro ciclo por accidente'}},409)
    assert path.read_bytes()==before and calls==[]
    save('CROSS_CYCLE_RECOVERY.json',{'foreign_cycle_visible_as_current':False,'shared_hold_micro_usd':200,'ledger_byte_exact':True,'restart_binding':configured['binding_sha256'],'external_calls':0})
