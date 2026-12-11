import json
import pytest
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.policy.authoring_budget import sha,digest
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget

def operation(c,h,action,data=None,binding=''):
    return c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':action,'e_operation':data or {},'e_binding':binding})

def policy():return {'strategy':'A0','mode':'SINGLE_PILOT_UNCALIBRATED','author':'gpt-6.1-sol','evaluator':'claude-sonnet-5-5','refinement':False,'cap_micro_usd':3000000,'sources':{'business-need':'Registrar préstamos y existencias.','project-context':'Biblioteca de barrio.','owner-constraints':'No automatizar decisiones sensibles.'},'egress_confirmed':True}

def test_source_successor_preview_confirm_stale_and_policy_invalidation(workspace_runtime):
    root,target,c,h=workspace_runtime
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':policy()});assert r.status_code==200,r.text
    binding=r.json()['data']['authoring_e']['binding_sha256']
    r=operation(c,h,'source_history');assert r.status_code==200,r.text
    current=r.json()['data']['operation_result'];old=(target/current['source_ref']).read_bytes()
    body={'source_id':'business-need','expected_sequence':current['sequence'],'expected_sha256':current['sha256'],'text':'Registrar préstamos y existencias de la biblioteca.','reason':'Corrección explícita de la necesidad de negocio.'}
    assert operation(c,h,'source_preview',{**body,'text':current['text']}).status_code==409
    assert operation(c,h,'source_preview',{**body,'expected_sha256':'f'*64}).status_code==409
    r=operation(c,h,'source_preview',body);assert r.status_code==200,r.text
    preview=r.json()['data']['operation_result'];assert preview['diff'] and (target/current['source_ref']).read_bytes()==old
    assert operation(c,{'origin':h['origin']},'source_activate',body).status_code==403
    assert operation(c,h,'source_activate',{**body,'confirmed':True,'proposal_sha256':'f'*64}).status_code==409
    r=operation(c,h,'source_activate',{**body,'confirmed':True,'proposal_sha256':preview['proposal_sha256']});assert r.status_code==200,r.text
    new=r.json()['data']['operation_result'];assert (target/new['source_ref']).read_bytes()==body['text'].encode()
    assert (target/current['source_ref']).read_bytes()==old
    assert operation(c,h,'source_activate',{**body,'confirmed':True,'proposal_sha256':preview['proposal_sha256']}).status_code==409
    assert c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':binding}).status_code==409
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e'];assert p['status']=='SOURCE_CHANGED',p
    replacement=policy();replacement['sources']={}
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'reconfigure','e_binding':binding,'e_policy':replacement});assert r.status_code==200,r.text
    assert r.json()['data']['authoring_e']['binding_sha256']!=binding
    assert r.json()['data']['authoring_e']['source_set_sha256']

