// UI route contract marker: ui.release-metadata
// UI route contract marker: ui.release-closure
// Contract marker: ui.release-package — GSDLC-11-B typed local release package UI/API boundary.
// Contract marker: ui.release-lifecycle — GSDLC-11-C typed local install/upgrade/rollback UI/API boundary.
// UI route contract: ui.release-readiness
// UI route contract markers: ui.quality; ui.story-code-workbench
export type FindingSeverity = 'info' | 'warning' | 'block' | 'error' | string;

export interface DevPilotFinding {
  id: string;
  message: string;
  severity: FindingSeverity;
  path?: string;
  metadata?: Record<string, unknown>;
}

export interface ClientRequestMetadata {
  endpoint: string;
  duration_ms: number;
  timeout_budget_ms: number;
  attempt: number;
}

export interface DevPilotApplicationResponse<TData = Record<string, unknown>> {
  contract: 'DevPilotApplicationResponse';
  operation: string;
  ok: boolean;
  exit_code: number;
  message: string;
  data: TData;
  findings: DevPilotFinding[];
  client_request?: ClientRequestMetadata;
}

export interface DashboardSnapshot {
  workspace?: DevPilotApplicationResponse;
  readiness?: DevPilotApplicationResponse;
  standards?: DevPilotApplicationResponse;
  miasi?: DevPilotApplicationResponse;
  operator?: DevPilotApplicationResponse<OperatorDashboardResponseData>;
  portfolio?: DevPilotApplicationResponse;
}

export type DashboardStatus = 'PASS' | 'WARN' | 'FAIL' | 'BLOCK' | 'ERROR' | 'PENDING';


export interface ReportIndexItem {
  report_id: string;
  display_id?: string;
  relative_stem?: string;
  relative_path?: string;
  scope?: string;
  workspace_id?: string | null;
  nested?: boolean;
  depth?: number;
  size_bytes?: number;
  summary_loaded?: boolean;
  formats?: string[];
  paths?: Record<string, string>;
  command?: string;
  status?: string;
  ok?: boolean;
  generated_at?: string;
  modified_at?: string;
  findings_total?: number;
  findings_by_severity?: Record<string, number>;
  message?: string;
  summary?: Record<string, unknown>;
}

export interface TraceSummaryItem {
  trace_id: string;
  spans_total?: number;
  events_total?: number;
  metrics_total?: number;
  statuses?: Record<string, number>;
  span_types?: Record<string, number>;
  started_at?: string;
  ended_at?: string;
  duration_ms_total?: number;
}

export interface ReportTraceSnapshot {
  reports?: DevPilotApplicationResponse<{ summary?: Record<string, unknown>; reports?: ReportIndexItem[] }>;
  reportDetail?: DevPilotApplicationResponse;
  traces?: DevPilotApplicationResponse<{ summary?: Record<string, unknown>; traces?: TraceSummaryItem[] }>;
  traceDetail?: DevPilotApplicationResponse;
  metrics?: DevPilotApplicationResponse;
}


export interface ApprovalRecordItem {
  approval_id: string;
  subject: string;
  tool_id: string;
  action: string;
  status: string;
  actor?: string;
  reason?: string;
  created_at?: string;
  updated_at?: string;
  expires_at?: string;
  expired?: boolean;
  decided_by?: string | null;
}

export interface ApprovalCenterSnapshot {
  approvals?: DevPilotApplicationResponse<{ summary?: Record<string, unknown>; approvals?: ApprovalRecordItem[] }>;
  selected?: DevPilotApplicationResponse;
  actionResult?: DevPilotApplicationResponse;
  requestResult?: DevPilotApplicationResponse;
}



export interface AgentRuntimeRoleItem {
  role_id: string;
  display_name: string;
  runtime_agent_id: string;
  enabled: boolean;
  required_model_capabilities: string[];
  fallback: Record<string, unknown>;
  tool_allowlist: string[];
  limits: { max_steps?: number; wall_time_seconds?: number; max_input_tokens?: number; max_output_tokens?: number; max_cost_usd?: number };
  policy_status: string;
  can_approve: false;
}

export interface AgentRuntimeSettingsData {
  summary?: Record<string, unknown>;
  roles?: AgentRuntimeRoleItem[];
  bindings?: Record<string, unknown>[];
  runtime_boundary?: { tool_authority?: Record<string, unknown>; [key: string]: unknown };
  validation?: Record<string, unknown>;
}

export interface RagContextSourceItem {
  source_id: string; path: string; title?: string | null; content_sha256: string; chunk_sha256: string; trust_tag: string;
  freshness?: Record<string, unknown>; selection_reason: string; score: number; citation_ref: string; estimated_tokens: number; fragment: string; diff_priority: boolean;
}
export interface AgentExecutionSettingsData {
  summary?: Record<string, unknown>;
  policy?: Record<string, any>;
  roles?: Record<string, any>[];
  sessions?: Record<string, any>[];
  notes?: string[];
}

export interface RagContextSettingsData {
  summary?: Record<string, unknown>;
  context_pack?: { candidate_sources?: RagContextSourceItem[]; sources?: RagContextSourceItem[]; budget?: Record<string, any>; [key: string]: any };
}

export interface ModelGatewayRouteItem {
  provider_id: string;
  model_id: string;
  access_route_id: string;
  locality: string;
  disposition: string;
  configured_enabled: boolean;
  runtime_network_enabled: boolean;
  health: string;
  capabilities: Record<string, string>;
  privacy_data_class: string;
  target_region_display: string[];
  auth_adapter_type: string;
  auth_adapter_status: string;
  credential_reference?: { masked_display?: string; raw_secret_present?: boolean } | null;
  runtime_state_present?: boolean;
  runtime_credential_reference_present?: boolean;
  runtime_credential_state?: 'none' | 'present' | 'revoked' | string;
  runtime_revoked?: boolean;
  runtime_last_action?: string | null;
  evidence_freshness: { raw?: string; state?: string; evidence_refs?: string[] };
  estimated_tokens: number;
  estimated_cost: { cost_state?: string; cost_usd?: number | null; currency?: string; total_tokens?: number };
  request_budget: { max_tokens?: number; max_cost_usd?: number | null };
  fallback_policy: string;
  tool_execution_authority: boolean;
  external_api: boolean;
}

export interface MultiproviderRouteChoice {
  provider_class: 'deterministic' | 'local-model' | 'external-model' | string;
  requested_provider_class: string;
  resolved_provider_class?: string | null;
  status: string;
  execution_enabled: boolean;
  disabled_reason?: string | null;
  provider_id?: string | null;
  model_id?: string | null;
  access_route_id?: string | null;
  fallback?: Record<string, unknown>;
  cost_classification: string;
  network_classification: string;
  health?: Array<Record<string, unknown>>;
  route?: Record<string, unknown>;
}

export interface MultiproviderFoundationData {
  schema_id: string;
  foundation_preview: boolean;
  fixture_classification: string;
  model_call_performed: boolean;
  network_used: boolean;
  external_api_used: boolean;
  route_choices: MultiproviderRouteChoice[];
  candidate?: Record<string, unknown>;
  runtime_provenance?: Record<string, unknown>;
  execution_receipt?: Record<string, unknown>;
  grounding?: Record<string, unknown>;
  authority_boundary?: Record<string, unknown>;
  guided_summary?: Record<string, unknown>;
}

export interface ModelGatewaySettingsData {
  summary?: Record<string, unknown>;
  routes?: ModelGatewayRouteItem[];
  budget_policy?: Record<string, unknown>;
  routing_policy?: Record<string, unknown>;
  authority_boundary?: Record<string, unknown>;
  multiprovider_foundation?: MultiproviderFoundationData;
}

export interface ModelGatewayEvaluationPayload {
  mode: 'mock' | 'fake-local' | 'fake-external';
  workload_id?: string;
  required_capabilities?: string[];
  selected_access_route_id?: string;
  estimated_input_tokens?: number;
  estimated_output_tokens?: number;
  max_cost_usd?: number;
  hard_stop_case?: boolean;
}

