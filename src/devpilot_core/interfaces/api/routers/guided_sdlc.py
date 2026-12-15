from __future__ import annotations

from devpilot_core.cli_models import CommandResult

from datetime import datetime, timezone
import os
from typing import Any

from fastapi import Body, APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from devpilot_core.application import ApplicationService

from ..dependencies import get_application_service
from ..models import dispatch_application_request, command_result_to_api_response
from devpilot_core.application.authoring_runtime_d import enabled as authoring_d_enabled
from devpilot_core.application import authoring_runtime_e as e_runtime
from devpilot_core.application import authoring_workspace_e as e_workspace

router = APIRouter(tags=["guided-sdlc"])


class PreCodeDraftBody(BaseModel):
    draft_action: str = Field(default="save",pattern=r"^(save|abandon)$")
    expected_candidate: dict[str,Any] | None = None
    mode: str = Field(pattern=r"^(MANUAL|IMPORT|DEVPL_MOCK|LOCAL_MODEL|IE_D|IE_E)$")
    content: str = Field(default="", max_length=1048576)
    semantic_model: dict[str, Any] | None = None
    model: str = Field(default="", max_length=100)
    regenerate: bool = False
    e_binding: str = Field(default="",pattern=r"^(|[0-9a-f]{64})$")
    e_action: str = Field(default="generate",pattern=r"^(generate|review|configure|reconfigure|transfer|source_history|source_preview|source_activate|revoke_consent|jobs|cancel_job|review_uncertainty|inspect_history|new_cycle|reconcile_job|preview_history_rebind|confirm_history_rebind|resolve_discrepancy|authorize_unblind|plan_source_revalidation|export_result|request_role_authority|confirm_role_authority|reevaluate_same_raw|acknowledge_auth_rejection|acknowledge_secret_rejection)$")
    e_operation: dict[str,Any] | None = None
    e_policy: dict[str, Any] | None = None
    e_expected_sha256: str = Field(default="",pattern=r"^(|[0-9a-f]{64})$")
    d_action: str = Field(default="generate", pattern=r"^(generate|cancel|recover|review_fixture|request_approval|approve_plan|apply_plan|freeze_plan|plan_successor)$")
    d_job_id: str = Field(default="", pattern=r"^(|job_[0-9a-f]{32})$")
    d_expected_revision: int | None = Field(default=None, ge=0)
    d_plan_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    d_approval_id: str | None = Field(default=None, max_length=80)
    d_execution_id: str | None = Field(default=None, max_length=100)
    d_expected_sha256: str = Field(default="", pattern=r"^(|[0-9a-f]{64})$")


class PreCodeApprovalBody(BaseModel):
    reason: str = Field(default="Approve governed pre-code artifact apply.", min_length=3, max_length=1000)


class PreCodeFreezeBody(BaseModel):
    review_id: str = Field(pattern=r"^arev_[0-9a-f]{32}$")
    execution_id: str = Field(pattern=r"^uedit_[0-9a-f]{32}$")


class PreCodeMiasiApplicabilityBody(BaseModel):
    declared_ai_usage: bool
    capabilities: list[str] = Field(default_factory=list, max_length=32)
    risk_level: str = Field(default="low", pattern=r"^(low|medium|medium_high|high|critical)$")
    evidence_refs: list[str] = Field(default_factory=list, max_length=32)


class TechnologyActionBody(BaseModel):
    action: str = Field(pattern=r"^(generate_options|owner_revise_options|select_option|generate_adr|owner_revise_adr|reconcile|export_handoff|adr_not_applicable)$")
    option_id: str = Field(default="", pattern=r"^(|T[1-3])$")
    model: str = Field(default="", max_length=100)
    successor: bool = False
    content: str = Field(default='', max_length=16500)
    artifact_kind: str = Field(default='architecture', pattern=r'^(architecture|technology_options|adr)$')
    expected_sha256: str = Field(default='', pattern=r'^(|[0-9a-f]{64})$')
    generation_epoch: str = Field(default='', max_length=128)


