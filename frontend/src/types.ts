export type ExecutionStatus =
  | "queued"
  | "running"
  | "cancel_requested"
  | "passed"
  | "failed"
  | "error"
  | "skipped"
  | "blocked"
  | "cancelled";

export type ExecutionExecutor = "hercules" | "playwright_agent" | "appium" | "api_direct" | "unit_runner" | "manual";
export type TestCaseType =
  | "ui"
  | "api"
  | "mobile_web"
  | "mobile_native"
  | "unit"
  | "integration"
  | "performance"
  | "security"
  | "sql";

export type RuntimeStatusRead = {
  status: string;
  project_time?: ProjectTimeConfigRead;
  security?: {
    status: "ok" | "warning" | string;
    mode: "authenticated" | "dev_open" | string;
    auth_required: boolean;
    dev_headers_enabled: boolean;
    warnings: string[];
  };
  ocr?: {
    status: "ok" | "warning" | string;
    enabled: boolean;
    engine: string;
    language?: string | null;
    binary_path?: string | null;
    warnings: string[];
  };
  testcase_generation: {
    generation_mode: "deepseek" | "hercules_llm" | "deterministic_stub" | string;
    base_url?: string | null;
    model?: string | null;
    api_key_configured: boolean;
    agent_path?: string | null;
    skill_path?: string | null;
  };
  hercules: {
    enabled: boolean;
    adapter_mode: "cli" | "stub" | string;
    adapter_name: string;
    command_configured: boolean;
    cli_cwd?: string | null;
    timeout_seconds?: number | null;
    llm_model?: string | null;
    llm_base_url?: string | null;
    llm_api_type?: string | null;
    llm_api_key_configured: boolean;
  };
  playwright_agent?: {
    enabled: boolean;
    adapter_mode: "cli" | "stub" | string;
    adapter_name: string;
    command_configured: boolean;
    cli_cwd?: string | null;
    timeout_seconds?: number | null;
    mcp_config_enabled?: boolean;
    mcp_command?: string | null;
    mcp_args?: string | null;
    mcp_port?: number | null;
  };
  execution_adapters?: Record<string, {
    enabled: boolean;
    adapter_mode: "cli" | "stub" | "http" | "subprocess" | string;
    adapter_name: string;
    real_mode?: boolean;
    request_required_for_real_mode?: boolean;
    fallback_adapter_name?: string | null;
    fallback_when?: string | null;
  }>;
};

export type LlmProviderConfigRead = {
  base_url?: string | null;
  model?: string | null;
  api_type?: string | null;
  temperature?: number | null;
  timeout_seconds?: number | null;
  api_key_configured: boolean;
};

export type LlmProviderConfigUpdate = {
  base_url?: string | null;
  model?: string | null;
  api_type?: string | null;
  temperature?: number | null;
  timeout_seconds?: number | null;
  api_key?: string | null;
  clear_api_key?: boolean;
};

export type ProjectTimeConfigRead = {
  mode: "system" | "fixed" | string;
  fixed_now?: string | null;
  effective_now: string;
  timezone: string;
};

export type LlmConfigRead = {
  secrets_env_path: string;
  project_time: ProjectTimeConfigRead;
  testcase_generation: {
    generation_mode: string;
    base_url?: string | null;
    model?: string | null;
    api_key_configured: boolean;
    agent_path?: string | null;
    skill_path?: string | null;
  };
  testcase_llm: LlmProviderConfigRead;
  hercules_llm: LlmProviderConfigRead;
};

export type LlmConfigUpdate = {
  testcase_llm?: LlmProviderConfigUpdate | null;
  hercules_llm?: LlmProviderConfigUpdate | null;
  testcase_agent_path?: string | null;
  testcase_skill_path?: string | null;
  project_fixed_now?: string | null;
  clear_project_fixed_now?: boolean;
};