export interface SettingsSnapshot {
  workspace?: DevPilotApplicationResponse;
  providers?: DevPilotApplicationResponse;
  policy?: DevPilotApplicationResponse;
  securityPosture?: DevPilotApplicationResponse;
  providerPlan?: DevPilotApplicationResponse;
  modelGateway?: DevPilotApplicationResponse<ModelGatewaySettingsData>;
  agentRuntime?: DevPilotApplicationResponse<AgentRuntimeSettingsData>;
  ragContext?: DevPilotApplicationResponse<RagContextSettingsData>;
  agentExecution?: DevPilotApplicationResponse<AgentExecutionSettingsData>;
  modelGatewayEval?: DevPilotApplicationResponse;
}

export interface ProviderSettingsItem {
  provider_id?: string;
  id?: string;
  kind?: string;
  enabled?: boolean;
  default_model?: string;
  endpoint?: string;
  external_api?: boolean;
  requires_api_key?: boolean;
  api_key_env?: string;
  status?: string;
}

export interface OperatorSourceRef {
  path: string;
  kind?: string;
  required?: boolean;
  available?: boolean;
  description?: string;
}

export interface OperatorDashboardSection {
  status: string;
  title?: string;
  summary?: string;
  source_refs?: OperatorSourceRef[];
  metrics?: Record<string, unknown>;
  score?: number | null;
  blocking_findings_total?: number | null;
  warnings_total?: number | null;
}

export interface OperatorNextAction {
  action_id?: string;
  command: string;
  reason: string;
  priority?: string;
  dry_run?: boolean;
  source_refs?: OperatorSourceRef[];
}

export interface OperatorDashboardSnapshot {
  schema_version: string;
  schema_id: string;
  snapshot_id: string;
  workspace_id: string;
  created_by: string;
  status: string;
  generated_at_utc: string;
  local_first: boolean;
  read_only: boolean;
  dry_run: boolean;
  network_used: boolean;
  external_api_used: boolean;
  mutations_performed: boolean;
  source_mutations_performed: boolean;
  remote_execution_enabled: boolean;
  connector_write_enabled: boolean;
  plugin_execution_enabled: boolean;
  sections: Record<string, OperatorDashboardSection>;
  recommended_next_actions: OperatorNextAction[];
  notes?: string[];
}

export interface OperatorDashboardResponseData {
  summary?: Record<string, unknown>;
  snapshot?: OperatorDashboardSnapshot;
  reports?: Record<string, string>;
}


export interface WorkspaceDocumentNode {
  node_id: string;
  document_id?: string | null;
  kind: 'folder' | 'document';
  name: string;
  relative_path: string;
  parent_id?: string | null;
  extension?: string | null;
  category: string;
  size_bytes?: number | null;
  modified_at?: string | null;
  readable: boolean;
  blocked_reason?: string | null;
}

export interface WorkspaceDocumentBreadcrumb {
  label: string;
  relative_path?: string | null;
}

export interface WorkspaceDocumentResource extends WorkspaceDocumentNode {
  sha256?: string;
  encoding?: string;
  content?: string;
  structured?: unknown;
  breadcrumbs?: WorkspaceDocumentBreadcrumb[];
}

export interface WorkspaceDocumentGitCommit {
  commit: string;
  short_commit: string;
  author_name?: string | null;
  author_email?: string | null;
  authored_at?: string | null;
  subject: string;
}

export interface WorkspaceDocumentInspectionMetadata extends WorkspaceDocumentNode {
  sha256: string;
  encoding: string;
  frontmatter?: {
    has_frontmatter: boolean;
    fields: Record<string, unknown>;
    parse_warnings?: string[];
    source?: string;
  };
  classification?: {
    level: 'required' | 'recommended' | 'optional' | string;
    source?: string;
    badges?: string[];
  };
  git?: {
    is_git_repo: boolean;
    status?: Record<string, unknown>;
    last_commit?: WorkspaceDocumentGitCommit | null;
    history_available?: boolean;
    read_only?: boolean;
  };
}

export interface WorkspaceDocumentHistoryData {
  summary?: Record<string, unknown>;
  document?: Record<string, unknown>;
  commits?: WorkspaceDocumentGitCommit[];
}

export interface WorkspaceDocumentDiffData {
  summary?: Record<string, unknown>;
  document?: Record<string, unknown>;
  git_status?: Record<string, unknown>;
  diff?: string;
}

export interface WorkspaceDocumentLink {
  label?: string;
  target?: string;
  kind?: string;
  anchor?: string | null;
  resolved?: boolean;
  resolved_relative_path?: string;
  document_id?: string | null;
  source_document_id?: string;
  source_relative_path?: string;
  reason?: string;
}

export interface WorkspaceDocumentLinksData {
  summary?: Record<string, unknown>;
  outgoing?: WorkspaceDocumentLink[];
  incoming?: WorkspaceDocumentLink[];
}

export interface WorkspaceDocumentSearchResult {
  document_id: string;
  relative_path: string;
  title: string;
  category: string;
  classification: string;
  sha256: string;
  size_bytes: number;
  match_count: number;
  line_number?: number | null;
  snippet?: string;
}

export interface WorkspaceDocumentSearchData {
  summary?: Record<string, unknown>;
  results?: WorkspaceDocumentSearchResult[];
}

export interface WorkspaceValidationNavigation {
  relative_path?: string;
  document_id?: string | null;
  line?: number | null;
  section?: string | null;
}

export interface WorkspaceValidationArtifact {
  role: string;
  relative_path: string;
  document_id: string;
  sha256: string;
  size_bytes: number;
  required: boolean;
}

export interface WorkspaceValidationPlan {
  schema_id: string;
  plan_id: string;
  plan_hash: string;
  workspace_id?: string;
  strict: boolean;
  scopes: string[];
  artifacts: WorkspaceValidationArtifact[];
  budgets?: Record<string, number>;
  created_at?: string;
  expires_after_seconds?: number;
  preliminary?: boolean;
}

export interface WorkspaceValidationStep {
  scope: string;
  status: string;
  ok: boolean;
  exit_code: number;
  message: string;
  duration_ms?: number;
  data?: Record<string, unknown>;
  findings?: DevPilotFinding[];
}

export interface WorkspaceValidationJobData {
  summary?: Record<string, unknown>;
  job?: {
    job_id: string;
    status: string;
    started_at?: string;
    ended_at?: string;
    trace_path?: string;
    report_paths?: Record<string, string>;
    event_ref?: Record<string, string>;
  };
  steps?: WorkspaceValidationStep[];
  safety?: Record<string, unknown>;
}

export interface WorkspaceTraceabilitySource extends WorkspaceValidationNavigation {
  excerpt?: string;
}

export interface WorkspaceTraceabilityRecord {
  requirement_id: string;
  story_ids: string[];
  risk_ids: string[];
  control_ids: string[];
  test_ids: string[];
  sources?: WorkspaceTraceabilitySource[];
  navigation?: WorkspaceTraceabilitySource | null;
  coverage?: Record<string, boolean>;
}

export interface WorkspaceTraceabilityData {
  traceability?: {
    schema_id?: string;
    summary?: Record<string, unknown>;
    matrix?: WorkspaceTraceabilityRecord[];
    source_paths?: string[];
    notes?: string[];
  };
  safety?: Record<string, unknown>;
}


export interface WorkspaceEditPlanDocument {
  document_id: string;
  relative_path: string;
  extension: string;
  document_sha_before: string;
  proposed_sha256: string;
  size_before_bytes: number;
  size_after_bytes: number;
}

export interface WorkspaceEditPlan {
  schema_id: string;
  plan_id: string;
  plan_hash: string;
  workspace_id?: string;
  document: WorkspaceEditPlanDocument;
  proposed_content: string;
  diff: { format: 'unified'; content: string; sha256: string; bytes: number; additions: number; deletions: number; hunks: number; changed_lines: number; truncated: boolean };
  validation: Record<string, unknown>;
  risk: { level: string; score: number; reasons: string[]; approval_required_for_apply: boolean; apply_policy_deferred_to: string; source_write_enabled: boolean };
  policy: Record<string, unknown>;
  preview: { mode: string; content_sha256: string };
  patch_evidence: { filename: string; sha256: string; executed: boolean; source_mutated: boolean };
  created_at: string;
  expires_at: string;
  preliminary: boolean;
}

export interface WorkspaceEditPlanResponseData {
  summary?: Record<string, unknown>;
  plan?: WorkspaceEditPlan;
  safety?: Record<string, unknown>;
}

