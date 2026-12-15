"""Ledger-level no-egress regression for exact binding and conditional cap."""
import pytest
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.policy.authoring_budget import AuthoringDenied,canonical,digest
H='a'*64; C='b'*64; R='c'*64; OTHER='d'*64
CAPS={'AUTHOR':600,'EVALUATOR_PRIMARY':650,'REFINER':800,'REEVAL_PRIMARY':650}
INITIAL={k:CAPS[k] for k in ('AUTHOR','EVALUATOR_PRIMARY')}
GRANT={'sha256':H,'max_micro_usd':2000,'max_dispatches':4,'conditional_phase_caps':True}

def test_binding_not_workspace(tmp_path):
    l=DurableAuthoringBudget(tmp_path/'ledger.db',workspace='w',cap=5000)
    assert not l.has_binding(H)
    l.reserve(C,H,INITIAL,limited_authority=GRANT,phase_caps=CAPS)
    assert l.has_binding(H) and not l.has_binding(OTHER)
    assert DurableAuthoringBudget(l.path,workspace='w',cap=5000,read_only=True).has_binding(H)

def test_conditional_caps_only_with_grant(tmp_path):
    l=DurableAuthoringBudget(tmp_path/'ledger.db',workspace='w',cap=5000)
    with pytest.raises(AuthoringDenied,match='E_PHASE_GRANT_INVALID'):l.reserve(C,H,INITIAL,limited_authority={k:v for k,v in GRANT.items() if k!='conditional_phase_caps'},phase_caps=CAPS)
    assert l.reserve(C,H,INITIAL,limited_authority=GRANT,phase_caps=CAPS)
    assert not l.reserve(C,H,INITIAL,limited_authority=GRANT,phase_caps=CAPS)
    assert l.phase_state(C)['PHASE_PLAN']['conditional_phase_caps']
    assert len(l.view(C)['attempts'])==2

def test_conditional_caps_cannot_exceed_cycle_max(tmp_path):
    l=DurableAuthoringBudget(tmp_path/'ledger.db',workspace='w',cap=5000)
    l.reserve(C,H,INITIAL,limited_authority=GRANT,phase_caps=CAPS)
    def reserve(role,cost):return l.reserve_phase_request(C,binding=H,role=role,request=R,input_upper=10,output_upper=10,cost=cost,token_limit=1000)
    for role in INITIAL:
        reserve(role,INITIAL[role]);l.claim(C,role,R,INITIAL[role],binding=H);l.record(C,role,R,cost=INITIAL[role],raw=b'wire',receipt=canonical({'raw_sha256':H}))
    verdict={'status':'repair'};l.checkpoint(C,'ADJUDICATION',verdict);l.confirm_refinement(C,binding=H,raw_sha256=H,adjudication_sha256=digest(verdict),refiner_request_sha256=R)
    with pytest.raises(AuthoringDenied,match='E_PHASE_SUPPLEMENTAL_BUDGET'):reserve('REFINER',800)
    assert len(l.view(C)['attempts'])==2
