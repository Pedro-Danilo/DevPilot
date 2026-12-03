from dataclasses import replace
import json
import pytest
from devpilot_core.modeling.mock_adapter import MockModelAdapter
from devpilot_core.modeling.authoring_d import AuthoringRequestD,attempt_plan
from devpilot_core.policy.authoring_budget import DeferredSlotD,AuthoringDenied,sha,digest,ROLES
from devpilot_core.rag.authoring_context import ContextBudgetPlan
from devpilot_core.application.authoring_quality_d import (capture_raw,generate_candidate,PhysicalSpan,IntentWitnessD,CoverageWitnessD,RULE_VERSION,q1,ReviewerD,blind_packets,run_evaluator,validate_evaluator,reconcile,unblind_d,fidelity)
from test_ie_int02_i03_routing import fixture,plan,permit,call,reserved
from test_ie_int02_i02_context import sandbox,setup,build,RAW
from test_ie_int02_i01_identity import ROWS

# I03 preexisting API: ensure transport output is preserved without credit.
def test_partial_adapter_capture(monkeypatch):
    r,p,l,c,qs,bs,ps,rid=reserved();orig=MockModelAdapter.generate
    text='Parcial\r\náéí\r\n'
    def partial(self,request):return replace(orig(self,request),content=text,ok=False,metadata={'finish_reason':'TRUNCATED'})
    monkeypatch.setattr(MockModelAdapter,'generate',partial)
    out=call(r,p,l,qs[0],bs[0],permit(l,rid,qs[0]));assert out['raw_bytes']==text.encode() and out['response_sha256']==sha(text.encode()) and out['capture_status']=='CAPTURED_INCOMPLETE' and out['status']=='RESULT_UNCERTAIN' and out['finish_reason']=='TRUNCATED'
    assert l.snapshot(rid)['states'][qs[0].attempt_id]=='UNCERTAIN'
    with pytest.raises(AuthoringDenied):call(r,p,l,qs[0],bs[0],permit(l,rid,qs[0]))

def test_overflow_capture():
    r,p,l,c=fixture();qs,bs,ps=plan(r,p);q=replace(qs[0],max_output_tokens=1);b=r.route_authoring_d(q,p);ps[0]=attempt_plan(q,b,cap_usd='0.1');rid=l.reserve(key='key',principal_ref='owner',attempts=ps,expires_at=200)
    out=call(r,p,l,q,b,permit(l,rid,q));assert out['failure_code']=='OUTPUT_CAP_EXCEEDED' and out['raw_bytes'] and out['response_sha256']==sha(out['raw_bytes']) and out['status']=='RESULT_UNCERTAIN';assert l.snapshot(rid)['states'][q.attempt_id]=='UNCERTAIN'

def test_no_bytes_not_empty(monkeypatch):
    r,p,l,c,qs,bs,ps,rid=reserved()
    def fail(*a):raise TimeoutError()
    monkeypatch.setattr(MockModelAdapter,'generate',fail)
    out=call(r,p,l,qs[0],bs[0],permit(l,rid,qs[0]));assert out['raw_bytes'] is None and out['response_sha256'] is None and out['capture_status']=='NO_BYTES_RECEIVED'

def pipeline():
    r,p,l,c=fixture();qs,bs,ps=plan(r,p);root=qs[0]
    slots=[DeferredSlotD(q.attempt_id,q.role,q.workspace_id,q.principal_ref,q.artifact_id,q.profile_version,q.source_set_sha256,root.request_sha256,root.role,q.max_input_tokens,q.max_output_tokens,'0.1') for q in qs[1:3]]
    rid=l.reserve_pipeline_d(key='pipeline',principal_ref='owner',root_attempt=ps[0],deferred_slots=slots,expires_at=200)
    return r,p,l,c,root,bs[0],qs[1:3],slots,rid

def bind_request(q,slot,out):return replace(q,condition_sha256=digest({'template_sha256':slot.sha256,'parent_raw_sha256':out['response_sha256']}))