export interface WorkspaceEditExecutionRecord {
  schema_id: string;
  execution_id: string;
  status: 'applied' | 'rolled-back-manual' | 'rolled-back-automatic' | 'post-validation-blocked' | string;
  plan_id: string;
  plan_hash: string;
  approval_id: string;
  approval?: WorkspaceEditApprovalRecord;
  actor: string;
  workspace_id?: string;
  relative_path: string;
  document_id: string;
  pre_sha256: string;
  post_sha256: string;
  proposed_sha256: string;
  backup_sha256: string;
  backup_ref?: string;
  evidence_ref?: string;
  report_ref?: string;
  trace_event_types?: string[];
  duration_ms?: number;
  applied_at: string;
  rollback?: Record<string, unknown> | null;
  source_write: boolean;
  git_stage: boolean;
  git_commit: boolean;
  preliminary: boolean;
}

export interface WorkspaceEditApprovalRecord {
  approval_id: string;
  subject: string;
  tool_id: string;
  action: string;
  status: string;
  actor: string;
  reason: string;
  scope: Record<string, unknown>;
  expires_at: string;
  decision_at?: string | null;
  decided_by?: string | null;
}

export interface WorkspaceGitPlanFile {
  document_id: string;
  relative_path: string;
  working_sha256: string;
  diff_sha256: string;
  size_bytes: number;
}

export interface WorkspaceGitCommitPlan {
  schema_id: string;
  plan_id: string;
  plan_hash: string;
  kind: 'commit';
  workspace_id: string;
  branch: string;
  head_before: string;
  files: WorkspaceGitPlanFile[];
  commit: { message: string; author_name: string; author_email: string };
  combined_diff: string;
  combined_diff_sha256: string;
  created_at: string;
  expires_at: string;
  preliminary: boolean;
}

export interface WorkspaceGitStageExecution {
  stage_execution_id: string;
  status: 'staged' | 'committed' | string;
  plan_id: string;
  plan_hash: string;
  stage_approval_id: string;
  branch: string;
  head_before: string;
  index_fingerprint: string;
  commit_intent_hash: string;
  files: WorkspaceGitPlanFile[];
  commit: { message: string; author_name: string; author_email: string };
  git_stage: boolean;
  git_commit: boolean;
  push_performed: boolean;
}

export interface WorkspaceGitCommitExecution {
  execution_id: string;
  status: 'committed' | string;
  stage_execution_id: string;
  commit: string;
  parent: string;
  branch: string;
  committed_paths: string[];
  commit_identity: { message: string; author_name: string; author_email: string };
  push_performed: boolean;
  hooks_executed: boolean;
}

export interface StoryGitCommitReadyContext {
  story_execution_id: string;
  story_id: string;
  quality_report_id: string;
  quality_report_hash: string;
  story_test_plan_id: string;
  story_test_plan_hash: string;
  source_change_plan_id: string;
  source_change_plan_hash: string;
  exact_paths: string[];
  quality_decision: 'PASS';
  commit_ready: true;
  git_authority_granted?: false;
}

export interface StoryGitCommitPlan {
  schema_id: string;
  schema_version: string;
  commit_plan_id: string;
  commit_plan_hash: string;
  workspace_id: string;
  story_execution_id: string;
  story_id: string;
  branch: string;
  head_before: string;
  exact_paths: string[];
  include_paths: string[];
  exclude_paths: string[];
  expected_git_status: Record<string, string>;
  source_change_plan_id: string;
  source_change_plan_hash: string;
  story_test_plan_id: string;
  story_test_plan_hash: string;
  story_quality_report_id: string;
  story_quality_report_hash: string;
  commit: { message: string; author_name: string; author_email: string };
  approval: { required: true; required_role: 'owner'; stage_approval_required: true; commit_approval_required: true; stage_and_commit_separate: true; authority_source: 'server-rbac-policy-approval'; agent_granted_authority: false; model_route_granted_authority: false };
  traceability: { requirement_ids: string[]; test_evidence_ids: string[] };
  safety: Record<string, boolean>;
  created_at_utc: string;
  expires_at_utc: string;
}

export interface StoryGitStageExecution {
  stage_execution_id: string;
  status: 'STAGED' | 'COMMITTED' | string;
  commit_plan_id: string;
  commit_plan_hash: string;
  stage_approval_id: string;
  index_fingerprint: string;
  staging_manifest: { exact_paths: string[]; git_add_all: false; shell: false };
  push_performed: false;
}

export interface StoryGitCommitRecord {
  commit_record_id: string;
  commit_hash: string;
  parent_hash: string;
  committed_paths: string[];
  message: string;
  author_name: string;
  author_email: string;
  requirement_ids: string[];
  test_evidence_ids: string[];
  traceability_complete: boolean;
  worktree_clean: boolean;
  index_clean: boolean;
  push_performed: false;
  force_push_performed: false;
  rebase_performed: false;
  reset_hard_performed: false;
  shell: false;
  agent_granted_authority: false;
  model_route_granted_authority: false;
  full_regression_started: false;
}

export interface WorkspaceGitBranchPlan {
  schema_id: string;
  plan_id: string;
  plan_hash: string;
  kind: 'branch-create';
  workspace_id: string;
  current_branch: string;
  branch_name: string;
  head_before: string;
  created_at: string;
  expires_at: string;
  preliminary: boolean;
}

export interface GovernedJobOperationalSnapshot {
  phase: string;
  progress_percent: number;
  duration_seconds: number;
  heartbeat_age_seconds: number | null;
  stale: boolean;
  worker_pid_present: boolean;
  retry_of_job_id?: string | null;
  retry_job_ids?: string[];
  reconciled_orphan: boolean;
}

export interface GovernedJobSnapshot {
  job_id: string;
  capability_id: string;
  workspace_id: string;
  status: string;
  risk_class: string;
  dry_run: boolean;
  timeout_seconds: number;
  retry_limit: number;
  retry_count: number;
  heartbeat_interval_seconds: number;
  heartbeat_sequence: number;
  created_at: string;
  updated_at: string;
  last_heartbeat_at: string | null;
  approval_binding_id: string | null;
  supports_cancel: boolean;
  supports_rollback: boolean;
  correlation_id: string;
  parameter_keys: string[];
  artifact_refs: string[];
  evidence_refs: string[];
  runtime_adapter_id: string | null;
  errors: string[];
  result_summary: Record<string, unknown>;
  operational?: GovernedJobOperationalSnapshot;
  story_test_plan_id?: string;
  story_test_plan_hash?: string;
  story_validation_kind?: 'test' | 'build' | 'lint' | string;
  story_validation_status?: string;
}

export interface JobLogEntry { timestamp: string; level: string; phase: string; message: string; }

export interface QualityOperationItem {
  operation_id: string; label: string; capability_id: string; kind: string; risk_class: string; requires_approval: boolean; supports_cancel: boolean; timeout_seconds: number; allowed_keys: string[];
}

export interface QualityJobPlanData {
  job?: GovernedJobSnapshot;
  plan?: { job_id: string; operation_id: string; capability_id: string; parameters: Record<string, unknown>; approval_id?: string | null; timeout_seconds: number };
  plan_ref?: string;
}

export interface AiOperationItem {
  operation_id: string;
  label: string;
  capability_id: string;
  kind: string;
  risk_class: string;
  requires_approval: boolean;
  supports_cancel: boolean;
  timeout_seconds: number;
  allowed_keys: string[];
}


// DEVPL-GSDLC-01-E — actor-neutral Project Status API contract.
export interface GuidedSdlcNextAction {
  action_id?: string;
  kind?: string;
  priority?: number;
  reason_code?: string;
  explanation?: string;
  navigation_target?: string;
  approval_needed?: boolean;
  mutating?: boolean;
  dry_run_required?: boolean;
  available?: boolean;
  disabled_reason?: string | null;
  expected_evidence?: string[];
}


export interface MiasiRequiredControl {
  kind: string;
  artifact_id: string;
  lifecycle: string;
  ready: boolean;
}

