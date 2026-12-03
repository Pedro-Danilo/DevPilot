from dataclasses import replace
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import socket
import urllib.request
import pytest
from devpilot_core.modeling.catalog import ModelCapabilityCatalog
from devpilot_core.modeling.model_router_v2 import ModelRouterV2
from devpilot_core.modeling.router import ModelAdapterRouter
from devpilot_core.modeling.authoring_d import AuthoringRequestD, attempt_plan
from devpilot_core.modeling.mock_adapter import MockModelAdapter
from devpilot_core.modeling.budget import TokenBudgetPolicy, BudgetScopeLimit, BUDGET_SCOPES
from devpilot_core.policy.cost_guard import CostGuard
from devpilot_core.policy.authoring_budget import AuthoringDenied, ROLES
ROOT=Path(__file__).resolve().parents[1]
ROLE_ORDER=('AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REFINER','ADJUDICATOR')
@pytest.fixture(autouse=True)
def no_http(monkeypatch):
    calls=[]
    def denied(*a,**k):calls.append('network');raise AssertionError('network attempted')
    monkeypatch.setattr(socket.socket,'connect',denied);monkeypatch.setattr(socket.socket,'connect_ex',denied);monkeypatch.setattr(socket,'create_connection',denied);monkeypatch.setattr(urllib.request,'urlopen',denied)
    yield calls
    assert not calls

def fixture(cap='10',token_cap=10000):
    policy=TokenBudgetPolicy({x:BudgetScopeLimit(token_cap,float(cap)) for x in BUDGET_SCOPES},policy_id='I03-fixture')
    router=ModelRouterV2(ModelCapabilityCatalog(ROOT));clock=[100];ledger=CostGuard().authoring_reservation_d(policy,workspace_id='W',clock=lambda:clock[0]);return router,policy,ledger,clock

def plan(router,policy,prefix='a',roles=ROLE_ORDER,cap='0.1'):
    reqs=[AuthoringRequestD('W','owner',r,'artifact','profile-v1','a'*64,prefix+str(i),'System constraint','Synthetic text',100,100) for i,r in enumerate(roles)]; bindings=[router.route_authoring_d(x,policy) for x in reqs];plans=[attempt_plan(x,b,cap_usd=cap) for x,b in zip(reqs,bindings)];return reqs,bindings,plans

def reserved(cap='10',roles=ROLE_ORDER):
    r,p,l,c=fixture(cap);qs,bs,ps=plan(r,p,roles=roles);rid=l.reserve(key='key',principal_ref='owner',attempts=ps,expires_at=200);return r,p,l,c,qs,bs,ps,rid

def permit(l,rid,q):return l.permit(rid,q.attempt_id,principal_ref='owner',allowed_roles=ROLES)
def call(r,p,l,q,b,t):return ModelAdapterRouter.generate_authoring_d(r,q,b,l,t,p)
@pytest.mark.parametrize('role',ROLE_ORDER)
def test_each_role_single_exact_mock(role):
    r,p,l,c,qs,bs,ps,rid=reserved();i=ROLE_ORDER.index(role);q,b=qs[i],bs[i];t=permit(l,rid,q);out=call(r,p,l,q,b,t);assert out['status']=='MOCK_COMPLETED_NOT_QUALITY' and out['role']==role and out['usage_real']=='UNKNOWN' and out['transport']=='NO_HTTP';assert not b.eligible_for_professional and not b.evaluated and b.eligible_for_d;assert l.snapshot(rid)['states'][q.attempt_id]=='SETTLED'
@pytest.mark.parametrize('change',[{'route':'L'},{'route':'E'},{'professional':True},{'endpoint':'https://example.invalid/redirect'},{'data_class':'PRIVATE'},{'role':'OTHER'},{'max_input_tokens':1},{'max_output_tokens':0},{'max_output_tokens':3000}])
def test_route_denies(change):
    r,p,l,c,qs,bs,ps,rid=reserved()
    with pytest.raises(AuthoringDenied):r.route_authoring_d(replace(qs[0],**change),p)
@pytest.mark.parametrize('change',[{'workspace_id':'other'},{'principal_ref':'other'},{'role':'ADJUDICATOR'},{'system':'changed'},{'user':'changed'},{'source_set_sha256':'b'*64},{'profile_version':'v2'}])
def test_payload_and_authority_binding(change):
    r,p,l,c,qs,bs,ps,rid=reserved();t=permit(l,rid,qs[0]);q=replace(qs[0],**change);b=r.route_authoring_d(q,p)
    with pytest.raises(AuthoringDenied):call(r,p,l,q,b,t)
    assert l.snapshot(rid)['states'][qs[0].attempt_id]=='RESERVED'

