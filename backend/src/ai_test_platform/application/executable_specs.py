"""Executable spec application services."""

from __future__ import annotations

from hashlib import sha256
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    ExecutableSpecCreate,
    ExecutableSpecDeriveRequest,
    ExecutableSpecDeriveResult,
    ExecutableSpecDeriveSkip,
    ExecutableSpecRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import _apply_pagination, make_id
from ai_test_platform.application.functional_case_builders import _safe_business_id
from ai_test_platform.application.serializers import serialize_executable_spec
from ai_test_platform.domain.enums import AuditOutcome, ExecutionExecutor
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.test_case import ExecutableSpec, FunctionalTestCase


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
    query = select(ExecutableSpec).where(ExecutableSpec.deleted_at.is_(None))
    if functional_case_id is not None:
        query = query.where(ExecutableSpec.functional_case_id == functional_case_id)
    if channel is not None:
        query = query.where(ExecutableSpec.channel == channel)
    if executor is not None:
        query = query.where(ExecutableSpec.executor == executor)
    if status_value is not None:
        query = query.where(ExecutableSpec.status == status_value)
    query = _apply_pagination(query.order_by(ExecutableSpec.created_at.desc(), ExecutableSpec.spec_id.desc()), offset=offset, limit=limit)
    return [serialize_executable_spec(spec) for spec in session.scalars(query)]


def create_executable_spec(
    session: Session,
    payload: ExecutableSpecCreate,
    actor: ActorContext,
) -> ExecutableSpecRead:
    """校验输入和依赖关系后创建可执行规格记录，并准备审计、后台命令或返回值。"""
    spec_id = payload.spec_id or make_id("SPEC")
    existing = session.scalar(select(ExecutableSpec.id).where(ExecutableSpec.spec_id == spec_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"executable spec {spec_id!r} already exists")
    functional_case = session.scalar(
        select(FunctionalTestCase.id).where(
            FunctionalTestCase.functional_case_id == payload.functional_case_id,
            FunctionalTestCase.version == payload.functional_case_version,
        )
    )
    if functional_case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"functional test case {payload.functional_case_id!r} version {payload.functional_case_version} not found",
        )
    spec = ExecutableSpec(
        spec_id=spec_id,
        functional_case_id=payload.functional_case_id,
        functional_case_version=payload.functional_case_version,
        channel=payload.channel,
        executor=payload.executor.value,
        format=payload.format,
        status=payload.status,
        env_id=payload.env_id,
        data_bundle_ids_json=payload.data_bundle_ids,
        compiled_artifact_json=payload.compiled_artifact,
        payload_json={**payload.model_dump(mode="json"), "spec_id": spec_id},
    )
    session.add(spec)
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="executable_spec_created",
        resource_type="executable_spec",
        resource_id=spec.spec_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "functional_case_id": spec.functional_case_id,
            "functional_case_version": spec.functional_case_version,
            "channel": spec.channel,
            "executor": spec.executor,
        },
    )
    return serialize_executable_spec(spec)


def derive_executable_specs_from_functional_cases(
    session: Session,
    payload: ExecutableSpecDeriveRequest,
    actor: ActorContext,
) -> ExecutableSpecDeriveResult:
    """根据上游功能用例或规格派生可执行规格，保持血缘关系和执行参数可追踪。"""
    channels = list(dict.fromkeys(payload.channels))
    created_specs: list[ExecutableSpecRead] = []
    skipped: list[ExecutableSpecDeriveSkip] = []
    allowed_statuses = set(payload.allowed_review_statuses)

    for functional_case_id in dict.fromkeys(payload.functional_case_ids):
        functional_case = _find_functional_test_case_for_derivation(
            session,
            functional_case_id,
            payload.functional_case_version,
        )
        if functional_case is None:
            skipped.append(
                ExecutableSpecDeriveSkip(
                    functional_case_id=functional_case_id,
                    version=payload.functional_case_version,
                    reason="functional_case_not_found",
                )
            )
            continue
        if allowed_statuses and functional_case.review_status not in allowed_statuses:
            skipped.append(
                ExecutableSpecDeriveSkip(
                    functional_case_id=functional_case.functional_case_id,
                    version=functional_case.version,
                    reason=f"review_status_{functional_case.review_status}_not_allowed",
                )
            )
            continue

        for channel in channels:
            existing_spec = session.scalar(
                select(ExecutableSpec)
                .where(
                    ExecutableSpec.functional_case_id == functional_case.functional_case_id,
                    ExecutableSpec.functional_case_version == functional_case.version,
                    ExecutableSpec.channel == channel,
                    ExecutableSpec.deleted_at.is_(None),
                )
                .order_by(ExecutableSpec.created_at.desc(), ExecutableSpec.spec_id.desc())
                .limit(1)
            )
            if existing_spec is not None:
                skipped.append(
                    ExecutableSpecDeriveSkip(
                        functional_case_id=functional_case.functional_case_id,
                        version=functional_case.version,
                        channel=channel,
                        reason="executable_spec_already_exists",
                        existing_spec_id=existing_spec.spec_id,
                    )
                )
                continue

            executor, spec_format = _executor_and_format_for_channel(channel)
            spec_payload = ExecutableSpecCreate(
                spec_id=_derived_executable_spec_id(functional_case.functional_case_id, channel),
                functional_case_id=functional_case.functional_case_id,
                functional_case_version=functional_case.version,
                channel=channel,
                executor=executor,
                format=spec_format,
                status="generated",
                env_id=payload.env_id,
                data_bundle_ids=payload.data_bundle_ids,
                compiled_artifact=_derived_compiled_artifact(functional_case, channel, spec_format),
            )
            created_specs.append(create_executable_spec(session, spec_payload, actor))

    result = ExecutableSpecDeriveResult(
        requested_functional_case_ids=payload.functional_case_ids,
        channels=channels,
        created_count=len(created_specs),
        skipped_count=len(skipped),
        created_specs=created_specs,
        skipped=skipped,
    )
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="executable_specs_derived",
        resource_type="executable_spec_derivation",
        resource_id=make_id("DERIVE"),
        outcome=AuditOutcome.SUCCESS,
        details=result.model_dump(mode="json"),
    )
    return result