export interface MiasiApplicabilityStatus {
  status?: 'APPLICABLE' | 'NOT_APPLICABLE' | 'REVIEW_REQUIRED' | string;
  gate_status?: 'PASS' | 'BLOCK' | string;
  reason_codes?: string[];
  risk_level?: string;
  required_controls?: MiasiRequiredControl[];
  missing_controls?: string[];
  blockers?: Array<Record<string, unknown>>;
  agent_execution_allowed?: boolean;
  rag_execution_allowed?: boolean;
  execution_reason_code?: string;
  reevaluation_required?: boolean;
  project_status_authoritative?: boolean;
  blocking_scope?: string;
  project_decision?: Record<string, unknown>;
  context_source?: string;
}

export interface GuidedSdlcProjectStatus {
  workspace_id?: string;
  project_id?: string;
  phase?: string;
  current_step?: string;
  lifecycle_status?: string;
  progress?: Record<string, unknown>;
  mipsoftware?: Record<string, unknown>;
  miasi?: MiasiApplicabilityStatus;
  artifact_readiness?: Record<string, unknown>;
  planning?: Record<string, unknown>;
  blockers?: Array<Record<string, unknown>>;
  pending_approvals?: Array<Record<string, unknown>>;
  quality?: Record<string, unknown>;
  git?: Record<string, unknown>;
  revalidation?: Record<string, unknown>;
  model_budget?: Record<string, unknown>;
  freshness?: Record<string, unknown>;
  source_refs?: string[];
  pre_code_profile?: { available?: boolean; state_status?: string; mandatory_stages_total?: number; mandatory_stages_frozen?: number; percent?: number; all_stages_frozen?: boolean; current_stage_id?: string | null; strict_readiness_status?: string; pre_code_ready?: boolean; next_boundary?: string; miasi?: MiasiApplicabilityStatus; [key: string]: unknown };
  reason?: string | null;
}

export interface WorkflowStatusProjection {
  schema: 'MP132.R01.13.workflow-status.v1';
  status: 'READY' | 'PENDING' | 'BLOCKED' | 'UNKNOWN';
  gate_ui_state: string;
  next_action_id: string;
  next_action_reason: string;
  source_state_fingerprint: string | null;
  terminal_ready: boolean;
  terminal_cta_enabled: boolean;
  continue_cta_enabled: boolean;
  read_only: true;
  source_authority: string;
}

export interface GuidedSdlcProjectStatusResponseData {
  workflow_status?: WorkflowStatusProjection;
  ui_state: 'READY' | 'EMPTY' | 'BLOCKED' | 'REVALIDATION_REQUIRED' | 'STALE' | 'UNKNOWN' | string;
  workspace_id?: string | null;
  project_status: GuidedSdlcProjectStatus;
  next_action: GuidedSdlcNextAction;
  read_only: boolean;
  actor_neutral: boolean;
  network_used: boolean;
  external_api_used: boolean;
  mutations_performed: boolean;
}

export interface StepActionDisabledReason {
  code: string;
  message: string;
  authority: string;
}

export interface StepActionPrerequisite {
  prerequisite_id: string;
  satisfied: boolean;
  reason: string;
}

export interface StepActionEstimate {
  applicable: boolean;
  value: number | null;
  unit: string;
  reason: string;
}

export interface StepActionCard {
  action_id: string;
  kind: 'MANUAL' | 'PASTE' | 'UPLOAD_IMPORT' | 'EXTERNAL_EDITOR' | 'AGENT' | 'RAG' | 'TYPED_OPERATION' | string;
  label: string;
  purpose: string;
  availability: 'AVAILABLE' | 'UNAVAILABLE' | string;
  executable: boolean;
  disabled_reasons: StepActionDisabledReason[];
  prerequisites: StepActionPrerequisite[];
  required_roles: string[];
  effective_roles: string[];
  risk: { level?: string; policy_refs?: string[] };
  side_effects: string[];
  approval_required: boolean;
  network_required: boolean;
  external_api_required: boolean;
  cost: StepActionEstimate;
  tokens: StepActionEstimate;
  rank: number;
  recommended: boolean;
  navigation_target?: string | null;
  configuration_target?: string | null;
  typed_operation_id?: string | null;
  api_route_id?: string | null;
  source_refs: string[];
  agent_descriptor?: {
    step_id?: string; agent_role_id?: string | null; display_name?: string; runtime_agent_id?: string; enabled?: boolean; reason?: string;
    required_model_capabilities?: string[]; missing_model_capabilities?: string[]; tool_allowlist?: string[]; limits?: Record<string, unknown>;
    policy_status?: string; human_review_required?: boolean; approval_authority?: string; model_route_grants_tool_permission?: boolean;
    tool_execution_authority?: boolean; execution_enabled_in_07_a?: boolean;
  } | null;
}

export interface StepActionAdvisorDecision {
  workspace_id: string;
  current_step: string;
  status: 'PASS' | 'BLOCK' | string;
  recommended_action_id?: string | null;
  actions: StepActionCard[];
  decision_fingerprint: string;
  authority: Record<string, unknown>;
  safety: Record<string, unknown>;
}

export interface GuidedSdlcStepActionsResponseData {
  ui_state: 'READY' | 'BLOCKED' | string;
  workspace_id?: string | null;
  current_step?: string | null;
  advisor?: StepActionAdvisorDecision | null;
  read_only: boolean;
  actor_neutral: false;
  server_authoritative: true;
  network_used: false;
  external_api_used: false;
  model_execution_used?: false;
  mutations_performed: false;
  source_mutations_performed: false;
}

export interface AuthPrincipal {
  actor_id: string;
  username: string;
  display_name: string;
  roles: string[];
  workspace_scopes: string[];
  auth_method: string;
}

export interface AuthSessionContext {
  authenticated: true;
  principal: AuthPrincipal;
  created_at: string;
  last_seen_at: string;
  absolute_expires_at: string;
  idle_timeout_seconds: number;
  rotation_counter: number;
  session_secret_exposed?: false;
}

export interface AuthBootstrapStatus {
  ok: boolean;
  first_run_required: boolean;
  runtime_auth_store: string;
  runtime_store_version: number;
  remote_login_enabled: boolean;
  public_api_enabled: boolean;
}

export interface AuthSessionStatus {
  ok: boolean;
  state: 'missing' | 'unknown' | 'active' | 'expired' | 'revoked' | 'stale' | string;
  authenticated: boolean;
  reason_code: string;
  secret_exposed: false;
}

export interface AuthSessionEnvelope { ok: boolean; session: AuthSessionContext; }


export type ProjectEntryMode = 'CREATE_NEW' | 'OPEN_EXISTING' | 'IMPORT_GIT';
export interface ProjectEntryDryRunData { dry_run?: Record<string, unknown>; bootstrap_plan?: Record<string, unknown>; writes_performed?: boolean; network_used?: boolean; }

export interface ArtifactDraftRevisionSummary {
  revision: number;
  revision_sha256: string;
  parent_revision_sha256?: string | null;
  content_sha256: string;
  event: 'SAVE' | 'AUTOSAVE' | 'RECOVER' | string;
  actor: string;
  actor_role: string;
  created_at: string;
  recovered_from_sha256?: string | null;
  lifecycle_state: 'DRAFT';
  source_type: 'MANUAL';
  agent_provenance?: AgentProvenanceRecord | null;
}

export interface ArtifactDraftRevision extends ArtifactDraftRevisionSummary {
  content: string;
  session_principal: string;
  source_preimage_sha256: string;
  approved_evidence: false;
  source_mutations_performed: false;
}

export interface ArtifactDraftRecord {
  schema_id: 'devpilot.gsdlc04b.artifact_draft_store_record.v1';
  workspace_id: string;
  document_id: string;
  relative_path: string;
  extension: '.md' | '.json' | string;
  source_type: 'MANUAL';
  lifecycle_state: 'DRAFT';
  source_preimage_sha256: string;
  base_commit: string;
  author_actor: string;
  author_role: string;
  session_principal: string;
  active: boolean;
  current_revision_sha256?: string | null;
  created_at: string;
  updated_at: string;
  revisions: ArtifactDraftRevision[];
  source_conflict?: boolean;
  approved_evidence: false;
  source_mutations_performed: false;
}

export type AgentAssistOperation = 'generate_draft' | 'rewrite_selection' | 'critique' | 'improve' | 'transform_imported_source';
export type AgentAssistMode = 'mock' | 'fake-local';
export type AgentAssistDecision = 'ACCEPT' | 'REJECT' | 'MODIFY';

