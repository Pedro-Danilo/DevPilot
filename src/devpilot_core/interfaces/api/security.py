from __future__ import annotations

import os
import re
import secrets
from urllib.parse import urlparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from devpilot_core.cli_models import CommandResult, ExitCode, Finding, Severity
from devpilot_core.policy import PolicyEngine, PolicyRequest

from .response_mapping import api_error_response

API_TOKEN_ENV_VAR = "DEVPILOT_API_TOKEN"
API_TOKEN_HEADER = "X-DevPilot-Token"
API_SECURITY_HEADER_VALUE = "session+rbac+token-compat+cors+policy"
API_TOKEN_MAX_LENGTH = 512
AUTHORIZATION_HEADER = "Authorization"
API_REMOTE_BIND_OVERRIDE_ENV_VAR = "DEVPILOT_API_ALLOW_NON_LOCALHOST"
LOCAL_API_ALLOWED_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost", "::1")
SECURITY_POSTURE_ROUTE = "/api/v1/security/posture"
DEFAULT_ALLOWED_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:8787",
    "http://localhost:8787",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)
PUBLIC_API_PATHS: tuple[str, ...] = (
    "/api/v1/health",
    "/api/v1/auth/bootstrap/status",
    "/api/v1/auth/bootstrap/owner",
    "/api/v1/auth/login",
    "/api/v1/auth/session/status",
    "/api/v1/docs",
    "/api/v1/openapi.json",
)
SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self' http://127.0.0.1:8787 http://localhost:8787",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "X-Permitted-Cross-Domain-Policies": "none",
}


@dataclass(frozen=True)
class ApiSecurityConfig:
    """Runtime security settings for the local API MVP.

    The token is intentionally held in memory only. It is not persisted and must
    not be written to normal command reports or logs. `api token` can generate a
    value for a user to place in the DEVPILOT_API_TOKEN environment variable.
    """

    token: str
    token_source: str
    allowed_origins: tuple[str, ...] = DEFAULT_ALLOWED_ORIGINS
    public_paths: tuple[str, ...] = PUBLIC_API_PATHS
    token_required: bool = True
    cors_enabled: bool = True
    policy_binding_enabled: bool = True
    non_local_bind_allowed: bool = False
    remote_bind_override_env_var: str = API_REMOTE_BIND_OVERRIDE_ENV_VAR
    remote_bind_override_status: str = "disabled"
    security_posture_endpoint: str = SECURITY_POSTURE_ROUTE
    settings_secrets_redacted: bool = True
    secrets_in_api_responses_allowed: bool = False

    @property
    def wildcard_cors_enabled(self) -> bool:
        return "*" in self.allowed_origins

    def to_safe_summary(self) -> dict[str, Any]:
        return {
            "token_required": self.token_required,
            "token_source": self.token_source,
            "token_redacted": redact_token(self.token),
            "cors_enabled": self.cors_enabled,
            "cors_wildcard_enabled": self.wildcard_cors_enabled,
            "allowed_origins": list(self.allowed_origins),
            "public_paths": list(self.public_paths),
            "policy_binding_enabled": self.policy_binding_enabled,
            "non_local_bind_allowed": self.non_local_bind_allowed,
            "remote_bind_override_env_var": self.remote_bind_override_env_var,
            "remote_bind_override_status": self.remote_bind_override_status,
            "security_posture_endpoint": self.security_posture_endpoint,
            "settings_secrets_redacted": self.settings_secrets_redacted,
            "secrets_in_api_responses_allowed": self.secrets_in_api_responses_allowed,
            "token_env_var": API_TOKEN_ENV_VAR,
            "preliminary": True,
        }


@dataclass(frozen=True)
class ApiRoutePolicy:
    operation: str
    action: str
    sensitivity: str = "protected"
    path_subject: str | None = None
    external_api: bool = False


