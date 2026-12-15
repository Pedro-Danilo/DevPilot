"""Scoped technical envelopes and actual settled usage; no provider network."""
from pathlib import Path
import json,pytest
from devpilot_core.modeling.authoring_capacity_profile import profile,PROFILE_REF,PROFILE_SHA256,ACCOUNTING,settled_usage
from devpilot_core.policy.authoring_budget import canonical,sha,AuthoringDenied
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
KEY={'workspace_id':'i42-validacion','semantic_type':'acceptance-scenarios','stage':'REQUIREMENTS','artifact_id':'precode.acceptance-scenarios'}
ROOT=Path(__file__).resolve().parents[1]
H='a'*64; C='b'*64; R='c'*64

def test_profile_exact_scope_and_hash(tmp_path):
    path=tmp_path/PROFILE_REF;path.parent.mkdir(parents=True);path.write_bytes((ROOT/PROFILE_REF).read_bytes())
    assert sha(path.read_bytes())==PROFILE_SHA256 and profile(tmp_path,KEY)['no_dispatch_grant']
    assert profile(tmp_path,KEY|{'workspace_id':'foreign'}) is None
    path.write_bytes(path.read_bytes()+b' ')
    assert profile(tmp_path,KEY|{'semantic_type':'requirements-specification'}) is None
    with pytest.raises(AuthoringDenied,match='E_CAPACITY_PROFILE_DRIFT'):profile(tmp_path,KEY)

def row(model,**usage):
    raw=b'fixture wire';receipt={'request_sha256':R,'role':'AUTHOR','cost_micro_usd':100,'wire_response_sha256':sha(raw),'model':model,**usage}
    return {'status':'SETTLED','request':R,'cost':100,'raw':raw,'receipt':canonical(receipt)}
EVENT={'request_sha256':R,'kind':'PHASE_REQUEST_AUTHOR','input_upper':120000,'output_upper':24576}
@pytest.mark.parametrize('model,usage,expected', [('gpt-6.1-sol',{'input_tokens':30000,'output_tokens':8000,'cached_tokens':10000},38000),('claude-sonnet-5-5',{'input_tokens':20000,'output_tokens':1000,'cached_tokens':10000,'cache_write_tokens':5000},36000),('claude-sonnet-5-5',{'input_tokens':20000,'output_tokens':1000},144576),('gpt-6.1-sol',{'input_tokens':None,'output_tokens':1000},144576)])
def test_usage(model,usage,expected):assert settled_usage(row(model,**usage),EVENT)==expected

def test_overrun_and_receipt_binding():
    with pytest.raises(AuthoringDenied,match='E_PHASE_ACTUAL_TOKEN_OVERRUN'):settled_usage(row('gpt-6.1-sol',input_tokens=120001,output_tokens=2),EVENT)
    with pytest.raises(AuthoringDenied,match='E_PHASE_RECEIPT_BINDING'):settled_usage(row('gpt-6.1-sol',input_tokens=1,output_tokens=2),EVENT|{'request_sha256':H})
    with pytest.raises(AuthoringDenied,match='E_PHASE_RECEIPT_WIRE_DRIFT'):settled_usage(row('gpt-6.1-sol',input_tokens=1,output_tokens=2)|{'raw':b'other'},EVENT)

@pytest.mark.parametrize('accounting',[None,ACCOUNTING])
def test_large_second_phase_transaction(tmp_path,accounting):
    l=DurableAuthoringBudget(tmp_path/'ledger.db',workspace='w',cap=64000000)
    caps={'AUTHOR':836565,'EVALUATOR_PRIMARY':963840,'REFINER':999000,'REEVAL_PRIMARY':963840};initial={k:caps[k] for k in ('AUTHOR','EVALUATOR_PRIMARY')}
    g={'sha256':H,'max_micro_usd':2000000,'max_dispatches':4,'conditional_phase_caps':True}
    if accounting:g['technical_accounting']=accounting
    l.reserve(C,H,initial,limited_authority=g,phase_caps=caps)
    l.reserve_phase_request(C,binding=H,role='AUTHOR',request=R,input_upper=120000,output_upper=24576,cost=caps['AUTHOR'],token_limit=262144)
    l.claim(C,'AUTHOR',R,caps['AUTHOR'],binding=H);r=row('gpt-6.1-sol',input_tokens=30000,output_tokens=8000);l.record(C,'AUTHOR',R,cost=r['cost'],raw=r['raw'],receipt=r['receipt'])
    def q2(incoming):return l.reserve_phase_request(C,binding=H,role='EVALUATOR_PRIMARY',request='d'*64,input_upper=incoming,output_upper=16384,cost=800000,token_limit=262144)
    with pytest.raises(AuthoringDenied,match='E_PHASE_AGGREGATE_TOKEN_CAP'):q2(220000)
    if accounting:assert q2(170000) is False
    else:
        with pytest.raises(AuthoringDenied,match='E_PHASE_AGGREGATE_TOKEN_CAP'):q2(170000)
    assert l.read_attempt(C,'AUTHOR')['status']=='SETTLED' and len(l.view(C)['attempts'])==2

def test_two_role_phased_scope(tmp_path):
    l=DurableAuthoringBudget(tmp_path/'ledger.db',workspace='w',cap=64000000);caps={'AUTHOR':836565,'EVALUATOR_PRIMARY':963840};g={'sha256':H,'max_micro_usd':2000000,'max_dispatches':2,'conditional_phase_caps':True,'technical_accounting':ACCOUNTING}
    assert l.reserve(C,H,caps,limited_authority=g,phase_caps=caps)
    assert not l.reserve(C,H,caps,limited_authority=g,phase_caps=caps)
    assert len(l.view(C)['attempts'])==2
