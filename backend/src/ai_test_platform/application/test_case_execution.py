"""Application service layer.

This module is the boundary between HTTP/worker orchestration and persistence.
It performs validation, audit logging, artifact bookkeeping, and read-model
serialization for the platform main resource types.
"""

from __future__ import annotations

import logging
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    AssertionRead,
    ApprovalDecisionCreate,
    ApprovalDecisionRead,
    ApprovalInboxRead,
    ApprovalRequestCreate,
    ApprovalRequestRead,
    ApprovalTimelineEventRead,
    DataBundleCreate,
    DataBundleRead,
    BddCompileResult,
    CiCdIntegrationCreate,
    CiCdIntegrationRead,
    CiCdIntegrationUpdate,
    DryRunCreate,
    DryRunRead,
    EnvProfileCreate,
    EnvProfileRead,
    ExecutableSpecCreate,
    ExecutableSpecBddCompileRequest,
    ExecutableSpecDeriveRequest,
    ExecutableSpecDeriveResult,
    ExecutableSpecRead,
    AssertionReviewCreate,
    AssertionReviewRead,
    CodeRepairChangeCreateResult,
    CodeRepairChangeRead,
    CodeRepairChangeRequest,
    CodeRepairMergeCommandRequest,
    CodeRepairMergeRequest,
    CodeRepairOpenPullRequestCommandRequest,
    CodeRepairOpenPullRequestRequest,
    CodeRepairRegressionRequest,
    CodeRepairStatusSyncRequest,
    CodeRepairWebhookRead,
    CodeRepositoryCreate,
    CodeRepositoryRead,
    CodeRepositoryUpdate,
    ExecutionRunBatchCreateRequest,
    ExecutionRunBatchCreateResult,
    ExecutionRunBatchCreateSkip,
    ExecutionBatchDetailRead,
    ExecutionBatchRead,
    ExecutionBatchRetryRequest,
    ExecutionRunCreate,
    ExecutionRunRead,
    FailureClassificationCreate,
    FailureClassificationRead,
    ExecutorRouteDecisionRead,
    JobQueueRead,
    RepairApplicationDraftSpecRequest,
    RepairApplicationDraftSpecResult,
    RepairApplicationRead,
    RepairApplicationValidateDraftRequest,
    RepairApplicationValidateDraftResult,
    ExecutionRunRetryRequest,
    RepairSuggestionApplyRequest,
    RepairSuggestionArchiveRequest,
    RepairSuggestionCreate,
    RepairSuggestionRead,
    RequirementSourceCreate,
    RequirementSourceRead,
    RequirementSourceUpdate,
    RequirementSourceUploadCreate,
    RiskEvaluationCreate,
    RiskEvaluationRead,
    TestCaseBddCompileRequest,
    TestCaseRead,
    TestCaseCreate,
    TestSuiteCreate,
    TestSuiteDispatchRequest,
    TestSuitePreflightRead,
    TestSuiteRead,
    TestSuiteUpdate,
    ExecutableSpecBddBatchCompileRequest,
    ExecutableSpecBddBatchCompileResult,
    ExecutableSpecBddBatchCompileSkip,
    FunctionalCaseGenerationRunRead,
    FunctionalCaseGenerationRequest,
    FunctionalCaseReviewRequest,
    FunctionalTestCaseCreate,
    FunctionalTestCaseRead,
    WorkerCommandActionResponse,
    WorkerCommandCreate,
    WorkerCommandRead,
)
from ai_test_platform.application.audit import (
    list_audit_events,
    record_audit_event,
    serialize_audit_event,
)
from ai_test_platform.application.artifact_cleanup import cleanup_artifacts
from ai_test_platform.application.approvals import (
    create_approval_request,
    decide_approval,
    evaluate_risk,
    get_approval_request,
    get_approval_timeline,
    list_approval_inbox,
    list_approval_requests,
    list_risk_evaluations,
)
from ai_test_platform.application.bdd import (
    build_blockers,
    build_executable_spec_blockers,
    build_executable_spec_warnings,
    build_warnings,
    render_executable_spec_feature,
    render_feature,
)
from ai_test_platform.application import requirement_sources as _requirement_sources_services
from ai_test_platform.application.common import _apply_pagination, bind_session_tenant, make_id, normalize_trace_id
from ai_test_platform.application.code_repair import (
    _code_repair_regression_passed as _code_repair_regression_passed_core,
    _code_repair_regression_snapshot as _code_repair_regression_snapshot_core,
    _load_code_repair_change_record as _load_code_repair_change_record_core,
    apply_code_repair_change_for_run as apply_code_repair_change_for_run_core,
    attach_worker_command_to_code_repair_regression as attach_worker_command_to_code_repair_regression_core,
    create_code_repair_change_for_application as create_code_repair_change_for_application_core,
    get_code_repair_change as get_code_repair_change_core,
    list_code_repair_changes as list_code_repair_changes_core,
    merge_code_repair_change as merge_code_repair_change_core,
    merge_code_repair_change_for_run as merge_code_repair_change_for_run_core,
    open_code_repair_pull_request as open_code_repair_pull_request_core,
    open_code_repair_pull_request_for_run as open_code_repair_pull_request_for_run_core,
    record_code_repair_webhook_event as record_code_repair_webhook_event_core,
    request_code_repair_merge as request_code_repair_merge_core,
    request_code_repair_pre_merge_regression as request_code_repair_pre_merge_regression_core,
    request_code_repair_pull_request_open as request_code_repair_pull_request_open_core,
    request_code_repair_status_sync as request_code_repair_status_sync_core,
    serialize_code_repair_change as serialize_code_repair_change_core,
    sync_code_repair_change_status as sync_code_repair_change_status_core,
    sync_code_repair_change_status_for_run as sync_code_repair_change_status_for_run_core,
    sync_code_repair_change_statuses as sync_code_repair_change_statuses_core,
    get_pull_request_provider,
)
from ai_test_platform.application.code_repository import (
    create_code_repository,
    delete_code_repository,
    get_code_repository,
    list_code_repositories,
    load_code_repository as _load_code_repository,
    redact_repository_remote_url,
    serialize_code_repository,
    update_code_repository,
    validate_repository_remote_url,
)
from ai_test_platform.application.ci_gate import (
    _execution_batch_ci_context,
    build_ci_gate_evaluation_report_file,
    build_ci_status_payload,
    evaluate_ci_gate_for_batch,
    get_ci_gate_evaluation,
    list_ci_gate_evaluations,
    maybe_auto_publish_ci_gate_for_batch,
    maybe_auto_publish_ci_gate_for_run,
    publish_ci_gate_evaluation,
    serialize_ci_gate_evaluation,
)
from ai_test_platform.application.ci_cd_integration import (
    create_ci_cd_integration,
    delete_ci_cd_integration,
    dispatch_ci_cd_integration_core,
    get_ci_cd_integration,
    list_ci_cd_integrations,
    load_ci_cd_integration as _load_ci_cd_integration,
    serialize_ci_integration,
    update_ci_cd_integration,
)
from ai_test_platform.application.dry_run import create_dry_run, list_dry_runs
from ai_test_platform.application.functional_case_generation import generate_functional_case_skill_output
from ai_test_platform.application.functional_case_builders import (
    _build_functional_case_from_generated,
    _functional_case_id_for_generated_case,
    _latest_functional_case_version,
    _positive_int,
)
from ai_test_platform.application.functional_case_exports import (
    _write_functional_cases_template_xlsx,
    _write_generation_cases_xlsx,
    _write_generation_test_points_xmind,
)
from ai_test_platform.application.execution_control import (
    execution_run_cancellation_file,
    write_execution_run_cancellation_file,
)
from ai_test_platform.application.execution_batch import (
    _execution_batch_live_status,
    _load_execution_batch_runs,
    _load_execution_batch_worker_command,
    attach_worker_command_to_execution_batch_core,
    build_execution_batch_report_file_core,
    cancel_execution_batch_core,
    get_execution_batch_detail_core,
    list_execution_batches as list_execution_batches_core,
    load_execution_batch_for_run,
    load_execution_batch_record,
    retry_execution_batch_core,
    serialize_execution_batch,
    serialize_execution_batch_detail_core,
)
from ai_test_platform.application.execution_run import (
    get_execution_artifact_record,
    get_execution_run,
    get_execution_run_trace_events,
    list_execution_artifacts,
    list_execution_runs,
    load_execution_run_record as _load_execution_run_record,
    serialize_execution_artifact,
    serialize_execution_run,
)
from ai_test_platform.application.executable_specs import (
    create_executable_spec as create_executable_spec_core,
    delete_executable_spec as delete_executable_spec_core,
    derive_executable_specs_from_functional_cases as derive_executable_specs_from_functional_cases_core,
    get_executable_spec as get_executable_spec_core,
    list_executable_specs as list_executable_specs_core,
    load_executable_spec_record as load_executable_spec_record_core,
)
from ai_test_platform.application.execution_reconciliation import (
    _run_ids_from_worker_command,
    reconcile_stale_executions,
)
from ai_test_platform.application.executor_routing import (
    _requires_functional_case_lineage,
    select_executor,
)
from ai_test_platform.application.execution_resources import (
    create_data_bundle,
    create_env_profile,
    delete_data_bundle,
    delete_env_profile,
    get_data_bundle,
    get_env_profile,
    list_data_bundles,
    list_env_profiles,
    load_data_bundle as _load_data_bundle,
    load_env_profile as _load_env_profile,
    serialize_data_bundle,
    serialize_env_profile,
    update_data_bundle,
    update_env_profile,
)
from ai_test_platform.application.execution_harness import (
    _execution_run_harness_plan,
    _execution_run_harness_state,
    _execution_run_harness_verify_result,
    _render_execution_run_harness_verify_checklist_markdown,
    update_execution_run_harness,
)
from ai_test_platform.application.failure_memory import (
    get_failure_memory_index,
    related_failure_memory_context as _related_failure_memory_context,
)
from ai_test_platform.application.functional_cases import (
    create_functional_test_case as create_functional_test_case_core,
    get_functional_test_case as get_functional_test_case_core,
    list_functional_test_cases as list_functional_test_cases_core,
    load_functional_test_case_for_review as load_functional_test_case_for_review_core,
    review_functional_test_case as review_functional_test_case_core,
)
from ai_test_platform.application.observability import (
    acknowledge_system_alert,
    get_system_metrics,
    list_system_alerts,
    record_system_alert,
    resolve_system_alert,
    serialize_system_alert,
)
from ai_test_platform.application.redaction import redact_sensitive_data
from ai_test_platform.application.repair import (
    _repair_application_applicability,
    _validate_repair_suggestion_apply_gate,
    apply_repair_suggestion_for_run,
    archive_repair_suggestion,
    create_repair_suggestion,
    list_repair_suggestions,
)
from ai_test_platform.application.requirement_source_files import (
    _docx_embedded_assets,
    _extract_uploaded_text,
    _ocr_image_file,
    _requirement_source_root,
    _unique_upload_path,
    _uploaded_file_kind,
    _uploaded_metric_definitions,
    _uploaded_source_reference,
)
from ai_test_platform.application.requirement_sources import (
    _make_unique_requirement_source_id,
    create_requirement_source,
    delete_requirement_source,
    get_requirement_source,
    list_functional_case_generation_runs,
    list_requirement_sources,
    update_requirement_source,
)
from ai_test_platform.application.result_governance import (
    _validate_result_governance_payload,
    create_assertion_review,
    create_failure_classification,
    list_assertion_reviews,
    list_failure_classifications,
)
from ai_test_platform.application.serializers import (
    serialize_approval_request,
    serialize_assertion,
    serialize_assertion_review,
    serialize_decision,
    serialize_dry_run,
    serialize_executable_spec,
    serialize_failure_classification,
    serialize_functional_case_generation_run,
    serialize_functional_test_case,
    serialize_job_queue,
    serialize_repair_application,
    serialize_repair_suggestion,
    serialize_requirement_source,
    serialize_risk_evaluation,
    serialize_route_decision,
    serialize_test_case,
    serialize_worker_command,
)
from ai_test_platform.application.test_suites import (
    create_test_suite as create_test_suite_core,
    delete_test_suite as delete_test_suite_core,
    dispatch_test_suite as dispatch_test_suite_core,
    get_test_suite as get_test_suite_core,
    list_test_suites as list_test_suites_core,
    load_test_suite_record as load_test_suite_record_core,
    preflight_test_suite as preflight_test_suite_core,
    update_test_suite as update_test_suite_core,
)
from ai_test_platform.application.worker_commands import (
    _find_active_job_for_run,
    _find_queued_job_for_run,
    _request_execution_run_cancel,
    cancel_worker_command,
    create_worker_command,
    get_latest_auto_healing_command_for_run,
    get_worker_command,
    list_job_queue,
    list_worker_commands,
    retry_execution_run,
    retry_worker_command,
)
from ai_test_platform.domain.enums import ApprovalDecision, ApprovalStatus, AuditOutcome, ExecutionExecutor, ExecutionStatus, RiskDecision
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.audit import AuditEvent
from ai_test_platform.infrastructure.db.models.ci import CiCdIntegration, CiGateEvaluation
from ai_test_platform.infrastructure.db.models.code import CodeRepairChange
from ai_test_platform.infrastructure.db.models.execution import (
    AssertionReview,
    DryRun,
    ExecutionBatch,
    ExecutionRun,
    FailureClassification,
    JobQueue,
    RepairApplication,
    RepairSuggestion,
    WorkerCommand,
)
from ai_test_platform.infrastructure.db.models.governance import (
    ApprovalDecision as ApprovalDecisionORM,
    ApprovalRequest,
    ExecutorRouteDecision,
    RiskEvaluation,
)
from ai_test_platform.infrastructure.db.models.test_case import (
    BddCompilation,
    ExecutableSpec,
    FunctionalCaseGenerationRun,
    FunctionalTestCase,
    RequirementSource,
    TestSuite,
    TestCaseAssertion,
    TestCaseVersion,
)
from ai_test_platform.infrastructure.storage.artifacts import (
    artifact_root_path,
    build_artifact_response,
    sync_artifact_path,
)
from ai_test_platform.settings import Settings