export interface AgentProvenanceRecord {
  schema_id: 'devpilot.gsdlc07c.agent_provenance.v1';
  proposal_id: string;
  plan_id: string;
  operation: AgentAssistOperation;
  agent_role_id?: string | null;
  runtime_agent_id?: string | null;
  runtime_mode?: string | null;
  provider_id?: string | null;
  model_id?: string | null;
  access_route_id?: string | null;
  context_pack_id?: string | null;
  context_pack_sha256?: string | null;
  citations: unknown[];
  estimated_tokens?: number | null;
  estimated_cost_usd?: number | null;
  cost_state?: string | null;
  output_sha256: string;
  decision: string;
  human_review_required: true;
  model_output_untrusted: true;
  approval_state: 'not-requested';
  approved_transition: false;
  frozen_transition: false;
  network_used: false;
  external_api_used: false;
  source_mutations_performed: false;
}

export interface AgentAssistPlan {
  schema_id: 'devpilot.gsdlc07c.agent_assist_plan.v1';
  plan_id: string;
  plan_sha256: string;
  operation: AgentAssistOperation;
  mode: AgentAssistMode;
  instruction: string;
  document: Record<string, unknown>;
  selection: { start?: number | null; end?: number | null };
  agent: Record<string, unknown>;
  runtime: Record<string, unknown>;
  model_route: Record<string, unknown>;
  context: { status?: string; sources?: Array<Record<string, unknown>>; citations?: unknown[]; selected_tokens?: number | null; [key: string]: unknown };
  limits: Record<string, unknown>;
  cost: Record<string, unknown>;
  created_at: string;
  network_used: false;
  external_api_used: false;
  source_mutations_performed: false;
  approval_state: 'not-requested';
}

export interface AgentAssistProposal {
  schema_id: 'devpilot.gsdlc07c.agent_assist_proposal.v1';
  proposal_id: string;
  proposal_sha256: string;
  plan_id: string;
  plan_sha256: string;
  operation: AgentAssistOperation;
  status: 'PROPOSED' | 'DECIDED';
  proposed_content: string;
  proposal_text: string;
  critique: string[];
  diff: string;
  provenance: AgentProvenanceRecord;
  decision?: Record<string, unknown> | null;
  untrusted_output: true;
  human_review_required: true;
  source_mutations_performed: false;
  workspace_writes_performed: false;
  network_used: false;
  external_api_used: false;
}

export type ArtifactImportSourceType = 'PASTE' | 'UPLOAD' | 'IMPORT';

export interface ArtifactImportPreview {
  preview_sha256: string;
  source_type: ArtifactImportSourceType;
  relative_path: string;
  extension: '.md' | '.json';
  original_filename?: string | null;
  declared_mime?: string | null;
  original_size_bytes: number;
  encoding: string;
  source_label?: string | null;
  source_reference?: string | null;
  original_sha256: string;
  normalized_sha256: string;
  destination_exists: boolean;
  destination_preimage_sha256?: string | null;
  normalized_content: string;
  diff: string;
  secret_warning: boolean;
  secret_values_exposed: false;
}

export interface ArtifactImportRecord {
  schema_id: 'devpilot.gsdlc04c.artifact_import_record.v1';
  import_id: string;
  workspace_id: string;
  relative_path: string;
  extension: '.md' | '.json';
  source_type: ArtifactImportSourceType;
  lifecycle_state: 'DRAFT';
  original_filename?: string | null;
  declared_mime?: string | null;
  original_size_bytes: number;
  source_label?: string | null;
  source_reference?: string | null;
  original_sha256: string;
  normalized_sha256: string;
  encoding: string;
  normalized_content: string;
  destination_exists: boolean;
  destination_preimage_sha256?: string | null;
  preview_sha256: string;
  diff: string;
  artifact: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  source_mutations_performed: false;
  workspace_writes_performed: false;
  runtime_store_write: true;
  network_used: false;
  external_api_used: false;
  secret_warning: false;
}

export interface ArtifactReviewFinding {
  id: string;
  message: string;
  severity: 'info' | 'warning' | 'fail' | 'block' | 'error';
  line?: number | null;
  section?: string | null;
  metadata?: Record<string, unknown>;
}

export interface ArtifactReviewRecord {
  schema_id: 'devpilot.gsdlc04d.artifact_review_record.v1';
  review_id: string;
  source_kind: 'IMPORT' | 'MANUAL';
  source_ref: string;
  workspace_id: string;
  status: 'FINDINGS' | 'APPROVAL_REQUIRED' | 'APPROVED' | 'FROZEN' | 'REVALIDATION_REQUIRED';
  relative_path: string;
  content_sha256: string;
  base_sha256: string;
  findings: ArtifactReviewFinding[];
  validation: Record<string, unknown>;
  plan?: Record<string, any> | null;
  artifact: Record<string, any>;
  execution_id?: string;
  approval_id?: string;
  approved_sha256?: string;
  freeze_record?: Record<string, unknown>;
  reconciliation?: {
    status?: 'UNCHANGED' | 'REVALIDATION_REQUIRED';
    change_kind?: 'unchanged' | 'modified' | 'renamed' | 'deleted';
    original_relative_path?: string;
    detected_relative_path?: string | null;
    previous_approved_sha256?: string | null;
    current_normalized_sha256?: string | null;
    approval_valid?: boolean;
    auto_reverted?: boolean;
    hidden_merge?: boolean;
    git_branch_at_freeze?: string | null;
    git_branch_current?: string | null;
    branch_changed?: boolean;
    git_head_current?: string | null;
    git_status_porcelain?: string;
    git_diff?: string;
    source_provenance?: Record<string, unknown>;
    checked_at?: string;
  };
  approval_valid: boolean;
}


export interface PreCodeSemanticItem {
  id: string;
  kind: 'ACTOR' | 'OUTCOME' | 'CAPABILITY' | 'CONSTRAINT' | 'CONTEXT' | 'OPEN_QUESTION' | string;
  statement: string;
  source_excerpt?: string;
  source_ref?: string;
  confidence_class?: 'EXPLICIT' | 'DERIVED_SAFE' | 'AMBIGUOUS' | string;
  owner_confirmed?: boolean;
  status: 'CANDIDATE' | 'CONFIRMED' | 'REJECTED' | 'OPEN' | string;
  related_item_ids?: string[];
  critical?: boolean;
  decision?: string;
  required_stage?: 'product-vision' | 'scope' | 'requirements' | string;
}

export interface PreCodeSemanticModel {
  schema_id: string;
  generator?: string;
  workspace_id: string;
  source_refs?: Array<Record<string, unknown>>;
  business_context: string;
  actors: PreCodeSemanticItem[];
  outcomes: PreCodeSemanticItem[];
  capabilities: PreCodeSemanticItem[];
  constraints: PreCodeSemanticItem[];
  open_questions: PreCodeSemanticItem[];
  decisions?: Record<string, string>;
  owner_semantic_reviewed: boolean;
  quality_state: 'REVIEW_REQUIRED' | 'DRAFT_READY' | 'CONFIRMED' | string;
  semantic_model_sha256?: string;
}

