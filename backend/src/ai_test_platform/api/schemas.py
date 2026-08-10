from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ai_test_platform.domain.enums import (
    ApprovalDecision,
    ApprovalStatus,
    AuditOutcome,
    AutomationLevel,
    CIProvider,
    CITrigger,
    ExecutorHint,
    ExecutionExecutor,
    ExecutionStatus,
    RiskDecision,
    RiskLevel,
    ReviewStatus,
    TestCaseMethod,
    TestCasePriority,
    TestCaseType,
)
from ai_test_platform.domain.worker_commands import WorkerCommandType


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AssertionCreate(APIModel):
    assertion_id: str | None = None
    assertion_type: str
    target: str
    expected: dict[str, Any]
    required_evidence: list[str] = Field(default_factory=list)


class AssertionRead(AssertionCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int | None = None


class TestCaseCreate(APIModel):
    case_id: str | None = None
    version: int = 1
    requirement_id: str
    test_point_id: str
    title: str
    description: str | None = None
    type: TestCaseType
    method: TestCaseMethod = TestCaseMethod.UNKNOWN
    priority: TestCasePriority
    automation_level: AutomationLevel = AutomationLevel.UNKNOWN
    automation_candidate: bool
    executor_hint: ExecutorHint = ExecutorHint.AUTO_ROUTE
    preconditions: list[str] = Field(default_factory=list)
    steps: list[str]
    expected_results: list[str]
    data_requirements: list[str] = Field(default_factory=list)
    environment_requirements: list[str] = Field(default_factory=list)
    assertions: list[AssertionCreate] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.MEDIUM
    risk_flags: list[str] = Field(default_factory=list)
    review_status: ReviewStatus
    tags: list[str] = Field(default_factory=list)


class TestCaseRead(TestCaseCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int | None = None
    case_id: str
    assertions: list[AssertionRead] = Field(default_factory=list)


RequirementSourceType = Literal["prd", "requirement_doc", "user_story", "api_doc", "prototype", "other"]
ExecutableChannel = Literal["ui", "api", "mobile_web", "mobile_native", "unit", "integration", "performance", "security", "sql"]
ExecutableFormat = Literal[
    "bdd",
    "playwright_agent_flow",
    "openapi_flow",
    "appium_flow",
    "unit_spec",
    "sql_check",
    "security_scan",
    "performance_script",
    "manual",
]
ExecutableSpecStatus = Literal["draft", "generated", "compiled", "runnable", "blocked", "archived"]


class RequirementSourceCreate(APIModel):
    source_id: str | None = None
    source_type: RequirementSourceType
    title: str
    content_text: str | None = None
    file_refs: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RequirementSourceUpdate(APIModel):
    source_type: RequirementSourceType
    title: str
    content_text: str | None = None
    file_refs: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RequirementSourceUploadFile(APIModel):
    filename: str
    content_base64: str
    mime_type: str | None = None


class RequirementSourceUploadCreate(APIModel):
    source_id: str | None = None
    source_type: RequirementSourceType
    title: str | None = None
    files: list[RequirementSourceUploadFile] = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RequirementSourceRead(RequirementSourceCreate):
    model_config = ConfigDict(from_attributes=True)
    source_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None


class FunctionalCaseGenerationRequest(APIModel):
    worker_id: str | None = None
    trace_id: str | None = None
    max_cases: int = Field(default=20, ge=1, le=200)
    language: Literal["zh-CN", "en"] = "zh-CN"
    llm_model: str | None = None
    regenerate_existing: bool = False


class FunctionalCaseGenerationRunRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    generation_id: str
    source_id: str
    status: str
    generation_mode: str
    llm_model: str | None = None
    requested_by: str
    case_count: int
    request: dict[str, Any] = Field(default_factory=dict)
    raw_output: dict[str, Any] = Field(default_factory=dict)
    coverage_matrix: list[dict[str, Any]] = Field(default_factory=list)
    open_questions: list[dict[str, Any]] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class LlmProviderConfigRead(APIModel):
    base_url: str | None = None
    model: str | None = None
    api_type: str | None = None
    temperature: float | None = None
    timeout_seconds: int | None = None
    api_key_configured: bool


class LlmProviderConfigUpdate(APIModel):
    base_url: str | None = None
    model: str | None = None
    api_type: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: int | None = Field(default=None, ge=1, le=600)
    api_key: str | None = Field(default=None, min_length=1)
    clear_api_key: bool = False


class ProjectTimeConfigRead(APIModel):
    mode: Literal["system", "fixed"]
    fixed_now: str | None = None
    effective_now: datetime
    timezone: str


class LlmConfigRead(APIModel):
    secrets_env_path: str
    project_time: ProjectTimeConfigRead
    testcase_generation: dict[str, Any]
    testcase_llm: LlmProviderConfigRead
    hercules_llm: LlmProviderConfigRead


class LlmConfigUpdate(APIModel):
    testcase_llm: LlmProviderConfigUpdate | None = None
    hercules_llm: LlmProviderConfigUpdate | None = None
    testcase_agent_path: str | None = None
    testcase_skill_path: str | None = None
    project_fixed_now: str | None = None
    clear_project_fixed_now: bool = False


class FunctionalCaseAssertion(APIModel):
    assertion_id: str | None = None
    assertion_type: str
    expected: dict[str, Any]
    required_evidence: list[str] = Field(default_factory=list)


class FunctionalTestCaseCreate(APIModel):
    functional_case_id: str | None = None
    version: int = 1
    source_id: str | None = None
    requirement_id: str
    test_point_id: str
    title: str
    scenario: str | None = None
    priority: TestCasePriority
    risk_level: RiskLevel = RiskLevel.MEDIUM
    review_status: ReviewStatus = ReviewStatus.GENERATED
    preconditions: list[str] = Field(default_factory=list)
    business_steps: list[str]
    expected_results: list[str]
    assertions: list[FunctionalCaseAssertion] = Field(default_factory=list)
    data_requirements: list[str] = Field(default_factory=list)
    environment_requirements: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class FunctionalTestCaseRead(FunctionalTestCaseCreate):
    model_config = ConfigDict(from_attributes=True)
    functional_case_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


FunctionalCaseReviewStatus = Literal["reviewed", "approved", "archived"]


class FunctionalCaseReviewRequest(APIModel):
    version: int | None = None
    review_status: FunctionalCaseReviewStatus = "reviewed"
    reviewer_notes: str | None = None


class ExecutableSpecCreate(APIModel):
    spec_id: str | None = None
    functional_case_id: str
    functional_case_version: int = 1
    channel: ExecutableChannel
    executor: ExecutionExecutor
    format: ExecutableFormat
    status: ExecutableSpecStatus = "draft"
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    compiled_artifact: dict[str, Any] = Field(default_factory=dict)


class ExecutableSpecRead(ExecutableSpecCreate):
    model_config = ConfigDict(from_attributes=True)
    spec_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TestSuiteCreate(APIModel):
    suite_id: str | None = None
    name: str
    description: str | None = None
    status: Literal["active", "draft", "archived"] = "active"
    owner: str | None = None
    spec_ids: list[str] = Field(default_factory=list)
    default_env_id: str | None = None
    default_data_bundle_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class TestSuiteUpdate(APIModel):
    name: str | None = None
    description: str | None = None
    status: Literal["active", "draft", "archived"] | None = None
    owner: str | None = None
    spec_ids: list[str] | None = None
    default_env_id: str | None = None
    default_data_bundle_ids: list[str] | None = None
    tags: list[str] | None = None
    payload: dict[str, Any] | None = None


class TestSuiteRead(TestSuiteCreate):
    model_config = ConfigDict(from_attributes=True)
    suite_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TestSuiteDispatchRequest(APIModel):
    trace_id: str | None = None
    executor: ExecutionExecutor | None = None
    env_id: str | None = None
    data_bundle_ids: list[str] | None = None
    commit_sha: str | None = None
    allowed_statuses: list[ExecutableSpecStatus] = Field(default_factory=lambda: ["compiled", "runnable"])
    dispatch_worker: bool = True
    worker_id: str | None = None
    max_jobs: int | None = Field(default=None, ge=1, le=50)


class TestSuitePreflightSpecRead(APIModel):
    spec_id: str
    exists: bool
    runnable: bool
    status: str | None = None
    channel: str | None = None
    executor: str | None = None
    format: str | None = None
    effective_env_id: str | None = None
    effective_data_bundle_ids: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TestSuitePreflightRead(APIModel):
    suite_id: str
    status: str
    allowed_statuses: list[str]
    requested_spec_count: int
    runnable_count: int
    blocked_count: int
    warning_count: int
    can_dispatch: bool
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    specs: list[TestSuitePreflightSpecRead] = Field(default_factory=list)


class ExecutableSpecDeriveSkip(APIModel):
    functional_case_id: str
    version: int | None = None
    channel: ExecutableChannel | None = None
    reason: str
    existing_spec_id: str | None = None


class ExecutableSpecDeriveRequest(APIModel):
    functional_case_ids: list[str] = Field(min_length=1)
    functional_case_version: int | None = None
    channels: list[ExecutableChannel] = Field(default_factory=lambda: ["ui"])
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    allowed_review_statuses: list[FunctionalCaseReviewStatus] = Field(default_factory=lambda: ["reviewed", "approved"])


class ExecutableSpecDeriveResult(APIModel):
    requested_functional_case_ids: list[str]
    channels: list[ExecutableChannel]
    created_count: int
    skipped_count: int
    created_specs: list[ExecutableSpecRead] = Field(default_factory=list)
    skipped: list[ExecutableSpecDeriveSkip] = Field(default_factory=list)


EnvAppType = Literal["web", "api", "mobile_web", "mobile_native", "service", "database"]
BrowserType = Literal["chromium", "firefox", "webkit"]
HealthCheckType = Literal["http", "api", "db", "custom"]
DataBundleScope = Literal["case", "suite", "run", "environment"]
DataBundleType = Literal["account_pool", "fixture", "generated", "api_seed", "sql_seed", "file", "mock"]
SetupStrategy = Literal["reuse", "generate", "api_seed", "sql_seed", "ui_seed", "mock", "none"]
TeardownStrategy = Literal["delete", "rollback", "soft_delete", "expire", "none"]


class BrowserConfig(APIModel):
    type: BrowserType
    headless: bool = True
    resolution: str | None = None
    device: str = "desktop"
    cdp_endpoint_secret_ref: str | None = None


class EvidenceConfig(APIModel):
    screenshots: bool = True
    video: bool = True
    network: bool = True
    playwright_trace: bool = False


class HealthCheckConfig(APIModel):
    name: str
    type: HealthCheckType
    target: str
    expected: dict[str, Any] = Field(default_factory=dict)


class RiskPolicyConfig(APIModel):
    allow_write: bool
    allow_delete: bool
    allow_payment: bool
    allow_production: bool
    requires_approval_for_security_scan: bool = True
    sandbox_tenant_id: str = "restricted_agent"


class EnvProfileCreate(APIModel):
    env_id: str | None = None
    name: str
    base_url: str
    app_type: EnvAppType
    executor: ExecutionExecutor
    browser: BrowserConfig
    evidence: EvidenceConfig
    secrets: dict[str, str] = Field(default_factory=dict)
    health_checks: list[HealthCheckConfig] = Field(default_factory=list)
    risk_policy: RiskPolicyConfig


class EnvProfileRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    id: int | None = None
    env_id: str
    name: str
    base_url: str | None = None
    app_type: EnvAppType
    executor: ExecutionExecutor
    browser: BrowserConfig
    evidence: EvidenceConfig
    secrets: dict[str, str] = Field(default_factory=dict)
    health_checks: list[HealthCheckConfig] = Field(default_factory=list)
    risk_policy: RiskPolicyConfig
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    row_version: int | None = None


class DataBundleSetupConfig(APIModel):
    strategy: SetupStrategy
    script: str | None = None
    health_check: str | None = None


class DataBundleTeardownConfig(APIModel):
    strategy: TeardownStrategy
    script: str | None = None


class DataBundleIsolationConfig(APIModel):
    namespace: Literal["run_id", "case_id", "suite_id", "none"] | None = None
    unique_suffix: bool = True


class DataBundleCreate(APIModel):
    data_bundle_id: str | None = None
    scope: DataBundleScope
    data_type: DataBundleType
    values: dict[str, Any] = Field(default_factory=dict)
    files: list[str] = Field(default_factory=list)
    setup: DataBundleSetupConfig
    teardown: DataBundleTeardownConfig
    isolation: DataBundleIsolationConfig = Field(default_factory=DataBundleIsolationConfig)
    status: str = "ready"


class DataBundleRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    id: int | None = None
    data_bundle_id: str
    scope: DataBundleScope
    data_type: DataBundleType
    values: dict[str, Any] = Field(default_factory=dict)
    files: list[str] = Field(default_factory=list)
    setup: DataBundleSetupConfig
    teardown: DataBundleTeardownConfig
    isolation: DataBundleIsolationConfig = Field(default_factory=DataBundleIsolationConfig)
    status: str = "ready"
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    row_version: int | None = None


class TestCaseBddCompileRequest(APIModel):
    version: int | None = None
    env_id: str
    data_bundle_ids: list[str] = Field(default_factory=list)
    language: Literal["zh-CN", "en"] = "en"
    include_traceability_tags: bool = True
    strict_assertions: bool = True
    request_id: str | None = None


class BddCompileResult(APIModel):
    model_config = ConfigDict(from_attributes=True)
    request_id: str
    case_id: str
    version: int
    executable_spec_id: str | None = None
    functional_case_id: str | None = None
    status: str
    feature_file_name: str | None = None
    feature_text: str | None = None
    feature_hash: str | None = None
    warnings: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)


class ExecutableSpecBddCompileRequest(APIModel):
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    language: Literal["zh-CN", "en"] = "en"
    include_traceability_tags: bool = True
    strict_assertions: bool = True
    request_id: str | None = None


class ExecutableSpecBddBatchCompileSkip(APIModel):
    spec_id: str
    reason: str


class ExecutableSpecBddBatchCompileRequest(APIModel):
    spec_ids: list[str] = Field(min_length=1)
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    language: Literal["zh-CN", "en"] = "zh-CN"
    include_traceability_tags: bool = True
    strict_assertions: bool = True


class ExecutableSpecBddBatchCompileResult(APIModel):
    requested_spec_ids: list[str]
    compiled_count: int
    skipped_count: int
    results: list[BddCompileResult] = Field(default_factory=list)
    skipped: list[ExecutableSpecBddBatchCompileSkip] = Field(default_factory=list)


class RiskEvaluationCreate(APIModel):
    trace_id: str | None = None
    requested_by: str
    resource_type: str
    resource_id: str
    action: str
    risk_flags: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class RiskEvaluationRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    evaluation_id: str
    trace_id: str
    requested_by: str
    resource_type: str
    resource_id: str
    action: str
    decision: RiskDecision
    risk_flags: list[str]
    reasons: list[str]
    required_approval_roles: list[str]
    payload: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequestCreate(APIModel):
    trace_id: str
    requested_by: str
    resource_type: str
    resource_id: str
    action: str
    risk_evaluation_id: str
    required_role: str
    expires_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequestRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    approval_id: str
    trace_id: str
    requested_by: str
    resource_type: str
    resource_id: str
    action: str
    risk_evaluation_id: str
    required_role: str
    status: ApprovalStatus
    created_at: datetime
    updated_at: datetime | None = None
    expires_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    decision: "ApprovalDecisionRead | None" = None


class ApprovalDecisionCreate(APIModel):
    decision: ApprovalDecision
    decided_by: str
    reason: str
    conditions: list[str] = Field(default_factory=list)


class ApprovalDecisionRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    approval_id: str
    decision_id: str
    decision: ApprovalDecision
    decided_by: str
    decided_at: datetime
    reason: str
    conditions: list[str] = Field(default_factory=list)


class ApprovalInboxRead(APIModel):
    actor: str
    roles: list[str] = Field(default_factory=list)
    view: Literal["pending_for_me", "requested_by_me", "processed"]
    counts: dict[str, int] = Field(default_factory=dict)
    rows: list[ApprovalRequestRead] = Field(default_factory=list)


class ApprovalTimelineEventRead(APIModel):
    event_id: str
    kind: str
    title: str
    actor: str | None = None
    outcome: str | None = None
    resource_type: str
    resource_id: str
    occurred_at: datetime
    details: dict[str, Any] = Field(default_factory=dict)


class ApprovalRuleCreate(APIModel):
    rule_id: str | None = None
    name: str = Field(min_length=1)
    resource_type: str = Field(min_length=1)
    action: str = Field(min_length=1)
    risk_flags: list[str] = Field(default_factory=list)
    required_role: str = Field(min_length=1)
    status: Literal["active", "inactive"] = "active"
    priority: int = 100
    notes: str | None = None


class ApprovalRuleRead(ApprovalRuleCreate):
    rule_id: str
    created_at: datetime
    updated_at: datetime


class ExecutionRunCreate(APIModel):
    run_id: str | None = None
    trace_id: str | None = None
    suite_id: str | None = None
    batch_id: str | None = None
    executable_spec_id: str | None = None
    require_functional_case_lineage: bool = False
    case_id: str | None = None
    case_version: int | None = None
    feature_file_hash: str | None = None
    executor: ExecutionExecutor | None = None
    executor_hint: ExecutorHint = ExecutorHint.AUTO_ROUTE
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    status: ExecutionStatus = ExecutionStatus.QUEUED
    failure_count: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None
    artifacts: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)