def _pre_code_identity(request: Request, service: ApplicationService):
    principal = getattr(request.state, "authenticated_principal", None)
    session = getattr(request.state, "authenticated_session_context", None)
    if principal is None or session is None:
        return None, _json({"operation":"guided_sdlc.pre_code","ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Pre-code wizard requires server-authenticated human context."}]},401)
    if (authoring_d_enabled() or e_runtime.enabled()) and request.method == "POST" and request.url.path != "/api/v1/guided-sdlc/pre-code/stages/product-vision/draft":
        return None, _json({"ok":False,"message":"I01 staging: only the bound authoring action permitted.","data":{},"findings":[]},403)
    roles = list(service.rbac.canonical_roles(principal))
    role = roles[0] if roles else ""
    if not role:
        return None, _json({"operation":"guided_sdlc.pre_code","ok":False,"exit_code":4,"message":"Authenticated principal has no canonical role.","data":{},"findings":[{"id":"RBAC_ROLE_REQUIRED_BLOCK","severity":"block","message":"Pre-code wizard requires a canonical role."}]},403)
    return {"principal":principal,"session":session,"roles":roles,"role":role,"scopes":list(principal.workspace_scopes)}, None


def _json(payload: dict[str, Any], status_code: int) -> JSONResponse:
    return JSONResponse(content=payload, status_code=status_code)


def _pre_code_content_json(result: tuple[dict[str, Any], int], request: Request | None=None) -> JSONResponse:
    """Keep authorization 403 distinct from semantic/content findings.

    Authentication/RBAC still fail before dispatch in `_pre_code_identity`. A
    semantic BLOCK is actionable content feedback, not an authorization denial.
    """
    payload,status=result
    findings=payload.get("findings") if isinstance(payload,dict) else []
    ids={str(row.get("id") or "") for row in findings or [] if isinstance(row,dict)}
    if status==403 and any(fid.startswith('DRAFT_ABANDON_') or fid in ('DRAFT_MODE_CONFLICT','CANDIDATE_BUSY','CANDIDATE_STALE') for fid in ids):status=409
    if status==403 and any(fid.startswith("GSDLC13C01_SEMANTIC") or fid=="GSDLC05E_EMPTY_DRAFT_BLOCK" for fid in ids):
        status=422
    if request is not None:
        from ..operational_diagnostics import summarize
        summarize(request,payload)
    return _json(payload,status)


def _pre_code_transition_json(result: tuple[dict[str, Any], int], request: Request | None=None) -> JSONResponse:
    """Map governed pre-code state/dependency BLOCKs without false Forbidden.

    Authentication and canonical-role authorization are handled before dispatch
    by `_pre_code_identity` and retain 401/403. Once dispatch begins, ordinary
    lifecycle/optimistic-concurrency/dependency conflicts are state conflicts,
    not permission denials.
    """
    payload,status=result
    if status==403:
        findings=payload.get("findings") if isinstance(payload,dict) else []
        ids={str(row.get("id") or "") for row in findings or [] if isinstance(row,dict)}
        authorization_block=any(fid.startswith("AUTH_") or fid.startswith("RBAC_") or "AUTHOR_ROLE" in fid or "SESSION_ACTOR_BINDING" in fid or "ROLE_BINDING" in fid for fid in ids)
        if not authorization_block:
            status=409
    if request is not None:
        from ..operational_diagnostics import summarize
        summarize(request,payload)
    return _json(payload,status)


