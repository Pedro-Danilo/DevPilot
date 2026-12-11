import json,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pytest
from devpilot_core.policy.authoring_budget import AuthoringDenied,sha,digest,canonical
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.modeling.authoring_e import EAuthorization,ERequest,parse_response,dispatch_e
from devpilot_core.application import authoring_engine_e as engine,authoring_quality_e as q
from test_ie_int02_i04_quality import integrated,sandbox
ROOT=Path(__file__).resolve().parents[1]
H='a'*64
C='b'*64
R='c'*64

def ledger(tmp_path,cap=1000000):return DurableAuthoringBudget(tmp_path/'e.db',workspace='w',cap=cap)
def test_budget_restart(tmp_path):
    l=ledger(tmp_path);assert l.reserve(C,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});l.claim(C,'AUTHOR',R,100,binding=H);l.record(C,'AUTHOR',R,cost=80,raw=b'raw',receipt=b'receipt');l=ledger(tmp_path);assert l.read_attempt(C,'AUTHOR')['raw']==b'raw';assert not l.reserve(C,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});l.release_unused(C);assert l.view()['held_or_settled_micro_usd']==80
    with pytest.raises(AuthoringDenied):l.claim(C,'AUTHOR',R,100,binding=H)
def test_budget_overrun(tmp_path):
    l=ledger(tmp_path,cap=200);l.reserve(C,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});l.claim(C,'AUTHOR',R,100,binding=H);l.record(C,'AUTHOR',R,cost=101,raw=b'raw',receipt=b'r');assert l.view()['held_or_settled_micro_usd']==201
    with pytest.raises(AuthoringDenied):l.claim(C,'EVALUATOR_PRIMARY',R,100,binding=H)
    with pytest.raises(AuthoringDenied):l.reserve('d'*64,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100})
def test_budget_unknown(tmp_path):
    l=ledger(tmp_path);l.reserve(C,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});l.claim(C,'AUTHOR',R,100,binding=H);l.record(C,'AUTHOR',R,cost=None,raw=b'partial',receipt=b'r');l.release_unused(C);assert l.view()['held_or_settled_micro_usd']==100
    with pytest.raises(AuthoringDenied):l.reserve('d'*64,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100})
def test_budget_concurrent(tmp_path):
    l=ledger(tmp_path,cap=200)
    def one(c):
        try:return l.reserve(c,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100})
        except AuthoringDenied:return False
    with ThreadPoolExecutor(2) as ex:assert sorted(ex.map(one,[C,R]))==[False,True]
def test_no_live_dispatch(tmp_path):
    l=ledger(tmp_path);a=EAuthorization('w',H,H,(('AUTHOR','openai'),),int(time.time())+200,'OWNER_AUTHORIZED_B_STAGING',True);req=ERequest('AUTHOR','openai','S','U',100,H);l.reserve(C,H,{'AUTHOR':req.cap(),'EVALUATOR_PRIMARY':100})
    with pytest.raises(AuthoringDenied,match='E_LIVE_RUNTIME_NOT_ENABLED'):dispatch_e(req,a,l,C,root=ROOT)
    assert l.read_attempt(C,'AUTHOR')['status']=='RESERVED'
def openai(raw,status='completed',cached=0):return canonical({'model':'gpt-6.1-sol','status':status,'service_tier':'default','output':[{'type':'message','content':[{'type':'output_text','text':raw}]}],'usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':cached,'cache_write_tokens':0}}})
def claude(raw,stop='end_turn'):return canonical({'model':'claude-sonnet-5-5','stop_reason':stop,'content':[{'type':'text','text':raw}],'usage':{'input_tokens':200,'output_tokens':100}})
def test_parse():
    assert parse_response('openai',openai('hola',cached=10))['cost_micro_usd']==381
    assert not parse_response('openai',openai('partial','incomplete'))['complete']
    assert not parse_response('anthropic',claude('partial','max_tokens'))['complete']
    assert parse_response('anthropic',claude('ok'))['cost_micro_usd']==1400