def _find_functional_test_case_for_derivation(
    session: Session,
    functional_case_id: str,
    version: int | None,
) -> FunctionalTestCase | None:
    """查找可派生执行规格的功能用例，并过滤未通过复核的记录。"""
    query = select(FunctionalTestCase).where(FunctionalTestCase.functional_case_id == functional_case_id)
    if version is not None:
        query = query.where(FunctionalTestCase.version == version)
    else:
        query = query.order_by(FunctionalTestCase.version.desc())
    return session.scalar(query)


def _executor_and_format_for_channel(channel: str) -> tuple[ExecutionExecutor, str]:
    """根据自动化层级选择执行器和编译格式。"""
    mapping: dict[str, tuple[ExecutionExecutor, str]] = {
        "ui": (ExecutionExecutor.PLAYWRIGHT_AGENT, "playwright_agent_flow"),
        "mobile_web": (ExecutionExecutor.PLAYWRIGHT_AGENT, "playwright_agent_flow"),
        "mobile_native": (ExecutionExecutor.APPIUM, "appium_flow"),
        "api": (ExecutionExecutor.API_DIRECT, "openapi_flow"),
        "integration": (ExecutionExecutor.API_DIRECT, "openapi_flow"),
        "unit": (ExecutionExecutor.UNIT_RUNNER, "unit_spec"),
        "performance": (ExecutionExecutor.API_DIRECT, "performance_script"),
        "security": (ExecutionExecutor.API_DIRECT, "security_scan"),
        "sql": (ExecutionExecutor.API_DIRECT, "sql_check"),
    }
    return mapping.get(channel, (ExecutionExecutor.MANUAL, "manual"))


def _derived_executable_spec_id(functional_case_id: str, channel: str) -> str:
    """基于功能用例 ID 和版本生成派生执行规格 ID。"""
    safe_case_id = _safe_business_id(functional_case_id)
    safe_channel = _safe_business_id(channel)
    candidate = f"XSPEC-{safe_case_id}-{safe_channel}"
    if len(candidate) <= 64:
        return candidate
    digest = sha256(candidate.encode("utf-8")).hexdigest()[:8].upper()
    suffix = f"-{digest}-{safe_channel}"
    return f"XSPEC-{safe_case_id[:64 - len('XSPEC') - len(suffix) - 1]}{suffix}"


def _derived_compiled_artifact(functional_case: FunctionalTestCase, channel: str, spec_format: str) -> dict[str, Any]:
    """为派生执行规格生成初始编译产物引用。"""
    return {
        "source": "functional_case_derivation",
        "channel": channel,
        "format": spec_format,
        "traceability": {
            "functional_case_id": functional_case.functional_case_id,
            "functional_case_version": functional_case.version,
            "requirement_id": functional_case.requirement_id,
            "test_point_id": functional_case.test_point_id,
        },
        "title": functional_case.title,
        "scenario": functional_case.scenario,
        "preconditions": functional_case.preconditions_json,
        "business_steps": functional_case.business_steps_json,
        "expected_results": functional_case.expected_results_json,
        "assertions": functional_case.assertions_json,
        "data_requirements": functional_case.data_requirements_json,
        "environment_requirements": functional_case.environment_requirements_json,
        "tags": functional_case.tags_json,
    }


def get_executable_spec(session: Session, spec_id: str) -> ExecutableSpecRead:
    """按标识读取可执行规格记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_executable_spec(load_executable_spec_record(session, spec_id))


def delete_executable_spec(session: Session, spec_id: str, actor: ActorContext) -> ExecutableSpecRead:
    """将可执行规格标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    spec = load_executable_spec_record(session, spec_id)
    read = serialize_executable_spec(spec)
    spec.deleted_at = utcnow()
    spec.row_version += 1
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="executable_spec_deleted",
        resource_type="executable_spec",
        resource_id=spec.spec_id,
        outcome=AuditOutcome.SUCCESS,
        details=read.model_dump(mode="json"),
    )
    return read


def load_executable_spec_record(session: Session, spec_id: str) -> ExecutableSpec:
    """从数据库加载可执行规格，并把缺失情况转换成调用方可处理的结果。"""
    spec = session.scalar(select(ExecutableSpec).where(ExecutableSpec.spec_id == spec_id, ExecutableSpec.deleted_at.is_(None)))
    if spec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"executable spec {spec_id!r} not found")
    return spec
