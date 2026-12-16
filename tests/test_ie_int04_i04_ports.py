"""Three-family contract and simulated common ports; no production E credit."""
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
FOUR=ROWS[9:12]
@pytest.fixture(params=FOUR,ids=[r['semantic_type'] for r in FOUR])
def family_engine(request,sandbox,monkeypatch):
    monkeypatch.setattr(quality_fixture,'ROWS',[request.param])
    return request.param,quality_fixture.integrated.__wrapped__(sandbox,monkeypatch)

def test_common_d(family_engine):common.test_five_profiles_common_d_port(family_engine)
def test_common_negative(family_engine):common.test_five_profiles_material_negative_ports(family_engine)
def test_common_e(family_engine,tmp_path,monkeypatch):common.test_five_profiles_e_simulated_transport_and_default_deny(family_engine,tmp_path,monkeypatch)

