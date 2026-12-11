"""Representative v9: byte-identical private policy/catalogue, native legacy routes.

No workspace_runtime, authorities(), token inflation or alternate commercial route.
Synthetic *parent/technical decisions* are identity-only equivalents, never real
Owner grants. Only the HTTPS transport is a spy in execution tests.
"""
from pathlib import Path
from types import SimpleNamespace
import json,time,shutil,os,copy,subprocess
import pytest
from dataclasses import replace
from fastapi.testclient import TestClient
from devpilot_core.application.auth_service import AuthApplicationService
from devpilot_core.interfaces.api.app import create_app
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_token_scope import REGISTRY
from devpilot_core.policy.authoring_budget import canonical,sha,digest
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _intake,PASSWORD
from test_ie_int04_i01_reintegration_gateway import spy_fixture

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(os.environ.get('I41_V9_SOURCE',r'D:\Projects\DevPilot_Artifacts\I41_RESOLUCION_RUTA_E_v9\I41_RESOLUCION_RUTA_E_v9'))
ORIGIN='http://127.0.0.1:5173';ROUTE='/api/v1/guided-sdlc/pre-code/stages/product-vision/draft'

def evidence(name,data):
    if os.environ.get('I41_TEST_EVIDENCE_DIR'):
        (Path(os.environ['I41_TEST_EVIDENCE_DIR'])/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def install_equivalent_technical(root,parent,path):
    technical=json.loads((SOURCE/'DEC_TECNICA_TOKEN_SCOPE.json').read_bytes())
    technical.update(decision_id='FIXTURE-V9-TECHNICAL-NOT-REAL',workspace_id=parent['workspace_id'],parent_decision_id=parent['decision_id'],parent_sha256=sha(path.read_bytes()),expires_at=parent['expires_at'],fixture_only=True)
    ref='docs/validation/fixture_v9_technical.json';(root/ref).write_bytes(canonical(technical))
    registry={'schema':'IE-E-TOKEN-SCOPE-REGISTRY/1','decisions':[{'parent_ref':str(path.relative_to(root)).replace('\\','/'),'parent_sha256':sha(path.read_bytes()),'technical_ref':ref,'technical_sha256':sha((root/ref).read_bytes()),'access_routes':{'openai':'ie-authoring-openai','anthropic':'ie-authoring-anthropic'}}]}
    (root/REGISTRY).write_bytes(canonical(registry));return technical,registry


def representative_runtime(base,monkeypatch):
    root=base/'s';root.mkdir();parent=base/'w';parent.mkdir();target=parent/'fixture-v9-pv'
    # Only tracked/credited config, schema and template inputs; no corpus copy.
    paths=set(p.decode() for p in subprocess.check_output(['git','-C',str(ROOT),'ls-files','-z']).split(b'\0') if p)
    credited=json.loads((SOURCE/'BASELINE_V8.json').read_bytes())['after']['paths'];paths.update(credited)
    prefixes=('.devpilot/','src/','schemas/','templates/','docs/schemas/','docs/validation/','docs/standards/','docs/07_interfaces/')
    for rel in paths:
        if not rel.startswith(prefixes) or Path(rel).name.startswith('DEC_IE_I41_'):continue
        source=ROOT/rel
        if source.is_file():dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,dest)
    (root/'pyproject.toml').write_bytes((ROOT/'pyproject.toml').read_bytes())
    private='.devpilot/modeling/token_budget_policy.json';catalog=workspace.legacy.CATALOG
    assert (root/private).read_bytes()==(ROOT/private).read_bytes()
    assert (root/catalog).read_bytes()==(ROOT/catalog).read_bytes()
    # Same role/provider/catalogue rows and legacy paths; only scope identity differs.
    policy_path=root/workspace.legacy.POLICY;data=json.loads(policy_path.read_bytes())
    original_data=json.loads((ROOT/workspace.legacy.POLICY).read_bytes())
    assert data['authoring_e_staging']['providers']==original_data['authoring_e_staging']['providers']
    assert not data['authoring_e_staging'].get('role_authorities'), 'Representative case must use native routes'
    parent_proof=json.loads((SOURCE/'DEC_SINGLE_ORIGINAL.json').read_bytes())
    parent_proof.update(decision_id='FIXTURE-V9-SINGLE-NOT-REAL',workspace_id=target.name,expires_at=int(time.time())+7200,fixture_only=True)
    proof_path=root/'docs/validation/fixture_v9_parent.json';proof_path.write_bytes(canonical(parent_proof))
    data['authoring_e_staging']['q2_scope_decisions']={target.name:{'single_scope_adjudication_ref':str(proof_path.relative_to(root)).replace('\\','/'),'single_scope_adjudication_sha256':sha(proof_path.read_bytes())}}
    policy_path.write_bytes(canonical(data))
    monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(parent))
    for name in ['DEVPILOT_IE_I41_E_ACT_SHA256','DEVPILOT_IE_AUTHORING_D_ACT_SHA256','DEVPILOT_IE_INT04_I01_E_PREVIEW','DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH']:monkeypatch.delenv(name,raising=False)
    monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    app=create_app(root,api_token='fixture-only-token',auth_service=AuthApplicationService(root));c=TestClient(app)
    r=c.post('/api/v1/auth/bootstrap/owner',json={'username':'fixture.owner','display_name':'Fixture Owner','password':PASSWORD},headers={'origin':ORIGIN});assert r.status_code==201,r.text
    h={'origin':ORIGIN,'X-DevPilot-CSRF':c.cookies['devpilot_csrf']}
    intake=_intake(target);intake.update(project_id=target.name,project_name='Fixture v9 representativa',business_need='Registrar préstamos y existencias de una biblioteca vecinal.')
    r=c.post('/api/v1/project-entry/dry-run',headers=h,json={'intake':intake});assert r.status_code==200,r.text
    dry=r.json()['data']['dry_run'];exact={'intake':intake,'expected_plan_hash':dry['plan_hash'],'expected_preimage_hash':dry['preimage_hash']}
    r=c.post('/api/v1/project-entry/execution-approval-request',headers=h,json={**exact,'reason':'Disposable v9 representative bootstrap','ttl_minutes':30});assert r.status_code==200,r.text
    aid=r.json()['data']['approval']['approval_id'];assert c.post('/api/v1/approvals/'+aid+'/approve',headers=h,json={'reason':'Disposable bootstrap only'}).status_code==200
    r=c.post('/api/v1/project-entry/execute',headers=h,json={**exact,'approval_id':aid,'dependency_mode':'defer-network'});assert r.status_code==200,r.text
    from devpilot_core.workspace.runtime_project_context import bind_persisted_project_runtime
    assert bind_persisted_project_runtime(root).applied
    c.post('/api/v1/auth/login',headers={'origin':ORIGIN},json={'username':'fixture.owner','password':PASSWORD});h['X-DevPilot-CSRF']=c.cookies['devpilot_csrf']
    return root,target,c,h,parent_proof,proof_path


