"""Focal v7: discovery, live-source projection and explicit recovery, no inference."""
import json
import pytest
from types import SimpleNamespace

from test_ie_int04_i01_workspace_e import workspace_runtime, ROUTE
from test_ie_int04_i01_focal_operations import policy, operation
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.providers import ProviderRegistry
from devpilot_core.modeling.local_model_readiness import project_local_readiness
from devpilot_core.policy.authoring_budget import canonical, sha, digest

PROBE = '/api/v1/settings/local-model-readiness/probe'


def row(response):
    assert response.status_code == 200, response.text
    return next(r for r in response.json()['data']['providers'] if r['provider_id'] == 'ollama')


def test_discovery_opt_in_diagnostics_and_execution_separation(workspace_runtime, monkeypatch):
    root, target, client, headers = workspace_runtime
    from devpilot_core.modeling.local_provider_discovery import OllamaAdapter
    calls = []
    health = {'summary': {'availability': 'available'}, 'models': ['mistral:7b', 'fixture-embedding']}
    monkeypatch.setattr(OllamaAdapter, 'health', lambda self: (calls.append(self.provider_config.endpoint) or SimpleNamespace(data=health)))
    monkeypatch.setattr(authoring_e, '_https_post', lambda *a: (_ for _ in ()).throw(AssertionError('NO_INFERENCE')))
    original = ProviderRegistry.load(root).get('ollama')
    configured = row(client.post(PROBE, headers=headers))
    assert configured['discovery_status'] == 'NOT_CONFIGURED' and not configured['probe_attempted'] and calls == []
    body = {'operation': 'configure_discovery', 'endpoint': 'http://127.0.0.1:11434'}
    path = root/'outputs/settings/local_discovery_opt_in.json'
    assert client.post(PROBE, json=body, headers={'origin': headers['origin']}).status_code == 403
    assert client.post(PROBE, json={**body, 'endpoint': 'https://outside.invalid'}, headers=headers).status_code == 409
    preview = client.post(PROBE, json=body, headers=headers)
    assert preview.status_code == 200, preview.text
    plan = preview.json()['data']
    assert plan['status'] == 'REVIEW_REQUIRED' and not path.exists() and calls == []
    confirmation = {**body, 'confirmed': True, 'plan_sha256': plan['plan_sha256'], 'expected_sha256': plan['expected_sha256']}
    assert client.post(PROBE, json={**confirmation, 'plan_sha256': 'f'*64}, headers=headers).status_code == 409
    saved = client.post(PROBE, json=confirmation, headers=headers)
    assert saved.status_code == 200, saved.text
    assert calls == [] and saved.json()['data']['inference_enabled'] is False
    assert client.post(PROBE, json=confirmation, headers=headers).status_code == 409
    assert ProviderRegistry.load(root).get('ollama') == original
    assert project_local_readiness(root)['providers'][0]['discovery_status'] == 'NOT_PROBED' and calls == []
    # Explicit capability evidence excludes an embedding model without guessing from its name.
    catalog = root/'.devpilot/modeling/model_capability_catalog.json'
    data = json.loads(catalog.read_bytes()); model = dict(data['models'][0])
    model.update(model_id='fixture-embedding', capabilities={**model['capabilities'], 'text_generation': 'unsupported'})
    data['models'].append(model); catalog.write_bytes(canonical(data))
    ready = row(client.post(PROBE, headers=headers))
    assert ready['discovery_status'] == 'HEALTHY' and ready['generation_models'] == ['mistral:7b']
    assert not ready['generation_route_enabled'] and not ready['eligible'] and ready['discovery_opt_in']
    saved_bytes = path.read_bytes(); denied_config = json.loads(saved_bytes)
    denied_config['endpoint'] = 'http://192.0.2.1:11434'
    path.write_bytes(canonical(denied_config)); count = len(calls)
    denied = row(client.post(PROBE, headers=headers))
    assert denied['discovery_status'] == 'ENDPOINT_DENIED' and not denied['probe_attempted'] and len(calls) == count
    path.write_bytes(saved_bytes)
    health['models'] = []
    assert row(client.post(PROBE, headers=headers))['discovery_status'] == 'EMPTY'
    health['summary']['availability'] = 'unavailable'
    for error, expected in [('timeout', 'TIMEOUT'), ('http_error', 'HTTP_ERROR'), ('model-list-malformed', 'INVALID_RESPONSE'), ('connection_error', 'NETWORK_ERROR')]:
        health['summary']['error_type'] = error
        result = row(client.post(PROBE, headers=headers))
        assert result['discovery_status'] == expected and not result['generation_models']


