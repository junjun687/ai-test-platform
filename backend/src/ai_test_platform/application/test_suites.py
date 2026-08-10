"""Test suite application services."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    ExecutionRunBatchCreateRequest,
    ExecutionRunBatchCreateResult,
    TestSuiteCreate,
    TestSuiteDispatchRequest,
    TestSuitePreflightRead,
    TestSuitePreflightSpecRead,
    TestSuiteRead,
    TestSuiteUpdate,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import _apply_pagination, make_id
from ai_test_platform.application.executor_routing import select_executor
from ai_test_platform.application.serializers import serialize_test_suite
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.models.test_case import (
    DataBundle,
    EnvProfile,
    ExecutableSpec,
    TestSuite,
)


CreateExecutionRunsFromExecutableSpecsFn = Callable[
    [Session, ExecutionRunBatchCreateRequest, ActorContext],
    ExecutionRunBatchCreateResult,
]


def load_test_suite_record(session: Session, suite_id: str) -> TestSuite:
    """从数据库加载测试套件，并把缺失情况转换成调用方可处理的结果。"""
    suite = session.scalar(select(TestSuite).where(TestSuite.suite_id == suite_id))
    if suite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"test suite {suite_id!r} not found")
    return suite


def _normal_suite_spec_ids(spec_ids: list[str]) -> list[str]:
    """规范化套件中的执行规格 ID 列表并去重。"""
    return list(dict.fromkeys(str(spec_id).strip() for spec_id in spec_ids if str(spec_id).strip()))


def _validate_suite_spec_ids(session: Session, spec_ids: list[str]) -> None:
    """在写库、执行或发布前检查套件规格 ID 约束，失败时用明确错误阻断后续流程。"""
    if not spec_ids:
        return
    existing = set(session.scalars(select(ExecutableSpec.spec_id).where(ExecutableSpec.spec_id.in_(spec_ids))).all())
    missing = [spec_id for spec_id in spec_ids if spec_id not in existing]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "suite contains unknown executable specs", "missing_spec_ids": missing},
        )


def list_test_suites(
    session: Session,
    *,
    status_value: str | None = None,
    owner: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[TestSuiteRead]:
    """按筛选条件和分页参数查询测试套件列表，返回给 API 层或前端列表页使用。"""
    query = select(TestSuite)
    if status_value is not None:
        query = query.where(TestSuite.status == status_value)
    if owner is not None:
        query = query.where(TestSuite.owner == owner)
    query = _apply_pagination(query.order_by(TestSuite.created_at.desc(), TestSuite.suite_id.desc()), offset=offset, limit=limit)
    return [serialize_test_suite(suite) for suite in session.scalars(query)]


def create_test_suite(
    session: Session,
    payload: TestSuiteCreate,
    actor: ActorContext,
) -> TestSuiteRead:
    """校验输入和依赖关系后创建测试套件记录，并准备审计、后台命令或返回值。"""
    suite_id = (payload.suite_id or make_id("SUITE")).strip()
    if not suite_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="suite_id cannot be empty")
    exists = session.scalar(select(TestSuite.id).where(TestSuite.suite_id == suite_id))
    if exists is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"test suite {suite_id!r} already exists")
    spec_ids = _normal_suite_spec_ids(payload.spec_ids)
    _validate_suite_spec_ids(session, spec_ids)
    suite = TestSuite(
        suite_id=suite_id,
        name=payload.name,
        description=payload.description,
        status=payload.status,
        owner=payload.owner,
        spec_ids_json=spec_ids,
        default_env_id=payload.default_env_id,
        default_data_bundle_ids_json=list(payload.default_data_bundle_ids),
        tags_json=list(payload.tags),
        payload_json=payload.payload,
    )
    session.add(suite)
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="test_suite_created",
        resource_type="test_suite",
        resource_id=suite.suite_id,
        outcome=AuditOutcome.SUCCESS,
        details=serialize_test_suite(suite).model_dump(mode="json"),
    )
    return serialize_test_suite(suite)


def get_test_suite(session: Session, suite_id: str) -> TestSuiteRead:
    """按标识读取测试套件记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_test_suite(load_test_suite_record(session, suite_id))


