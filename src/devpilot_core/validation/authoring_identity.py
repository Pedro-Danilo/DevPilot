"""INT02-I01: opt-in read-only contract over existing PRODUCT owners.

No new persistent registry, endpoint, writer, model or runtime switch. The
server composition is a D/mock staging seam, not a public authorization API.
Legacy selectors remain unchanged. Project source authority is read from the
existing engineering-state repository, never from client-supplied records.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any

from devpilot_core.guided_sdlc.mip_lifecycle import MIPWorkflowRegistry
from devpilot_core.guided_sdlc.registry_binding import WorkspaceRegistryBindingResolver
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from devpilot_core.identity.server_rbac import ServerRBACEnforcer
from devpilot_core.identity.auth_models import AuthenticatedPrincipal
from devpilot_core.docs_governance.authority import DocumentationAuthorityGraph
from devpilot_core.docs_governance.registry import load_documentation_source_registry
from devpilot_core.miasi.registry import MiasiRegistryValidator
from devpilot_core.miasi.applicability import MIASIApplicabilityEvaluator
from devpilot_core.policy import PathGuard, PolicyEffect, SecretGuard
from devpilot_core.validation.project_profile import ProjectFacts

_ID = re.compile(r"[A-Za-z0-9_.-]{1,256}")
_SHA = re.compile(r"[0-9a-f]{64}")

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def digest(data: Any) -> str:
    return sha(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False).encode("utf-8"))

class IdentityBlock(ValueError):
    """Typed deterministic denial; no raw exception or secret propagation."""


def require(ok: bool, code: str) -> None:
    if not ok:
        raise IdentityBlock(code)


def strict_json(data: bytes) -> dict:
    def pairs(items):
        out = {}
        for k, v in items:
            require(k not in out, "DUPLICATE_CONTRACT_KEY")
            out[k] = v
        return out
    def bad_constant(_):
        raise IdentityBlock("INVALID_CONTRACT_NUMBER")
    try:
        result = json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad_constant)
    except (ValueError, UnicodeError) as exc:
        if isinstance(exc, IdentityBlock):
            raise
        raise IdentityBlock("INVALID_CONTRACT_JSON") from None
    require(isinstance(result, dict), "INVALID_CONTRACT_JSON")
    return result

@dataclass(frozen=True)
class ArtifactKey:
    workspace_id: str
    semantic_type: str
    stage: str
    artifact_id: str

    def __post_init__(self):
        require(all(isinstance(x, str) and _ID.fullmatch(x) for x in
                    (self.workspace_id, self.semantic_type, self.stage, self.artifact_id)),
                "INVALID_ARTIFACT_KEY")

@dataclass(frozen=True)
class ResolvedProfile:
    key: ArtifactKey
    profile_id: str
    profile_version: str
    structural_profile_id: str
    structural_profile_version: str
    rubric_id: str
    rubric_version: str
    rubric_slots: tuple[str, ...]
    rubric_anchors: tuple[str, ...]
    obligations: tuple[str, ...]
    mip_artifact_ids: tuple[str, ...]
    catalog_sha256: str
    source_sha256: str
    source_profile_version: str
    source_rubric_version: str
    binding_sha256: str


def resolve_profile(registry, key: ArtifactKey, *, catalog_sha256: str,
                    profile_version: str, rubric_version: str, enabled: bool = False) -> ResolvedProfile:
    require(enabled is True, "AUTHORING_FLAG_OFF")
    require(isinstance(key, ArtifactKey), "INVALID_ARTIFACT_KEY")
    raw = registry.resolved_catalog_path.read_bytes()
    require(_SHA.fullmatch(catalog_sha256 or "") is not None and sha(raw) == catalog_sha256,
            "PROFILE_CATALOG_STALE")
    payload = strict_json(raw)
    from devpilot_core.schemas import SchemaValidator
    validated = SchemaValidator(registry.root).validate_payload(schema="ArtifactProfiles", payload=payload,
                                                                 instance_label="authoring-catalog")
    require(validated.ok, "PROFILE_CATALOG_INVALID")
    ext = payload.get("authoring_bindings", {})
    require(ext.get("contract_version") == "1.0.0" and ext.get("enabled_by_default") is False,
            "PROFILE_CONTRACT_UNREPRESENTABLE")
    rows = ext.get("bindings", [])
    ids = [r["semantic_type"] for r in rows]
    require(len(set(ids)) == len(ids), "PROFILE_AMBIGUOUS")
    matches = [r for r in rows if key.semantic_type in [r["semantic_type"], *r["aliases"]]]
    require(len(matches) == 1, "PROFILE_AMBIGUOUS" if matches else "PROFILE_UNRESOLVED")
    r = matches[0]
    require(key.stage == r["stage"], "PROFILE_STAGE_MISMATCH")
    require(profile_version == r["profile_version"] and rubric_version == r["rubric"]["version"],
            "PROFILE_BINDING_STALE")
    # Structural profile must be explicit and versioned. Generic legacy
    # projection is allowed only for an exact, non-generic semantic binding.
    legacy = [*payload["profiles"], payload["generic_profile"]]
    selected = [p for p in legacy if p["id"] == r["structural_profile_id"]]
    require(len(selected) == 1 and selected[0].get("profile_version", "1.0.0") ==
            r["structural_profile_version"], "STRUCTURAL_PROFILE_STALE")
    require(r["semantic_type"] != "generic-markdown", "PROFILE_UNRESOLVED")
    rub = r["rubric"]
    return ResolvedProfile(ArtifactKey(key.workspace_id, r["semantic_type"], key.stage, key.artifact_id),
        r["profile_id"], r["profile_version"], r["structural_profile_id"], r["structural_profile_version"],
        rub["id"], rub["version"], tuple(rub["slots"]), tuple(rub["anchors"]), tuple(r["obligations"]),
        tuple(r["mip_artifact_ids"]), catalog_sha256, r["source_sha256"], r["source_profile_version"],
        rub["source_version"], digest(r))


def mip_coverage(root: Path, resolved: ResolvedProfile, *, expected_registry_version: str) -> dict:
    """Report scope and uncovered mandatory IDs; no lifecycle advancement."""
    registry = MIPWorkflowRegistry(root)
    require(registry.registry_version == expected_registry_version, "MIP_REGISTRY_STALE")
    phase = registry.by_phase.get(resolved.key.stage)
    require(phase is not None, "APPLICABILITY_PENDING")
    required = {a["artifact_id"] for a in phase["required_artifacts"]}
    mapped = set(resolved.mip_artifact_ids)
    require(mapped <= required, "MIP_BINDING_INVALID")
    # Mapped is a design association, not completion. Do not cover others by name.
    uncovered = sorted(required - mapped)
    return {"registry_version": registry.registry_version, "stage": resolved.key.stage,
            "required_ids": sorted(required), "mapped_ids": sorted(mapped), "uncovered_ids": uncovered,
            "status": "APPLICABILITY_PENDING" if uncovered else "MAPPED_NOT_ACCEPTED",
            "coverage_scope": registry.coverage_report(), "phase_advance_allowed": False}


@dataclass(frozen=True)
class SourceRequest:
    workspace_id: str
    source_id: str
    expected_sha256: str
    state_sequence: int

@dataclass(frozen=True)
class AuthorizedSource:
    workspace_id: str
    source_id: str
    physical_sha256: str
    version: str
    locator: str
    authority: str

@dataclass(frozen=True)
class StagingIntakeD:
    """Internal, explicitly authorized synthetic intake binding (not a lifecycle state).

    Construct only by the staging coordinator after real server bootstrap and
    its independent act. No API parsing or grant from model/client fields.
    The physical receipt hash and source hash are supplied by that coordinator;
    a receipt's self-hash alone is not authority.
    """
    workspace_id: str
    workspace_root: Path
    workspace_parent: Path
    runtime_registry_sha256: str
    bootstrap_receipt_sha256: str
    source_sha256: str
    approval_id: str
    plan_hash: str
    actor_id: str
    act_sha256: str

    def validate(self, root: Path) -> None:
        require(type(self.workspace_root) is type(root) and isinstance(self.workspace_parent, Path), 'INTAKE_D_SCOPE_BLOCK')
        require(root.name == 's' and self.workspace_parent == root.parent / 'w'
                and self.workspace_root.parent == self.workspace_parent
                and self.workspace_root.name == self.workspace_id
                and _ID.fullmatch(self.workspace_id) is not None
                and all(isinstance(x,str) and _SHA.fullmatch(x) for x in
                    (self.runtime_registry_sha256,self.bootstrap_receipt_sha256,self.source_sha256,self.plan_hash,self.act_sha256))
                and bool(self.approval_id) and bool(self.actor_id), 'INTAKE_D_SCOPE_BLOCK')
        for p in (root, self.workspace_parent, self.workspace_root):
            _physical_d_path(p)


def _physical_d_path(path: Path) -> None:
    """No symlink, junction or other reparse point in any existing component."""
    require(path.is_absolute(), 'INTAKE_D_SCOPE_BLOCK')
    for p in (path, *path.parents):
        try:
            st = p.lstat()
        except OSError:
            raise IdentityBlock('INTAKE_D_SCOPE_BLOCK') from None
        require(not stat.S_ISLNK(st.st_mode) and not (getattr(st,'st_file_attributes',0) & 0x400), 'INTAKE_D_SCOPE_BLOCK')
    require(path.resolve(strict=True) == path, 'INTAKE_D_SCOPE_BLOCK')


class AuthoringAuthorityReader:
    """Server-only D staging seam over registered workspace and canonical state.

    Production route integration/real source consumption are not enabled here.
    The caller is the trusted authenticated server, not raw request JSON. Pins
    are supplied by the material act, not the model/client. Only relative
    staging workspaces are admitted by this increment.
    """
    def __init__(self, root: Path, *, authority_pins: dict[str, str], enabled: bool = False,
                 staging_intake: StagingIntakeD | None = None, runtime_registry_sha256: str | None = None, runtime_workspace_root: Path | None = None):
        require(enabled is True, "AUTHORING_FLAG_OFF")
        self.root = Path(root).resolve()
        from devpilot_core.application.pre_code_catalog import PreCodeCatalog
        self._pre_code_catalogs=PreCodeCatalog(self.root)
        self.pins = dict(authority_pins)
        self.staging_intake = staging_intake
        self.runtime_registry_sha256 = runtime_registry_sha256
        self.runtime_workspace_root = runtime_workspace_root
        if runtime_registry_sha256 is not None:
            require(staging_intake is None and isinstance(runtime_workspace_root, Path) and _SHA.fullmatch(runtime_registry_sha256) is not None, "SOURCE_SCOPE_BLOCK")
            _physical_d_path(runtime_workspace_root)
        if staging_intake is not None:
            require(type(staging_intake) is StagingIntakeD, 'INTAKE_D_SCOPE_BLOCK')
            staging_intake.validate(self.root)
        self.resolver = WorkspaceRegistryBindingResolver(self.root, registry_path=(
            'outputs/runtime/active_workspace_registry.json' if staging_intake is not None or runtime_registry_sha256 is not None
            else '.devpilot/workspaces/workspace_registry.json'))
        self.repository = WorkspaceEngineeringStateRepository(self.root, resolver=self.resolver)

    def _scope(self, principal: AuthenticatedPrincipal, workspace_id: str):
        require(isinstance(principal, AuthenticatedPrincipal) and principal.auth_method == "human-session"
                and bool(principal.actor_id) and isinstance(workspace_id, str) and _ID.fullmatch(workspace_id) is not None,
                "SOURCE_SCOPE_BLOCK")
        # Reuse existing authenticated document-read action; no write grant.
        decision = ServerRBACEnforcer(self.root).authorize_route(principal, method="GET",
                       path="/api/v1/workspace/documents/source", workspace_id=workspace_id)
        require(decision.allowed and decision.workspace_id == workspace_id, "SOURCE_SCOPE_BLOCK")
        try:
            binding = self.resolver.resolve(workspace_id)
            if self.runtime_registry_sha256 is not None:
                require(binding.root == self.runtime_workspace_root and workspace_id in principal.workspace_scopes and 'owner' in ServerRBACEnforcer(self.root).canonical_roles(principal), "SOURCE_SCOPE_BLOCK")
            elif self.staging_intake is None:
                binding.root.relative_to(self.root)
            else:
                permit = self.staging_intake
                permit.validate(self.root)
                require(binding.root == permit.workspace_root and workspace_id == permit.workspace_id
                        and binding.project_id == permit.workspace_id and principal.actor_id == permit.actor_id
                        and 'owner' in ServerRBACEnforcer(self.root).canonical_roles(principal)
                        and workspace_id in principal.workspace_scopes, 'INTAKE_D_SCOPE_BLOCK')
            state = self.repository.load(workspace_id)
        except (ValueError, KeyError, OSError, RuntimeError):
            raise IdentityBlock("SOURCE_BINDING_BLOCK") from None
        return binding, state

    def _check_pins(self):
        required = (".devpilot/docs_governance/source_registry.json",
                    ".devpilot/docs_governance/documentation_authority_graph.json",
                    ".devpilot/workspaces/workspace_registry.json",
                    ".devpilot/identity/server_rbac_policy_catalog.json")
        for rel in required:
            p = self.root / rel
            require(p.is_file() and sha(p.read_bytes()) == self.pins.get(rel), "AUTHORITY_REBIND_REQUIRED")
        if self.staging_intake is not None:
            p = self.root / 'outputs/runtime/active_workspace_registry.json'
            _physical_d_path(p)
            raw = p.read_bytes()
            require(sha(raw) == self.staging_intake.runtime_registry_sha256
                    and strict_json(raw).get('active_workspace_id') == self.staging_intake.workspace_id,
                    'AUTHORITY_REBIND_REQUIRED')
        if self.runtime_registry_sha256 is not None:
            p = self.root / 'outputs/runtime/active_workspace_registry.json'
            _physical_d_path(p)
            require(sha(p.read_bytes()) == self.runtime_registry_sha256, 'AUTHORITY_REBIND_REQUIRED')
        # Interpret the existing registry/graph, not a competing registry.
        reg = load_documentation_source_registry(self.root)
        graph = DocumentationAuthorityGraph(self.root)
        require(bool(reg.registry_id and graph.payload.get("graph_id")), "AUTHORITY_REBIND_REQUIRED")
        return reg, graph

    def miasi_scope(self, principal: AuthenticatedPrincipal, workspace_id: str, *, facts: ProjectFacts):
        self._check_pins()
        binding, state = self._scope(principal, workspace_id)
        require(facts.project_id == binding.project_id and facts.state == "FROZEN" and bool(facts.evidence_refs),
                "MIASI_SCOPE_UNKNOWN")
        from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
        pesp = ArtifactProfileRegistry(self.root).evaluate_project_applicability(facts)
        # Reuse existing runtime scope decision; missing persisted context is UNKNOWN/BLOCK.
        result = MIASIApplicabilityEvaluator(self.root).evaluate_workspace(workspace_id, state.to_payload())
        expected = next(x["applicability"] for x in pesp["standards"] if x["id"] == "MIASI")
        consistent = (expected == "NOT_APPLICABLE" and result.status == "NOT_APPLICABLE") or (
            expected == "REQUIRED" and result.status == "APPLICABLE")
        require(consistent, "MIASI_SCOPE_UNKNOWN")
        findings = MiasiRegistryValidator(self.root).validate_all() if result.status == "APPLICABLE" else None
        return {"scope": result.status, "gate": result.gate_status, "evidence_refs": list(result.evidence_refs),
                "registry_ok": findings.ok if findings else None, "write_allowed": False,
                "pesp_fingerprint": pesp["fingerprint"]}

    def authorize_sources(self, principal: AuthenticatedPrincipal, workspace_id: str,
                          requests: tuple[SourceRequest, ...]) -> dict:
        metadata, _ = self._authorize_sources_snapshot(principal, workspace_id, requests)
        return metadata

    def _authorize_sources_snapshot(self, principal: AuthenticatedPrincipal, workspace_id: str,
                                    requests: tuple[SourceRequest, ...], *, max_total_bytes: int | None = None) -> tuple[dict, dict[str, bytes]]:
        """Internal I02 seam: return the SAME bytes that passed authority checks.

        No second unchecked filesystem read; never expose this method to clients.
        Live authority remains disabled by the staging act.
        """
        # Check before reading source bytes. A read is not permission for egress/write.
        require(bool(requests) and all(isinstance(r, SourceRequest) for r in requests), "SOURCE_SCOPE_BLOCK")
        require(all(r.workspace_id == workspace_id for r in requests), "SOURCE_SCOPE_BLOCK")
        require(len({r.source_id for r in requests}) == len(requests), "SOURCE_AUTHORITY_BLOCK")
        reg, graph = self._check_pins()
        binding, state = self._scope(principal, workspace_id)
        current_sources=state.revalidation.get('current_authorized_sources',{})
        source_successor=('SOURCE_SUCCESSOR_ACTIVATED' in state.revalidation.get('reason_codes',[]) and
                          all(current_sources.get(r.source_id)==r.expected_sha256 for r in requests))
        require(state.revalidation.get("status") in {"NOT_REQUIRED", "RESOLVED"} or source_successor, "SOURCE_AUTHORITY_BLOCK")
        if self.staging_intake is not None:
            return self._intake_snapshot(principal, binding, state, requests, max_total_bytes)
        out = []
        contents = {}
        total_bytes = 0
        require(max_total_bytes is None or (type(max_total_bytes) is int and max_total_bytes > 0), "CONTEXT_BUDGET_INVALID")
        for r in requests:
            require(type(r.state_sequence) is int and r.state_sequence == state.sequence and
                    isinstance(r.source_id, str) and _ID.fullmatch(r.source_id) is not None and
                    isinstance(r.expected_sha256, str) and _SHA.fullmatch(r.expected_sha256) is not None,
                    "SOURCE_BINDING_STALE")
            matches = [a for a in state.artifacts if a.get("artifact_id") == r.source_id]
            require(len(matches) == 1 and matches[0].get("lifecycle") == "FROZEN", "SOURCE_AUTHORITY_BLOCK")
            a = matches[0]; loc = a.get("source_ref")
            from devpilot_core.application.pre_code_authority import validate_catalog_frozen_source
            validate_catalog_frozen_source(self.root, workspace_id, a.get('artifact_type', r.source_id), binding.root, catalogs=self._pre_code_catalogs)
            require(isinstance(loc, str) and loc and "\\" not in loc and ":" not in loc,
                    "SOURCE_SCOPE_BLOCK")
            posix = PurePosixPath(loc)
            require(not posix.is_absolute() and ".." not in posix.parts and posix.parts[0] == "docs"
                    and posix.suffix.lower() in {".md", ".txt", ".json"}, "SOURCE_SCOPE_BLOCK")
            # Where PRODUCT has an explicit global doc mapping for this same workspace,
            # do not treat inactive/historical or superseded graph entries as authoritative.
            if binding.root == self.root:
                docs = [x for x in reg.documents if x.path == loc]
                nodes = [x for x in graph.nodes if x.path == loc]
                if docs:
                    require(len(docs) == 1 and docs[0].lifecycle == "active" and
                            docs[0].classification in {"source-of-truth", "machine-readable-source"},
                            "SOURCE_AUTHORITY_BLOCK")
                if nodes:
                    require(any(n.authority_kind == "current-active" and n.lifecycle == "active" and
                                n in graph.current_authorities(n.subject) for n in nodes), "SOURCE_AUTHORITY_BLOCK")
            fp = [f.get("sha256") for f in state.source_fingerprints if f.get("source_ref") == loc]
            require(len(fp) == 1 and fp[0] == a.get("fingerprint") == r.expected_sha256,
                    "SOURCE_AUTHORITY_BLOCK")
            path = binding.root.joinpath(*posix.parts)
            cur = binding.root
            for part in posix.parts:
                cur = cur / part
                require(not cur.is_symlink() and not getattr(cur, "is_junction", lambda: False)(), "SOURCE_SCOPE_BLOCK")
            try:
                path.resolve(strict=True).relative_to(binding.root)
                require(PathGuard(binding.root).evaluate(path, action="read").effect == PolicyEffect.ALLOW,
                        "SOURCE_SCOPE_BLOCK")
                require(path.is_file(), "SOURCE_AUTHORITY_BLOCK")
                limit = min(4_000_000, max_total_bytes-total_bytes) if max_total_bytes is not None else 4_000_000
                require(limit > 0, "CONTEXT_INSUFFICIENT: BUDGET")
                with path.open("rb") as f:
                    raw = f.read(limit+1)
                require(max_total_bytes is None or total_bytes+len(raw) <= max_total_bytes, "CONTEXT_INSUFFICIENT: BUDGET")
                total_bytes += len(raw)
                require(len(raw) <= 4_000_000 and sha(raw) == r.expected_sha256, "SOURCE_AUTHORITY_BLOCK")
                require(SecretGuard(self.root).scan_text(raw.decode("utf-8"), subject=loc).effect == PolicyEffect.ALLOW,
                        "SOURCE_CONTENT_BLOCK")
            except (OSError, UnicodeError, ValueError) as exc:
                if isinstance(exc, IdentityBlock):
                    raise
                raise IdentityBlock("SOURCE_AUTHORITY_BLOCK") from None
            # Engineering-state sequence is binding revision, not an invented document version.
            contents[r.source_id] = raw
            out.append(AuthorizedSource(workspace_id, r.source_id, r.expected_sha256,
                        f"engineering-state:{state.sequence}", loc, "PRODUCT_FROZEN_STATE"))
        require(self.repository.load(workspace_id) == state, "SOURCE_BINDING_STALE")
        self._check_pins()
        from dataclasses import asdict
        ordered = sorted((asdict(x) for x in out), key=lambda x: x["source_id"])
        binding=getattr(self,'_unchanged_source_revision',None)
        if binding is not None:
            prior,sequence=binding
            # First authorize/read the CURRENT registry and physical bytes as
            # above. Only then reuse the original version attestation for an
            # unchanged required source set; unrelated audit additions cannot
            # manufacture a different request/cycle or an AUTHOR retry.
            require(type(sequence) is int and 0<=sequence<=state.sequence and prior.get('source_set_sha256')==digest(prior.get('sources')),'SOURCE_BINDING_STALE')
            previous=prior['sources']
            require(all(x.get('version')==f'engineering-state:{sequence}' for x in previous) and
                    [{k:v for k,v in x.items() if k!='version'} for x in previous]==[{k:v for k,v in x.items() if k!='version'} for x in ordered],'SOURCE_BINDING_STALE')
            ordered=previous
        return ({"sources": ordered, "source_set_sha256": digest(ordered), "digest_version": "JSON-SORTED-UTF8-v1",
                "write_allowed": False, "egress_allowed": False, "authority_scope": "D_STAGING_ONLY"}, contents)

    def _intake_snapshot(self, principal, binding, state, requests, max_total_bytes):
        """Only the exact bootstrap README under the explicit synthetic D act.

        Does not declare FROZEN, set engineering state, grant egress or create
        source authority for a real project. Caller must have bound the actual
        server bootstrap receipt to the independent staging act.
        """
        permit = self.staging_intake
        require(permit is not None and len(requests) == 1, 'INTAKE_D_SCOPE_BLOCK')
        req = requests[0]
        require(req.source_id == 'project-intake' and req.state_sequence == state.sequence
                and type(req.state_sequence) is int and req.expected_sha256 == permit.source_sha256
                and state.current_step == 'idea-intake' and not state.artifacts,
                'INTAKE_D_BINDING_STALE')
        receipt_path = binding.root / '.devpilot/bootstrap-execution.json'
        source_path = binding.root / 'README.md'
        _physical_d_path(receipt_path); _physical_d_path(source_path)
        require(PathGuard(binding.root).evaluate(source_path, action='read').effect == PolicyEffect.ALLOW,
                'INTAKE_D_SCOPE_BLOCK')
        try:
            with receipt_path.open('rb') as f: receipt_raw = f.read(4_000_001)
            require(len(receipt_raw) <= 4_000_000 and sha(receipt_raw) == permit.bootstrap_receipt_sha256,
                    'INTAKE_D_RECEIPT_BLOCK')
            receipt = strict_json(receipt_raw)
            from devpilot_core.workspace.project_entry_contracts import stable_sha256
            receipt_hash = receipt.pop('execution_hash', None)
            require(receipt_hash == stable_sha256(receipt) and receipt.get('status') == 'PASS'
                    and receipt.get('project_id') == binding.project_id
                    and Path(str(receipt.get('target_root',''))) == binding.root
                    and receipt.get('approval_id') == permit.approval_id
                    and receipt.get('plan_hash') == permit.plan_hash
                    and receipt.get('actor_id') == principal.actor_id
                    and receipt.get('role_at_decision') == 'owner'
                    and receipt.get('entry_mode') == 'CREATE_NEW'
                    and receipt.get('network_used') is False and receipt.get('external_api_used') is False,
                    'INTAKE_D_RECEIPT_BLOCK')
            rows = [r for r in receipt.get('target_inventory', []) if r.get('path') == 'README.md']
            require(len(rows) == 1 and rows[0].get('sha256') == permit.source_sha256,
                    'INTAKE_D_RECEIPT_BLOCK')
            require(max_total_bytes is None or (type(max_total_bytes) is int and max_total_bytes > 0), 'CONTEXT_BUDGET_INVALID')
            cap = min(4_000_000, max_total_bytes or 4_000_000)
            with source_path.open('rb') as f: raw = f.read(cap+1)
            require(len(raw) <= cap and len(raw) == rows[0].get('bytes')
                    and sha(raw) == permit.source_sha256, 'INTAKE_D_SOURCE_BLOCK')
            require(SecretGuard(self.root).scan_text(raw.decode('utf-8'),subject='README.md').effect == PolicyEffect.ALLOW,
                    'SOURCE_CONTENT_BLOCK')
        except (OSError, UnicodeError, TypeError, AttributeError) as exc:
            raise IdentityBlock('INTAKE_D_SOURCE_BLOCK') from None
        require(self.repository.load(binding.workspace_id) == state, 'SOURCE_BINDING_STALE')
        self._check_pins()
        # Re-read bounded exact receipt after the source, not a self-asserted label.
        with receipt_path.open('rb') as f: require(sha(f.read(4_000_001)) == permit.bootstrap_receipt_sha256, 'INTAKE_D_RECEIPT_BLOCK')
        from dataclasses import asdict
        row = asdict(AuthorizedSource(binding.workspace_id, req.source_id, permit.source_sha256,
            f'engineering-state:{state.sequence}', 'README.md', 'PRODUCT_D_APPROVED_INTAKE'))
        row['intake_act_sha256'] = permit.act_sha256
        row['bootstrap_receipt_sha256'] = permit.bootstrap_receipt_sha256
        ordered=[row]
        return ({'sources':ordered,'source_set_sha256':digest(ordered),'digest_version':'JSON-SORTED-UTF8-v1',
                 'write_allowed':False,'egress_allowed':False,'authority_scope':'D_STAGING_ONLY'}, {req.source_id:raw})


@dataclass(frozen=True)
class AuthoringIntent:
    """I01 identity DTO only; source and prompt binding are I02, RAW check I04."""
    artifact_type: str
    document_intent: str
    required_obligations: tuple[str, ...]
    forbidden_assumptions: tuple[str, ...]
    profile_version: str
    parent_candidate_hash: str | None = None

    def validate(self, profile: ResolvedProfile) -> None:
        require(self.artifact_type == profile.key.semantic_type and
                self.profile_version == profile.profile_version, "PROFILE_BINDING_STALE")
        require(self.document_intent in {"CREATE_NEW_DOCUMENT", "REFINE_EXISTING_DOCUMENT"},
                "CONTRACT_UNREPRESENTABLE")
        require(set(profile.obligations) <= set(self.required_obligations) and
                bool(self.forbidden_assumptions) and all(isinstance(x, str) and x.strip() for x in
                    (*self.required_obligations, *self.forbidden_assumptions)), "CONTRACT_UNREPRESENTABLE")
        if self.document_intent == "REFINE_EXISTING_DOCUMENT":
            require(isinstance(self.parent_candidate_hash, str) and _SHA.fullmatch(self.parent_candidate_hash) is not None,
                    "CONTRACT_UNREPRESENTABLE")
        else:
            require(self.parent_candidate_hash is None, "CONTRACT_UNREPRESENTABLE")
