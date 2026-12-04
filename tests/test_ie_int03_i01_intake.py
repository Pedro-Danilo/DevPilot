"""Offline source admission seam; no UI or runtime authorization credit."""
from dataclasses import replace
import json
import shutil
import pytest
from devpilot_core.validation.authoring_identity import (
    AuthoringAuthorityReader, StagingIntakeD, SourceRequest, IdentityBlock, sha,
    ArtifactKey, AuthoringIntent,
)
from devpilot_core.identity.auth_models import AuthenticatedPrincipal
from devpilot_core.workspace.environment_discovery import EnvironmentDiscoveryService
from devpilot_core.workspace.project_bootstrap_execution import BootstrapExecutionInput, ProjectBootstrapExecutor
from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
from devpilot_core.rag.authoring_context import TaskBrief, Facet, EvidenceLink, ProfileBinding, ContextBudgetPlan
from devpilot_core.rag.context_pack_v2 import ContextPackV2Builder
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _platform, _intake, _activate

PINS = ('.devpilot/docs_governance/source_registry.json', '.devpilot/docs_governance/documentation_authority_graph.json', '.devpilot/workspaces/workspace_registry.json', '.devpilot/identity/server_rbac_policy_catalog.json')

@pytest.fixture
def intake(tmp_path, monkeypatch):
    p = _platform(tmp_path); root = p.rename(tmp_path/'s')
    parent = tmp_path/'w'; parent.mkdir(); target = parent/'community-library-d-fixture'
    payload = _intake(target)
    payload.update(project_id=target.name, project_name='Community library D fixture', business_need='Organizar préstamos de libros y consultas de disponibilidad para una biblioteca vecinal.')
    plan_result = EnvironmentDiscoveryService(root, allowed_roots=(parent,)).build_bootstrap_plan(payload)
    assert plan_result.ok, plan_result.to_dict()
    plan = plan_result.data['bootstrap_plan']
    result = ProjectBootstrapExecutor(root, allowed_roots=(parent,)).execute(BootstrapExecutionInput(
        intake=payload, bootstrap_plan=plan, plan_hash=plan['plan_hash'], preimage_hash='offline-fixture',
        approval_id='offline-fixture-approval', actor_id='local-owner', role_at_decision='owner'))
    assert result.ok, result.to_dict()
    _activate(root,target,monkeypatch)
    registry = root/'outputs/runtime/active_workspace_registry.json'
    receipt = target/'.devpilot/bootstrap-execution.json'; raw=(target/'README.md').read_bytes()
    permit = StagingIntakeD(target.name,target,parent,sha(registry.read_bytes()),sha(receipt.read_bytes()),sha(raw),'offline-fixture-approval',plan['plan_hash'],'local-owner','a'*64)
    principal = AuthenticatedPrincipal('local-owner','owner','Owner',('owner',),(target.name,))
    pins={x:sha((root/x).read_bytes()) for x in PINS}
    reader=AuthoringAuthorityReader(root,authority_pins=pins,staging_intake=permit,enabled=True)
    state=reader.repository.load(target.name)
    return root,target,reader,principal,SourceRequest(target.name,'project-intake',sha(raw),state.sequence),pins,permit

def test_bootstrap_intake_exact_without_freeze(intake):
    root,target,reader,p,req,_,permit=intake
    state=reader.repository.load(target.name)
    assert state.current_step=='idea-intake' and not state.artifacts
    meta,raw=reader._authorize_sources_snapshot(p,target.name,(req,))
    assert raw['project-intake']==(target/'README.md').read_bytes()
    assert meta['sources'][0]['authority']=='PRODUCT_D_APPROVED_INTAKE'
    assert meta['sources'][0]['bootstrap_receipt_sha256']==permit.bootstrap_receipt_sha256
    assert not meta['write_allowed'] and not meta['egress_allowed']
    assert reader.repository.load(target.name)==state

@pytest.mark.parametrize('kind',['source','receipt','registry','scope','role','actor','sequence','source_id','receipt_pin','budget'])
def test_intake_fail_closed(intake,kind):
    root,target,reader,p,req,pins,permit=intake
    if kind=='source': (target/'README.md').write_text('changed')
    elif kind=='receipt': (target/'.devpilot/bootstrap-execution.json').write_text('{}')
    elif kind=='registry': (root/'outputs/runtime/active_workspace_registry.json').write_text('{}')
    elif kind=='scope': p=replace(p,workspace_scopes=('other',))
    elif kind=='role': p=replace(p,roles=('developer',))
    elif kind=='actor': p=replace(p,actor_id='other')
    elif kind=='sequence': req=replace(req,state_sequence=req.state_sequence+1)
    elif kind=='source_id': req=replace(req,source_id='other')
    elif kind=='receipt_pin': reader=AuthoringAuthorityReader(root,authority_pins=pins,staging_intake=replace(permit,bootstrap_receipt_sha256='b'*64),enabled=True)
    with pytest.raises(IdentityBlock):
        reader._authorize_sources_snapshot(p,target.name,(req,),max_total_bytes=1 if kind=='budget' else 4000000)

@pytest.mark.parametrize('family',['product-vision','business-case'])
def test_context_admission_specific_family(intake,family):
    root,target,reader,p,req,_,_=intake
    cat=root/'docs/validation/artifact_profiles.json'; row=next(x for x in json.loads(cat.read_bytes())['authoring_bindings']['bindings'] if x['semantic_type']==family)
    key=ArtifactKey(target.name,family,row['stage'],'fixture-vision')
    profile=ArtifactProfileRegistry(root).resolve_authoring(key,catalog_sha256=sha(cat.read_bytes()),profile_version=row['profile_version'],rubric_version=row['rubric']['version'],enabled=True)
    facets=tuple(Facet(x,'primary',critical=i==0) for i,x in enumerate(profile.obligations))
    quote='Organizar préstamos de libros y consultas de disponibilidad para una biblioteca vecinal.'
    raw=(target/'README.md').read_bytes(); start=raw.index(quote.encode())
    links=(EvidenceLink(profile.obligations[0],'primary','project-intake',start,start+len(quote.encode()),quote,'FACT'),)
    brief=TaskBrief('fixture-brief',AuthoringIntent(family,'CREATE_NEW_DOCUMENT',profile.obligations,('No inventar decisiones',),profile.profile_version),'Preparar una propuesta de prueba','Owner',('D fixture',),('project-intake',),facets,('FIXTURE-D',))
    kw=dict(authority=reader,principal=p,key=key,binding=ProfileBinding(profile.catalog_sha256,profile.profile_version,profile.rubric_version),brief=brief,requests=(req,),links=links,budget=ContextBudgetPlan(500000,125000,4096,'a'*64),enabled=True)
    if family!='product-vision':
        with pytest.raises(IdentityBlock,match='SOURCE_AUTHORITY_BLOCK'): ContextPackV2Builder(root).build_authoring(**kw)
    else:
        ctx=ContextPackV2Builder(root).build_authoring(**kw)
        assert not ctx.egress_allowed and not ctx.semantic_coverage_verified
        assert json.loads(ctx.common)['EvidencePack']['sources'][0]['literal_source_data'].encode()==raw
