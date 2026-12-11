from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from devpilot_core.application import ApplicationService
from devpilot_core.workspace.environment_discovery import DEFAULT_TIMEOUT_SECONDS

from ..dependencies import get_application_service
from ..models import dispatch_application_request
from ..response_mapping import command_result_to_api_response

router = APIRouter(tags=["project-entry"])


class WorkspaceActivationBody(BaseModel):
    workspace_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$')
    expected_epoch: int = Field(ge=0)


def _registered_workspaces(request: Request, service: ApplicationService):
    import json
    from devpilot_core.workspace.runtime_project_context import RUNTIME_REGISTRY_REL
    principal=getattr(request.state,'authenticated_principal',None)
    if principal is None:raise HTTPException(401,'Authenticated human session required')
    path=service.root/RUNTIME_REGISTRY_REL
    payload=json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {'epoch':0,'workspaces':[]}
    return principal,payload


@router.get('/api/v1/project-entry/workspaces')
def registered_workspaces(request:Request,service:ApplicationService=Depends(get_application_service)):
    principal,payload=_registered_workspaces(request,service)
    rows=[{'workspace_id':r['workspace_id'],'name':r.get('name',r['workspace_id'])}
          for r in payload['workspaces'] if r.get('workspace_id') in principal.workspace_scopes]
    return {'ok':True,'data':{'epoch':payload.get('epoch',0),'active_workspace_id':payload.get('active_workspace_id'),
        'workspaces':rows,'mode':'single-active-serialized','reauthentication_after_activation':True}}


@router.post('/api/v1/project-entry/workspaces/activate')
def activate_workspace(request:Request,body:WorkspaceActivationBody,service:ApplicationService=Depends(get_application_service)):
    import os
    from devpilot_core.workspace.runtime_project_context import activate_project_runtime_context
    from devpilot_core.guided_sdlc.registry_binding import WorkspaceRegistryBindingResolver
    from devpilot_core.policy import configured_external_workspace_roots
    from devpilot_core.application import authoring_runtime_e as runtime
    principal,payload=_registered_workspaces(request,service)
    if 'owner' not in service.rbac.canonical_roles(principal) or body.workspace_id not in principal.workspace_scopes:
        raise HTTPException(403,'WORKSPACE_AUTHORITY_DENIED')
    if body.expected_epoch!=payload.get('epoch',0):raise HTTPException(409,'WORKSPACE_EPOCH_STALE')
    if os.environ.get('DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','').strip():raise HTTPException(409,'WORKSPACE_OPERATOR_REGISTRY_LOCKED')
    resolver=WorkspaceRegistryBindingResolver(service.root,registry_path='outputs/runtime/active_workspace_registry.json')
    try:binding=resolver.resolve(body.workspace_id)
    except RuntimeError:raise HTTPException(403,'WORKSPACE_REGISTRATION_DENIED') from None
    if not runtime._LOCK.acquire(blocking=False):raise HTTPException(409,'E_CYCLE_RUNNING: termina o concilia el trabajo desde Pre-code')
    try:
        result=activate_project_runtime_context(service.root,binding.root,allowed_roots=configured_external_workspace_roots())
    finally:runtime._LOCK.release()
    from .auth import _set_session_cookies
    from devpilot_core.identity.auth_models import SESSION_COOKIE_NAME,CSRF_HEADER_NAME
    if result['status']=='NOOP':return {'ok':True,'data':{**result,'reauthentication_required':False,'message':'El proyecto ya estaba activo; contexto y sesión conservados.'}}
    # The original identity and scope were authorized before switching. Rotate
    # that same session with the existing auth service; never expand its scope.
    try:
        issue=request.app.state.auth_service.rotate(token=request.cookies.get(SESSION_COOKIE_NAME,''),csrf_token=request.headers.get(CSRF_HEADER_NAME,''))
        if issue.context.principal.actor_id!=principal.actor_id or body.workspace_id not in issue.context.principal.workspace_scopes:raise ValueError('authority changed')
        response=JSONResponse({'ok':True,'data':{**result,'reauthentication_required':False,'session_rotated':True,'message':'Proyecto activo y sesión renovada; no se reinició la API.'}})
        _set_session_cookies(response,request,issue.token,issue.csrf_token)
        return response
    except (ValueError,RuntimeError):
        return JSONResponse({'ok':True,'data':{**result,'reauthentication_required':True,'login_url':'/login?reason=required&return=%2Fpre-code','message':'El contexto cambió; vuelve a autenticar tu identidad.'}})


class ProjectEntryPlanningBody(BaseModel):
    intake: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, ge=0.1, le=15.0)


class ProjectEntryRevalidateBody(ProjectEntryPlanningBody):
    expected_plan_hash: str = Field(min_length=64, max_length=64)
    expected_preimage_hash: str = Field(min_length=64, max_length=64)


