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
from ai_test_platform.application.test_case_execution import (
    _BatchRunCreateSkipped,
    _http_detail_to_text,
    _load_test_case,
    compile_test_case,
    create_execution_run,
    create_execution_runs_from_executable_specs,
    create_test_case,
    get_test_case,
    list_test_cases,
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
    """从数据库会话中读取绑定的 Settings，缺失时返回 None。"""
    settings = session.info.get("settings")
    return settings if isinstance(settings, Settings) else None


def serialize_code_repair_change(change: CodeRepairChange, session: Session | None = None) -> CodeRepairChangeRead:
    """把代码修复变更转换为 API 响应，展开 PR、回归、合并和远端门禁状态。"""
    return serialize_code_repair_change_core(
        change,
        session=session,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def serialize_execution_batch_detail(
    session: Session,
    batch: ExecutionBatch,
) -> ExecutionBatchDetailRead:
    return serialize_execution_batch_detail_core(
        session,
        batch,
        serialize_execution_run=serialize_execution_run,
        serialize_execution_artifact=serialize_execution_artifact,
        serialize_worker_command=serialize_worker_command,
    )


def _sync_requirement_source_file_hooks() -> None:
    """同步 services 模块中的上传解析钩子，兼容现有测试中的 monkeypatch。"""

    _requirement_sources_services._docx_embedded_assets = _docx_embedded_assets
    _requirement_sources_services._extract_uploaded_text = _extract_uploaded_text
    _requirement_sources_services._ocr_image_file = _ocr_image_file
    _requirement_sources_services._requirement_source_root = _requirement_source_root
    _requirement_sources_services._unique_upload_path = _unique_upload_path
    _requirement_sources_services._uploaded_file_kind = _uploaded_file_kind
    _requirement_sources_services._uploaded_metric_definitions = _uploaded_metric_definitions
    _requirement_sources_services._uploaded_source_reference = _uploaded_source_reference
    _requirement_sources_services._write_functional_cases_template_xlsx = _write_functional_cases_template_xlsx
    _requirement_sources_services._write_generation_cases_xlsx = _write_generation_cases_xlsx
    _requirement_sources_services._write_generation_test_points_xmind = _write_generation_test_points_xmind


def functional_case_generation_export_path(
    session: Session,
    settings: Settings,
    *,
    source_id: str,
    generation_id: str,
    export_format: str,
) -> Path:
    """为已完成的功能用例生成记录创建 xlsx/xmind 导出文件，并同步到产物根目录。"""

    _sync_requirement_source_file_hooks()
    return _requirement_sources_services.functional_case_generation_export_path(
        session,
        settings,
        source_id=source_id,
        generation_id=generation_id,
        export_format=export_format,
    )


def functional_cases_export_path(
    session: Session,
    settings: Settings,
    *,
    source_id: str,
) -> Path:
    """把指定需求源下已落库的功能用例导出为导入模板 Excel。"""

    _sync_requirement_source_file_hooks()
    return _requirement_sources_services.functional_cases_export_path(session, settings, source_id=source_id)


def create_requirement_source_from_upload(
    session: Session,
    payload: RequirementSourceUploadCreate,
    actor: ActorContext,
    settings: Settings,
) -> RequirementSourceRead:
    """校验输入和依赖关系后创建需求源上传记录，并准备审计、后台命令或返回值。"""

    _sync_requirement_source_file_hooks()
    return _requirement_sources_services.create_requirement_source_from_upload(session, payload, actor, settings)


def create_functional_case_generation_command(
    session: Session,
    source_id: str,
    payload: FunctionalCaseGenerationRequest,
    actor: ActorContext,
) -> WorkerCommandRead:
    """校验需求源和生成参数后创建功能用例生成后台命令，并记录操作者审计信息。"""
    source = session.scalar(select(RequirementSource).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")

    command = create_worker_command(
        session,
        WorkerCommandCreate(
            command_type="generate_functional_cases",
            worker_id=payload.worker_id,
            trace_id=payload.trace_id,
            payload={
                "source_id": source_id,
                "max_cases": payload.max_cases,
                "language": payload.language,
                "llm_model": payload.llm_model,
                "regenerate_existing": payload.regenerate_existing,
            },
        ),
        actor,
    )
    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="functional_case_generation_requested",
        resource_type="requirement_source",
        resource_id=source_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "command_id": command.command_id,
            "max_cases": payload.max_cases,
            "language": payload.language,
            "regenerate_existing": payload.regenerate_existing,
        },
    )
    return command


def generate_functional_cases_for_source(
    session: Session,
    source_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """执行功能用例生成命令，调用 LLM/兜底生成器并把需求、测试点、用例和覆盖矩阵落库。"""

    source = session.scalar(select(RequirementSource).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source is None:
        raise RuntimeError(f"requirement source {source_id!r} not found")
    bind_session_tenant(session, source.tenant_id)

    max_cases = _positive_int(payload.get("max_cases"), default=settings.testcase_generation_max_cases, maximum=200)
    language = str(payload.get("language") or "zh-CN")
    if language not in {"zh-CN", "en"}:
        language = "zh-CN"
    llm_model = str(payload["llm_model"]) if payload.get("llm_model") else None
    regenerate_existing = bool(payload.get("regenerate_existing"))

    source_payload = serialize_requirement_source(source).model_dump(mode="json")
    generated = generate_functional_case_skill_output(
        settings,
        source_payload,
        max_cases=max_cases,
        language=language,
        llm_model=llm_model,
    )
    if not generated.test_cases:
        raise RuntimeError(f"functional case generation for source {source_id!r} produced no test_cases")

    warnings: list[str] = []
    if generated.generation_mode == "deterministic_stub":
        warnings.append("未配置 TESTCASE_LLM_API_KEY，已回退到本地 deterministic_stub")

    generation_id = make_id("FCG")
    generation_run = FunctionalCaseGenerationRun(
        generation_id=generation_id,
        source_id=source_id,
        status="completed",
        generation_mode=generated.generation_mode,
        llm_model=generated.llm_model,
        requested_by=actor.actor,
        case_count=0,
        request_json={
            "source_id": source_id,
            "max_cases": max_cases,
            "language": language,
            "llm_model": llm_model,
            "regenerate_existing": regenerate_existing,
        },
        raw_output_json=generated.raw_output,
        coverage_matrix_json=generated.coverage_matrix,
        open_questions_json=generated.open_questions,
        result_json={},
    )
    session.add(generation_run)
    session.flush()

    created_ids: list[str] = []
    skipped_ids: list[str] = []
    for generated_case in generated.test_cases:
        functional_case_id = _functional_case_id_for_generated_case(generated_case)
        existing_version = _latest_functional_case_version(session, functional_case_id)
        if existing_version is not None and not regenerate_existing:
            skipped_ids.append(functional_case_id)
            continue
        version = 1 if existing_version is None else existing_version + 1
        functional_case = _build_functional_case_from_generated(
            generated_case,
            source_id=source_id,
            functional_case_id=functional_case_id,
            version=version,
            generation_id=generation_id,
        )
        session.add(functional_case)
        session.flush()
        created_ids.append(functional_case.functional_case_id)
        record_audit_event(
            session,
            trace_id=make_id("TRACE"),
            actor=actor.actor,
            action="functional_test_case_generated",
            resource_type="functional_test_case",
            resource_id=functional_case.functional_case_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "generation_id": generation_id,
                "source_id": source_id,
                "version": functional_case.version,
                "requirement_id": functional_case.requirement_id,
                "test_point_id": functional_case.test_point_id,
            },
        )

    result = {
        "processed_sources": 1,
        "source_id": source_id,
        "generation_id": generation_id,
        "generation_mode": generated.generation_mode,
        "llm_model": generated.llm_model,
        "warnings": warnings,
        "warning_count": len(warnings),
        "created_functional_case_ids": created_ids,
        "skipped_functional_case_ids": skipped_ids,
        "created_count": len(created_ids),
        "skipped_count": len(skipped_ids),
        "coverage_matrix_count": len(generated.coverage_matrix),
        "open_questions_count": len(generated.open_questions),
    }
    generation_run.case_count = len(created_ids)
    generation_run.result_json = result
    source.metadata_json = {
        **(source.metadata_json or {}),
        "latest_functional_case_generation": {
            "generation_id": generation_id,
            "generation_mode": generated.generation_mode,
            "created_count": len(created_ids),
            "skipped_count": len(skipped_ids),
            "coverage_matrix_count": len(generated.coverage_matrix),
            "open_questions_count": len(generated.open_questions),
            "warnings": warnings,
            "warning_count": len(warnings),
        },
    }

    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="functional_cases_generated",
        resource_type="requirement_source",
        resource_id=source_id,
        outcome=AuditOutcome.SUCCESS,
        details=result,
    )
    return result


def list_functional_test_cases(
    session: Session,
    *,
    source_id: str | None = None,
    requirement_id: str | None = None,
    review_status: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[FunctionalTestCaseRead]:
    """按筛选条件和分页参数查询功能测试用例列表，返回给 API 层或前端列表页使用。"""
    return list_functional_test_cases_core(
        session,
        source_id=source_id,
        requirement_id=requirement_id,
        review_status=review_status,
        offset=offset,
        limit=limit,
    )


def create_functional_test_case(
    session: Session,
    payload: FunctionalTestCaseCreate,
    actor: ActorContext,
) -> FunctionalTestCaseRead:
    """校验输入和依赖关系后创建功能测试用例记录，并准备审计、后台命令或返回值。"""
    return create_functional_test_case_core(session, payload, actor)


def get_functional_test_case(session: Session, functional_case_id: str, version: int | None = None) -> FunctionalTestCaseRead:
    """按标识读取功能测试用例记录；缺失时保持调用方约定的错误或空值语义。"""
    return get_functional_test_case_core(session, functional_case_id, version)


def review_functional_test_case(
    session: Session,
    functional_case_id: str,
    payload: FunctionalCaseReviewRequest,
    actor: ActorContext,
) -> FunctionalTestCaseRead:
    """更新功能用例复核状态、评论和复核人信息，并写入审计事件。"""
    return review_functional_test_case_core(session, functional_case_id, payload, actor)


def _load_functional_test_case_for_review(
    session: Session,
    functional_case_id: str,
    version: int | None,
) -> FunctionalTestCase:
    """从数据库、配置或文件中加载功能测试用例复核，并把缺失情况转换成调用方可处理的结果。"""
    return load_functional_test_case_for_review_core(session, functional_case_id, version)


def list_executable_specs(
    session: Session,
    *,
    functional_case_id: str | None = None,
    channel: str | None = None,
    executor: str | None = None,
    status_value: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[ExecutableSpecRead]:
    """按筛选条件和分页参数查询可执行规格列表，返回给 API 层或前端列表页使用。"""
    return list_executable_specs_core(
        session,
        functional_case_id=functional_case_id,
        channel=channel,
        executor=executor,
        status_value=status_value,
        offset=offset,
        limit=limit,
    )


def create_executable_spec(
    session: Session,
    payload: ExecutableSpecCreate,
    actor: ActorContext,
) -> ExecutableSpecRead:
    """校验输入和依赖关系后创建可执行规格记录，并准备审计、后台命令或返回值。"""
    return create_executable_spec_core(session, payload, actor)


def derive_executable_specs_from_functional_cases(
    session: Session,
    payload: ExecutableSpecDeriveRequest,
    actor: ActorContext,
) -> ExecutableSpecDeriveResult:
    """根据上游功能用例或规格派生可执行规格功能用例，保持血缘关系和执行参数可追踪。"""
    return derive_executable_specs_from_functional_cases_core(session, payload, actor)


def get_executable_spec(session: Session, spec_id: str) -> ExecutableSpecRead:
    """按标识读取可执行规格记录；缺失时保持调用方约定的错误或空值语义。"""
    return get_executable_spec_core(session, spec_id)


def delete_executable_spec(session: Session, spec_id: str, actor: ActorContext) -> ExecutableSpecRead:
    """将可执行规格标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    return delete_executable_spec_core(session, spec_id, actor)


def _load_test_suite_record(session: Session, suite_id: str) -> TestSuite:
    """从数据库、配置或文件中加载测试套件，并把缺失情况转换成调用方可处理的结果。"""
    return load_test_suite_record_core(session, suite_id)


def list_test_suites(
    session: Session,
    *,
    status_value: str | None = None,
    owner: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[TestSuiteRead]:
    """按筛选条件和分页参数查询测试套件列表，返回给 API 层或前端列表页使用。"""
    return list_test_suites_core(session, status_value=status_value, owner=owner, offset=offset, limit=limit)


def create_test_suite(
    session: Session,
    payload: TestSuiteCreate,
    actor: ActorContext,
) -> TestSuiteRead:
    """校验输入和依赖关系后创建测试套件记录，并准备审计、后台命令或返回值。"""
    return create_test_suite_core(session, payload, actor)


def get_test_suite(session: Session, suite_id: str) -> TestSuiteRead:
    """按标识读取测试套件记录；缺失时保持调用方约定的错误或空值语义。"""
    return get_test_suite_core(session, suite_id)


def update_test_suite(
    session: Session,
    suite_id: str,
    payload: TestSuiteUpdate,
    actor: ActorContext,
) -> TestSuiteRead:
    """把请求中的变更应用到测试套件记录，保留未传字段并返回最新状态。"""
    return update_test_suite_core(session, suite_id, payload, actor)


def delete_test_suite(
    session: Session,
    suite_id: str,
    actor: ActorContext,
) -> TestSuiteRead:
    """将测试套件标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    return delete_test_suite_core(session, suite_id, actor)


def preflight_test_suite(
    session: Session,
    suite_id: str,
    payload: TestSuiteDispatchRequest,
) -> TestSuitePreflightRead:
    """在调度前检查测试套件中的规格、环境、数据和执行器是否可用。"""
    return preflight_test_suite_core(session, suite_id, payload)


def dispatch_test_suite(
    session: Session,
    suite_id: str,
    payload: TestSuiteDispatchRequest,
    actor: ActorContext,
) -> ExecutionRunBatchCreateResult:
    """为测试套件创建调度请求或后台命令，并返回可轮询的执行入口。"""
    return dispatch_test_suite_core(
        session,
        suite_id,
        payload,
        actor,
        create_execution_runs_from_executable_specs=create_execution_runs_from_executable_specs,
    )
    return result


def _load_executable_spec_record(session: Session, spec_id: str) -> ExecutableSpec:
    """从数据库、配置或文件中加载可执行规格，并把缺失情况转换成调用方可处理的结果。"""
    return load_executable_spec_record_core(session, spec_id)


def _load_functional_test_case_record(session: Session, functional_case_id: str, version: int) -> FunctionalTestCase:
    """从数据库、配置或文件中加载功能测试用例，并把缺失情况转换成调用方可处理的结果。"""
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
    """判断 Pydantic payload 字段是否由调用方显式传入。"""
    return field_name in getattr(payload, "model_fields_set", set())


def compile_executable_spec(
    session: Session,
    spec_id: str,
    payload: ExecutableSpecBddCompileRequest,
    actor: ActorContext,
) -> BddCompileResult:
    """把可执行规格编译为执行器可消费的 BDD、脚本或结构化规格。"""

    spec = _load_executable_spec_record(session, spec_id)
    functional_case = _load_functional_test_case_record(session, spec.functional_case_id, spec.functional_case_version)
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
    env_profile = _load_env_profile(session, env_id)
    data_bundles = [_load_data_bundle(session, data_bundle_id) for data_bundle_id in data_bundle_ids]

    blockers = build_executable_spec_blockers(functional_case, payload.strict_assertions)
    warnings = build_executable_spec_warnings(functional_case, spec, env_profile, data_bundles)
    feature_text, feature_hash = render_executable_spec_feature(
        functional_case,
        spec,
        env_profile,
        data_bundles,
        language=payload.language,
        include_traceability_tags=payload.include_traceability_tags,
    )
    status_value = "blocked" if blockers else "compiled"
    request_id = payload.request_id or make_id("BDD")
    feature_file_name = str((spec.compiled_artifact_json or {}).get("feature_file_name") or f"{spec.spec_id.lower()}.feature")
    compiled_artifact = {
        **(spec.compiled_artifact_json or {}),
        "request_id": request_id,
        "feature_file_name": feature_file_name,
        "feature_text": feature_text,
        "feature_hash": feature_hash,
        "compiler_version": "functional-v1",
        "status": status_value,
        "warnings": warnings,
        "blockers": blockers,
        "env_id": env_id,
        "data_bundle_ids": data_bundle_ids,
        "compiled_at": utcnow().isoformat(),
    }
    spec.compiled_artifact_json = compiled_artifact
    spec.env_id = env_id
    spec.data_bundle_ids_json = data_bundle_ids
    spec.status = "blocked" if blockers else "compiled"

    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="executable_spec_bdd_compiled",
        resource_type="executable_spec",
        resource_id=spec.spec_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "request_id": request_id,
            "functional_case_id": functional_case.functional_case_id,
            "status": status_value,
            "feature_hash": feature_hash,
        },
    )

    return BddCompileResult(
        request_id=request_id,
        case_id=functional_case.functional_case_id,
        version=functional_case.version,
        executable_spec_id=spec.spec_id,
        functional_case_id=functional_case.functional_case_id,
        status=status_value,
        feature_file_name=feature_file_name,
        feature_text=feature_text,
        feature_hash=feature_hash,
        warnings=warnings,
        blockers=blockers,
    )


def compile_executable_specs_bdd_batch(
    session: Session,
    payload: ExecutableSpecBddBatchCompileRequest,
    actor: ActorContext,
) -> ExecutableSpecBddBatchCompileResult:
    """把可执行规格 BDD 批次编译为执行器可消费的 BDD、脚本或结构化规格。"""
    results: list[BddCompileResult] = []
    skipped: list[ExecutableSpecBddBatchCompileSkip] = []
    for spec_id in dict.fromkeys(payload.spec_ids):
        spec = session.scalar(select(ExecutableSpec).where(ExecutableSpec.spec_id == spec_id))
        if spec is None:
            skipped.append(ExecutableSpecBddBatchCompileSkip(spec_id=spec_id, reason="executable_spec_not_found"))
            continue
        if spec.format != "bdd":
            skipped.append(ExecutableSpecBddBatchCompileSkip(spec_id=spec_id, reason=f"format_{spec.format}_not_bdd"))
            continue
        try:
            compile_payload_data: dict[str, Any] = {
                "env_id": payload.env_id,
                "language": payload.language,
                "include_traceability_tags": payload.include_traceability_tags,
                "strict_assertions": payload.strict_assertions,
            }
            if _field_was_set(payload, "data_bundle_ids"):
                compile_payload_data["data_bundle_ids"] = payload.data_bundle_ids
            results.append(
                compile_executable_spec(
                    session,
                    spec_id,
                    ExecutableSpecBddCompileRequest(**compile_payload_data),
                    actor,
                )
            )
        except HTTPException as exc:
            skipped.append(ExecutableSpecBddBatchCompileSkip(spec_id=spec_id, reason=str(exc.detail)))

    result = ExecutableSpecBddBatchCompileResult(
        requested_spec_ids=payload.spec_ids,
        compiled_count=len(results),
        skipped_count=len(skipped),
        results=results,
        skipped=skipped,
    )
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="executable_specs_bdd_batch_compiled",
        resource_type="executable_spec_batch",
        resource_id=make_id("BDD-BATCH"),
        outcome=AuditOutcome.SUCCESS,
        details=result.model_dump(mode="json"),
    )
    return result


