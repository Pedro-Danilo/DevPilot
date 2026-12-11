"""Offline I01 boundaries. Fixture identities never register a real provider."""
import json,time
from dataclasses import replace
from collections import Counter
import pytest
from devpilot_core.application import authoring_engine_e as engine,authoring_quality_e as quality,authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e as transport
from devpilot_core.policy.authoring_budget import canonical,digest,sha,AuthoringDenied
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from test_ie_int02_i04_quality import integrated,sandbox

@pytest.fixture
def round_fixture(integrated,tmp_path,monkeypatch):
    ctx,root,*_=integrated;t,p,e=quality.context_parts(ctx)
    # All three model IDs and secrets are explicit offline fixtures. The third
    # identity exists only in monkeypatch and has no network endpoint or grant.
    originals=dict(transport.MODELS)
    monkeypatch.setitem(transport.MODELS,'openai',('fixture-author',*originals['openai'][1:]))
    monkeypatch.setitem(transport.MODELS,'anthropic',('fixture-judge-primary',*originals['anthropic'][1:]))
    monkeypatch.setitem(transport.MODELS,'fixture-secondary',('fixture-judge-secondary','offline.invalid','/never','I41_FIXTURE_KEY',1000000))
    for key in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','I41_FIXTURE_KEY'):monkeypatch.setenv(key,'fixture-only-value')
    auth=transport.EAuthorization(t['key']['workspace_id'],e['source_set_sha256'],'a'*64,(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic'),('EVALUATOR_SECONDARY','fixture-secondary')),int(time.time())+600,'OWNER_AUTHORIZED_WORKSPACE_STAGING',True)
    ledger=DurableAuthoringBudget(tmp_path/'receipts.sqlite',workspace=auth.workspace,cap=5000000)
    raw='\n'.join('## '+heading+'\nPropuesta documentada número '+str(i)+'.' for i,heading in enumerate(p['required_headings']))
    calls=[];packets={};settings={'refine':False,'secondary_score':4,'invalid_secondary':False}
    def wire(provider,body,key):
        d=json.loads(body);user=d['input'] if provider=='openai' else d['messages'][0]['content']
        packet=json.loads(user) if user.startswith('{') else {}
        if 'alias' in packet:
            role=('REEVAL_' if 'revisada' in packet['raw'] else 'EVALUATOR_')+('SECONDARY' if provider=='fixture-secondary' else 'PRIMARY')
            packets[role]=packet
            rows=[dict(slot=s,score=settings['secondary_score'] if provider=='fixture-secondary' else 4,severity='NONE',kind='QUOTE',quote='Propuesta '+('revisada' if 'revisada' in packet['raw'] else 'documentada')+' número 0.',reason='Fixture only',finding='') for s in packet['rubric_slots']]
            if settings['refine'] and not role.startswith('REEVAL'):
                rows[0].update(score=3,severity='HIGH',finding='Fixture content issue')
            result={k:packet[k] for k in ('alias','commitment','rubric_version')}
            result.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=rows)
            text='invalid-json' if provider=='fixture-secondary' and settings['invalid_secondary'] else json.dumps(result,ensure_ascii=False)
        elif 'targets' in packet:
            role='REFINER';text=json.dumps({'edits':[{'old':'Propuesta documentada número 0.','new':'Propuesta revisada número 0.'}]})
        else:role='AUTHOR';text=raw
        calls.append(role)
        if provider=='openai':
            return canonical({'model':transport.MODELS[provider][0],'status':'completed','service_tier':'default','output':[{'type':'message','content':[{'type':'output_text','text':text}]}],'usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':0,'cache_write_tokens':0}}})
        return canonical({'model':transport.MODELS[provider][0],'stop_reason':'end_turn','content':[{'type':'text','text':text}],'usage':{'input_tokens':100,'output_tokens':20}})
    return ctx,root,auth,ledger,calls,packets,settings,wire

@pytest.mark.parametrize('strategy',['A0','B0-H'])
def test_dual_common_engine(round_fixture,strategy):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture
    r=engine.run(ctx,ledger,auth,root=root,strategy=strategy,post=wire)
    assert r['status']=='TEST_ONLY_E_DUAL_QUALITY_ACCEPTED',r
    assert calls==['AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY']
    assert len({p['commitment'] for p in packets.values()})==2
    assert all('author' not in p and 'reports' not in p and 'score' not in p for p in packets.values())
    assert not r['adjudication']['unblinded'] and not r['professional_full_acceptance']
    assert engine.run(ctx,ledger,auth,root=root,strategy=strategy,post=wire)['status']==r['status']
    assert len(calls)==3

