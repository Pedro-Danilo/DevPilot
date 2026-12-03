from dataclasses import replace
import json
from pathlib import Path
import shutil
import pytest
from devpilot_core.validation.authoring_identity import (ArtifactKey, AuthoringIntent, AuthoringAuthorityReader, SourceRequest, IdentityBlock, sha, strict_json, mip_coverage)
from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
from devpilot_core.validation.project_profile import ProjectFacts
from devpilot_core.guided_sdlc.mip_lifecycle import MIPWorkflowRegistry
from devpilot_core.guided_sdlc.models import WorkspaceEngineeringState
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from devpilot_core.identity.auth_models import AuthenticatedPrincipal
ROOT = Path(__file__).resolve().parents[1]
CAT = ROOT/'docs/validation/artifact_profiles.json'
ROWS = json.loads(CAT.read_bytes())['authoring_bindings']['bindings']

def resolved(row, **kwargs):
    opts=dict(catalog_sha256=sha(CAT.read_bytes()),profile_version=row['profile_version'],rubric_version=row['rubric']['version'],enabled=True)
    opts.update(kwargs)
    return ArtifactProfileRegistry(ROOT).resolve_authoring(ArtifactKey('ws-a',row['semantic_type'],row['stage'],'same-name'),**opts)

@pytest.mark.parametrize('row',ROWS,ids=[r['semantic_type'] for r in ROWS])
def test_binding(row):
    p=resolved(row)
    assert p.profile_id==row['profile_id'] and p.rubric_slots==tuple(row['rubric']['slots'])
    c=mip_coverage(ROOT,p,expected_registry_version=MIPWorkflowRegistry(ROOT).registry_version)
    assert not c['phase_advance_allowed'] and set(c['uncovered_ids'])==set(c['required_ids'])-set(c['mapped_ids'])
    AuthoringIntent(p.key.semantic_type,'CREATE_NEW_DOCUMENT',p.obligations,('no assumed facts',),p.profile_version).validate(p)

def test_homonyms():
    a,b=map(resolved,ROWS[:2]); assert a.key.artifact_id==b.key.artifact_id and a.key.semantic_type!=b.key.semantic_type and a.binding_sha256!=b.binding_sha256

@pytest.mark.parametrize('override,code',[({'enabled':False},'AUTHORING_FLAG_OFF'),({'profile_version':'obsolete'},'PROFILE_BINDING_STALE'),({'rubric_version':'obsolete'},'PROFILE_BINDING_STALE'),({'catalog_sha256':'0'*64},'PROFILE_CATALOG_STALE')])
def test_binding_negative(override,code):
    with pytest.raises(IdentityBlock,match=code): resolved(ROWS[0],**override)

def test_duplicate_json():
    with pytest.raises(IdentityBlock,match='DUPLICATE'): strict_json(b'{"x":1,"x":2}')

def test_ambiguous_alias(tmp_path):
    data=json.loads(CAT.read_bytes()); rows=data['authoring_bindings']['bindings']; rows[0]['aliases']=['collision'];rows[1]['aliases']=['collision']; p=tmp_path/'catalog.json';p.write_text(json.dumps(data),encoding='utf-8'); r=rows[0]
    with pytest.raises(IdentityBlock,match='PROFILE_AMBIGUOUS'): ArtifactProfileRegistry(ROOT,catalog_path=p).resolve_authoring(ArtifactKey('ws-a','collision',r['stage'],'a'),catalog_sha256=sha(p.read_bytes()),profile_version=r['profile_version'],rubric_version=r['rubric']['version'],enabled=True)

def test_mip_stale_and_missing():
    p=resolved(ROWS[0]); registry=MIPWorkflowRegistry(ROOT)
    with pytest.raises(IdentityBlock,match='MIP_REGISTRY_STALE'): mip_coverage(ROOT,p,expected_registry_version='old')
    with pytest.raises(IdentityBlock,match='MIP_BINDING_INVALID'): mip_coverage(ROOT,replace(p,mip_artifact_ids=('invented',)),expected_registry_version=registry.registry_version)
    c=mip_coverage(ROOT,replace(p,mip_artifact_ids=()),expected_registry_version=registry.registry_version)
    assert c['uncovered_ids'] and c['status']=='APPLICABILITY_PENDING'

