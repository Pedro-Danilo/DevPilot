"""D composition, not professional validation or authority."""
from dataclasses import replace
import json
import pytest
from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService as Wizard
from devpilot_core.application.artifact_review_service import ArtifactReviewApplicationService as Review
from devpilot_core.application.authoring_engine_d import _bound_receipt
from devpilot_core.modeling.authoring_d import AuthoringRequestD
from devpilot_core.policy.authoring_budget import DeferredSlotD, AuthoringDenied, sha
from devpilot_core.observability.trace_store import TraceStore
from devpilot_core.application.artifact_lifecycle_service import ArtifactLifecycleService
from pathlib import Path
from test_ie_int02_i04_quality import integrated, witnesses, reviewer_specs, sandbox, fixture, setup, build, ROWS


def inputs(data,arm='A0'):
    ctx,_,_,router,policy,ledger,mode=data;d=json.loads(ctx.common);t=d['TaskBrief'];p=d['profile']
    req=AuthoringRequestD.from_prompt_plan(ctx.a0 if arm=='A0' else ctx.b0,workspace_id=t['key']['workspace_id'],principal_ref='owner',role='AUTHOR',artifact_id=t['key']['artifact_id'],profile_version=p['profile_version'],attempt_id='i05-author')
    slots=tuple(DeferredSlotD('i05-'+str(i),role,req.workspace_id,req.principal_ref,req.artifact_id,req.profile_version,req.source_set_sha256,req.request_sha256,req.role,6000,2000,'0') for i,role in enumerate(('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY')))
    return ctx,router,policy,ledger,mode,req,slots


def start(data,arm='A0'):
    ctx,router,policy,ledger,mode,req,slots=inputs(data,arm)
    rd=Wizard.begin_authoring_round_d(ctx,router,ledger,policy,req,slots,key='i05',expires_at=200,author_ref='author-fixture',enabled=True)
    return rd


def evaluate(data,rd):
    ctx,_,_,router,policy,ledger,_=data
    w,cw=witnesses(ctx,rd.candidate);rs=reviewer_specs()
    ev=Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=w,coverage=cw,reviewers=rs,enabled=True)
    return ev,w,cw,rs


def proposal(data,rd,ev,w,cw,rs,**changes):
    ctx,_,_,_,_,ledger,_=data;c=rd.candidate
    lc=ArtifactLifecycleService(Path(__file__).resolve().parents[1]);params=dict(lifecycle=lc,lifecycle_policy_sha256=sha(lc.resolved_policy_path.read_bytes()),current_candidate_id=c.envelope.candidate_id,intent=w,coverage=cw,reviewers=rs,rendered=c.raw,owner_bytes=None,current_candidate_sha256=c.physical_sha256,enabled=True);params.update(changes)
    return Review.prepare_authoring_review_d(ctx,rd,ev,ledger,**params)


@pytest.mark.parametrize('arm',['A0','B0-H'])
def test_common_engine_and_review(integrated,arm,tmp_path):
    rd=start(integrated,arm);ev,w,cw,rs=evaluate(integrated,rd);p=proposal(integrated,rd,ev,w,cw,rs)
    assert rd.candidate.envelope.origin.model_id==rd.receipt['route_binding']['model_id']=='mock-deterministic-v1'
    assert rd.candidate.route_sha256==rd.receipt['route_sha256'] and len(integrated[-1]['calls'])==3
    assert p['status']=='REVIEW_REQUIRED' and p['private_evidence']['raw']==rd.candidate.raw and p['private_evidence']['q2']['d_status']=='D_RECONCILED_PHYSICAL_ONLY'
    assert p['freeze_proposal']['status']=='DEFERRED_NO_EXECUTABLE_PLAN' and p['freeze_proposal']['plan_id'] is None and not p['freeze_proposal']['frozen'] and not p['freeze_proposal']['owner_approved'] and not p['source_write_allowed'] and p['candidate_store']=='DEFER_NOT_ENABLED'
    assert all(x['usage_real']=='UNKNOWN' for x in p['sanitized_evidence']['receipts'])
    store=TraceStore(tmp_path/'trace_fixture');store.record_span(p['span']);rows=store.list_spans(trace_id=p['trace'].trace_id);assert len(rows)==1
    txt=json.dumps(rows,ensure_ascii=False);assert 'Conservar el historial' not in txt and 'author-fixture' not in txt and 'session1' not in txt and 'judge1' not in txt and rd.candidate.physical_sha256 in txt
    assert not (tmp_path/'candidate.sqlite').exists()
    with pytest.raises(AuthoringDenied):proposal(integrated,rd,ev,w,cw,rs,current_candidate_sha256='f'*64)
    with pytest.raises(AuthoringDenied):proposal(integrated,rd,ev,w,cw,rs,current_candidate_id='other')
    with pytest.raises(AuthoringDenied):proposal(integrated,rd,ev,w,cw,rs,lifecycle_policy_sha256='a'*64)
    assert p['freeze_proposal']['required_canonical_transition']['from']=='APPROVED' and p['freeze_proposal']['required_canonical_transition']['to']=='FROZEN'
    changed=proposal(integrated,rd,ev,w,cw,rs,owner_bytes=rd.candidate.raw.replace(b'Conservar',b'Eliminar'));assert changed['status']=='BLOCK' and not changed['private_evidence']['post_owner']['previous_q2_reusable']
    bad=dict(ev,q2=dict(ev['q2'],owner_approved=True))
    with pytest.raises(AuthoringDenied):proposal(integrated,rd,bad,w,cw,rs)
    with pytest.raises(AuthoringDenied):proposal(integrated,rd,ev,w,cw,rs,enabled=False)
    with pytest.raises(AuthoringDenied):start(integrated,arm)


