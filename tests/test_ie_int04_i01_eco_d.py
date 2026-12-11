"""ECO engineering slice: real common D call path, never professional evidence."""
from dataclasses import replace
import pytest
from devpilot_core.policy.authoring_budget import AuthoringDenied
from devpilot_core.policy.authoring_eco import plan_d, threshold_preview, SINGLE, DUAL
from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService as Wizard
from test_ie_int02_i05_engine import inputs, proposal
from test_ie_int02_i04_quality import integrated, witnesses, reviewer_specs, sandbox, fixture, setup, build, ROWS
from test_ie_int02_i03_routing import no_http


def start(data, mode, arm='A0', bad_slots=False):
    ctx,router,policy,ledger,trace,req,slots=inputs(data,arm)
    chosen=slots if mode==DUAL else slots[:1]
    if bad_slots: chosen=slots[:1]
    return Wizard.begin_authoring_round_d(ctx,router,ledger,policy,req,chosen,key='eco',expires_at=200,author_ref='author-fixture',enabled=True,q2_mode=mode)

@pytest.mark.parametrize('mode,arm,expected',[(SINGLE,'A0',2),(SINGLE,'B0-H',2),(DUAL,'A0',3),(DUAL,'B0-H',3)])
def test_modes_common_path(integrated,mode,arm,expected):
    rd=start(integrated,mode,arm);ctx,_,_,router,policy,ledger,trace=integrated
    w,cw=witnesses(ctx,rd.candidate);rs=reviewer_specs()[:expected-1]
    ev=Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=w,coverage=cw,reviewers=rs,enabled=True)
    assert len(trace['calls'])==expected
    assert len(ev['evaluations'])==expected-1 and set(ev['packets'])==set(plan_d(mode).roles)
    assert ev['q2']['status']=='Q2_PENDING' and not ev['q2']['professional_verified']
    assert ledger.snapshot(rd.reservation_id)['q2_mode']==mode
    p=proposal(integrated,rd,ev,w,cw,rs)
    assert not p['professional_verified'] and not p['source_write_allowed'] and not p['freeze_proposal']['owner_approved']
    if mode==SINGLE:
        assert ev['q2']['d_status']=='D_SINGLE_PHYSICAL_ONLY'
        assert ev['q2']['threshold_preview']['thresholds_satisfied']


def test_no_dual_downgrade(integrated):
    with pytest.raises(AuthoringDenied):start(integrated,DUAL,bad_slots=True)
    assert not integrated[-1]['calls']
    rd=start(integrated,DUAL);ctx,_,_,router,policy,ledger,trace=integrated
    w,cw=witnesses(ctx,rd.candidate)
    with pytest.raises(AuthoringDenied,match='Q2_MODE_BINDING_MISMATCH'):
        Wizard.evaluate_authoring_round_d(ctx,replace(rd,q2_mode=SINGLE,slots=rd.slots[:1]),router,ledger,policy,intent=w,coverage=cw,reviewers=reviewer_specs()[:1],enabled=True)
    assert len(trace['calls'])==1


def test_no_self_judge(integrated):
    rd=start(integrated,SINGLE);ctx,_,_,router,policy,ledger,trace=integrated;w,cw=witnesses(ctx,rd.candidate)
    rs=(replace(reviewer_specs()[0],actor_ref=rd.candidate.author_ref),)
    with pytest.raises(AuthoringDenied):Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=w,coverage=cw,reviewers=rs,enabled=True)
    assert len(trace['calls'])==1

@pytest.mark.parametrize('mode',['SINGLE_CALIBRATED','E','',None])
def test_unknown_or_unavailable_mode(mode):
    with pytest.raises(AuthoringDenied):plan_d(mode)

@pytest.mark.parametrize('scores,severity,expected', [([4,4,4],'NONE',True),([5,5,1],'NONE',False),([5,5,5],'HIGH',False),([5,5,5],'CRITICAL',False),([5,5,5],'MEDIUM',False),([3,5,5],'NONE',False),([4,4,3],'NONE',False)])
def test_exact_thresholds(scores,severity,expected):
    rows=[{'slot':str(i),'score':s,'severity':severity} for i,s in enumerate(scores)]
    p=threshold_preview(rows,('0','1','2'),('0',))
    assert p['thresholds_satisfied'] is expected and not p['professional_verified'] and not p['owner_approved']


def test_missing_duplicate_and_boolean_score():
    rows=[{'slot':'a','score':4,'severity':'NONE'}]
    for invalid in ([],rows+rows,[dict(rows[0],score=True)]):
        with pytest.raises(AuthoringDenied):threshold_preview(invalid,('a',),('a',))


def test_single_invalid_report_not_accepted(integrated):
    rd=start(integrated,SINGLE);ctx,_,_,router,policy,ledger,trace=integrated
    trace['missing']=True;w,cw=witnesses(ctx,rd.candidate)
    ev=Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=w,coverage=cw,reviewers=reviewer_specs()[:1],enabled=True)
    assert ev['q2']['d_status']=='Q2_PENDING' and not ev['q2']['professional_verified'] and len(trace['calls'])==2
