"""Isolated authenticated operational recovery; simulated transport only."""
import json,time
from datetime import timedelta
from pathlib import Path
from devpilot_core.application import authoring_workspace_e as ws
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_role_binding import provider_kind
from devpilot_core.policy.authoring_budget import canonical,sha
from devpilot_core.interfaces.api.operational_diagnostics import safe_route,emit
from devpilot_core.observability.tracing import TraceContext
from devpilot_core.observability.trace_store import TraceStore
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status,post,freeze,policy,BASE,SETTINGS
from test_ie_int04_i02_b_final import PREF,write_proof,register_operation
from test_ie_int04_i01_e import openai,claude
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import PASSWORD


def test_operational_metadata_no_payload(tmp_path,capsys):
    assert safe_route(BASE+'/stages/discovery/draft')==BASE+'/stages/discovery/draft'
    assert safe_route(BASE+'/stages/a-secret-value/draft') is None
    ctx=TraceContext.start(command='POST '+BASE+'/stages/discovery/draft')
    row={'operation_id':ctx.trace_id,'http':409,'method':'POST','path':BASE+'/stages/discovery/draft','duration_ms':14,'diagnostic_code':'E_SOURCE_SET'}
    emit(tmp_path,ctx,row,persist=True)
    text=capsys.readouterr().out
    assert 'DEVPILOT_OP ' in text and ctx.trace_id in text and 'OP_TELEMETRY_PERSIST_FAILED' not in text
    assert TraceStore(tmp_path).list_events(trace_id=ctx.trace_id)
    assert TraceStore(tmp_path).list_spans(trace_id=ctx.trace_id)
    assert 'E_SOURCE_SET' in (tmp_path/'outputs/traces/events.jsonl').read_text()


