"""COR01: bootstrap-bound intake, ordinary authenticated D/E, no provider calls."""
import json
from pathlib import Path
from devpilot_core.application import authoring_workspace_e as ws
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from devpilot_core.policy.authoring_budget import sha
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status, post


def snapshot(root,target):
    # Read-only status must not register sources or create acts.
    return {str(p):sha(p.read_bytes()) for folder in (root/'outputs/workspaces',root/'outputs/authoring_e',root/'outputs/pre_code_wizard',target/'docs') for p in folder.rglob('*') if p.is_file()}


def test_approved_intake_automatically_resolved_and_registered_on_explicit_configure(wizard_runtime,monkeypatch):
    root,target,c,h,need,_=wizard_runtime
    from devpilot_core.modeling import authoring_e
    from devpilot_core.modeling.mock_adapter import MockModelAdapter
    def deny(*args,**kwargs):raise AssertionError('No model calls during source configuration')
    monkeypatch.setattr(authoring_e,'_https_post',deny)
    monkeypatch.setattr(MockModelAdapter,'generate',deny)
    before=snapshot(root,target);p=status(c,h);assert snapshot(root,target)==before
    for mode in ('authoring_d','authoring_e'):
        v=p[mode];assert v['required_sources']==['owner-constraints'],v
        assert v['source_resolution']['verified']==2 and v['source_resolution']['pending']==1
        rows={x['id']:x for x in v['confirmed_sources']}
        assert rows['business-need']['text']==need
        assert rows['business-need']['state']=='BOOTSTRAP_VERIFIED_PENDING_REGISTRATION'
        context=json.loads(rows['project-context']['text']);assert context['project_id']==target.name
        assert context['technology_decision_status']=='deferred-to-architecture'
        assert 'business_need' not in context and 'model_policy' not in context
    assert not (target/'docs/00_intake').exists()
    # Client cannot replace the approved source, even though it knows its ID.
    post(c,h,'discovery',{'mode':'IE_D','e_action':'configure','e_policy':{'sources':{'owner-constraints':'Sin restricciones empresariales adicionales definidas.','business-need':'Alteración no autorizada'},'strategy':'A0'}},409)
    assert not (target/'docs/00_intake').exists()
    post(c,h,'discovery',{'mode':'IE_D','e_action':'configure','e_policy':{'sources':{'owner-constraints':'Sin restricciones empresariales adicionales definidas.'},'strategy':'A0'}})
    repo=WorkspaceEngineeringStateRepository(root,registry_path=ws.legacy.REG);state=repo.load(target.name)
    assert len(state.artifacts)==3
    rows={x['artifact_id']:x for x in state.artifacts}
    for sid in ('business-need','project-context'):
        row=rows[sid];assert any(ref.startswith('BOOTSTRAP_METADATA_SHA256:') for ref in row['evidence_refs']);assert sha((target/row['source_ref']).read_bytes())==row['fingerprint']
    assert (target/'docs/00_intake/business-need.txt').read_text(encoding='utf-8')==need
    p=status(c,h);assert p['authoring_e']['required_sources']==[];assert all(x['state']=='REGISTERED_FROZEN' for x in p['authoring_e']['confirmed_sources'])
    assert not p['authoring_e']['network_enabled']
    after=snapshot(root,target);status(c,h);assert snapshot(root,target)==after


def test_intake_metadata_drift_fails_closed_without_sources(wizard_runtime):
    root,target,c,h,_,_=wizard_runtime
    path=target/'.devpilot/project.yaml';path.write_bytes(path.read_bytes()+b'\n# drift\n')
    before=snapshot(root,target);p=status(c,h)
    for mode in ('authoring_d','authoring_e'):
        v=p[mode];assert v['status'] in ('D_PREFLIGHT_BLOCK','E_PREFLIGHT_BLOCK'),v
        assert not v.get('allowed_actions') and 'E_INTAKE_METADATA_DRIFT' in v['next_action']
    assert snapshot(root,target)==before
    assert not (target/'docs/00_intake').exists()


def test_automatic_source_helper_rejects_wrong_hash_and_identity(tmp_path):
    p=tmp_path/'project';(p/'.devpilot').mkdir(parents=True);f=p/'.devpilot/project.yaml'
    f.write_bytes(b'project_id: project\nproject_name: "Proyecto"\nbusiness_need_encoding: json-string-v1\nbusiness_need: "Necesidad"\n')
    r={'project_id':'project','entry_mode':'CREATE_NEW','status':'PASS','target_root':str(p),'target_inventory':[{'path':'.devpilot/project.yaml','sha256':sha(f.read_bytes()),'bytes':f.stat().st_size}]}
    assert ws._bootstrap_source_texts(p,'project',r)[0]['business-need']=='Necesidad'
    import pytest
    with pytest.raises(ValueError,match='E_INTAKE_BOOTSTRAP_IDENTITY'):ws._bootstrap_source_texts(p,'wrong',r)
    f.write_bytes(f.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='E_INTAKE_METADATA_DRIFT'):ws._bootstrap_source_texts(p,'project',r)
