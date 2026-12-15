"""Versioned Pre-code descriptors over PRODUCT's profile and MIP authorities.

Selection is server-persisted state, never a document field or a path from an
HTTP request. Missing selection means legacy, including after restart. This
module has no writer, migration, model dispatch or approval authority.
"""
from __future__ import annotations
from dataclasses import asdict
from copy import deepcopy
import json
from pathlib import Path, PurePosixPath
import re

from devpilot_core.validation.authoring_identity import ArtifactKey, require, sha, strict_json
from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry

LEGACY_PATH = Path('.devpilot/gsdlc/pre_code_wizard_catalog.json')
SUCCESSOR_PATH = Path('.devpilot/gsdlc/pre_code_wizard_catalog_v2.json')
PIN_SCHEMA = 'IE-PRECODE-CATALOG-PIN/1'
LOCAL_CAPABILITY_POLICY = Path('.devpilot/gsdlc/pre_code_local_capabilities_v1.json')
LOCAL_I02_STAGES = ('discovery','business-case','stakeholders','product-vision','scope')
LEGACY_SCHEMA = 'devpilot.gsdlc05e.pre_code_wizard_catalog.v1'
SUCCESSOR_SCHEMA = 'devpilot.gsdlc05e.pre_code_wizard_catalog.v2'
MIP_PATH = Path('.devpilot/gsdlc/mip_workflow_registry.json')
PROFILE_PATH = Path('docs/validation/artifact_profiles.json')
_IDENTIFIER = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
_MODES = {'MANUAL', 'IMPORT', 'DEVPL_MOCK', 'LOCAL_MODEL', 'IE_D', 'IE_E'}


def safe_document_path(value):
    require(type(value) is str and value.startswith('docs/') and '\\' not in value
            and ':' not in value and '//' not in value, 'PRE_CODE_CATALOG_PATH_DENIED')
    p = PurePosixPath(value)
    require(not p.is_absolute() and not any(part in ('.', '..') for part in value.split('/'))
            and p.suffix == '.md', 'PRE_CODE_CATALOG_PATH_DENIED')
    return value