def test_deferred_slot_no_permit_until_exact_parent_and_bind():
    r,p,l,c,root,b,qs,slots,rid=pipeline()
    q=qs[0];slot=slots[0]
    with pytest.raises(AuthoringDenied):l.permit(rid,q.attempt_id,principal_ref='owner',allowed_roles=ROLES)
    out=call(r,p,l,root,b,permit(l,rid,root));assert out['status']=='MOCK_COMPLETED_NOT_QUALITY'
    q=bind_request(q,slot,out);binding=r.route_authoring_d(q,p)
    l.bind_pipeline_slot_d(rid,slot,q,binding,r,p,parent_receipt=out)
    with pytest.raises(AuthoringDenied):l.bind_pipeline_slot_d(rid,slot,q,binding,r,p,parent_receipt=out)
    assert call(r,p,l,q,binding,permit(l,rid,q))['status']=='MOCK_COMPLETED_NOT_QUALITY'
    assert l.snapshot(rid)['states'][slots[1].attempt_id]=='RESERVED'

@pytest.mark.parametrize('variant',['parent','forged_raw','role','cap','workspace','condition','stale_policy','expired'])
def test_deferred_bind_negatives(variant):
    r,p,l,c,root,b,qs,slots,rid=pipeline();out=call(r,p,l,root,b,permit(l,rid,root));q=bind_request(qs[0],slots[0],out);slot=slots[0]
    if variant=='parent':out=dict(out,attempt_id='other')
    elif variant=='forged_raw':out=dict(out,raw_bytes=b'invented',response_sha256=sha(b'invented'));q=bind_request(qs[0],slot,out)
    elif variant=='role':q=replace(q,role='ADJUDICATOR')
    elif variant=='cap':q=replace(q,max_output_tokens=101)
    elif variant=='workspace':q=replace(q,workspace_id='else')
    elif variant=='condition':q=replace(q,condition_sha256='0'*64)
    elif variant=='expired':c[0]=200
    binding=r.route_authoring_d(q,p)
    if variant=='stale_policy':binding=replace(binding,policy_sha256='f'*64)
    with pytest.raises(AuthoringDenied):l.bind_pipeline_slot_d(rid,slot,q,binding,r,p,parent_receipt=out)
    with pytest.raises(AuthoringDenied):l.permit(rid,slot.attempt_id,principal_ref='owner',allowed_roles=ROLES)

# Fixture preserves I02 context data and bindings. Direct capture tests are
# deliberately synthetic and not evidence of actual end-to-end authoring.
@pytest.fixture
def candidate(sandbox):
    root,kw=setup(sandbox,ROWS[0]);ctx=build(root,kw);d=json.loads(ctx.common);t=d['TaskBrief'];p=d['profile'];req=AuthoringRequestD.from_prompt_plan(ctx.a0,workspace_id=t['key']['workspace_id'],principal_ref='owner',role='AUTHOR',artifact_id=t['key']['artifact_id'],profile_version=p['profile_version'],attempt_id='a1')
    text='\r\n'.join('## '+h+'\r\nConservar el historial de cambios.' for h in p['required_headings'])+'\r\n';raw=text.encode()
    receipt={'status':'MOCK_COMPLETED_NOT_QUALITY','attempt_id':req.attempt_id,'role':req.role,'request_sha256':req.request_sha256,'payload_sha256':sha(req.payload),'response_sha256':sha(raw),'raw_bytes':raw,'finish_reason':'MOCK_COMPLETE','capture_status':'CAPTURED_COMPLETE','capture_trusted_adapter':True,'transport':'NO_HTTP','retry_allowed':False}
    c=capture_raw(ctx,req,receipt,author_ref='author-fixture')
    return ctx,req,receipt,c

