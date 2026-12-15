"""I42-B catalog contracts. Read-only source authority; disposable mutations only."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import pytest
from jsonschema import Draft202012Validator
from devpilot_core.application.pre_code_catalog import PreCodeCatalog, LEGACY_PATH, SUCCESSOR_PATH, safe_document_path
from devpilot_core.generation.dependencies import (load_product_definition_dependency_profiles,
    select_product_definition_dependency_profile, ArtifactDependencyResolutionError)
from devpilot_core.validation.authoring_identity import IdentityBlock

ROOT=Path(__file__).resolve().parents[1]
FAMILIES=('discovery','business-case','stakeholders','product-vision','mvp-scope')

@pytest.fixture
def catalog_root(tmp_path):
    for rel in ('docs/schemas','docs/validation','.devpilot/gsdlc','docs/standards/mipsoftware'):
        shutil.copytree(ROOT/rel,tmp_path/rel)
    return tmp_path

def test_v1_preserved_and_v2_exact_binding_inventory():
    c=PreCodeCatalog(ROOT);legacy=c.load();pin=c.pin('2.0.0');new=c.load(pin)
    assert len(legacy['stages'])==7 and legacy['stages'][0]['stage_id']=='product-vision'
    assert legacy['stages'][0]['allowed_modes']==['LOCAL_MODEL','MANUAL','IMPORT','DEVPL_MOCK','IE_E']
    assert [s['semantic_type'] for s in new['stages'][:5]]==list(FAMILIES)
    assert new['stages'][0]['relative_path'].endswith('/problem_statement.md')
    assert new['stages'][2]['relative_path'].endswith('/stakeholder_map.md')
    assert all(set(s['allowed_modes'])=={'MANUAL','IMPORT','IE_D','IE_E'} for s in new['stages'][:5])
    assert all('IE_E' not in s['allowed_modes'] for s in new['stages'][5:])
    assert all(not s['allowed_modes'] for s in new['stages'] if not s['operative'])
    assert [c.binding(s,'ws-a')['profile_id'] for s in new['stages'][:5]]==list(FAMILIES)
    assert c.binding(new['stages'][2],'ws-a')['key']['stage']=='STAKEHOLDERS'
    inventory=c.inventory(new)
    mip=json.loads((ROOT/'.devpilot/gsdlc/mip_workflow_registry.json').read_bytes())
    expected={a['artifact_id'] for p in mip['phases'] if p['ordinal']<=13 for a in p['required_artifacts']}
    assert expected=={r['obligation_id'] for r in inventory if r['kind'] in ('DOCUMENT','NON_DOCUMENT')}
    assert len(inventory)==73 and {r['phase_order'] for r in inventory}==set(range(14))
    assert all(r['owner'] and r['source_refs'] and not r['accepted'] for r in inventory)
    assert any(r['kind']=='NON_DOCUMENT' and r['availability']=='PLANNED' for r in inventory)
    for filename in (LEGACY_PATH,SUCCESSOR_PATH):
        schema=json.loads((ROOT/'docs/schemas/pre_code_wizard_catalog.schema.json').read_bytes())
        Draft202012Validator(schema).validate(json.loads((ROOT/filename).read_bytes()))

def test_dependency_legacy_and_successor_do_not_alias():
    original=load_product_definition_dependency_profiles(ROOT)
    assert len(original)==3
    all_profiles=load_product_definition_dependency_profiles(ROOT,include_variants=True)
    assert len(all_profiles)==8
    for family in FAMILIES:
        variant=select_product_definition_dependency_profile(ROOT,family,
            profile_id='i42-v2-'+family+'-inputs',profile_version='2.0.0')
        assert variant.artifact_type==family and variant.profile_version=='2.0.0'
        assert all(x.required_lifecycle=='FROZEN' and x.namespace=='project' for x in variant.required_upstream)
    pv=select_product_definition_dependency_profile(ROOT,'product-vision')
    assert {x.artifact_type for x in pv.required_upstream}=={'business-need','project-context','owner-constraints'}
    scope=select_product_definition_dependency_profile(ROOT,'mvp-scope')
    assert {x.artifact_type for x in scope.required_upstream}=={'product-vision','project-context','owner-decision-register'}
    with pytest.raises(ArtifactDependencyResolutionError):
        select_product_definition_dependency_profile(ROOT,'discovery')
    with pytest.raises(ArtifactDependencyResolutionError):
        select_product_definition_dependency_profile(ROOT,'product-vision',profile_id='i42-v2-product-vision-inputs',profile_version='1.0.0')
    with pytest.raises(ArtifactDependencyResolutionError):
        select_product_definition_dependency_profile(ROOT,'product-vision',profile_id='i42-v2-product-vision-inputs')
    schema=json.loads((ROOT/'docs/schemas/product_definition_dependency_profiles.schema.json').read_bytes())
    Draft202012Validator(schema).validate(json.loads((ROOT/'docs/validation/product_definition_dependency_profiles.json').read_bytes()))

@pytest.mark.parametrize('path',['../problem_statement.md','docs/../bad.md','docs/a/../../bad.md',
    'docs/a\\bad.md','docs/C:/bad.md','docs//bad.md','docs/./bad.md','/docs/bad.md','docs/bad.txt'])
def test_catalog_path_denials(path):
    with pytest.raises(IdentityBlock):safe_document_path(path)

@pytest.mark.parametrize('mutation,code',[
    ('pin','PIN_STALE'),('version','VERSION_UNKNOWN'),('duplicate','ORDER_INVALID'),
    ('cycle','DAG_CYCLE'),('canonical','CANONICAL_PATH_MISMATCH'),('profile','PROFILE_UNRESOLVED'),
    ('future_mode','FUTURE_MODE_DENIED'),('mip','MIP_AUTHORITY_STALE')])
def test_catalog_drift_denials(catalog_root,mutation,code):
    c=PreCodeCatalog(catalog_root);pin=c.pin('2.0.0');p=catalog_root/SUCCESSOR_PATH
    data=json.loads(p.read_bytes())
    if mutation=='pin':p.write_bytes(p.read_bytes()+b' ')
    elif mutation=='version':pin['version']='99.0.0'
    elif mutation=='duplicate':data['stages'][1]['stage_id']=data['stages'][0]['stage_id']
    elif mutation=='cycle':data['stages'][0]['depends_on']=['business-case']
    elif mutation=='canonical':data['stages'][0]['relative_path']='docs/00_product/discovery.md'
    elif mutation=='profile':data['stages'][0]['semantic_type']='missing-family'
    elif mutation=='future_mode':data['stages'][6]['allowed_modes']=['IMPORT']
    else:data['authority']['mip_registry_sha256']='0'*64
    if mutation not in ('pin','version'):
        from devpilot_core.validation.authoring_identity import sha
        p.write_text(json.dumps(data),encoding='utf8');pin['sha256']=sha(p.read_bytes())
    with pytest.raises(IdentityBlock,match=code):c.load(pin)

def test_no_pin_is_legacy_even_with_successor_present():
    c=PreCodeCatalog(ROOT)
    assert c.for_state({'stages':{}})['profile_id']=='guided-pre-code-manual-v1'
    with pytest.raises(IdentityBlock):c.for_state({'catalog_selection':None})
    with pytest.raises(IdentityBlock):c.load({'schema':'IE-PRECODE-CATALOG-PIN/1','version':'2.0.0','sha256':'0'*64,'path':'../other.json'})


def test_metadata_cache_invalidates_when_profile_authority_changes(catalog_root):
    c=PreCodeCatalog(catalog_root);pin=c.pin('2.0.0');c.load(pin)
    path=catalog_root/'docs/validation/artifact_profiles.json';payload=json.loads(path.read_bytes())
    payload['authoring_bindings']['bindings']=payload['authoring_bindings']['bindings'][1:]
    path.write_text(json.dumps(payload),encoding='utf8')
    with pytest.raises(IdentityBlock):c.load(pin)