logger = logging.getLogger(__name__)


def _session_settings(session: Session) -> Settings | None:
    """Return settings attached to the SQLAlchemy session, when available."""
    settings = session.info.get("settings")
    return settings if isinstance(settings, Settings) else None


def _load_functional_test_case_record(
    session: Session,
    functional_case_id: str,
    version: int,
) -> FunctionalTestCase:
    """Load the exact functional-case version used by an executable spec."""
    functional_case = session.scalar(
        select(FunctionalTestCase).where(
            FunctionalTestCase.functional_case_id == functional_case_id,
            FunctionalTestCase.version == version,
        )
    )
    if functional_case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"functional test case {functional_case_id!r} version {version} not found",
        )
    return functional_case


def _field_was_set(payload: Any, field_name: str) -> bool:
    """Return whether a Pydantic field was explicitly supplied by the caller."""
    return field_name in getattr(payload, "model_fields_set", set())


def _load_executable_spec_record(session: Session, spec_id: str) -> ExecutableSpec:
    """从数据库、配置或文件中加载可执行规格，并把缺失情况转换成调用方可处理的结果。"""
    return load_executable_spec_record_core(session, spec_id)


def _load_test_case(session: Session, case_id: str, version: int | None = None) -> TestCaseVersion:
    """从数据库、配置或文件中加载测试用例，并把缺失情况转换成调用方可处理的结果。"""
    query = select(TestCaseVersion).options(selectinload(TestCaseVersion.assertions)).where(TestCaseVersion.case_id == case_id)
    if version is not None:
        query = query.where(TestCaseVersion.version == version)
    else:
        query = query.order_by(TestCaseVersion.version.desc())
    record = session.scalar(query)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"test case {case_id!r} not found")
    return record