def update_test_suite(
    session: Session,
    suite_id: str,
    payload: TestSuiteUpdate,
    actor: ActorContext,
) -> TestSuiteRead:
    """把请求中的变更应用到测试套件记录，保留未传字段并返回最新状态。"""
    suite = load_test_suite_record(session, suite_id)
    if payload.name is not None:
        suite.name = payload.name
    if payload.description is not None:
        suite.description = payload.description
    if payload.status is not None:
        suite.status = payload.status
    if payload.owner is not None:
        suite.owner = payload.owner
    if payload.spec_ids is not None:
        spec_ids = _normal_suite_spec_ids(payload.spec_ids)
        _validate_suite_spec_ids(session, spec_ids)
        suite.spec_ids_json = spec_ids
    if payload.default_env_id is not None:
        suite.default_env_id = payload.default_env_id
    if payload.default_data_bundle_ids is not None:
        suite.default_data_bundle_ids_json = list(payload.default_data_bundle_ids)
    if payload.tags is not None:
        suite.tags_json = list(payload.tags)
    if payload.payload is not None:
        suite.payload_json = payload.payload
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="test_suite_updated",
        resource_type="test_suite",
        resource_id=suite.suite_id,
        outcome=AuditOutcome.SUCCESS,
        details=payload.model_dump(mode="json", exclude_unset=True),
    )
    return serialize_test_suite(suite)