// DEVPL-GSDLC-05-E / GSDLC-13-C — server-authoritative pre-code wizard with governed MANUAL/IMPORT and deterministic local DEVPL_MOCK for C-01.
export interface PreCodeWizardStage {
  operative?: boolean;
  professional_status?: string;
  availability_reason?: string | null;
  mip_stage?: string | null;
  authoring_binding?: Record<string, unknown> | null;
  candidate_revision?:string;
  upstream_revalidation_required?: boolean;
  stage_id: string;
  order: number;
  label: string;
  relative_path: string;
  profile_id: string;
  advisor_step: string;
  allowed_modes: Array<'MANUAL' | 'IMPORT' | 'DEVPL_MOCK' | 'LOCAL_MODEL' | 'IE_D' | 'IE_E'>;
  status: 'MISSING' | 'DRAFT' | 'FINDINGS' | 'APPROVAL_REQUIRED' | 'APPLIED' | 'FROZEN' | string;
  mode?: 'MANUAL' | 'IMPORT' | 'DEVPL_MOCK' | 'LOCAL_MODEL' | null;
  draft_content?: string | null;
  derivation?: { generation_epoch?:string; ux01_quality?:ArtifactQualityDto; schema_id?: string; mode?: string; provider?: string; model?: string; network_used?: boolean; external_api_used?: boolean; cost_usd?: number; model_execution_used?: boolean; agent_execution_used?: boolean; rag_execution_used?: boolean; rag_grounding_status?: string; rag_context_pack_id?: string; rag_context_pack_sha256?: string; rag_citations?: Array<Record<string, unknown>>; source_refs?: Array<Record<string, unknown>>; source_context_sha256?: string; canonical_input_sha256?: string; generated_content_sha256?: string; owner_edited?: boolean; owner_edited_content_sha256?: string; owner_review_required?: boolean; approval_required_before_source_write?: boolean; decision_summary?: Array<{ adr_id: string; title: string; decision: string; status: string; selection_basis?: string }> } | null;
  content_sha256?: string | null;
  base_sha256?: string | null;
  review_id?: string | null;
  plan_id?: string | null;
  plan_hash?: string | null;
  diff?: { format: 'unified'; content: string; sha256: string; bytes: number; additions: number; deletions: number; hunks: number; changed_lines: number; truncated: boolean } | null;
  execution_id?: string | null;
  approval_id?: string | null;
  approved_sha256?: string | null;
  findings?: Array<Record<string, unknown>>;
  validation?: Record<string, unknown>;
}

export interface PreCodeReadiness {
  operative_stages_total?: number;
  planned_stages_total?: number;
  profile_id: string;
  strict: boolean;
  scope: string;
  status: 'PASS' | 'BLOCK' | string;
  pre_code_ready: boolean;
  mandatory_stages_total: number;
  mandatory_stages_frozen: number;
  artifacts: Array<Record<string, unknown>>;
  blockers: Array<Record<string, unknown>>;
  historical_global_readiness_replaced: false;
}

export interface ArchitectureAdrBundleProjection {
  schema_id?: string;
  status: 'NOT_APPLICABLE' | 'REQUIRED' | 'PLANNED' | 'APPROVAL_PENDING' | 'APPLIED' | 'BLOCK' | string;
  required: boolean;
  ready: boolean;
  architecture_sha256?: string;
  architecture_approval_id?: string;
  plan_id?: string | null;
  plan_hash?: string | null;
  approval_id?: string | null;
  execution_id?: string | null;
  exact_paths?: string[];
  adrs: Array<{ adr_id: string; title: string; relative_path: string; proposed_sha256?: string; source_state?: string }>;
  message?: string;
}

export interface TechnologyDecisionProjection {
  schema_id: string;
  status: 'BLOCK' | 'REVIEW_REQUIRED' | string;
  read_only: true;
  semantic_quality_certified: false;
  source_mutations_performed: false;
  dependency_installation_performed: false;
  separate_technology_approval_required: false;
  candidate_content_sha256: string;
  upstream_refs: Array<{ stage: string; sha256: string; path?: string }>;
  technology_excerpt: string;
  material_adr_count: number;
  material_adr_applicability: string;
  adrs: Array<{ adr_id: string; title: string; proposal: string; rationale: string; alternatives: string; consequences: string; cost: string; support: string; security: string; relative_path: string; source_section_sha256: string; disposition: string }>;
  findings: Array<{ rule_id: string; severity: 'BLOCK' | 'REVIEW_REQUIRED' | string; message: string }>;
  approval_lineage: { state: string; architecture_approval_id?: string | null; architecture_sha256?: string | null };
}


export type ArchitectureDocumentKind = 'architecture'|'technology_options'|'adr';
export interface ArtifactQualitySnapshot {
  quality_level:string; handoff_ready?:boolean; professional_reviewed?:boolean;
  sources?:unknown[]; findings:Array<{id:string;severity:string;section_id:string;why:string;suggested_fix:string}>;
}
export interface ArtifactQualityDto {current:ArtifactQualitySnapshot;before_owner:ArtifactQualitySnapshot;}
export interface ArchitectureDocument {
  content:string;status:string;source:string;sha256:string;can_edit:boolean;
  candidate_id?:string;generation_epoch?:string;error_code?:string;quality?:ArtifactQualityDto|null;
}
export interface AuthoringCandidate {
  status?:string;candidate_sha256?:string;candidate_id?:string;generation_epoch?:string;
  content?:string;model?:string;human_review_required?:boolean;origin?:string;
  revision_of_sha256?:string;created_by?:string;quality?:ArtifactQualityDto;
}

export interface R0304LocalAuthoringProjection {
  activity?: Array<{kind?:string;status?:string;candidate_id?:string;model?:string;started_at?:string;elapsed_ms?:number;error_code?:string}>;
  status: string;
  selected_option_id?: string | null;
  architecture_reconciled: boolean;
  technology?: AuthoringCandidate;
  adr?: AuthoringCandidate;
  technology_path?: string;
  adr_path?: string;
}

export interface AuthoringDReviewProjection {
  schema: string;
  status: string;
  q1_status: string;
  q2_status: string;
  findings: { code: string; severity: string; reason: string }[];
  candidate_id?: string;
  raw_sha256?: string;
  fidelity_status?: string;
  approval_allowed: false;
  freeze_allowed: false;
  source_write_allowed: false;
  professional_verified: false;
  owner_approved: false;
}

export interface AuthoringDLifecycleProjection {
  status: string; allowed_actions: string[]; fixture_sha256: string; fixture_text?: string | null;
  candidate_text?: string; candidate_sha256?: string | null; parent_candidate_id?: string;
  child_candidate_id?: string; q1_status?: string; q2_status?: string; q2_d_status?: string;
  plan_expires_at?: string; approval_expires_at?: string; post_owner_status?: string; review_id?: string | null; plan_id?: string | null; plan_hash?: string | null;
  approval_id?: string | null; approval_status?: string; execution_id?: string | null;
  frozen_sha256?: string | null; diff?: {content?:string} | string | null;
  successor?: Record<string,unknown> | null; professional_verified: false;
  recovery?: {execution_id?: string | null; observation: string; retry_allowed: false};
}
export interface AuthoringDProjection {
  lifecycle_d?: AuthoringDLifecycleProjection;
  review_d?: AuthoringDReviewProjection;
  enabled: true;
  status: string;
  allowed_actions: string[];
  job: { job_id: string; revision: number; phase: string; correlation_id: string; raw_sha256: string | null } | null;
  raw: string | null;
  next_action: string;
  professional_verified: false;
  source_write_allowed: false;
}