def test_historical_pins_live_sources_and_explicit_successor(workspace_runtime, monkeypatch):
    root, target, client, headers = workspace_runtime
    calls = []
    monkeypatch.setattr(authoring_e, '_https_post', lambda *a: calls.append(a))
    response = client.post(ROUTE, headers=headers, json={'mode': 'IE_E', 'e_action': 'configure', 'e_policy': policy()})
    assert response.status_code == 200, response.text
    act, db, result = workspace.paths(root, target.name)
    old = json.loads(act.read_bytes())
    pin = '.devpilot/identity/server_rbac_policy_catalog.json'
    old['authority_pins'][pin] = 'f'*64
    act.write_bytes(canonical(old)); original = act.read_bytes()
    source_bytes = {sid: (target/value['source_ref']).read_bytes() for sid, value in old['sources'].items()}
    from devpilot_core.identity.auth_models import AuthenticatedPrincipal
    from devpilot_core.validation.authoring_identity import AuthoringAuthorityReader, SourceRequest
    viewer = AuthenticatedPrincipal(old['actor_id'], 'fixture.viewer', 'Fixture reader', ('viewer',), (target.name,))
    reader = AuthoringAuthorityReader(root, authority_pins={p: sha((root/p).read_bytes()) for p in workspace.legacy.PINS}, enabled=True, runtime_registry_sha256=sha((root/workspace.legacy.REG).read_bytes()), runtime_workspace_root=target)
    requests = tuple(SourceRequest(target.name, sid, value['sha256'], old['source_state_sequence']) for sid, value in old['sources'].items())
    with pytest.raises(ValueError):
        reader._authorize_sources_snapshot(viewer, target.name, requests, max_total_bytes=24000)
    with monkeypatch.context() as patch:
        patch.setattr(workspace, 'time', SimpleNamespace(time=lambda: old['expires_at']+1))
        projection = client.get('/api/v1/guided-sdlc/pre-code', headers=headers).json()['data']['pre_code']['authoring_e']
    assert projection['status'] == 'EXPIRED' and projection['source_resolution']['verified'] == 3
    assert projection['authority_pin_drift'] == [pin] and projection['historical_authority_verified'] is False
    assert projection['live_source_read_only'] and not projection['network_enabled'] and not projection['consent']['effective']
    assert act.read_bytes() == original and not db.exists() and not result.exists() and calls == []
    # A changed physical source remains denied by the canonical reader.
    source = target/old['sources']['project-context']['source_ref']; before = source.read_bytes(); source.write_bytes(before+b'changed')
    broken = client.get('/api/v1/guided-sdlc/pre-code', headers=headers).json()['data']['pre_code']['authoring_e']
    assert broken['source_resolution']['verified'] == 0 and broken['source_resolution']['reason']
    body = {'mode': 'IE_E', 'e_action': 'reconfigure', 'e_binding': sha(original), 'e_policy': {**policy(), 'sources': {}}}
    assert client.post(ROUTE, headers=headers, json=body).status_code == 409
    assert act.read_bytes() == original
    source.write_bytes(before)
    assert client.post(ROUTE, headers={'origin': headers['origin']}, json=body).status_code == 403
    # Explicit recovery succeeds with the live authority; preserves the old act.
    successor = client.post(ROUTE, headers=headers, json=body)
    assert successor.status_code == 200, successor.text
    assert act.read_bytes() != original and successor.json()['data']['authoring_e']['binding_sha256'] == sha(act.read_bytes())
    assert any(p.read_bytes() == original for p in act.parent.rglob('*.json') if p != act)
    assert all((target/old['sources'][sid]['source_ref']).read_bytes() == raw for sid, raw in source_bytes.items())
    original = act.read_bytes(); body['e_binding'] = sha(original)
    # Unknown durable intent cannot be replaced by reconfiguration or a new cycle.
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    ledger = DurableAuthoringBudget(db, workspace=target.name, cap=old['cap_micro_usd'])
    cycle, binding, request = map(digest, ['v7-cycle', 'v7-binding', 'v7-request'])
    ledger.reserve(cycle, binding, {'AUTHOR': 100, 'EVALUATOR_PRIMARY': 200}); ledger.claim(cycle, 'AUTHOR', request, 100, binding=binding)
    held = ledger.view()
    assert client.post(ROUTE, headers=headers, json=body).status_code == 409
    assert operation(client, headers, 'new_cycle', {'confirmed': True, 'expected_binding': sha(original), 'reason': 'Fixture explicit successor', 'policy': {**policy(), 'sources': {}}}).status_code == 409
    assert act.read_bytes() == original and ledger.view()['held_or_settled_micro_usd'] == held['held_or_settled_micro_usd'] == 300
    assert calls == []


def test_single_ui_policy_does_not_grant_material_authority(workspace_runtime, monkeypatch):
    root, target, client, headers = workspace_runtime
    from devpilot_core.modeling.authoring_role_binding import mode_policy
    path = root/workspace.legacy.POLICY; data = json.loads(path.read_bytes())
    data['authoring_e_staging']['q2_scope_decisions'] = {}; path.write_bytes(canonical(data))
    effective = mode_policy(root, target.name, 'SINGLE_PILOT_UNCALIBRATED', data['authoring_e_staging'])
    assert effective['allowed'] and not effective['material_authorization'] and not effective['execution_authorized']
    calls = []; monkeypatch.setattr(authoring_e, '_https_post', lambda *a: calls.append(a))
    response = client.post(ROUTE, headers=headers, json={'mode': 'IE_E', 'e_action': 'configure', 'e_policy': policy()})
    assert response.status_code == 200, response.text
    act = workspace.paths(root, target.name)[0]; raw = act.read_bytes()
    generated = client.post(ROUTE, headers=headers, json={'mode': 'IE_E', 'e_binding': sha(raw)})
    assert generated.status_code == 409 and 'E_MATERIAL_AUTHORITY_NOT_PRESENT' in generated.text
    assert calls == [] and act.read_bytes() == raw