@pytest.fixture
def representative(tmp_path,monkeypatch):return representative_runtime(tmp_path,monkeypatch)


def configuration(refine=True):
    return {'strategy':'A0','mode':'SINGLE_PILOT_UNCALIBRATED','author':'gpt-6.1-sol','evaluator':'claude-sonnet-5-5','refinement':refine,**({'refiner':'gpt-6.1-sol'} if refine else {}),'cap_micro_usd':2000000,'egress_confirmed':True,'sources':{'business-need':'Registrar préstamos y existencias de una biblioteca vecinal.','project-context':'Biblioteca vecinal, con supervisión del Owner.','owner-constraints':'No automatizar decisiones sensibles.'}}


def configure(c,h,refine=True):
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':configuration(refine)});assert r.status_code==200,r.text
    return r.json()['data']['authoring_e']


@pytest.mark.parametrize('refine',[False,True],ids=['two-native-calls','four-native-calls'])
def test_representative_real_policy_block_ready_and_dispatch(representative,monkeypatch,refine):
    root,target,c,h,parent,path=representative;calls=[]
    monkeypatch.setattr(authoring_e,'_https_post',spy_fixture(root,calls,{'refine':refine}))
    blocked=configure(c,h,refine);assert blocked['status']=='E_PREFLIGHT_BLOCK' and calls==[]
    assert all(not r['allowed'] and r['budget']['scope']=='request' and r['budget']['limit']==8192 for r in blocked['preflight_report']['roles'])
    act,db,result=workspace.paths(root,target.name);original=act.read_bytes();private=(root/'.devpilot/modeling/token_budget_policy.json').read_bytes()
    install_equivalent_technical(root,parent,path)
    ready=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']
    assert ready['status']=='READY_E' and ready['preflight_report']['all_stages_compatible'],json.dumps({k:ready.get(k) for k in ('status','next_action','preflight_report')},ensure_ascii=False)
    assert {r['access_route_id'] for r in ready['preflight_report']['roles']}=={'ie-authoring-openai','ie-authoring-anthropic'}
    assert act.read_bytes()==original and (root/'.devpilot/modeling/token_budget_policy.json').read_bytes()==private==(ROOT/'.devpilot/modeling/token_budget_policy.json').read_bytes()
    assert not db.exists() and calls==[]
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':ready['binding_sha256']});assert r.status_code==200,r.text
    e=r.json()['data']['authoring_e'];assert len(calls)==(4 if refine else 2),calls
    assert all(v['route'] in ('openai','anthropic') for v in calls)
    raw=e['result'].get('child') or e['result']['raw'];digest_raw=sha(raw.encode());assert e['result']['fidelity']['raw_sha256']==digest_raw
    for action in ['review','transfer']:
        r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':action,'e_binding':ready['binding_sha256'],'e_expected_sha256':digest_raw});assert r.status_code==200,r.text
    stage=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['stages'][0]
    assert stage['status']=='DRAFT' and stage['derivation']['schema']=='IE-E-TRANSFER/1'
    assert act.read_bytes()==original and (root/'.devpilot/modeling/token_budget_policy.json').read_bytes()==private
    evidence('REPRESENTATIVE_'+('FOUR' if refine else 'TWO')+'.json',{'policy_sha256':sha(private),'catalogue_sha256':sha((root/workspace.legacy.CATALOG).read_bytes()),'native_provider_rows_unchanged':True,'synthetic_role_authorities':False,'fixture_identity_only':True,'blocked':blocked['preflight_report'],'ready':ready['preflight_report'],'binding_unchanged':act.read_bytes()==original,'calls':calls,'q1':(e['result'].get('child_q1') or e['result']['q1'])['eligible_for_q2'],'q2_rows':len((e['result'].get('child_q2') or e['result']['q2'])['rows']),'fidelity':e['result']['fidelity'],'transfer':'DRAFT','real_egress':0})