API_ROUTE_POLICIES: dict[tuple[str, str], ApiRoutePolicy] = {
    ('GET','/api/v1/project-entry/workspaces'): ApiRoutePolicy('project_entry.workspaces','read','protected-human-session'),
    ('POST','/api/v1/project-entry/workspaces/activate'): ApiRoutePolicy('project_entry.workspaces.activate','read','protected-human-session'),
    ("GET", "/api/v1/auth/session"): ApiRoutePolicy("auth.session.inspect", "read", "protected-human-session"),
    ("GET", "/api/v1/auth/capabilities"): ApiRoutePolicy("auth.capabilities", "read", "protected-human-session"),
    ("POST", "/api/v1/auth/session/rotate"): ApiRoutePolicy("auth.session.rotate", "read", "protected-human-session-mutation"),
    ("POST", "/api/v1/auth/logout"): ApiRoutePolicy("auth.logout", "read", "protected-human-session-mutation"),
    ("POST", "/api/v1/auth/session/revoke"): ApiRoutePolicy("auth.session.revoke", "read", "protected-human-session-mutation"),
    ("GET", "/api/v1/workspace/status"): ApiRoutePolicy("workspace.status", "read", "protected-read"),
    ("GET", "/api/v1/release/readiness"): ApiRoutePolicy("release.readiness", "read", "protected-human-session-project-read"),
    ("GET", "/api/v1/release/package"): ApiRoutePolicy("release.package.status", "read", "protected-human-session-project-read"),
    ("POST", "/api/v1/release/package/plan"): ApiRoutePolicy("release.package.plan", "read", "protected-human-session-release-package-plan"),
    ("POST", "/api/v1/release/package/execute"): ApiRoutePolicy("release.package.execute", "read", "protected-human-session-release-package-execute"),
    ("GET", "/api/v1/release/lifecycle"): ApiRoutePolicy("release.lifecycle.status", "read", "protected-human-session-project-release-lifecycle-read"),
    ("POST", "/api/v1/release/lifecycle/install/plan"): ApiRoutePolicy("release.lifecycle.install.plan", "read", "protected-human-session-release-lifecycle-plan"),
    ("POST", "/api/v1/release/lifecycle/install/execute"): ApiRoutePolicy("release.lifecycle.install.execute", "read", "protected-human-session-release-lifecycle-execute"),
    ("POST", "/api/v1/release/lifecycle/upgrade/plan"): ApiRoutePolicy("release.lifecycle.upgrade.plan", "read", "protected-human-session-release-lifecycle-plan"),
    ("POST", "/api/v1/release/lifecycle/upgrade/execute"): ApiRoutePolicy("release.lifecycle.upgrade.execute", "read", "protected-human-session-release-lifecycle-execute"),
    ("POST", "/api/v1/release/lifecycle/rollback/plan"): ApiRoutePolicy("release.lifecycle.rollback.plan", "read", "protected-human-session-release-lifecycle-plan"),
    ("POST", "/api/v1/release/lifecycle/rollback/execute"): ApiRoutePolicy("release.lifecycle.rollback.execute", "read", "protected-human-session-release-lifecycle-execute"),
    ("GET", "/api/v1/release/metadata"): ApiRoutePolicy("release.metadata.status", "read", "protected-human-session-project-release-metadata-read"),
    ("POST", "/api/v1/release/metadata/prepare"): ApiRoutePolicy("release.metadata.prepare", "read", "protected-human-session-release-metadata-governed"),
    ("POST", "/api/v1/release/metadata/tag-plan"): ApiRoutePolicy("release.metadata.tag-plan", "read", "protected-human-session-release-metadata-governed"),
    ("POST", "/api/v1/release/metadata/approve"): ApiRoutePolicy("release.metadata.approve", "read", "protected-human-session-release-metadata-governed"),
    ("POST", "/api/v1/release/metadata/tag/execute"): ApiRoutePolicy("release.metadata.tag.execute", "read", "protected-human-session-release-metadata-governed"),
    ("GET", "/api/v1/release/closure"): ApiRoutePolicy("release.closure.status", "read", "protected-human-session-project-release-closure-read"),
    ("POST", "/api/v1/release/closure/finalize"): ApiRoutePolicy("release.closure.finalize", "read", "protected-human-session-release-closure-finalize"),
    ("GET", "/api/v1/recovery"): ApiRoutePolicy("recovery.status", "read", "protected-human-session-project-recovery-read"),
    ("POST", "/api/v1/recovery/checkpoint"): ApiRoutePolicy("recovery.checkpoint", "read", "protected-human-session-project-recovery-write"),
    ("POST", "/api/v1/recovery/locks/acquire"): ApiRoutePolicy("recovery.lock.acquire", "read", "protected-human-session-project-lock-write"),
    ("POST", "/api/v1/recovery/locks/release"): ApiRoutePolicy("recovery.lock.release", "read", "protected-human-session-project-lock-write"),
    ("POST", "/api/v1/recovery/locks/recover"): ApiRoutePolicy("recovery.lock.recover", "read", "protected-human-session-project-lock-recover"),
    ("GET", "/api/v1/reconciliation"): ApiRoutePolicy("reconciliation.status", "read", "protected-human-session-project-reconciliation-read"),
    ("POST", "/api/v1/reconciliation/baseline"): ApiRoutePolicy("reconciliation.baseline", "read", "protected-human-session-project-reconciliation-authority"),
    ("POST", "/api/v1/reconciliation/adopt"): ApiRoutePolicy("reconciliation.adopt", "read", "protected-human-session-project-reconciliation-authority"),
    ("POST", "/api/v1/project-entry/environment-discovery"): ApiRoutePolicy("project_entry.environment_discovery", "read", "protected-human-session-project-entry-plan"),
    ("POST", "/api/v1/project-entry/bootstrap-plan"): ApiRoutePolicy("project_entry.bootstrap_plan", "read", "protected-human-session-project-entry-plan"),
    ("POST", "/api/v1/project-entry/dry-run"): ApiRoutePolicy("project_entry.dry_run", "read", "protected-human-session-project-entry-dry-run"),
    ("POST", "/api/v1/project-entry/revalidate"): ApiRoutePolicy("project_entry.revalidate", "read", "protected-human-session-project-entry-revalidate"),
    ("POST", "/api/v1/project-entry/execution-approval-request"): ApiRoutePolicy("project_entry.execution_approval_request", "read", "protected-human-session-bootstrap-approval"),
    ("POST", "/api/v1/project-entry/execute"): ApiRoutePolicy("project_entry.execute", "read", "protected-human-session-bootstrap-execute"),
    ("GET", "/api/v1/story/code/activation"): ApiRoutePolicy("story.code.activation.status", "read", "protected-human-session-project-story-activation-read"),
    ("POST", "/api/v1/story/code/activation/prepare"): ApiRoutePolicy("story.code.activation.prepare", "read", "protected-human-session-project-story-activation-runtime"),
    ("POST", "/api/v1/story/code/activation/start"): ApiRoutePolicy("story.code.activation.start", "read", "protected-human-session-project-story-activation-runtime"),
    ("GET", "/api/v1/story/code/status"): ApiRoutePolicy("story.code.status", "read", "protected-human-session-code-workbench"),
    ("GET", "/api/v1/story/code/sources"): ApiRoutePolicy("story.code.sources", "read", "protected-human-session-code-workbench"),
    ("GET", "/api/v1/story/code/sources/{source_id}"): ApiRoutePolicy("story.code.source.read", "read", "protected-human-session-code-workbench"),
    ("POST", "/api/v1/story/code/drafts"): ApiRoutePolicy("story.code.draft.save", "read", "protected-human-session-code-draft-runtime"),
    ("GET", "/api/v1/story/code/drafts"): ApiRoutePolicy("story.code.drafts.list", "read", "protected-human-session-code-workbench"),
    ("POST", "/api/v1/story/code/implementation-proposals"): ApiRoutePolicy("story.implementation-proposal.create", "read", "protected-human-session-story-implementation-proposal-runtime"),
    ("POST", "/api/v1/story/code/implementation-proposals/{proposal_id}/decision"): ApiRoutePolicy("story.implementation-proposal.decision", "read", "protected-human-session-story-implementation-proposal-runtime"),
    ("GET", "/api/v1/story/code/drafts/{draft_id}"): ApiRoutePolicy("story.code.draft.get", "read", "protected-human-session-code-workbench"),
    ("POST", "/api/v1/story/code/drafts/{draft_id}/recheck"): ApiRoutePolicy("story.code.draft.recheck", "read", "protected-human-session-code-draft-runtime"),
    ("POST", "/api/v1/story/code/drafts/{draft_id}/discard"): ApiRoutePolicy("story.code.draft.discard", "read", "protected-human-session-code-draft-runtime"),
    ("GET", "/api/v1/story/git/context"): ApiRoutePolicy("story.git.context", "read", "protected-human-session-story-git-read"),
    ("POST", "/api/v1/story/git/commit-plans"): ApiRoutePolicy("story.git.commit_plan.create", "read", "protected-human-session-story-git-plan"),
    ("GET", "/api/v1/story/git/commit-plans/{commit_plan_id}"): ApiRoutePolicy("story.git.commit_plan.get", "read", "protected-human-session-story-git-read"),
    ("POST", "/api/v1/story/git/commit-plans/{commit_plan_id}/stage-approval-request"): ApiRoutePolicy("story.git.stage_approval_request", "read", "protected-governed-git-approval-request"),
    ("POST", "/api/v1/story/git/commit-plans/{commit_plan_id}/stage"): ApiRoutePolicy("story.git.stage", "read", "protected-governed-git-stage"),
    ("POST", "/api/v1/story/git/stage-executions/{execution_id}/commit-approval-request"): ApiRoutePolicy("story.git.commit_approval_request", "read", "protected-governed-git-approval-request"),
    ("POST", "/api/v1/story/git/stage-executions/{execution_id}/commit"): ApiRoutePolicy("story.git.commit", "read", "protected-governed-git-commit"),
    ("GET", "/api/v1/story/git/executions/{execution_id}"): ApiRoutePolicy("story.git.execution.get", "read", "protected-human-session-story-git-read"),
    ("GET", "/api/v1/workspace/documents"): ApiRoutePolicy("workspace.documents.list", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/documents/{document_id}"): ApiRoutePolicy("workspace.documents.read", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/documents/{document_id}/metadata"): ApiRoutePolicy("workspace.documents.metadata", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/documents/{document_id}/history"): ApiRoutePolicy("workspace.documents.history", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/documents/{document_id}/diff"): ApiRoutePolicy("workspace.documents.diff", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/documents/search"): ApiRoutePolicy("workspace.documents.search", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/documents/{document_id}/links"): ApiRoutePolicy("workspace.documents.links", "read", "protected-workspace-document-read"),
    ("GET", "/api/v1/workspace/artifact-drafts/{document_id}"): ApiRoutePolicy("workspace.artifact_drafts.get", "read", "protected-human-session-artifact-draft-read"),
    ("GET", "/api/v1/workspace/artifact-drafts/{document_id}/history"): ApiRoutePolicy("workspace.artifact_drafts.history", "read", "protected-human-session-artifact-draft-read"),
    ("POST", "/api/v1/workspace/artifact-drafts/{document_id}/save"): ApiRoutePolicy("workspace.artifact_drafts.save", "read", "protected-human-session-artifact-draft-runtime-mutation"),
    ("POST", "/api/v1/workspace/artifact-drafts/{document_id}/discard"): ApiRoutePolicy("workspace.artifact_drafts.discard", "read", "protected-human-session-artifact-draft-runtime-mutation"),
    ("POST", "/api/v1/workspace/artifact-drafts/{document_id}/recover"): ApiRoutePolicy("workspace.artifact_drafts.recover", "read", "protected-human-session-artifact-draft-runtime-mutation"),
    ("POST", "/api/v1/workspace/artifact-imports/preview"): ApiRoutePolicy("workspace.artifact_imports.preview", "read", "protected-human-session-artifact-import-preview"),
    ("POST", "/api/v1/workspace/artifact-imports/persist"): ApiRoutePolicy("workspace.artifact_imports.persist", "read", "protected-human-session-artifact-import-runtime-mutation"),
    ("GET", "/api/v1/workspace/artifact-imports/recent"): ApiRoutePolicy("workspace.artifact_imports.recent", "read", "protected-human-session-artifact-import-read"),
    ("POST", "/api/v1/workspace/artifact-assist/documents/{document_id}/plan"): ApiRoutePolicy("workspace.artifact_assist.plan", "read", "protected-human-session-agent-assist-runtime"),
    ("POST", "/api/v1/workspace/artifact-assist/plans/{plan_id}/run"): ApiRoutePolicy("workspace.artifact_assist.run", "read", "protected-human-session-agent-assist-runtime"),
    ("POST", "/api/v1/workspace/artifact-assist/proposals/{proposal_id}/decision"): ApiRoutePolicy("workspace.artifact_assist.decision", "read", "protected-human-session-agent-assist-runtime"),
    ("GET", "/api/v1/workspace/artifact-assist/proposals/{proposal_id}"): ApiRoutePolicy("workspace.artifact_assist.get", "read", "protected-human-session-agent-assist-read"),
    ("POST", "/api/v1/workspace/artifact-reviews/imports/{import_id}/start"): ApiRoutePolicy("workspace.artifact_reviews.start_import", "read", "protected-human-session-artifact-review"),
    ("POST", "/api/v1/workspace/artifact-reviews/documents/{document_id}/start"): ApiRoutePolicy("workspace.artifact_reviews.start_document", "read", "protected-human-session-artifact-review"),
    ("GET", "/api/v1/workspace/artifact-reviews/{review_id}"): ApiRoutePolicy("workspace.artifact_reviews.status", "read", "protected-human-session-artifact-review"),
    ("POST", "/api/v1/workspace/artifact-reviews/{review_id}/freeze"): ApiRoutePolicy("workspace.artifact_reviews.freeze", "read", "protected-human-session-artifact-review"),
    ("POST", "/api/v1/workspace/artifact-reviews/{review_id}/reconcile"): ApiRoutePolicy("workspace.artifact_reviews.reconcile", "read", "protected-human-session-artifact-review"),
    ("POST", "/api/v1/workspace/validations/plan"): ApiRoutePolicy("workspace.validations.plan", "read", "protected-workspace-validation-plan"),
    ("POST", "/api/v1/workspace/validations/execute"): ApiRoutePolicy("workspace.validations.execute", "read", "protected-workspace-validation-evidence"),
    ("GET", "/api/v1/workspace/validations/{job_id}"): ApiRoutePolicy("workspace.validations.status", "read", "protected-workspace-validation-read"),
    ("GET", "/api/v1/workspace/traceability"): ApiRoutePolicy("workspace.traceability", "read", "protected-workspace-traceability"),
    ("POST", "/api/v1/workspace/edit-plans/plan"): ApiRoutePolicy("workspace.edits.plan", "read", "protected-workspace-edit-plan"),
    ("GET", "/api/v1/workspace/edit-plans/{plan_id}"): ApiRoutePolicy("workspace.edits.status", "read", "protected-workspace-edit-plan-read"),
    ("POST", "/api/v1/workspace/edit-plans/{plan_id}/recheck"): ApiRoutePolicy("workspace.edits.recheck", "read", "protected-workspace-edit-plan-recheck"),
    ("POST", "/api/v1/workspace/edit-plans/{plan_id}/approval-request"): ApiRoutePolicy("workspace.edits.approval_request", "read", "protected-governed-approval-request"),
    ("POST", "/api/v1/workspace/edit-plans/{plan_id}/apply"): ApiRoutePolicy("workspace.edits.apply", "read", "protected-governed-document-mutation"),
    ("GET", "/api/v1/workspace/edit-executions/{execution_id}"): ApiRoutePolicy("workspace.edits.execution_status", "read", "protected-governed-document-execution-read"),
    ("POST", "/api/v1/workspace/edit-executions/{execution_id}/rollback-approval-request"): ApiRoutePolicy("workspace.edits.rollback_approval_request", "read", "protected-governed-approval-request"),
    ("POST", "/api/v1/workspace/edit-executions/{execution_id}/rollback"): ApiRoutePolicy("workspace.edits.rollback", "read", "protected-governed-document-mutation"),
    ("GET", "/api/v1/workspace/git/status"): ApiRoutePolicy("workspace.git.status", "read", "protected-workspace-git-read"),
    ("GET", "/api/v1/workspace/git/history"): ApiRoutePolicy("workspace.git.history", "read", "protected-workspace-git-read"),
    ("GET", "/api/v1/workspace/git/compare"): ApiRoutePolicy("workspace.git.compare", "read", "protected-workspace-git-read"),
    ("POST", "/api/v1/workspace/git/plans"): ApiRoutePolicy("workspace.git.plan", "read", "protected-workspace-git-plan"),
    ("GET", "/api/v1/workspace/git/plans/{plan_id}"): ApiRoutePolicy("workspace.git.plan_status", "read", "protected-workspace-git-plan-read"),
    ("POST", "/api/v1/workspace/git/plans/{plan_id}/stage-approval-request"): ApiRoutePolicy("workspace.git.stage_approval_request", "read", "protected-governed-git-approval-request"),
    ("POST", "/api/v1/workspace/git/plans/{plan_id}/stage"): ApiRoutePolicy("workspace.git.stage", "read", "protected-governed-git-stage"),
    ("GET", "/api/v1/workspace/git/executions/{execution_id}"): ApiRoutePolicy("workspace.git.execution_status", "read", "protected-workspace-git-execution-read"),
    ("POST", "/api/v1/workspace/git/stage-executions/{execution_id}/commit-approval-request"): ApiRoutePolicy("workspace.git.commit_approval_request", "read", "protected-governed-git-approval-request"),
    ("POST", "/api/v1/workspace/git/stage-executions/{execution_id}/commit"): ApiRoutePolicy("workspace.git.commit", "read", "protected-governed-git-commit"),
    ("POST", "/api/v1/workspace/git/branches/plan"): ApiRoutePolicy("workspace.git.branch_plan", "read", "protected-workspace-git-branch-plan"),
    ("POST", "/api/v1/workspace/git/branches/{plan_id}/approval-request"): ApiRoutePolicy("workspace.git.branch_approval_request", "read", "protected-governed-git-approval-request"),
    ("POST", "/api/v1/workspace/git/branches/{plan_id}/create"): ApiRoutePolicy("workspace.git.branch_create", "read", "protected-governed-git-branch-create"),
    ("GET", "/api/v1/story/code/status"): ApiRoutePolicy("story.code.status", "read", "protected-human-session-project-code-workbench-read"),
    ("GET", "/api/v1/story/code/sources"): ApiRoutePolicy("story.code.sources", "read", "protected-human-session-project-code-workbench-read"),
    ("GET", "/api/v1/story/code/sources/{source_id}"): ApiRoutePolicy("story.code.source.read", "read", "protected-human-session-project-code-workbench-read"),
    ("POST", "/api/v1/story/code/drafts"): ApiRoutePolicy("story.code.draft.save", "read", "protected-human-session-project-code-workbench-draft"),
    ("GET", "/api/v1/story/code/drafts/{draft_id}"): ApiRoutePolicy("story.code.draft.get", "read", "protected-human-session-project-code-workbench-read"),
    ("POST", "/api/v1/story/code/drafts/{draft_id}/recheck"): ApiRoutePolicy("story.code.draft.recheck", "read", "protected-human-session-project-code-workbench-draft"),
    ("POST", "/api/v1/story/code/drafts/{draft_id}/discard"): ApiRoutePolicy("story.code.draft.discard", "read", "protected-human-session-project-code-workbench-draft"),
    ("POST", "/api/v1/story/code/change-plans"): ApiRoutePolicy("story.source-change.plan", "read", "protected-human-session-project-source-change-plan"),
    ("GET", "/api/v1/story/code/change-plans/{plan_id}"): ApiRoutePolicy("story.source-change.plan.get", "read", "protected-human-session-project-source-change-read"),
    ("POST", "/api/v1/story/code/change-plans/{plan_id}/recheck"): ApiRoutePolicy("story.source-change.recheck", "read", "protected-human-session-project-source-change-plan"),
    ("POST", "/api/v1/story/code/change-plans/{plan_id}/dry-run"): ApiRoutePolicy("story.source-change.dry-run", "read", "protected-human-session-project-source-change-dry-run"),
    ("POST", "/api/v1/story/code/change-plans/{plan_id}/approval-request"): ApiRoutePolicy("story.source-change.approval-request", "read", "protected-governed-source-change-approval-request"),
    ("POST", "/api/v1/story/code/change-plans/{plan_id}/apply"): ApiRoutePolicy("story.source-change.apply", "read", "protected-governed-source-mutation"),
    ("POST", "/api/v1/story/code/change-plans/{plan_id}/test-plan"): ApiRoutePolicy("story.test-plan.create", "read", "protected-human-session-project-test-plan"),
    ("GET", "/api/v1/story/code/test-plans/{test_plan_id}"): ApiRoutePolicy("story.test-plan.get", "read", "protected-human-session-project-test-plan-read"),
    ("POST", "/api/v1/story/code/test-plans/{test_plan_id}/decision"): ApiRoutePolicy("story.test-plan.decision", "read", "protected-human-session-project-test-plan-decision"),
    ("POST", "/api/v1/story/code/test-plans/{test_plan_id}/validation-jobs"): ApiRoutePolicy("story.validation-jobs.create", "read", "protected-human-session-project-validation-jobs"),
    ("GET", "/api/v1/story/code/test-plans/{test_plan_id}/validation-jobs"): ApiRoutePolicy("story.validation-jobs.list", "read", "protected-human-session-project-validation-jobs-read"),
    ("POST", "/api/v1/story/code/validation-jobs/{job_id}/start"): ApiRoutePolicy("story.validation-jobs.start", "read", "protected-human-session-project-validation-job-start"),
    ("POST", "/api/v1/story/quality/findings"): ApiRoutePolicy("story.quality.finding.record", "read", "protected-human-session-story-quality"),
    ("POST", "/api/v1/story/quality/evaluate"): ApiRoutePolicy("story.quality.evaluate", "read", "protected-human-session-story-quality"),
    ("GET", "/api/v1/story/quality/reports/{report_id}"): ApiRoutePolicy("story.quality.report.get", "read", "protected-human-session-story-quality"),
    ("POST", "/api/v1/story/quality/reports/{report_id}/waivers"): ApiRoutePolicy("story.quality.waiver.request", "read", "protected-human-session-story-quality"),
    ("POST", "/api/v1/story/quality/waivers/{waiver_id}/decision"): ApiRoutePolicy("story.quality.waiver.decision", "read", "protected-human-session-story-quality"),
    ("POST", "/api/v1/story/quality/reports/{report_id}/remediations"): ApiRoutePolicy("story.quality.remediation.plan", "read", "protected-human-session-story-quality"),
    ("GET", "/api/v1/story/quality/reports/{report_id}/remediations"): ApiRoutePolicy("story.quality.remediation.list", "read", "protected-human-session-story-quality"),
    ("POST", "/api/v1/story/quality/remediations/{trace_id}/retest-plan"): ApiRoutePolicy("story.quality.retest.plan", "read", "protected-human-session-story-quality"),
    ("POST", "/api/v1/story/quality/remediations/{trace_id}/retest-complete"): ApiRoutePolicy("story.quality.retest.complete", "read", "protected-human-session-story-quality"),
    ("GET", "/api/v1/story/code/change-executions/{execution_id}"): ApiRoutePolicy("story.source-change.execution.get", "read", "protected-governed-source-change-read"),
    ("POST", "/api/v1/story/code/change-executions/{execution_id}/rollback-approval-request"): ApiRoutePolicy("story.source-change.rollback-approval-request", "read", "protected-governed-source-change-approval-request"),
    ("POST", "/api/v1/story/code/change-executions/{execution_id}/rollback"): ApiRoutePolicy("story.source-change.rollback", "read", "protected-governed-source-mutation"),
    ("GET", "/api/v1/story/code/change-executions/{execution_id}/apply-manifest"): ApiRoutePolicy("story.source-change.apply-manifest", "read", "protected-governed-source-change-read"),
    ("GET", "/api/v1/story/code/change-executions/{execution_id}/rollback-evidence"): ApiRoutePolicy("story.source-change.rollback-evidence", "read", "protected-governed-source-change-read"),
    ("POST", "/api/v1/story/code/agent-assist/proposals"): ApiRoutePolicy("story.agent-assist.proposal.create", "read", "protected-human-session-project-agent-proposal"),
    ("GET", "/api/v1/story/code/agent-assist/proposals/{proposal_id}"): ApiRoutePolicy("story.agent-assist.proposal.get", "read", "protected-human-session-project-agent-proposal-read"),
    ("POST", "/api/v1/story/code/agent-assist/proposals/{proposal_id}/decision"): ApiRoutePolicy("story.agent-assist.proposal.decision", "read", "protected-human-session-project-agent-proposal-decision"),
    ("GET", "/api/v1/guided-sdlc/status"): ApiRoutePolicy("guided_sdlc.project_status", "read", "protected-guided-sdlc-project-status"),
    ("GET", "/api/v1/guided-sdlc/step-actions"): ApiRoutePolicy("guided_sdlc.step_actions", "read", "protected-guided-sdlc-step-actions"),
    ("GET", "/api/v1/planning/authoring-context"): ApiRoutePolicy("planning.authoring.status", "read", "protected-human-session-project-planning-read"),
    ("POST", "/api/v1/planning/roadmap/generate"): ApiRoutePolicy("planning.roadmap.generate", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/backlog/derive"): ApiRoutePolicy("planning.backlog.derive", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/sprint/derive"): ApiRoutePolicy("planning.sprint.derive", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("GET", "/api/v1/planning/roadmap"): ApiRoutePolicy("planning.roadmap.status", "read", "protected-human-session-project-planning-read"),
    ("POST", "/api/v1/planning/roadmap/proposals"): ApiRoutePolicy("planning.roadmap.propose", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/roadmap/review"): ApiRoutePolicy("planning.roadmap.review", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/roadmap/approve"): ApiRoutePolicy("planning.roadmap.approve", "read", "protected-human-session-project-planning-approval"),
    ("POST", "/api/v1/planning/roadmap/freeze"): ApiRoutePolicy("planning.roadmap.freeze", "read", "protected-human-session-project-planning-freeze"),
    ("GET", "/api/v1/planning/backlog"): ApiRoutePolicy("planning.backlog.status", "read", "protected-human-session-project-planning-read"),
    ("POST", "/api/v1/planning/backlog/proposals"): ApiRoutePolicy("planning.backlog.propose", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/backlog/review"): ApiRoutePolicy("planning.backlog.review", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/backlog/approve"): ApiRoutePolicy("planning.backlog.approve", "read", "protected-human-session-project-planning-approval"),
    ("POST", "/api/v1/planning/backlog/freeze"): ApiRoutePolicy("planning.backlog.freeze", "read", "protected-human-session-project-planning-freeze"),
    ("GET", "/api/v1/planning/sprint"): ApiRoutePolicy("planning.sprint.status", "read", "protected-human-session-project-planning-read"),
    ("POST", "/api/v1/planning/sprint/proposals"): ApiRoutePolicy("planning.sprint.propose", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/sprint/review"): ApiRoutePolicy("planning.sprint.review", "read", "protected-human-session-project-planning-runtime-mutation"),
    ("POST", "/api/v1/planning/sprint/approve"): ApiRoutePolicy("planning.sprint.approve", "read", "protected-human-session-project-planning-approval"),
    ("POST", "/api/v1/planning/sprint/freeze"): ApiRoutePolicy("planning.sprint.freeze", "read", "protected-human-session-project-planning-freeze"),
    ("GET", "/api/v1/planning/closure"): ApiRoutePolicy("planning.closure.status", "read", "protected-human-session-project-planning-read"),
    ("GET", "/api/v1/guided-sdlc/pre-code"): ApiRoutePolicy("guided_sdlc.pre_code.status", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/draft"): ApiRoutePolicy("guided_sdlc.pre_code.draft", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/technology-action"): ApiRoutePolicy("guided_sdlc.pre_code.technology_action", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/review"): ApiRoutePolicy("guided_sdlc.pre_code.review", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/approval-request"): ApiRoutePolicy("guided_sdlc.pre_code.approval_request", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/apply"): ApiRoutePolicy("guided_sdlc.pre_code.apply", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/freeze"): ApiRoutePolicy("guided_sdlc.pre_code.freeze", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("POST", "/api/v1/guided-sdlc/pre-code/architecture-adrs/prepare"): ApiRoutePolicy("guided_sdlc.pre_code.architecture_adrs.prepare", "read", "protected-human-session-gsdlc-13-c-02-adrs"),
    ("POST", "/api/v1/guided-sdlc/pre-code/architecture-adrs/approval-request"): ApiRoutePolicy("guided_sdlc.pre_code.architecture_adrs.approval_request", "read", "protected-human-session-gsdlc-13-c-02-adrs"),
    ("POST", "/api/v1/guided-sdlc/pre-code/architecture-adrs/apply"): ApiRoutePolicy("guided_sdlc.pre_code.architecture_adrs.apply", "read", "protected-human-session-gsdlc-13-c-02-adrs"),
    ("POST", "/api/v1/guided-sdlc/pre-code/miasi/applicability"): ApiRoutePolicy("guided_sdlc.pre_code.miasi_applicability", "read", "protected-human-session-gsdlc-13-c-03-miasi"),
    ("GET", "/api/v1/guided-sdlc/pre-code/readiness"): ApiRoutePolicy("guided_sdlc.pre_code.readiness", "read", "protected-human-session-gsdlc-05-e-pre-code"),
    ("GET", "/api/v1/application/contract"): ApiRoutePolicy("app.contract", "read", "protected-read"),
    ("GET", "/api/v1/miasi/status"): ApiRoutePolicy("miasi.validate", "read", "protected-read"),
    ("GET", "/api/v1/standards/status"): ApiRoutePolicy("standards.status", "read", "protected-read"),
    ("GET", "/api/v1/model/providers"): ApiRoutePolicy("model.providers", "read", "protected-read"),
    ("GET", "/api/v1/repo/inventory"): ApiRoutePolicy("repo.inventory", "read", "protected-read"),
    ("GET", "/api/v1/reports"): ApiRoutePolicy("reports.list", "read", "protected-read", path_subject="outputs/reports"),
    ("GET", "/api/v1/reports/{report_id}"): ApiRoutePolicy("reports.read", "read", "protected-read", path_subject="outputs/reports"),
    ("GET", "/api/v1/observability/traces"): ApiRoutePolicy("observability.trace_report", "read", "protected-read"),
    ("GET", "/api/v1/observability/metrics"): ApiRoutePolicy("observability.metrics_summary", "read", "protected-read"),
    ("GET", "/api/v1/jobs"): ApiRoutePolicy("jobs.list", "read", "protected-governed-job-read"),
    ("GET", "/api/v1/jobs/{job_id}"): ApiRoutePolicy("jobs.inspect", "read", "protected-governed-job-read"),
    ("GET", "/api/v1/jobs/{job_id}/logs"): ApiRoutePolicy("jobs.logs", "read", "protected-governed-job-read"),
    ("POST", "/api/v1/jobs/{job_id}/cancel"): ApiRoutePolicy("jobs.cancel", "approval", "protected-governed-job-control"),
    ("POST", "/api/v1/jobs/{job_id}/retry"): ApiRoutePolicy("jobs.retry", "approval", "protected-governed-job-control"),
    ("GET", "/api/v1/quality/operations"): ApiRoutePolicy("quality.operations", "read", "protected-quality-operation"),
    ("GET", "/api/v1/quality/baseline"): ApiRoutePolicy("quality.baseline", "read", "protected-quality-operation"),
    ("POST", "/api/v1/quality/test-impact/plan"): ApiRoutePolicy("quality.test_impact_plan", "read", "protected-quality-operation"),
    ("POST", "/api/v1/quality/jobs/plan"): ApiRoutePolicy("quality.jobs.plan", "read", "protected-quality-operation"),
    ("POST", "/api/v1/quality/jobs/{job_id}/execute"): ApiRoutePolicy("quality.jobs.execute", "read", "protected-quality-operation"),
    ("POST", "/api/v1/quality/evidence/package"): ApiRoutePolicy("quality.evidence_package", "read", "protected-quality-operation"),
    ("GET", "/api/v1/ai/operations"): ApiRoutePolicy("ai.operations", "read", "protected-ai-operation"),
    ("GET", "/api/v1/ai/status"): ApiRoutePolicy("ai.status", "read", "protected-ai-operation"),
    ("POST", "/api/v1/ai/jobs/plan"): ApiRoutePolicy("ai.jobs.plan", "read", "protected-ai-operation"),
    ("POST", "/api/v1/ai/jobs/{job_id}/execute"): ApiRoutePolicy("ai.jobs.execute", "read", "protected-ai-operation"),
    ("GET", "/api/v1/ai/jobs/{job_id}/result"): ApiRoutePolicy("ai.jobs.result", "read", "protected-ai-operation"),
    ("POST", "/api/v1/ai/evidence/package"): ApiRoutePolicy("ai.evidence_package", "read", "protected-ai-operation"),
    ("GET", "/api/v1/traces"): ApiRoutePolicy("observability.trace_report", "read", "protected-read", path_subject=".devpilot/devpilot.db"),
    ("GET", "/api/v1/traces/{trace_id}"): ApiRoutePolicy("observability.trace_inspect", "read", "protected-read", path_subject=".devpilot/devpilot.db"),
    ("GET", "/api/v1/metrics/summary"): ApiRoutePolicy("observability.metrics_summary", "read", "protected-read", path_subject=".devpilot/devpilot.db"),
    ("GET", "/api/v1/history/runs"): ApiRoutePolicy("history.runs", "read", "protected-read"),
    ("GET", "/api/v1/security/posture"): ApiRoutePolicy("api.security.posture", "read", "protected-security"),
    ("POST", "/api/v1/validation/frontmatter"): ApiRoutePolicy("validation.frontmatter", "read", "protected-validation"),
    ("POST", "/api/v1/validation/artifact"): ApiRoutePolicy("validation.artifact", "read", "protected-validation"),
    ("POST", "/api/v1/validation/readiness"): ApiRoutePolicy("validation.readiness", "read", "protected-validation"),
    ("POST", "/api/v1/review/code"): ApiRoutePolicy("review.code", "read", "protected-dry-run"),
    ("POST", "/api/v1/refactor/plan"): ApiRoutePolicy("refactor.plan", "read", "protected-plan-only"),
    ("GET", "/api/v1/approvals"): ApiRoutePolicy("approvals.list", "approval", "protected-approval", path_subject=".devpilot/devpilot.db"),
    ("GET", "/api/v1/approvals/{approval_id}"): ApiRoutePolicy("approvals.show", "approval", "protected-approval", path_subject=".devpilot/devpilot.db"),
    ("POST", "/api/v1/approvals/request"): ApiRoutePolicy("approvals.request", "approval", "protected-approval-write", path_subject=".devpilot/devpilot.db"),
    ("POST", "/api/v1/approvals/{approval_id}/approve"): ApiRoutePolicy("approvals.approve", "approval", "protected-approval-write", path_subject=".devpilot/devpilot.db"),
    ("POST", "/api/v1/approvals/{approval_id}/deny"): ApiRoutePolicy("approvals.deny", "approval", "protected-approval-write", path_subject=".devpilot/devpilot.db"),
    ("POST", "/api/v1/actions/dry-run"): ApiRoutePolicy("ui.actions.dry_run", "read", "protected-dry-run"),
    # MP132 R01-11: session-only scoped settings; owner write authorized by server RBAC and store.
    ("GET", "/api/v1/settings/persistent/effective"): ApiRoutePolicy("settings.persistent.effective", "read", "protected-human-session-settings"),
    ("POST", "/api/v1/settings/persistent/plan"): ApiRoutePolicy("settings.persistent.plan", "read", "protected-human-session-settings-plan"),
    ("POST", "/api/v1/settings/persistent/apply"): ApiRoutePolicy("settings.persistent.apply", "read", "protected-owner-session-settings-write"),
    ("GET", "/api/v1/settings/workspace"): ApiRoutePolicy("settings.workspace", "read", "protected-settings-read", path_subject=".devpilot/project.yaml"),
    ("POST", "/api/v1/settings/local-model-readiness/probe"): ApiRoutePolicy("settings.local_model_readiness.probe", "read", "protected-human-session-local-probe"),
    ("GET", "/api/v1/settings/pilot-b/comparison"): ApiRoutePolicy("settings.pilot_b.comparison.status", "read", "protected-owner-pilot-b-comparison"),
    ("POST", "/api/v1/settings/pilot-b/comparison/candidate"): ApiRoutePolicy("settings.pilot_b.comparison.candidate", "read", "protected-owner-local-candidate"),
    ("POST", "/api/v1/settings/pilot-b/comparison/review"): ApiRoutePolicy("settings.pilot_b.comparison.review", "read", "protected-owner-candidate-review"),
    ("POST", "/api/v1/settings/ollama/product-definition/candidate"): ApiRoutePolicy("settings.ollama.product_definition.candidate", "read", "protected-owner-loopback-real-inference"),
    ("POST", "/api/v1/settings/lmstudio/product-definition/candidate"): ApiRoutePolicy("settings.lmstudio.product_definition.candidate", "read", "protected-owner-loopback-real-inference"),
    ("GET", "/api/v1/settings/providers"): ApiRoutePolicy("settings.providers", "read", "protected-settings-read", path_subject=".devpilot/providers.yaml"),
    ("GET", "/api/v1/settings/model-gateway"): ApiRoutePolicy("settings.model_gateway", "read", "protected-settings-read", path_subject=".devpilot/modeling/model_capability_catalog.json"),
    ("GET", "/api/v1/settings/agent-runtime"): ApiRoutePolicy("settings.agent_runtime", "read", "protected-settings-read", path_subject=".devpilot/agents/agent_role_binding_catalog.json"),
    ("GET", "/api/v1/settings/rag-context"): ApiRoutePolicy("settings.rag_context", "read", "protected-settings-read", path_subject=".devpilot/rag/context_pack_v2_policy.json"),
    ("GET", "/api/v1/settings/agent-execution"): ApiRoutePolicy("settings.agent_execution", "read", "protected-settings-read", path_subject=".devpilot/agents/agent_execution_policy.json"),
    ("GET", "/api/v1/settings/agent-evals"): ApiRoutePolicy("settings.agent_evals", "read", "protected-settings-read", path_subject="docs/audits/DEVPL_GSDLC_07_E_AGENT_EVAL_TRACES.json"),
    ("POST", "/api/v1/settings/agent-execution/sessions"): ApiRoutePolicy("settings.agent_execution.create", "read", "protected-human-session-agent-execution"),
    ("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/tool-intents"): ApiRoutePolicy("settings.agent_execution.intent", "read", "protected-human-session-agent-execution"),
    ("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/handoff"): ApiRoutePolicy("settings.agent_execution.handoff", "read", "protected-human-session-agent-execution"),
    ("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/cancel"): ApiRoutePolicy("settings.agent_execution.cancel", "approval", "protected-human-session-agent-execution-control"),
    ("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/kill"): ApiRoutePolicy("settings.agent_execution.kill", "approval", "protected-human-session-agent-execution-control"),
    ("POST", "/api/v1/settings/model-gateway/evaluate"): ApiRoutePolicy("settings.model_gateway.evaluate", "read", "protected-human-session-model-evaluation", path_subject=".devpilot/modeling/model_capability_catalog.json"),
    ("GET", "/api/v1/settings/model-gateway/external-catalogue"): ApiRoutePolicy("settings.model_gateway.external_catalogue", "read", "protected-owner-gateway-config"),
    ("POST", "/api/v1/settings/model-gateway/external-catalogue"): ApiRoutePolicy("settings.model_gateway.external_catalogue.register", "read", "protected-owner-gateway-runtime-config"),
    ("GET", "/api/v1/settings/policy"): ApiRoutePolicy("settings.policy", "read", "protected-settings-read", path_subject=".devpilot/policy.yaml"),
    ("POST", "/api/v1/settings/providers/plan"): ApiRoutePolicy("settings.providers.plan", "read", "protected-settings-plan", path_subject=".devpilot/providers.yaml"),
    ("GET", "/api/v1/settings/providers/enablement"): ApiRoutePolicy("settings.providers.enablement.status", "read", "protected-human-session-provider-enablement"),
    ("POST", "/api/v1/settings/providers/enablement/plan"): ApiRoutePolicy("settings.providers.enablement.plan", "read", "protected-human-session-provider-enablement-plan"),
    ("POST", "/api/v1/settings/providers/connectivity-test"): ApiRoutePolicy("settings.providers.connectivity_test", "read", "protected-human-session-provider-connectivity"),
    ("POST", "/api/v1/settings/providers/enablement"): ApiRoutePolicy("settings.providers.enablement.apply", "read", "protected-human-session-provider-enablement-apply"),
    ("POST", "/api/v1/settings/providers/disable"): ApiRoutePolicy("settings.providers.enablement.disable", "read", "protected-human-session-provider-disable"),
    ("POST", "/api/v1/settings/providers/revoke"): ApiRoutePolicy("settings.providers.enablement.revoke", "read", "protected-human-session-provider-revoke"),
    ("GET", "/api/v1/operator/dashboard"): ApiRoutePolicy("operator.dashboard", "read", "protected-operator-dashboard", path_subject=".devpilot/operator/dashboard_config.json"),
    ("GET", "/api/v1/operator/health"): ApiRoutePolicy("operator.health", "read", "protected-operator-health", path_subject=".devpilot/operator/operator_health_config.json"),
    ("GET", "/api/v1/operator/gaps"): ApiRoutePolicy("operator.gaps", "read", "protected-operator-gaps", path_subject=".devpilot/evidence/gap_action_rules.json"),
    ("GET", "/api/v1/operator/claims-no-go"): ApiRoutePolicy("operator.claims_no_go", "read", "protected-operator-claims-no-go", path_subject=".devpilot/operator/claims_no_go_dashboard_config.json"),
    ("GET", "/api/v1/operator/evidence-export"): ApiRoutePolicy("operator.evidence_export", "read", "protected-operator-evidence-export", path_subject="outputs/audit_exports/operator_evidence_export"),
    ("GET", "/api/v1/portfolio/status"): ApiRoutePolicy("portfolio.status", "read", "protected-portfolio-status", path_subject=".devpilot/workspaces/workspace_registry.json"),
}



HUMAN_SESSION_REQUIRED_EXACT_PATHS: tuple[str, ...] = (
    "/api/v1/auth/session",
    "/api/v1/auth/session/rotate",
    "/api/v1/auth/logout",
    "/api/v1/auth/session/revoke",
)
_HUMAN_SESSION_APPROVAL_DECISION_RE = re.compile(r"^/api/v1/approvals/[^/]+/(approve|deny)$")


def human_session_required_path(path: str, method: str) -> bool:
    """Return whether a route cannot be authorized by the legacy local token."""

    if path in HUMAN_SESSION_REQUIRED_EXACT_PATHS:
        return True
    return method.upper() == "POST" and _HUMAN_SESSION_APPROVAL_DECISION_RE.match(path) is not None


def generate_api_token(*, nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def redact_token(token: str | None) -> str:
    if not token:
        return "<unset>"
    if len(token) <= 12:
        return "<redacted>"
    return f"{token[:4]}...{token[-4:]}"


def _normalized_local_host(value: str) -> str:
    host = str(value or "").strip().lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host


def is_local_api_host(host: str) -> bool:
    """Return whether an API bind host is allowed for the local-only shell."""

    return _normalized_local_host(host) in set(LOCAL_API_ALLOWED_HOSTS)


def is_allowed_local_origin(origin: str) -> bool:
    """Return whether a browser origin is allowed by the local CORS policy."""

    if not origin or origin == "*":
        return False
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"}:
        return False
    return is_local_api_host(parsed.hostname or "")


def sanitize_allowed_origins(origins: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    """Keep only explicit localhost/loopback origins; wildcard CORS is never accepted."""

    candidates = tuple(origins) if origins is not None else DEFAULT_ALLOWED_ORIGINS
    sanitized = tuple(origin for origin in candidates if is_allowed_local_origin(str(origin)))
    return sanitized or DEFAULT_ALLOWED_ORIGINS


def remote_bind_override_state(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Describe the future non-local bind override without enabling it."""

    effective_env = env if env is not None else os.environ
    requested = bool(str(effective_env.get(API_REMOTE_BIND_OVERRIDE_ENV_VAR, "")).strip())
    return {
        "remote_bind_override_env_var": API_REMOTE_BIND_OVERRIDE_ENV_VAR,
        "remote_bind_override_requested": requested,
        "remote_bind_override_enabled": False,
        "remote_bind_override_status": "future_disabled_by_design",
    }


def validate_api_bind_host(*, host: str, port: int, env: dict[str, str] | None = None) -> CommandResult:
    """Validate that the local API is not bound to a non-local interface."""

    override = remote_bind_override_state(env)
    summary = {
        "host": host,
        "port": port,
        "allowed_hosts": sorted(LOCAL_API_ALLOWED_HOSTS),
        "server_started": False,
        "api_implemented": True,
        "api_security_implemented": True,
        "local_bind_required": True,
        "non_local_bind_allowed": False,
        "created_by": "POST-H-014-D",
        **override,
    }
    if is_local_api_host(host):
        return CommandResult(
            command="api serve host validation",
            ok=True,
            exit_code=ExitCode.PASS,
            message="API host is local and allowed.",
            data={"summary": summary},
            findings=[Finding("API_LOCAL_BIND_ALLOWED", "API host is restricted to localhost/loopback.", Severity.INFO, metadata={"host": host})],
        )
    return CommandResult(
        command="api serve",
        ok=False,
        exit_code=ExitCode.BLOCK,
        message="Secured API local shell refuses non-local bind hosts.",
        data={"summary": summary},
        findings=[
            Finding(
                id="API_HOST_NOT_LOCALHOST_BLOCK",
                message="Refusing to bind secured local API to a non-localhost host. Non-local override remains future-disabled by design.",
                severity=Severity.BLOCK,
                metadata={"host": host, **override},
            )
        ],
    )


def resolve_api_security_config(
    *,
    token: str | None = None,
    allowed_origins: tuple[str, ...] | list[str] | None = None,
    env: dict[str, str] | None = None,
) -> ApiSecurityConfig:
    effective_env = env if env is not None else os.environ
    if token:
        resolved_token = token
        source = "explicit"
    elif effective_env.get(API_TOKEN_ENV_VAR):
        resolved_token = str(effective_env[API_TOKEN_ENV_VAR])
        source = "env"
    else:
        resolved_token = generate_api_token()
        source = "generated-ephemeral"

    origins = sanitize_allowed_origins(allowed_origins)
    return ApiSecurityConfig(token=resolved_token, token_source=source, allowed_origins=origins)


def extract_bearer_token(value: str | None) -> str | None:
    if not value:
        return None
    prefix = "Bearer "
    if value.startswith(prefix):
        return value[len(prefix) :].strip()
    return None


def extract_request_token(headers: Any) -> str | None:
    header_value = headers.get(API_TOKEN_HEADER) if headers is not None else None
    if header_value:
        return str(header_value)
    return extract_bearer_token(headers.get(AUTHORIZATION_HEADER) if headers is not None else None)


def is_public_api_path(path: str, *, method: str = "GET", config: ApiSecurityConfig | None = None) -> bool:
    if method.upper() == "OPTIONS":
        return True
    public_paths = (config.public_paths if config else PUBLIC_API_PATHS)
    return path in public_paths


def build_security_error_response(*, status_code: int, message: str, finding_id: str, operation: str = "api.security") -> tuple[dict[str, Any], int]:
    return api_error_response(
        operation=operation,
        message=message,
        finding_id=finding_id,
        severity=Severity.BLOCK,
        status_hint=status_code,
        metadata={"token_redacted": True},
    )


def _token_ascii_bytes(token: str | None) -> bytes | None:
    """Return a bounded visible-ASCII token representation.

    HTTP bearer tokens are opaque, but DevPilot generates URL-safe ASCII
    values. Rejecting malformed values before constant-time comparison prevents
    ``secrets.compare_digest`` from raising ``TypeError`` for non-ASCII
    strings. The helper never normalizes or repairs a credential.
    """

    if not isinstance(token, str) or not token or len(token) > API_TOKEN_MAX_LENGTH:
        return None
    if any(ord(character) < 0x21 or ord(character) > 0x7E for character in token):
        return None
    return token.encode("ascii")


def validate_api_token(config: ApiSecurityConfig, supplied_token: str | None) -> tuple[bool, str | None]:
    if not config.token_required:
        return True, None
    if not supplied_token:
        return False, "API_TOKEN_MISSING_BLOCK"

    expected = _token_ascii_bytes(config.token)
    supplied = _token_ascii_bytes(supplied_token)
    if expected is None or supplied is None:
        return False, "API_TOKEN_INVALID_BLOCK"
    if not secrets.compare_digest(expected, supplied):
        return False, "API_TOKEN_INVALID_BLOCK"
    return True, None


def evaluate_api_policy(root: Path, route_policy: ApiRoutePolicy) -> CommandResult:
    return PolicyEngine(root).evaluate(
        PolicyRequest(
            action=route_policy.action,
            path=route_policy.path_subject,
            external_api=route_policy.external_api,
            dry_run=True,
            metadata={
                "component": "LocalAPI",
                "api_operation": route_policy.operation,
                "api_sensitivity": route_policy.sensitivity,
                "policy_binding": True,
            },
            subject=route_policy.operation,
        )
    )



def api_security_posture_summary(*, root: Path, config: ApiSecurityConfig, routes_total: int, policy_bound_routes_total: int) -> dict[str, Any]:
    """Return a redacted local API/UI security posture summary for operators."""

    return {
        **config.to_safe_summary(),
        "created_by": "POST-H-014-D",
        "root": str(root),
        "routes_total": routes_total,
        "policy_bound_routes_total": policy_bound_routes_total,
        "security_headers_total": len(SECURITY_HEADERS),
        "security_headers": sorted(SECURITY_HEADERS),
        "local_bind_required": True,
        "allowed_bind_hosts": sorted(LOCAL_API_ALLOWED_HOSTS),
        "non_local_bind_allowed": False,
        "remote_execution_enabled": False,
        "connector_write_enabled": False,
        "plugin_execution_enabled": False,
        "external_api_used": False,
        "network_used": False,
        "settings_secrets_redacted": True,
        "raw_secret_values_redacted": True,
        "stack_traces_redacted": True,
        "preliminary": True,
        **remote_bind_override_state(),
    }


def resolve_route_policy(method: str, path: str) -> ApiRoutePolicy | None:
    """Return route policy for exact or templated API path."""

    normalized = (method.upper(), path)
    if normalized in API_ROUTE_POLICIES:
        return API_ROUTE_POLICIES[normalized]
    if method.upper() == "POST" and path.startswith("/api/v1/settings/agent-execution/sessions/"):
        if path.endswith("/tool-intents"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/tool-intents"))
        if path.endswith("/handoff"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/handoff"))
        if path.endswith("/cancel"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/cancel"))
        if path.endswith("/kill"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/settings/agent-execution/sessions/{session_id}/kill"))
    if method.upper() == "POST" and path.startswith("/api/v1/story/code/implementation-proposals/") and path.endswith("/decision"):
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/implementation-proposals/{proposal_id}/decision"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/artifact-reviews/imports/") and path.endswith("/start"):
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-reviews/imports/{import_id}/start"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/artifact-reviews/documents/") and path.endswith("/start"):
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-reviews/documents/{document_id}/start"))
    if path.startswith("/api/v1/guided-sdlc/pre-code/stages/") and method.upper() == "POST":
        if path.endswith("/draft"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/draft"))
        if path.endswith("/review"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/review"))
        if path.endswith("/approval-request"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/approval-request"))
        if path.endswith("/apply"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/apply"))
        if path.endswith("/freeze"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/guided-sdlc/pre-code/stages/{stage_id}/freeze"))
    if path.startswith("/api/v1/story/git/commit-plans/"):
        if method.upper() == "GET" and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/git/commit-plans/{commit_plan_id}"))
        if method.upper() == "POST" and path.endswith("/stage-approval-request") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/git/commit-plans/{commit_plan_id}/stage-approval-request"))
        if method.upper() == "POST" and path.endswith("/stage") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/git/commit-plans/{commit_plan_id}/stage"))
    if path.startswith("/api/v1/story/git/stage-executions/") and method.upper() == "POST":
        if path.endswith("/commit-approval-request") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/git/stage-executions/{execution_id}/commit-approval-request"))
        if path.endswith("/commit") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/git/stage-executions/{execution_id}/commit"))
    if path.startswith("/api/v1/story/git/executions/") and method.upper() == "GET" and path.count("/") == 6:
        return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/git/executions/{execution_id}"))
    if path.startswith("/api/v1/story/code/sources/") and method.upper() == "GET" and path.count("/") == 6:
        return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/sources/{source_id}"))
    if path.startswith("/api/v1/story/code/agent-assist/proposals/"):
        if method.upper() == "GET" and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/agent-assist/proposals/{proposal_id}"))
        if method.upper() == "POST" and path.endswith("/decision"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/agent-assist/proposals/{proposal_id}/decision"))
    if path.startswith("/api/v1/story/code/change-plans/"):
        if method.upper() == "GET" and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/change-plans/{plan_id}"))
        if method.upper() == "POST" and path.endswith("/recheck") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-plans/{plan_id}/recheck"))
        if method.upper() == "POST" and path.endswith("/dry-run") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-plans/{plan_id}/dry-run"))
        if method.upper() == "POST" and path.endswith("/approval-request") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-plans/{plan_id}/approval-request"))
        if method.upper() == "POST" and path.endswith("/apply") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-plans/{plan_id}/apply"))
        if method.upper() == "POST" and path.endswith("/test-plan") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-plans/{plan_id}/test-plan"))
    if path.startswith("/api/v1/story/code/test-plans/"):
        if method.upper() == "GET" and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/test-plans/{test_plan_id}"))
        if method.upper() == "POST" and path.endswith("/decision") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/test-plans/{test_plan_id}/decision"))
        if path.endswith("/validation-jobs") and path.count("/") == 7:
            if method.upper() == "POST":
                return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/test-plans/{test_plan_id}/validation-jobs"))
            if method.upper() == "GET":
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/test-plans/{test_plan_id}/validation-jobs"))
    if path.startswith("/api/v1/story/code/validation-jobs/"):
        if method.upper() == "POST" and path.endswith("/start") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/validation-jobs/{job_id}/start"))
    if path.startswith("/api/v1/story/quality/reports/"):
        if method.upper() == "GET" and path.endswith("/remediations"):
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/quality/reports/{report_id}/remediations"))
        if method.upper() == "POST" and path.endswith("/remediations"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/quality/reports/{report_id}/remediations"))
        if method.upper() == "POST" and path.endswith("/waivers"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/quality/reports/{report_id}/waivers"))
        if method.upper() == "GET" and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/quality/reports/{report_id}"))
    if path.startswith("/api/v1/story/quality/waivers/") and method.upper() == "POST" and path.endswith("/decision"):
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/quality/waivers/{waiver_id}/decision"))
    if path.startswith("/api/v1/story/quality/remediations/") and method.upper() == "POST":
        if path.endswith("/retest-plan"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/quality/remediations/{trace_id}/retest-plan"))
        if path.endswith("/retest-complete"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/quality/remediations/{trace_id}/retest-complete"))
    if path.startswith("/api/v1/story/code/change-executions/"):
        if method.upper() == "GET" and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/change-executions/{execution_id}"))
        if method.upper() == "GET" and path.endswith("/apply-manifest") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/change-executions/{execution_id}/apply-manifest"))
        if method.upper() == "GET" and path.endswith("/rollback-evidence") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/change-executions/{execution_id}/rollback-evidence"))
        if method.upper() == "POST" and path.endswith("/rollback-approval-request") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-executions/{execution_id}/rollback-approval-request"))
        if method.upper() == "POST" and path.endswith("/rollback") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/change-executions/{execution_id}/rollback"))
    if path.startswith("/api/v1/story/code/drafts/"):
        if method.upper() == "GET" and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/story/code/drafts/{draft_id}"))
        if method.upper() == "POST" and path.endswith("/recheck") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/drafts/{draft_id}/recheck"))
        if method.upper() == "POST" and path.endswith("/discard") and path.count("/") == 7:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/story/code/drafts/{draft_id}/discard"))
    if path.startswith("/api/v1/workspace/artifact-reviews/"):
        if method.upper() == "GET" and path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/artifact-reviews/{review_id}"))
        if method.upper() == "POST" and path.endswith("/freeze"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-reviews/{review_id}/freeze"))
        if method.upper() == "POST" and path.endswith("/reconcile"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-reviews/{review_id}/reconcile"))
    if method.upper() == "GET" and path == "/api/v1/workspace/artifact-imports/recent":
        return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/artifact-imports/recent"))
    if method.upper() == "POST" and path in {"/api/v1/workspace/artifact-imports/preview", "/api/v1/workspace/artifact-imports/persist"}:
        return API_ROUTE_POLICIES.get((method.upper(), path))
    if method.upper() == "GET" and path.startswith("/api/v1/workspace/artifact-drafts/"):
        if path.endswith("/history") and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/artifact-drafts/{document_id}/history"))
        if path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/artifact-drafts/{document_id}"))
    if method.upper() == "GET":
        if path.startswith("/api/v1/workspace/edit-plans/") and path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/edit-plans/{plan_id}"))
        if path.startswith("/api/v1/workspace/edit-executions/") and path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/edit-executions/{execution_id}"))
        if path.startswith("/api/v1/workspace/validations/") and path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/validations/{job_id}"))
        if path.startswith("/api/v1/workspace/git/plans/") and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/git/plans/{plan_id}"))
        if path.startswith("/api/v1/workspace/git/executions/") and path.count("/") == 6:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/git/executions/{execution_id}"))
        if path.startswith("/api/v1/workspace/documents/"):
            if path == "/api/v1/workspace/documents/search":
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/documents/search"))
            if path.endswith("/metadata") and path.count("/") == 6:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/documents/{document_id}/metadata"))
            if path.endswith("/history") and path.count("/") == 6:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/documents/{document_id}/history"))
            if path.endswith("/diff") and path.count("/") == 6:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/documents/{document_id}/diff"))
            if path.endswith("/links") and path.count("/") == 6:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/documents/{document_id}/links"))
            if path.count("/") == 5:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/documents/{document_id}"))
        if path.startswith("/api/v1/approvals/") and path.count("/") == 4:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/approvals/{approval_id}"))
        if path.startswith("/api/v1/reports/") and path.count("/") == 4:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/reports/{report_id}"))
        if path.startswith("/api/v1/traces/") and path.count("/") == 4:
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/traces/{trace_id}"))
        if path.startswith("/api/v1/jobs/"):
            if path.endswith("/logs") and path.count("/") == 5:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/jobs/{job_id}/logs"))
            if path.count("/") == 4:
                return API_ROUTE_POLICIES.get(("GET", "/api/v1/jobs/{job_id}"))
    if path.startswith("/api/v1/workspace/artifact-assist/"):
        parts = [part for part in path.split("/") if part]
        if method.upper() == "POST" and len(parts) == 7 and parts[4] == "documents" and parts[6] == "plan":
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-assist/documents/{document_id}/plan"))
        if method.upper() == "POST" and len(parts) == 7 and parts[4] == "plans" and parts[6] == "run":
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-assist/plans/{plan_id}/run"))
        if method.upper() == "POST" and len(parts) == 7 and parts[4] == "proposals" and parts[6] == "decision":
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-assist/proposals/{proposal_id}/decision"))
        if method.upper() == "GET" and len(parts) == 6 and parts[4] == "proposals":
            return API_ROUTE_POLICIES.get(("GET", "/api/v1/workspace/artifact-assist/proposals/{proposal_id}"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/artifact-drafts/") and path.count("/") == 6:
        if path.endswith("/save"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-drafts/{document_id}/save"))
        if path.endswith("/discard"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-drafts/{document_id}/discard"))
        if path.endswith("/recover"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/artifact-drafts/{document_id}/recover"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/edit-plans/") and path.endswith("/recheck") and path.count("/") == 6:
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/edit-plans/{plan_id}/recheck"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/edit-plans/") and path.count("/") == 6:
        if path.endswith("/approval-request"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/edit-plans/{plan_id}/approval-request"))
        if path.endswith("/apply"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/edit-plans/{plan_id}/apply"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/edit-executions/") and path.count("/") == 6:
        if path.endswith("/rollback-approval-request"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/edit-executions/{execution_id}/rollback-approval-request"))
        if path.endswith("/rollback"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/edit-executions/{execution_id}/rollback"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/git/plans/") and path.count("/") == 7:
        if path.endswith("/stage-approval-request"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/git/plans/{plan_id}/stage-approval-request"))
        if path.endswith("/stage"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/git/plans/{plan_id}/stage"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/git/stage-executions/") and path.count("/") == 7:
        if path.endswith("/commit-approval-request"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/git/stage-executions/{execution_id}/commit-approval-request"))
        if path.endswith("/commit"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/git/stage-executions/{execution_id}/commit"))
    if method.upper() == "POST" and path.startswith("/api/v1/workspace/git/branches/") and path.count("/") == 7:
        if path.endswith("/approval-request"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/git/branches/{plan_id}/approval-request"))
        if path.endswith("/create"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/workspace/git/branches/{plan_id}/create"))
    if method.upper() == "POST" and path.startswith("/api/v1/jobs/") and path.count("/") == 5:
        if path.endswith("/cancel"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/jobs/{job_id}/cancel"))
        if path.endswith("/retry"):
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/jobs/{job_id}/retry"))
    if method.upper() == "POST" and path.startswith("/api/v1/quality/jobs/") and path.endswith("/execute") and path.count("/") == 6:
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/quality/jobs/{job_id}/execute"))
    if method.upper() == "POST" and path.startswith("/api/v1/ai/jobs/") and path.endswith("/execute") and path.count("/") == 6:
        return API_ROUTE_POLICIES.get(("POST", "/api/v1/ai/jobs/{job_id}/execute"))
    if method.upper() == "GET" and path.startswith("/api/v1/ai/jobs/") and path.endswith("/result") and path.count("/") == 6:
        return API_ROUTE_POLICIES.get(("GET", "/api/v1/ai/jobs/{job_id}/result"))
    if method.upper() == "POST" and path.startswith("/api/v1/approvals/"):
        if path.endswith("/approve") and path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/approvals/{approval_id}/approve"))
        if path.endswith("/deny") and path.count("/") == 5:
            return API_ROUTE_POLICIES.get(("POST", "/api/v1/approvals/{approval_id}/deny"))
    return None
