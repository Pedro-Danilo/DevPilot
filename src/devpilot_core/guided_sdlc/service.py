from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
from typing import Any, Mapping

from devpilot_core.miasi.applicability import MIASIApplicabilityEvaluator

from .repository import WorkspaceEngineeringStateRepository
from .project_progress import ProjectProgressEngine, ProjectProjection
from .reconciler import ReconciliationResult, WorkspaceReconciler
from .workflow_engine import TransitionEvidence, TransitionEvaluation, TransitionPreview, WorkflowEngine


GUIDED_SDLC_WORKSPACE_REGISTRY_ENV = "DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH"


class GuidedSDLCService:
    """Project-centric Guided SDLC orchestration.

    Transition evaluation/projection remain read-only. GSDLC-01-D adds bounded
    reconciliation; `execute=True` may persist only WorkspaceEngineeringState
    through its atomic repository and never writes managed workspace source.
    No HTTP/UI route is exposed here.
    """

    def __init__(
        self,
        repository: WorkspaceEngineeringStateRepository,
        workflow_engine: WorkflowEngine,
    ) -> None:
        self.repository = repository
        self.workflow_engine = workflow_engine

    @classmethod
    def from_platform_root(
        cls,
        platform_root: Path,
        *,
        catalog_path: str | Path = ".devpilot/gsdlc/workflow_transition_catalog.json",
        registry_path: str | Path | None = None,
    ) -> "GuidedSDLCService":
        root = Path(platform_root).resolve()
        raw = Path(catalog_path)
        resolved = raw if raw.is_absolute() else root / raw
        configured_registry = registry_path
        if configured_registry is None:
            runtime = root / 'outputs/runtime/active_workspace_registry.json'
            configured_registry = os.environ.get(GUIDED_SDLC_WORKSPACE_REGISTRY_ENV, "").strip() or ".devpilot/workspaces/workspace_registry.json"
            if runtime.is_file():
                configured_registry = runtime
        return cls(
            WorkspaceEngineeringStateRepository(root, registry_path=configured_registry),
            WorkflowEngine.from_catalog_path(resolved),
        )

    def evaluate_transition(
        self,
        *,
        workspace_id: str,
        transition_id: str,
        evidence: TransitionEvidence | Mapping[str, Any] | None = None,
    ) -> TransitionEvaluation:
        state = self.repository.load(workspace_id)
        return self.workflow_engine.evaluate(state, transition_id, evidence)

    def preview_transition(
        self,
        *,
        workspace_id: str,
        transition_id: str,
        evidence: TransitionEvidence | Mapping[str, Any] | None = None,
        updated_at_utc: str,
    ) -> TransitionPreview:
        state = self.repository.load(workspace_id)
        return self.workflow_engine.preview_advance(
            state,
            transition_id,
            evidence,
            updated_at_utc=updated_at_utc,
        )

    def project_status(
        self,
        *,
        workspace_id: str,
        observed_at_utc: str,
        expected_state_fingerprint: str | None = None,
    ) -> ProjectProjection:
        state = self.repository.load(workspace_id)
        projection = ProjectProgressEngine(self.workflow_engine).project(
            state,
            observed_at_utc=observed_at_utc,
            expected_state_fingerprint=expected_state_fingerprint,
        )
        # MIASI was introduced after the original Guided-SDLC project-status
        # contract. Historical/minimal workspaces used by general CLI/tests do
        # not necessarily materialize the MIASI policy catalog. Preserve the
        # deterministic base projection in that compatibility case; when the
        # policy exists it remains strict and any malformed policy still fails.
        miasi_policy = self.repository.platform_root / ".devpilot/miasi/applicability_policy.json"
        if not miasi_policy.is_file():
            return projection
        evaluator = MIASIApplicabilityEvaluator(self.repository.platform_root)
        context_path = evaluator.context_path(workspace_id)
        if not context_path.is_file():
            # MIASI applicability is intentionally decided during the governed
            # pre-code readiness segment, after product/technical context exists.
            # A newly bootstrapped project must remain resumable through Project
            # Status before that checkpoint. The dedicated pre-code service stays
            # fail-closed and will require a real applicability context when MIASI
            # becomes authoritative.
            try:
                context_source = context_path.relative_to(self.repository.platform_root).as_posix()
            except ValueError:
                context_source = str(context_path)
            deferred = {
                "status": "NOT_EVALUATED",
                "gate_status": "DEFERRED",
                "reason_codes": ["MIASI_APPLICABILITY_DEFERRED_UNTIL_PRE_CODE"],
                "risk_level": "unknown",
                "project_decision": {},
                "feature_decisions": [],
                "required_controls": [],
                "missing_controls": [],
                "policy_binding": {},
                "blockers": [],
                "evidence_refs": [],
                "context_source": context_source,
                "reevaluation_required": True,
                "agent_execution_allowed": False,
                "rag_execution_allowed": False,
                "execution_reason_code": "MIASI_EVALUATION_DEFERRED",
                "network_used": False,
                "external_api_used": False,
                "model_execution_used": False,
                "agents_executed": False,
                "rag_executed": False,
                "source_mutations_performed": False,
                "project_status_authoritative": False,
                "blocking_scope": "pre-code-readiness",
            }
            status = replace(projection.status, miasi=deferred)
            return replace(projection, status=status)

        miasi = evaluator.evaluate_workspace(workspace_id, state.to_payload())
        miasi_payload = miasi.to_payload()
        miasi_payload.update({
            "project_status_authoritative": True,
            "blocking_scope": "project-status",
        })
        status = replace(
            projection.status,
            miasi=miasi_payload,
            blockers=tuple(projection.status.blockers) + miasi.project_status_blockers(),
            source_refs=tuple(dict.fromkeys(tuple(projection.status.source_refs) + tuple(miasi.evidence_refs))),
        )
        return replace(projection, status=status)

    def next_action(
        self,
        *,
        workspace_id: str,
        observed_at_utc: str,
        expected_state_fingerprint: str | None = None,
    ) -> ProjectProjection:
        # Same deterministic projection source as project_status. Keeping one
        # implementation prevents future API/UI semantic drift.
        return self.project_status(
            workspace_id=workspace_id,
            observed_at_utc=observed_at_utc,
            expected_state_fingerprint=expected_state_fingerprint,
        )

    def reconcile(
        self,
        *,
        workspace_id: str,
        updated_at_utc: str,
        execute: bool = False,
    ) -> ReconciliationResult:
        state = self.repository.load(workspace_id)
        result = WorkspaceReconciler(self.repository).inspect(
            state,
            updated_at_utc=updated_at_utc,
        )
        if not execute or not result.state_changed:
            return result
        self.repository.save(
            result.successor_state,
            expected_sequence=state.sequence,
        )
        return ReconciliationResult(
            report=result.report.__class__(
                workspace_id=result.report.workspace_id,
                project_id=result.report.project_id,
                decision=result.report.decision,
                drift_entries=result.report.drift_entries,
                prior_git=result.report.prior_git,
                observed_git=result.report.observed_git,
                required_revalidation=result.report.required_revalidation,
                source_refs=result.report.source_refs,
                mutation_declaration={
                    **dict(result.report.mutation_declaration),
                    "engineering_state_saved": True,
                },
            ),
            current_state=result.current_state,
            successor_state=result.successor_state,
            state_changed=result.state_changed,
            state_persisted=True,
        )

    def reconcile_project_status(
        self,
        *,
        workspace_id: str,
        updated_at_utc: str,
        observed_at_utc: str,
        execute: bool = False,
    ) -> tuple[ReconciliationResult, ProjectProjection]:
        reconciliation = self.reconcile(
            workspace_id=workspace_id,
            updated_at_utc=updated_at_utc,
            execute=execute,
        )
        state = reconciliation.successor_state
        projection = ProjectProgressEngine(self.workflow_engine).project(
            state,
            observed_at_utc=observed_at_utc,
            expected_state_fingerprint=state.fingerprint(),
        )
        return reconciliation, projection
