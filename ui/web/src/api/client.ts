import type { DevPilotFinding } from './types';
// UI route contract marker: ui.release-metadata
// UI route contract marker: ui.release-closure
// Contract marker: ui.release-package — GSDLC-11-B typed local release package UI/API boundary.
// Contract marker: ui.release-lifecycle — GSDLC-11-C typed local install/upgrade/rollback UI/API boundary.
// UI route contract: ui.release-readiness
// UI route contract markers: ui.quality; ui.story-code-workbench
import type { AgentRuntimeSettingsData, AgentExecutionSettingsData, RagContextSettingsData, AuthBootstrapStatus, AuthSessionContext, AuthSessionEnvelope, AuthSessionStatus, DevPilotApplicationResponse, GuidedSdlcProjectStatusResponseData, GuidedSdlcStepActionsResponseData, ModelGatewayEvaluationPayload, ModelGatewaySettingsData, OperatorDashboardResponseData } from './types';

export const DEFAULT_API_BASE = 'http://127.0.0.1:8787/api/v1';
export const TOKEN_STORAGE_KEY = 'devpilot.apiToken';
export const TOKEN_STORED_AT_KEY = 'devpilot.apiTokenStoredAt';
export const TOKEN_SESSION_TTL_MS = 8 * 60 * 60 * 1000;
export const PROJECT_JOURNEY_CONTEXT_KEY = 'devpilot.gsdlc03e.projectJourneyContext.v1';
export const APPROVAL_CENTER_ENTRY_HANDOFF_KEY = 'devpilot.gsdlc03e.approvalCenterEntryHandoff.v1';
export const APPROVAL_CENTER_ENTRY_HANDOFF_TTL_MS = 30 * 60 * 1000;
export const APPROVAL_CENTER_ARTIFACT_REVIEW_HANDOFF_KEY = 'devpilot.gsdlc04d.approvalCenterArtifactReviewHandoff.v1';
export const APPROVAL_CENTER_ARTIFACT_REVIEW_HANDOFF_TTL_MS = 30 * 60 * 1000;
export const PROJECT_ENTRY_RESUME_STATE_KEY = 'devpilot.gsdlc03e.projectEntryResumeState.v1';
export const PROJECT_ENTRY_RESUME_TTL_MS = 30 * 60 * 1000;
export const PROJECT_RECOVERY_INTENT_KEY = 'devpilot.gsdlc04e.projectRecoveryIntent.v1';
export const PROJECT_RECOVERY_INTENT_TTL_MS = 15 * 60 * 1000;
export const QUALITY_STORY_CONTEXT_KEY = 'devpilot.gsdlc10c.storyQualityContext.v1';
export const QUALITY_REMEDIATION_HANDOFF_KEY = 'devpilot.gsdlc10e.qualityRemediationHandoff.v1';

export interface QualityRemediationHandoff {
  source_report_id: string;
  remediation_trace_id: string;
  story_execution_id?: string;
  recorded_at_ms: number;
}

export interface QualityStoryContext {
  test_plan_id: string;
  test_plan_hash: string;
  story_execution_id?: string;
  story_id?: string;
  recorded_at_ms: number;
}

export function writeQualityStoryContext(context: Omit<QualityStoryContext, 'recorded_at_ms'>): void {
  try { sessionStorage.setItem(QUALITY_STORY_CONTEXT_KEY, JSON.stringify({ ...context, recorded_at_ms: Date.now() })); } catch {}
}

export function readQualityStoryContext(): QualityStoryContext | null {
  try { const raw=sessionStorage.getItem(QUALITY_STORY_CONTEXT_KEY); if(!raw)return null; const value=JSON.parse(raw) as QualityStoryContext; return value?.test_plan_id && value?.test_plan_hash ? value : null; } catch { return null; }
}

export function clearQualityStoryContext(): void { try { sessionStorage.removeItem(QUALITY_STORY_CONTEXT_KEY); } catch {} }

export function writeQualityRemediationHandoff(value: Omit<QualityRemediationHandoff, 'recorded_at_ms'>): void {
  try { sessionStorage.setItem(QUALITY_REMEDIATION_HANDOFF_KEY, JSON.stringify({ ...value, recorded_at_ms: Date.now() })); } catch {}
}

export function readQualityRemediationHandoff(): QualityRemediationHandoff | null {
  try { const raw=sessionStorage.getItem(QUALITY_REMEDIATION_HANDOFF_KEY); if(!raw)return null; const value=JSON.parse(raw) as QualityRemediationHandoff; return value?.source_report_id && value?.remediation_trace_id ? value : null; } catch { return null; }
}

export function clearQualityRemediationHandoff(): void { try { sessionStorage.removeItem(QUALITY_REMEDIATION_HANDOFF_KEY); } catch {} }

export type ProjectJourneyPhase = 'entry' | 'project';
export type ProjectEntryMode = 'CREATE_NEW' | 'OPEN_EXISTING' | 'IMPORT_GIT';

export interface ProjectJourneyContext {
  phase: ProjectJourneyPhase;
  entry_mode?: ProjectEntryMode;
  project_id?: string;
  target_root?: string;
  activated_at?: string;
}

export interface ProjectRecoveryIntent {
  kind: 'server-active';
  target_path: '/workspace/documents';
  execution_id: string;
  document_id: string;
  created_at_ms: number;
  expires_at_ms: number;
}

export interface ProjectEntryResumeState {
  phase: 'entry';
  entry_mode: ProjectEntryMode;
  actor_id: string;
  session_created_at: string;
  intake: Record<string, unknown>;
  dry_run: Record<string, unknown>;
  bootstrap_plan: Record<string, unknown>;
  plan_hash: string;
  preimage_hash: string;
  approval_id?: string;
  created_at_ms: number;
  updated_at_ms: number;
  expires_at_ms: number;
}

interface ApprovalCenterEntryHandoff {
  phase: 'entry';
  entry_mode: ProjectEntryMode;
  approval_id: string;
  actor_id: string;
  session_created_at: string;
  created_at_ms: number;
  expires_at_ms: number;
}

interface ApprovalCenterArtifactReviewHandoff {
  phase: 'project';
  handoff_kind: 'artifact-review';
  approval_id: string;
  actor_id: string;
  session_created_at: string;
  created_at_ms: number;
  expires_at_ms: number;
}
export const DEFAULT_REQUEST_TIMEOUT_MS = 8000;
export const PROTECTED_WARMUP_TIMEOUT_MS = 15000;
export const REPORTS_REQUEST_TIMEOUT_MS = 15000;
export const READINESS_REQUEST_TIMEOUT_MS = 30000;
export const PROVIDER_SETTINGS_READ_TIMEOUT_MS = 45000;
export const ACTION_DRY_RUN_TIMEOUT_MS = 60000;
export const PROJECT_ENTRY_PROBE_TIMEOUT_SECONDS = 8.0;
export const PROJECT_ENTRY_PLANNING_TIMEOUT_MS = 90000;
export const PROJECT_ENTRY_EXECUTION_TIMEOUT_MS = 240000;
export const APPROVAL_CENTER_READ_TIMEOUT_MS = 30000;
export const APPROVAL_CENTER_DECISION_TIMEOUT_MS = 30000;
export const MAX_REQUEST_TIMEOUT_MS = PROJECT_ENTRY_EXECUTION_TIMEOUT_MS;
export const PROVIDER_PLAN_TIMEOUT_MS = 60000;
// Compatibility alias retained for older static contracts. New code must use the operation-specific constants above.
export const EXPENSIVE_REQUEST_TIMEOUT_MS = READINESS_REQUEST_TIMEOUT_MS;
export const TRANSIENT_NETWORK_RETRY_DELAYS_MS = [500, 1000] as const;

export class DevPilotApiError extends Error {
  readonly status: number;
  readonly payload: unknown;
  readonly endpoint: string;
  readonly durationMs: number;

  get findings(): DevPilotFinding[] {
    if (!this.payload || typeof this.payload !== 'object') return [];
    const rows = (this.payload as { findings?: unknown }).findings;
    return Array.isArray(rows) ? rows.filter((row): row is DevPilotFinding =>
      !!row && typeof row === 'object' && typeof row.id === 'string' &&
      typeof row.message === 'string' && typeof row.severity === 'string') : [];
  }


  constructor(message: string, status: number, payload: unknown, endpoint = '', durationMs = 0) {
    super(message);
    this.name = 'DevPilotApiError';
    this.status = status;
    this.payload = payload;
    this.endpoint = endpoint;
    this.durationMs = durationMs;
  }
}

export interface DevPilotApiClientOptions {
  baseUrl?: string;
  token?: string;
  requestTimeoutMs?: number;
}

interface RequestPolicy {
  timeoutMs?: number;
  retryNetworkErrors?: boolean;
  retryDelaysMs?: readonly number[];
}

export class DevPilotApiClient {
  async authoringOperation(action:string,operation:Record<string,unknown>={},binding='',stageId='product-vision'):Promise<DevPilotApplicationResponse> {
    return this.post(`/guided-sdlc/pre-code/stages/${encodeURIComponent(stageId)}/draft`,{mode:'IE_E',content:'',e_action:action,e_operation:operation,e_binding:binding},action==='reevaluate_same_raw'?{timeoutMs:1300000}:{});
  }
  async registeredWorkspaces(): Promise<{ok:boolean;data:{epoch:number;active_workspace_id?:string;workspaces:{workspace_id:string;name:string}[]}}> {
    return this.get('/project-entry/workspaces');
  }
  async activateWorkspace(workspace_id:string,expected_epoch:number):Promise<DevPilotApplicationResponse> {
    return this.post('/project-entry/workspaces/activate',{workspace_id,expected_epoch});
  }
  readonly baseUrl: string;
  readonly token: string;
  readonly requestTimeoutMs: number;