class ExecutionRunBatchCreateSkip(APIModel):
    spec_id: str
    reason: str
    detail: str | None = None


class ExecutionRunBatchCreateRequest(APIModel):
    spec_ids: list[str] = Field(min_length=1)
    suite_id: str | None = None
    trace_id: str | None = None
    executor: ExecutionExecutor | None = None
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    commit_sha: str | None = None
    allowed_statuses: list[ExecutableSpecStatus] = Field(default_factory=lambda: ["compiled", "runnable"])
    dispatch_worker: bool = False
    worker_id: str | None = None
    max_jobs: int | None = Field(default=None, ge=1, le=50)
    service_origin: Literal["desktop_managed", "external_service"] | None = None


class ExecutionRunRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    run_id: str
    trace_id: str
    suite_id: str | None = None
    executable_spec_id: str | None = None
    functional_case_id: str | None = None
    functional_case_version: int | None = None
    case_id: str
    case_version: int
    feature_file_hash: str | None = None
    executor: ExecutionExecutor
    env_id: str
    data_bundle_ids: list[str] = Field(default_factory=list)
    status: ExecutionStatus
    failure_count: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    harness: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)


class ExecutionRunRetryRequest(APIModel):
    trace_id: str | None = None
    worker_id: str | None = None
    dispatch_worker: bool = True
    max_jobs: int | None = Field(default=None, ge=1, le=50)


class ExecutionRunArtifactRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    artifact_type: str
    path: str
    hash: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TraceEventRead(APIModel):
    line_no: int
    timestamp: str
    run_id: str
    trace_id: str
    event_type: str
    step_id: str | None = None
    actor: str
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ExecutionRunTraceRead(APIModel):
    run_id: str
    trace_id: str
    event_count: int
    events: list[TraceEventRead] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


AssertionReviewStatus = Literal["passed", "failed", "inconclusive"]
FailureCategory = Literal[
    "product_bug",
    "test_case_issue",
    "assertion_issue",
    "locator_issue",
    "test_data_issue",
    "environment_issue",
    "permission_issue",
    "model_tool_issue",
    "flaky_timing_issue",
    "executor_issue",
    "unknown",
]


class AssertionReviewAssertion(APIModel):
    assertion_id: str
    status: AssertionReviewStatus
    expected: dict[str, Any]
    actual: dict[str, Any]
    evidence_refs: list[str] = Field(default_factory=list)
    llm_judged: bool
    message: str | None = None


class AssertionReviewCreate(APIModel):
    review_id: str | None = None
    run_id: str
    case_id: str
    status: AssertionReviewStatus
    assertions: list[AssertionReviewAssertion]
    evidence_gaps: list[str] = Field(default_factory=list)