def witnesses(ctx,c):
    data=json.loads(ctx.common); t=data['TaskBrief'];s=data['EvidencePack']['sources'][0];source=s['literal_source_data'].encode();quote='Conservar el historial de cambios.';i=c.raw.index(quote.encode());span=PhysicalSpan(i,i+len(quote.encode()),quote);q='Requisito: conservar el historial.';j=source.index(q.encode());ss=PhysicalSpan(j,j+len(q.encode()),q)
    w=IntentWitnessD(c.physical_sha256,sha(ctx.common),RULE_VERSION,t['artifact_type'],'AUTHORING_PASS',span,'Synthetic type witness')
    cw=tuple(CoverageWitnessD(f['obligation_id'],f['facet_id'],c.physical_sha256,span,s['meta']['source_id'],ss,'Synthetic relationship witness') for f in t['facets'])
    return w,cw

def test_raw_and_q1(candidate):
    ctx,req,receipt,c=candidate;assert c.raw==receipt['raw_bytes'] and c.envelope.payload.encode()==c.raw and c.verify()==c
    assert q1(c,ctx)['status']=='REVIEW_REQUIRED'
    w,cw=witnesses(ctx,c);q=q1(c,ctx,intent=w,coverage=cw);assert q['status']=='Q1_PASS_OBJECTIVE_ONLY' and q['intent_status']=='AUTHORING_PASS' and not q['semantic_quality_verified']
    q=q1(c,ctx,intent=replace(w,status='WRONG_ARTIFACT_TYPE'),coverage=cw);assert q['status']=='BLOCK'
    with pytest.raises(AuthoringDenied):q1(c,ctx,intent=replace(w,span=replace(w.span,quote='invented')),coverage=cw)
    with pytest.raises(AuthoringDenied):q1(replace(c,raw=b'changed'),ctx,intent=w,coverage=cw)
    assert q1(c,ctx,intent=w,coverage=cw[:-1])['status']=='REVIEW_REQUIRED'

def test_partial_cannot_be_ready(candidate):
    ctx,req,receipt,c=candidate;r=dict(receipt,status='RESULT_UNCERTAIN',capture_status='CAPTURED_INCOMPLETE',finish_reason='TRUNCATED');partial=capture_raw(ctx,req,r,author_ref='author-fixture');assert partial.raw==c.raw and partial.capture_status=='CAPTURED_INCOMPLETE';assert q1(partial,ctx)['status']=='BLOCK'

def test_fidelity(candidate):
    ctx,req,receipt,c=candidate;assert fidelity(c,c.raw)['status']=='PASS_PHYSICAL_IDENTITY_ONLY';assert fidelity(c,c.raw.replace(b'Conservar',b'Eliminar'))['status']=='REVIEW_REQUIRED';assert not fidelity(c,c.raw+b'changed',owner_edited=True)['previous_q2_reusable']

def reviewer_specs():return (ReviewerD('EVALUATOR_PRIMARY','judge1','session1'),ReviewerD('EVALUATOR_SECONDARY','judge2','session2'))

def test_blind_identity_guard(candidate):
    ctx,req,receipt,c=candidate;w,cw=witnesses(ctx,c);q=q1(c,ctx,intent=w,coverage=cw);rs=reviewer_specs();packets=blind_packets(c,ctx,q,rs);assert len(packets)==2 and packets[rs[0].role].public!=packets[rs[1].role].public
    for p in packets.values():assert b'author-fixture' not in p.public and b'judge1' not in p.public and b'candidate_sha256' not in p.public and b'intent_status' not in p.public
    with pytest.raises(AuthoringDenied):blind_packets(c,ctx,q,rs[:1])
    with pytest.raises(AuthoringDenied):blind_packets(c,ctx,q,(replace(rs[0],actor_ref=c.author_ref),rs[1]))
    with pytest.raises(AuthoringDenied):blind_packets(c,ctx,q,(rs[0],replace(rs[1],actor_ref=rs[0].actor_ref)))
    with pytest.raises(AuthoringDenied):blind_packets(c,ctx,q,(rs[0],replace(rs[1],exposed_to_author_or_peer=True)))
    with pytest.raises(AuthoringDenied):blind_packets(c,ctx,q1(c,ctx),rs)

