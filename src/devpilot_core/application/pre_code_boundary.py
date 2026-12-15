from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from devpilot_core.miasi.applicability import MIASIApplicabilityEvaluator

PRE_CODE_STATE_ROOT = Path("outputs/pre_code_wizard/gsdlc_05_e")


def _deferred_miasi(platform_root: Path, workspace_id: str) -> dict[str, Any]:
    evaluator = MIASIApplicabilityEvaluator(platform_root)
    context_path = evaluator.context_path(workspace_id)
    try:
        context_source = context_path.relative_to(platform_root).as_posix()
    except ValueError:
        context_source = str(context_path)
    return {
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
        "pre_code_authoritative": False,
        "blocking_scope": "pre-code-readiness",
    }


def load_pre_code_boundary(platform_root: Path, workspace_id: str) -> dict[str, Any]:
    """Read-only bridge between the Pre-code runtime and cross-surface status.

    It never mutates WorkspaceEngineeringState or managed workspace source.
    MIPSoftware global lifecycle and the bounded Pre-code profile remain separate
    authorities; this projection only exposes their relationship honestly.
    """
    root = Path(platform_root).resolve()
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(workspace_id))
    state_path = root / PRE_CODE_STATE_ROOT / safe / "state.json"
    initial=None
    if not state_path.is_file():
        # The wizard already has a governed MISSING stage before its first
        # DRAFT. Project Status must project the same catalog without creating
        # state or requiring a draft solely to make navigation visible.
        try:
            from .ui_workspace_context import UiWorkspaceContextResolver
            from .pre_code_wizard_service import CATALOG
            from devpilot_core.workspace.manager import parse_project_yaml_metadata
            context=UiWorkspaceContextResolver(root).resolve()
            meta=parse_project_yaml_metadata(context.project_file) if context.valid and context.project_file else {}
            from .pre_code_catalog import PreCodeCatalog
            catalogs=PreCodeCatalog(root)
            selection=catalogs.bootstrap_selection(workspace_id,context.active_workspace_root) if context.valid and context.active_workspace_id==workspace_id else None
            catalog=catalogs.load(selection)
            if selection is not None:initial={'profile_id':catalog['profile_id'],'status':'NOT_STARTED','stages':{},'catalog_selection':selection}
            ids={x['stage_id'] for x in catalog['stages']}
            if context.active_workspace_id==workspace_id and meta.get('technology_decision_status')=='deferred-to-architecture' and catalog['schema_id']=='devpilot.gsdlc05e.pre_code_wizard_catalog.v1' and ids=={'product-vision','scope','requirements','architecture','security','test-strategy','traceability'}:
                initial={'profile_id':catalog['profile_id'],'status':'NOT_STARTED','stages':{}}
        except (OSError,ValueError,KeyError,TypeError):pass
    if not state_path.is_file() and initial is None:
        return {
            "available": False,
            "workspace_id": workspace_id,
            "state_path": state_path.relative_to(root).as_posix(),
            "reason_code": "PRE_CODE_RUNTIME_STATE_MISSING",
        }
    try:
        state = initial if initial is not None else json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return {
            "available": False,
            "workspace_id": workspace_id,
            "state_path": state_path.relative_to(root).as_posix(),
            "reason_code": "PRE_CODE_RUNTIME_STATE_INVALID",
        }
    stages = state.get("stages") if isinstance(state.get("stages"), dict) else {}
    try:
        from .pre_code_catalog import PreCodeCatalog
        catalog=PreCodeCatalog(root).for_state(state)
        descriptors=sorted(catalog['stages'],key=lambda s:s['order'])
        ordered=tuple(s['stage_id'] for s in descriptors)
        if stages and set(stages)!=set(ordered):raise ValueError('PRE_CODE_CATALOG_STATE_MISMATCH')
    except (OSError,ValueError,KeyError,TypeError):
        return {'available':False,'workspace_id':workspace_id,'reason_code':'PRE_CODE_CATALOG_STATE_INVALID',
                'read_only':True,'source_mutations_performed':False}
    statuses = {stage_id: str((stages.get(stage_id) or {}).get("status") or "MISSING") for stage_id in ordered}
    frozen = sum(1 for status in statuses.values() if status == "FROZEN")
    current = next((stage_id for stage_id in ordered if statuses[stage_id] != "FROZEN"), None)
    evaluator = MIASIApplicabilityEvaluator(root)
    context_path = evaluator.context_path(workspace_id)
    if context_path.is_file():
        try:
            miasi = evaluator.evaluate_workspace(workspace_id, {"artifacts": []}).to_payload()
            miasi.update({"pre_code_authoritative": True, "blocking_scope": "pre-code-readiness"})
        except Exception:
            miasi = {
                **_deferred_miasi(root, workspace_id),
                "status": "REVIEW_REQUIRED",
                "gate_status": "BLOCK",
                "reason_codes": ["MIASI_APPLICABILITY_EVALUATION_ERROR"],
                "pre_code_authoritative": True,
                "reevaluation_required": True,
            }
    else:
        miasi = _deferred_miasi(root, workspace_id)
    revalidation={}
    engineering=root/'outputs/workspaces'/safe/'engineering_state.json'
    if engineering.is_file():
        try:revalidation=json.loads(engineering.read_text(encoding='utf-8')).get('revalidation',{})
        except (ValueError,OSError):revalidation={'status':'REQUIRED','reason':'ENGINEERING_STATE_UNREADABLE'}
    stale=revalidation.get('status') in ('REQUIRED','IN_PROGRESS')
    all_frozen = frozen == len(ordered)
    pending_scope=catalog['schema_id']=='devpilot.gsdlc05e.pre_code_wizard_catalog.v2'
    ready = bool(not pending_scope and not stale and all_frozen and str(miasi.get("gate_status") or "").upper() == "PASS" and str(state.get("status") or "").upper() == "PRE_CODE_READY")
    return {
        "available": True,
        "catalog_selection": state.get("catalog_selection"),
        "catalog_version": catalog["version"],
        "full_mip_pre_code_accepted": False,
        "profile_id": str(state.get("profile_id") or "guided-pre-code-manual-v1"),
        "workspace_id": workspace_id,
        "state_status": str(state.get("status") or "NOT_STARTED"),
        "state_path": state_path.relative_to(root).as_posix(),
        "mandatory_stages_total": len(ordered),
        "mandatory_stages_frozen": frozen,
        "percent": round(100.0 * frozen / len(ordered), 2),
        "all_stages_frozen": all_frozen,
        "current_stage_id": current,
        "statuses": statuses,
        "miasi": miasi,
        "strict_readiness_status": "PASS" if ready else "BLOCK",
        "pre_code_ready": ready,
        "source_revalidation": revalidation,
        "next_boundary": "planning-roadmap" if ready else ("miasi-applicability" if all_frozen else "pre-code-stage"),
        "server_authoritative": True,
        "read_only": True,
        "source_mutations_performed": False,
    }