export interface PreCodeWizardProjection {
  authoring_block_plan?: {block:string;scope:string;note:string;budget_authorized:boolean;families:{stage_id:string;label:string;profile:string;status:string;known_bytes:number;future_sources:number;estimated_source_bytes:number[];wire_scenarios?:{future_document_bytes:number;source_bytes:number;source_plus_candidate_bytes:number;wire_limit:number;status:string}[];source_byte_ceiling:number;professional_execution:string;sources:{source_id:string;status:string;bytes?:number}[]}[]};
  catalog_kind?: 'LEGACY' | 'SUCCESSOR';
  catalog_version?: string;
  catalog_selection?: {schema: string; version: string; sha256: string} | null;
  authoring_d?: AuthoringDProjection;
  authoring_local?: {status:string;required_sources?:string[];confirmed_sources?:{id:string;sha256:string;source_ref:string;text?:string;state?:string}[];source_resolution?:{reason?:string|null};allowed_actions?:string[]};
  authoring_e?: {reusable_preferences?:boolean;preference_needs_review?:boolean;reviewed_refinement_plan?:Record<string,unknown>;quality_disposition?:string;authority_plan?:Record<string,unknown>;authority_plan_sha256?:string;project_budget_cap_micro_usd?:number;project_budget_cap_locked?:boolean;result_sha256?:string;same_raw_evaluation?:{allowed:boolean;status:string;reason:string;decision_sha256?:string;additional_cost_upper_micro_usd?:number;original_cost_micro_usd?:number;expires_at?:number};source_resolution?:{required:number;verified:number;pending:number;reason?:string|null};base_estimate_micro_usd?:number;cycle_authorized_max_micro_usd?:number|null;refiner?:string;budget_advisory?:boolean;consent?:{effective:boolean;historically_confirmed:boolean;revoked:boolean;expired:boolean;new_confirmation_required:boolean};configuration_read_only?:boolean;authority_diagnostics?:Record<string,boolean>;secondary_evaluator?:string;configuration_options?:{models:{id:string;provider:string;provider_id?:string;model_id?:string;canonical_model_id?:string;model_version?:string;reeval_eligible?:boolean;pilot_refinement_pending?:boolean;display_name?:string;refiner_eligible?:boolean;secondary_eligible?:boolean;eligibility_reason?:string;historical_route?:string;access_route?:string;configured_roles?:string[];author_eligible:boolean;evaluator_eligible:boolean;credential_present:boolean}[];evaluation_modes:{id:string;eligible:boolean;reason:string}[]};confirmed_sources?:{id:string;text?:string;sha256:string;source_ref:string;state?:string}[];business_need?:string;required_sources?:string[];source_ids?:string[];obligations?:string[];evidence_links?:{obligation:string;source_id:string;quote:string}[];status:string;mode:string;author:string;evaluator:string;initial_candidates:number;network_enabled:boolean;allowed_actions:string[];budget_status:string;professional_verified:false;next_action:string;strategy?:string;binding_sha256?:string;source_set_sha256?:string;reserve_micro_usd?:number;cap_micro_usd?:number;remaining_micro_usd?:number;refinement?:boolean;owner_review?:Record<string,unknown>|null;result?:Record<string,unknown>|null;budget?:Record<string,unknown>|null};
  project_name?:string;
  architecture_inference_pending?:boolean;
  architecture_workbench_documents?:Record<ArchitectureDocumentKind,ArchitectureDocument>;
  schema_id: string;
  profile_id: string;
  readiness_semantics: string;
  workspace_id: string;
  status: 'NOT_STARTED' | 'IN_PROGRESS' | 'PRE_CODE_READY' | 'BLOCKED' | string;
  current_stage_id?: string | null;
  current_stage_order?: number | null;
  stages: PreCodeWizardStage[];
  semantic_model?: PreCodeSemanticModel | null;
  advisor?: StepActionAdvisorDecision | null;
  miasi: {
    status: string;
    gate_status: string;
    reason_codes: string[];
    risk_level: string;
    blockers: Array<Record<string, unknown>>;
    reevaluation_required: boolean;
  };
  readiness: PreCodeReadiness;
  architecture_adr_bundle?: ArchitectureAdrBundleProjection;
  technology_decision?: TechnologyDecisionProjection | null;
  r03_04_authoring?: R0304LocalAuthoringProjection | null;
  transition_trace_ref: string;
  server_authoritative: true;
  normal_user_powershell_required: 0;
  external_operator_project_writes: 0;
  network_used: false;
  external_api_used: false;
  model_execution_used: false;
  agent_execution_used: false;
  rag_execution_used: false;
  deterministic_local_derivation_available?: boolean;
}

export interface PreCodeWizardResponseData {
  pre_code: PreCodeWizardProjection;
}



export interface PlanningAuthoringResponseData {
  planning_authoring: {
    workspace_id?: string;
    pre_code_ready?: boolean;
    authority?: Record<string, unknown>;
    provider?: { provider_id?: string; strategy_id?: string; model_id?: string | null; status?: string; provider_family?: string; model_execution_used?: boolean; agent_execution_used?: boolean; rag_execution_used?: boolean; network_used?: boolean; external_api_used?: boolean; cost_usd?: number; human_review_required?: boolean; approval_authority?: string; future_provider_slots?: string[] };
    templates?: { roadmap?: Record<string, unknown> | null; backlog?: Record<string, unknown> | null; sprint?: Record<string, unknown> | null };
    lifecycle?: { roadmap?: string; backlog?: string; sprint?: string };
    availability?: Record<string, unknown>;
    recommended_next?: string;
    runtime_only?: boolean;
    source_mutations_performed?: false;
    network_used?: false;
    external_api_used?: false;
  };
}

// DEVPL-GSDLC-08-B — governed Roadmap Workbench.
export interface RoadmapProposalRequest {
  mode: 'DEVPL_LOCAL' | 'MANUAL' | 'IMPORT' | 'AGENT';
  roadmap: Record<string, unknown>;
  required_requirement_ids: string[];
  required_risk_ids: string[];
  source_label?: string;
}

export interface RoadmapWorkbenchProjection {
  workspace_id?: string;
  status?: string;
  roadmap?: Record<string, unknown> | null;
  review?: Record<string, unknown> | null;
  advisor?: StepActionAdvisorDecision | null;
  runtime_only?: boolean;
  source_mutations_performed?: false;
  network_used?: false;
  external_api_used?: false;
  model_execution_used?: false;
  server_authoritative?: true;
}

export interface RoadmapWorkbenchResponseData {
  roadmap_workbench: RoadmapWorkbenchProjection | Record<string, unknown>;
}


export interface BacklogProposalRequest {
  mode: 'MANUAL' | 'DERIVED' | 'AGENT';
  backlog: Record<string, unknown>;
  required_requirement_ids: string[];
  roadmap_milestone_ids: string[];
  known_adr_ids: string[];
  known_risk_ids: string[];
  known_test_intent_ids: string[];
  source_label?: string;
}

export interface BacklogWorkbenchResponseData { backlog_workbench: Record<string, unknown>; }

export interface SprintProposalRequest {
  sprint_plan: Record<string, unknown>;
  backlog: Record<string, unknown>;
  dependencies: Array<Record<string, unknown>>;
}

export interface SprintPlannerResponseData { sprint_planner: Record<string, unknown>; }

export interface PlanningClosureResponseData {
  planning_closure: {
    workspace_id?: string;
    journey_state?: 'PRE_CODE_READY' | 'PLANNING' | 'IMPLEMENTING_READY' | string;
    required_planning_coverage_percent?: number;
    blockers?: Array<Record<string, unknown>>;
    roadmap?: Record<string, unknown>;
    backlog?: Record<string, unknown>;
    sprint?: Record<string, unknown>;
    trace_graph?: { nodes?: Array<Record<string, unknown>>; edges?: Array<Record<string, unknown>>; coverage_percent?: number };
    next_action?: Record<string, unknown>;
    effective_roles?: string[];
    runtime_only?: boolean;
    server_authoritative?: boolean;
    source_mutations_performed?: false;
    network_used?: false;
    external_api_used?: false;
  };
}

export interface StoryQualityFinding {
  finding_id: string;
  origin: string;
  severity: 'S0'|'S1'|'S2'|'S3';
  message: string;
  source_ref?: string;
  status: string;
  waivable: boolean;
  waived?: boolean;
  waiver_id?: string | null;
  blocking?: boolean;
}

export interface StoryQualityReport {
  schema_id: string;
  report_id: string;
  report_hash: string;
  inputs_hash: string;
  story_test_plan_id: string;
  story_test_plan_hash: string;
  story_execution_id?: string;
  story_id?: string;
  decision: 'PASS'|'BLOCK';
  commit_ready: boolean;
  stale?: boolean;
  findings: StoryQualityFinding[];
  severity_counts: Record<string, number>;
  required_job_results: GovernedJobSnapshot[];
  waiver_decisions: Array<Record<string, unknown>>;
  remediation_advisor: Record<string, unknown>;
  provenance: Record<string, unknown>;
  policy: Record<string, unknown>;
}

export interface StoryQualityRemediationTrace {
  trace_id: string;
  source_report_id: string;
  source_report_hash: string;
  finding_id: string;
  mode: 'manual'|'agent';
  status: string;
  story_test_plan_id: string;
  story_test_plan_hash: string;
  source_change_handoff: Record<string, unknown>;
  step_action_advisor: Record<string, unknown>;
  agent_proposal?: Record<string, unknown> | null;
  tool_authority: Record<string, unknown>;
  retest?: Record<string, unknown> | null;
}


export type ReleaseReadinessState = 'RELEASE_READY' | 'BLOCKED' | 'UNKNOWN';

export interface ReleaseReadinessBlocker {
  blocker_id: string;
  severity: string;
  title: string;
  owner: string;
  evidence_ref: string;
  policy_source: string;
  next_action: string;
  pending_approval: boolean;
  state: string;
}