def test_missing_permit_and_role_denied():
    r,p,l,c,qs,bs,ps,rid=reserved()
    with pytest.raises(AuthoringDenied):l.permit(rid,qs[-1].attempt_id,principal_ref='owner',allowed_roles={'AUTHOR'})
    with pytest.raises(AuthoringDenied):call(r,p,l,qs[0],bs[0],None)

def test_unknown_tariff():
    r,p,l,c,qs,bs,ps,rid=reserved();bad=[replace(ps[0],price_ref='UNKNOWN'),*ps[1:]]
    with pytest.raises(AuthoringDenied):l.reserve(key='unknown',principal_ref='owner',attempts=bad,expires_at=200)
@pytest.mark.parametrize('money',[None,'NaN','Infinity','-1',0.1,'0.0000000000001'])
def test_bad_money(money):
    r,p,l,c,qs,bs,ps,rid=reserved();bad=[replace(ps[0],cap_usd=money),*ps[1:]]
    with pytest.raises(AuthoringDenied):l.reserve(key='unknown',principal_ref='owner',attempts=bad,expires_at=200)

def test_joint_atomic_concurrency():
    r,p,l,c=fixture('0.5');p1=plan(r,p,'a')[2];p2=plan(r,p,'b')[2]
    def reserve(args):
        try:l.reserve(key=args[0],principal_ref='owner',attempts=args[1],expires_at=200);return True
        except AuthoringDenied:return False
    with ThreadPoolExecutor(2) as ex:assert sorted(ex.map(reserve,[('a',p1),('b',p2)]))==[False,True]

def test_joint_all_roles_budget():
    r,p,l,c=fixture('0.4');ps=plan(r,p)[2]
    with pytest.raises(AuthoringDenied):l.reserve(key='x',principal_ref='owner',attempts=ps,expires_at=200)

def test_idempotency_and_reuse():
    r,p,l,c,qs,bs,ps,rid=reserved();assert l.reserve(key='key',principal_ref='owner',attempts=ps,expires_at=200)==rid
    with pytest.raises(AuthoringDenied):l.reserve(key='key',principal_ref='owner',attempts=ps,expires_at=201)
    with pytest.raises(AuthoringDenied):l.reserve(key='new',principal_ref='owner',attempts=ps,expires_at=200)
@pytest.mark.parametrize('failure',[TimeoutError('simulated timeout'),RuntimeError('simulated 429')])
def test_uncertain_holds_no_retry(monkeypatch,failure):
    r,p,l,c,qs,bs,ps,rid=reserved();t=permit(l,rid,qs[0]);before=l.snapshot(rid)['held_or_settled_usd'];n=[]
    def fail(*a):n.append(1);raise failure
    monkeypatch.setattr(MockModelAdapter,'generate',fail);out=call(r,p,l,qs[0],bs[0],t);assert out['status']=='RESULT_UNCERTAIN' and not out['retry_allowed'];assert l.snapshot(rid)['held_or_settled_usd']==before
    with pytest.raises(AuthoringDenied):call(r,p,l,qs[0],bs[0],t)
    assert n==[1]
    l.reconcile(rid,qs[0].attempt_id,tokens=10,usd='0.02',evidence_sha256='f'*64);assert l.snapshot(rid)['states'][qs[0].attempt_id]=='SETTLED'

def test_unknown_usage_and_cancel():
    r,p,l,c,qs,bs,ps,rid=reserved();q=qs[0];b=bs[0];t=permit(l,rid,q);l.begin(t,principal_ref=q.principal_ref,role=q.role,workspace_id=q.workspace_id,request_sha256=q.request_sha256,route_sha256=b.sha256);assert l.settle(rid,q.attempt_id,tokens=None,usd=None)=='UNCERTAIN';l.cancel(rid);snap=l.snapshot(rid);assert snap['states'][q.attempt_id]=='UNCERTAIN' and Decimal(snap['held_or_settled_usd'])==Decimal('0.1')
@pytest.mark.parametrize('action',['expire','kill','cancel'])
def test_revocation(action):
    r,p,l,c,qs,bs,ps,rid=reserved();t=permit(l,rid,qs[0]);
    if action=='expire':c[0]=200
    elif action=='kill':l.kill()
    else:l.cancel(rid)
    with pytest.raises(AuthoringDenied):call(r,p,l,qs[0],bs[0],t)

def test_no_implicit_fallback():
    r,p,l,c,qs,bs,ps,rid=reserved();r.catalog._routes.pop('mock')
    with pytest.raises(AuthoringDenied):r.route_authoring_d(qs[0],p)

def test_message_roundtrip_and_double_permit():
    r,p,l,c,qs,bs,ps,rid=reserved();q=qs[0];import json
    assert json.loads(q.payload)=={'system':q.system,'user':q.user}
    a=permit(l,rid,q);b=permit(l,rid,q);call(r,p,l,q,bs[0],a)
    with pytest.raises(AuthoringDenied):call(r,p,l,q,bs[0],b)