@pytest.mark.parametrize('strategy',['A0','B0-H'])
def test_cycle(integrated,tmp_path,monkeypatch,strategy):
    ctx,root,*_=integrated;t,p,e=q.context_parts(ctx);w=t['key']['workspace_id'];a=EAuthorization(w,e['source_set_sha256'],H,(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic')),int(time.time())+300,'OWNER_AUTHORIZED_B_STAGING',True)
    l=DurableAuthoringBudget(tmp_path/'live.db',workspace=w,cap=3000000);calls=[]
    monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    raw='\n'.join('## '+x+'\nPropuesta documentada número '+str(i)+'.' for i,x in enumerate(p['required_headings']))
    quote='Propuesta documentada número 0.'
    def post(provider,body,key):
        calls.append(provider);d=json.loads(body)
        if provider=='openai':return openai(raw)
        packet=json.loads(d['messages'][0]['content']);res={k:packet[k] for k in ('alias','commitment','rubric_version')};res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote=quote,reason='Fixture no profesional',finding='') for s in packet['rubric_slots']]);return claude(json.dumps(res,ensure_ascii=False))
    result=engine.run(ctx,l,a,root=ROOT,strategy=strategy,post=post);assert result['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS',result;assert calls==['openai','anthropic'];assert not result['professional_full_acceptance']
    again=engine.run(ctx,l,a,root=ROOT,strategy=strategy,post=post);assert again['status']==result['status'];assert len(calls)==2

def test_refinement_scoped():
    raw=b'Before. Wrong sentence. After.';targets=[{'quote':'Wrong sentence.'}];child,delta=q.apply_refinement(raw,canonical({'edits':[{'old':'Wrong sentence.','new':'Correct sentence.'}]}),targets);assert child==b'Before. Correct sentence. After.' and delta['parent_sha256']==sha(raw) and not delta['old_q2_reusable']
    with pytest.raises(AuthoringDenied):q.apply_refinement(raw,canonical({'edits':[{'old':'Before.','new':'Other.'}]}),targets)


def test_budget_known_deviation_keeps_reserved_q2(tmp_path):
    l=ledger(tmp_path);l.reserve(C,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100});l.claim(C,'AUTHOR',R,100,binding=H);l.record(C,'AUTHOR',R,cost=101,raw=b'raw',receipt=b'r');l.claim(C,'EVALUATOR_PRIMARY',R,100,binding=H);l.record(C,'EVALUATOR_PRIMARY',R,cost=70,raw=b'judge',receipt=b'r');assert l.view()['held_or_settled_micro_usd']==171
    with pytest.raises(AuthoringDenied):l.reserve('d'*64,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100})

def test_negative_evaluation_and_omission():
    raw=b'Unique literal.';packet={'alias':'C','commitment':H,'rubric_version':'r','rubric_slots':['a']}
    base={k:packet[k] for k in ('alias','commitment','rubric_version')};base.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[{'slot':'a','score':5,'severity':'HIGH','kind':'QUOTE','quote':'Unique literal.','reason':'A material issue','finding':'Material issue'}])
    rep=q.validate_e(raw,packet,canonical(base));q1={'raw_sha256':sha(raw),'status':'REVIEW_REQUIRED','findings':[]};assert not q.adjudicate_e(q1,{'EVALUATOR_PRIMARY':rep},['a'],mode=engine.SINGLE,material_slots=['a'])['thresholds_satisfied']
    base['rows'][0]['quote']='Nonexistent';
    with pytest.raises(AuthoringDenied):q.validate_e(raw,packet,canonical(base))
    base['rows'][0].update(kind='OMISSION',quote='',score=5)
    with pytest.raises(AuthoringDenied):q.validate_e(raw,packet,canonical(base))

def test_uncertain_dispatch_no_retry(tmp_path,monkeypatch):
    l=ledger(tmp_path);a=EAuthorization('w',H,H,(('AUTHOR','openai'),),int(time.time())+200,'OWNER_AUTHORIZED_B_STAGING',True);req=ERequest('AUTHOR','openai','S','U',100,H);l.reserve(C,H,{'AUTHOR':req.cap(),'EVALUATOR_PRIMARY':100});calls=[];monkeypatch.setenv('OPENAI_API_KEY','spy-key-a')
    def fail(*args):calls.append(1);raise TimeoutError('private transport failure')
    res,receipt=dispatch_e(req,a,l,C,root=ROOT,post=fail);assert not res['complete'] and res['cost_micro_usd'] is None and l.read_attempt(C,'AUTHOR')['status']=='UNCERTAIN' and 'private transport failure' not in str(receipt)
    with pytest.raises(AuthoringDenied):dispatch_e(req,a,l,C,root=ROOT,post=fail)
    assert calls==[1]