export type TestCaseRead = {
  id?: number | null;
  case_id: string;
  version: number;
  requirement_id: string;
  test_point_id: string;
  title: string;
  description?: string | null;
  type: TestCaseType;
  method: string;
  priority: string;
  automation_level: string;
  automation_candidate: boolean;
  executor_hint: string;
  preconditions: string[];
  steps: string[];
  expected_results: string[];
  data_requirements: string[];
  environment_requirements: string[];
  assertions: AssertionRead[];
  risk_level: string;
  risk_flags: string[];
  review_status: string;
  tags: string[];
};

export type AssertionRead = {
  id?: number | null;
  assertion_id?: string | null;
  assertion_type: string;
  target: string;
  expected: Record<string, unknown>;
  required_evidence: string[];
};

export type RequirementSourceRead = {
  source_id: string;
  source_type: string;
  title: string;
  content_text?: string | null;
  file_refs: string[];
  metadata: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
  deleted_at?: string | null;
};

export type RequirementSourceUpdate = {
  source_type: string;
  title: string;
  content_text?: string | null;
  file_refs: string[];
  metadata: Record<string, unknown>;
};

export type RequirementSourceUploadFile = {
  filename: string;
  content_base64: string;
  mime_type?: string | null;
};

export type RequirementSourceUploadCreate = {
  source_id?: string | null;
  source_type: string;
  title?: string | null;
  files: RequirementSourceUploadFile[];
  metadata?: Record<string, unknown>;
};

export type FunctionalCaseGenerationRequest = {
  worker_id?: string | null;
  trace_id?: string | null;
  max_cases?: number;
  language?: "zh-CN" | "en";
  llm_model?: string | null;
  regenerate_existing?: boolean;
};