@pytest.fixture
def sandbox(tmp_path):
    for name in ('docs','.devpilot'):
        shutil.copytree(ROOT/name,tmp_path/name)
    rp=tmp_path/'.devpilot/workspaces/workspace_registry.json'; data=json.loads(rp.read_bytes()); data['workspaces']=[dict(data['workspaces'][0],workspace_id='ws-'+x,project_id='project-'+x,path='ws/'+x) for x in ('a','b')];rp.write_text(json.dumps(data),encoding='utf-8')
    repo=WorkspaceEngineeringStateRepository(tmp_path)
    for x in ('a','b'):
        d=tmp_path/'ws'/x/'docs';d.mkdir(parents=True);raw=b'# Approved source\n';(d/'input.md').write_bytes(raw);b=repo.binding('ws-'+x)
        state=WorkspaceEngineeringState.new(workspace_id=b.workspace_id,project_id=b.project_id,workspace_root_fingerprint=b.root_fingerprint,created_at_utc='2026-12-03T00:00:00Z')
        state=replace(state,artifacts=({'artifact_id':'input','lifecycle':'FROZEN','source_ref':'docs/input.md','fingerprint':sha(raw)},),source_fingerprints=({'source_ref':'docs/input.md','sha256':sha(raw)},));repo.save(state)
        ctx={'schema_id':'SCHEMA-DEVPL-MIASI-APPLICABILITY-CONTEXT-V1','schema_version':'1.0','workspace_id':b.workspace_id,'project':{'declared_ai_usage':False,'capabilities':[],'risk_level':'low','evidence_refs':['fixture:project']},'features':[],'risk_review_status':'NOT_REQUIRED','evidence_refs':['fixture:05-c']}
        (repo.state_path(b.workspace_id).parent/'miasi_applicability_context.json').write_text(json.dumps(ctx),encoding='utf-8')
    pins={rel:sha((tmp_path/rel).read_bytes()) for rel in ('.devpilot/docs_governance/source_registry.json','.devpilot/docs_governance/documentation_authority_graph.json','.devpilot/workspaces/workspace_registry.json','.devpilot/identity/server_rbac_policy_catalog.json')}
    return tmp_path,AuthoringAuthorityReader(tmp_path,authority_pins=pins,enabled=True),AuthenticatedPrincipal('actor-a','a','A',('developer',),('ws-a',)),SourceRequest('ws-a','input',sha(raw),0)

def test_same_workspace(sandbox):
    _,r,p,q=sandbox; result=r.authorize_sources(p,'ws-a',(q,)); assert result['sources'][0]['workspace_id']=='ws-a' and result['source_set_sha256'] and not result['write_allowed'] and not result['egress_allowed'];assert result==r.authorize_sources(p,'ws-a',(q,))

def test_cross_workspace(sandbox):
    _,r,p,q=sandbox
    with pytest.raises(IdentityBlock): r.authorize_sources(p,'ws-a',(replace(q,workspace_id='ws-b'),))
    with pytest.raises(IdentityBlock): r.authorize_sources(p,'ws-b',(replace(q,workspace_id='ws-b'),))

def test_stale_source(sandbox):
    root,r,p,q=sandbox;(root/'ws/a/docs/input.md').write_bytes(b'changed')
    with pytest.raises(IdentityBlock,match='SOURCE_AUTHORITY_BLOCK'):r.authorize_sources(p,'ws-a',(q,))

def test_stale_sequence(sandbox):
    _,r,p,q=sandbox
    with pytest.raises(IdentityBlock,match='SOURCE_BINDING_STALE'):r.authorize_sources(p,'ws-a',(replace(q,state_sequence=1),))

def test_pin_drift(sandbox):
    root,r,p,q=sandbox;path=root/'.devpilot/docs_governance/source_registry.json';path.write_bytes(path.read_bytes()+b' ')
    with pytest.raises(IdentityBlock,match='AUTHORITY_REBIND_REQUIRED'):r.authorize_sources(p,'ws-a',(q,))

def test_miasi_na(sandbox):
    _,r,p,_=sandbox;facts=ProjectFacts('project-a',1,False,evidence_refs=('fixture:project',),state='FROZEN');out=r.miasi_scope(p,'ws-a',facts=facts);assert out['scope']=='NOT_APPLICABLE' and out['gate']=='PASS' and not out['write_allowed']
    with pytest.raises(IdentityBlock):r.miasi_scope(p,'ws-a',facts=replace(facts,project_id='project-b'))

def test_miasi_applicable_and_missing_controls(sandbox):
    root,r,p,_=sandbox; repo=WorkspaceEngineeringStateRepository(root); path=repo.state_path('ws-a').parent/'miasi_applicability_context.json';ctx=json.loads(path.read_bytes());ctx['project']['declared_ai_usage']=True;ctx['project']['capabilities']=['agent'];ctx['project']['risk_level']='medium';path.write_text(json.dumps(ctx),encoding='utf-8');facts=ProjectFacts('project-a',1,True,confirmed_scopes=('agent',),evidence_refs=('fixture:project',),state='FROZEN');out=r.miasi_scope(p,'ws-a',facts=facts);assert out['scope']=='APPLICABLE' and out['gate']=='BLOCK' and out['registry_ok'] is True and not out['write_allowed']

def test_deny_role_and_duplicate(sandbox):
    _,r,p,q=sandbox
    with pytest.raises(IdentityBlock):r.authorize_sources(replace(p,roles=('unknown',)),'ws-a',(q,))
    with pytest.raises(IdentityBlock):r.authorize_sources(p,'ws-a',(q,q))

def test_intent_refinement():
    p=resolved(ROWS[0]);v=AuthoringIntent(p.key.semantic_type,'REFINE_EXISTING_DOCUMENT',p.obligations,('no assumptions',),p.profile_version)
    with pytest.raises(IdentityBlock):v.validate(p)
    replace(v,parent_candidate_hash='a'*64).validate(p)
    with pytest.raises(IdentityBlock):replace(v,document_intent='REVIEW').validate(p)