def test_consent_revocation_is_durable_and_denies_dispatch(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':policy()});assert r.status_code==200,r.text
    binding=r.json()['data']['authoring_e']['binding_sha256']
    calls=[]
    from devpilot_core.modeling import authoring_e
    monkeypatch.setattr(authoring_e,'_https_post',lambda *a:calls.append(a))
    r=operation(c,h,'revoke_consent',{'reason':'Revocación explícita de autorización de egreso.'},binding);assert r.status_code==200,r.text
    assert operation(c,h,'revoke_consent',{'reason':'Revocación explícita de autorización de egreso.'},binding).status_code==200
    assert c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':binding}).status_code==409
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e'];assert p['status']=='CONSENT_REVOKED' and not p['network_enabled'],p
    assert calls==[]

def test_cancel_preserves_intent_and_received_cost_and_migrates(tmp_path):
    db=tmp_path/'budget.sqlite';ledger=DurableAuthoringBudget(db,workspace='w',cap=1000)
    cycle=digest('cycle');binding=digest('binding');request=digest('request')
    ledger.reserve(cycle,binding,{'AUTHOR':100,'EVALUATOR_PRIMARY':200})
    ledger.claim(cycle,'AUTHOR',request,100,binding=binding)
    assert ledger.cancel(cycle,actor='owner',reason='Cancelación explícita de etapas futuras.')
    assert not ledger.cancel(cycle,actor='owner',reason='Cancelación explícita de etapas futuras.')
    view=ledger.view();assert view['held_or_settled_micro_usd']==100
    assert {r['role']:r['status'] for r in view['attempts']}=={'AUTHOR':'INTENT','EVALUATOR_PRIMARY':'RELEASED'}
    with pytest.raises(ValueError):ledger.claim(cycle,'EVALUATOR_PRIMARY',request,100,binding=binding)
    ledger.record(cycle,'AUTHOR',request,cost=30,raw=b'raw',receipt=b'receipt')
    assert ledger.view()['held_or_settled_micro_usd']==30 and ledger.job_view(cycle)['cancelled']
    # Existing schema migration preserves all attempts and produces a real SQLite backup.
    import sqlite3
    with sqlite3.connect(db) as con:con.execute('DROP TABLE job_controls')
    again=DurableAuthoringBudget(db,workspace='w',cap=1000)
    assert again.view()['held_or_settled_micro_usd']==30
    with sqlite3.connect(str(db)+'.pre-controls.bak') as con:assert con.execute('SELECT COUNT(*) FROM attempts').fetchone()[0]==2

def test_unknown_review_retains_hold_and_never_creates_receipt(tmp_path):
    ledger=DurableAuthoringBudget(tmp_path/'budget.sqlite',workspace='w',cap=1000)
    cy=digest('cycle');bi=digest('binding');req=digest('request');ledger.reserve(cy,bi,{'AUTHOR':100,'EVALUATOR_PRIMARY':200});ledger.claim(cy,'AUTHOR',req,100,binding=bi)
    event=ledger.review_uncertainty(cy,role='AUTHOR',actor='owner',reason='Sin evidencia de respuesta; mantener reserva.',expected_request=req)
    assert event['hold_retained'] and not event['settled']
    assert ledger.view()['held_or_settled_micro_usd']==300 and ledger.read_attempt(cy,'AUTHOR')['raw'] is None

def test_native_dual_uses_same_endpoint_and_three_fixture_models(workspace_runtime,monkeypatch):
    from copy import deepcopy
    from devpilot_core.modeling import authoring_e
    from devpilot_core.application import authoring_runtime_e as runtime
    from test_ie_int04_i01_e import openai,claude
    root,target,c,h=workspace_runtime
    monkeypatch.setitem(authoring_e.MODELS,'fixture-secondary',('fixture-secondary-model','offline.invalid','/never','I41_FIXTURE_KEY',1000000))
    monkeypatch.setenv('I41_FIXTURE_KEY','fixture-only-key')
    p=root/runtime.POLICY;policy_rows=json.loads(p.read_bytes());third=deepcopy(policy_rows['authoring_e_staging']['providers']['anthropic'])
    third.update(model='fixture-secondary-model',endpoint='https://offline.invalid/never',access_route='fixture-secondary-route',roles=['EVALUATOR_SECONDARY','REEVAL_SECONDARY'])
    policy_rows['authoring_e_staging']['providers']['fixture-secondary']=third;p.write_text(json.dumps(policy_rows),encoding='utf-8')
    p=root/'.devpilot/modeling/model_capability_catalog.json';catalog=json.loads(p.read_bytes())
    model=deepcopy(next(x for x in catalog['models'] if x['model_id']=='claude-sonnet-5-5'));model.update(model_id='fixture-secondary-model',provider_id='fixture-secondary');catalog['models'].append(model)
    provider=deepcopy(next(x for x in catalog['providers'] if x['provider_id']=='anthropic'));provider['provider_id']='fixture-secondary';catalog['providers'].append(provider)
    route=deepcopy(next(x for x in catalog['access_routes'] if x['model_id']=='claude-sonnet-5-5'));route.update(access_route_id='fixture-secondary-route',model_id='fixture-secondary-model',provider_id='fixture-secondary');catalog['access_routes'].append(route)
    p.write_text(json.dumps(catalog),encoding='utf-8')
    profile=workspace.profile_row(root);raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(profile['required_headings']))
    calls=[];packets=[]
    def spy(provider,body,key):
        calls.append(provider)
        if provider=='openai':return openai(raw)
        packet=json.loads(json.loads(body)['messages'][0]['content']);packets.append(packet)
        res={k:packet[k] for k in ('alias','commitment','rubric_version')}
        res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta documentada número 0.',reason='Fixture únicamente',finding='') for s in packet['rubric_slots']])
        wire=json.loads(claude(json.dumps(res,ensure_ascii=False)));wire['model']=authoring_e.MODELS[provider][0]
        return json.dumps(wire,ensure_ascii=False).encode()
    monkeypatch.setattr(authoring_e,'_https_post',spy)
    p=policy();p.update(mode='DUAL',secondary_evaluator='fixture-secondary-model')
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':p});assert r.status_code==200,r.text
    projection=r.json()['data']['authoring_e'];assert projection['status']=='READY_E',projection
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':projection['binding_sha256']});assert r.status_code==200,r.text
    assert calls==['openai','anthropic','fixture-secondary'],r.text
    assert len({x['commitment'] for x in packets})==2 and all('reports' not in x and 'score' not in x and 'author' not in x for x in packets)
    assert r.json()['data']['authoring_e']['mode']=='DUAL'