def delete_test_suite(
    session: Session,
    suite_id: str,
    actor: ActorContext,
) -> TestSuiteRead:
    """将测试套件标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    suite = load_test_suite_record(session, suite_id)
    read = serialize_test_suite(suite)
    session.delete(suite)
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="test_suite_deleted",
        resource_type="test_suite",
        resource_id=suite_id,
        outcome=AuditOutcome.SUCCESS,
        details=read.model_dump(mode="json"),
    )
    return read


def preflight_test_suite(
    session: Session,
    suite_id: str,
    payload: TestSuiteDispatchRequest,
) -> TestSuitePreflightRead:
    """在调度前检查测试套件中的规格、环境、数据和执行器是否可用。"""
    suite = load_test_suite_record(session, suite_id)
    allowed_statuses = list(payload.allowed_statuses or [])
    allowed_status_set = set(allowed_statuses)
    spec_ids = list(suite.spec_ids_json or [])
    suite_blockers: list[str] = []
    suite_warnings: list[str] = []
    spec_results: list[TestSuitePreflightSpecRead] = []

    if suite.status != "active":
        suite_blockers.append(f"suite_status_{suite.status}_not_active")
    if not spec_ids:
        suite_blockers.append("suite_has_no_executable_specs")

    effective_suite_data_bundle_ids = (
        list(payload.data_bundle_ids)
        if payload.data_bundle_ids is not None
        else list(suite.default_data_bundle_ids_json or [])
    )

    for raw_spec_id in spec_ids:
        spec_id = str(raw_spec_id).strip()
        blockers: list[str] = []
        warnings: list[str] = []
        if not spec_id:
            blockers.append("empty_spec_id")
            spec_results.append(
                TestSuitePreflightSpecRead(
                    spec_id=spec_id,
                    exists=False,
                    runnable=False,
                    blockers=blockers,
                )
            )
            continue

        spec = session.scalar(select(ExecutableSpec).where(ExecutableSpec.spec_id == spec_id))
        if spec is None:
            blockers.append("executable_spec_not_found")
            spec_results.append(
                TestSuitePreflightSpecRead(
                    spec_id=spec_id,
                    exists=False,
                    runnable=False,
                    blockers=blockers,
                )
            )
            continue

        effective_env_id = payload.env_id or suite.default_env_id or spec.env_id
        effective_data_bundle_ids = list(effective_suite_data_bundle_ids)
        requested_executor = payload.executor.value if payload.executor else spec.executor

        if allowed_status_set and spec.status not in allowed_status_set:
            blockers.append(f"status_{spec.status}_not_allowed")
        if not effective_env_id:
            blockers.append("env_id_required")
        elif session.scalar(select(EnvProfile.id).where(EnvProfile.env_id == effective_env_id, EnvProfile.deleted_at.is_(None))) is None:
            blockers.append(f"env_profile_{effective_env_id}_not_found")

        missing_data_bundle_ids = [
            data_bundle_id
            for data_bundle_id in effective_data_bundle_ids
            if session.scalar(
                select(DataBundle.id).where(
                    DataBundle.data_bundle_id == data_bundle_id,
                    DataBundle.deleted_at.is_(None),
                )
            ) is None
        ]
        blockers.extend(f"data_bundle_{data_bundle_id}_not_found" for data_bundle_id in missing_data_bundle_ids)

        selected_executor, route_decision, route_reasons, _requires_approval = select_executor(
            session,
            spec.channel,
            requested_executor,
        )
        if route_decision != "routed":
            blockers.append(f"executor_route_{route_decision}")
            warnings.extend(route_reasons)
        elif selected_executor != requested_executor:
            warnings.append(f"executor_routed_to_{selected_executor}")

        compiled_artifact = dict(spec.compiled_artifact_json or {})
        if spec.status in {"compiled", "runnable"} and spec.format == "bdd":
            if not compiled_artifact.get("feature_hash"):
                warnings.append("compiled_artifact_missing_feature_hash")
            if not compiled_artifact.get("feature_text"):
                warnings.append("compiled_artifact_missing_feature_text")

        spec_results.append(
            TestSuitePreflightSpecRead(
                spec_id=spec.spec_id,
                exists=True,
                runnable=not blockers,
                status=spec.status,
                channel=spec.channel,
                executor=spec.executor,
                format=spec.format,
                effective_env_id=effective_env_id,
                effective_data_bundle_ids=effective_data_bundle_ids,
                blockers=blockers,
                warnings=warnings,
            )
        )

    runnable_count = sum(1 for item in spec_results if item.runnable)
    blocked_count = len(spec_results) - runnable_count
    warning_count = sum(len(item.warnings) for item in spec_results) + len(suite_warnings)
    summary_blockers = list(suite_blockers)
    for item in spec_results:
        summary_blockers.extend(f"{item.spec_id}:{blocker}" for blocker in item.blockers)
    summary_warnings = list(suite_warnings)
    for item in spec_results:
        summary_warnings.extend(f"{item.spec_id}:{warning}" for warning in item.warnings)

    return TestSuitePreflightRead(
        suite_id=suite.suite_id,
        status=suite.status,
        allowed_statuses=allowed_statuses,
        requested_spec_count=len(spec_ids),
        runnable_count=runnable_count,
        blocked_count=blocked_count,
        warning_count=warning_count,
        can_dispatch=not suite_blockers and runnable_count > 0,
        blockers=summary_blockers,
        warnings=summary_warnings,
        specs=spec_results,
    )


def dispatch_test_suite(
    session: Session,
    suite_id: str,
    payload: TestSuiteDispatchRequest,
    actor: ActorContext,
    *,
    create_execution_runs_from_executable_specs: CreateExecutionRunsFromExecutableSpecsFn,
) -> ExecutionRunBatchCreateResult:
    """为测试套件创建调度请求或后台命令，并返回可轮询的执行入口。"""
    suite = load_test_suite_record(session, suite_id)
    if suite.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"test suite {suite_id!r} is {suite.status}")
    spec_ids = list(suite.spec_ids_json or [])
    if not spec_ids:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"test suite {suite_id!r} has no executable specs")
    batch_payload = ExecutionRunBatchCreateRequest(
        spec_ids=spec_ids,
        suite_id=suite.suite_id,
        trace_id=payload.trace_id,
        executor=payload.executor,
        env_id=payload.env_id or suite.default_env_id,
        data_bundle_ids=payload.data_bundle_ids if payload.data_bundle_ids is not None else list(suite.default_data_bundle_ids_json or []),
        commit_sha=payload.commit_sha,
        allowed_statuses=payload.allowed_statuses,
        dispatch_worker=payload.dispatch_worker,
        worker_id=payload.worker_id,
        max_jobs=payload.max_jobs,
    )
    result = create_execution_runs_from_executable_specs(session, batch_payload, actor)
    record_audit_event(
        session,
        trace_id=result.trace_id,
        actor=actor.actor,
        action="test_suite_dispatched",
        resource_type="test_suite",
        resource_id=suite.suite_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "batch_id": result.batch_id,
            "created_count": result.created_count,
            "skipped_count": result.skipped_count,
            "dispatch_worker": payload.dispatch_worker,
        },
    )
    return result