class ProjectEntryExecutionApprovalBody(ProjectEntryRevalidateBody):
    reason: str = Field(default="Execute reviewed GSDLC-03-D bootstrap plan.")
    ttl_minutes: int = Field(default=30, ge=1, le=60)


class ProjectEntryExecuteBody(ProjectEntryRevalidateBody):
    approval_id: str = Field(min_length=1, max_length=128)
    dependency_mode: str = Field(default="defer-network")
    fault_stage: str | None = Field(default=None)


def _json(payload: dict[str, Any], status: int) -> JSONResponse:
    return JSONResponse(payload, status_code=status)


@router.post("/api/v1/project-entry/environment-discovery")
def project_entry_environment_discovery(
    body: ProjectEntryPlanningBody,
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    return _json(
        *dispatch_application_request(
            service,
            operation="project_entry.environment_discovery",
            payload={"intake": body.intake, "timeout_seconds": body.timeout_seconds},
        )
    )


@router.post("/api/v1/project-entry/bootstrap-plan")
def project_entry_bootstrap_plan(
    body: ProjectEntryPlanningBody,
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    return _json(
        *dispatch_application_request(
            service,
            operation="project_entry.bootstrap_plan",
            payload={"intake": body.intake, "timeout_seconds": body.timeout_seconds},
        )
    )


@router.post("/api/v1/project-entry/dry-run")
def project_entry_dry_run(body: ProjectEntryPlanningBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="project_entry.dry_run", payload={"intake": body.intake, "timeout_seconds": body.timeout_seconds}))


@router.post("/api/v1/project-entry/revalidate")
def project_entry_revalidate(body: ProjectEntryRevalidateBody, service: ApplicationService = Depends(get_application_service)) -> JSONResponse:
    return _json(*dispatch_application_request(service, operation="project_entry.revalidate", payload={"intake": body.intake, "expected_plan_hash": body.expected_plan_hash, "expected_preimage_hash": body.expected_preimage_hash, "timeout_seconds": body.timeout_seconds}))


def _human_session(request: Request) -> tuple[Any | None, Any | None]:
    return (
        getattr(request.state, "authenticated_principal", None),
        getattr(request.state, "authenticated_session_context", None),
    )


@router.post("/api/v1/project-entry/execution-approval-request")
def project_entry_execution_approval_request(
    request: Request,
    body: ProjectEntryExecutionApprovalBody,
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    principal, session = _human_session(request)
    if principal is None or session is None:
        return _json(
            {
                "operation": "project_entry.execution_approval_request",
                "ok": False,
                "exit_code": 4,
                "message": "Authenticated human session is required.",
                "data": {},
                "findings": [
                    {
                        "id": "AUTH_HUMAN_SESSION_REQUIRED_BLOCK",
                        "severity": "block",
                        "message": "Bootstrap approval request requires authenticated human session.",
                    }
                ],
            },
            401,
        )
    result = service.project_entry_request_execution_approval_authenticated(
        intake=body.intake,
        expected_plan_hash=body.expected_plan_hash,
        expected_preimage_hash=body.expected_preimage_hash,
        principal=principal,
        session=session,
        reason=body.reason,
        ttl_minutes=body.ttl_minutes,
        timeout_seconds=body.timeout_seconds,
    )
    return _json(*command_result_to_api_response(result, operation="project_entry.execution_approval_request"))


@router.post("/api/v1/project-entry/execute")
def project_entry_execute(
    request: Request,
    body: ProjectEntryExecuteBody,
    service: ApplicationService = Depends(get_application_service),
) -> JSONResponse:
    principal, session = _human_session(request)
    if principal is None or session is None:
        return _json(
            {
                "operation": "project_entry.execute",
                "ok": False,
                "exit_code": 4,
                "message": "Authenticated human session is required.",
                "data": {},
                "findings": [
                    {
                        "id": "AUTH_HUMAN_SESSION_REQUIRED_BLOCK",
                        "severity": "block",
                        "message": "Bootstrap execution requires authenticated human session.",
                    }
                ],
            },
            401,
        )
    result = service.project_entry_execute_authenticated(
        intake=body.intake,
        expected_plan_hash=body.expected_plan_hash,
        expected_preimage_hash=body.expected_preimage_hash,
        approval_id=body.approval_id,
        principal=principal,
        session=session,
        dependency_mode=body.dependency_mode,
        fault_stage=body.fault_stage,
        timeout_seconds=body.timeout_seconds,
    )
    if result.ok:
        context=service.ui_workspace_context.resolve()
        if context.valid and context.active_workspace_id:
            request.app.state.auth_service.reconcile_active_workspace_scope(context.active_workspace_id)
    return _json(*command_result_to_api_response(result, operation="project_entry.execute"))