# Exact D fixture for the integrated flow. A larger synthetic catalog is a
# separate D fixture; no edit to the official 2048-token capability catalog.
from copy import deepcopy
from devpilot_core.modeling.catalog import ModelCapabilityCatalog
from devpilot_core.modeling.model_router_v2 import ModelRouterV2
from devpilot_core.policy.cost_guard import CostGuard
from devpilot_core.modeling.budget import TokenBudgetPolicy,BudgetScopeLimit,BUDGET_SCOPES
from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService
from devpilot_core.application.r03_04_quality_contract import candidate_quality_d
from devpilot_core.application.authoring_quality_d import (SemanticSlotWitnessD,check_semantic_fixture,authorize_refine_request,refine_candidate)
from devpilot_core.application.artifact_review_service import ArtifactReviewApplicationService

def test_default_catalog_rejects_both_arm_budget(sandbox):
    root,kw=setup(sandbox,ROWS[0]);kw['budget']=ContextBudgetPlan(100000,3500,500,'a'*64);ctx=build(root,kw);d=json.loads(ctx.common);r,p,_,_=fixture()
    for pl in (ctx.a0,ctx.b0):
        req=AuthoringRequestD.from_prompt_plan(pl,workspace_id=d['TaskBrief']['key']['workspace_id'],principal_ref='owner',role='AUTHOR',artifact_id=d['TaskBrief']['key']['artifact_id'],profile_version=d['profile']['profile_version'],attempt_id='a')
        with pytest.raises(AuthoringDenied,match='CONTEXT_WINDOW_EXCEEDED'):r.route_authoring_d(req,p)

@pytest.fixture
def integrated(sandbox,monkeypatch):
    root,kw=setup(sandbox,ROWS[0]);kw['budget']=ContextBudgetPlan(100000,6000,2000,'a'*64);ctx=build(root,kw);d=json.loads(ctx.common);t=d['TaskBrief'];p=d['profile'];base=ModelCapabilityCatalog(__import__('pathlib').Path(__file__).resolve().parents[1]);payload=deepcopy(base.payload)
    for model in payload['models']:
        if model['model_id']=='mock-deterministic-v1':model['context_window']['tokens']=16384
    router=ModelRouterV2(ModelCapabilityCatalog(base.root,payload=payload));policy=TokenBudgetPolicy({x:BudgetScopeLimit(100000,10.0) for x in BUDGET_SCOPES},policy_id='I04-D-synthetic-16384');ledger=CostGuard().authoring_reservation_d(policy,workspace_id=t['key']['workspace_id'],clock=lambda:100)
    # The adapter is replaced by an explicit deterministic test fixture only.
    # It reads the exact bytes passed by the shared router; no judge reply can
    # be constructed before the random blind packet exists.
    orig=MockModelAdapter.generate;mode={'severity':'NONE','score':4,'missing':False,'quote':False,'identity':False,'calls':[]}
    def synthetic(self,request):
        frame=json.loads(request.prompt);user=frame['user'];mode['calls'].append(user)
        if user.startswith('<TASK_AND_LITERAL_SOURCES_JSON>'):
            text='\r\n'.join('## '+h+'\r\nConservar el historial de cambios.' for h in p['required_headings'])+'\r\n'
            if '<REFINEMENT_LITERAL_DATA>' in user:text+='Nueva propuesta controlada.\r\n'
            if mode['identity']:text+='strategy: A0\r\n'
        else:
            pub=json.loads(user);raw=pub['raw'].encode();quote='Conservar el historial de cambios.';start=raw.index(quote.encode());rows=[{'slot':s,'score':mode['score'],'severity':mode['severity'],'evidence_quote':'invented' if mode['quote'] else quote,'evidence_start':start,'evidence_end':start+len(quote.encode()),'reason':'Synthetic relevance assertion'} for s in pub['rubric_slots']];text=json.dumps({'alias':pub['alias'],'commitment':pub['commitment'],'rubric_version':pub['rubric_version'],'rows':rows[:-1] if mode['missing'] else rows},ensure_ascii=False,separators=(',',':'))
        return replace(orig(self,request),content=text,metadata={'finish_reason':'MOCK_COMPLETE'})
    monkeypatch.setattr(MockModelAdapter,'generate',synthetic)
    return ctx,root,kw,router,policy,ledger,mode

