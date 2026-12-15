from __future__ import annotations

from typing import Any

from fastapi import Body, APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from devpilot_core.application import ApplicationService
from devpilot_core.application.persistent_settings import SettingsDenied, SettingsConflict

from ..dependencies import get_application_service
from ..models import dispatch_application_request
from ..response_mapping import command_result_to_api_response

router = APIRouter(tags=["settings"])


def _json(payload: dict[str, Any], status_code: int) -> JSONResponse:
    return JSONResponse(content=payload, status_code=status_code)


class ProviderPlanBody(BaseModel):
    provider_id: str = Field(default="mock")
    changes: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(default="ui-local")
    reason: str = Field(default="Settings UI plan-only provider change")


class ExternalCatalogueBody(BaseModel):
    bundle: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None
    workspace_id: str | None = None
    reuse_authority: dict[str, Any] | None = None
    scope_authority_ref: str | None = None
    issue_scope: dict[str, Any] | None = None
    expected_revision: int = Field(ge=0)
    confirmed: bool = False
    expected_plan_sha256: str | None = None


def _authoring_catalogue_context(service,principal,session,*,include_plan=False):
    from devpilot_core.application import authoring_workspace_e as e
    result=service.pre_code_wizard.status(effective_roles=list(service.rbac.canonical_roles(principal)),workspace_scopes=list(principal.workspace_scopes))
    if not result.ok:return None,None
    projection=result.data['pre_code'];workspace=projection.get('workspace_id')
    if projection.get('catalog_kind')!='SUCCESSOR':return None,None
    if not include_plan:return workspace,None
    try:
        with e.operation_scope(service,principal,session):
            return workspace,e.project(service,principal,session).get('authority_plan')
    except (ValueError,KeyError,TypeError,OSError,RuntimeError):return workspace,None


@router.get('/api/v1/settings/model-gateway/external-catalogue')
def external_catalogue_status(request: Request,service: ApplicationService=Depends(get_application_service)) -> JSONResponse:
    try:
        principal,session=_settings_principal(request)
        if 'owner' not in service.rbac.canonical_roles(principal):raise SettingsDenied('OWNER_REQUIRED')
        from devpilot_core.modeling.external_catalogue import load,technical_routes
        from devpilot_core.application.authoring_workspace_e import configuration_options
        data=load(service.root);workspace,plan=_authoring_catalogue_context(service,principal,session,include_plan=True)
        from devpilot_core.policy.authoring_budget import digest
        return _settings_reply('settings.model_gateway.external_catalogue',{'revision':data['revision'],'bundle':data['bundle'],'configuration_options':configuration_options(service.root),'technical_routes':technical_routes(service.root,data['bundle']),'workspace_id':workspace,'authority_plan':plan,'authority_plan_sha256':digest(plan) if plan else None,'model_calls':0,'permissions_granted':False})
    except SettingsDenied:
        return _settings_reply('settings.model_gateway.external_catalogue',{'reason':'OWNER_REQUIRED'},403)
    except (ValueError,KeyError,TypeError,OSError,RuntimeError) as error:
        from devpilot_core.application.authoring_runtime_e import safe_error
        return _settings_reply('settings.model_gateway.external_catalogue',{'reason':safe_error(error)},409)


@router.post('/api/v1/settings/model-gateway/external-catalogue')
def external_catalogue_register(request: Request,body: ExternalCatalogueBody,service: ApplicationService=Depends(get_application_service)) -> JSONResponse:
    try:
        principal,session=_settings_principal(request)
        if 'owner' not in service.rbac.canonical_roles(principal):raise SettingsDenied('OWNER_REQUIRED')
        from devpilot_core.modeling.external_catalogue import register
        workspace,plan=(None,None)
        if body.preferences is not None or body.scope_authority_ref is not None or body.issue_scope is not None:
            workspace,plan=_authoring_catalogue_context(service,principal,session,include_plan=body.scope_authority_ref is not None or body.issue_scope is not None)
        data=register(service.root,body.model_dump(),principal.actor_id,workspace_id=workspace,authority_plan=plan)
        return _settings_reply('settings.model_gateway.external_catalogue.register',data)
    except SettingsDenied:
        return _settings_reply('settings.model_gateway.external_catalogue.register',{'reason':'OWNER_REQUIRED'},403)
    except (ValueError,KeyError,TypeError,OSError,RuntimeError) as error:
        from devpilot_core.application.authoring_runtime_e import safe_error
        return _settings_reply('settings.model_gateway.external_catalogue.register',{'reason':safe_error(error)},409)