def test_focal_negatives_real_policy_no_egress(representative,monkeypatch):
    root,target,c,h,parent,path=representative;calls=[]
    monkeypatch.setattr(authoring_e,'_https_post',lambda *args:calls.append(args) or pytest.fail('Negative must never egress'))
    install_equivalent_technical(root,parent,path);ready=configure(c,h)
    assert ready['status']=='READY_E',ready['next_action']
    act,db,result=workspace.paths(root,target.name);binding=ready['binding_sha256'];act_bytes=act.read_bytes()
    registry_path=root/REGISTRY;registry_bytes=registry_path.read_bytes();registry=json.loads(registry_bytes);technical_path=root/registry['decisions'][0]['technical_ref'];technical_bytes=technical_path.read_bytes()
    cases=[]
    def rejected(name,statuses=('E_PREFLIGHT_BLOCK',)):
        e=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e']
        assert e['status'] in statuses and 'generate' not in e['allowed_actions'],(name,e)
        r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':e.get('binding_sha256',binding)})
        assert r.status_code==409 and not calls,(name,r.text)
        cases.append({'case':name,'status':e['status'],'next_action':e['next_action'],'roles':(e.get('preflight_report') or {}).get('roles',[]),'mutation_status':r.status_code,'egress':len(calls)})
    mutations={
        'wrong_hash':None,
        'expired':lambda x:x.update(expires_at=1),
        'wrong_project':lambda x:x.update(workspace_id='other-workspace'),
        'wrong_strategy':lambda x:x.update(strategy='B0-H'),
        'future_role_tokens_exceeded':lambda x:x['max_output_by_role'].update(REEVAL_PRIMARY=16383),
    }
    for name,mutate in mutations.items():
        proof=json.loads(technical_bytes)
        if mutate:
            mutate(proof);technical_path.write_bytes(canonical(proof));r=copy.deepcopy(registry);r['decisions'][0]['technical_sha256']=sha(technical_path.read_bytes());registry_path.write_bytes(canonical(r))
        else:technical_path.write_bytes(technical_bytes+b' ')
        rejected(name);assert not db.exists() and act.read_bytes()==act_bytes
        technical_path.write_bytes(technical_bytes);registry_path.write_bytes(registry_bytes)
    # A token exception never raises ordinary monetary limits: tighten only
    # these disposable limits to exercise request and joint-cycle enforcement.
    private=root/'.devpilot/modeling/token_budget_policy.json';normal=private.read_bytes()
    for scope,limit in [('request',.01),('artifact',1.)]:
        p=json.loads(normal);p['scopes'][scope]['max_cost_usd']=limit;private.write_bytes(canonical(p))
        rejected('monetary_'+scope)
        assert any(r.get('budget',{}).get('kind')=='USD' and r['budget']['scope']==scope for r in cases[-1]['roles']),cases[-1]
        private.write_bytes(normal)
    # Direct server revalidation with the same authenticated fixture session.
    from devpilot_core.identity.auth_models import SESSION_COOKIE_NAME
    session=c.app.state.auth_service.resolve(c.cookies[SESSION_COOKIE_NAME],touch=False)
    a,_,ctx,auth=workspace.prepare(c.app.state.application_service,session.principal,session)
    for name,bad in [('wrong_model',replace(auth,role_providers=tuple((r,'anthropic' if r=='AUTHOR' else p) for r,p in auth.role_providers))),('wrong_role',replace(auth,role_providers=auth.role_providers+(('EVALUATOR_SECONDARY','anthropic'),)))]:
        with pytest.raises(ValueError) as denied:workspace.legacy.preflight_routes(root,a,ctx,bad)
        assert 'E_SINGLE_' in str(denied.value),str(denied.value)
        cases.append({'case':name,'reason':str(denied.value),'egress':len(calls)})
    from devpilot_core.modeling.authoring_token_scope import effective_budget,token_plan
    roles=dict(auth.role_providers);author,caps=workspace.engine.plan(ctx,strategy=a['strategy'],refinement=a['refinement'],author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],refiner_provider=roles['REFINER'])
    plan=token_plan(root,a,auth,author,caps,context_sha256=sha(ctx.common))
    request=replace(author,output_cap=author.output_cap+1)
    with pytest.raises(ValueError,match='E_TOKEN_SCOPE_ROLE_ENVELOPE_EXCEEDED'):
        effective_budget(root,a,auth,request,plan=plan,access_route_id='ie-authoring-openai',provider_id='openai',model_id='gpt-6.1-sol',input_upper=request.upper())
    cases.append({'case':'actual_payload_tokens_exceeded','reason':'E_TOKEN_SCOPE_ROLE_ENVELOPE_EXCEEDED','egress':len(calls)})
    with pytest.raises(ValueError,match='E_TOKEN_SCOPE_ROUTE_MISMATCH'):
        effective_budget(root,a,auth,author,plan=plan,access_route_id='fixture-alternate-dynamic-route',provider_id='openai',model_id='gpt-6.1-sol',input_upper=author.upper())
    cases.append({'case':'alternate_dynamic_route_not_expanded','reason':'E_TOKEN_SCOPE_ROUTE_MISMATCH','egress':len(calls)})
    with pytest.raises(ValueError,match='E_TOKEN_SCOPE_SOURCE_MISMATCH'):
        token_plan(root,a,replace(auth,source_set_sha256='f'*64),author,caps,context_sha256=sha(ctx.common))
    cases.append({'case':'source_snapshot_mismatch','reason':'E_TOKEN_SCOPE_SOURCE_MISMATCH','egress':len(calls)})
    # Future judge is incompatible while AUTHOR remains compatible. Re-pin
    # through the existing UI API before preflight; no fake authority route.
    cat=root/workspace.legacy.CATALOG;cat_bytes=cat.read_bytes();cat_data=json.loads(cat_bytes)
    next(m for m in cat_data['models'] if m['model_id']=='claude-sonnet-5-5')['context_window']['tokens']=60000;cat.write_bytes(canonical(cat_data))
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'reconfigure','e_binding':binding,'e_policy':{**configuration(),'sources':{}}});assert r.status_code==200,r.text
    incompatible=r.json()['data']['authoring_e'];assert incompatible['status']=='E_PREFLIGHT_BLOCK',incompatible
    rows=incompatible['preflight_report']['roles'];assert next(x for x in rows if x['role']=='AUTHOR')['allowed'] and all(not x['allowed'] for x in rows if x['role'] in ('EVALUATOR_PRIMARY','REEVAL_PRIMARY')),rows
    assert not db.exists() and calls==[]
    cases.append({'case':'future_judge_incompatible_before_author','roles':rows,'egress':len(calls)})
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':incompatible['binding_sha256']});assert r.status_code==409 and calls==[]
    cat.write_bytes(cat_bytes)
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'reconfigure','e_binding':incompatible['binding_sha256'],'e_policy':{**configuration(),'sources':{}}});assert r.status_code==200,r.text
    ready=r.json()['data']['authoring_e'];assert ready['status']=='READY_E';binding=ready['binding_sha256']
    # Original parent key is consumed in the existing ledger, never a child key.
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    ledger=DurableAuthoringBudget(db,workspace=target.name,cap=2000000)
    ledger.reserve('d'*64,binding,caps,limited_authority={'sha256':sha(path.read_bytes()),'max_micro_usd':2000000,'max_dispatches':4})
    rejected('original_parent_consumed_by_another_cycle',('E_PREFLIGHT_BLOCK','AUTHORITY_DRIFT'))
    a,_,ctx,auth=workspace.prepare(c.app.state.application_service,session.principal,session)
    from devpilot_core.modeling.authoring_token_scope import ERoutePreflightDenied
    with pytest.raises(ERoutePreflightDenied) as denied:workspace.legacy.preflight_routes(root,a,ctx,auth)
    assert all(r['reason']=='E_SINGLE_AUTHORITY_CYCLE_CONSUMED' for r in denied.value.report['roles']),denied.value.report
    cases[-1]['roles']=denied.value.report['roles']
    assert (root/'.devpilot/modeling/token_budget_policy.json').read_bytes()==normal and not calls
    evidence('NEGATIVES.json',{'cases':cases,'policy_sha256':sha(normal),'all_zero_egress':calls==[],'real_egress':0,'primary_policy_not_inflated':True})
