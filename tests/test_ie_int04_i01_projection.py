from devpilot_core.application.guided_sdlc_service import GuidedSDLCApplicationService as Service
import pytest

@pytest.mark.parametrize('state',['MISSING','DRAFT','APPROVAL_REQUIRED','APPROVED','APPLIED'])
def test_implemented_workbench_navigation_preserves_authority(state):
    original={'reason_code':'ARTIFACTS_NOT_READY','disabled_reason':'STEP_WORKBENCH_NOT_IMPLEMENTED_IN_GSDLC_01_C','kind':'CONTINUE_STEP','source_state_fingerprint':'fixture','priority':50}
    profile={'available':True,'server_authoritative':True,'current_stage_id':'product-vision','statuses':{'product-vision':state}}
    result=Service._pre_code_workbench_next(original,profile)
    assert result['navigation_target']=='pre-code' and result['kind']=='CONTINUE_STEP'
    assert result['reason_code']=='PRE_CODE_STAGE_'+state
    assert result['source_state_fingerprint']=='fixture'
    assert not result['mutating'] and not result['executes_action'] and result['transition_id'] is None
    assert original['disabled_reason']=='STEP_WORKBENCH_NOT_IMPLEMENTED_IN_GSDLC_01_C'

@pytest.mark.parametrize('reason',['STALE_SOURCE','RBAC_DENY','TRANSITION_READY'])
def test_real_workflow_reasons_are_not_hidden(reason):
    original={'reason_code':reason,'available':False}
    profile={'available':True,'server_authoritative':True,'current_stage_id':'product-vision','statuses':{'product-vision':'DRAFT'}}
    assert Service._pre_code_workbench_next(original,profile) is original

@pytest.mark.parametrize('profile',[{}, {'available':True}, {'available':True,'server_authoritative':True,'current_stage_id':'unknown'}, {'available':True,'server_authoritative':True,'current_stage_id':'product-vision','statuses':{'product-vision':'FROZEN'}}])
def test_unknown_profile_or_finished_stage_does_not_grant_navigation(profile):
    original={'reason_code':'ARTIFACT_WORK_PENDING','disabled_reason':'STEP_WORKBENCH_NOT_IMPLEMENTED_IN_GSDLC_01_C','kind':'CONTINUE_STEP','available':False}
    assert Service._pre_code_workbench_next(original,profile) is original
