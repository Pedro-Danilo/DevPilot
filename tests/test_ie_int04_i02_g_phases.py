"""Offline transport/SQLite tests, not professional evidence."""
import json,time,pytest
from test_ie_int04_i01_e import integrated,sandbox,ROOT,openai,claude,H,C,EAuthorization,DurableAuthoringBudget,engine,q
from test_ie_int04_i02_context_capacity import sized_document

@pytest.mark.parametrize("scenario",["repair","crash","uncertain","cancel","expiry","pass","crash_author","crash_q2","crash_reeval"])
def test_phased_cycle(integrated,tmp_path,monkeypatch,scenario):
    ctx,root,*_=integrated;t,p,e=q.context_parts(ctx);w=t['key']['workspace_id'];a=EAuthorization(w,e['source_set_sha256'],H,(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic'),('REFINER','openai'),('REEVAL_PRIMARY','anthropic')),int(time.time())+300,'OWNER_AUTHORIZED_B_STAGING',True)
    l=DurableAuthoringBudget(tmp_path/'ref.db',workspace=w,cap=3000000);calls=[];monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    raw=sized_document(p['required_headings'],21504);old='Propuesta controlada 0.';new='Propuesta revisada 0.'
    def post(provider,body,key):
        calls.append(provider);d=json.loads(body)
        if len(calls)==1:return openai(raw)
        if len(calls)==3 and scenario=='uncertain':raise TimeoutError('simulated')
        if len(calls)==3:return openai(json.dumps({'edits':[{'old':old,'new':new}]}))
        packet=json.loads(d['messages'][0]['content']);res={k:packet[k] for k in ('alias','commitment','rubric_version')};res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=3 if i==0 and len(calls)==2 and scenario!='pass' else 4,severity='HIGH' if i==0 and len(calls)==2 and scenario!='pass' else 'NONE',kind='QUOTE',quote=old if len(calls)==2 else new,reason='Fixture',finding='Issue' if i==0 and len(calls)==2 and scenario!='pass' else '') for i,s in enumerate(packet['rubric_slots'])]);return claude(json.dumps(res,ensure_ascii=False))
    def run(confirm=False,replay=False):return engine.run(ctx,l,a,root=ROOT,strategy='A0',refinement=True,phased=True,phase_grant={'sha256':C,'max_micro_usd':2000000,'max_dispatches':4},continue_refinement=confirm,post=post,replay_only=replay)
    if scenario in ('crash_author','crash_q2'):
        stage_to_crash='Q1' if scenario=='crash_author' else 'Q2_PRIMARY'
        original=l.checkpoint
        def crash_initial(c,stage,payload):
            if stage==stage_to_crash:raise RuntimeError('projection interrupted after receipt')
            return original(c,stage,payload)
        monkeypatch.setattr(l,'checkpoint',crash_initial)
        with pytest.raises(RuntimeError):run()
        assert len(calls)==(1 if scenario=='crash_author' else 2)
        l=DurableAuthoringBudget(tmp_path/'ref.db',workspace=w,cap=3000000)
    first=run();cycle=first['cycle'];assert calls==['openai','anthropic'],first
    assert {r['role'] for r in l.view(cycle)['attempts']}=={'AUTHOR','EVALUATOR_PRIMARY'}
    if scenario=='pass':
        assert first['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS',first
        from dataclasses import replace
        a=replace(a,expires_at=int(time.time())-1)
        assert run(replay=True)['status']==first['status'] and len(calls)==2;return
    assert first['status']=='E_REFINEMENT_CONFIRM_REQUIRED',first
    l=DurableAuthoringBudget(tmp_path/'ref.db',workspace=w,cap=3000000)
    assert run()['phase_preview']==first['phase_preview'] and len(calls)==2
    if scenario=='cancel':
        l.cancel(cycle,actor='owner',reason='fixture cancellation');r=run(True);assert 'REVIEW' in r['status'] and len(calls)==2;return
    if scenario=='expiry':
        from dataclasses import replace
        a=replace(a,expires_at=int(time.time())-1);r=run(True);assert 'REVIEW' in r['status'] and len(calls)==2;return
    if scenario in ('crash','crash_reeval'):
        stage_to_crash='REFINEMENT_DELTA' if scenario=='crash' else 'CHILD_Q2_PRIMARY'
        original=l.checkpoint
        def crash(c,stage,payload):
            if stage==stage_to_crash:raise RuntimeError('projection interrupted after durable response')
            return original(c,stage,payload)
        monkeypatch.setattr(l,'checkpoint',crash)
        with pytest.raises(RuntimeError):run(True)
        assert len(calls)==(3 if scenario=='crash' else 4)
        l=DurableAuthoringBudget(tmp_path/'ref.db',workspace=w,cap=3000000)
    result=run(True)
    if scenario=='uncertain':
        assert 'TRANSPORT_BLOCK' in result['status'] and len(calls)==3
        assert l.read_attempt(cycle,'REFINER')['status']=='UNCERTAIN'
        run(True);assert len(calls)==3;return
    assert result['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS',result
    assert calls==['openai','anthropic','openai','anthropic'];assert result['child']==raw.replace(old,new) and not result['delta']['old_q2_reusable']
    rows={r['role']:r for r in l.view(cycle)['attempts']};state=l.phase_state(cycle)
    assert all(rows[k]['cap_micro_usd']==state['PHASE_REQUEST_'+k]['cost_upper_micro_usd'] for k in ('REFINER','REEVAL_PRIMARY'))
    assert run(True)['child']==result['child'] and len(calls)==4


def test_phase_ledger_atomic_guards(tmp_path):
    from devpilot_core.policy.authoring_budget import AuthoringDenied,canonical,digest
    from concurrent.futures import ThreadPoolExecutor
    l=DurableAuthoringBudget(tmp_path/'guards.db',workspace='w',cap=400)
    caps={'AUTHOR':100,'EVALUATOR_PRIMARY':100,'REFINER':100,'REEVAL_PRIMARY':100}
    grant={'sha256':H,'max_micro_usd':400,'max_dispatches':4}
    l.reserve(C,H,{k:caps[k] for k in ('AUTHOR','EVALUATOR_PRIMARY')},limited_authority=grant,phase_caps=caps)
    def reserve(role,request='c'*64,cost=100,tokens=1000):return l.reserve_phase_request(C,binding=H,role=role,request=request,input_upper=10,output_upper=10,cost=cost,token_limit=tokens)
    for role in ('AUTHOR','EVALUATOR_PRIMARY'):
        reserve(role);l.claim(C,role,'c'*64,100,binding=H);l.record(C,role,'c'*64,cost=80,raw=b'wire',receipt=canonical({'raw_sha256':H}))
    with pytest.raises(AuthoringDenied,match='E_PHASE_CONFIRM_REQUIRED'):reserve('REFINER')
    verdict={'status':'repair'};l.checkpoint(C,'ADJUDICATION',verdict)
    with pytest.raises(AuthoringDenied,match='E_PHASE_RAW_DRIFT'):l.confirm_refinement(C,binding=H,raw_sha256=C,adjudication_sha256=digest(verdict),refiner_request_sha256='c'*64)
    l.confirm_refinement(C,binding=H,raw_sha256=H,adjudication_sha256=digest(verdict),refiner_request_sha256='c'*64)
    with pytest.raises(AuthoringDenied,match='E_PHASE_CONFIRM_REQUEST_DRIFT'):reserve('REFINER',request='d'*64)
    with pytest.raises(AuthoringDenied,match='E_PHASE_COST_RESERVE'):reserve('REFINER',cost=101)
    with pytest.raises(AuthoringDenied,match='E_PHASE_AGGREGATE_TOKEN_CAP'):reserve('REFINER',tokens=50)
    with ThreadPoolExecutor(2) as ex:assert sorted(ex.map(lambda _:reserve('REFINER'),range(2)))==[False,True]
    with pytest.raises(AuthoringDenied,match='E_PHASE_CLAIM_DRIFT'):l.claim(C,'REFINER','d'*64,100,binding=H)
    l.claim(C,'REFINER','c'*64,100,binding=H)
    with pytest.raises(AuthoringDenied):l.claim(C,'REFINER','c'*64,100,binding=H)
    with pytest.raises(AuthoringDenied,match='E_PHASE_PARENT_NOT_SETTLED'):reserve('REEVAL_PRIMARY')
    assert len(l.view(C)['attempts'])==3