@router.get("/api/v1/guided-sdlc/status")
def guided_sdlc_project_status(
    workspace_id: str | None = Query(default=None, max_length=128),
    expected_state_fingerprint: str | None = Query(default=None, min_length=64, max_length=64),
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    """Return sanitized, actor-neutral Project Status and NextAction.

    This endpoint is local/protected and read-only. It delegates all domain
    semantics to ApplicationService -> GuidedSDLCService; no route logic reads
    filesystem/Git or recomputes ProjectStatus.
    """

    observed_at_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return _json(
        *dispatch_application_request(
            service,
            operation="guided_sdlc.project_status",
            payload={
                "workspace_id": workspace_id,
                "expected_state_fingerprint": expected_state_fingerprint,
                "observed_at_utc": observed_at_utc,
            },
        )
    )


@router.get("/api/v1/guided-sdlc/step-actions")
def guided_sdlc_step_actions(
    request: Request,
    workspace_id: str | None = Query(default=None, max_length=128),
    expected_state_fingerprint: str | None = Query(default=None, min_length=64, max_length=64),
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    """Return actor-aware StepActionCards without granting target capabilities."""

    principal = getattr(request.state, "authenticated_principal", None)
    session = getattr(request.state, "authenticated_session_context", None)
    if principal is None or session is None:
        return _json(
            {
                "operation": "guided_sdlc.step_actions",
                "ok": False,
                "exit_code": 4,
                "message": "Authenticated human session is required for Step Action Advisor.",
                "data": {},
                "findings": [{"id": "AUTH_HUMAN_SESSION_REQUIRED_BLOCK", "severity": "block", "message": "Step Action Advisor requires server-authenticated human context."}],
            },
            401,
        )
    effective_roles = list(service.rbac.canonical_roles(principal))
    observed_at_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return _json(
        *dispatch_application_request(
            service,
            operation="guided_sdlc.step_actions",
            payload={
                "workspace_id": workspace_id,
                "expected_state_fingerprint": expected_state_fingerprint,
                "observed_at_utc": observed_at_utc,
                "effective_roles": effective_roles,
                "workspace_scopes": list(principal.workspace_scopes),
            },
        )
    )


@router.get("/api/v1/guided-sdlc/pre-code")
def guided_pre_code_status(request: Request, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    from ..operational_diagnostics import summarize
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    payload,status=dispatch_application_request(service, operation="guided_sdlc.pre_code.status", payload={"effective_roles":identity["roles"],"workspace_scopes":identity["scopes"]})
    if status==200 and payload.get("ok") and payload['data']['pre_code'].get('catalog_kind')=='SUCCESSOR':
        projection=payload['data']['pre_code']
        current=next((s for s in projection['stages'] if s['stage_id']==projection.get('current_stage_id')), {})
        if 'IE_D' in current.get('allowed_modes',[]):
            try:
                with e_workspace.operation_scope(service,identity['principal'],identity['session']):
                    if 'IE_E' in current.get('allowed_modes',[]):
                        projection['authoring_e']=e_workspace.project(service,identity['principal'],identity['session'])
                    projection['authoring_d']=e_workspace.project_d(service,identity['principal'],identity['session'])
            except Exception as exc:
                projection['authoring_e']={'status':'E_PREFLIGHT_BLOCK','allowed_actions':[],'network_enabled':False,'next_action':e_runtime.safe_error(exc),'model_calls':0}
        if projection.get('current_stage_order',100)<=5 and service.pre_code_wizard.catalog.get('local_capability'):
            try:
                with e_workspace.operation_scope(service,identity['principal'],identity['session']):
                    projection['authoring_local']=e_workspace.project_local(service,identity['principal'],identity['session'])
            except Exception as exc:
                projection['authoring_local']={'status':'LOCAL_PREFLIGHT_BLOCK','allowed_actions':[],'source_resolution':{'reason':e_runtime.safe_error(exc)}}
        summarize(request,payload)
        return _json(payload,status)
    if authoring_d_enabled() and status==200 and payload.get("ok"):
        payload["data"]["pre_code"]["authoring_d"]=service.guided_authoring_d_projection_authenticated(principal=identity["principal"],session=identity["session"])
    if status==200 and payload.get("ok") and not authoring_d_enabled() and e_runtime.enabled():
        payload["data"]["pre_code"]["authoring_e"]=e_runtime.project(service,identity["principal"],identity["session"])
    elif status==200 and payload.get("ok") and not authoring_d_enabled() and os.environ.get("DEVPILOT_IE_INT04_I01_E_PREVIEW")=="1":
        from devpilot_core.application.authoring_engine_e import readiness_projection
        payload["data"]["pre_code"]["authoring_e"]=readiness_projection()
    elif status==200 and payload.get("ok") and not authoring_d_enabled() and payload["data"]["pre_code"].get("current_stage_id")=="product-vision":
        d=e_workspace.project(service,identity["principal"],identity["session"])
        if d["status"] != "E_PREFLIGHT_BLOCK" or d.get("workspace_id"):
            payload["data"]["pre_code"]["authoring_e"]=d
    summarize(request,payload)
    return _json(payload,status)


def _workspace_side_action(service,principal,session,body):
    if body.e_action in ('acknowledge_auth_rejection','acknowledge_secret_rejection'):
        data=e_workspace.acknowledge_auth_rejection(service,principal,session,body.e_operation or {},expected_error='E_RESPONSE_SECRET_BLOCK' if body.e_action=='acknowledge_secret_rejection' else 'E_HTTP_STATUS_401')
    elif body.e_action=='reevaluate_same_raw':
        data=e_workspace.same_raw_evaluation_operation(service,principal,session,body.e_operation or {})
    elif body.e_action in ('request_role_authority','confirm_role_authority'):
        data=e_workspace.role_authority_operation(service,principal,session,body.e_operation or {},confirm=body.e_action=='confirm_role_authority')
    elif body.e_action=='export_result':
        data=e_workspace.export_result(service,principal,session)
    elif body.e_action=='plan_source_revalidation':
        data=e_workspace.plan_source_revalidation(service,principal,session,body.e_operation or {})
    elif body.e_action in ('resolve_discrepancy','authorize_unblind'):
        data=e_workspace.discrepancy_operation(service,principal,session,body.e_operation or {},unblind=body.e_action=='authorize_unblind')
    elif body.e_action in ('preview_history_rebind','confirm_history_rebind'):
        data=e_workspace.historical_rebind_operation(service,principal,session,body.e_operation or {},confirm=body.e_action=='confirm_history_rebind')
    elif body.e_action=='new_cycle':
        data=e_workspace.new_cycle(service,principal,session,body.e_operation or {})
    elif body.e_action=='inspect_history':
        from devpilot_core.application.historical_authoring_import import inspect_bundle
        root,ws,_,_,_,_=e_workspace.scope(service,principal,session)
        op=body.e_operation or {}
        data=inspect_bundle(op.get('archive_base64'),root=root,workspace_id=ws,expected_workspace=op.get('workspace_id'))
    elif body.e_action.startswith('source_'):
        data=e_workspace.source_version(service,principal,session,body.e_action,body.e_operation or {})
    elif body.e_action=='revoke_consent':
        data=e_workspace.revoke_consent(service,principal,session,expected_binding=body.e_binding,reason=(body.e_operation or {}).get('reason'))
    else:
        data=e_workspace.job_operation(service,principal,session,body.e_action,body.e_operation or {})
    return data


@router.post("/api/v1/guided-sdlc/pre-code/stages/{stage_id}/draft")
def guided_pre_code_draft(request: Request, stage_id: str, body: PreCodeDraftBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    from ..operational_diagnostics import summarize
    request.state.operational_action = body.mode + ':' + (body.e_action if body.mode in ('IE_E','LOCAL_MODEL') or body.e_action=='configure' else body.d_action if body.mode=='IE_D' else body.draft_action)
    def observed(payload,status_code):
        summarize(request,payload)
        return _json(payload,status_code)

    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    if body.mode=='LOCAL_MODEL':
        wizard=service.pre_code_wizard
        context=wizard._context()
        if isinstance(context,CommandResult):return observed(*command_result_to_api_response(context,operation='guided_sdlc.pre_code.draft'))
        stage=next((x for x in wizard.catalog['stages'] if x['stage_id']==stage_id),None)
        if stage and stage.get('tranche')=='I02' and wizard.catalog.get('local_capability'):
            try:
                if e_runtime.enabled() or authoring_d_enabled() or body.semantic_model is not None or body.regenerate or body.draft_action!='save' or body.e_binding or body.e_expected_sha256 or body.e_operation is not None or body.d_action!='generate' or body.d_job_id or body.d_expected_revision is not None or body.d_plan_hash or body.d_approval_id or body.d_execution_id or body.d_expected_sha256:
                    raise ValueError('LOCAL_ACTION_PAYLOAD_DENIED')
                with e_workspace.operation_scope(service,principal,identity['session'],stage_id):
                    if body.e_action=='configure':
                        if body.content or body.model or body.e_policy is None:raise ValueError('LOCAL_CONFIGURATION_PAYLOAD_DENIED')
                        data=e_workspace.configure_local(service,principal,identity['session'],body.e_policy)
                        return observed({'ok':True,'data':{'authoring_local':data},'findings':[]},200)
                    if body.e_action!='generate' or body.e_policy is not None:raise ValueError('LOCAL_ACTION_PAYLOAD_DENIED')
                    result=wizard.save_draft(stage_id=stage_id,content=body.content,mode='LOCAL_MODEL',model=body.model,
                        actor=principal.actor_id,actor_role=identity['role'],session_principal=principal.actor_id,effective_roles=identity['roles'],workspace_scopes=identity['scopes'],
                        local_context_reader=lambda:e_workspace.local_context(service,principal,identity['session']))
                    return _pre_code_content_json(command_result_to_api_response(result,operation='guided_sdlc.pre_code.draft'))
            except Exception as exc:return observed({'ok':False,'message':e_runtime.safe_error(exc),'data':{},'findings':[]},409)
    if body.mode in ('IE_E','IE_D'):
        context=service.pre_code_wizard._context()
        if isinstance(context,CommandResult):return observed(*command_result_to_api_response(context,operation='guided_sdlc.pre_code.draft'))
        state=service.pre_code_wizard._load_state(context[0])
        if service.pre_code_wizard.catalog['schema_id']=='devpilot.gsdlc05e.pre_code_wizard_catalog.v2':
            try:
                if e_runtime.enabled() or authoring_d_enabled():raise ValueError('ARTIFACT_STAGING_CONFLICT')
                if body.content or body.model or body.semantic_model is not None or body.regenerate or body.draft_action!='save' or body.d_plan_hash or body.d_approval_id or body.d_execution_id or body.d_expected_sha256:raise ValueError('ARTIFACT_ACTION_PAYLOAD_DENIED')
                stage=next((s for s in service.pre_code_wizard.catalog['stages'] if s['stage_id']==stage_id),None)
                if not stage or body.mode not in stage['allowed_modes']:raise ValueError('ARTIFACT_MODE_NOT_ENABLED')
                readonly=body.mode=='IE_E' and body.e_action in ('jobs','export_result','source_history')
                with e_workspace.operation_scope(service,principal,identity['session'],stage_id,require_current=not readonly):
                    if body.mode=='IE_D':
                        if body.e_action=='configure':
                            if body.e_binding or body.d_job_id or body.d_expected_revision is not None:raise ValueError('D_CONFIGURATION_PAYLOAD_DENIED')
                            result=e_workspace.configure_d(service,principal,identity['session'],body.e_policy or {})
                        elif body.e_action=='transfer':
                            if body.e_policy is not None or not body.e_binding or not body.e_expected_sha256:raise ValueError('D_TRANSFER_PAYLOAD_DENIED')
                            result=e_workspace.transfer_d(service,principal,identity['session'],expected_binding=body.e_binding,expected_sha256=body.e_expected_sha256)
                        else:
                            if body.e_action!='generate' or body.e_policy is not None or body.e_binding or body.e_expected_sha256:raise ValueError('D_ACTION_PAYLOAD_DENIED')
                            result=e_workspace.command_d(service,principal,identity['session'],action=body.d_action,job_id=body.d_job_id,revision=body.d_expected_revision)
                        return observed({'ok':True,'data':{'authoring_d':result},'findings':[]},200)
                    if body.d_action!='generate' or body.d_job_id or body.d_expected_revision is not None:raise ValueError('E_ACTION_PAYLOAD_DENIED')
                    if body.e_action in ('configure','reconfigure'):
                        if (body.e_action=='configure')==bool(body.e_binding) or body.e_expected_sha256 or body.e_policy is None:raise ValueError('E_CONFIGURATION_PAYLOAD_DENIED')
                        result=e_workspace.configure(service,principal,identity['session'],body.e_policy,expected_binding=body.e_binding or None)
                    elif body.e_action in ('generate','review','transfer'):
                        if not body.e_binding or body.e_policy is not None or (body.e_action in ('review','transfer'))!=bool(body.e_expected_sha256):raise ValueError('E_ACTION_PAYLOAD_DENIED')
                        if body.e_action=='generate':result=e_workspace.command(service,principal,identity['session'],expected_binding=body.e_binding,phase_confirmation=body.e_operation)
                        elif body.e_action=='review':result=e_workspace.review(service,principal,identity['session'],expected_binding=body.e_binding,expected_sha256=body.e_expected_sha256,expected_result_sha256=(body.e_operation or {}).get('expected_result_sha256'))
                        else:result=e_workspace.transfer(service,principal,identity['session'],expected_binding=body.e_binding,expected_sha256=body.e_expected_sha256)
                    else:
                        if body.e_policy is not None or body.e_expected_sha256:raise ValueError('E_LATERAL_PAYLOAD_DENIED')
                        result=_workspace_side_action(service,principal,identity['session'],body)
                    return observed({'ok':True,'data':{'authoring_e':result} if body.e_action in ('generate','configure','reconfigure','review','transfer') else {'operation_result':result},'findings':[]},200)
            except Exception as exc:return observed({'ok':False,'message':e_runtime.safe_error(exc),'data':{},'findings':[]},409)
    if body.draft_action=='abandon':
        if body.content or body.e_policy or body.semantic_model or body.expected_candidate is None:
            return observed({'ok':False,'message':'Abandono requiere confirmación exacta sin contenido nuevo.','data':{},'findings':[]},409)
        result=service.pre_code_wizard.abandon_draft(stage_id=stage_id,expected=body.expected_candidate,actor=principal.actor_id,actor_role=identity['role'],session_principal=principal.actor_id,effective_roles=identity['roles'],workspace_scopes=identity['scopes'])
        return _pre_code_content_json(command_result_to_api_response(result,operation='guided_sdlc.pre_code.draft'))
    if body.mode=='IE_E' and body.e_action in ('source_history','source_preview','source_activate','revoke_consent','jobs','cancel_job','review_uncertainty','inspect_history','new_cycle','reconcile_job','preview_history_rebind','confirm_history_rebind','resolve_discrepancy','authorize_unblind','plan_source_revalidation','export_result','request_role_authority','confirm_role_authority','reevaluate_same_raw'):
        if e_runtime.enabled() or authoring_d_enabled() or stage_id!='product-vision' or body.content or body.e_policy is not None:
            return observed({'ok':False,'message':'E workspace action denied','data':{},'findings':[]},403)
        try:
            data=_workspace_side_action(service,principal,identity['session'],body)
            return observed({'ok':True,'data':{'operation_result':data},'findings':[]},200)
        except Exception as exc:
            return observed({'ok':False,'message':e_runtime.safe_error(exc),'data':{},'findings':[]},409)
    if body.mode=="IE_E" and not e_runtime.enabled() and not authoring_d_enabled():
        if stage_id!="product-vision" or body.content or body.semantic_model is not None or body.model or body.regenerate or body.d_action!="generate" or body.d_job_id or body.d_expected_revision is not None or body.d_plan_hash or body.d_approval_id or body.d_execution_id or body.d_expected_sha256 or (body.e_action in ("configure","reconfigure"))!=(body.e_policy is not None) or (body.e_action in ("review","transfer"))!=bool(body.e_expected_sha256) or (body.e_action=="configure")==bool(body.e_binding):
            return observed({"ok":False,"message":"E workspace action denied.","data":{},"findings":[]},403)
        try:
            if body.e_action=="configure":
                d=e_workspace.configure(service,principal,identity["session"],body.e_policy)
            elif body.e_action=="reconfigure":
                d=e_workspace.configure(service,principal,identity["session"],body.e_policy,expected_binding=body.e_binding)
            elif body.e_action=="review":
                d=e_workspace.review(service,principal,identity["session"],expected_binding=body.e_binding,expected_sha256=body.e_expected_sha256,expected_result_sha256=(body.e_operation or {}).get('expected_result_sha256'))
            elif body.e_action=="transfer":
                d=e_workspace.transfer(service,principal,identity["session"],expected_binding=body.e_binding,expected_sha256=body.e_expected_sha256)
            else:d=e_workspace.command(service,principal,identity["session"],expected_binding=body.e_binding)
            return observed({"ok":True,"message":"E workspace state recorded.","data":{"authoring_e":d},"findings":[]},200)
        except Exception as exc:
            return observed({"ok":False,"message":e_runtime.safe_error(exc),"data":{},"findings":[]},409)
    if e_runtime.enabled() or body.mode=="IE_E":
        if not e_runtime.enabled() or authoring_d_enabled() or body.mode!="IE_E" or stage_id!="product-vision" or body.content or body.semantic_model is not None or body.model or body.regenerate or not body.e_binding or body.e_policy is not None or body.e_action in ("configure","reconfigure","transfer") or body.d_action!="generate" or body.d_job_id or body.d_expected_revision is not None or body.d_plan_hash or body.d_approval_id or body.d_execution_id or body.d_expected_sha256 or (body.e_action=="review")!=bool(body.e_expected_sha256):
            return observed({"ok":False,"message":"E staging action denied; no legacy fallback.","data":{},"findings":[]},403)
        try:
            d=e_runtime.review(service,principal,identity["session"],expected_binding=body.e_binding,expected_sha256=body.e_expected_sha256) if body.e_action=="review" else e_runtime.command(service,principal,identity["session"],expected_binding=body.e_binding)
            return observed({"operation":"guided_sdlc.pre_code.draft","ok":True,"message":"E cycle recorded. Review quality and actual usage; no source approval.","data":{"authoring_e":d},"findings":[]},200)
        except Exception as exc:
            return observed({"ok":False,"message":e_runtime.safe_error(exc),"data":{},"findings":[]},409)
    if authoring_d_enabled() or body.mode=="IE_D":
        if not authoring_d_enabled() or body.mode!="IE_D" or stage_id!="product-vision" or body.content or body.semantic_model is not None or body.model or body.regenerate:
            return observed({"ok":False,"message":"I01 D action denied; no legacy fallback.","data":{},"findings":[]},403)
        if body.d_action in ('review_fixture','request_approval','approve_plan','apply_plan','freeze_plan','plan_successor'):
            from devpilot_core.application.authoring_lifecycle_d import command,enabled
            if not enabled():return observed({"ok":False,"message":"I02 staging act required.","data":{},"findings":[]},403)
            result=command(service,principal,identity["session"],action=body.d_action,job_id=body.d_job_id,revision=body.d_expected_revision,expected_sha256=body.d_expected_sha256,plan_hash=body.d_plan_hash,approval_id=body.d_approval_id,execution_id=body.d_execution_id)
            return observed(*command_result_to_api_response(result,operation="guided_sdlc.pre_code.draft"))
        if body.d_expected_sha256:return observed({"ok":False,"message":"Unexpected I02 binding.","data":{},"findings":[]},403)
        result=service.guided_authoring_d_command_authenticated(principal=principal,session=identity["session"],action=body.d_action,stage_id=stage_id,job_id=body.d_job_id,expected_revision=body.d_expected_revision)
        return observed(*command_result_to_api_response(result,operation="guided_sdlc.pre_code.draft"))
    return _pre_code_content_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.draft", payload={"stage_id":stage_id,"mode":body.mode,"content":body.content,"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"],"workspace_scopes":identity["scopes"],"semantic_model":body.semantic_model,"model":body.model,"regenerate":body.regenerate}))


@router.post("/api/v1/guided-sdlc/pre-code/technology-action")
def guided_pre_code_technology_action(request: Request, body: TechnologyActionBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity,error=_pre_code_identity(request,service)
    if error:return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service,
        operation="guided_sdlc.pre_code.technology_action",
        payload={"action":body.action,"option_id":body.option_id,"model":body.model,
                 "successor":body.successor,"content":body.content,"actor":principal.actor_id,
                 "artifact_kind":body.artifact_kind,"expected_sha256":body.expected_sha256,"generation_epoch":body.generation_epoch,
                 "actor_role":identity["role"],"session_principal":principal.actor_id,
                 "effective_roles":identity["roles"],"workspace_scopes":identity["scopes"]}))


@router.post("/api/v1/guided-sdlc/pre-code/stages/{stage_id}/review")
def guided_pre_code_review(request: Request, stage_id: str, body: dict[str,Any] | None = Body(default=None), service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    result=service.pre_code_wizard.start_review(stage_id=stage_id,actor=principal.actor_id,actor_role=identity['role'],session_principal=principal.actor_id,effective_roles=identity['roles'],_expected_candidate=(body or {}).get('expected_candidate'))
    return _pre_code_content_json(command_result_to_api_response(result,operation='guided_sdlc.pre_code.review'), request=request)


@router.post("/api/v1/guided-sdlc/pre-code/stages/{stage_id}/approval-request")
def guided_pre_code_approval_request(request: Request, stage_id: str, body: PreCodeApprovalBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.approval_request", payload={"stage_id":stage_id,"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"],"reason":body.reason}), request=request)


@router.post("/api/v1/guided-sdlc/pre-code/stages/{stage_id}/apply")
def guided_pre_code_apply(request: Request, stage_id: str, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.apply", payload={"stage_id":stage_id,"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"]}), request=request)


@router.post("/api/v1/guided-sdlc/pre-code/stages/{stage_id}/freeze")
def guided_pre_code_freeze(request: Request, stage_id: str, body: PreCodeFreezeBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.freeze", payload={"stage_id":stage_id,"review_id":body.review_id,"execution_id":body.execution_id,"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"],"workspace_scopes":identity["scopes"]}), request=request)



@router.post("/api/v1/guided-sdlc/pre-code/architecture-adrs/prepare")
def guided_pre_code_architecture_adrs_prepare(request: Request, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.architecture_adrs.prepare", payload={"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"]}))


@router.post("/api/v1/guided-sdlc/pre-code/architecture-adrs/approval-request")
def guided_pre_code_architecture_adrs_approval(request: Request, body: PreCodeApprovalBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.architecture_adrs.approval_request", payload={"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"],"reason":body.reason}))


@router.post("/api/v1/guided-sdlc/pre-code/architecture-adrs/apply")
def guided_pre_code_architecture_adrs_apply(request: Request, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.architecture_adrs.apply", payload={"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"]}))


@router.post("/api/v1/guided-sdlc/pre-code/miasi/applicability")
def guided_pre_code_miasi_applicability(request: Request, body: PreCodeMiasiApplicabilityBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    principal=identity["principal"]
    return _pre_code_transition_json(dispatch_application_request(service, operation="guided_sdlc.pre_code.miasi_applicability", payload={"actor":principal.actor_id,"actor_role":identity["role"],"session_principal":principal.actor_id,"effective_roles":identity["roles"],"workspace_scopes":identity["scopes"],"declared_ai_usage":body.declared_ai_usage,"capabilities":body.capabilities,"risk_level":body.risk_level,"evidence_refs":body.evidence_refs}))


@router.get("/api/v1/guided-sdlc/pre-code/readiness")
def guided_pre_code_readiness(request: Request, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    identity, error = _pre_code_identity(request, service)
    if error: return error
    assert identity is not None
    return _json(*dispatch_application_request(service, operation="guided_sdlc.pre_code.readiness", payload={"effective_roles":identity["roles"],"workspace_scopes":identity["scopes"]}))