def test_expired_session_recover_and_refine(wizard_runtime,monkeypatch):
    root,target,c,h,need,auth=wizard_runtime
    calls=[];old='Propuesta documentada número 0.';new='Propuesta revisada número 0.'
    def spy(identity,body,key):
        wire=json.loads(body);user=wire['input'] if provider_kind(identity)=='openai-responses' else wire['messages'][0]['content'];packet=json.loads(user) if user.startswith('{') else {}
        if 'targets' in packet:
            calls.append('REFINER');assert old in packet['raw'];return openai(json.dumps({'edits':[{'old':old,'new':new}]}))
        if 'alias' not in packet:
            calls.append('AUTHOR');return openai('\n'.join('## '+x+'\nPropuesta documentada número '+str(i)+'.' for i,x in enumerate(ws.profile_row(root)['required_headings'])))
        first=len(calls)==1;calls.append('EVALUATOR_PRIMARY' if first else 'REEVAL_PRIMARY')
        answer={k:packet[k] for k in ('alias','commitment','rubric_version')};answer.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=3 if first and i==0 else 4,severity='HIGH' if first and i==0 else 'NONE',kind='QUOTE',quote=old if first else new,reason='Fixture controlada',finding='Corregir anclaje' if first and i==0 else '') for i,s in enumerate(packet['rubric_slots'])]);wire=json.loads(claude(json.dumps(answer,ensure_ascii=False)));wire['usage'].update(cache_read_input_tokens=0,cache_creation_input_tokens=0);return canonical(wire)
    monkeypatch.setattr(authoring_e,'_https_post',spy);monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b')
    register_operation(c,h,{'workspace_id':target.name,'preferences':PREF})
    for provider in ('openai','anthropic'):
        req=write_proof(root,provider,target.name);rp=root/req['authority_ref'];source=Path(__file__).resolve().parents[1]/'docs/validation'/('IE_I42_ROLE_'+provider.upper()+'.json');proof=json.loads(source.read_bytes());proof.update(workspace_ids=[target.name],expires_at=int(time.time())+7200,roles=['AUTHOR','REFINER'] if provider=='openai' else ['EVALUATOR_PRIMARY','REEVAL_PRIMARY'],note='Synthetic isolated test only; never transfer to runtime');rp.write_bytes(canonical(proof));register_operation(c,h,{'reuse_authority':req})
    token=root/'.devpilot/modeling/token_budget_policy.json';private=token.read_bytes();assert json.loads(private)['scopes']['request']['max_tokens']==8192
    e=status(c,h)['authoring_e'];p=policy(c,h,need);p.pop('cap_micro_usd');p.update(refinement=True,refiner=p['author'])
    clock=auth._now;monkeypatch.setattr(auth,'_now',lambda:clock()+timedelta(minutes=31))
    blocked=c.post(BASE+'/stages/discovery/draft',headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':p,'content':''});assert blocked.status_code==401,blocked.text
    op=blocked.headers['X-DevPilot-Operation-Id'];assert TraceStore(root).list_events(trace_id=op)
    assert not (target/'docs/00_intake/owner-constraints.txt').exists();assert not (root/'outputs/authoring_e'/target.name).exists();assert not calls
    monkeypatch.setattr(auth,'_now',clock)
    login=c.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':h['origin']});assert login.status_code==200,login.text
    h={**h,'X-DevPilot-CSRF':c.cookies.get('devpilot_csrf')};e=status(c,h)['authoring_e'];assert e['status']=='CONFIGURE_E';assert 'owner-constraints' in e['required_sources']
    p=policy(c,h,need);p.pop('cap_micro_usd');p.update(refinement=True,refiner=p['author'])
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'configure','e_policy':p})['data']['authoring_e'];assert not calls;plan=configured['authority_plan'];assert plan['max_refinements']==1 and plan['max_external_dispatches']==4
    post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']},409);assert not calls
    proof={k:v for k,v in plan.items() if k in ('workspace_id','artifact_key','artifact_binding','source_set_sha256','cycle_revision','model_roles','role_binding_fingerprints','source_ids','strategy','max_refinements','max_external_dispatches')}
    proof.update(technical_token_scope='IE-E-SUCCESSOR-BOUNDED/1',schema='IE-ARTIFACT-SINGLE-SCOPE/1',status='ACCEPTED_LIMITED_SCOPE',artifact_type='discovery',risk='low',expires_at=int(time.time())+3600,dual_deferred_explicitly=True,calibration_accepted=False,max_initial_candidates=1,max_cycle_cost_usd='8',note='Synthetic isolated test only; never transfer to runtime')
    ref='docs/validation/fixture-refinement-cycle.json';(root/ref).write_bytes(canonical(proof));register_operation(c,h,{'workspace_id':target.name,'scope_authority_ref':ref})
    configured=post(c,h,'discovery',{'mode':'IE_E','e_action':'reconfigure','e_binding':configured['binding_sha256'],'e_policy':{**p,'sources':{}}})['data']['authoring_e'];assert configured['status']=='READY_E',(configured.get('next_action'),configured.get('preflight_report'))
    assert token.read_bytes()==private
    first=post(c,h,'discovery',{'mode':'IE_E','e_binding':configured['binding_sha256']})['data']['authoring_e']
    assert first['status']=='READY_REFINEMENT_NO_AUTHOR',(first.get('status'),first.get('result',{}).get('diagnostic'),calls)
    assert calls==['AUTHOR','EVALUATOR_PRIMARY'] and first['result']['status']=='E_REFINEMENT_CONFIRM_REQUIRED'
    assert {row['role'] for row in first['budget']['attempts']}=={'AUTHOR','EVALUATOR_PRIMARY'}
    binding=configured['binding_sha256'];confirmation={'confirmed':True,'expected_result_sha256':first['result_sha256'],'expected_phase':first['result']['phase_preview']}
    # A stale double click on initial generation, or a modified forecast, cannot authorize the next phase.
    duplicate=post(c,h,'discovery',{'mode':'IE_E','e_binding':binding})['data']['authoring_e'];assert duplicate['status']=='READY_REFINEMENT_NO_AUTHOR' and len(calls)==2
    post(c,h,'discovery',{'mode':'IE_E','e_binding':binding,'e_operation':{**confirmation,'expected_result_sha256':'0'*64}},409);assert len(calls)==2
    post(c,h,'discovery',{'mode':'IE_E','e_binding':binding,'e_operation':{**confirmation,'expected_phase':{**confirmation['expected_phase'],'refiner_cost_upper_micro_usd':1}}},409);assert len(calls)==2
    outcome=post(c,h,'discovery',{'mode':'IE_E','e_binding':binding,'e_operation':confirmation})['data']['authoring_e'];assert outcome['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',(outcome.get('status'),outcome.get('result',{}).get('diagnostic'),calls)
    rows={row['role']:row for row in outcome['budget']['attempts']};assert rows['REFINER']['cap_micro_usd']==confirmation['expected_phase']['refiner_cost_upper_micro_usd'] and rows['REEVAL_PRIMARY']['cap_micro_usd']<=confirmation['expected_phase']['reeval_cost_ceiling_micro_usd']
    post(c,h,'discovery',{'mode':'IE_E','e_binding':binding,'e_operation':confirmation},409);assert len(calls)==4
    result=outcome['result'];assert calls==['AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY'];assert result['child']==result['raw'].replace(old,new);assert result['delta']['old_q2_reusable'] is False
    assert result['fidelity']['raw_sha256']==sha(result['child'].encode());assert result['child_adjudication']['thresholds_satisfied']
    binding=configured['binding_sha256'];rawsha=result['fidelity']['raw_sha256'];post(c,h,'discovery',{'mode':'IE_E','e_action':'review','e_binding':binding,'e_expected_sha256':rawsha});post(c,h,'discovery',{'mode':'IE_E','e_action':'transfer','e_binding':binding,'e_expected_sha256':rawsha});freeze(c,h,'discovery')
    next_stage=status(c,h);assert next_stage['current_stage_id']=='business-case';assert not next_stage['authoring_e'].get('network_enabled');assert len(calls)==4
    assert token.read_bytes()==private
    events=(root/'outputs/traces/events.jsonl').read_text();assert 'IE_E:configure' in events and 'IE_E:generate' in events and 'AUTH_HUMAN_SESSION_REQUIRED_BLOCK' in events;assert need not in events and 'fixture-spy-a' not in events
