"""Catalog persistence/isolation and negative transitions on disposable workspaces."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from copy import deepcopy
from pathlib import Path
import json
import shutil
import pytest
from devpilot_core.application.pre_code_catalog import PreCodeCatalog
from devpilot_core.application.pre_code_boundary import load_pre_code_boundary
from devpilot_core.application import authoring_workspace_e
from devpilot_core.validation.authoring_identity import IdentityBlock,sha
from test_devpl_gsdlc_05_e_pre_code_wizard import env,ROOT,_content

WS='gsdlc05e-fixture'

@pytest.fixture
def selected(env):
    root,target,auth,issue,service=env
    shutil.copytree(ROOT/'docs/standards/mipsoftware',root/'docs/standards/mipsoftware')
    wizard=service.pre_code_wizard
    state=wizard._initial_state(WS,catalog_selection=PreCodeCatalog(root).pin('2.0.0'))
    wizard._write_state(WS,state)
    return env

def test_selection_restarts_and_get_is_read_only(selected):
    root,target,auth,issue,service=selected;wizard=service.pre_code_wizard
    path=wizard._state_path(WS);before=path.read_bytes()
    result=service.guided_pre_code_status(effective_roles=['owner'],workspace_scopes=[WS])
    assert result.ok,result.to_dict()
    projection=result.data['pre_code']
    assert projection['catalog_version']=='2.0.0' and len(projection['stages'])==15
    assert projection['current_stage_id']=='discovery'
    assert projection['readiness']['mandatory_stages_total']==15
    assert projection['readiness']['operative_stages_total']==10
    assert projection['readiness']['planned_stages_total']==5
    assert not projection['readiness']['pre_code_ready']
    assert path.read_bytes()==before
    restarted=type(wizard)(root,documents=wizard.documents,reviews=wizard.reviews,
        executions=wizard.executions,approval_auth_store=auth.store)
    assert restarted._load_state(WS)['catalog_selection']==json.loads(before)['catalog_selection']
    assert len(restarted._stages)==15
    boundary=load_pre_code_boundary(root,WS)
    assert boundary['mandatory_stages_total']==15 and boundary['current_stage_id']=='discovery'
    assert not boundary['pre_code_ready'] and path.read_bytes()==before

@pytest.mark.parametrize('stage',['scope','domain-rules','technology-options','mvp-scope','../product-vision'])
def test_no_future_alias_or_path_skip(selected,stage):
    root,target,auth,issue,service=selected
    before=service.pre_code_wizard._state_path(WS).read_bytes();actor=issue.context.principal.actor_id
    result=service.guided_pre_code_save_draft(stage_id=stage,content=_content('test',['Propósito']),
        mode='IMPORT',actor=actor,actor_role='owner',session_principal=actor,
        effective_roles=['owner'],workspace_scopes=[WS])
    assert not result.ok
    assert service.pre_code_wizard._state_path(WS).read_bytes()==before
    assert not list((target/'docs').rglob('*.md'))

def test_workspace_context_does_not_bleed_between_threads(selected):
    root,target,auth,issue,service=selected;wizard=service.pre_code_wizard
    selected_state=wizard._load_state(WS)
    legacy_state=wizard._initial_state('legacy-workspace')
    barrier=Barrier(2)
    def read(ws,state):
        wizard._bind_catalog(ws,state);barrier.wait(timeout=10)
        return wizard.catalog['profile_id'],tuple(s['stage_id'] for s in wizard._stages)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(read,WS,selected_state);b=pool.submit(read,'legacy-workspace',legacy_state)
        first,second=a.result(),b.result()
    assert first[0]=='guided-pre-code-profile-v2' and len(first[1])==15
    assert second[0]=='guided-pre-code-manual-v1' and len(second[1])==7
    with pytest.raises(IdentityBlock,match='WORKSPACE_MISMATCH'):wizard._bind_catalog('foreign',selected_state)

@pytest.mark.parametrize('pin',[None,{'schema':'IE-PRECODE-CATALOG-PIN/1','version':'2.0.0','sha256':'0'*64}])
def test_corrupt_or_stale_selection_never_resets_to_legacy(selected,pin):
    _,_,_,_,service=selected;wizard=service.pre_code_wizard;path=wizard._state_path(WS)
    state=json.loads(path.read_bytes());state['catalog_selection']=pin
    path.write_text(json.dumps(state),encoding='utf8');before=path.read_bytes()
    result=service.guided_pre_code_status(effective_roles=['owner'],workspace_scopes=[WS])
    assert not result.ok and path.read_bytes()==before

def test_successor_cannot_inherit_i01_e_scope(selected):
    root,target,auth,issue,service=selected
    with pytest.raises(ValueError,match='E_FAMILY_GOVERNANCE_SCOPE_EXTENSION_REQUIRED'):
        authoring_workspace_e.scope(service,issue.context.principal,issue.context)
    assert not (root/'outputs/authoring_e'/WS).exists()


def test_explicit_legacy_pin_keeps_seven_step_semantics(selected):
    root,_,_,_,service=selected;wizard=service.pre_code_wizard
    state=wizard._initial_state(WS,catalog_selection=PreCodeCatalog(root).pin('1.5.0'))
    wizard._write_state(WS,state)
    result=service.guided_pre_code_status(effective_roles=['owner'],workspace_scopes=[WS])
    assert result.ok,result.to_dict()
    projection=result.data['pre_code']
    assert projection['catalog_kind']=='LEGACY' and len(projection['stages'])==7
    assert projection['readiness']['planned_stages_total']==0
    assert not any(r['stage_id']=='mip-full-pre-code' for r in projection['readiness']['blockers'])