class PreCodeCatalog:
    # Only content-pinned immutable metadata. Ordinary dispatch constructs many
    # authority readers; sharing this validation does not cache a source, actor,
    # consent, readiness, or permission. Root and every authority hash are keys.
    _verified_catalogs=set()
    _resolved_bindings={}

    def __init__(self, root):
        self.root = Path(root)
        self._catalog_checks = self._verified_catalogs
        self._bindings = self._resolved_bindings

    def _identity_material(self):
        # Cache only exact immutable metadata; reread hashes at every use.
        # Source bytes/lifecycle/permission/consent are never cached here.
        return tuple(sha((self.root/p).read_bytes()) for p in
            (PROFILE_PATH, MIP_PATH, Path('docs/schemas/artifact_profiles.schema.json'),
             Path('docs/schemas/schema_catalog.json')))

    def pin(self, version):
        """Build an exact pin for a separately authorized server-side selection.

        This is not an activation API. Rollout/migration is outside this B delta.
        """
        path = LEGACY_PATH if version == '1.5.0' else SUCCESSOR_PATH if version == '2.0.0' else None
        require(path is not None, 'PRE_CODE_CATALOG_VERSION_UNKNOWN')
        raw = (self.root / path).read_bytes()
        require(strict_json(raw).get('version') == version, 'PRE_CODE_CATALOG_VERSION_STALE')
        pin = {'schema': PIN_SCHEMA, 'version': version, 'sha256': sha(raw)}
        self.load(pin)
        return pin

    def load(self, selection=None):
        if selection is None:
            path = LEGACY_PATH
        else:
            require(type(selection) is dict and set(selection) == {'schema', 'version', 'sha256'}
                    and selection['schema'] == PIN_SCHEMA, 'PRE_CODE_CATALOG_PIN_INVALID')
            version = selection['version']
            path = LEGACY_PATH if version == '1.5.0' else SUCCESSOR_PATH if version == '2.0.0' else None
            require(path is not None, 'PRE_CODE_CATALOG_VERSION_UNKNOWN')
        raw = (self.root / path).read_bytes()
        if selection is not None:
            require(sha(raw) == selection['sha256'], 'PRE_CODE_CATALOG_PIN_STALE')
        payload = strict_json(raw)
        legacy = path == LEGACY_PATH
        require(payload.get('schema_id') == (LEGACY_SCHEMA if legacy else SUCCESSOR_SCHEMA),
                'PRE_CODE_CATALOG_SCHEMA_INVALID')
        require(selection is None or payload.get('version') == selection['version'],
                'PRE_CODE_CATALOG_VERSION_STALE')
        stages = payload.get('stages')
        require(type(stages) is list and bool(stages) and (not legacy or len(stages) == 7),
                'PRE_CODE_CATALOG_STAGES_INVALID')
        ids = [x.get('stage_id') for x in stages]
        orders = [x.get('order') for x in stages]
        require(all(type(x) is str and _IDENTIFIER.fullmatch(x) for x in ids)
                and len(set(ids)) == len(ids) and all(type(x) is int for x in orders)
                and sorted(orders) == list(range(1, len(stages) + 1)), 'PRE_CODE_CATALOG_ORDER_INVALID')
        paths = [safe_document_path(s['relative_path']) for s in stages]
        require(len(set(paths)) == len(paths), 'PRE_CODE_CATALOG_PATH_AMBIGUOUS')
        for s in stages:
            require(type(s.get('allowed_modes')) is list and len(set(s['allowed_modes'])) == len(s['allowed_modes'])
                    and set(s['allowed_modes']) <= _MODES, 'PRE_CODE_CATALOG_MODES_INVALID')
        if not legacy:
            check=(str(self.root.resolve()),sha(raw),self._identity_material())
            if check not in self._catalog_checks:
                self._validate_successor(payload)
                require(check==(str(self.root.resolve()),sha(raw),self._identity_material()),'PRE_CODE_CATALOG_AUTHORITY_CHANGED')
                self._catalog_checks.add(check)
        return payload

    def effective(self, payload, workspace_id=None):
        """Add a separately versioned authoring capability, never rewrite a pin.

        Catalog topology, profiles and stored E/D identities remain unchanged.
        The capability can only extend the five existing operative I02 rows.
        """
        if payload['schema_id'] != SUCCESSOR_SCHEMA:
            return payload
        policy = self.root / LOCAL_CAPABILITY_POLICY
        if not policy.exists() and not policy.is_symlink():
            from .pre_code_blocks import effective as extend_block
            return extend_block(self.root,payload,workspace_id)
        from devpilot_core.validation.authoring_identity import _physical_d_path
        _physical_d_path(policy)
        raw = policy.read_bytes()
        row = strict_json(raw)
        require(set(row) == {'schema','version','catalog_version','catalog_lf_sha256','stages'}
                and row['schema'] == 'IE-PRECODE-LOCAL-CAPABILITY/1' and row['version'] == '1.0.0'
                and row['catalog_version'] == payload['version']
                and row['catalog_lf_sha256'] == sha((self.root / SUCCESSOR_PATH).read_bytes().replace(b'\r\n',b'\n'))
                and row['stages'] == list(LOCAL_I02_STAGES), 'PRE_CODE_LOCAL_CAPABILITY_INVALID')
        effective = deepcopy(payload)
        matches = [s for s in effective['stages'] if s['stage_id'] in LOCAL_I02_STAGES]
        require([s['stage_id'] for s in matches] == list(LOCAL_I02_STAGES), 'PRE_CODE_LOCAL_CAPABILITY_INVALID')
        for stage in matches:
            require(stage.get('operative') and stage.get('tranche') == 'I02'
                    and 'IE_D' in stage['allowed_modes'] and 'LOCAL_MODEL' not in stage['allowed_modes'],
                    'PRE_CODE_LOCAL_CAPABILITY_INVALID')
            stage['allowed_modes'].append('LOCAL_MODEL')
        effective['local_capability'] = {'version': row['version'], 'sha256': sha(raw.replace(b'\r\n',b'\n'))}
        from .pre_code_blocks import effective as extend_block
        return extend_block(self.root,effective,workspace_id)

    def for_state(self, state):
        require(type(state) is dict, 'PRE_CODE_STATE_INVALID')
        # An explicit null pin is invalid, not a request for the legacy default.
        if 'catalog_selection' in state:
            require(state['catalog_selection'] is not None, 'PRE_CODE_CATALOG_PIN_INVALID')
        return self.load(state.get('catalog_selection'))

    def _validate_successor(self, payload):
        authority = payload.get('authority', {})
        require(authority.get('mip_registry') == MIP_PATH.as_posix(), 'PRE_CODE_MIP_AUTHORITY_INVALID')
        mip_raw = (self.root / MIP_PATH).read_bytes()
        require(sha(mip_raw.replace(b'\r\n', b'\n')) == authority.get('mip_registry_sha256'),
                'PRE_CODE_MIP_AUTHORITY_STALE')
        mip = strict_json(mip_raw)
        artifacts = {a['artifact_id']: a for p in mip['phases'] for a in p['required_artifacts']}
        bindings = strict_json((self.root / PROFILE_PATH).read_bytes())['authoring_bindings']['bindings']
        stages = payload['stages']
        by_id = {s['stage_id']: s for s in stages}
        for s in stages:
            require(type(s.get('operative')) is bool and type(s.get('depends_on')) is list
                    and len(set(s['depends_on'])) == len(s['depends_on']), 'PRE_CODE_CATALOG_CONTRACT_INVALID')
            require(set(s['depends_on']) <= set(by_id) and s['stage_id'] not in s['depends_on'],
                    'PRE_CODE_DAG_INVALID')
            require(all(by_id[parent]['order'] < s['order'] for parent in s['depends_on']), 'PRE_CODE_DAG_CYCLE')
            require(s['operative'] or not s['allowed_modes'], 'PRE_CODE_FUTURE_MODE_DENIED')
            if s['semantic_type'] in {r['semantic_type'] for r in bindings}:
                matches = [r for r in bindings if r['semantic_type'] == s['semantic_type']]
                require(len(matches) == 1, 'PRE_CODE_PROFILE_AMBIGUOUS')
                r = matches[0]
                require(r['profile_id'] == s['profile_id'] and r['stage'] == s['mip_stage']
                        and r['mip_artifact_ids'] == s['mip_artifact_ids'], 'PRE_CODE_PROFILE_BINDING_STALE')
                for artifact_id in s['mip_artifact_ids']:
                    require(artifact_id in artifacts and artifacts[artifact_id]['filename'] ==
                            PurePosixPath(s['relative_path']).name, 'PRE_CODE_CANONICAL_PATH_MISMATCH')
                self.binding(s, 'catalog-validation')
            else:
                require(s['tranche'] == 'HISTORICAL', 'PRE_CODE_PROFILE_UNRESOLVED')
                profile = ArtifactProfileRegistry(self.root).select(Path(s['relative_path']))
                require(profile.id == s['profile_id'], 'PRE_CODE_PROFILE_UNRESOLVED')

    def binding(self, stage, workspace_id):
        """Resolve the existing semantic binding without generic fallback."""
        require(type(workspace_id) is str and workspace_id not in ('.', '..'), 'INVALID_ARTIFACT_KEY')
        material=self._identity_material()
        cache_key=(str(self.root.resolve()),workspace_id,stage['semantic_type'],tuple(stage['mip_artifact_ids']),material)
        if cache_key in self._bindings:return deepcopy(self._bindings[cache_key])
        profile_raw=(self.root/PROFILE_PATH).read_bytes()
        require(sha(profile_raw)==material[0],'PRE_CODE_CATALOG_AUTHORITY_CHANGED')
        bindings = strict_json(profile_raw)['authoring_bindings']['bindings']
        rows = [r for r in bindings if r['semantic_type'] == stage['semantic_type']]
        require(len(rows) == 1, 'PRE_CODE_PROFILE_UNRESOLVED')
        row = rows[0]
        artifact_id = (stage['mip_artifact_ids'] or ['precode.' + stage['stage_id']])[0]
        key = ArtifactKey(workspace_id, row['semantic_type'], row['stage'], artifact_id)
        resolved = ArtifactProfileRegistry(self.root).resolve_authoring(key,
            catalog_sha256=material[0],
            profile_version=row['profile_version'], rubric_version=row['rubric']['version'], enabled=True)
        require(material==self._identity_material(),'PRE_CODE_CATALOG_AUTHORITY_CHANGED')
        value=json.loads(json.dumps(asdict(resolved),ensure_ascii=False))
        self._bindings[cache_key]=deepcopy(value)
        return value

    def bootstrap_selection(self,workspace_id,workspace_root):
        from devpilot_core.validation.authoring_identity import _physical_d_path
        from devpilot_core.workspace.project_entry_contracts import stable_sha256
        path=Path(workspace_root)/'.devpilot/bootstrap-execution.json'
        if not path.is_file():return None
        _physical_d_path(path);receipt=strict_json(path.read_bytes());selection=receipt.get('pre_code_catalog_selection')
        if selection is None:return None
        require(receipt.get('status')=='PASS' and receipt.get('entry_mode')=='CREATE_NEW' and receipt.get('project_id')==workspace_id and receipt.get('target_root')==str(Path(workspace_root).resolve()) and receipt.get('execution_hash')==stable_sha256({k:v for k,v in receipt.items() if k!='execution_hash'}),'PRE_CODE_BOOTSTRAP_PIN_INVALID')
        self.load(selection);return selection

    def inventory(self, payload):
        """Full MIP INTAKE–TEST_PLAN inventory, including non-document duties.

        MIP's phase ordering remains normative. A wizard authoring checkpoint
        is only a mapping and never proof of phase applicability/completion.
        """
        mip = strict_json((self.root / MIP_PATH).read_bytes())
        standard_raw=(self.root/mip['source_standard']['path']).read_bytes()
        require(sha(standard_raw.replace(b'\r\n',b'\n'))==mip['source_standard']['source_sha256'],'PRE_CODE_MIP_STANDARD_STALE')
        standard=standard_raw.decode('utf8')
        rows = []
        for phase in mip['phases']:
            if phase['ordinal'] > 13:
                continue
            heading = re.search(r'### Fase ' + str(phase['ordinal']) + r' —.*?(?=\n### Fase |\Z)', standard, re.S)
            responsible = re.search(r'\| Responsables \| (.*?) \|', heading.group(0)) if heading else None
            owner = responsible.group(1) if responsible else 'MIPSoftware: revisar autoridad de fase'
            for artifact in phase['required_artifacts']:
                mapped = [s for s in payload['stages'] if artifact['artifact_id'] in s.get('mip_artifact_ids', [])
                          or artifact.get('filename') == PurePosixPath(s['relative_path']).name]
                rows.append({'obligation_id': artifact['artifact_id'], 'phase': phase['phase'],
                    'phase_order': phase['ordinal'], 'label': artifact['label'], 'filename': artifact['filename'],
                    'kind': 'DOCUMENT' if artifact['filename'] else 'NON_DOCUMENT', 'owner': owner,
                    'applicability': 'REQUIRED_BY_PHASE_AUTHORITY', 'stage_ids': [s['stage_id'] for s in mapped],
                    'tranche': mapped[0].get('tranche', 'HISTORICAL') if len(mapped) == 1 else 'T4_PENDING',
                    'availability': ('OPERATIVE' if mapped[0].get('operative', True) else 'PLANNED') if len(mapped) == 1 else 'PLANNED',
                    'source_refs': phase['source_refs'], 'accepted': False})
            for kind, key in [('PREREQUISITE', 'required_prerequisites'), ('EXIT_GATE', 'exit_gate')]:
                duties = phase[key] if kind == 'PREREQUISITE' else [phase[key]['gate_id']]
                for duty in duties:
                    rows.append({'obligation_id': duty, 'phase': phase['phase'], 'phase_order': phase['ordinal'],
                        'label': duty, 'filename': None, 'kind': kind, 'owner': owner,
                        'applicability': 'REQUIRED_BY_PHASE_AUTHORITY', 'stage_ids': [], 'tranche': 'T4_PENDING',
                        'availability': 'PLANNED', 'source_refs': phase['source_refs'], 'accepted': False})
        return rows