class AssertionReviewRead(AssertionReviewCreate):
    model_config = ConfigDict(from_attributes=True)
    review_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class FailureClassificationCreate(APIModel):
    classification_id: str | None = None
    run_id: str
    case_id: str
    primary_category: FailureCategory
    confidence: float = Field(ge=0, le=1)
    evidence_refs: list[str] = Field(default_factory=list)
    rationale: str
    requires_human_review: bool = True
    analysis: dict[str, Any] = Field(default_factory=dict)


class FailureClassificationRead(FailureClassificationCreate):
    model_config = ConfigDict(from_attributes=True)
    classification_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


SystemAlertSeverity = Literal["info", "warning", "error", "critical"]
SystemAlertStatus = Literal["open", "acknowledged", "resolved"]


class SystemAlertRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    alert_id: str
    trace_id: str
    severity: SystemAlertSeverity
    category: str
    status: SystemAlertStatus
    source: str
    resource_type: str
    resource_id: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_by: str
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
    resolved_by: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SystemMetricsRead(APIModel):
    generated_at: datetime
    tenant_id: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)


class FailureMemoryOccurrenceRead(APIModel):
    run_id: str
    case_id: str
    status: str | None = None
    review_status: str | None = None
    executor: str | None = None
    verify_profile: dict[str, Any] = Field(default_factory=dict)
    junit: dict[str, Any] = Field(default_factory=dict)
    evidence_refs: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    next_action: str | None = None
    updated_at: str | None = None


