"""Four-family contract and simulated common ports; no production E credit."""
import json
from pathlib import Path
import shutil
import pytest
from devpilot_core.application.pre_code_catalog import PreCodeCatalog
from devpilot_core.application.pre_code_blocks import load,plan,scope_key,rnf_present
from devpilot_core.application.authoring_workspace_e import _descriptor
from devpilot_core.validation.authoring_identity import IdentityBlock
from test_ie_int02_i01_identity import ROWS
from test_ie_int02_i02_context import sandbox
import test_ie_int02_i04_quality as quality_fixture
import test_ie_int04_i02_b_chain as common
ROOT=Path(__file__).resolve().parents[1]
FOUR=ROWS[5:9]
@pytest.fixture(params=FOUR,ids=[r['semantic_type'] for r in FOUR])
def family_engine(request,sandbox,monkeypatch):
    monkeypatch.setattr(quality_fixture,'ROWS',[request.param])
    return request.param,quality_fixture.integrated.__wrapped__(sandbox,monkeypatch)

def test_common_d(family_engine):common.test_five_profiles_common_d_port(family_engine)
def test_common_negative(family_engine):common.test_five_profiles_material_negative_ports(family_engine)
def test_common_e(family_engine,tmp_path,monkeypatch):common.test_five_profiles_e_simulated_transport_and_default_deny(family_engine,tmp_path,monkeypatch)

def test_catalog_block_exact_and_legacy(monkeypatch):
    # Reproduce the accepted I03 overlay independently of successor blocks.
    from devpilot_core.application import pre_code_blocks as registry
    all_blocks=registry.load_all
    monkeypatch.setattr(registry,"load_all",lambda *a,**k:[x for x in all_blocks(*a,**k) if x["block"]=="I03"])
    c=PreCodeCatalog(ROOT);p=c.pin('2.0.0');base=c.load(p);active=c.effective(base,'i42-validacion');other=c.effective(base,'unrelated-workspace')
    assert active['stages'][:5]==other['stages'][:5] and active['stages'][9:]==other['stages'][9:]
    assert not c.effective(c.load(), 'i42-validacion').get('block_capability')
    assert not other.get('block_capability')
    for s in active['stages'][5:9]:
        target=_descriptor(ROOT,'i42-validacion',s,p)
        assert 'IE_E' in s['allowed_modes'] and scope_key(ROOT,target['artifact_key'])
        assert not scope_key(ROOT,{**target['artifact_key'],'workspace_id':'foreign'})
        assert not scope_key(ROOT,{**target['artifact_key'],'artifact_id':'other'})
        assert target['dependency_contract_sha256']==s['dependency_contract_sha256']
    assert c.pin('2.0.0')==p

def test_dependency_dag_and_future_projection(tmp_path):
    c=PreCodeCatalog(ROOT);x=c.effective(c.load(c.pin('2.0.0')),'i42-validacion');state={'stages':{s['stage_id']:{'status':'MISSING'} for s in x['stages']}}
    q=plan(ROOT,x,state,'i42-validacion',tmp_path,[])
    assert [s['stage_id'] for s in q['families']]==[s['stage_id'] for s in x['stages'][5:9]]
    assert [s['future_sources'] for s in q['families']]==[0,1,2,3]
    assert all(s['status']=='BLOCK_SOURCE' for s in q['families']) and not q['budget_authorized']
    assert q['model_calls']==0

def test_block_authority_drift(tmp_path):
    from devpilot_core.application import pre_code_blocks as b
    for rel in (b.POLICY,b.CAT,b.DEP,b.PROFILE):
        p=tmp_path/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,p)
    assert load(tmp_path)
    p=tmp_path/b.DEP;p.write_bytes(p.read_bytes()+b' ')
    with pytest.raises(IdentityBlock,match='STALE'):load(tmp_path)

@pytest.mark.parametrize('raw,expected',[(b'## Requerimientos no funcionales\nRNF-01: auditar accesos.',True),(b'## 3. RNF\nRNF-02: medir latencia.',True),(b'## RF\nRF-01: registrar.',False),(b'## RNF\n\n## Otro\nTexto',False)])
def test_rnf_material_section(raw,expected):assert rnf_present(raw) is expected