def root_plan(ctx,router,policy,ledger,arm='A0',prefix='a',request=None):
    d=json.loads(ctx.common);t=d['TaskBrief'];p=d['profile'];req=request or AuthoringRequestD.from_prompt_plan(ctx.a0 if arm=='A0' else ctx.b0,workspace_id=t['key']['workspace_id'],principal_ref='owner',role='AUTHOR',artifact_id=t['key']['artifact_id'],profile_version=p['profile_version'],attempt_id=prefix+'root');binding=router.route_authoring_d(req,policy)
    slots=[DeferredSlotD(prefix+str(i),role,req.workspace_id,req.principal_ref,req.artifact_id,req.profile_version,req.source_set_sha256,req.request_sha256,req.role,6000,2000,'0') for i,role in enumerate(('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY'))];rid=ledger.reserve_pipeline_d(key=prefix,principal_ref='owner',root_attempt=attempt_plan(req,binding),deferred_slots=slots,expires_at=200)
    return req,binding,slots,rid,ledger.permit(rid,req.attempt_id,principal_ref='owner',allowed_roles={req.role})

def whole(integrated,arm='A0',mode2=None):
    ctx,root,kw,router,policy,ledger,mode=integrated;req,b,slots,rid,token=root_plan(ctx,router,policy,ledger,arm)
    c,receipt=PreCodeWizardApplicationService.generate_authoring_candidate_d(ctx,router,req,b,ledger,token,policy,author_ref='author-fixture',enabled=True);w,cw=witnesses(ctx,c);q=candidate_quality_d(c,ctx,intent=w,coverage=cw,enabled=True);rs=reviewer_specs();packets=blind_packets(c,ctx,q,rs);reports={}
    for i,(r,slot) in enumerate(zip(rs,slots)):
        if i and mode2:mode.update(mode2)
        er,ep=run_evaluator(c,ctx,packets[r.role],r,slot,router,ledger,rid,policy,parent_receipt=receipt,enabled=True);reports[r.role]=validate_evaluator(c,ctx,packets[r.role],r,er,ep)
    return c,receipt,q,rs,packets,reports

@pytest.mark.parametrize('arm',['A0','B0-H'])
def test_actual_router_d_wiring(integrated,arm):
    ctx,root,kw,router,policy,ledger,mode=integrated;c,receipt,q,rs,packets,reports=whole(integrated,arm);assert len(mode['calls'])==3;assert q['status']=='Q1_PASS_OBJECTIVE_ONLY';assert all(r['status']=='D_ROWS_PHYSICALLY_VALIDATED' for r in reports.values());q2=reconcile(c,ctx,packets,rs,reports);assert q2['status']=='Q2_PENDING' and q2['d_status']=='D_RECONCILED_PHYSICAL_ONLY' and not q2['professional_verified'];
    with pytest.raises(AuthoringDenied):unblind_d(c,ctx,packets,rs,reports,owner_permission=True)
    for role,rep in reports.items():
        ws=[SemanticSlotWitnessD(c.physical_sha256,sha(packets[role].public),rep['raw_response_sha256'],row['slot'],PhysicalSpan(row['evidence_start'],row['evidence_end'],row['evidence_quote']),'Synthetic pertinence fixture') for row in rep['rows']];reports[role]=check_semantic_fixture(c,packets[role],rep,ws)
    with pytest.raises(AuthoringDenied):unblind_d(c,ctx,packets,rs,reports)
    assert not unblind_d(c,ctx,packets,rs,reports,owner_permission=True)['owner_approved']

@pytest.mark.parametrize('mode2,expected',[({'severity':'HIGH'},'BLOCK_MATERIAL'),({'score':1},'ADJUDICATION_PENDING'),({'missing':True},'Q2_PENDING'),({'quote':True},'Q2_PENDING')])
def test_q2_no_false_pass(integrated,mode2,expected):
    ctx=integrated[0];c,receipt,q,rs,packets,reports=whole(integrated,mode2=mode2);assert reconcile(c,ctx,packets,rs,reports)['d_status']==expected
    with pytest.raises(AuthoringDenied):unblind_d(c,ctx,packets,rs,reports,owner_permission=True)
    assert reconcile(c,ctx,packets,rs,{rs[0].role:reports[rs[0].role]})['d_status']=='Q2_PENDING'