class FailureMemoryPatternRead(APIModel):
    pattern_id: str
    primary_category: str
    verify_profile_name: str | None = None
    executor: str | None = None
    occurrence_count: int
    latest_updated_at: str | None = None
    affected_run_ids: list[str] = Field(default_factory=list)
    affected_case_ids: list[str] = Field(default_factory=list)
    sample_failure_messages: list[str] = Field(default_factory=list)
    sample_evidence_gaps: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    occurrences: list[FailureMemoryOccurrenceRead] = Field(default_factory=list)


class FailureMemoryIndexRead(APIModel):
    generated_at: datetime
    tenant_id: str | None = None
    total_runs_with_memory: int
    pattern_count: int
    patterns: list[FailureMemoryPatternRead] = Field(default_factory=list)


RepairSuggestionType = Literal[
    "bdd_update",
    "assertion_update",
    "data_update",
    "env_update",
    "wait_strategy_update",
    "sandbox_helper_update",
    "no_auto_fix",
]
RepairSuggestionStatus = Literal["proposed", "review_required", "approved", "rejected", "dry_run_ready", "dry_run_failed", "archived"]


class RepairSuggestionChange(APIModel):
    target: str
    change: str
    reason: str | None = None


class RepairSuggestionCreate(APIModel):
    suggestion_id: str | None = None
    run_id: str
    case_id: str
    classification_id: str | None = None
    type: RepairSuggestionType
    summary: str
    proposed_changes: list[RepairSuggestionChange]
    risk: RiskLevel
    requires_review: bool = True
    dry_run_allowed: bool = False
    status: RepairSuggestionStatus = "proposed"
    analysis: dict[str, Any] = Field(default_factory=dict)