def test_readiness_projection_no_mutation():
    v=engine.readiness_projection();assert not v['network_enabled'] and not v['allowed_actions'] and not v['professional_verified'] and v['status']=='MODEL_REQUIRED'

def test_scoped_refinement_round(integrated,tmp_path,monkeypatch):
    ctx,root,*_=integrated;t,p,e=q.context_parts(ctx);w=t['key']['workspace_id'];a=EAuthorization(w,e['source_set_sha256'],H,(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic'),('REFINER','openai'),('REEVAL_PRIMARY','anthropic')),int(time.time())+300,'OWNER_AUTHORIZED_B_STAGING',True)
    l=DurableAuthoringBudget(tmp_path/'ref.db',workspace=w,cap=3000000);calls=[];monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    raw='\n'.join('## '+x+'\nPropuesta documentada número '+str(i)+'.' for i,x in enumerate(p['required_headings']));old='Propuesta documentada número 0.';new='Propuesta revisada número 0.'
    def post(provider,body,key):
        calls.append(provider);d=json.loads(body)
        if len(calls)==1:return openai(raw)
        if len(calls)==3:return openai(json.dumps({'edits':[{'old':old,'new':new}]}))
        packet=json.loads(d['messages'][0]['content']);res={k:packet[k] for k in ('alias','commitment','rubric_version')};res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=3 if i==0 and len(calls)==2 else 4,severity='HIGH' if i==0 and len(calls)==2 else 'NONE',kind='QUOTE',quote=old if len(calls)==2 else new,reason='Fixture',finding='Issue' if i==0 and len(calls)==2 else '') for i,s in enumerate(packet['rubric_slots'])]);return claude(json.dumps(res,ensure_ascii=False))
    result=engine.run(ctx,l,a,root=ROOT,strategy='A0',refinement=True,post=post);assert result['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS',result;assert calls==['openai','anthropic','openai','anthropic'];assert result['child']==raw.replace(old,new) and not result['delta']['old_q2_reusable']

def test_cor05_cost_not_completeness():
    d=json.loads(openai('Documento completo.'));d['usage']={'input_tokens':2625,'output_tokens':3346,'input_tokens_details':{'cached_tokens':0,'cache_write_tokens':2622}}
    p=parse_response('openai',canonical(d));assert p['complete'] and p['cost_micro_usd']==40021
    d['usage']['input_tokens_details'].pop('cache_write_tokens');p=parse_response('openai',canonical(d));assert p['complete'] and p['cost_micro_usd'] is None

def test_repeated_quote_not_forged_but_location_review():
    raw=b'Literal. Literal.';packet={'alias':'C','commitment':H,'rubric_version':'r','rubric_slots':['a']}
    body={k:packet[k] for k in ('alias','commitment','rubric_version')};body.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot='a',score=4,severity='NONE',kind='QUOTE',quote='Literal.',reason='Repeated',finding='')]);rep=q.validate_e(raw,packet,canonical(body));assert rep['rows'][0]['byte_start'] is None
    assert 'Q2_QUOTE_LOCATION_REVIEW_REQUIRED' in q.adjudicate_e({'raw_sha256':sha(raw),'status':'REVIEW_REQUIRED','findings':[]},{'EVALUATOR_PRIMARY':rep},['a'],mode=engine.SINGLE,material_slots=['a'])['reasons']

def test_physical_byte_citations():
    from devpilot_core.application.authoring_q1_objective import objective_findings
    source='ábc'.encode();ok=objective_findings(b'[[source:B0-2]]',completed=True,sources={'source':source},root=ROOT);assert not any(x[0]=='FORGED_CITATION' for x in ok)
    bad=objective_findings(b'[[source:B1-2]]',completed=True,sources={'source':source},root=ROOT);assert any(x[0]=='FORGED_CITATION' for x in bad)