def create_test_case(session: Session, payload: TestCaseCreate, actor: ActorContext) -> TestCaseRead:
    """校验输入和依赖关系后创建测试用例记录，并准备审计、后台命令或返回值。"""
    case_id = (payload.case_id or make_id("TC")).strip()
    if not case_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="case_id cannot be empty")
    existing = session.scalar(
        select(TestCaseVersion.id).where(
            TestCaseVersion.case_id == case_id,
            TestCaseVersion.version == payload.version,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"test case {case_id!r} version {payload.version} already exists",
        )

    record = TestCaseVersion(
        case_id=case_id,
        version=payload.version,
        requirement_id=payload.requirement_id,
        test_point_id=payload.test_point_id,
        title=payload.title,
        description=payload.description,
        type=payload.type,
        method=payload.method,
        priority=payload.priority,
        automation_level=payload.automation_level,
        automation_candidate=payload.automation_candidate,
        executor_hint=payload.executor_hint,
        preconditions_json=payload.preconditions,
        steps_json=payload.steps,
        expected_results_json=payload.expected_results,
        data_requirements_json=payload.data_requirements,
        environment_requirements_json=payload.environment_requirements,
        risk_level=payload.risk_level,
        risk_flags_json=payload.risk_flags,
        review_status=payload.review_status,
        tags_json=payload.tags,
        payload_json={**payload.model_dump(mode="json"), "case_id": case_id},
    )
    session.add(record)
    session.flush()

    for assertion in payload.assertions:
        session.add(
            TestCaseAssertion(
                case_version_id=record.id,
                case_id=record.case_id,
                version=record.version,
                assertion_id=assertion.assertion_id,
                assertion_type=assertion.assertion_type,
                target=assertion.target,
                expected_json=assertion.expected,
                required_evidence_json=assertion.required_evidence,
            )
        )

    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="test_case_created",
        resource_type="test_case",
        resource_id=record.case_id,
        outcome=AuditOutcome.SUCCESS,
        details={"case_id": record.case_id, "version": record.version},
    )
    return serialize_test_case(_load_test_case(session, record.case_id, record.version))