class RepairSuggestionRead(RepairSuggestionCreate):
    model_config = ConfigDict(from_attributes=True)
    suggestion_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RepairSuggestionArchiveRequest(APIModel):
    reason: str | None = None


class RepairSuggestionApplyRequest(APIModel):
    suggestion_id: str
    worker_id: str | None = None
    trace_id: str | None = None
    max_jobs: int = Field(default=1, ge=1, le=50)
    payload: dict[str, Any] = Field(default_factory=dict)


RepairApplicationStatus = Literal["patch_previewed", "validated", "draft_created", "failed", "archived"]


class RepairApplicationRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    application_id: str
    suggestion_id: str
    run_id: str
    case_id: str
    worker_command_id: str | None = None
    approval_id: str | None = None
    dry_run_id: str | None = None
    status: RepairApplicationStatus
    applied: bool = False
    patch_preview: list[dict[str, Any]] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RepairApplicationDraftSpecRequest(APIModel):
    spec_id: str | None = None
    status: Literal["draft", "generated"] = "draft"


class RepairApplicationDraftSpecResult(APIModel):
    application: RepairApplicationRead
    executable_spec: ExecutableSpecRead


class RepairApplicationValidateDraftRequest(APIModel):
    env_id: str | None = None
    data_bundle_ids: list[str] = Field(default_factory=list)
    language: Literal["zh-CN", "en"] = "zh-CN"
    include_traceability_tags: bool = True
    strict_assertions: bool = True
    create_run: bool = True
    dispatch_worker: bool = False
    worker_id: str | None = None
    max_jobs: int | None = Field(default=None, ge=1, le=50)


CodeRepositoryProvider = Literal["local", "github", "gitlab"]
CodeRepositoryStatus = Literal["active", "disabled", "archived"]
CodeRepairChangeStatus = Literal[
    "requested",
    "previewed",
    "worktree_applied",
    "pr_ready",
    "failed",
    "archived",
    "pr_opened",
    "regression_requested",
    "regression_running",
    "regression_passed",
    "regression_failed",
    "merge_ready",
    "merge_failed",
    "merged",
]


class CodeRepositoryCreate(APIModel):
    repo_id: str | None = None
    name: str
    provider: CodeRepositoryProvider = "local"
    default_branch: str = "main"
    local_path: str | None = None
    remote_url: str | None = None
    auth_secret_ref: str | None = None
    status: CodeRepositoryStatus = "active"
    metadata: dict[str, Any] = Field(default_factory=dict)


class CodeRepositoryUpdate(APIModel):
    name: str | None = None
    provider: CodeRepositoryProvider | None = None
    default_branch: str | None = None
    local_path: str | None = None
    remote_url: str | None = None
    auth_secret_ref: str | None = None
    status: CodeRepositoryStatus | None = None
    metadata: dict[str, Any] | None = None


class CodeRepositoryRead(CodeRepositoryCreate):
    model_config = ConfigDict(from_attributes=True)
    repo_id: str
    remote_url_display: str | None = None
    remote_url_redacted: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CodeRepairChangeRequest(APIModel):
    repo_id: str
    branch_name: str | None = None
    base_branch: str | None = None
    approval_id: str | None = None
    apply_to_worktree: bool = True
    dispatch_worker: bool = True
    worker_id: str | None = None
    max_jobs: int = Field(default=1, ge=1, le=50)
    payload: dict[str, Any] = Field(default_factory=dict)


class CodeRepairChangeRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    change_id: str
    application_id: str
    run_id: str
    suggestion_id: str
    repo_id: str
    branch_name: str
    base_branch: str
    status: CodeRepairChangeStatus
    patch: list[dict[str, Any]] = Field(default_factory=list)
    changed_files: list[dict[str, Any]] = Field(default_factory=list)
    diff_path: str | None = None
    worktree_path: str | None = None
    validation: dict[str, Any] = Field(default_factory=dict)
    pr_url: str | None = None
    pr_provider: str | None = None
    pr_number: int | None = None
    regression_batch_id: str | None = None
    merge_result: dict[str, Any] = Field(default_factory=dict)
    worker_command_id: str | None = None
    approval_id: str | None = None
    created_by: str
    evidence_refs: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CodeRepairOpenPullRequestRequest(APIModel):
    provider: CodeRepositoryProvider | None = None
    title: str | None = None
    body: str | None = None
    draft: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class CodeRepairOpenPullRequestCommandRequest(CodeRepairOpenPullRequestRequest):
    worker_id: str | None = None
    max_jobs: int = Field(default=1, ge=1, le=50)
    trace_id: str | None = None


class CodeRepairRegressionRequest(APIModel):
    suite_id: str | None = None
    spec_ids: list[str] = Field(default_factory=list)
    env_id: str | None = None
    data_bundle_ids: list[str] | None = None
    dispatch_worker: bool = True
    worker_id: str | None = None
    max_jobs: int | None = Field(default=None, ge=1, le=50)
    payload: dict[str, Any] = Field(default_factory=dict)


class CodeRepairMergeRequest(APIModel):
    require_pr_open: bool = True
    require_regression_passed: bool = True
    require_remote_checks_passed: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class CodeRepairMergeCommandRequest(CodeRepairMergeRequest):
    worker_id: str | None = None
    max_jobs: int = Field(default=1, ge=1, le=50)
    trace_id: str | None = None


class CodeRepairStatusSyncRequest(APIModel):
    worker_id: str | None = None
    max_jobs: int = Field(default=1, ge=1, le=50)
    trace_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class CodeRepairWebhookRead(APIModel):
    provider: str
    event: str
    action: str
    ignored: bool = False
    repository_id: str | None = None
    change_id: str | None = None
    status: str
    pr_url: str | None = None
    pr_number: int | None = None
    branch_name: str | None = None
    webhook_record_path: str | None = None
    sync_performed: bool = False
    sync_status: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    merge_result: dict[str, Any] = Field(default_factory=dict)


DryRunMode = Literal["lint_only", "compile_only", "test_env_execute"]
DryRunStatus = Literal["passed", "failed", "blocked", "not_executed"]
DryRunNextAction = Literal["human_review", "discard", "rerun_dry_run", "ready_for_approval"]


class DryRunCheck(APIModel):
    name: str
    status: DryRunStatus
    message: str | None = None


class DryRunCreate(APIModel):
    dry_run_id: str | None = None
    suggestion_id: str
    run_id: str
    case_id: str
    mode: DryRunMode = "lint_only"
    targets: list[str]
    requires_approval_before_execute: bool = True


class DryRunRead(DryRunCreate):
    model_config = ConfigDict(from_attributes=True)
    dry_run_id: str
    status: DryRunStatus
    checks: list[DryRunCheck] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    next_action: DryRunNextAction | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class JobQueueRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    job_id: str
    job_type: str
    status: str
    priority: int
    run_id: str | None = None
    trace_id: str | None = None
    route_id: str | None = None
    executable_spec_id: str | None = None
    executor: str | None = None
    env_id: str | None = None
    worker_command_id: str | None = None
    attempts: int
    last_error: str | None = None
    run_at: datetime | None = None
    locked_at: datetime | None = None
    lock_owner: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class WorkerCommandCreate(APIModel):
    command_type: WorkerCommandType = "run_once"
    worker_id: str | None = None
    target_run_id: str | None = None
    max_jobs: int = Field(default=1, ge=1, le=50)
    trace_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkerCommandRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    command_id: str
    command_type: str
    status: str
    requested_by: str
    trace_id: str
    worker_id: str
    target_run_id: str | None = None
    target_job_id: str | None = None
    max_jobs: int
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class WorkerCommandActionResponse(APIModel):
    command: WorkerCommandRead
    replacement_command: WorkerCommandRead | None = None


class CodeRepairChangeCreateResult(APIModel):
    code_change: CodeRepairChangeRead
    worker_command: WorkerCommandRead | None = None