@pytest.mark.parametrize('field,value',[('usage_real',None),('response_sha256','f'*64),('route_sha256','e'*64),('simulated_tokens',None),('status','RESULT_UNCERTAIN')])
def test_receipt_tamper(integrated,field,value):
    rd=start(integrated);bad=dict(rd.receipt);bad[field]=value
    with pytest.raises(AuthoringDenied):_bound_receipt(rd.request,bad,integrated[5],rd.reservation_id)


def test_flags_and_catalog_default(integrated):
    ctx,router,policy,ledger,mode,req,slots=inputs(integrated)
    with pytest.raises(AuthoringDenied,match='FLAG_OFF'):Wizard.begin_authoring_round_d(ctx,router,ledger,policy,req,slots,key='i05',expires_at=200,author_ref='author-fixture')
    real,_,_,_=fixture()
    with pytest.raises(AuthoringDenied,match='CONTEXT_WINDOW_EXCEEDED'):Wizard.begin_authoring_round_d(ctx,real,ledger,policy,req,slots,key='i05',expires_at=200,author_ref='author-fixture',enabled=True)
    assert not mode['calls']


def test_no_q2_on_missing_intent(integrated):
    rd=start(integrated);ctx,_,_,router,policy,ledger,mode=integrated;ev=Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=None,coverage=(),reviewers=reviewer_specs(),enabled=True)
    assert ev['q2']['d_status']=='Q1_NOT_ELIGIBLE' and len(mode['calls'])==1 and set(ledger.snapshot(rd.reservation_id)['states'].values())=={'SETTLED','CANCELLED'}
    p=proposal(integrated,rd,ev,None,(),reviewer_specs());assert p['status']=='REVIEW_REQUIRED' and p['freeze_proposal']['approval_id'] is None


def test_partial_author_does_not_evaluate(integrated,monkeypatch):
    from devpilot_core.modeling.mock_adapter import MockModelAdapter
    original=MockModelAdapter.generate
    def partial(self,request):
        return replace(original(self,request),ok=False,metadata={'finish_reason':'TRUNCATED'})
    monkeypatch.setattr(MockModelAdapter,'generate',partial)
    rd=start(integrated);ctx,_,_,router,policy,ledger,mode=integrated
    assert rd.candidate.capture_status=='CAPTURED_INCOMPLETE' and rd.candidate.raw==rd.receipt['raw_bytes']
    assert set(ledger.snapshot(rd.reservation_id)['states'].values())=={'UNCERTAIN','CANCELLED'}
    with pytest.raises(AuthoringDenied):Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=None,coverage=(),reviewers=reviewer_specs(),enabled=True)
    assert len(mode['calls'])==1


def test_cross_workspace_slot_denied_before_author(integrated):
    ctx,router,policy,ledger,mode,req,slots=inputs(integrated)
    slots=(replace(slots[0],artifact_id='foreign'),slots[1])
    with pytest.raises(AuthoringDenied,match='PIPELINE_SCOPE_MISMATCH'):Wizard.begin_authoring_round_d(ctx,router,ledger,policy,req,slots,key='i05',expires_at=200,author_ref='author-fixture',enabled=True)
    assert not mode['calls']


def test_no_candidate_store_or_writer_in_round(integrated,monkeypatch):
    from devpilot_core.generation.lifecycle_store import CandidateLifecycleStore
    from devpilot_core.application.workspace_edit_execution_service import WorkspaceEditExecutionApplicationService
    from devpilot_core.application.artifact_lifecycle_service import ArtifactLifecycleService
    def forbidden(*a,**k):raise AssertionError('Unexpected authority or storage')
    monkeypatch.setattr(CandidateLifecycleStore,'__init__',forbidden)
    monkeypatch.setattr(WorkspaceEditExecutionApplicationService,'apply',forbidden)
    monkeypatch.setattr(ArtifactLifecycleService,'transition',forbidden)
    rd=start(integrated);ev,w,cw,rs=evaluate(integrated,rd);p=proposal(integrated,rd,ev,w,cw,rs)
    assert p['candidate_store']=='DEFER_NOT_ENABLED' and not p['source_write_allowed']
    # Missing secondary receipt cannot manufacture a report or pass.
    bad=dict(ev,evaluations={rs[0].role:ev['evaluations'][rs[0].role]})
    with pytest.raises(AuthoringDenied,match='Q2_PENDING'):proposal(integrated,rd,bad,w,cw,rs)