def _load_execution_batch_record(session: Session, batch_id: str) -> ExecutionBatch:
    return load_execution_batch_record(session, batch_id)


def _load_execution_batch_for_run(session: Session, run_id: str) -> ExecutionBatch | None:
    return load_execution_batch_for_run(session, run_id)


def attach_worker_command_to_execution_batch(
    session: Session,
    batch_id: str,
    command: WorkerCommandRead,
) -> ExecutionBatchRead:
    return attach_worker_command_to_execution_batch_core(
        session,
        batch_id,
        command,
        find_queued_job_for_run=_find_queued_job_for_run,
    )


def list_execution_batches(
    session: Session,
    *,
    status_value: str | None = None,
    suite_id: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[ExecutionBatchRead]:
    return list_execution_batches_core(
        session,
        status_value=status_value,
        suite_id=suite_id,
        offset=offset,
        limit=limit,
    )


def get_execution_batch_detail(session: Session, batch_id: str) -> ExecutionBatchDetailRead:
    return get_execution_batch_detail_core(
        session,
        batch_id,
        serialize_execution_run=serialize_execution_run,
        serialize_execution_artifact=serialize_execution_artifact,
        serialize_worker_command=serialize_worker_command,
    )


def cancel_execution_batch(
    session: Session,
    batch_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
) -> ExecutionBatchDetailRead:
    return cancel_execution_batch_core(
        session,
        batch_id,
        actor,
        settings=settings,
        find_queued_job_for_run=_find_queued_job_for_run,
        find_active_job_for_run=_find_active_job_for_run,
        request_execution_run_cancel=_request_execution_run_cancel,
        serialize_execution_run=serialize_execution_run,
        serialize_execution_artifact=serialize_execution_artifact,
        serialize_worker_command=serialize_worker_command,
    )


def retry_execution_batch(
    session: Session,
    batch_id: str,
    payload: ExecutionBatchRetryRequest,
    actor: ActorContext,
) -> ExecutionRunBatchCreateResult:
    return retry_execution_batch_core(
        session,
        batch_id,
        payload,
        actor,
        create_execution_runs_from_executable_specs=create_execution_runs_from_executable_specs,
    )


def build_execution_batch_report_file(
    session: Session,
    batch_id: str,
    settings: Settings,
    *,
    report_format: str = "html",
) -> Path:
    return build_execution_batch_report_file_core(
        session,
        batch_id,
        settings,
        report_format=report_format,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def request_repair_suggestion_apply(
    session: Session,
    run_id: str,
    payload: RepairSuggestionApplyRequest,
    actor: ActorContext,
) -> WorkerCommandRead:
    """为修复建议应用创建显式请求记录或后台命令，避免同步接口直接执行高风险动作。"""
    run, suggestion, approval, dry_run = _validate_repair_suggestion_apply_gate(session, run_id, payload.suggestion_id)
    command_payload = {
        **payload.payload,
        "suggestion_id": suggestion.suggestion_id,
        "selected_run_id": run.run_id,
        "approval_id": approval.approval_id,
        "dry_run_id": dry_run.dry_run_id,
    }
    command = create_worker_command(
        session,
        WorkerCommandCreate(
            command_type="apply_repair_suggestion",
            worker_id=payload.worker_id or f"repair-apply:{actor.actor}",
            target_run_id=run.run_id,
            max_jobs=payload.max_jobs,
            trace_id=payload.trace_id or run.trace_id,
            payload=command_payload,
        ),
        actor,
    )
    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="repair_suggestion_apply_requested",
        resource_type="repair_suggestion",
        resource_id=suggestion.suggestion_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "case_id": suggestion.case_id,
            "approval_id": approval.approval_id,
            "dry_run_id": dry_run.dry_run_id,
            "worker_command_id": command.command_id,
        },
    )
    return command