class ExecutionRunBatchCreateResult(APIModel):
    batch_id: str
    trace_id: str
    requested_spec_ids: list[str]
    created_count: int
    skipped_count: int
    runs: list[ExecutionRunRead] = Field(default_factory=list)
    skipped: list[ExecutionRunBatchCreateSkip] = Field(default_factory=list)
    worker_command: WorkerCommandRead | None = None


class RepairApplicationValidateDraftResult(APIModel):
    application: RepairApplicationRead
    compile_result: BddCompileResult
    execution_batch: ExecutionRunBatchCreateResult | None = None


class ExecutionBatchRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    batch_id: str
    trace_id: str
    suite_id: str | None = None
    status: str
    source: str
    requested_by: str
    worker_command_id: str | None = None
    requested_spec_ids: list[str] = Field(default_factory=list)
    run_ids: list[str] = Field(default_factory=list)
    skipped: list[ExecutionRunBatchCreateSkip] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ExecutionBatchRunDetailRead(APIModel):
    run: ExecutionRunRead
    artifacts: list[ExecutionRunArtifactRead] = Field(default_factory=list)


class ExecutionBatchDetailRead(ExecutionBatchRead):
    worker_command: WorkerCommandRead | None = None
    run_details: list[ExecutionBatchRunDetailRead] = Field(default_factory=list)


class ExecutionBatchRetryRequest(APIModel):
    trace_id: str | None = None
    worker_id: str | None = None
    dispatch_worker: bool = True
    max_jobs: int | None = Field(default=None, ge=1, le=50)
    retry_statuses: list[ExecutionStatus] = Field(
        default_factory=lambda: [
            ExecutionStatus.FAILED,
            ExecutionStatus.ERROR,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.BLOCKED,
        ]
    )


class WorkbenchAssetSelection(APIModel):
    schema_path: str
    example_path: str


class WorkbenchExecutionRequest(APIModel):
    selections: list[WorkbenchAssetSelection] = Field(min_length=1, max_length=50)
    service_origin: Literal["desktop_managed", "external_service"] = "external_service"
    dispatch_worker: bool = True
    worker_id: str | None = None
    delay_ms: int = Field(default=0, ge=0, le=30_000)


class WorkbenchRunCompareRequest(APIModel):
    run_ids: list[str] = Field(min_length=2, max_length=2)


class AuditEventRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    event_id: str
    trace_id: str
    actor: str
    action: str
    resource_type: str
    resource_id: str
    outcome: AuditOutcome
    details: dict[str, Any] = Field(default_factory=dict)
    redacted: bool = True
    created_at: datetime


class CiCdIntegrationCreate(APIModel):
    integration_id: str | None = None
    provider: CIProvider
    trigger: CITrigger
    suite_id: str
    repository_id: str | None = None
    status_context: str = "ai-test-platform/gate"
    gates: dict[str, Any] = Field(default_factory=dict)
    reporting: dict[str, Any] = Field(default_factory=dict)


class CiCdIntegrationUpdate(APIModel):
    provider: CIProvider | None = None
    trigger: CITrigger | None = None
    suite_id: str | None = None
    repository_id: str | None = None
    status_context: str | None = None
    gates: dict[str, Any] | None = None
    reporting: dict[str, Any] | None = None


class CiCdIntegrationRead(CiCdIntegrationCreate):
    model_config = ConfigDict(from_attributes=True)
    integration_id: str


CiGateStatus = Literal["passed", "failed", "blocked", "inconclusive"]


class CiGateCheckRead(APIModel):
    name: str
    status: CiGateStatus
    reason: str
    details: dict[str, Any] = Field(default_factory=dict)


class CiGateEvaluationRead(APIModel):
    evaluation_id: str
    integration_id: str
    batch_id: str
    trace_id: str
    status: CiGateStatus
    evaluated_by: str
    checks: list[CiGateCheckRead] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    gates: dict[str, Any] = Field(default_factory=dict)
    reporting: dict[str, Any] = Field(default_factory=dict)
    writeback: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: datetime


class CiStatusPayloadRead(APIModel):
    evaluation_id: str
    integration_id: str
    repository_id: str | None = None
    status_context: str | None = None
    provider: str
    status: CiGateStatus
    state: str
    conclusion: str
    title: str
    summary: str
    details_url: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(APIModel):
    status: str


class ReadyResponse(APIModel):
    status: str
    database: str


class ExecutorRouteDecisionRead(APIModel):
    model_config = ConfigDict(from_attributes=True)
    route_id: str
    case_id: str
    case_type: str
    selected_executor: str
    decision: str
    reasons: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    registry_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