def test_pre_code_header_before_first_draft_is_authoritative_without_write(workspace_runtime):
    from devpilot_core.application.pre_code_boundary import load_pre_code_boundary,PRE_CODE_STATE_ROOT
    root,target,c,h=workspace_runtime;ws=target.name
    state=root/PRE_CODE_STATE_ROOT/ws/'state.json'
    assert not state.exists()
    projection=load_pre_code_boundary(root,ws)
    assert projection['available'] and projection['server_authoritative'] and projection['current_stage_id']=='product-vision'
    assert projection['statuses']['product-vision']=='MISSING' and not state.exists()

def test_revoke_after_author_response_prevents_next_role_and_keeps_receipt(workspace_runtime,monkeypatch):
    from devpilot_core.modeling import authoring_e
    from test_ie_int04_i01_e import openai
    root,target,c,h=workspace_runtime
    from devpilot_core.application.historical_authoring_import import verify_export
    empty=operation(c,h,'jobs');assert empty.status_code==200,empty.text
    assert verify_export(empty.json()['data']['operation_result'])
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':policy()});assert r.status_code==200,r.text
    binding=r.json()['data']['authoring_e']['binding_sha256'];calls=[]
    raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(workspace.profile_row(root)['required_headings']))
    def spy(provider,body,key):
        calls.append(provider)
        r=operation(c,h,'revoke_consent',{'reason':'Revocar durante respuesta en curso del fixture.'},binding)
        assert r.status_code==200,r.text
        return openai(raw)
    monkeypatch.setattr(authoring_e,'_https_post',spy)
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':binding});assert r.status_code==200,r.text
    assert calls==['openai']
    jobs=operation(c,h,'jobs').json()['data']['operation_result']['jobs'];attempts={a['role']:a for a in jobs[0]['attempts']}
    assert attempts['AUTHOR']['status']=='SETTLED' and attempts['AUTHOR']['receipt_sha256']
    assert attempts['EVALUATOR_PRIMARY']['status']=='RESERVED' and attempts['EVALUATOR_PRIMARY']['request_sha256'] is None

def test_source_pointer_failure_is_recoverable_without_overwriting_original(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime
    current=operation(c,h,'source_history').json()['data']['operation_result']
    body={'source_id':'business-need','expected_sequence':current['sequence'],'expected_sha256':current['sha256'],'text':'Necesidad corregida del proyecto fixture.','reason':'Corrección confirmada para probar recuperación.'}
    preview=operation(c,h,'source_preview',body).json()['data']['operation_result']
    payload={**body,'confirmed':True,'proposal_sha256':preview['proposal_sha256']}
    from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
    original=WorkspaceEngineeringStateRepository.save
    def fail(*a,**kw):raise OSError('fixture pointer commit failure')
    monkeypatch.setattr(WorkspaceEngineeringStateRepository,'save',fail)
    assert operation(c,h,'source_activate',payload).status_code==409
    after=operation(c,h,'source_history').json()['data']['operation_result'];assert after['sha256']==current['sha256'] and after['sequence']==current['sequence']
    monkeypatch.setattr(WorkspaceEngineeringStateRepository,'save',original)
    assert operation(c,h,'source_activate',payload).status_code==200