def list_repair_applications(
    session: Session,
    run_id: str,
    *,
    suggestion_id: str | None = None,
) -> list[RepairApplicationRead]:
    """按筛选条件和分页参数查询修复申请列表，返回给 API 层或前端列表页使用。"""
    _load_execution_run_record(session, run_id)
    query = select(RepairApplication).where(RepairApplication.run_id == run_id)
    if suggestion_id is not None:
        query = query.where(RepairApplication.suggestion_id == suggestion_id)
    query = query.order_by(RepairApplication.created_at.desc(), RepairApplication.application_id.desc())
    return [serialize_repair_application(application) for application in session.scalars(query)]


def create_repair_application_draft_executable_spec(
    session: Session,
    run_id: str,
    application_id: str,
    payload: RepairApplicationDraftSpecRequest,
    actor: ActorContext,
) -> RepairApplicationDraftSpecResult:
    """校验输入和依赖关系后创建修复申请 draft 可执行规格记录，并准备审计、后台命令或返回值。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    application = session.scalar(select(RepairApplication).where(RepairApplication.application_id == application_id))
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair application {application_id!r} not found",
        )
    if application.run_id != run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="repair application does not match execution run")
    if application.status in {"failed", "archived"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair application {application_id!r} is {application.status} and cannot create a draft spec",
        )
    existing_draft_spec_id = (application.result_json or {}).get("draft_spec_id")
    if existing_draft_spec_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair application {application_id!r} already created draft spec {existing_draft_spec_id!r}",
        )
    if not run.executable_spec_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="execution run has no executable_spec_id; cannot create executable spec repair draft",
        )

    source_spec = session.scalar(select(ExecutableSpec).where(ExecutableSpec.spec_id == run.executable_spec_id))
    if source_spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"source executable spec {run.executable_spec_id!r} not found",
        )

    suggestion = session.scalar(select(RepairSuggestion).where(RepairSuggestion.suggestion_id == application.suggestion_id))
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair suggestion {application.suggestion_id!r} not found",
        )
    applicability = _repair_application_applicability(suggestion.type)
    if applicability != "executable_spec_patch_preview":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair suggestion type {suggestion.type!r} is {applicability} and cannot create an executable spec draft",
        )

    spec_id = payload.spec_id or make_id("XSPEC-REPAIR")
    existing = session.scalar(select(ExecutableSpec.id).where(ExecutableSpec.spec_id == spec_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"executable spec {spec_id!r} already exists")

    now = utcnow()
    compiled_artifact = {
        **(source_spec.compiled_artifact_json or {}),
        "source_spec_id": source_spec.spec_id,
        "repair_application_id": application.application_id,
        "repair_suggestion_id": suggestion.suggestion_id,
        "repair_patch_preview": application.patch_preview_json,
        "requires_compile": True,
    }
    draft_spec = ExecutableSpec(
        spec_id=spec_id,
        functional_case_id=source_spec.functional_case_id,
        functional_case_version=source_spec.functional_case_version,
        channel=source_spec.channel,
        executor=source_spec.executor,
        format=source_spec.format,
        status=payload.status,
        env_id=source_spec.env_id,
        data_bundle_ids_json=list(source_spec.data_bundle_ids_json or []),
        compiled_artifact_json=compiled_artifact,
        payload_json={
            **(source_spec.payload_json or {}),
            "spec_id": spec_id,
            "source": "repair_application",
            "source_spec_id": source_spec.spec_id,
            "repair_application_id": application.application_id,
            "repair_suggestion_id": suggestion.suggestion_id,
            "created_from_run_id": run.run_id,
        },
    )
    session.add(draft_spec)
    session.flush()

    application.status = "draft_created"
    application.result_json = {
        **(application.result_json or {}),
        "draft_spec_id": draft_spec.spec_id,
        "source_spec_id": source_spec.spec_id,
        "draft_created_at": now.isoformat(),
        "draft_created_by": actor.actor,
    }
    application.payload_json = {
        **(application.payload_json or {}),
        "draft_spec_id": draft_spec.spec_id,
        "source_spec_id": source_spec.spec_id,
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_application_draft_spec_created",
        resource_type="repair_application",
        resource_id=application.application_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "suggestion_id": suggestion.suggestion_id,
            "source_spec_id": source_spec.spec_id,
            "draft_spec_id": draft_spec.spec_id,
            "patch_preview_count": len(application.patch_preview_json or []),
        },
    )
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="executable_spec_repair_draft_created",
        resource_type="executable_spec",
        resource_id=draft_spec.spec_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "source_spec_id": source_spec.spec_id,
            "repair_application_id": application.application_id,
            "repair_suggestion_id": suggestion.suggestion_id,
            "status": draft_spec.status,
        },
    )
    return RepairApplicationDraftSpecResult(
        application=serialize_repair_application(application),
        executable_spec=serialize_executable_spec(draft_spec),
    )


def validate_repair_application_draft(
    session: Session,
    run_id: str,
    application_id: str,
    payload: RepairApplicationValidateDraftRequest,
    actor: ActorContext,
) -> RepairApplicationValidateDraftResult:
    """在写库、执行或发布前检查修复申请 draft约束，失败时用明确错误阻断后续流程。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    application = session.scalar(select(RepairApplication).where(RepairApplication.application_id == application_id))
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair application {application_id!r} not found",
        )
    if application.run_id != run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="repair application does not match execution run")

    draft_spec_id = (application.result_json or {}).get("draft_spec_id")
    if not draft_spec_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair application {application_id!r} has no draft executable spec",
        )
    draft_spec = _load_executable_spec_record(session, str(draft_spec_id))
    if draft_spec.format != "bdd":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"draft executable spec {draft_spec.spec_id!r} format {draft_spec.format!r} cannot be BDD-validated",
        )

    compile_payload_data: dict[str, Any] = {
        "env_id": payload.env_id,
        "language": payload.language,
        "include_traceability_tags": payload.include_traceability_tags,
        "strict_assertions": payload.strict_assertions,
    }
    if _field_was_set(payload, "data_bundle_ids"):
        compile_payload_data["data_bundle_ids"] = payload.data_bundle_ids
    compile_result = compile_executable_spec(
        session,
        draft_spec.spec_id,
        ExecutableSpecBddCompileRequest(**compile_payload_data),
        actor,
    )

    execution_batch: ExecutionRunBatchCreateResult | None = None
    if payload.create_run and compile_result.status == "compiled":
        batch_payload_data: dict[str, Any] = {
            "spec_ids": [draft_spec.spec_id],
            "trace_id": run.trace_id,
            "env_id": payload.env_id,
            "allowed_statuses": ["compiled", "runnable"],
            "dispatch_worker": payload.dispatch_worker,
            "worker_id": payload.worker_id,
            "max_jobs": payload.max_jobs,
        }
        if _field_was_set(payload, "data_bundle_ids"):
            batch_payload_data["data_bundle_ids"] = payload.data_bundle_ids
        execution_batch = create_execution_runs_from_executable_specs(
            session,
            ExecutionRunBatchCreateRequest(**batch_payload_data),
            actor,
        )

    application.result_json = {
        **(application.result_json or {}),
        "draft_validation_status": compile_result.status,
        "draft_compile_request_id": compile_result.request_id,
        "draft_feature_hash": compile_result.feature_hash,
        "draft_validation_batch_id": execution_batch.batch_id if execution_batch is not None else None,
        "draft_validation_run_ids": [run.run_id for run in execution_batch.runs] if execution_batch is not None else [],
        "draft_validated_at": utcnow().isoformat(),
        "draft_validated_by": actor.actor,
    }
    if compile_result.status == "compiled":
        application.status = "validated"
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_application_draft_validated",
        resource_type="repair_application",
        resource_id=application.application_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "draft_spec_id": draft_spec.spec_id,
            "compile_status": compile_result.status,
            "feature_hash": compile_result.feature_hash,
            "execution_batch_id": execution_batch.batch_id if execution_batch is not None else None,
            "execution_run_ids": [item.run_id for item in execution_batch.runs] if execution_batch is not None else [],
            "dispatch_worker": payload.dispatch_worker,
        },
    )
    return RepairApplicationValidateDraftResult(
        application=serialize_repair_application(application),
        compile_result=compile_result,
        execution_batch=execution_batch,
    )