@pytest.mark.parametrize('boundary',['AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REFINER','REEVAL_PRIMARY','REEVAL_SECONDARY'])
def test_restart_after_every_received_boundary(round_fixture,monkeypatch,boundary):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture;settings['refine']=True
    auth=replace(auth,role_providers=auth.role_providers+(('REFINER','openai'),('REEVAL_PRIMARY','anthropic'),('REEVAL_SECONDARY','fixture-secondary')))
    record=ledger.record;tripped=[]
    def crash(cycle,role,*a,**kw):
        record(cycle,role,*a,**kw)
        if role==boundary and not tripped:tripped.append(role);raise SystemExit('fixture crash after durable receipt')
    monkeypatch.setattr(ledger,'record',crash)
    with pytest.raises(SystemExit):engine.run(ctx,ledger,auth,root=root,refinement=True,post=wire)
    reopened=DurableAuthoringBudget(ledger.path,workspace=auth.workspace,cap=ledger.cap)
    r=engine.run(ctx,reopened,auth,root=root,refinement=True,post=wire,reuse_author=True)
    assert r['status']=='TEST_ONLY_E_DUAL_QUALITY_ACCEPTED',r
    assert Counter(calls)==Counter({role:1 for role,_ in auth.role_providers})
    assert r['delta']['old_q2_reusable'] is False