export type FunctionalCaseGenerationRunRead = {
  generation_id: string;
  source_id: string;
  status: string;
  generation_mode: string;
  llm_model?: string | null;
  requested_by: string;
  case_count: number;
  request: Record<string, unknown>;
  raw_output: Record<string, unknown>;
  coverage_matrix: Array<Record<string, unknown>>;
  open_questions: Array<Record<string, unknown>>;
  result: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type FunctionalCaseAssertionRead = {
  assertion_id?: string | null;
  assertion_type: string;
  expected: Record<string, unknown>;
  required_evidence: string[];
};

export type FunctionalTestCaseRead = {
  functional_case_id: string;
  version: number;
  source_id?: string | null;
  requirement_id: string;
  test_point_id: string;
  title: string;
  scenario?: string | null;
  priority: string;
  risk_level: string;
  review_status: string;
  preconditions: string[];
  business_steps: string[];
  expected_results: string[];
  assertions: FunctionalCaseAssertionRead[];
  data_requirements: string[];
  environment_requirements: string[];
  tags: string[];
  created_at?: string | null;
  updated_at?: string | null;
};

export type FunctionalCaseReviewRequest = {
  version?: number | null;
  review_status: "reviewed" | "approved" | "archived";
  reviewer_notes?: string | null;
};

export type ExecutableSpecRead = {
  spec_id: string;
  functional_case_id: string;
  functional_case_version: number;
  channel: string;
  executor: ExecutionExecutor;
  format: string;
  status: string;
  env_id?: string | null;
  data_bundle_ids: string[];
  compiled_artifact: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type ExecutableSpecDeriveSkip = {
  functional_case_id: string;
  version?: number | null;
  channel?: string | null;
  reason: string;
  existing_spec_id?: string | null;
};

export type ExecutableSpecDeriveRequest = {
  functional_case_ids: string[];
  functional_case_version?: number | null;
  channels: string[];
  env_id?: string | null;
  data_bundle_ids?: string[];
  allowed_review_statuses?: Array<"reviewed" | "approved" | "archived">;
};

export type ExecutableSpecDeriveResult = {
  requested_functional_case_ids: string[];
  channels: string[];
  created_count: number;
  skipped_count: number;
  created_specs: ExecutableSpecRead[];
  skipped: ExecutableSpecDeriveSkip[];
};

export type BddCompileResult = {
  request_id: string;
  case_id: string;
  version: number;
  executable_spec_id?: string | null;
  functional_case_id?: string | null;
  status: string;
  feature_file_name?: string | null;
  feature_text?: string | null;
  feature_hash?: string | null;
  warnings: string[];
  blockers: string[];
};

export type ExecutableSpecBddBatchCompileSkip = {
  spec_id: string;
  reason: string;
};

export type ExecutableSpecBddBatchCompileRequest = {
  spec_ids: string[];
  env_id?: string | null;
  data_bundle_ids?: string[];
  language?: "zh-CN" | "en";
  include_traceability_tags?: boolean;
  strict_assertions?: boolean;
};

export type ExecutableSpecBddBatchCompileResult = {
  requested_spec_ids: string[];
  compiled_count: number;
  skipped_count: number;
  results: BddCompileResult[];
  skipped: ExecutableSpecBddBatchCompileSkip[];
};

export type RiskEvaluationRead = {
  evaluation_id: string;
  trace_id: string;
  requested_by: string;
  resource_type: string;
  resource_id: string;
  action: string;
  decision: string;
  risk_flags: string[];
  reasons: string[];
  required_approval_roles: string[];
  payload: Record<string, unknown>;
};

export type RiskEvaluationCreate = {
  trace_id?: string | null;
  requested_by: string;
  resource_type: string;
  resource_id: string;
  action: string;
  risk_flags?: string[];
  payload?: Record<string, unknown>;
};

export type ApprovalRequestRead = {
  approval_id: string;
  trace_id: string;
  requested_by: string;
  resource_type: string;
  resource_id: string;
  action: string;
  risk_evaluation_id: string;
  required_role: string;
  status: string;
  created_at: string;
  updated_at?: string | null;
  expires_at?: string | null;
  payload: Record<string, unknown>;
  decision?: ApprovalDecisionRead | null;
};

export type ApprovalRequestCreate = {
  trace_id: string;
  requested_by: string;
  resource_type: string;
  resource_id: string;
  action: string;
  risk_evaluation_id: string;
  required_role: string;
  expires_at?: string | null;
  payload?: Record<string, unknown>;
};

export type ApprovalDecisionRead = {
  approval_id: string;
  decision_id: string;
  decision: string;
  decided_by: string;
  decided_at: string;
  reason: string;
  conditions: string[];
};

export type ApprovalDecisionCreate = {
  decision: "approved" | "rejected";
  decided_by: string;
  reason: string;
  conditions?: string[];
};

export type ApprovalInboxView = "pending_for_me" | "requested_by_me" | "processed";

export type ApprovalInboxRead = {
  actor: string;
  roles: string[];
  view: ApprovalInboxView;
  counts: Record<string, number>;
  rows: ApprovalRequestRead[];
};

export type ApprovalTimelineEventRead = {
  event_id: string;
  kind: string;
  title: string;
  actor?: string | null;
  outcome?: string | null;
  resource_type: string;
  resource_id: string;
  occurred_at: string;
  details: Record<string, unknown>;
};

export type ApprovalRuleCreate = {
  rule_id?: string | null;
  name: string;
  resource_type: string;
  action: string;
  risk_flags?: string[];
  required_role: string;
  status: "active" | "inactive";
  priority: number;
  notes?: string | null;
};

export type ApprovalRuleRead = ApprovalRuleCreate & {
  rule_id: string;
  created_at: string;
  updated_at: string;
};

export type TestSuiteRead = {
  suite_id: string;
  name: string;
  description?: string | null;
  status: string;
  owner?: string | null;
  spec_ids: string[];
  default_env_id?: string | null;
  default_data_bundle_ids: string[];
  tags: string[];
  payload: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type TestSuitePreflightSpecRead = {
  spec_id: string;
  exists: boolean;
  runnable: boolean;
  status?: string | null;
  channel?: string | null;
  executor?: string | null;
  format?: string | null;
  effective_env_id?: string | null;
  effective_data_bundle_ids: string[];
  blockers: string[];
  warnings: string[];
};

export type TestSuitePreflightRead = {
  suite_id: string;
  status: string;
  allowed_statuses: string[];
  requested_spec_count: number;
  runnable_count: number;
  blocked_count: number;
  warning_count: number;
  can_dispatch: boolean;
  blockers: string[];
  warnings: string[];
  specs: TestSuitePreflightSpecRead[];
};

export type EnvProfileRead = {
  id?: number | null;
  env_id: string;
  name: string;
  base_url?: string | null;
  app_type: string;
  executor: ExecutionExecutor;
  browser: {
    type: string;
    headless: boolean;
    resolution?: string | null;
    device: string;
    cdp_endpoint_secret_ref?: string | null;
  };
  evidence: {
    screenshots: boolean;
    video: boolean;
    network: boolean;
    playwright_trace: boolean;
  };
  secrets: Record<string, string>;
  health_checks: Array<Record<string, unknown>>;
  risk_policy: {
    allow_write: boolean;
    allow_delete: boolean;
    allow_payment: boolean;
    allow_production: boolean;
    requires_approval_for_security_scan: boolean;
    sandbox_tenant_id: string;
  };
  created_at?: string | null;
  updated_at?: string | null;
  deleted_at?: string | null;
  row_version?: number | null;
};

export type DataBundleRead = {
  id?: number | null;
  data_bundle_id: string;
  scope: string;
  data_type: string;
  values: Record<string, unknown>;
  files: string[];
  setup: Record<string, unknown>;
  teardown: Record<string, unknown>;
  isolation: Record<string, unknown>;
  status: string;
  created_at?: string | null;
  updated_at?: string | null;
  deleted_at?: string | null;
  row_version?: number | null;
};

export type ExecutionRunRead = {
  run_id: string;
  trace_id: string;
  suite_id?: string | null;
  executable_spec_id?: string | null;
  functional_case_id?: string | null;
  functional_case_version?: number | null;
  case_id: string;
  case_version: number;
  feature_file_hash?: string | null;
  executor: ExecutionExecutor;
  env_id: string;
  data_bundle_ids: string[];
  status: ExecutionStatus;
  failure_count: number;
  started_at?: string | null;
  finished_at?: string | null;
  harness: Record<string, unknown>;
  artifacts: Record<string, unknown>;
  metrics: Record<string, unknown>;
};

export type ExecutionRunRetryRequest = {
  trace_id?: string | null;
  worker_id?: string | null;
  dispatch_worker?: boolean;
  max_jobs?: number | null;
};

export type ExecutionRunBatchCreateSkip = {
  spec_id: string;
  reason: string;
  detail?: string | null;
};

export type ExecutionRunBatchCreateRequest = {
  spec_ids: string[];
  suite_id?: string | null;
  trace_id?: string | null;
  executor?: ExecutionExecutor | null;
  env_id?: string | null;
  data_bundle_ids?: string[];
  commit_sha?: string | null;
  allowed_statuses?: string[];
  dispatch_worker?: boolean;
  worker_id?: string | null;
  max_jobs?: number | null;
};

export type TestSuiteDispatchRequest = {
  trace_id?: string | null;
  executor?: ExecutionExecutor | null;
  env_id?: string | null;
  data_bundle_ids?: string[] | null;
  commit_sha?: string | null;
  allowed_statuses?: string[];
  dispatch_worker?: boolean;
  worker_id?: string | null;
  max_jobs?: number | null;
};

export type ExecutionRunArtifactRead = {
  id: number;
  artifact_type: string;
  path: string;
  hash?: string | null;
  metadata: Record<string, unknown>;
};

export type TraceEventRead = {
  line_no: number;
  timestamp: string;
  run_id: string;
  trace_id: string;
  event_type: string;
  step_id?: string | null;
  actor: string;
  message: string;
  payload: Record<string, unknown>;
};

export type ExecutionRunTraceRead = {
  run_id: string;
  trace_id: string;
  event_count: number;
  events: TraceEventRead[];
  warnings: string[];
};

export type AssertionReviewAssertionRead = {
  assertion_id: string;
  status: string;
  expected: Record<string, unknown>;
  actual: Record<string, unknown>;
  evidence_refs: string[];
  llm_judged: boolean;
  message?: string | null;
};

export type AssertionReviewRead = {
  review_id: string;
  run_id: string;
  case_id: string;
  status: string;
  assertions: AssertionReviewAssertionRead[];
  evidence_gaps: string[];
  created_at?: string | null;
  updated_at?: string | null;
};

export type FailureClassificationRead = {
  classification_id: string;
  run_id: string;
  case_id: string;
  primary_category: string;
  confidence: number;
  evidence_refs: string[];
  rationale: string;
  requires_human_review: boolean;
  analysis?: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type RepairSuggestionChangeRead = {
  target: string;
  change: string;
  reason?: string | null;
};

export type RepairSuggestionRead = {
  suggestion_id: string;
  run_id: string;
  case_id: string;
  classification_id?: string | null;
  type: string;
  summary: string;
  proposed_changes: RepairSuggestionChangeRead[];
  risk: string;
  requires_review: boolean;
  dry_run_allowed: boolean;
  status: string;
  analysis?: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type RepairSuggestionArchiveRequest = {
  reason?: string | null;
};

export type RepairSuggestionApplyRequest = {
  suggestion_id: string;
  worker_id?: string | null;
  trace_id?: string | null;
  max_jobs?: number;
  payload?: Record<string, unknown>;
};

export type RepairApplicationRead = {
  application_id: string;
  suggestion_id: string;
  run_id: string;
  case_id: string;
  worker_command_id?: string | null;
  approval_id?: string | null;
  dry_run_id?: string | null;
  status: string;
  applied: boolean;
  patch_preview: Record<string, unknown>[];
  evidence_refs: string[];
  result: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type RepairApplicationDraftSpecRequest = {
  spec_id?: string | null;
  status?: "draft" | "generated";
};

export type RepairApplicationDraftSpecResult = {
  application: RepairApplicationRead;
  executable_spec: ExecutableSpecRead;
};

export type RepairApplicationValidateDraftRequest = {
  env_id?: string | null;
  data_bundle_ids?: string[];
  language?: "zh-CN" | "en";
  include_traceability_tags?: boolean;
  strict_assertions?: boolean;
  create_run?: boolean;
  dispatch_worker?: boolean;
  worker_id?: string | null;
  max_jobs?: number | null;
};

export type RepairApplicationValidateDraftResult = {
  application: RepairApplicationRead;
  compile_result: BddCompileResult;
  execution_batch?: ExecutionRunBatchCreateResult | null;
};

export type CodeRepairChangeRead = {
  change_id: string;
  application_id: string;
  run_id: string;
  suggestion_id: string;
  repo_id: string;
  branch_name: string;
  base_branch: string;
  status: string;
  patch: Record<string, unknown>[];
  changed_files: Record<string, unknown>[];
  diff_path?: string | null;
  worktree_path?: string | null;
  validation: Record<string, unknown>;
  pr_url?: string | null;
  pr_provider?: string | null;
  pr_number?: number | null;
  regression_batch_id?: string | null;
  merge_result: Record<string, unknown>;
  worker_command_id?: string | null;
  approval_id?: string | null;
  created_by: string;
  evidence_refs: string[];
  payload: Record<string, unknown>;
  error?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type CodeRepositoryProvider = "local" | "github" | "gitlab";
export type CodeRepositoryStatus = "active" | "disabled" | "archived";

export type CodeRepositoryRead = {
  repo_id: string;
  name: string;
  provider: CodeRepositoryProvider;
  default_branch: string;
  local_path?: string | null;
  remote_url?: string | null;
  remote_url_display?: string | null;
  remote_url_redacted: boolean;
  auth_secret_ref?: string | null;
  status: CodeRepositoryStatus;
  metadata: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type CodeRepairOpenPullRequestCommandRequest = {
  provider?: "local" | "github" | "gitlab" | null;
  title?: string | null;
  body?: string | null;
  draft?: boolean;
  metadata?: Record<string, unknown>;
  worker_id?: string | null;
  max_jobs?: number;
  trace_id?: string | null;
};

export type CodeRepairMergeCommandRequest = {
  require_pr_open?: boolean;
  require_regression_passed?: boolean;
  require_remote_checks_passed?: boolean;
  metadata?: Record<string, unknown>;
  worker_id?: string | null;
  max_jobs?: number;
  trace_id?: string | null;
};

export type CodeRepairRegressionRequest = {
  suite_id?: string | null;
  spec_ids?: string[];
  env_id?: string | null;
  data_bundle_ids?: string[] | null;
  dispatch_worker?: boolean;
  worker_id?: string | null;
  max_jobs?: number | null;
  payload?: Record<string, unknown>;
};

export type CodeRepairStatusSyncRequest = {
  worker_id?: string | null;
  max_jobs?: number;
  trace_id?: string | null;
  payload?: Record<string, unknown>;
};

export type DryRunCheckRead = {
  name: string;
  status: string;
  message?: string | null;
};

export type DryRunRead = {
  dry_run_id: string;
  suggestion_id: string;
  run_id: string;
  case_id: string;
  mode: string;
  targets: string[];
  requires_approval_before_execute: boolean;
  status: string;
  checks: DryRunCheckRead[];
  evidence_refs: string[];
  next_action?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type JobQueueRead = {
  job_id: string;
  job_type: string;
  status: string;
  priority: number;
  run_id?: string | null;
  trace_id?: string | null;
  route_id?: string | null;
  executable_spec_id?: string | null;
  executor?: string | null;
  env_id?: string | null;
  worker_command_id?: string | null;
  attempts: number;
  last_error?: string | null;
  run_at?: string | null;
  locked_at?: string | null;
  lock_owner?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type WorkerCommandRead = {
  command_id: string;
  command_type: string;
  status: string;
  requested_by: string;
  trace_id: string;
  worker_id: string;
  target_run_id?: string | null;
  target_job_id?: string | null;
  max_jobs: number;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  error?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type WorkerCommandActionResponse = {
  command: WorkerCommandRead;
  replacement_command?: WorkerCommandRead | null;
};

export type ExecutionBatchRead = {
  batch_id: string;
  trace_id: string;
  suite_id?: string | null;
  status: string;
  source: string;
  requested_by: string;
  worker_command_id?: string | null;
  requested_spec_ids: string[];
  run_ids: string[];
  skipped: ExecutionRunBatchCreateSkip[];
  summary: Record<string, unknown>;
  created_at?: string | null;
  updated_at?: string | null;
};

export type ExecutionBatchRunDetailRead = {
  run: ExecutionRunRead;
  artifacts: ExecutionRunArtifactRead[];
};

export type ExecutionBatchDetailRead = ExecutionBatchRead & {
  worker_command?: WorkerCommandRead | null;
  run_details: ExecutionBatchRunDetailRead[];
};

export type CiGateCheckRead = {
  name: string;
  status: string;
  reason: string;
  details: Record<string, unknown>;
};

export type CiCdIntegrationRead = {
  integration_id: string;
  provider: string;
  trigger: string;
  suite_id: string;
  repository_id?: string | null;
  status_context: string;
  gates: Record<string, unknown>;
  reporting: Record<string, unknown>;
};

export type CiGateEvaluationRead = {
  evaluation_id: string;
  integration_id: string;
  batch_id: string;
  trace_id: string;
  status: string;
  evaluated_by: string;
  checks: CiGateCheckRead[];
  summary: Record<string, unknown>;
  gates: Record<string, unknown>;
  reporting: Record<string, unknown>;
  writeback: Record<string, unknown>;
  evaluated_at: string;
};

export type CiStatusPayloadRead = {
  evaluation_id: string;
  integration_id: string;
  repository_id?: string | null;
  status_context?: string | null;
  provider: string;
  status: string;
  state: string;
  conclusion: string;
  title: string;
  summary: string;
  details_url?: string | null;
  payload: Record<string, unknown>;
};

export type SystemAlertRead = {
  alert_id: string;
  trace_id: string;
  severity: "info" | "warning" | "error" | "critical" | string;
  category: string;
  status: "open" | "acknowledged" | "resolved" | string;
  source: string;
  resource_type: string;
  resource_id: string;
  message: string;
  details: Record<string, unknown>;
  created_by: string;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  resolved_by?: string | null;
  resolved_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type SystemMetricsRead = {
  generated_at: string;
  tenant_id?: string | null;
  counts: Record<string, number>;
};

export type FailureMemoryOccurrenceRead = {
  run_id: string;
  case_id: string;
  status?: string | null;
  review_status?: string | null;
  executor?: string | null;
  verify_profile: Record<string, unknown>;
  junit: Record<string, unknown>;
  evidence_refs: string[];
  evidence_gaps: string[];
  next_action?: string | null;
  updated_at?: string | null;
};

export type FailureMemoryPatternRead = {
  pattern_id: string;
  primary_category: string;
  verify_profile_name?: string | null;
  executor?: string | null;
  occurrence_count: number;
  latest_updated_at?: string | null;
  affected_run_ids: string[];
  affected_case_ids: string[];
  sample_failure_messages: string[];
  sample_evidence_gaps: string[];
  next_actions: string[];
  occurrences: FailureMemoryOccurrenceRead[];
};

export type FailureMemoryIndexRead = {
  generated_at: string;
  tenant_id?: string | null;
  total_runs_with_memory: number;
  pattern_count: number;
  patterns: FailureMemoryPatternRead[];
};

export type ExecutionBatchRetryRequest = {
  trace_id?: string | null;
  worker_id?: string | null;
  dispatch_worker?: boolean;
  max_jobs?: number | null;
  retry_statuses?: ExecutionStatus[];
};

export type ExecutionRunBatchCreateResult = {
  batch_id: string;
  trace_id: string;
  requested_spec_ids: string[];
  created_count: number;
  skipped_count: number;
  runs: ExecutionRunRead[];
  skipped: ExecutionRunBatchCreateSkip[];
  worker_command?: WorkerCommandRead | null;
};

export type AuditEventRead = {
  event_id: string;
  trace_id: string;
  actor: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  details: Record<string, unknown>;
  redacted: boolean;
  created_at: string;
};

export type AccessPrincipalRead = {
  token_hint: string;
  actor: string;
  roles: string[];
  tenant_id: string;
};

export type AccessPrincipalUpdate = {
  token: string;
  actor: string;
  roles: string[];
  tenant_id: string;
};

export type AccessControlRead = {
  auth_required: boolean;
  dev_headers_enabled: boolean;
  restart_required: boolean;
  secrets_env_path: string;
  roles: Array<{ role: string; label: string }>;
  principals: AccessPrincipalRead[];
};

export type GenerationTemplateRead = {
  template_id: string;
  name: string;
  template_type: "prompt" | "agent" | "skill" | "excel" | string;
  version: number;
  status: "draft" | "active" | "archived" | string;
  content: string;
  notes?: string | null;
  created_at: string;
  updated_at: string;
};

export type EnvironmentHealthCheckRead = {
  component: string;
  status: "ok" | "warning" | "error" | string;
  detail: string;
  checked_at: string;
};

export type EnvironmentHealthRead = {
  status: "ok" | "warning" | "error" | string;
  checked_at: string;
  checks: EnvironmentHealthCheckRead[];
};

export type RequirementLineageRead = {
  source: Record<string, unknown>;
  generation_runs: Array<Record<string, unknown>>;
  functional_cases: Array<Record<string, unknown>>;
  executable_specs: Array<Record<string, unknown>>;
  execution_runs: Array<Record<string, unknown>>;
  summary: Record<string, unknown>;
};

export type FunctionalCaseReviewCommentRead = {
  comment_id: string;
  actor: string;
  roles: string[];
  comment: string;
  decision: string;
  return_reason?: string | null;
  previous_review_status?: string | null;
  new_review_status?: string | null;
  created_at: string;
};

export type FunctionalCaseReviewThreadRead = {
  functional_case: FunctionalTestCaseRead;
  comments: FunctionalCaseReviewCommentRead[];
  history: Array<Record<string, unknown>>;
};

export type DashboardSnapshot = {
  runtime?: RuntimeStatusRead | null;
  requirementSources: RequirementSourceRead[];
  functionalCases: FunctionalTestCaseRead[];
  executableSpecs: ExecutableSpecRead[];
  cases: TestCaseRead[];
  envs: EnvProfileRead[];
  bundles: DataBundleRead[];
  runs: ExecutionRunRead[];
  audits: AuditEventRead[];
};
