"""Catalogue-driven namespace reconciliation and read-only preflight."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import subprocess
import pytest
from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService as Wizard
from devpilot_core.application.authoring_workspace_e import _lifecycle_block_code

def git(root,*args):return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.STDOUT)

@pytest.fixture
def fixture(tmp_path):
    root=tmp_path/'platform';root.mkdir();ws=tmp_path/'project';ws.mkdir();git(ws,'init','-q');(ws/'docs').mkdir()
    stages=[dict(stage_id='acceptance',relative_path='docs/03_acceptance/acceptance_scenarios.md',operative=True,allowed_modes=['IMPORT']),dict(stage_id='future',relative_path='docs/05_future/nested/spec.md',operative=True,allowed_modes=['IMPORT']),dict(stage_id='planned',relative_path='docs/06_planned/no.md',operative=False,allowed_modes=[])]
    class TestWizard(Wizard):
        @property
        def _stages(self):return stages
        def _bind_catalog(self,workspace_id,state):return None
        def _load_state(self,workspace_id):return {}
        def _stage_descriptor(self,state,stage_id):return next(x for x in stages if x['stage_id']==stage_id)
    w=object.__new__(TestWizard);w.root=root
    return w,ws

def test_preflight_no_write_and_catalog_reconciliation(fixture):
    w,ws=fixture;before=git(ws,'status','--porcelain=v1','-z');kw=dict(workspace_id='test',workspace_root=ws)
    got=w.destination_preflight(**kw,stage_id='acceptance');assert got.ok,got.to_dict();assert not (ws/'docs/03_acceptance').exists()
    result=w._reconcile_governed_parents(**kw);assert result.ok,result.to_dict();assert (ws/'docs/03_acceptance').is_dir() and (ws/'docs/05_future/nested').is_dir();assert not (ws/'docs/06_planned').exists();assert not (ws/'docs/03_acceptance/acceptance_scenarios.md').exists()
    assert git(ws,'status','--porcelain=v1','-z')==before
    again=w._reconcile_governed_parents(**kw);assert again.ok and again.data['structure_reconciliation']['directories_created']==[]

def test_collision_blocks_before_writes(fixture):
    w,ws=fixture;(ws/'docs/03_acceptance').write_text('preserve');kw=dict(workspace_id='test',workspace_root=ws)
    r=w.destination_preflight(**kw,stage_id='acceptance');assert not r.ok;assert 'COLLISION_BLOCK' in _lifecycle_block_code('E_LIFECYCLE_DRAFT_BLOCK',r);assert not (ws/'docs/05_future').exists();assert (ws/'docs/03_acceptance').read_text()=='preserve'

def test_destination_directory_collision(fixture):
    w,ws=fixture;(ws/'docs/03_acceptance/acceptance_scenarios.md').mkdir(parents=True);r=w.destination_preflight(workspace_id='test',workspace_root=ws,stage_id='acceptance');assert not r.ok and r.findings[0].id=='PRE_CODE_DESTINATION_COLLISION_BLOCK'

def test_rollback_on_mkdir_failure(fixture):
    w,ws=fixture;original=Path.mkdir
    def fail(path,*a,**k):
        if path.name=='nested':raise OSError('synthetic fault')
        return original(path,*a,**k)
    with patch.object(Path,'mkdir',fail):r=w._reconcile_governed_parents(workspace_id='test',workspace_root=ws)
    assert not r.ok and not (ws/'docs/05_future').exists() and not (ws/'docs/03_acceptance').exists();assert (ws/'docs').is_dir()

def test_reparse_or_link_boundary(fixture):
    w,ws=fixture;target=ws/'docs/03_acceptance'
    # Inject platform-neutral reparse detection; never require Windows symlink privileges.
    original=w._structure_unsafe
    with patch.object(w,'_structure_unsafe',side_effect=lambda p:p==target or original(p)):
        r=w.destination_preflight(workspace_id='test',workspace_root=ws,stage_id='acceptance')
    assert not r.ok and not target.exists();assert 'SYMLINK_BLOCK' in _lifecycle_block_code('E_LIFECYCLE_DRAFT_BLOCK',r)
