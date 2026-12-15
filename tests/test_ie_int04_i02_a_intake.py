"""I02-A: typed intake transport; legacy source bytes remain untouched."""
from pathlib import Path
import json
import pytest
from devpilot_core.workspace.manager import parse_project_yaml_metadata
from devpilot_core.workspace.project_bootstrap_execution import _render_project_yaml
from devpilot_core.workspace.project_entry_contracts import ProjectIntake


def render(tmp_path: Path, need: str) -> Path:
    intake = ProjectIntake.from_mapping({
        'project_id': 'i42-test', 'project_name': 'Fixture', 'target_root': str(tmp_path),
        'entry_mode': 'CREATE_NEW', 'schema_version': '2.0',
        'schema_id': 'SCHEMA-DEVPL-GSDLC-13-B-PROJECT-INTAKE-V2',
        'business_need': need, 'technology_decision_status': 'deferred-to-architecture',
        'stack': {'frontend': 'undecided', 'backend': 'undecided', 'database': 'undecided'},
        'model_policy': {'baseline':'mock-no-api','local_model':'optional-opt-in','external_api':'approval-provenance-only'},
        'project_constraints': {'local_first':True,'cloud_required':False},
    })
    path = tmp_path / 'project.yaml'
    path.write_bytes(_render_project_yaml(intake).encode('utf-8'))
    return path


@pytest.mark.parametrize('need', [
    'Gestionar préstamos.\nPreservar información de usuarios.',
    'Texto con "comillas", áéñ y ruta C:\\datos\\n literal.',
    'Sección auténtica\nModel policy del proyecto: texto aportado deliberadamente.',
    'Necesidad\r\nSegunda línea\tcon tabulación.',
])
def test_new_intake_roundtrip_and_separation(tmp_path, need):
    path = render(tmp_path, need)
    prior = path.read_bytes()
    meta = parse_project_yaml_metadata(path)
    assert meta['business_need'] == need
    assert meta['model_policy']['baseline'] == 'mock-no-api'
    assert meta['business_need_encoding'] == 'json-string-v1'
    assert path.read_bytes() == prior


def test_legacy_literal_is_not_reinterpreted(tmp_path):
    path = tmp_path / 'project.yaml'
    legacy = 'Una necesidad legítima |\\n| Model policy del proyecto'
    path.write_text('business_need: "' + legacy + '"\nmodel_policy:\n  baseline: mock-no-api\n', encoding='utf8')
    before = path.read_bytes()
    assert parse_project_yaml_metadata(path)['business_need'] == legacy
    assert path.read_bytes() == before


@pytest.mark.parametrize('text', [
    'business_need_encoding: unknown\nbusiness_need: "a"\n',
    'business_need_encoding: json-string-v1\nbusiness_need: 12\n',
    'business_need_encoding: json-string-v1\nbusiness_need: "unterminated\n',
    'business_need_encoding: json-string-v1\n',
    'business_need_encoding: json-string-v1\nbusiness_need: "one"\nbusiness_need: "two"\n',
    'business_need_encoding: json-string-v1\nbusiness_need_encoding: json-string-v1\nbusiness_need: "one"\n',
])
def test_invalid_or_ambiguous_typed_intake_fails_closed(tmp_path, text):
    path=tmp_path/'project.yaml';path.write_text(text,encoding='utf8')
    with pytest.raises(ValueError):
        parse_project_yaml_metadata(path)