@router.get("/api/v1/settings/workspace")
def settings_workspace(service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.workspace", payload={}))


@router.get("/api/v1/settings/providers")
def settings_providers(prefer_example: bool = Query(default=False), service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.providers", payload={"prefer_example": prefer_example}))


@router.post("/api/v1/settings/local-model-readiness/probe")
def settings_local_model_probe(request: Request, body: dict[str,Any] | None = Body(default=None), service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    try:
        principal,_=_settings_principal(request)
    except SettingsDenied:
        return _settings_reply("settings.local_model_readiness.probe", {"reason": "HUMAN_SESSION_REQUIRED"}, 401)
    if body:
        try:
            if body.get('operation')!='configure_discovery' or 'owner' not in service.rbac.canonical_roles(principal):raise ValueError('LOCAL_DISCOVERY_OWNER_REQUIRED')
            from devpilot_core.modeling.providers import configure_local_discovery
            return _settings_reply('settings.local_model_readiness.probe',configure_local_discovery(service.root,body,principal.actor_id))
        except (ValueError,OSError,KeyError,TypeError):return _settings_reply('settings.local_model_readiness.probe',{'reason':'LOCAL_DISCOVERY_CONFIG_DENIED_OR_STALE'},409)
    # Server RBAC middleware restricts this POST to a human Owner; CSRF is enforced there.
    return _settings_reply("settings.local_model_readiness.probe", service.settings_local_readiness(probe=True))


class OllamaCandidateBody(BaseModel):
    case_id: str = Field(default="vision", max_length=32)
    model: str = Field(default="", max_length=100)
    request_id: str = Field(default="", max_length=32)
    execute: bool = False


@router.post("/api/v1/settings/ollama/product-definition/candidate")
def ollama_product_definition_candidate(request: Request, body: OllamaCandidateBody,
                                       service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    try:
        _settings_principal(request)
    except SettingsDenied:
        return _settings_reply("settings.ollama.product_definition.candidate", {"reason": "HUMAN_SESSION_REQUIRED"}, 401)
    from devpilot_core.generation.ollama_product_definition import LocalCandidateBlock
    try:
        result = service.settings_ollama_product_candidate(
            case_id=body.case_id, model=body.model, request_id=body.request_id, execute=body.execute)
        return _settings_reply("settings.ollama.product_definition.candidate", result)
    except LocalCandidateBlock as exc:
        return _settings_reply("settings.ollama.product_definition.candidate", {"reason": exc.code}, 422)


# API compatibility name retained under settings; the UI execution lives in /model-lab.
@router.post("/api/v1/settings/lmstudio/product-definition/candidate")
def lmstudio_product_definition_candidate(request: Request, body: OllamaCandidateBody,
                                         service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    try:
        _settings_principal(request)
    except SettingsDenied:
        return _settings_reply("settings.lmstudio.product_definition.candidate", {"reason": "HUMAN_SESSION_REQUIRED"}, 401)
    from devpilot_core.generation.ollama_product_definition import LocalCandidateBlock
    try:
        result = service.settings_lmstudio_product_candidate(
            case_id=body.case_id, model=body.model, request_id=body.request_id, execute=body.execute)
        return _settings_reply("settings.lmstudio.product_definition.candidate", result)
    except LocalCandidateBlock as exc:
        return _settings_reply("settings.lmstudio.product_definition.candidate", {"reason": exc.code}, 422)


@router.get("/api/v1/settings/policy")
def settings_policy(service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.policy", payload={}))


@router.post("/api/v1/settings/providers/plan")
def settings_provider_plan(body: ProviderPlanBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.providers.plan", payload=body.model_dump()))


# R01-11: authenticated, bounded HTTP adapter to the R01-10 authority.
# Legacy token authentication alone does not grant a human session or Owner writes.
class PersistentSettingsBody(BaseModel):
    scope: str = "platform"
    scope_id: str = "platform"
    key: str = "ui.detail_level"
    value: Any = "guided"
    expected_revision: int = Field(default=0, ge=0)
    approve_write: bool = False
    workspace_id: str | None = None


def _settings_reply(operation: str, data: dict[str, Any], status: int = 200) -> JSONResponse:
    return _json({"contract": "DevPilotApplicationResponse", "operation": operation,
                  "ok": status == 200, "exit_code": 0 if status == 200 else 4,
                  "message": "Settings operation completed." if status == 200 else "Settings operation denied.",
                  "data": data, "findings": []}, status)


def _settings_principal(request: Request):
    principal, session = _session(request)
    if principal is None or session is None:
        raise SettingsDenied("AUTHENTICATED_SESSION_REQUIRED")
    return principal, session


def _settings_read_scope(principal, *, scope: str, scope_id: str, workspace_id: str | None = None) -> None:
    # Read/plan permissions are scoped too: no cross-workspace enumeration.
    if scope == "workspace" and scope_id not in principal.workspace_scopes:
        raise SettingsDenied("WORKSPACE_RBAC_DENY")
    if scope == "project" and (not workspace_id or workspace_id not in principal.workspace_scopes):
        raise SettingsDenied("PROJECT_WORKSPACE_RBAC_DENY")



@router.get("/api/v1/settings/persistent/effective")
def persistent_effective(request: Request, key: str = "ui.detail_level", scope: str = "platform", scope_id: str = "platform", workspace_id: str | None = None,
                         project_id: str | None = None, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    try:
        principal, _ = _settings_principal(request)
        _settings_read_scope(principal,scope=scope,scope_id=scope_id,workspace_id=workspace_id)
        effective = service.settings_effective(key=key, workspace_id=workspace_id, project_id=project_id)
        probe = service.settings_persistent_plan(scope=scope, scope_id=scope_id, key=key, value=effective["effective_value"], expected_revision=0)
        return _settings_reply("settings.persistent.effective", {**effective, "target_revision": probe["current_revision"]})
    except SettingsDenied:
        return _settings_reply("settings.persistent.effective", {"reason": "READ_DENIED"}, 403)


@router.post("/api/v1/settings/persistent/plan")
def persistent_plan(request: Request, body: PersistentSettingsBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    try:
        principal, _ = _settings_principal(request)
        _settings_read_scope(principal,scope=body.scope,scope_id=body.scope_id,workspace_id=body.workspace_id)
        data = service.settings_persistent_plan(scope=body.scope, scope_id=body.scope_id, key=body.key, value=body.value, expected_revision=body.expected_revision)
        return _settings_reply("settings.persistent.plan", data, 200 if data["permitted"] else 409)
    except SettingsDenied:
        return _settings_reply("settings.persistent.plan", {"reason": "PLAN_DENIED"}, 403)


@router.post("/api/v1/settings/persistent/apply")
def persistent_apply(request: Request, body: PersistentSettingsBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    try:
        principal, session = _settings_principal(request)
        data = service.settings_persistent_apply_authenticated(scope=body.scope, scope_id=body.scope_id,
            key=body.key, value=body.value, expected_revision=body.expected_revision,
            principal=principal, session=session, approve_write=body.approve_write, workspace_id=body.workspace_id)
        return _settings_reply("settings.persistent.apply", data)
    except SettingsConflict:
        return _settings_reply("settings.persistent.apply", {"reason": "REVISION_CONFLICT"}, 409)
    except SettingsDenied:
        return _settings_reply("settings.persistent.apply", {"reason": "AUTH_OR_POLICY_DENY"}, 403)


class ModelGatewayEvalBody(BaseModel):
    mode: str = Field(default="mock")
    workload_id: str = Field(default="gsdlc-06-e-ui-eval")
    required_capabilities: list[str] = Field(default_factory=lambda: ["text_generation"])
    selected_access_route_id: str | None = None
    estimated_input_tokens: int = Field(default=900, ge=0)
    estimated_output_tokens: int = Field(default=200, ge=0)
    max_cost_usd: float | None = Field(default=None, ge=0.0)
    hard_stop_case: bool = False


@router.get("/api/v1/settings/model-gateway")
def settings_model_gateway(
    preview_input_tokens: int = Query(default=1200, ge=0),
    preview_output_tokens: int = Query(default=300, ge=0),
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    return _json(*dispatch_application_request(
        service,
        operation="settings.model_gateway",
        payload={"preview_input_tokens": preview_input_tokens, "preview_output_tokens": preview_output_tokens},
    ))


@router.get("/api/v1/settings/agent-runtime")
def settings_agent_runtime(service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.agent_runtime", payload={}))


@router.get("/api/v1/settings/rag-context")
def settings_rag_context(step_id: str = "requirements", service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.rag_context", payload={"step_id": step_id}))

@router.get("/api/v1/settings/agent-execution")
def settings_agent_execution(service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.agent_execution", payload={}))

@router.get("/api/v1/settings/agent-evals", openapi_extra={"x-devpilot-api-id": "API-GSDLC07E-01"})
def settings_agent_evals(service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="settings.agent_evals", payload={}))


class AgentExecutionSessionBody(BaseModel):
    role_id: str = Field(default="requirements")
    step_id: str = Field(default="requirements")
    mode: str = Field(default="fake-local")


class AgentToolIntentBody(BaseModel):
    agent_role_id: str
    step_id: str
    tool_id: str
    action: str = Field(default="read")
    subject: str = Field(default="local-fixture")
    arguments: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = True
    approval_id: str | None = None
    model_route_decision_ref: str | None = None
    estimated_input_tokens: int = Field(default=0, ge=0)
    estimated_output_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)


class AgentHandoffBody(BaseModel):
    to_role_id: str
    to_step_id: str
    reason: str = Field(default="Explicit bounded handoff")
    human_checkpoint: bool = False


class AgentControlBody(BaseModel):
    reason: str = Field(default="Human operator control")


def _human_session_or_401(request: Request, operation: str):
    principal, session = _session(request)
    if principal is None or session is None:
        return None, None, _json({"operation":operation,"ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Agent execution control requires authenticated human session."}]},401)
    return principal, session, None


@router.post("/api/v1/settings/agent-execution/sessions")
def settings_agent_execution_create(request: Request, body: AgentExecutionSessionBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session, blocked = _human_session_or_401(request, "settings.agent_execution.create")
    if blocked is not None: return blocked
    result = service.settings_agent_execution_create_authenticated(payload=body.model_dump(), principal=principal, session=session)
    return _json(*command_result_to_api_response(result, operation="settings.agent_execution.create"))


@router.post("/api/v1/settings/agent-execution/sessions/{session_id}/tool-intents")
def settings_agent_execution_intent(session_id: str, request: Request, body: AgentToolIntentBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session, blocked = _human_session_or_401(request, "settings.agent_execution.intent")
    if blocked is not None: return blocked
    result = service.settings_agent_execution_intent_authenticated(session_id=session_id, payload=body.model_dump(), principal=principal, session=session)
    return _json(*command_result_to_api_response(result, operation="settings.agent_execution.intent"))


@router.post("/api/v1/settings/agent-execution/sessions/{session_id}/handoff")
def settings_agent_execution_handoff(session_id: str, request: Request, body: AgentHandoffBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session, blocked = _human_session_or_401(request, "settings.agent_execution.handoff")
    if blocked is not None: return blocked
    result = service.settings_agent_execution_handoff_authenticated(session_id=session_id, payload=body.model_dump(), principal=principal, session=session)
    return _json(*command_result_to_api_response(result, operation="settings.agent_execution.handoff"))


@router.post("/api/v1/settings/agent-execution/sessions/{session_id}/cancel")
def settings_agent_execution_cancel(session_id: str, request: Request, body: AgentControlBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session, blocked = _human_session_or_401(request, "settings.agent_execution.cancel")
    if blocked is not None: return blocked
    result = service.settings_agent_execution_cancel_authenticated(session_id=session_id, reason=body.reason, principal=principal, session=session, kill=False)
    return _json(*command_result_to_api_response(result, operation="settings.agent_execution.cancel"))


@router.post("/api/v1/settings/agent-execution/sessions/{session_id}/kill")
def settings_agent_execution_kill(session_id: str, request: Request, body: AgentControlBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session, blocked = _human_session_or_401(request, "settings.agent_execution.kill")
    if blocked is not None: return blocked
    result = service.settings_agent_execution_cancel_authenticated(session_id=session_id, reason=body.reason, principal=principal, session=session, kill=True)
    return _json(*command_result_to_api_response(result, operation="settings.agent_execution.kill"))


@router.post("/api/v1/settings/model-gateway/evaluate")
def settings_model_gateway_evaluate(request: Request, body: ModelGatewayEvalBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session = _session(request)
    if principal is None or session is None:
        return _json({"operation":"settings.model_gateway.evaluate","ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Controlled model evaluation requires authenticated human session."}]},401)
    result = service.settings_model_gateway_evaluate_authenticated(payload=body.model_dump(), principal=principal, session=session)
    return _json(*command_result_to_api_response(result, operation="settings.model_gateway.evaluate"))


class ProviderEnablementBody(BaseModel):
    provider_id: str
    access_route_id: str
    workspace_id: str = Field(default="devpilot-local")
    credential_reference: dict[str, Any] = Field(default_factory=dict)
    gate_report: dict[str, Any] = Field(default_factory=dict)
    notices_acknowledged: list[str] = Field(default_factory=list)
    budget_limit_usd: float = Field(default=0.0, ge=0.0)
    approval_id: str | None = None
    requested_mode: str = Field(default="fake")
    reason: str = Field(default="External provider enablement request")
    connectivity_mode: str = Field(default="fake")
    simulation_case: str = Field(default="success")


class ProviderDisableBody(BaseModel):
    provider_id: str
    reason: str = Field(default="Disable external provider")


def _session(request: Request):
    return getattr(request.state, "authenticated_principal", None), getattr(request.state, "authenticated_session_context", None)


@router.get("/api/v1/settings/providers/enablement")
def settings_provider_enablement_status(request: Request, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session = _session(request)
    if principal is None or session is None:
        return _json({"operation":"settings.providers.enablement.status","ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Provider enablement status requires authenticated human session."}]},401)
    result=service.settings_provider_enablement_status()
    return _json(*command_result_to_api_response(result,operation="settings.providers.enablement.status"))


@router.post("/api/v1/settings/providers/enablement/plan")
def settings_provider_enablement_plan(request: Request, body: ProviderEnablementBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session = _session(request)
    if principal is None or session is None:
        return _json({"operation":"settings.providers.enablement.plan","ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Provider enablement plan requires authenticated human session."}]},401)
    result=service.settings_provider_enablement_plan(payload=body.model_dump())
    return _json(*command_result_to_api_response(result,operation="settings.providers.enablement.plan"))


@router.post("/api/v1/settings/providers/connectivity-test")
def settings_provider_connectivity_test(request: Request, body: ProviderEnablementBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session = _session(request)
    if principal is None or session is None:
        return _json({"operation":"settings.providers.connectivity_test","ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Provider connectivity test requires authenticated human session."}]},401)
    result=service.settings_provider_connectivity_test_authenticated(payload=body.model_dump(),principal=principal,session=session)
    return _json(*command_result_to_api_response(result,operation="settings.providers.connectivity_test"))


@router.post("/api/v1/settings/providers/enablement")
def settings_provider_enablement_apply(request: Request, body: ProviderEnablementBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    principal, session = _session(request)
    if principal is None or session is None:
        return _json({"operation":"settings.providers.enablement.apply","ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Provider enablement apply requires authenticated human session."}]},401)
    result=service.settings_provider_enablement_apply_authenticated(payload=body.model_dump(),principal=principal,session=session)
    return _json(*command_result_to_api_response(result,operation="settings.providers.enablement.apply"))


def _disable_or_revoke(request: Request, body: ProviderDisableBody, service: ApplicationService, *, revoke: bool) -> JSONResponse:
    principal, session = _session(request)
    operation="settings.providers.enablement.revoke" if revoke else "settings.providers.enablement.disable"
    if principal is None or session is None:
        return _json({"operation":operation,"ok":False,"exit_code":4,"message":"Authenticated human session is required.","data":{},"findings":[{"id":"AUTH_HUMAN_SESSION_REQUIRED_BLOCK","severity":"block","message":"Provider disable/revoke requires authenticated human session."}]},401)
    result=service.settings_provider_enablement_disable_authenticated(provider_id=body.provider_id,reason=body.reason,principal=principal,session=session,revoke=revoke)
    return _json(*command_result_to_api_response(result,operation=operation))


@router.post("/api/v1/settings/providers/disable")
def settings_provider_disable(request: Request, body: ProviderDisableBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _disable_or_revoke(request,body,service,revoke=False)


@router.post("/api/v1/settings/providers/revoke")
def settings_provider_revoke(request: Request, body: ProviderDisableBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _disable_or_revoke(request,body,service,revoke=True)


# R02-06 — comparison is a review-only runtime workflow, separate from FROZEN authority.
class PilotBComparisonCandidateBody(BaseModel):
    stage: str = Field(pattern=r"^(vision|scope|requirements)$")
    route: str = Field(pattern=r"^(deterministic|local-model)$")
    model: str = Field(default="", max_length=100)
    execute: bool = False


class PilotBComparisonReviewBody(BaseModel):
    stage: str = Field(pattern=r"^(vision|scope|requirements)$")
    candidate_id: str = Field(min_length=6, max_length=140)
    classification: str = Field(pattern=r"^(EQUIVALENT|REDUCED|MODEL_REQUIRED)$")
    reason: str = Field(min_length=20, max_length=2000)
    expected_input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def _pilot_b_service(request: Request):
    from devpilot_core.generation.pilot_b_comparison import PilotBComparisonService
    return PilotBComparisonService(request.app.state.devpilot_root)


def _pilot_b_authority(request: Request):
    principal = getattr(request.state, "authenticated_principal", None)
    session = getattr(request.state, "authenticated_session_context", None)
    if principal is None or session is None or "owner" not in request.app.state.application_service.rbac.canonical_roles(principal):
        raise SettingsDenied("R02_06_OWNER_HUMAN_SESSION_REQUIRED")
    return principal


@router.get("/api/v1/settings/pilot-b/comparison")
def pilot_b_comparison_status(request: Request, stage: str = Query(default="vision")) -> JSONResponse:
    from devpilot_core.generation.pilot_b_comparison import ComparisonBlock
    try:
        _pilot_b_authority(request)
    except SettingsDenied:
        return _settings_reply("settings.pilot_b.comparison.status", {"reason": "OWNER_SESSION_REQUIRED"}, 403)
    try:
        return _settings_reply("settings.pilot_b.comparison.status", _pilot_b_service(request).status(stage=stage))
    except ComparisonBlock as exc:
        return _settings_reply("settings.pilot_b.comparison.status", {"reason": exc.code}, 409)


@router.post("/api/v1/settings/pilot-b/comparison/candidate")
def pilot_b_comparison_candidate(request: Request, body: PilotBComparisonCandidateBody) -> JSONResponse:
    from devpilot_core.generation.pilot_b_comparison import ComparisonBlock
    try:
        _pilot_b_authority(request)
    except SettingsDenied:
        return _settings_reply("settings.pilot_b.comparison.candidate", {"reason": "OWNER_SESSION_REQUIRED"}, 403)
    try:
        return _settings_reply("settings.pilot_b.comparison.candidate",
            _pilot_b_service(request).generate(stage=body.stage, route=body.route,
                model=body.model, execute=body.execute))
    except ComparisonBlock as exc:
        return _settings_reply("settings.pilot_b.comparison.candidate", {"reason": exc.code}, 409)


@router.post("/api/v1/settings/pilot-b/comparison/review")
def pilot_b_comparison_review(request: Request, body: PilotBComparisonReviewBody) -> JSONResponse:
    from devpilot_core.generation.pilot_b_comparison import ComparisonBlock
    try:
        principal = _pilot_b_authority(request)
    except SettingsDenied:
        return _settings_reply("settings.pilot_b.comparison.review", {"reason": "OWNER_SESSION_REQUIRED"}, 403)
    try:
        return _settings_reply("settings.pilot_b.comparison.review",
            _pilot_b_service(request).select(stage=body.stage, candidate_id=body.candidate_id,
                classification=body.classification, reason=body.reason,
                owner_id=principal.actor_id,
                expected_input_sha256=body.expected_input_sha256))
    except ComparisonBlock as exc:
        return _settings_reply("settings.pilot_b.comparison.review", {"reason": exc.code}, 409)