def test_refinement_new_child_fresh_round(integrated):
    ctx,root,kw,router,policy,ledger,mode=integrated;c,receipt,q,rs,packets,reports=whole(integrated,mode2={'score':1});critique=reconcile(c,ctx,packets,rs,reports);orig=c.raw
    brief=kw['brief'];kw['brief']=replace(brief,intent=replace(brief.intent,document_intent='REFINE_EXISTING_DOCUMENT',parent_candidate_hash=c.physical_sha256));refctx=build(root,kw)
    with pytest.raises(AuthoringDenied):authorize_refine_request(refctx,c,critique,parent_context=ctx,parent_packets=packets,parent_reviewers=rs,parent_reports=reports,principal_ref='owner',attempt_id='rroot',arm='A0',round_limit=0,enabled=True)
    req=authorize_refine_request(refctx,c,critique,parent_context=ctx,parent_packets=packets,parent_reviewers=rs,parent_reports=reports,principal_ref='owner',attempt_id='rroot',arm='A0',round_limit=1,enabled=True);req,b,slots,rid,token=root_plan(refctx,router,policy,ledger,prefix='r',request=req)
    child,rr,result=ArtifactReviewApplicationService.refine_authoring_candidate_d(refctx,c,critique,router,req,b,ledger,token,policy,parent_context=ctx,parent_packets=packets,parent_reviewers=rs,parent_reports=reports,author_ref='refiner-fixture',arm='A0',round_limit=1,enabled=True);assert c.raw==orig and child.raw!=orig and child.parent_raw_sha256==c.physical_sha256 and child.envelope.lineage.parent_candidate_id==c.envelope.candidate_id and result['status']=='NEW_Q1_Q2_REQUIRED';assert q1(child,refctx)['status']=='REVIEW_REQUIRED'
    # Re-evaluate with NEW packets/aliases and NEW permits on child. Parent reports cannot be reused.
    w,cw=witnesses(refctx,child);q=candidate_quality_d(child,refctx,intent=w,coverage=cw,enabled=True);rs=reviewer_specs();new=blind_packets(child,refctx,q,rs);newreports={};mode['score']=4
    for r,slot in zip(rs,slots):
        er,ep=run_evaluator(child,refctx,new[r.role],r,slot,router,ledger,rid,policy,parent_receipt=rr,enabled=True);newreports[r.role]=validate_evaluator(child,refctx,new[r.role],r,er,ep)
    assert reconcile(child,refctx,new,rs,newreports)['d_status']=='D_RECONCILED_PHYSICAL_ONLY'
    with pytest.raises(AuthoringDenied):reconcile(child,refctx,new,rs,reports)


@pytest.mark.parametrize('origin',['MANUAL','IMPORT'])
def test_manual_import_requires_intent(candidate,origin):
    ctx,req,receipt,c=candidate;new=ArtifactReviewApplicationService.capture_manual_authoring_d(ctx,c.raw,author_ref='owner',origin_mode=origin,attempt_id='manual-a',enabled=True);assert new.envelope.origin.provider_id is None and new.envelope.provenance.prompt_ref is None and new.raw==c.raw and q1(new,ctx)['status']=='REVIEW_REQUIRED'
    with pytest.raises(AuthoringDenied):blind_packets(new,ctx,q1(new,ctx),reviewer_specs())

def test_literal_loss_and_fake_q1(candidate):
    ctx,req,receipt,c=candidate;w,cw=witnesses(ctx,c);q=q1(c,ctx,intent=w,coverage=cw);span=w.span
    assert fidelity(c,c.raw.replace(span.quote.encode(),b'changed'),required_literal_spans=(span,))['status']=='FIDELITY_BLOCK'
    with pytest.raises(AuthoringDenied):blind_packets(c,ctx,dict(q,coverage=[]),reviewer_specs())