def test_missing_adjudicator_reservation():
    r,p,l,c,qs,bs,ps,rid=reserved(roles=ROLE_ORDER[:3]);
    with pytest.raises(AuthoringDenied):l.permit(rid,'a4',principal_ref='owner',allowed_roles=ROLES)

def test_i02_prompt_plan_round_trip_and_budget_binding():
    from devpilot_core.rag.authoring_context import PromptPlan,ContextBudgetPlan
    from devpilot_core.policy.authoring_budget import digest
    r,p,l,c=fixture();budget=ContextBudgetPlan(1000,100,100,'c'*64);system='synthetic system';user='synthetic user';plan=PromptPlan('A0',system,user,'a'*64,'b'*64,budget,digest({'system':system,'user':user}),12)
    q=AuthoringRequestD.from_prompt_plan(plan,workspace_id='W',principal_ref='owner',role='AUTHOR',artifact_id='a',profile_version='v1',attempt_id='plan-a')
    assert q.max_prompt_bytes==budget.max_prompt_bytes and q.condition_sha256==budget.condition_sha256 and q.plan_sha256==plan.prompt_sha256 and q.opportunities==1
    assert r.route_authoring_d(q,p).request_sha256==q.request_sha256
    with pytest.raises(AuthoringDenied):r.route_authoring_d(replace(q,max_prompt_bytes=1),p)
    with pytest.raises(AuthoringDenied):r.route_authoring_d(replace(q,user='changed'),p)

def test_stale_policy_and_catalog():
    r,p,l,c,qs,bs,ps,rid=reserved();q=qs[0];t=permit(l,rid,q);other=replace(p,policy_id='other')
    with pytest.raises(AuthoringDenied):call(r,other,l,q,bs[0],t)
    r.catalog.payload['routing_policy']['test_drift']='changed'
    with pytest.raises(AuthoringDenied):call(r,p,l,q,bs[0],t)

def test_token_cap_and_overrun():
    r,p,l,c=fixture(token_cap=999);ps=plan(r,p)[2]
    with pytest.raises(AuthoringDenied):l.reserve(key='x',principal_ref='owner',attempts=ps,expires_at=200)
    r,p,l,c,qs,bs,ps,rid=reserved();q=qs[0];b=bs[0];t=permit(l,rid,q);l.begin(t,principal_ref=q.principal_ref,role=q.role,workspace_id=q.workspace_id,request_sha256=q.request_sha256,route_sha256=b.sha256);assert l.settle(rid,q.attempt_id,tokens=201,usd='0')=='UNCERTAIN'

def test_specific_permit_revoked():
    r,p,l,c,qs,bs,ps,rid=reserved();t=permit(l,rid,qs[0]);l.revoke(t)
    with pytest.raises(AuthoringDenied):call(r,p,l,qs[0],bs[0],t)
    assert l.snapshot(rid)['states'][qs[0].attempt_id]=='RESERVED'

def test_receipt_binding_and_exact_i02_arm():
    from devpilot_core.rag.authoring_context import PromptPlan,ContextBudgetPlan
    from devpilot_core.policy.authoring_budget import digest
    r,p,l,c=fixture();budget=ContextBudgetPlan(1000,100,100,'c'*64);plan=PromptPlan('B0-H','system','user','a'*64,'b'*64,budget,digest({'system':'system','user':'user'}),12)
    q=AuthoringRequestD.from_prompt_plan(plan,workspace_id='W',principal_ref='owner',role='AUTHOR',artifact_id='a',profile_version='v1',attempt_id='plan-a')
    assert q.plan_arm=='B0-H' and q.common_context_sha256=='b'*64
    with pytest.raises(AuthoringDenied):r.route_authoring_d(replace(q,plan_arm='other'),p)
    _,_,ps=globals()['plan'](r,p,prefix='j');rid=l.reserve(key='key',principal_ref='owner',attempts=ps,expires_at=200);row=l.snapshot(rid)['attempts'][0];assert row['role']=='AUTHOR' and row['request_sha256']==ps[0].request_sha256 and row['cap_usd']=='0.1' and row['settled_simulated_usd'] is None

def test_mock_output_overflow_retains_reservation():
    r,p,l,c=fixture();qs,bs,ps=plan(r,p);q=replace(qs[0],max_output_tokens=1);b=r.route_authoring_d(q,p);ps[0]=attempt_plan(q,b,cap_usd='0.1');rid=l.reserve(key='key',principal_ref='owner',attempts=ps,expires_at=200);out=call(r,p,l,q,b,permit(l,rid,q));assert out['status']=='RESULT_UNCERTAIN' and l.snapshot(rid)['states'][q.attempt_id]=='UNCERTAIN'