@pytest.mark.parametrize('mode',['same-model','missing-judge','insufficient-reserve'])
def test_dual_denied_before_author(round_fixture,mode):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture
    if mode=='same-model':auth=replace(auth,role_providers=(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic'),('EVALUATOR_SECONDARY','anthropic')))
    if mode=='missing-judge':auth=replace(auth,role_providers=auth.role_providers[:2])
    if mode=='insufficient-reserve':ledger=DurableAuthoringBudget(ledger.path.with_name('small.sqlite'),workspace=auth.workspace,cap=100)
    with pytest.raises(AuthoringDenied):engine.run(ctx,ledger,auth,root=root,mode='DUAL',post=wire)
    assert not calls and not ledger.view()['attempts']

def test_invalid_secondary_never_selects_primary(round_fixture):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture;settings['invalid_secondary']=True
    r=engine.run(ctx,ledger,auth,root=root,post=wire)
    assert r['status']=='TEST_ONLY_E_REVIEW_OR_RECONCILIATION_REQUIRED' and 'adjudication' not in r
    assert r['reports']['EVALUATOR_PRIMARY']['raw_sha256']==sha(r['raw'].encode())
    engine.run(ctx,ledger,auth,root=root,post=wire)
    assert len(calls)==3

def test_disagreement_no_favorable_score(round_fixture):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture;settings['secondary_score']=2
    r=engine.run(ctx,ledger,auth,root=root,post=wire)
    assert r['status']=='TEST_ONLY_REVIEW_REQUIRED'
    assert not r['adjudication']['thresholds_satisfied'] and r['adjudication']['discrepancies']
    assert not r['adjudication']['unblinded']

def test_lost_final_projection_after_expiry_replays_without_calls(round_fixture):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture
    first=engine.run(ctx,ledger,auth,root=root,post=wire)
    recovered=engine.run(ctx,DurableAuthoringBudget(ledger.path,workspace=auth.workspace,cap=ledger.cap),replace(auth,expires_at=1),root=root,post=wire,reuse_author=True)
    assert recovered['status']==first['status'] and recovered['raw']==first['raw'] and len(calls)==3

def test_intent_without_receipt_never_retries(round_fixture):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture
    request,caps=engine.plan(ctx,mode='DUAL',secondary_provider='fixture-secondary')
    cycle=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':sha(ctx.common),'strategy':'A0','refinement':False,'caps':caps})
    ledger.reserve(cycle,auth.binding_sha256,caps)
    ledger.claim(cycle,'AUTHOR',transport.request_fingerprint(request,auth),request.cap(),binding=auth.binding_sha256)
    r=engine.run(ctx,ledger,auth,root=root,post=wire)
    assert not calls and r['status']=='TEST_ONLY_E_REVIEW_OR_RECONCILIATION_REQUIRED'
    assert ledger.read_attempt(cycle,'AUTHOR')['status']=='INTENT'

def test_loopback_allowed_external_egress_denied():
    import socket
    with pytest.raises(RuntimeError,match='I41_TEST_EXTERNAL_EGRESS_DENIED'):socket.create_connection(('203.0.113.1',443),timeout=.1)
    left,right=socket.socketpair()
    try:left.send(b'fixture');assert right.recv(7)==b'fixture'
    finally:left.close();right.close()

@pytest.mark.parametrize('stage',['Q1','Q2_PRIMARY','Q2_SECONDARY','REFINEMENT_DELTA','CHILD_Q1','CHILD_Q2_PRIMARY','CHILD_Q2_SECONDARY','ADJUDICATION','CHILD_ADJUDICATION'])
def test_restart_at_pure_derivation_boundaries(round_fixture,monkeypatch,stage):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture;settings['refine']=True
    auth=replace(auth,role_providers=auth.role_providers+(('REFINER','openai'),('REEVAL_PRIMARY','anthropic'),('REEVAL_SECONDARY','fixture-secondary')))
    checkpoint=ledger.checkpoint;crashed=[]
    def crash(cycle,current,payload):
        checkpoint(cycle,current,payload)
        if current==stage and not crashed:crashed.append(current);raise SystemExit('fixture derivation crash')
    monkeypatch.setattr(ledger,'checkpoint',crash)
    with pytest.raises(SystemExit):engine.run(ctx,ledger,auth,root=root,refinement=True,post=wire)
    reopened=DurableAuthoringBudget(ledger.path,workspace=auth.workspace,cap=ledger.cap)
    r=engine.run(ctx,reopened,auth,root=root,refinement=True,post=wire,reuse_author=True)
    assert r['status']=='TEST_ONLY_E_DUAL_QUALITY_ACCEPTED',r
    assert Counter(calls)==Counter({role:1 for role,_ in auth.role_providers})
    v=reopened.job_view(r['cycle']);assert v['pins']['context_sha256']==sha(ctx.common)
    assert len(v['checkpoints'])==9
    with pytest.raises(AuthoringDenied,match='E_JOB_SNAPSHOT_DRIFT'):reopened.pin_job(r['cycle'],v['pins']|{'source_set_sha256':'f'*64})

def test_expired_grant_stops_only_undispatched_stage(round_fixture,monkeypatch):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture
    record=ledger.record
    def crash(cycle,role,*a,**kw):
        record(cycle,role,*a,**kw)
        if role=='AUTHOR':raise SystemExit('fixture crash')
    monkeypatch.setattr(ledger,'record',crash)
    with pytest.raises(SystemExit):engine.run(ctx,ledger,auth,root=root,post=wire)
    reopened=DurableAuthoringBudget(ledger.path,workspace=auth.workspace,cap=ledger.cap)
    r=engine.run(ctx,reopened,replace(auth,expires_at=1),root=root,post=wire,reuse_author=True)
    assert calls==['AUTHOR'] and r['status']=='TEST_ONLY_E_REVIEW_OR_RECONCILIATION_REQUIRED'
    assert reopened.read_attempt(r['cycle'],'EVALUATOR_PRIMARY')['status']=='RESERVED'

def test_native_query_recovers_settled_q2_without_projection(round_fixture):
    ctx,root,auth,ledger,calls,packets,settings,wire=round_fixture
    auth=replace(auth,role_providers=auth.role_providers[:2])
    r=engine.run(ctx,ledger,auth,root=root,post=wire)
    a={'strategy':'A0','refinement':False,'mode':'SINGLE_PILOT_UNCALIBRATED'}
    assert workspace.resumable_job(root,a,ctx,auth,ledger,None)==r['cycle']
    assert workspace.resumable_q2(root,a,ctx,auth,ledger,None) is None
    assert calls==['AUTHOR','EVALUATOR_PRIMARY']

def test_scoped_refinement_low_score_and_critical_stop():
    row={'score':3,'severity':'NONE','kind':'QUOTE','byte_start':0,'quote':'Literal'}
    assert quality.refinement_targets({'rows':[row]})==[row]
    assert quality.refinement_targets({'rows':[row,row|{'severity':'CRITICAL'}]})==[]