def _load_repair_application_record(session: Session, application_id: str) -> RepairApplication:
    """从数据库、配置或文件中加载修复申请，并把缺失情况转换成调用方可处理的结果。"""
    application = session.scalar(select(RepairApplication).where(RepairApplication.application_id == application_id))
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair application {application_id!r} not found",
        )
    return application


def _load_code_repair_change_record(session: Session, change_id: str) -> CodeRepairChange:
    """按变更 ID 读取代码修复变更；不存在或已删除时抛出 404。"""
    return _load_code_repair_change_record_core(session, change_id)


def list_code_repair_changes(
    session: Session,
    *,
    run_id: str | None = None,
    application_id: str | None = None,
    repo_id: str | None = None,
    status_value: str | None = None,
    limit: int = 100,
) -> list[CodeRepairChangeRead]:
    """按修复申请查询代码修复变更列表，供修复详情页展示 PR 闭环状态。"""
    return list_code_repair_changes_core(
        session,
        run_id=run_id,
        application_id=application_id,
        repo_id=repo_id,
        status_value=status_value,
        limit=limit,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def get_code_repair_change(session: Session, change_id: str) -> CodeRepairChangeRead:
    """读取单条代码修复变更，并展开 PR、回归、合并和远端门禁信息。"""
    return get_code_repair_change_core(
        session,
        change_id,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def create_code_repair_change_for_application(
    session: Session,
    run_id: str,
    application_id: str,
    payload: CodeRepairChangeRequest,
    actor: ActorContext,
) -> CodeRepairChangeCreateResult:
    """根据修复申请创建代码修复变更，生成补丁预览并绑定仓库配置。"""
    return create_code_repair_change_for_application_core(
        session,
        run_id,
        application_id,
        payload,
        actor,
        create_worker_command=create_worker_command,
    )


def apply_code_repair_change_for_run(
    session: Session,
    run_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """把代码修复补丁应用到受控工作树，并生成预览产物供人工复核。"""
    return apply_code_repair_change_for_run_core(session, run_id, settings, actor, payload=payload)


def request_code_repair_pull_request_open(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairOpenPullRequestCommandRequest,
    actor: ActorContext,
) -> WorkerCommandRead:
    """创建打开代码修复 PR 的后台命令，避免同步接口直接调用外部 provider。"""
    return request_code_repair_pull_request_open_core(
        session,
        run_id,
        change_id,
        payload,
        actor,
        create_worker_command=create_worker_command,
    )


def open_code_repair_pull_request(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairOpenPullRequestRequest,
    actor: ActorContext,
    settings: Settings,
) -> CodeRepairChangeRead:
    """调用代码托管 provider 打开 PR/MR，并记录编号、URL 和远端状态。"""
    return open_code_repair_pull_request_core(
        session,
        run_id,
        change_id,
        payload,
        actor,
        settings,
        get_pull_request_provider=get_pull_request_provider,
    )


def open_code_repair_pull_request_for_run(
    session: Session,
    run_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """按执行 run 找到代码修复变更并打开对应 PR/MR。"""
    return open_code_repair_pull_request_for_run_core(
        session,
        run_id,
        settings,
        actor,
        payload=payload,
        get_pull_request_provider=get_pull_request_provider,
    )


def request_code_repair_pre_merge_regression(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairRegressionRequest,
    actor: ActorContext,
) -> ExecutionRunBatchCreateResult:
    """创建代码修复合并前回归命令，确保 PR 合并前重新跑验证。"""
    return request_code_repair_pre_merge_regression_core(
        session,
        run_id,
        change_id,
        payload,
        actor,
        dispatch_test_suite=dispatch_test_suite,
        create_execution_runs_from_executable_specs=create_execution_runs_from_executable_specs,
    )


def request_code_repair_merge(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairMergeCommandRequest,
    actor: ActorContext,
) -> WorkerCommandRead:
    """创建代码修复合并后台命令，让 worker 在门禁满足后执行远端合并。"""
    return request_code_repair_merge_core(
        session,
        run_id,
        change_id,
        payload,
        actor,
        create_worker_command=create_worker_command,
    )


def merge_code_repair_change(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairMergeRequest,
    actor: ActorContext,
    settings: Settings,
) -> CodeRepairChangeRead:
    """在审批、回归和远端门禁通过后合并代码修复 PR/MR。"""
    return merge_code_repair_change_core(
        session,
        run_id,
        change_id,
        payload,
        actor,
        settings,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )


def merge_code_repair_change_for_run(
    session: Session,
    run_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """按执行 run 找到代码修复变更并执行受控合并。"""
    return merge_code_repair_change_for_run_core(
        session,
        run_id,
        settings,
        actor,
        payload=payload,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )


def request_code_repair_status_sync(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairStatusSyncRequest,
    actor: ActorContext,
) -> WorkerCommandRead:
    """创建代码修复状态同步命令，让 worker 拉取最新 PR/MR 状态。"""
    return request_code_repair_status_sync_core(
        session,
        run_id,
        change_id,
        payload,
        actor,
        create_worker_command=create_worker_command,
    )


def sync_code_repair_change_status_for_run(
    session: Session,
    run_id: str,
    settings: Settings | None,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """按执行 run 同步对应代码修复变更的远端 PR/MR 状态。"""
    return sync_code_repair_change_status_for_run_core(
        session,
        run_id,
        settings,
        actor,
        payload=payload,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )


def sync_code_repair_change_statuses(
    session: Session,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """批量同步待刷新的代码修复变更状态，并汇总成功和失败数量。"""
    return sync_code_repair_change_statuses_core(
        session,
        settings,
        actor,
        payload=payload,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )


def sync_code_repair_change_status(
    session: Session,
    run_id: str,
    change_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
) -> CodeRepairChangeRead:
    """从代码托管 provider 拉取单条 PR/MR 状态并更新平台记录。"""
    return sync_code_repair_change_status_core(
        session,
        run_id,
        change_id,
        actor,
        settings=settings,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )


def record_code_repair_webhook_event(
    session: Session,
    settings: Settings,
    provider: str,
    event_name: str | None,
    payload: dict[str, Any],
    headers: Any,
    actor: ActorContext,
) -> CodeRepairWebhookRead:
    """保存代码修复 Webhook 事件，并用事件提示更新匹配的变更状态。"""
    return record_code_repair_webhook_event_core(
        session,
        settings,
        provider,
        event_name,
        payload,
        headers,
        actor,
        sync_code_repair_change_status=sync_code_repair_change_status,
    )


def attach_worker_command_to_code_repair_regression(
    session: Session,
    change_id: str,
    command: WorkerCommandRead,
) -> CodeRepairChangeRead:
    """把回归执行命令 ID 写入代码修复变更，便于前端追踪合并前验证。"""
    return attach_worker_command_to_code_repair_regression_core(
        session,
        change_id,
        command,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def _code_repair_regression_passed(session: Session, change: CodeRepairChange) -> bool:
    """判断代码修复合并前回归是否已经成功通过。"""
    return _code_repair_regression_passed_core(
        session,
        change,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def _code_repair_regression_snapshot(session: Session, change: CodeRepairChange) -> dict[str, Any] | None:
    """汇总代码修复回归执行的状态、run ID 和失败原因。"""
    return _code_repair_regression_snapshot_core(
        session,
        change,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def get_route_decision(session: Session, route_id: str) -> ExecutorRouteDecisionRead:
    """按标识读取路由决策记录；缺失时保持调用方约定的错误或空值语义。"""
    route = session.scalar(select(ExecutorRouteDecision).where(ExecutorRouteDecision.route_id == route_id))
    if route is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"route decision {route_id!r} not found")
    return serialize_route_decision(route)


def dispatch_ci_cd_integration(
    session: Session,
    integration_id: str,
    payload: TestSuiteDispatchRequest,
    actor: ActorContext,
) -> ExecutionRunBatchCreateResult:
    return dispatch_ci_cd_integration_core(
        session,
        integration_id,
        payload,
        actor,
        dispatch_test_suite=dispatch_test_suite,
    )