export interface ReleaseReadinessProjection {
  schema_id: string;
  schema_version: string;
  workspace_id: string;
  state: ReleaseReadinessState;
  release_ready: boolean;
  blockers: ReleaseReadinessBlocker[];
  blockers_total: number;
  missing_or_unknown_evidence: boolean;
  next_action: { action_id: string; title: string; owner: string; evidence_ref: string; mutating: boolean };
  evidence: Record<string, unknown>;
  release_authority: {
    allowed: boolean;
    effective_roles: string[];
    release_roles: string[];
    approval_required_later: boolean;
    readiness_is_release_approval: boolean;
    model_or_agent_can_approve: boolean;
  };
  claims: {
    scope: string;
    enterprise_ready_claim: boolean;
    compliance_certification_claim: boolean;
    public_release_claim: boolean;
    forbidden_claims_enabled: string[];
  };
  safety: Record<string, boolean>;
}

export interface ReleasePackagePlan {
  plan_id: string;
  plan_hash: string;
  release_version: string;
  source_authority: { commit: string; tree: string; branch: string; dirty_tracked: boolean };
  expected_package_path: string;
  dry_run: boolean;
  network_used: boolean;
  external_api_used: boolean;
  publish_performed: boolean;
  arbitrary_shell_used: boolean;
}

export interface ReleasePackageResult {
  schema_version: string;
  manifest_id: string;
  status: 'PASS' | string;
  source_authority: { commit: string; tree: string; branch: string; dirty_tracked: boolean };
  artifact: { path: string; sha256: string; size_bytes: number; file_count: number };
  included_files_total: number;
  excluded_files_total: number;
  checksums: { path: string; sha256: string; entries: Record<string, string> };
  sbom: { path: string; sha256: string; format: string; coverage: string };
  release_manifest: { path: string; sha256: string };
  reproducibility: { path: string; status: string; package_byte_reproducible: boolean; sbom_semantically_reproducible: boolean };
  safety: Record<string, boolean>;
  limitations: string[];
  artifacts?: Record<string, string>;
}

export interface ReleaseLifecyclePlan {
  plan_id: string;
  plan_hash: string;
  operation: string;
  source_authority: { commit: string; tree: string; branch: string; dirty_tracked: boolean };
  target: string;
  dry_run: boolean;
  [key: string]: unknown;
}

export interface ReleaseLifecycleStatus {
  state: 'NOT_STARTED' | 'INSTALLED' | 'ROLLBACK_REQUIRED' | 'ROLLBACK_VERIFIED' | string;
  lifecycle: Record<string, unknown>;
}

export interface ReleaseVersionDecision {
  schema_version: string;
  status: string;
  decision: string;
  version: string;
  tag_name: string;
  pyproject_version: string;
  package_version: string;
  decision_hash: string;
  source_authority: { commit: string; tree: string; branch: string; dirty_tracked: boolean };
  provenance: Record<string, unknown>;
}

export interface ReleaseTagPlan {
  plan_id: string;
  plan_hash: string;
  version: string;
  tag_name: string;
  message: string;
  source_authority: { commit: string; tree: string; branch: string; dirty_tracked: boolean };
  release_notes_path: string;
  release_notes_sha256: string;
  approval_required: boolean;
  approval_roles: string[];
  annotated: boolean;
  dry_run: boolean;
}

export interface ReleaseApproval {
  status: string;
  approval_id: string;
  plan_id: string;
  plan_hash: string;
  tag_name: string;
  target_commit: string;
  actor: string;
  actor_roles: string[];
  expires_at_utc: string;
  model_or_agent_authority: boolean;
}

export interface ReleaseMetadataStatus {
  state: string;
  version_decision?: ReleaseVersionDecision | null;
  tag_plan?: ReleaseTagPlan | null;
  release_approval?: ReleaseApproval | null;
  tag_verification?: Record<string, unknown> | null;
  release_notes_path?: string | null;
  authority: Record<string, unknown>;
  safety: Record<string, unknown>;
}

export interface ReleaseClosureGraph {
  schema_version: string;
  release_scope: string;
  state: 'BLOCKED'|'READY_TO_FINALIZE';
  ready_to_finalize: boolean;
  next_action: string;
  graph_hash: string;
  source_authority: { commit: string; tree: string; branch: string; dirty_tracked: boolean } | null;
  nodes: Record<string, Record<string, unknown>>;
  blockers: Array<{ id: string; message: string }>;
  metadata: Record<string, unknown>;
  normal_user_external_script: number;
  push_performed: boolean;
  publish_performed: boolean;
  deploy_performed: boolean;
}
export interface FinalReleaseStatus {
  status: 'RELEASED';
  release_scope: 'LOCAL_ONLY';
  graph_hash: string;
  workspace_id: string;
  project_id: string;
  source_commit: string;
  tag_name: string;
  tag_target_commit: string;
  engineering_state_mode: string;
  normal_user_external_script: number;
}
export interface ReleaseClosureStatus {
  release_closure: ReleaseClosureGraph;
  final_release_status?: FinalReleaseStatus | null;
  safety: Record<string, unknown>;
}

// GSDLC-12-A durable recovery / resumability contracts.
export interface RecoveryPendingWork { work_id:string; kind?:string; status?:string; sensitive?:boolean; safe_to_resume?:boolean; approval_id?:string|null; approval_actor?:string|null; approval_expires_at?:string|null; bound_git_head?:string|null; recovery_state?:'SAFE_TO_RESUME'|'REVALIDATION_REQUIRED'|'ABORTED_REQUIRES_REPLAN'|'COMPLETED'|string; reason_code?:string; auto_execute?:false; }
export interface RecoveryStatusData { recovery: { state:string; workspace_id?:string; project_id?:string; current_step?:string; checkpoint?:Record<string,unknown>|null; pending_work?:RecoveryPendingWork[]; session_changed?:boolean; actor_changed?:boolean; git_match?:boolean|null; next_action?:string; browser_storage_authority:false; runtime_db_snapshot_used:false; auto_resume_mutation?:false; }; locks:{workspace_id?:string;locks?:Array<Record<string,unknown>>;locks_total?:number;auto_force_unlock?:false}; project_status_coherence?:{lifecycle_status?:string;aggregate_ui_state?:string;display_state?:string;non_authoritative_gap_count?:number;authoritative_blocker_count?:number;contradictory_message_present?:boolean}; authority?:{server_side?:true;browser_storage_authority?:false;runtime_db_snapshot_used?:false;roles?:string[]}; safety?:Record<string,unknown>; }


// GSDLC-12-B branch/external-edit reconciliation contracts.
export interface WorkspaceDriftChange { kind:'MODIFY'|'ADD'|'DELETE'|'RENAME'|'UNTRACKED'|string; status?:string; path:string; old_path?:string|null; baseline_hash?:string|null; current_hash?:string|null; linked_to_engineering_authority?:boolean; }
export interface WorkspaceDriftSnapshot { schema_id?:string; schema_version?:string; workspace_id?:string; baseline_present?:boolean; head_relation?:string; branch_switched?:boolean; engineering_state_changed?:boolean; worktree_dirty?:boolean; current?:{head?:string;tree?:string;branch?:string;detached?:boolean}; baseline?:Record<string,unknown>; changes?:WorkspaceDriftChange[]; change_counts?:Record<string,number>; authority_linked_change_count?:number; snapshot_sha256?:string; }
export interface ReconciliationReport { classification:'NO_CONFLICT'|'REVALIDATE'|'REPLAN_REQUIRED'|'MANUAL_RECONCILIATION_REQUIRED'|'READ_ONLY_BLOCK'|string; reason_codes?:string[]; risk?:string; recommended_next_action?:string; snapshot?:WorkspaceDriftSnapshot; authority_invalidations?:Array<{authority:string;state:string;reason_code?:string;auto_reuse?:boolean}>; draft_recovery?:{draft_refs?:string[];drafts_preserved?:boolean;discard_performed?:boolean;copy_or_export_before_discard?:boolean}; pending_recovery_work?:Array<Record<string,unknown>>; safe_recovery_plan?:string[]; forbidden_automatic_git_operations?:string[]; safety?:Record<string,unknown>; report_sha256?:string; }
export interface ReconciliationStatusData { reconciliation:ReconciliationReport; roles?:string[]; safety?:Record<string,unknown>; }