def get_test_case(session: Session, case_id: str, version: int | None = None) -> TestCaseRead:
    """按标识读取测试用例记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_test_case(_load_test_case(session, case_id, version))


def list_test_cases(
    session: Session,
    *,
    case_type: str | None = None,
    executor_hint: str | None = None,
    review_status: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[TestCaseRead]:
    """按筛选条件和分页参数查询测试用例列表，返回给 API 层或前端列表页使用。"""
    query = select(TestCaseVersion).options(selectinload(TestCaseVersion.assertions))
    if case_type is not None:
        query = query.where(TestCaseVersion.type == case_type)
    if executor_hint is not None:
        query = query.where(TestCaseVersion.executor_hint == executor_hint)
    if review_status is not None:
        query = query.where(TestCaseVersion.review_status == review_status)
    query = _apply_pagination(query.order_by(TestCaseVersion.updated_at.desc(), TestCaseVersion.case_id.asc()), offset=offset, limit=limit)
    return [serialize_test_case(test_case) for test_case in session.scalars(query).unique()]


def compile_test_case(
    session: Session,
    case_id: str,
    payload: TestCaseBddCompileRequest,
    actor: ActorContext,
) -> BddCompileResult:
    """把测试用例编译为执行器可消费的 BDD、脚本或结构化规格。"""
    if not payload.env_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="env_id is required for legacy test case compilation")
    test_case = _load_test_case(session, case_id, payload.version)
    env_profile = _load_env_profile(session, payload.env_id)
    data_bundles = [_load_data_bundle(session, data_bundle_id) for data_bundle_id in payload.data_bundle_ids]

    blockers = build_blockers(test_case, payload.strict_assertions)
    warnings = build_warnings(test_case, env_profile, data_bundles)
    feature_text, feature_hash = render_feature(
        test_case,
        env_profile,
        data_bundles,
        language=payload.language,
        include_traceability_tags=payload.include_traceability_tags,
    )
    status_value = "blocked" if blockers else "compiled"
    request_id = payload.request_id or make_id("BDD")

    compilation = BddCompilation(
        request_id=request_id,
        case_version_id=test_case.id,
        case_id=test_case.case_id,
        version=test_case.version,
        env_id=payload.env_id,
        data_bundle_ids_json=payload.data_bundle_ids,
        status=status_value,
        feature_file_name=f"{test_case.case_id.lower()}.feature",
        feature_text=feature_text,
        warnings_json=warnings,
        blockers_json=blockers,
        feature_hash=feature_hash,
        compiler_version="v1",
        request_json=payload.model_dump(mode="json"),
        result_json={
            "request_id": request_id,
            "case_id": test_case.case_id,
            "version": test_case.version,
            "status": status_value,
            "feature_file_name": f"{test_case.case_id.lower()}.feature",
            "feature_text": feature_text,
            "feature_hash": feature_hash,
            "warnings": warnings,
            "blockers": blockers,
        },
    )
    session.add(compilation)

    if not blockers and test_case.review_status != "bdd_compiled":
        test_case.review_status = "bdd_compiled"

    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="bdd_compiled",
        resource_type="test_case",
        resource_id=test_case.case_id,
        outcome=AuditOutcome.SUCCESS,
        details={"request_id": request_id, "status": status_value, "feature_hash": feature_hash},
    )

    return BddCompileResult(
        request_id=request_id,
        case_id=test_case.case_id,
        version=test_case.version,
        status=status_value,
        feature_file_name=compilation.feature_file_name,
        feature_text=feature_text,
        feature_hash=feature_hash,
        warnings=warnings,
        blockers=blockers,
    )


def create_execution_run(
    session: Session,
    payload: ExecutionRunCreate,
    actor: ActorContext,
) -> tuple[ExecutionRunRead, ExecutorRouteDecisionRead]:
    """校验输入和依赖关系后创建执行运行记录，并准备审计、后台命令或返回值。"""

    executable_spec_id: str | None = None
    functional_case_id: str | None = None
    functional_case_version: int | None = None
    compiled_artifact: dict[str, Any] = {}
    functional_case_traceability: dict[str, Any] = {}

    if payload.executable_spec_id:
        spec = _load_executable_spec_record(session, payload.executable_spec_id)
        functional_case = _load_functional_test_case_record(session, spec.functional_case_id, spec.functional_case_version)
        executable_spec_id = spec.spec_id
        functional_case_id = functional_case.functional_case_id
        functional_case_version = functional_case.version
        case_id = functional_case.functional_case_id
        case_version = functional_case.version
        case_type = spec.channel
        env_id = payload.env_id or spec.env_id
        if not env_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="env_id is required because executable spec has no bound environment",
            )
        data_bundle_ids = (
            payload.data_bundle_ids
            if _field_was_set(payload, "data_bundle_ids")
            else list(spec.data_bundle_ids_json or [])
        )
        requested_executor = payload.executor.value if payload.executor else spec.executor
        compiled_artifact = dict(spec.compiled_artifact_json or {})
        feature_file_hash = payload.feature_file_hash or compiled_artifact.get("feature_hash")
        functional_case_traceability = {
            "source_id": functional_case.source_id,
            "functional_case_id": functional_case.functional_case_id,
            "functional_case_version": functional_case.version,
            "requirement_id": functional_case.requirement_id,
            "test_point_id": functional_case.test_point_id,
            "title": functional_case.title,
            "business_steps": functional_case.business_steps_json,
            "expected_results": functional_case.expected_results_json,
        }
        route_payload = {
            "entrypoint": "executable_spec",
            "batch_id": payload.batch_id,
            "executable_spec_id": executable_spec_id,
            "functional_case_id": functional_case_id,
            "functional_case_version": functional_case_version,
            "lineage_required": payload.require_functional_case_lineage,
            "requested_executor": payload.executor.value if payload.executor else None,
            "spec_executor": spec.executor,
            "env_id": env_id,
            "data_bundle_ids": data_bundle_ids,
        }
    else:
        if not payload.case_id or payload.case_version is None or not payload.env_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="case_id, case_version and env_id are required when executable_spec_id is not provided",
            )
        test_case = _load_test_case(session, payload.case_id, payload.case_version)
        case_id = test_case.case_id
        case_version = test_case.version
        case_type = test_case.type
        if payload.require_functional_case_lineage and _requires_functional_case_lineage(case_type):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "UI/mobile automation must start from executable_spec_id derived from a functional test case; "
                    "generate or review functional cases first, then derive executable specs"
                ),
            )
        env_id = payload.env_id
        data_bundle_ids = list(payload.data_bundle_ids)
        requested_executor = payload.executor.value if payload.executor else payload.executor_hint.value
        feature_file_hash = payload.feature_file_hash
        route_payload = {
            "entrypoint": "legacy_test_case",
            "batch_id": payload.batch_id,
            "lineage_required": payload.require_functional_case_lineage,
            "executor_hint": payload.executor_hint.value,
            "requested_executor": payload.executor.value if payload.executor else None,
            "env_id": env_id,
            "data_bundle_ids": data_bundle_ids,
        }

    _load_env_profile(session, env_id)
    for data_bundle_id in data_bundle_ids:
        _load_data_bundle(session, data_bundle_id)
    selected_executor, decision, reasons, requires_approval = select_executor(
        session,
        case_type,
        requested_executor,
    )
    route_id = make_id("ROUTE")
    run_id = payload.run_id or make_id("RUN")
    trace_id = normalize_trace_id(payload.trace_id)
    effective_executor = selected_executor if decision == "routed" else ExecutionExecutor.MANUAL.value
    run_status = ExecutionStatus.QUEUED if decision == "routed" else ExecutionStatus.BLOCKED
    job_id = None
    related_failure_memory = _related_failure_memory_context(
        session,
        case_id=case_id,
        executor=effective_executor,
    )
    metrics = {
        **payload.metrics,
        "route_id": route_id,
        "route_decision": decision,
        "route_reasons": reasons,
        "lineage_required": payload.require_functional_case_lineage,
        "queue_status": "queued" if decision == "routed" else "blocked",
    }
    if functional_case_traceability:
        metrics["functional_case_traceability"] = functional_case_traceability
    if payload.batch_id:
        metrics["batch_id"] = payload.batch_id
    if related_failure_memory:
        metrics["related_failure_memory_count"] = related_failure_memory["occurrence_count"]
    if decision == "routed":
        job_id = make_id("JOB")
        session.add(
            JobQueue(
                job_id=job_id,
                job_type="execution_run_execute",
                status="queued",
                priority=0,
                payload_json={
                    "run_id": run_id,
                    "trace_id": trace_id,
                    "route_id": route_id,
                    "executable_spec_id": executable_spec_id,
                    "functional_case_id": functional_case_id,
                    "functional_case_version": functional_case_version,
                    "case_id": case_id,
                    "case_version": case_version,
                    "executor": effective_executor,
                    "env_id": env_id,
                    "data_bundle_ids": data_bundle_ids,
                    "batch_id": payload.batch_id,
                },
                run_at=utcnow(),
            )
        )
        record_audit_event(
            session,
            trace_id=trace_id,
            actor=actor.actor,
            action="job_queue_created",
            resource_type="job_queue",
            resource_id=job_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "run_id": run_id,
                "route_id": route_id,
                "executor": effective_executor,
                "env_id": env_id,
                "executable_spec_id": executable_spec_id,
                "functional_case_id": functional_case_id,
                "batch_id": payload.batch_id,
                "suite_id": payload.suite_id,
            },
        )
        metrics["job_id"] = job_id

    route = ExecutorRouteDecision(
        route_id=route_id,
        case_id=case_id,
        case_type=case_type,
        selected_executor=selected_executor,
        decision=decision,
        reasons_json=reasons,
        requires_approval=requires_approval,
        registry_id="default",
        payload_json=route_payload,
    )
    session.add(route)

    initial_harness_memory = {"related_failure_memory": related_failure_memory} if related_failure_memory else {}
    run = ExecutionRun(
        run_id=run_id,
        trace_id=trace_id,
        suite_id=payload.suite_id,
        executable_spec_id=executable_spec_id,
        functional_case_id=functional_case_id,
        functional_case_version=functional_case_version,
        case_id=case_id,
        case_version=case_version,
        feature_file_hash=feature_file_hash,
        executor=effective_executor,
        env_id=env_id,
        data_bundle_ids_json=data_bundle_ids,
        status=run_status,
        failure_count=0,
        started_at=None,
        finished_at=None,
        artifacts_json={
            **payload.artifacts,
            **({"compiled_artifact": compiled_artifact} if compiled_artifact else {}),
        },
        metrics_json={
            **metrics,
            "entrypoint": "executable_spec" if executable_spec_id else "legacy_test_case",
            "executable_spec_id": executable_spec_id,
            "functional_case_id": functional_case_id,
            "functional_case_version": functional_case_version,
            "batch_id": payload.batch_id,
        },
        harness_json={"memory": initial_harness_memory} if initial_harness_memory else None,
    )
    session.add(run)

    harness_settings = _session_settings(session)
    initial_task_status = "planned" if run_status == ExecutionStatus.QUEUED else "blocked"
    if harness_settings is not None:
        update_execution_run_harness(
            run,
            harness_settings,
            task_status=initial_task_status,
            current_step_id="2",
            actor=actor.actor,
            event_type="task_created",
            message="execution run created and harness initialized",
            payload={
                "route_id": route_id,
                "decision": decision,
                "selected_executor": selected_executor,
                "requires_approval": requires_approval,
                "env_id": env_id,
                "executable_spec_id": executable_spec_id,
                "functional_case_id": functional_case_id,
                "case_id": case_id,
            },
        )
    else:
        run.harness_json = {
            "workspace": {},
            "memory": initial_harness_memory,
            "logs": {},
            "plan": _execution_run_harness_plan(
                run,
                requested_by=actor.actor,
                requested_executor=requested_executor,
                route_decision=decision,
                route_reasons=reasons,
                approval_required=requires_approval,
                task_status=initial_task_status,
            ),
            "state": _execution_run_harness_state(
                run,
                task_status=initial_task_status,
                current_step_id="2",
                approval_required=requires_approval,
                last_event=None,
                route_decision=decision,
                route_reasons=reasons,
            ),
            "verify": _execution_run_harness_verify_result(
                run,
                task_status=initial_task_status,
                approval_required=requires_approval,
                last_event=None,
            ),
            "trace": {
                "event_count": 1,
                "last_event_type": "task_created",
                "last_event_at": utcnow().isoformat(),
                "last_actor": actor.actor,
                "last_step_id": "2",
                "path": "",
            },
        }

    record_audit_event(
        session,
        trace_id=trace_id,
        actor=actor.actor,
        action="execution_run_created",
        resource_type="execution_run",
        resource_id=run_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "route_id": route_id,
            "selected_executor": selected_executor,
            "decision": decision,
            "job_id": job_id,
            "executable_spec_id": executable_spec_id,
            "functional_case_id": functional_case_id,
            "case_id": case_id,
            "env_id": env_id,
        },
    )

    return serialize_execution_run(run), serialize_route_decision(route)


class _BatchRunCreateSkipped(Exception):
    def __init__(self, reason: str, detail: str | None = None) -> None:
        """保存_BatchRunCreateSkipped运行所需的依赖和配置，供后续方法复用。"""
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _http_detail_to_text(detail: Any) -> str:
    """把 HTTPException detail 转换为可写入批次跳过原因的文本。"""
    if isinstance(detail, str):
        return detail
    return str(detail)


def create_execution_runs_from_executable_specs(
    session: Session,
    payload: ExecutionRunBatchCreateRequest,
    actor: ActorContext,
) -> ExecutionRunBatchCreateResult:
    """校验输入和依赖关系后创建执行运行可执行规格记录，并准备审计、后台命令或返回值。"""
    batch_id = make_id("RUNB")
    trace_id = normalize_trace_id(payload.trace_id)
    requested_spec_ids = list(payload.spec_ids)
    allowed_statuses = set(payload.allowed_statuses or [])
    created_runs: list[ExecutionRunRead] = []
    skipped: list[ExecutionRunBatchCreateSkip] = []
    seen_spec_ids: set[str] = set()
    override_data_bundles = _field_was_set(payload, "data_bundle_ids")

    for raw_spec_id in requested_spec_ids:
        spec_id = str(raw_spec_id).strip()
        if not spec_id:
            skipped.append(ExecutionRunBatchCreateSkip(spec_id=spec_id, reason="empty_spec_id"))
            continue
        if spec_id in seen_spec_ids:
            skipped.append(ExecutionRunBatchCreateSkip(spec_id=spec_id, reason="duplicate_spec_id"))
            continue
        seen_spec_ids.add(spec_id)

        spec = session.scalar(select(ExecutableSpec).where(ExecutableSpec.spec_id == spec_id))
        if spec is None:
            skipped.append(ExecutionRunBatchCreateSkip(spec_id=spec_id, reason="executable_spec_not_found"))
            continue
        if allowed_statuses and spec.status not in allowed_statuses:
            skipped.append(
                ExecutionRunBatchCreateSkip(
                    spec_id=spec_id,
                    reason=f"status_{spec.status}_not_allowed",
                    detail=f"allowed_statuses={sorted(allowed_statuses)}",
                )
            )
            continue

        run_payload: dict[str, Any] = {
            "executable_spec_id": spec_id,
            "suite_id": payload.suite_id,
            "trace_id": trace_id,
            "batch_id": batch_id,
        }
        if payload.executor is not None:
            run_payload["executor"] = payload.executor
        if payload.env_id is not None:
            run_payload["env_id"] = payload.env_id
        if override_data_bundles:
            run_payload["data_bundle_ids"] = list(payload.data_bundle_ids)
        if payload.service_origin is not None:
            run_payload["metrics"] = {"service_origin": payload.service_origin}

        try:
            with session.begin_nested():
                run, route = create_execution_run(session, ExecutionRunCreate(**run_payload), actor)
                if route.decision != "routed":
                    raise _BatchRunCreateSkipped(
                        "executor_route_not_routed",
                        f"decision={route.decision}; reasons={route.reasons}",
                    )
            created_runs.append(run)
        except _BatchRunCreateSkipped as exc:
            skipped.append(ExecutionRunBatchCreateSkip(spec_id=spec_id, reason=exc.reason, detail=exc.detail))
        except HTTPException as exc:
            skipped.append(
                ExecutionRunBatchCreateSkip(
                    spec_id=spec_id,
                    reason="execution_run_create_failed",
                    detail=_http_detail_to_text(exc.detail),
                )
            )

    batch = ExecutionBatch(
        batch_id=batch_id,
        trace_id=trace_id,
        suite_id=payload.suite_id,
        status="queued" if created_runs else "completed",
        source="executable_spec_batch",
        requested_by=actor.actor,
        worker_command_id=None,
        requested_spec_ids_json=requested_spec_ids,
        run_ids_json=[run.run_id for run in created_runs],
        skipped_json=[item.model_dump(mode="json") for item in skipped],
        summary_json={
            "created_count": len(created_runs),
            "skipped_count": len(skipped),
            "dispatch_worker": payload.dispatch_worker,
        },
        payload_json=payload.model_dump(mode="json"),
    )
    session.add(batch)
    session.flush()

    record_audit_event(
        session,
        trace_id=trace_id,
        actor=actor.actor,
        action="execution_runs_batch_created",
        resource_type="execution_run_batch",
        resource_id=batch_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "requested_spec_ids": requested_spec_ids,
            "created_run_ids": [run.run_id for run in created_runs],
            "created_count": len(created_runs),
            "skipped_count": len(skipped),
            "skipped": [item.model_dump(mode="json") for item in skipped],
            "suite_id": payload.suite_id,
            "dispatch_worker": payload.dispatch_worker,
        },
    )
    if not created_runs:
        maybe_auto_publish_ci_gate_for_batch(
            session,
            batch,
            actor=actor,
        )

    return ExecutionRunBatchCreateResult(
        batch_id=batch_id,
        trace_id=trace_id,
        requested_spec_ids=requested_spec_ids,
        created_count=len(created_runs),
        skipped_count=len(skipped),
        runs=created_runs,
        skipped=skipped,
    )