  constructor(options: DevPilotApiClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? DEFAULT_API_BASE).replace(/\/$/, '');
    this.token = options.token ?? readStoredToken();
    this.requestTimeoutMs = normalizeTimeout(options.requestTimeoutMs);
  }


  async authBootstrapStatus(): Promise<AuthBootstrapStatus> {
    return this.authJson<AuthBootstrapStatus>('/auth/bootstrap/status', { method: 'GET' });
  }

  async authSessionStatus(): Promise<AuthSessionStatus> {
    return this.authJson<AuthSessionStatus>('/auth/session/status', { method: 'GET' });
  }

  async authSession(): Promise<AuthSessionEnvelope> {
    return this.authJson<AuthSessionEnvelope>('/auth/session', { method: 'GET' });
  }

  async authBootstrapOwner(payload: { username: string; display_name: string; password: string }): Promise<AuthSessionEnvelope> {
    return this.authJson<AuthSessionEnvelope>('/auth/bootstrap/owner', { method: 'POST', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' } });
  }

  async authLogin(payload: { username: string; password: string }): Promise<AuthSessionEnvelope> {
    return this.authJson<AuthSessionEnvelope>('/auth/login', { method: 'POST', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' } });
  }

  async authLogout(): Promise<{ ok: boolean; revoked: boolean; reason?: string }> {
    return this.authJson('/auth/logout', { method: 'POST', body: '{}' });
  }

  async authRevokeCurrent(): Promise<{ ok: boolean; revoked: boolean }> {
    return this.authJson('/auth/session/revoke', { method: 'POST', body: '{}' });
  }

  async health(): Promise<DevPilotApplicationResponse> {
    return this.get('/health', { timeoutMs: 5000, retryNetworkErrors: true });
  }

  async protectedWarmup(): Promise<DevPilotApplicationResponse> {
    return this.get('/workspace/status', {
      timeoutMs: PROTECTED_WARMUP_TIMEOUT_MS,
      retryNetworkErrors: true,
    });
  }

  async workspaceStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/workspace/status', { retryNetworkErrors: true });
  }

  async applicationContract(): Promise<DevPilotApplicationResponse> {
    return this.get('/application/contract', { retryNetworkErrors: true });
  }

  async standardsStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/standards/status', { retryNetworkErrors: true });
  }

  async miasiStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/miasi/status', { retryNetworkErrors: true });
  }

  async readiness(strict = true): Promise<DevPilotApplicationResponse> {
    return this.post('/validation/readiness', {
      operation: 'validation.readiness',
      payload: { strict },
      dry_run: true,
    }, {
      timeoutMs: READINESS_REQUEST_TIMEOUT_MS,
      retryNetworkErrors: true,
    });
  }

  async listReports(filters: { limit?: number; offset?: number; severity?: string; status?: string; command?: string; query?: string; scope?: string } = {}): Promise<DevPilotApplicationResponse> {
    return this.get(`/reports${this.query(filters)}`, {
      timeoutMs: REPORTS_REQUEST_TIMEOUT_MS,
      retryNetworkErrors: true,
    });
  }

  async readReport(reportId: string, format = 'json'): Promise<DevPilotApplicationResponse> {
    return this.get(`/reports/${encodeURIComponent(reportId)}${this.query({ format })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async listTraces(limit = 20, scope = 'active'): Promise<DevPilotApplicationResponse> {
    return this.get(`/traces${this.query({ limit, scope })}`);
  }

  async inspectTrace(traceId: string, limit = 100, scope = 'active'): Promise<DevPilotApplicationResponse> {
    return this.get(`/traces/${encodeURIComponent(traceId)}${this.query({ limit, scope })}`);
  }

  async metricsSummary(scope = 'active'): Promise<DevPilotApplicationResponse> {
    return this.get(`/metrics/summary${this.query({ scope })}`);
  }

  async portfolioStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/portfolio/status', { retryNetworkErrors: true });
  }

  async projectStatus(filters: { workspace_id?: string; expected_state_fingerprint?: string } = {}): Promise<DevPilotApplicationResponse<GuidedSdlcProjectStatusResponseData>> {
    return this.get(`/guided-sdlc/status${this.query(filters)}`, { retryNetworkErrors: true }) as unknown as Promise<DevPilotApplicationResponse<GuidedSdlcProjectStatusResponseData>>;
  }

  async projectStatusSessionRecovery(workspaceId?: string): Promise<DevPilotApplicationResponse<GuidedSdlcProjectStatusResponseData>> {
    const path = `/guided-sdlc/status${this.query({ workspace_id: workspaceId })}`;
    return this.authJson<DevPilotApplicationResponse<GuidedSdlcProjectStatusResponseData>>(path, { method: 'GET' });
  }

  async stepActions(filters: { workspace_id?: string; expected_state_fingerprint?: string } = {}): Promise<DevPilotApplicationResponse<GuidedSdlcStepActionsResponseData>> {
    return this.get(`/guided-sdlc/step-actions${this.query(filters)}`, { retryNetworkErrors: true }) as unknown as Promise<DevPilotApplicationResponse<GuidedSdlcStepActionsResponseData>>;
  }

  async preCodeStatus(): Promise<DevPilotApplicationResponse<import('./types').PreCodeWizardResponseData>> {
    return this.get('/guided-sdlc/pre-code', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').PreCodeWizardResponseData>>;
  }

  async preCodeDraft(stageId: string, payload: { draft_action?:'save'|'abandon';expected_candidate?:Record<string,unknown>; mode: 'MANUAL' | 'IMPORT' | 'DEVPL_MOCK' | 'LOCAL_MODEL' | 'IE_D' | 'IE_E'; content: string; e_binding?: string; e_action?: "generate" | "review" | "configure" | "reconfigure" | "transfer"; e_policy?: Record<string,unknown>; e_operation?:Record<string,unknown>; e_expected_sha256?: string; d_action?: 'generate' | 'cancel' | 'recover' | 'review_fixture' | 'request_approval' | 'approve_plan' | 'apply_plan' | 'freeze_plan' | 'plan_successor'; d_expected_sha256?: string; d_plan_hash?: string | null; d_approval_id?: string | null; d_execution_id?: string | null; d_job_id?: string; d_expected_revision?: number; model?: string; semantic_model?: import('./types').PreCodeSemanticModel | null; regenerate?: boolean }): Promise<DevPilotApplicationResponse> {
    // Allow CPU-only Ollama extra bounded time for longer dependent documents.
    // Backend ends first; the UI must leave time to receive the governed result.
    // Architecture C07: backend bounds each unit at 200s; keep 25s transport
    // margin and stay below the shared 240s hard cap, without auto-retry.
    const localBudgetMs = stageId === 'scope' ? 495000 : stageId === 'requirements' ? 555000 : stageId === 'architecture' ? 225000 : 225000;
    return this.post(`/guided-sdlc/pre-code/stages/${encodeURIComponent(stageId)}/draft`, payload, { timeoutMs: payload.mode === 'IE_E' ? 1300000 : payload.mode === 'IE_D' ? 120000 : payload.mode === 'LOCAL_MODEL' && !payload.content.trim() ? localBudgetMs : READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeReview(stageId: string, expected?:Record<string,unknown>): Promise<DevPilotApplicationResponse> {
    return this.post(`/guided-sdlc/pre-code/stages/${encodeURIComponent(stageId)}/review`, expected?{expected_candidate:expected}:{}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeApprovalRequest(stageId: string, reason = 'Approve governed pre-code artifact apply.'): Promise<DevPilotApplicationResponse> {
    return this.post(`/guided-sdlc/pre-code/stages/${encodeURIComponent(stageId)}/approval-request`, { reason }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeApply(stageId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/guided-sdlc/pre-code/stages/${encodeURIComponent(stageId)}/apply`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeFreeze(stageId: string, payload: { review_id: string; execution_id: string }): Promise<DevPilotApplicationResponse<import('./types').PreCodeWizardResponseData>> {
    return this.post(`/guided-sdlc/pre-code/stages/${encodeURIComponent(stageId)}/freeze`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').PreCodeWizardResponseData>>;
  }

  async preCodeArchitectureAdrsPrepare(): Promise<DevPilotApplicationResponse> {
    return this.post('/guided-sdlc/pre-code/architecture-adrs/prepare', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeTechnologyAction(payload: { action: 'generate_options' | 'owner_revise_options' | 'select_option' | 'generate_adr' | 'owner_revise_adr' | 'reconcile' | 'export_handoff' | 'adr_not_applicable'; option_id?: string; model?: string; successor?: boolean; content?: string; expected_sha256?: string; generation_epoch?: string; artifact_kind?: 'architecture'|'technology_options'|'adr' }): Promise<DevPilotApplicationResponse> {
    // A real Ollama inference is deliberately one request with no automatic retry.
    const remoteInference = payload.action === 'generate_options' || payload.action === 'generate_adr';
    return this.post('/guided-sdlc/pre-code/technology-action', payload, { timeoutMs: remoteInference ? 450000 : READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeArchitectureAdrsApprovalRequest(reason = 'Approve standalone ADR materialization from frozen Architecture.'): Promise<DevPilotApplicationResponse> {
    return this.post('/guided-sdlc/pre-code/architecture-adrs/approval-request', { reason }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeArchitectureAdrsApply(): Promise<DevPilotApplicationResponse> {
    return this.post('/guided-sdlc/pre-code/architecture-adrs/apply', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async preCodeMiasiApplicability(payload: { declared_ai_usage: boolean; capabilities?: string[]; risk_level?: 'low' | 'medium' | 'medium_high' | 'high' | 'critical'; evidence_refs?: string[] }): Promise<DevPilotApplicationResponse<import('./types').PreCodeWizardResponseData>> {
    return this.post('/guided-sdlc/pre-code/miasi/applicability', { capabilities: [], risk_level: 'low', evidence_refs: [], ...payload }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').PreCodeWizardResponseData>>;
  }

  async preCodeReadiness(): Promise<DevPilotApplicationResponse<{ readiness: import('./types').PreCodeReadiness }>> {
    return this.get('/guided-sdlc/pre-code/readiness', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<{ readiness: import('./types').PreCodeReadiness }>>;
  }



  async planningAuthoringStatus(): Promise<DevPilotApplicationResponse<import('./types').PlanningAuthoringResponseData>> {
    return this.get('/planning/authoring-context', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').PlanningAuthoringResponseData>>;
  }

  async roadmapGenerate(): Promise<DevPilotApplicationResponse<Record<string, unknown>>> {
    return this.post('/planning/roadmap/generate', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<Record<string, unknown>>>;
  }

  async backlogDerive(): Promise<DevPilotApplicationResponse<Record<string, unknown>>> {
    return this.post('/planning/backlog/derive', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<Record<string, unknown>>>;
  }

  async sprintDerive(capacityLimit = 8): Promise<DevPilotApplicationResponse<Record<string, unknown>>> {
    return this.post('/planning/sprint/derive', { capacity_limit: capacityLimit }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<Record<string, unknown>>>;
  }

  async roadmapStatus(): Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>> {
    return this.get('/planning/roadmap', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>>;
  }

  async roadmapPropose(payload: import('./types').RoadmapProposalRequest): Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>> {
    return this.post('/planning/roadmap/proposals', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>>;
  }

  async roadmapReview(): Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>> {
    return this.post('/planning/roadmap/review', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>>;
  }

  async roadmapApprove(): Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>> {
    return this.post('/planning/roadmap/approve', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>>;
  }

  async roadmapFreeze(): Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>> {
    return this.post('/planning/roadmap/freeze', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').RoadmapWorkbenchResponseData>>;
  }


  async backlogStatus(): Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>> { return this.get('/planning/backlog', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>>; }
  async backlogPropose(payload: import('./types').BacklogProposalRequest): Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>> { return this.post('/planning/backlog/proposals', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>>; }
  async backlogReview(): Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>> { return this.post('/planning/backlog/review', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>>; }
  async backlogApprove(): Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>> { return this.post('/planning/backlog/approve', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>>; }
  async backlogFreeze(): Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>> { return this.post('/planning/backlog/freeze', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').BacklogWorkbenchResponseData>>; }
  async sprintStatus(): Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>> { return this.get('/planning/sprint', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>>; }
  async sprintPropose(payload: import('./types').SprintProposalRequest): Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>> { return this.post('/planning/sprint/proposals', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>>; }
  async sprintReview(): Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>> { return this.post('/planning/sprint/review', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>>; }
  async sprintApprove(): Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>> { return this.post('/planning/sprint/approve', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>>; }
  async sprintFreeze(): Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>> { return this.post('/planning/sprint/freeze', {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').SprintPlannerResponseData>>; }
  async planningClosure(): Promise<DevPilotApplicationResponse<import('./types').PlanningClosureResponseData>> { return this.get('/planning/closure', { retryNetworkErrors: true, timeoutMs: READINESS_REQUEST_TIMEOUT_MS }) as unknown as Promise<DevPilotApplicationResponse<import('./types').PlanningClosureResponseData>>; }

  async storyActivationStatus(): Promise<DevPilotApplicationResponse> { return this.get('/story/code/activation', { retryNetworkErrors: true }); }
  async storyActivationPrepare(storyId:string): Promise<DevPilotApplicationResponse> { return this.post('/story/code/activation/prepare', {story_id:storyId}); }
  async storyActivationStart(expectedStateSha256:string): Promise<DevPilotApplicationResponse> { return this.post('/story/code/activation/start', {expected_state_sha256:expectedStateSha256}); }
  async storyCodeStatus(): Promise<DevPilotApplicationResponse> { return this.get('/story/code/status', { retryNetworkErrors: true }); }
  async storyCodeSources(): Promise<DevPilotApplicationResponse> { return this.get('/story/code/sources', { retryNetworkErrors: true }); }
  async storyCodeSource(sourceId: string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/sources/${encodeURIComponent(sourceId)}`); }
  async storyCodeDrafts(): Promise<DevPilotApplicationResponse> { return this.get('/story/code/drafts', { retryNetworkErrors: true }); }
  async storyCodeDraftSave(payload: { operation:'CREATE'|'EDIT'|'RENAME'; content:string; target_path:string; source_id:string|null; expected_source_sha256:string|null; expected_revision_sha256:string|null }): Promise<DevPilotApplicationResponse> { return this.post('/story/code/drafts', payload); }
  async storyCodeDraft(draftId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/drafts/${encodeURIComponent(draftId)}`); }
  async storyCodeDraftRecheck(draftId:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/drafts/${encodeURIComponent(draftId)}/recheck`, {}); }
  async storyCodeDraftDiscard(draftId:string, expectedRevisionSha256:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/drafts/${encodeURIComponent(draftId)}/discard`, {expected_revision_sha256:expectedRevisionSha256}); }

  async storySourceChangePlanCreate(draftIds:string[]): Promise<DevPilotApplicationResponse> { return this.post('/story/code/change-plans', {draft_ids:draftIds}); }
  async storySourceChangePlan(planId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/change-plans/${encodeURIComponent(planId)}`); }
  async storySourceChangePlanRecheck(planId:string, planHash:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-plans/${encodeURIComponent(planId)}/recheck`, {plan_hash:planHash}); }
  async storyTestPlanCreate(planId:string, planHash:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-plans/${encodeURIComponent(planId)}/test-plan`, {plan_hash:planHash}); }
  async storyTestPlan(testPlanId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/test-plans/${encodeURIComponent(testPlanId)}`); }
  async storyTestPlanDecision(testPlanId:string, payload:{test_plan_hash:string;decision:'APPROVE'|'REJECT'|'WAIVE';reason?:string|null;waived_test_ids?:string[];ttl_minutes?:number}): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/test-plans/${encodeURIComponent(testPlanId)}/decision`, payload); }
  async storySourceChangeDryRun(planId:string, planHash:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-plans/${encodeURIComponent(planId)}/dry-run`, {plan_hash:planHash}); }
  async storySourceChangeApplyApprovalRequest(planId:string, planHash:string, reason='Apply reviewed immutable SourceChangePlan.'): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-plans/${encodeURIComponent(planId)}/approval-request`, {plan_hash:planHash,reason,ttl_minutes:15}); }
  async storySourceChangeApply(planId:string, planHash:string, approvalId:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-plans/${encodeURIComponent(planId)}/apply`, {plan_hash:planHash,approval_id:approvalId}); }
  async storySourceChangeExecution(executionId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/change-executions/${encodeURIComponent(executionId)}`); }
  async storySourceChangeRollbackApprovalRequest(executionId:string, reason='Rollback reviewed source change execution.'): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-executions/${encodeURIComponent(executionId)}/rollback-approval-request`, {reason,ttl_minutes:15}); }
  async storySourceChangeRollback(executionId:string, approvalId:string): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/change-executions/${encodeURIComponent(executionId)}/rollback`, {approval_id:approvalId}); }
  async storySourceChangeApplyManifest(executionId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/change-executions/${encodeURIComponent(executionId)}/apply-manifest`); }
  async storySourceChangeRollbackEvidence(executionId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/change-executions/${encodeURIComponent(executionId)}/rollback-evidence`); }
  async storyImplementationProposalCreate(): Promise<DevPilotApplicationResponse> { return this.post('/story/code/implementation-proposals', {}); }
  async storyImplementationProposalDecision(proposalId:string, proposalSha256:string, decision:'ACCEPT'|'REJECT'): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/implementation-proposals/${encodeURIComponent(proposalId)}/decision`, {proposal_sha256:proposalSha256,decision}); }
  async storyAgentProposalCreate(payload:{agent_type:'coding'|'test';mode:'mock'|'fake-local';instruction:string;source_id:string|null}): Promise<DevPilotApplicationResponse> { return this.post('/story/code/agent-assist/proposals', payload); }
  async storyAgentProposal(proposalId:string): Promise<DevPilotApplicationResponse> { return this.get(`/story/code/agent-assist/proposals/${encodeURIComponent(proposalId)}`); }
  async storyAgentProposalDecision(proposalId:string, proposalSha256:string, decision:'ACCEPT'|'REJECT'): Promise<DevPilotApplicationResponse> { return this.post(`/story/code/agent-assist/proposals/${encodeURIComponent(proposalId)}/decision`, {proposal_sha256:proposalSha256,decision}); }

  async projectEntryDryRun(payload: { intake: Record<string, unknown>; timeout_seconds?: number }): Promise<DevPilotApplicationResponse> {
    return this.post('/project-entry/dry-run', { intake: payload.intake, timeout_seconds: payload.timeout_seconds ?? PROJECT_ENTRY_PROBE_TIMEOUT_SECONDS }, { timeoutMs: PROJECT_ENTRY_PLANNING_TIMEOUT_MS });
  }

  async projectEntryRevalidate(payload: { intake: Record<string, unknown>; expected_plan_hash: string; expected_preimage_hash: string; timeout_seconds?: number }): Promise<DevPilotApplicationResponse> {
    return this.post('/project-entry/revalidate', { ...payload, timeout_seconds: payload.timeout_seconds ?? PROJECT_ENTRY_PROBE_TIMEOUT_SECONDS }, { timeoutMs: PROJECT_ENTRY_PLANNING_TIMEOUT_MS });
  }

  async projectEntryRequestExecutionApproval(payload: { intake: Record<string, unknown>; expected_plan_hash: string; expected_preimage_hash: string; reason?: string; ttl_minutes?: number; timeout_seconds?: number }): Promise<DevPilotApplicationResponse> {
    return this.post('/project-entry/execution-approval-request', { ...payload, reason: payload.reason ?? 'Execute reviewed GSDLC-03-D bootstrap plan.', ttl_minutes: payload.ttl_minutes ?? 30, timeout_seconds: payload.timeout_seconds ?? PROJECT_ENTRY_PROBE_TIMEOUT_SECONDS }, { timeoutMs: PROJECT_ENTRY_PLANNING_TIMEOUT_MS });
  }

  async projectEntryExecute(payload: { intake: Record<string, unknown>; expected_plan_hash: string; expected_preimage_hash: string; approval_id: string; dependency_mode?: string; fault_stage?: string; timeout_seconds?: number }): Promise<DevPilotApplicationResponse> {
    try {
      return await this.post(
        '/project-entry/execute',
        { ...payload, dependency_mode: payload.dependency_mode ?? 'defer-network', timeout_seconds: payload.timeout_seconds ?? PROJECT_ENTRY_PROBE_TIMEOUT_SECONDS },
        { timeoutMs: PROJECT_ENTRY_EXECUTION_TIMEOUT_MS },
      );
    } catch (error) {
      if (error instanceof DevPilotApiError && error.status === 408) {
        throw new DevPilotApiError(
          'La ejecución excedió el presupuesto UI. El estado server-side es incierto: no vuelvas a ejecutar hasta reconciliar el workspace.',
          408,
          { state: 'execution_unknown', action: 'reconcile_before_retry', timeout_ms: PROJECT_ENTRY_EXECUTION_TIMEOUT_MS },
          '/project-entry/execute',
          error.durationMs,
        );
      }
      throw error;
    }
  }

  async authCapabilities(workspaceId = 'devpilot-local'): Promise<DevPilotApplicationResponse> {
    return this.get(`/auth/capabilities${this.query({ workspace_id: workspaceId })}`, { retryNetworkErrors: true });
  }

  async listApprovals(filters: { status?: string; limit?: number } = {}): Promise<DevPilotApplicationResponse> {
    return this.get(`/approvals${this.query(filters)}`, { timeoutMs: APPROVAL_CENTER_READ_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async showApproval(approvalId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/approvals/${encodeURIComponent(approvalId)}`, { timeoutMs: APPROVAL_CENTER_READ_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async requestApproval(payload: { tool_id: string; action: string; subject: string; actor?: string; reason: string; scope?: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    return this.post('/approvals/request', payload, { timeoutMs: APPROVAL_CENTER_DECISION_TIMEOUT_MS });
  }

  async decideApproval(approvalId: string, decision: 'approve' | 'deny', payload: { actor?: string; reason: string }): Promise<DevPilotApplicationResponse> {
    // Authenticated human-session is the only approval authority. `actor` is a
    // deprecated compatibility hint and must never be transported by current UI.
    return this.post(`/approvals/${encodeURIComponent(approvalId)}/${decision}`, { reason: payload.reason }, { timeoutMs: APPROVAL_CENTER_DECISION_TIMEOUT_MS });
  }

  async runDryRunAction(payload: { action_id: string; target?: string; goal?: string; strict?: boolean; include_code_review?: boolean }): Promise<DevPilotApplicationResponse> {
    return this.post('/actions/dry-run', payload, {
      timeoutMs: ACTION_DRY_RUN_TIMEOUT_MS,
    });
  }

  // R01-11: session/cookie + CSRF path. Never authorize writes via API token only.
  async persistentSettingsEffective(key: string, scope: string, scopeId: string, workspaceId?: string, projectId?: string): Promise<DevPilotApplicationResponse> {
    return this.authJson<DevPilotApplicationResponse>(`/settings/persistent/effective${this.query({ key, scope, scope_id: scopeId, workspace_id: workspaceId, project_id: projectId })}`, { method: 'GET' });
  }

  async persistentSettingsPlan(payload: { scope: string; scope_id: string; key: string; value: string | number; expected_revision: number; workspace_id?: string }): Promise<DevPilotApplicationResponse> {
    return this.authJson<DevPilotApplicationResponse>('/settings/persistent/plan', { method: 'POST', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' } });
  }

  async persistentSettingsApply(payload: { scope: string; scope_id: string; key: string; value: string | number; expected_revision: number; workspace_id?: string; approve_write: true }): Promise<DevPilotApplicationResponse> {
    return this.authJson<DevPilotApplicationResponse>('/settings/persistent/apply', { method: 'POST', body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' } });
  }

  async settingsWorkspace(): Promise<DevPilotApplicationResponse> {
    return this.get('/settings/workspace', { retryNetworkErrors: true });
  }

  async settingsAgentRuntime(): Promise<DevPilotApplicationResponse<AgentRuntimeSettingsData>> {
    return this.get('/settings/agent-runtime', { timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async settingsRagContext(stepId = 'requirements'): Promise<DevPilotApplicationResponse<RagContextSettingsData>> {
    return this.get(`/settings/rag-context${this.query({ step_id: stepId })}`, { timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async settingsAgentExecution(): Promise<DevPilotApplicationResponse<AgentExecutionSettingsData>> {
    return this.get('/settings/agent-execution', { timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async settingsAgentEvals(): Promise<DevPilotApplicationResponse> {
    return this.get('/settings/agent-evals', { timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async createAgentExecutionSession(payload: { role_id: string; step_id: string; mode?: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/agent-execution/sessions', payload, { timeoutMs: PROVIDER_PLAN_TIMEOUT_MS });
  }

  async submitAgentToolIntent(sessionId: string, payload: Record<string, unknown>): Promise<DevPilotApplicationResponse> {
    return this.post(`/settings/agent-execution/sessions/${encodeURIComponent(sessionId)}/tool-intents`, payload, { timeoutMs: PROVIDER_PLAN_TIMEOUT_MS });
  }

  async handoffAgentExecution(sessionId: string, payload: { to_role_id: string; to_step_id: string; reason: string; human_checkpoint: boolean }): Promise<DevPilotApplicationResponse> {
    return this.post(`/settings/agent-execution/sessions/${encodeURIComponent(sessionId)}/handoff`, payload, { timeoutMs: PROVIDER_PLAN_TIMEOUT_MS });
  }

  async controlAgentExecution(sessionId: string, action: 'cancel' | 'kill', reason: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/settings/agent-execution/sessions/${encodeURIComponent(sessionId)}/${action}`, { reason }, { timeoutMs: PROVIDER_PLAN_TIMEOUT_MS });
  }

  async settingsModelGateway(previewInputTokens = 1200, previewOutputTokens = 300): Promise<DevPilotApplicationResponse<ModelGatewaySettingsData>> {
    return this.get(`/settings/model-gateway${this.query({ preview_input_tokens: previewInputTokens, preview_output_tokens: previewOutputTokens })}`, {
      timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS,
      retryNetworkErrors: true,
    });
  }

  async externalCatalogue():Promise<DevPilotApplicationResponse<{revision:number;bundle:Record<string,unknown>;configuration_options:Record<string,unknown>;technical_routes:{id:string;model_id:string;provider_id:string;canonical_model_id:string;model_version?:string|null}[];workspace_id?:string|null;authority_plan?:Record<string,unknown>|null;authority_plan_sha256?:string|null}>>{
    return this.get('/settings/model-gateway/external-catalogue',{timeoutMs:PROVIDER_SETTINGS_READ_TIMEOUT_MS});
  }
  async registerExternalCatalogue(payload:Record<string,unknown>):Promise<DevPilotApplicationResponse<Record<string,unknown>>>{
    return this.post('/settings/model-gateway/external-catalogue',payload,{timeoutMs:PROVIDER_SETTINGS_READ_TIMEOUT_MS});
  }

  async evaluateModelGateway(payload: ModelGatewayEvaluationPayload): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/model-gateway/evaluate', payload, {
      timeoutMs: PROVIDER_PLAN_TIMEOUT_MS,
    });
  }

  async providerEnablementStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/settings/providers/enablement', { timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS });
  }

  async disableExternalProvider(providerId: string, reason = 'Owner kill switch from ModelSettingsView'): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/providers/disable', { provider_id: providerId, reason }, { timeoutMs: PROVIDER_PLAN_TIMEOUT_MS });
  }

  async revokeExternalProvider(providerId: string, reason = 'Owner credential-reference revoke from ModelSettingsView'): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/providers/revoke', { provider_id: providerId, reason }, { timeoutMs: PROVIDER_PLAN_TIMEOUT_MS });
  }

  async lmstudioProductCandidate(payload: { case_id: string; model: string; request_id: string; execute: boolean }): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/lmstudio/product-definition/candidate', payload, { timeoutMs: 100000 });
  }

  async ollamaProductCandidate(payload: { case_id: string; model: string; request_id: string; execute: boolean }): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/ollama/product-definition/candidate', payload, { timeoutMs: 100000 });
  }

  // R02-06: owner-bound comparison, no approval/FROZEN authority.
  async pilotBComparisonStatus(stage: 'vision'|'scope'|'requirements'): Promise<DevPilotApplicationResponse> {
    return this.get(`/settings/pilot-b/comparison?stage=${encodeURIComponent(stage)}`);
  }

  async pilotBComparisonCandidate(payload: {stage:string;route:string;model:string;execute:boolean}): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/pilot-b/comparison/candidate',payload,{timeoutMs:100000});
  }

  async pilotBComparisonReview(payload: {stage:string;candidate_id:string;classification:string;reason:string;expected_input_sha256:string}): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/pilot-b/comparison/review',payload,{timeoutMs:20000});
  }

  async probeLocalModelReadiness(configuration?: Record<string, unknown>): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/local-model-readiness/probe', configuration ?? {}, { timeoutMs: 20000 });
  }

  async settingsProviders(): Promise<DevPilotApplicationResponse> {
    return this.get('/settings/providers', {
      timeoutMs: PROVIDER_SETTINGS_READ_TIMEOUT_MS,
      retryNetworkErrors: true,
    });
  }

  async settingsPolicy(): Promise<DevPilotApplicationResponse> {
    return this.get('/settings/policy', { retryNetworkErrors: true });
  }

  async securityPosture(): Promise<DevPilotApplicationResponse> {
    return this.get('/security/posture', { retryNetworkErrors: true });
  }

  async operatorDashboard(writeReport = false): Promise<DevPilotApplicationResponse<OperatorDashboardResponseData>> {
    return this.get(`/operator/dashboard${this.query({ write_report: writeReport })}`, { retryNetworkErrors: true });
  }

  async planProviderChange(payload: { provider_id: string; changes: Record<string, unknown>; actor?: string; reason?: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/settings/providers/plan', payload, {
      timeoutMs: PROVIDER_PLAN_TIMEOUT_MS,
    });
  }

  async listJobs(filters: { workspace_id?: string; capability_id?: string; status?: string; limit?: number; offset?: number } = {}): Promise<DevPilotApplicationResponse> {
    return this.get(`/jobs${this.query(filters)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async inspectJob(jobId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/jobs/${encodeURIComponent(jobId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async jobLogs(jobId: string, cursor = 0, limit = 100): Promise<DevPilotApplicationResponse> {
    return this.get(`/jobs/${encodeURIComponent(jobId)}/logs${this.query({ cursor, limit })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async cancelJob(jobId: string, payload: { actor: string; reason: string }): Promise<DevPilotApplicationResponse> {
    return this.post(`/jobs/${encodeURIComponent(jobId)}/cancel`, payload, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async retryJob(jobId: string, payload: { actor: string; reason: string }): Promise<DevPilotApplicationResponse> {
    return this.post(`/jobs/${encodeURIComponent(jobId)}/retry`, payload, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async createStoryValidationJobs(testPlanId: string, testPlanHash: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/code/test-plans/${encodeURIComponent(testPlanId)}/validation-jobs`, { test_plan_hash: testPlanHash }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async listStoryValidationJobs(testPlanId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/story/code/test-plans/${encodeURIComponent(testPlanId)}/validation-jobs`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async startStoryValidationJob(jobId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/code/validation-jobs/${encodeURIComponent(jobId)}/start`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityRecordFinding(payload: { test_plan_id: string; test_plan_hash: string; origin: 'review'|'security'|'traceability'|'policy'; severity: 'S0'|'S1'|'S2'|'S3'; message: string; source_ref?: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/story/quality/findings', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityEvaluate(testPlanId: string, testPlanHash: string): Promise<DevPilotApplicationResponse> {
    return this.post('/story/quality/evaluate', { test_plan_id: testPlanId, test_plan_hash: testPlanHash }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityReport(reportId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/story/quality/reports/${encodeURIComponent(reportId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityRequestWaiver(reportId: string, payload: { report_hash: string; finding_id: string; reason: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/quality/reports/${encodeURIComponent(reportId)}/waivers`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityDecideWaiver(waiverId: string, decision: 'APPROVE'|'REJECT'): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/quality/waivers/${encodeURIComponent(waiverId)}/decision`, { decision }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityPlanRemediation(reportId: string, payload: { report_hash: string; finding_id: string; mode: 'manual'|'agent'; instruction?: string; source_id?: string; agent_mode?: 'mock'|'fake-local' }): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/quality/reports/${encodeURIComponent(reportId)}/remediations`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityRemediations(reportId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/story/quality/reports/${encodeURIComponent(reportId)}/remediations`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityPlanRetest(traceId: string, newTestPlanId: string, newTestPlanHash: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/quality/remediations/${encodeURIComponent(traceId)}/retest-plan`, { new_test_plan_id: newTestPlanId, new_test_plan_hash: newTestPlanHash }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyQualityCompleteRetest(traceId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/quality/remediations/${encodeURIComponent(traceId)}/retest-complete`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async releaseReadiness(): Promise<DevPilotApplicationResponse<{ release_readiness: import('./types').ReleaseReadinessProjection; summary: { state: string; release_ready: boolean; blockers_total: number } }>> {
    return this.get('/release/readiness', { timeoutMs: READINESS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true }) as Promise<DevPilotApplicationResponse<{ release_readiness: import('./types').ReleaseReadinessProjection; summary: { state: string; release_ready: boolean; blockers_total: number } }>>;
  }

  async releasePackageStatus(): Promise<DevPilotApplicationResponse<{ release_package: import('./types').ReleasePackageResult | { state: string } }>> {
    return this.get('/release/package', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true }) as Promise<DevPilotApplicationResponse<{ release_package: import('./types').ReleasePackageResult | { state: string } }>>;
  }

  async releasePackagePlan(): Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleasePackagePlan }>> {
    return this.post('/release/package/plan', { dry_run: true }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleasePackagePlan }>>;
  }

  async releasePackageExecute(planId: string, planHash: string): Promise<DevPilotApplicationResponse<{ release_package: import('./types').ReleasePackageResult; reused: boolean }>> {
    return this.post('/release/package/execute', { plan_id: planId, plan_hash: planHash }, { timeoutMs: 300000 }) as Promise<DevPilotApplicationResponse<{ release_package: import('./types').ReleasePackageResult; reused: boolean }>>;
  }

  async releaseLifecycleStatus(): Promise<DevPilotApplicationResponse<import('./types').ReleaseLifecycleStatus>> {
    return this.get<import('./types').ReleaseLifecycleStatus>('/release/lifecycle', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async releaseLifecycleInstallPlan(): Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleaseLifecyclePlan }>> {
    return this.post('/release/lifecycle/install/plan', {}, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleaseLifecyclePlan }>>;
  }

  async releaseLifecycleInstallExecute(planId: string, planHash: string): Promise<DevPilotApplicationResponse<{ install: Record<string, unknown>; reused: boolean }>> {
    return this.post('/release/lifecycle/install/execute', { plan_id: planId, plan_hash: planHash }, { timeoutMs: 300000 }) as Promise<DevPilotApplicationResponse<{ install: Record<string, unknown>; reused: boolean }>>;
  }

  async releaseLifecycleUpgradePlan(): Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleaseLifecyclePlan }>> {
    return this.post('/release/lifecycle/upgrade/plan', {}, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleaseLifecyclePlan }>>;
  }

  async releaseLifecycleUpgradeExecute(planId: string, planHash: string): Promise<DevPilotApplicationResponse<{ upgrade: Record<string, unknown>; reused: boolean }>> {
    return this.post('/release/lifecycle/upgrade/execute', { plan_id: planId, plan_hash: planHash }, { timeoutMs: 300000 }) as Promise<DevPilotApplicationResponse<{ upgrade: Record<string, unknown>; reused: boolean }>>;
  }

  async releaseLifecycleRollbackPlan(): Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleaseLifecyclePlan }>> {
    return this.post('/release/lifecycle/rollback/plan', {}, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ plan: import('./types').ReleaseLifecyclePlan }>>;
  }

  async releaseLifecycleRollbackExecute(planId: string, planHash: string): Promise<DevPilotApplicationResponse<{ rollback: Record<string, unknown>; reused: boolean }>> {
    return this.post('/release/lifecycle/rollback/execute', { plan_id: planId, plan_hash: planHash }, { timeoutMs: 300000 }) as Promise<DevPilotApplicationResponse<{ rollback: Record<string, unknown>; reused: boolean }>>;
  }

  async releaseMetadataStatus(): Promise<DevPilotApplicationResponse<import('./types').ReleaseMetadataStatus>> {
    return this.get<import('./types').ReleaseMetadataStatus>('/release/metadata', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async releaseMetadataPrepare(payload: { mode: 'MANUAL'|'AGENT_ASSISTED'; version: string; manual_notes?: string; agent_proposal?: string }): Promise<DevPilotApplicationResponse<{ version_decision: import('./types').ReleaseVersionDecision; release_notes_path: string; release_notes_sha256: string }>> {
    return this.post('/release/metadata/prepare', payload, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ version_decision: import('./types').ReleaseVersionDecision; release_notes_path: string; release_notes_sha256: string }>>;
  }

  async releaseMetadataTagPlan(): Promise<DevPilotApplicationResponse<{ tag_plan: import('./types').ReleaseTagPlan }>> {
    return this.post('/release/metadata/tag-plan', {}, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ tag_plan: import('./types').ReleaseTagPlan }>>;
  }

  async releaseMetadataApprove(planId: string, planHash: string, reason: string): Promise<DevPilotApplicationResponse<{ release_approval: import('./types').ReleaseApproval }>> {
    return this.post('/release/metadata/approve', { plan_id: planId, plan_hash: planHash, reason, ttl_minutes: 30 }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ release_approval: import('./types').ReleaseApproval }>>;
  }

  async releaseMetadataTagExecute(planId: string, planHash: string, approvalId: string): Promise<DevPilotApplicationResponse<{ tag_verification: Record<string, unknown>; reused: boolean }>> {
    return this.post('/release/metadata/tag/execute', { plan_id: planId, plan_hash: planHash, approval_id: approvalId }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS }) as Promise<DevPilotApplicationResponse<{ tag_verification: Record<string, unknown>; reused: boolean }>>;
  }

  async releaseClosureStatus(): Promise<DevPilotApplicationResponse<import('./types').ReleaseClosureStatus>> {
    return this.get<import('./types').ReleaseClosureStatus>('/release/closure', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async releaseClosureFinalize(graphHash: string): Promise<DevPilotApplicationResponse<import('./types').ReleaseClosureStatus>> {
    return this.post<import('./types').ReleaseClosureStatus>('/release/closure/finalize', { graph_hash: graphHash }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async recoveryStatus(): Promise<DevPilotApplicationResponse<import('./types').RecoveryStatusData>> {
    return this.get<import('./types').RecoveryStatusData>('/recovery', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async reconciliationStatus(): Promise<DevPilotApplicationResponse<import('./types').ReconciliationStatusData>> {
    return this.get<import('./types').ReconciliationStatusData>('/reconciliation', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async reconciliationBaseline(execute=false, confirmation=''): Promise<DevPilotApplicationResponse> {
    return this.post('/reconciliation/baseline', { execute, confirmation }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async reconciliationAdopt(execute=false, confirmation=''): Promise<DevPilotApplicationResponse> {
    return this.post('/reconciliation/adopt', { execute, confirmation }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async recoveryCheckpoint(payload: { draft_refs:string[]; pending_work:import('./types').RecoveryPendingWork[]; evidence_refs:string[]; recovery_reason:string }): Promise<DevPilotApplicationResponse> {
    return this.post('/recovery/checkpoint', payload, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async recoveryLockAcquire(actionId:string, sensitive=true, ttlSeconds=300): Promise<DevPilotApplicationResponse> {
    return this.post('/recovery/locks/acquire', { action_id: actionId, sensitive, ttl_seconds: ttlSeconds }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async recoveryLockRelease(actionId:string): Promise<DevPilotApplicationResponse> {
    return this.post('/recovery/locks/release', { action_id: actionId }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async recoveryLockRecover(actionId:string): Promise<DevPilotApplicationResponse> {
    return this.post('/recovery/locks/recover', { action_id: actionId, confirmation: 'RECOVER_STALE_LOCK' }, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async qualityOperations(): Promise<DevPilotApplicationResponse> {
    return this.get('/quality/operations', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async qualityBaseline(): Promise<DevPilotApplicationResponse> {
    return this.get('/quality/baseline', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async qualityTestImpact(changedPaths: string[]): Promise<DevPilotApplicationResponse> {
    return this.post('/quality/test-impact/plan', { changed_paths: changedPaths }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async qualityPlanJob(payload: { operation_id: string; workspace_id: string; parameters: Record<string, unknown>; idempotency_key: string; approval_id?: string; full_regression_confirmation?: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/quality/jobs/plan', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async qualityExecuteJob(jobId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/quality/jobs/${encodeURIComponent(jobId)}/execute`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async qualityEvidencePackage(limit = 100): Promise<DevPilotApplicationResponse> {
    return this.post('/quality/evidence/package', { limit }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async aiOperations(): Promise<DevPilotApplicationResponse> {
    return this.get('/ai/operations', { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async aiStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/ai/status', { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async aiPlanJob(payload: { operation_id: string; workspace_id: string; parameters: Record<string, unknown>; idempotency_key: string; approval_id?: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/ai/jobs/plan', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async aiExecuteJob(jobId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/ai/jobs/${encodeURIComponent(jobId)}/execute`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async aiJobResult(jobId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/ai/jobs/${encodeURIComponent(jobId)}/result`, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async aiEvidencePackage(limit = 100): Promise<DevPilotApplicationResponse> {
    return this.post('/ai/evidence/package', { limit }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async listWorkspaceDocuments(filters: { limit?: number; offset?: number; query?: string; extension?: string; category?: string } = {}): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents${this.query(filters)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async readWorkspaceDocument(documentId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents/${encodeURIComponent(documentId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async workspaceDocumentMetadata(documentId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents/${encodeURIComponent(documentId)}/metadata`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async workspaceDocumentHistory(documentId: string, limit = 20, offset = 0): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents/${encodeURIComponent(documentId)}/history${this.query({ limit, offset })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async workspaceDocumentDiff(documentId: string, baseRef = 'HEAD', maxBytes = 262144): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents/${encodeURIComponent(documentId)}/diff${this.query({ base_ref: baseRef, max_bytes: maxBytes })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async workspaceDocumentLinks(documentId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents/${encodeURIComponent(documentId)}/links`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async searchWorkspaceDocuments(query: string, limit = 50, offset = 0): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/documents/search${this.query({ query, limit, offset })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async artifactDraft(documentId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/artifact-drafts/${encodeURIComponent(documentId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async artifactDraftHistory(documentId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/artifact-drafts/${encodeURIComponent(documentId)}/history`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async saveArtifactDraft(documentId: string, payload: { content: string; expected_source_sha256: string; expected_revision_sha256?: string | null; event?: 'SAVE' | 'AUTOSAVE' }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-drafts/${encodeURIComponent(documentId)}/save`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async discardArtifactDraft(documentId: string, payload: { expected_source_sha256: string; expected_revision_sha256?: string | null }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-drafts/${encodeURIComponent(documentId)}/discard`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async recoverArtifactDraft(documentId: string, payload: { revision_sha256: string; expected_source_sha256: string; expected_revision_sha256?: string | null }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-drafts/${encodeURIComponent(documentId)}/recover`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async planArtifactAssist(documentId: string, payload: { operation: string; mode: string; instruction: string; current_content: string; expected_source_sha256: string; expected_revision_sha256?: string | null; selection_start?: number | null; selection_end?: number | null; import_id?: string | null; step_id?: string | null }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-assist/documents/${encodeURIComponent(documentId)}/plan`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async runArtifactAssist(planId: string, planSha256: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-assist/plans/${encodeURIComponent(planId)}/run`, { plan_sha256: planSha256 }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async decideArtifactAssist(proposalId: string, payload: { proposal_sha256: string; decision: 'ACCEPT' | 'REJECT' | 'MODIFY'; modified_content?: string | null }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-assist/proposals/${encodeURIComponent(proposalId)}/decision`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async artifactAssistProposal(proposalId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/artifact-assist/proposals/${encodeURIComponent(proposalId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async previewArtifactImport(payload: { source_type: 'PASTE' | 'UPLOAD' | 'IMPORT'; destination_path: string; source_label?: string | null; source_reference?: string | null; original_filename?: string | null; declared_mime?: string | null; text_content?: string | null; content_base64?: string | null }): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/artifact-imports/preview', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async persistArtifactImport(payload: { source_type: 'PASTE' | 'UPLOAD' | 'IMPORT'; destination_path: string; expected_preview_sha256: string; source_label?: string | null; source_reference?: string | null; original_filename?: string | null; declared_mime?: string | null; text_content?: string | null; content_base64?: string | null }): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/artifact-imports/persist', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async recentArtifactImports(limit = 20): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/artifact-imports/recent${this.query({ limit })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async startArtifactImportReview(importId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-reviews/imports/${encodeURIComponent(importId)}/start`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async startArtifactDocumentReview(documentId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-reviews/documents/${encodeURIComponent(documentId)}/start`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async artifactReviewStatus(reviewId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/artifact-reviews/${encodeURIComponent(reviewId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async freezeArtifactReview(reviewId: string, executionId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-reviews/${encodeURIComponent(reviewId)}/freeze`, { execution_id: executionId }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async reconcileArtifactReview(reviewId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/artifact-reviews/${encodeURIComponent(reviewId)}/reconcile`, {}, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async planWorkspaceValidations(payload: { scopes?: string[]; document_ids?: string[]; strict?: boolean; timeout_seconds?: number } = {}): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/validations/plan', {
      operation: 'workspace.validations.plan',
      payload,
      dry_run: true,
    }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async executeWorkspaceValidations(payload: { plan_id: string; plan_hash: string; plan: Record<string, unknown> }): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/validations/execute', {
      operation: 'workspace.validations.execute',
      payload,
      dry_run: false,
    }, { timeoutMs: 120000 });
  }

  async workspaceValidationStatus(jobId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/validations/${encodeURIComponent(jobId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async workspaceTraceability(): Promise<DevPilotApplicationResponse> {
    return this.get('/workspace/traceability', { timeoutMs: READINESS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async planWorkspaceEdit(payload: { document_id: string; document_sha_before: string; proposed_content: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/edit-plans/plan', { operation: 'workspace.edits.plan', payload, dry_run: true }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async workspaceEditPlanStatus(planId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/edit-plans/${encodeURIComponent(planId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async recheckWorkspaceEditPlan(planId: string, planHash: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/edit-plans/${encodeURIComponent(planId)}/recheck`, { operation: 'workspace.edits.recheck', payload: { plan_hash: planHash }, dry_run: true }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async requestWorkspaceEditApplyApproval(planId: string, payload: { plan_hash: string; actor?: string; reason: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    const { actor: _callerActor, ...serverAuthoritativePayload } = payload;
    return this.post(`/workspace/edit-plans/${encodeURIComponent(planId)}/approval-request`, serverAuthoritativePayload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async applyWorkspaceEdit(planId: string, payload: { plan_hash: string; approval_id: string; actor?: string }): Promise<DevPilotApplicationResponse> {
    const { actor: _callerActor, ...serverAuthoritativePayload } = payload;
    return this.post(`/workspace/edit-plans/${encodeURIComponent(planId)}/apply`, serverAuthoritativePayload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async workspaceEditExecutionStatus(executionId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/edit-executions/${encodeURIComponent(executionId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async requestWorkspaceEditRollbackApproval(executionId: string, payload: { actor?: string; reason: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    const { actor: _callerActor, ...serverAuthoritativePayload } = payload;
    return this.post(`/workspace/edit-executions/${encodeURIComponent(executionId)}/rollback-approval-request`, serverAuthoritativePayload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async rollbackWorkspaceEdit(executionId: string, payload: { approval_id: string; actor?: string }): Promise<DevPilotApplicationResponse> {
    const { actor: _callerActor, ...serverAuthoritativePayload } = payload;
    return this.post(`/workspace/edit-executions/${encodeURIComponent(executionId)}/rollback`, serverAuthoritativePayload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async workspaceGitStatus(): Promise<DevPilotApplicationResponse> {
    return this.get('/workspace/git/status', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async workspaceGitHistory(limit = 20): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/git/history${this.query({ limit })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async workspaceGitCompare(baseRef = 'HEAD', headRef = 'HEAD'): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/git/compare${this.query({ base_ref: baseRef, head_ref: headRef })}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async planWorkspaceGitCommit(payload: { document_ids: string[]; commit_message: string; author_name: string; author_email: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/git/plans', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async workspaceGitPlanStatus(planId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/git/plans/${encodeURIComponent(planId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async requestWorkspaceGitStageApproval(planId: string, payload: { plan_hash: string; actor: string; reason: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/git/plans/${encodeURIComponent(planId)}/stage-approval-request`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async stageWorkspaceGitPlan(planId: string, payload: { plan_hash: string; approval_id: string; actor: string }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/git/plans/${encodeURIComponent(planId)}/stage`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async workspaceGitExecutionStatus(executionId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/workspace/git/executions/${encodeURIComponent(executionId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async requestWorkspaceGitCommitApproval(executionId: string, payload: { actor: string; reason: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/git/stage-executions/${encodeURIComponent(executionId)}/commit-approval-request`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async commitWorkspaceGitExecution(executionId: string, payload: { approval_id: string; actor: string }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/git/stage-executions/${encodeURIComponent(executionId)}/commit`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyGitContextRecover(): Promise<DevPilotApplicationResponse> {
    return this.get('/story/git/context', { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS, retryNetworkErrors: true });
  }

  async storyGitCommitPlanCreate(payload: { quality_report_id: string; quality_report_hash: string; commit_message: string; author_name: string; author_email: string }): Promise<DevPilotApplicationResponse> {
    return this.post('/story/git/commit-plans', payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyGitCommitPlanGet(planId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/story/git/commit-plans/${encodeURIComponent(planId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async storyGitStageApprovalRequest(planId: string, planHash: string, reason = 'Approve exact story staging.'): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/git/commit-plans/${encodeURIComponent(planId)}/stage-approval-request`, { commit_plan_hash: planHash, reason, ttl_minutes: 15 }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyGitStage(planId: string, planHash: string, approvalId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/git/commit-plans/${encodeURIComponent(planId)}/stage`, { commit_plan_hash: planHash, approval_id: approvalId }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyGitCommitApprovalRequest(executionId: string, reason = 'Approve exact story commit.'): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/git/stage-executions/${encodeURIComponent(executionId)}/commit-approval-request`, { reason, ttl_minutes: 15 }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyGitCommit(executionId: string, approvalId: string): Promise<DevPilotApplicationResponse> {
    return this.post(`/story/git/stage-executions/${encodeURIComponent(executionId)}/commit`, { approval_id: approvalId }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async storyGitExecutionGet(executionId: string): Promise<DevPilotApplicationResponse> {
    return this.get(`/story/git/executions/${encodeURIComponent(executionId)}`, { timeoutMs: REPORTS_REQUEST_TIMEOUT_MS });
  }

  async planWorkspaceGitBranch(branchName: string): Promise<DevPilotApplicationResponse> {
    return this.post('/workspace/git/branches/plan', { branch_name: branchName }, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async requestWorkspaceGitBranchApproval(planId: string, payload: { plan_hash: string; actor: string; reason: string; ttl_minutes?: number }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/git/branches/${encodeURIComponent(planId)}/approval-request`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }

  async createWorkspaceGitBranch(planId: string, payload: { plan_hash: string; approval_id: string; actor: string }): Promise<DevPilotApplicationResponse> {
    return this.post(`/workspace/git/branches/${encodeURIComponent(planId)}/create`, payload, { timeoutMs: READINESS_REQUEST_TIMEOUT_MS });
  }


  private async authJson<T = Record<string, unknown>>(path: string, init: RequestInit): Promise<T> {
    const endpoint = `${this.baseUrl}${path}`;
    const controller = new AbortController();
    const timeoutId = globalThis.setTimeout(() => controller.abort(), this.requestTimeoutMs);
    try {
      const csrf = init.method === 'POST' ? readBrowserCookie('devpilot_csrf') : '';
      const response = await fetch(endpoint, {
        ...init,
        credentials: 'include',
        signal: controller.signal,
        headers: { ...(init.headers ?? {}), ...(csrf ? { 'X-DevPilot-CSRF': csrf } : {}) },
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        const message = String((payload as { error?: { message?: string } }).error?.message ?? `HTTP ${response.status}`);
        throw new DevPilotApiError(message, response.status, payload, path, 0);
      }
      return payload as T;
    } catch (error) {
      if (error instanceof DevPilotApiError) throw error;
      if (error instanceof Error && error.name === 'AbortError') throw new DevPilotApiError('Tiempo de espera agotado en autenticación local.', 408, { state: 'timeout' }, path, this.requestTimeoutMs);
      throw new DevPilotApiError('API local de autenticación no disponible.', 0, { state: 'api_down' }, path, 0);
    } finally {
      globalThis.clearTimeout(timeoutId);
    }
  }

  private async get<TData = Record<string, unknown>>(path: string, policy: RequestPolicy = {}): Promise<DevPilotApplicationResponse<TData>> {
    return this.request<TData>(path, { method: 'GET' }, policy);
  }

  private async post<TData = Record<string, unknown>>(path: string, body: unknown, policy: RequestPolicy = {}): Promise<DevPilotApplicationResponse<TData>> {
    return this.request<TData>(path, {
      method: 'POST',
      body: JSON.stringify(body),
      headers: { 'Content-Type': 'application/json' },
    }, policy);
  }

  private query(params: Record<string, string | number | boolean | undefined>): string {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== '') query.set(key, String(value));
    }
    const rendered = query.toString();
    return rendered ? `?${rendered}` : '';
  }

  private async request<TData = Record<string, unknown>>(path: string, init: RequestInit, policy: RequestPolicy = {}): Promise<DevPilotApplicationResponse<TData>> {
    const retryDelays = policy.retryNetworkErrors
      ? [...(policy.retryDelaysMs ?? TRANSIENT_NETWORK_RETRY_DELAYS_MS)]
      : [];
    let attempt = 0;
    while (true) {
      try {
        const governedE = init.method==='POST' && /^\/guided-sdlc\/pre-code\/stages\/[^/]+\/draft$/.test(path) && typeof init.body==='string' && /"mode"\s*:\s*"IE_E"/.test(init.body);
        const localLongDraft = init.method === 'POST' && /^\/guided-sdlc\/pre-code\/stages\/(?:scope|requirements)\/draft$/.test(path);
        const localTechnology = init.method === 'POST' && path === '/guided-sdlc/pre-code/technology-action' && policy.timeoutMs === 450000;
        return await this.requestOnce<TData>(path, init, normalizeTimeout(policy.timeoutMs ?? this.requestTimeoutMs, governedE ? 1300000 : localLongDraft ? 560000 : localTechnology ? 450000 : MAX_REQUEST_TIMEOUT_MS), attempt + 1);
      } catch (error) {
        if (!isTransientNetworkError(error) || attempt >= retryDelays.length) throw error;
        await sleep(retryDelays[attempt]);
        attempt += 1;
      }
    }
  }

  private async requestOnce<TData = Record<string, unknown>>(path: string, init: RequestInit, timeoutMs: number, attempt: number): Promise<DevPilotApplicationResponse<TData>> {
    let response: Response;
    const startedAt = performance.now();
    const endpoint = `${this.baseUrl}${path}`;
    const controller = new AbortController();
    const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const csrf = init.method === 'POST' ? readBrowserCookie('devpilot_csrf') : '';
      response = await fetch(endpoint, {
        ...init,
        credentials: 'include',
        signal: controller.signal,
        headers: {
          ...(init.headers ?? {}),
          ...this.authHeaders(),
          ...(csrf ? { 'X-DevPilot-CSRF': csrf } : {}),
        },
      });
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') {
        const ieD = path === '/guided-sdlc/pre-code/stages/product-vision/draft' && typeof init.body === 'string' && init.body.includes('"mode":"IE_D"');
        const ieE = /^\/guided-sdlc\/pre-code\/stages\/[^/]+\/draft$/.test(path) && typeof init.body === 'string' && /"mode"\s*:\s*"IE_E"/.test(init.body);
        const uncertainDraft = ieD || ieE || /^\/guided-sdlc\/pre-code\/stages\/architecture\/draft$/.test(path);
        throw new DevPilotApiError(
          uncertainDraft
            ? `${ieE ? "Autoría E" : ieD ? "Product Vision D" : "Architecture"}: tiempo de espera agotado tras ${timeoutMs} ms; resultado incierto. NO REINTENTES. Detén la validación y conserva los recibos.`
            : `Tiempo de espera agotado en ${path} después de ${timeoutMs} ms. Selecciona Reintentar o verifica la API local.`,
          408,
          { state: uncertainDraft ? 'execution_unknown' : 'timeout', timeout_ms: timeoutMs,
            endpoint: path, action: uncertainDraft ? 'reconcile_before_retry' : 'retry' },
          path,
          Math.round(performance.now() - startedAt)
        );
      }
      throw new DevPilotApiError(
        'API local down o inaccesible: verifica que DevPilot API esté levantada en localhost, conserva 127.0.0.1 y configura el token local; no uses bind no-local como solución.',
        0,
        { error: error instanceof Error ? error.message : String(error), state: 'api_down', endpoint: path, action: 'retry' },
        path,
        Math.round(performance.now() - startedAt)
      );
    } finally {
      globalThis.clearTimeout(timeoutId);
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const applicationPayload = payload as Partial<DevPilotApplicationResponse>;
      const firstFinding = Array.isArray(applicationPayload.findings) ? applicationPayload.findings[0] : undefined;
      const backendReason = [
        typeof applicationPayload.message === 'string' ? applicationPayload.message : '',
        firstFinding?.id ? `[${firstFinding.id}]` : '',
        firstFinding?.message ?? '',
      ].filter(Boolean).join(' ');
      const statusHint = response.status === 401
        ? 'Sesión/autenticación local no autorizada.'
        : response.status === 403
          ? 'Solicitud bloqueada por una política, validación o autorización de DevPilot.'
          : 'Error HTTP de API local.';
      const ref=response.headers.get('X-DevPilot-Operation-Id');
      const detail = (backendReason || statusHint)+(ref&&/^trace_[a-f0-9]{32}$/.test(ref)?` · Operación ${ref}`:'');
      throw new DevPilotApiError(`DevPilot API respondió HTTP ${response.status} en ${path}. ${detail}`, response.status, payload, path, Math.round(performance.now() - startedAt));
    }
    const durationMs = Math.round(performance.now() - startedAt);
    return {
      ...(payload as DevPilotApplicationResponse<TData>),
      client_request: {
        endpoint: path,
        duration_ms: durationMs,
        timeout_budget_ms: timeoutMs,
        attempt,
      },
    };
  }

  private authHeaders(): Record<string, string> {
    if (!this.token) return {};
    return { 'X-DevPilot-Token': this.token };
  }
}

export function readBrowserCookie(name: string): string {
  if (!globalThis.document?.cookie) return '';
  const prefix = `${encodeURIComponent(name)}=`;
  for (const part of globalThis.document.cookie.split(';')) {
    const item = part.trim();
    if (item.startsWith(prefix)) return decodeURIComponent(item.slice(prefix.length));
  }
  return '';
}

export function readStoredToken(): string {
  const storage = globalThis.sessionStorage;
  if (!storage) return '';
  const token = storage.getItem(TOKEN_STORAGE_KEY) ?? '';
  if (!token) return '';
  const rawStoredAt = storage.getItem(TOKEN_STORED_AT_KEY);
  if (!rawStoredAt) {
    storage.setItem(TOKEN_STORED_AT_KEY, String(Date.now()));
    return token;
  }
  const storedAt = Number(rawStoredAt);
  if (!Number.isFinite(storedAt) || Date.now() - storedAt >= TOKEN_SESSION_TTL_MS) {
    clearExpiredStoredToken();
    return '';
  }
  return token;
}

export function storeToken(token: string): void {
  const storage = globalThis.sessionStorage;
  if (!storage) return;
  if (token.trim()) {
    storage.setItem(TOKEN_STORAGE_KEY, token.trim());
    storage.setItem(TOKEN_STORED_AT_KEY, String(Date.now()));
  } else clearExpiredStoredToken();
}

export function clearExpiredStoredToken(): void {
  globalThis.sessionStorage?.removeItem(TOKEN_STORAGE_KEY);
  globalThis.sessionStorage?.removeItem(TOKEN_STORED_AT_KEY);
}


export function parseExplicitProjectRecoveryIntent(
  path: string,
  params: URLSearchParams,
  now = Date.now(),
): ProjectRecoveryIntent | null {
  if (path !== '/workspace/documents' || params.get('recover_project_context') !== 'server-active') return null;
  const executionId = (params.get('execution') ?? '').trim();
  const documentId = (params.get('document') ?? '').trim();
  if (!/^uedit_[A-Za-z0-9_-]+$/.test(executionId) || !/^doc_[A-Za-z0-9_-]+$/.test(documentId)) return null;
  return {
    kind: 'server-active',
    target_path: '/workspace/documents',
    execution_id: executionId,
    document_id: documentId,
    created_at_ms: now,
    expires_at_ms: now + PROJECT_RECOVERY_INTENT_TTL_MS,
  };
}

export function saveProjectRecoveryIntent(intent: ProjectRecoveryIntent): void {
  try { globalThis.sessionStorage?.setItem(PROJECT_RECOVERY_INTENT_KEY, JSON.stringify(intent)); } catch { /* UX continuity only; server authority is unchanged. */ }
}

export function readProjectRecoveryIntent(now = Date.now()): ProjectRecoveryIntent | null {
  const raw = globalThis.sessionStorage?.getItem(PROJECT_RECOVERY_INTENT_KEY);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as ProjectRecoveryIntent;
    const valid = value.kind === 'server-active'
      && value.target_path === '/workspace/documents'
      && /^uedit_[A-Za-z0-9_-]+$/.test(String(value.execution_id ?? ''))
      && /^doc_[A-Za-z0-9_-]+$/.test(String(value.document_id ?? ''))
      && Number.isFinite(value.created_at_ms)
      && Number.isFinite(value.expires_at_ms)
      && now <= value.expires_at_ms;
    if (!valid) {
      clearProjectRecoveryIntent();
      return null;
    }
    return value;
  } catch {
    clearProjectRecoveryIntent();
    return null;
  }
}

export function clearProjectRecoveryIntent(): void {
  try { globalThis.sessionStorage?.removeItem(PROJECT_RECOVERY_INTENT_KEY); } catch { /* best-effort UX cleanup */ }
}

export function projectRecoveryTarget(intent: ProjectRecoveryIntent): string {
  const query = new URLSearchParams({
    recover_project_context: 'server-active',
    execution: intent.execution_id,
    document: intent.document_id,
  });
  return `${intent.target_path}?${query.toString()}`;
}

export function safeLocalUiReturn(value: string | null): string {
  if (!value || !value.startsWith('/') || value.startsWith('//')) return '/';
  const bare = value.split(/[?#]/, 1)[0];
  if (bare === '/login' || bare === '/first-run') return '/';
  return value;
}

export function resolvePostLoginReturn(value: string | null): string {
  const intent = readProjectRecoveryIntent();
  return intent ? projectRecoveryTarget(intent) : safeLocalUiReturn(value);
}

export function readProjectJourneyContext(): ProjectJourneyContext | null {
  const raw = globalThis.sessionStorage?.getItem(PROJECT_JOURNEY_CONTEXT_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as ProjectJourneyContext;
    if (parsed.phase !== 'entry' && parsed.phase !== 'project') return null;
    return parsed;
  } catch {
    globalThis.sessionStorage?.removeItem(PROJECT_JOURNEY_CONTEXT_KEY);
    return null;
  }
}


export function restoreProjectJourneyContextFromProjectStatusRecovery(
  response: DevPilotApplicationResponse<GuidedSdlcProjectStatusResponseData>,
  expectedWorkspaceId?: string,
): ProjectJourneyContext | null {
  const data = response.data;
  const projectStatus = data?.project_status;
  const workspaceId = String(data?.workspace_id ?? projectStatus?.workspace_id ?? '').trim();
  const projectId = String(projectStatus?.project_id ?? '').trim();
  const uiState = String(data?.ui_state ?? '').trim().toUpperCase();
  const sourceMutations = (data as unknown as { source_mutations_performed?: boolean } | undefined)?.source_mutations_performed;
  const valid = response.ok === true
    && data?.read_only === true
    && data?.actor_neutral === true
    && data?.network_used === false
    && data?.external_api_used === false
    && data?.mutations_performed === false
    && sourceMutations !== true
    && Boolean(workspaceId)
    && (!expectedWorkspaceId || workspaceId === expectedWorkspaceId)
    && Boolean(projectId)
    && projectId.toLowerCase() !== 'unknown'
    && !['EMPTY', 'UNKNOWN'].includes(uiState);
  if (!valid) return null;
  const value: ProjectJourneyContext = {
    phase: 'project',
    entry_mode: 'OPEN_EXISTING',
    project_id: projectId,
    activated_at: new Date().toISOString(),
  };
  clearProjectEntryResumeState();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
  try { globalThis.sessionStorage?.setItem(PROJECT_JOURNEY_CONTEXT_KEY, JSON.stringify(value)); } catch { return null; }
  return value;
}

export function restoreProjectJourneyContextFromRegisteredWorkspaceRecovery(
  response: DevPilotApplicationResponse,
  expectedWorkspaceId: string,
): ProjectJourneyContext | null {
  const data = (response.data ?? {}) as Record<string, unknown>;
  const summary = (data.summary ?? {}) as Record<string, unknown>;
  const workspace = (data.workspace ?? {}) as Record<string, unknown>;
  const context = (data.workspace_context ?? {}) as Record<string, unknown>;
  const nestedProject = (workspace.project ?? {}) as Record<string, unknown>;
  const nestedMiasi = (workspace.miasi ?? {}) as Record<string, unknown>;
  const workspaceId = String(context.active_workspace_id ?? '').trim();
  const projectId = String(workspace.project_id ?? nestedProject.id ?? summary.project_id ?? '').trim();
  const projectType = String(workspace.project_type ?? nestedProject.type ?? '').trim();
  const miasiRequired = workspace.miasi_required === true || nestedMiasi.required === true;
  const workspaceRoot = String(context.active_workspace_root ?? '').trim();
  const projectFile = String(context.project_file ?? '').trim();
  const standards = Array.isArray(workspace.standards) ? workspace.standards.map((item) => String(item)) : [];
  const valid = response.ok === true
    && summary.scope === 'active-workspace'
    && summary.exists === true
    && summary.write_enabled === false
    && summary.plan_only === true
    && summary.secrets_redacted === true
    && context.configured === true
    && context.valid === true
    && context.read_only === true
    && context.network_used === false
    && context.external_api_used === false
    && context.mutations_performed === false
    && Boolean(workspaceId)
    && workspaceId === expectedWorkspaceId
    && Boolean(projectId)
    && projectId === workspaceId
    && projectId.toLowerCase() !== 'unknown'
    && Boolean(workspaceRoot)
    && Boolean(projectFile)
    && projectType === 'agent-assisted-sdlc'
    && miasiRequired
    && standards.includes('MIPSoftware')
    && standards.includes('MIASI');
  if (!valid) return null;
  const value: ProjectJourneyContext = {
    phase: 'project',
    project_id: projectId,
    target_root: workspaceRoot,
    activated_at: new Date().toISOString(),
  };
  clearProjectEntryResumeState();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
  try { globalThis.sessionStorage?.setItem(PROJECT_JOURNEY_CONTEXT_KEY, JSON.stringify(value)); } catch { return null; }
  return value;
}


export function restoreProjectJourneyContextFromDurableRecovery(
  response: DevPilotApplicationResponse<import('./types').RecoveryStatusData>,
  expectedWorkspaceId: string,
): ProjectJourneyContext | null {
  const data = response.data;
  const recovery = data?.recovery;
  const authority = data?.authority;
  const checkpoint = recovery?.checkpoint;
  const workspaceId = String(recovery?.workspace_id ?? '').trim();
  const projectId = String(recovery?.project_id ?? workspaceId).trim();
  const checkpointRecord = checkpoint && typeof checkpoint === 'object' && !Array.isArray(checkpoint)
    ? checkpoint as Record<string, unknown>
    : null;
  const valid = response.ok === true
    && authority?.server_side === true
    && authority?.browser_storage_authority === false
    && authority?.runtime_db_snapshot_used === false
    && recovery?.browser_storage_authority === false
    && recovery?.runtime_db_snapshot_used === false
    && recovery?.auto_resume_mutation === false
    && Boolean(workspaceId)
    && workspaceId === expectedWorkspaceId
    && Boolean(projectId)
    && projectId.toLowerCase() !== 'unknown'
    && checkpointRecord !== null
    && String(checkpointRecord.schema_version ?? '') === '1.0'
    && String(checkpointRecord.workspace_id ?? '') === workspaceId
    && checkpointRecord.browser_storage_authority === false
    && checkpointRecord.runtime_db_snapshot_used === false
    && checkpointRecord.source_mutations_performed === false;
  if (!valid) return null;
  const value: ProjectJourneyContext = {
    phase: 'project',
    entry_mode: 'OPEN_EXISTING',
    project_id: projectId,
    activated_at: new Date().toISOString(),
  };
  clearProjectEntryResumeState();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
  try { globalThis.sessionStorage?.setItem(PROJECT_JOURNEY_CONTEXT_KEY, JSON.stringify(value)); } catch { return null; }
  return value;
}


export function beginProjectEntryJourney(entryMode: ProjectEntryMode): void {
  clearProjectRecoveryIntent();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
  clearProjectEntryResumeState();
  const context: ProjectJourneyContext = { phase: 'entry', entry_mode: entryMode };
  globalThis.sessionStorage?.setItem(PROJECT_JOURNEY_CONTEXT_KEY, JSON.stringify(context));
}

export function saveProjectEntryResumeState(
  session: AuthSessionContext,
  value: Omit<ProjectEntryResumeState, 'phase' | 'actor_id' | 'session_created_at' | 'created_at_ms' | 'updated_at_ms' | 'expires_at_ms'>,
): void {
  const now = Date.now();
  const previous = readProjectEntryResumeState(session, value.entry_mode);
  const state: ProjectEntryResumeState = {
    phase: 'entry',
    entry_mode: value.entry_mode,
    actor_id: session.principal.actor_id,
    session_created_at: session.created_at,
    intake: value.intake,
    dry_run: value.dry_run,
    bootstrap_plan: value.bootstrap_plan,
    plan_hash: value.plan_hash,
    preimage_hash: value.preimage_hash,
    approval_id: value.approval_id?.trim() || undefined,
    created_at_ms: previous?.created_at_ms ?? now,
    updated_at_ms: now,
    expires_at_ms: now + PROJECT_ENTRY_RESUME_TTL_MS,
  };
  try { globalThis.sessionStorage?.setItem(PROJECT_ENTRY_RESUME_STATE_KEY, JSON.stringify(state)); } catch { /* UX resume is best-effort; server authority is unchanged. */ }
}

export function readProjectEntryResumeState(session: AuthSessionContext, expectedMode?: ProjectEntryMode): ProjectEntryResumeState | null {
  const raw = globalThis.sessionStorage?.getItem(PROJECT_ENTRY_RESUME_STATE_KEY);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as ProjectEntryResumeState;
    const valid = value.phase === 'entry'
      && (!expectedMode || value.entry_mode === expectedMode)
      && value.actor_id === session.principal.actor_id
      && value.session_created_at === session.created_at
      && Boolean(value.plan_hash)
      && Boolean(value.preimage_hash)
      && Number.isFinite(value.expires_at_ms)
      && Date.now() <= value.expires_at_ms;
    if (!valid) {
      clearProjectEntryResumeState();
      return null;
    }
    return value;
  } catch {
    clearProjectEntryResumeState();
    return null;
  }
}

export function clearProjectEntryResumeState(): void {
  try { globalThis.sessionStorage?.removeItem(PROJECT_ENTRY_RESUME_STATE_KEY); } catch { /* best-effort UX cleanup */ }
}

export function armApprovalCenterEntryHandoff(session: AuthSessionContext, entryMode: ProjectEntryMode, approvalId: string): void {
  const now = Date.now();
  const value: ApprovalCenterEntryHandoff = {
    phase: 'entry',
    entry_mode: entryMode,
    approval_id: approvalId.trim(),
    actor_id: session.principal.actor_id,
    session_created_at: session.created_at,
    created_at_ms: now,
    expires_at_ms: now + APPROVAL_CENTER_ENTRY_HANDOFF_TTL_MS,
  };
  globalThis.localStorage?.setItem(APPROVAL_CENTER_ENTRY_HANDOFF_KEY, JSON.stringify(value));
}

export function readApprovalCenterEntryHandoff(session: AuthSessionContext, expectedApprovalId: string): ProjectJourneyContext | null {
  const raw = globalThis.localStorage?.getItem(APPROVAL_CENTER_ENTRY_HANDOFF_KEY);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as ApprovalCenterEntryHandoff;
    const expected = expectedApprovalId.trim();
    const valid = value.phase === 'entry'
      && Boolean(expected)
      && value.approval_id === expected
      && value.actor_id === session.principal.actor_id
      && value.session_created_at === session.created_at
      && Number.isFinite(value.expires_at_ms)
      && Date.now() <= value.expires_at_ms;
    if (!valid) {
      clearApprovalCenterEntryHandoff();
      return null;
    }
    return { phase: 'entry', entry_mode: value.entry_mode };
  } catch {
    clearApprovalCenterEntryHandoff();
    return null;
  }
}

export function clearApprovalCenterEntryHandoff(): void {
  globalThis.localStorage?.removeItem(APPROVAL_CENTER_ENTRY_HANDOFF_KEY);
}

export function armApprovalCenterArtifactReviewHandoff(session: AuthSessionContext, approvalId: string): void {
  const now = Date.now();
  const value: ApprovalCenterArtifactReviewHandoff = {
    phase: 'project',
    handoff_kind: 'artifact-review',
    approval_id: approvalId.trim(),
    actor_id: session.principal.actor_id,
    session_created_at: session.created_at,
    created_at_ms: now,
    expires_at_ms: now + APPROVAL_CENTER_ARTIFACT_REVIEW_HANDOFF_TTL_MS,
  };
  globalThis.localStorage?.setItem(APPROVAL_CENTER_ARTIFACT_REVIEW_HANDOFF_KEY, JSON.stringify(value));
}

export function readApprovalCenterArtifactReviewHandoff(session: AuthSessionContext, expectedApprovalId: string): ProjectJourneyContext | null {
  const raw = globalThis.localStorage?.getItem(APPROVAL_CENTER_ARTIFACT_REVIEW_HANDOFF_KEY);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as ApprovalCenterArtifactReviewHandoff;
    const expected = expectedApprovalId.trim();
    const valid = value.phase === 'project'
      && value.handoff_kind === 'artifact-review'
      && Boolean(expected)
      && value.approval_id === expected
      && value.actor_id === session.principal.actor_id
      && value.session_created_at === session.created_at
      && Number.isFinite(value.expires_at_ms)
      && Date.now() <= value.expires_at_ms;
    if (!valid) {
      clearApprovalCenterArtifactReviewHandoff();
      return null;
    }
    return { phase: 'project' };
  } catch {
    clearApprovalCenterArtifactReviewHandoff();
    return null;
  }
}

export function clearApprovalCenterArtifactReviewHandoff(): void {
  globalThis.localStorage?.removeItem(APPROVAL_CENTER_ARTIFACT_REVIEW_HANDOFF_KEY);
}

export function activateProjectJourney(context: { entry_mode: ProjectEntryMode; project_id: string; target_root: string }): void {
  clearProjectRecoveryIntent();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
  clearProjectEntryResumeState();
  const value: ProjectJourneyContext = {
    phase: 'project',
    entry_mode: context.entry_mode,
    project_id: context.project_id,
    target_root: context.target_root,
    activated_at: new Date().toISOString(),
  };
  globalThis.sessionStorage?.setItem(PROJECT_JOURNEY_CONTEXT_KEY, JSON.stringify(value));
}


export function restoreProjectJourneyContextFromServerRecovery(
  workspaceResponse: DevPilotApplicationResponse,
  executionResponse: DevPilotApplicationResponse,
  expected: { executionId: string; documentId: string },
): ProjectJourneyContext | null {
  const workspaceData = asRecord(workspaceResponse.data);
  const workspaceContext = asRecord(workspaceData.workspace_context);
  const workspaceSummary = asRecord(workspaceData.summary);
  const executionData = asRecord(executionResponse.data);
  const execution = asRecord(executionData.execution);
  const mode = String(workspaceContext.mode ?? '').trim();
  const activeRoot = String(workspaceContext.active_workspace_root ?? '').trim();
  const activeWorkspaceId = String(workspaceContext.active_workspace_id ?? '').trim();
  const projectId = String(workspaceSummary.project_id ?? activeWorkspaceId).trim();
  const executionId = String(execution.execution_id ?? '').trim();
  const documentId = String(execution.document_id ?? '').trim();
  const executionStatus = String(execution.status ?? '').trim();
  const valid = workspaceResponse.ok === true
    && executionResponse.ok === true
    && workspaceContext.configured === true
    && workspaceContext.valid === true
    && workspaceContext.read_only === true
    && workspaceContext.network_used === false
    && workspaceContext.external_api_used === false
    && workspaceContext.mutations_performed === false
    && ['configured-root', 'configured-registry'].includes(mode)
    && Boolean(activeRoot)
    && Boolean(projectId)
    && executionId === expected.executionId
    && documentId === expected.documentId
    && ['applied', 'rolled-back-manual'].includes(executionStatus);
  if (!valid) return null;
  const value: ProjectJourneyContext = {
    phase: 'project',
    entry_mode: 'OPEN_EXISTING',
    project_id: projectId,
    target_root: activeRoot,
    activated_at: new Date().toISOString(),
  };
  clearProjectEntryResumeState();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
  try { globalThis.sessionStorage?.setItem(PROJECT_JOURNEY_CONTEXT_KEY, JSON.stringify(value)); } catch { return null; }
  clearProjectRecoveryIntent();
  return value;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export function clearProjectJourneyContext(): void {
  globalThis.sessionStorage?.removeItem(PROJECT_JOURNEY_CONTEXT_KEY);
  clearProjectEntryResumeState();
  clearApprovalCenterEntryHandoff();
  clearApprovalCenterArtifactReviewHandoff();
}

export function isTransientNetworkError(error: unknown): error is DevPilotApiError {
  return error instanceof DevPilotApiError && error.status === 0;
}

function sleep(delayMs: number): Promise<void> {
  return new Promise((resolve) => globalThis.setTimeout(resolve, Math.max(0, delayMs)));
}

function normalizeTimeout(value: number | undefined, maxTimeoutMs: number = MAX_REQUEST_TIMEOUT_MS): number {
  if (!Number.isFinite(value)) return DEFAULT_REQUEST_TIMEOUT_MS;
  return Math.max(1000, Math.min(Number(value), maxTimeoutMs));
}
