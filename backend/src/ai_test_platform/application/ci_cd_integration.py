"""CI/CD integration application services."""

from __future__ import annotations

from typing import Callable
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    CiCdIntegrationCreate,
    CiCdIntegrationRead,
    CiCdIntegrationUpdate,
    ExecutionRunBatchCreateResult,
    TestSuiteDispatchRequest,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.ci_gate import maybe_auto_publish_ci_gate_for_batch
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.models.ci import CiCdIntegration
from ai_test_platform.infrastructure.db.models.code import CodeRepository
from ai_test_platform.infrastructure.db.models.execution import ExecutionBatch
from ai_test_platform.infrastructure.db.models.test_case import TestSuite


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def serialize_ci_integration(integration: CiCdIntegration) -> CiCdIntegrationRead:
    """把数据库中的CIintegration记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return CiCdIntegrationRead(
        integration_id=integration.integration_id,
        provider=integration.provider,
        trigger=integration.trigger,
        suite_id=integration.suite_id,
        repository_id=integration.repository_id,
        status_context=integration.status_context or "ai-test-platform/gate",
        gates=integration.gates_json,
        reporting=integration.reporting_json,
    )


def load_ci_cd_integration(session: Session, integration_id: str) -> CiCdIntegration:
    """从数据库、配置或文件中加载CICDintegration，并把缺失情况转换成调用方可处理的结果。"""
    integration = session.scalar(select(CiCdIntegration).where(CiCdIntegration.integration_id == integration_id))
    if integration is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"CI/CD integration {integration_id!r} not found")
    return integration


def list_ci_cd_integrations(session: Session) -> list[CiCdIntegrationRead]:
    """按筛选条件和分页参数查询CICDintegrations列表，返回给 API 层或前端列表页使用。"""
    return [serialize_ci_integration(integration) for integration in session.scalars(select(CiCdIntegration).order_by(CiCdIntegration.integration_id.asc()))]


def get_ci_cd_integration(session: Session, integration_id: str) -> CiCdIntegrationRead:
    """按标识读取CICDintegration记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_ci_integration(load_ci_cd_integration(session, integration_id))


def create_ci_cd_integration(
    session: Session,
    payload: CiCdIntegrationCreate,
    actor: ActorContext,
) -> CiCdIntegrationRead:
    """校验输入和依赖关系后创建CICDintegration记录，并准备审计、后台命令或返回值。"""
    integration_id = (payload.integration_id or _make_id("CI")).strip()
    if not integration_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="integration_id cannot be empty")
    exists = session.scalar(select(CiCdIntegration.id).where(CiCdIntegration.integration_id == integration_id))
    if exists is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"CI/CD integration {integration_id!r} already exists")
    suite_id = payload.suite_id.strip()
    if not suite_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="suite_id cannot be empty")
    _load_test_suite_record(session, suite_id)
    repository_id = payload.repository_id.strip() if payload.repository_id is not None else None
    if repository_id == "":
        repository_id = None
    if repository_id is not None:
        _load_code_repository(session, repository_id)
    status_context = (payload.status_context or "ai-test-platform/gate").strip() or "ai-test-platform/gate"
    integration = CiCdIntegration(
        integration_id=integration_id,
        provider=payload.provider.value if hasattr(payload.provider, "value") else str(payload.provider),
        trigger=payload.trigger.value if hasattr(payload.trigger, "value") else str(payload.trigger),
        suite_id=suite_id,
        repository_id=repository_id,
        status_context=status_context,
        gates_json=payload.gates,
        reporting_json=payload.reporting,
    )
    session.add(integration)
    session.flush()
    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="ci_cd_integration_created",
        resource_type="ci_cd_integration",
        resource_id=integration.integration_id,
        outcome=AuditOutcome.SUCCESS,
        details=serialize_ci_integration(integration).model_dump(mode="json"),
    )
    return serialize_ci_integration(integration)


def update_ci_cd_integration(
    session: Session,
    integration_id: str,
    payload: CiCdIntegrationUpdate,
    actor: ActorContext,
) -> CiCdIntegrationRead:
    """把请求中的变更应用到CICDintegration记录，保留未传字段并返回最新状态。"""
    integration = load_ci_cd_integration(session, integration_id)
    if payload.provider is not None:
        integration.provider = payload.provider.value if hasattr(payload.provider, "value") else str(payload.provider)
    if payload.trigger is not None:
        integration.trigger = payload.trigger.value if hasattr(payload.trigger, "value") else str(payload.trigger)
    if payload.suite_id is not None:
        suite_id = payload.suite_id.strip()
        if not suite_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="suite_id cannot be empty")
        _load_test_suite_record(session, suite_id)
        integration.suite_id = suite_id
    if payload.repository_id is not None:
        repository_id = payload.repository_id.strip()
        if not repository_id:
            repository_id = None
        if repository_id is not None:
            _load_code_repository(session, repository_id)
        integration.repository_id = repository_id
    if payload.status_context is not None:
        integration.status_context = payload.status_context.strip() or "ai-test-platform/gate"
    if payload.gates is not None:
        integration.gates_json = payload.gates
    if payload.reporting is not None:
        integration.reporting_json = payload.reporting
    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="ci_cd_integration_updated",
        resource_type="ci_cd_integration",
        resource_id=integration.integration_id,
        outcome=AuditOutcome.SUCCESS,
        details=payload.model_dump(mode="json", exclude_unset=True),
    )
    return serialize_ci_integration(integration)


def delete_ci_cd_integration(
    session: Session,
    integration_id: str,
    actor: ActorContext,
) -> CiCdIntegrationRead:
    """将CICDintegration标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    integration = load_ci_cd_integration(session, integration_id)
    read = serialize_ci_integration(integration)
    session.delete(integration)
    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="ci_cd_integration_deleted",
        resource_type="ci_cd_integration",
        resource_id=integration_id,
        outcome=AuditOutcome.SUCCESS,
        details=read.model_dump(mode="json"),
    )
    return read


def dispatch_ci_cd_integration_core(
    session: Session,
    integration_id: str,
    payload: TestSuiteDispatchRequest,
    actor: ActorContext,
    *,
    dispatch_test_suite: Callable[[Session, str, TestSuiteDispatchRequest, ActorContext], ExecutionRunBatchCreateResult],
) -> ExecutionRunBatchCreateResult:
    """为CICDintegration创建调度请求或后台命令，并返回可轮询的执行入口。"""
    integration = load_ci_cd_integration(session, integration_id)
    result = dispatch_test_suite(session, integration.suite_id, payload, actor)
    batch = _load_execution_batch_record(session, result.batch_id)
    ci_context = {
        "ci_integration_id": integration.integration_id,
        "ci_provider": integration.provider,
        "ci_trigger": integration.trigger,
        "ci_repository_id": integration.repository_id,
        "ci_status_context": integration.status_context,
        "ci_commit_sha": payload.commit_sha,
    }
    batch.summary_json = {
        **(batch.summary_json or {}),
        **ci_context,
    }
    batch.payload_json = {
        **(batch.payload_json or {}),
        "ci_context": ci_context,
    }
    maybe_auto_publish_ci_gate_for_batch(session, batch, actor=actor)
    record_audit_event(
        session,
        trace_id=result.trace_id,
        actor=actor.actor,
        action="ci_cd_integration_dispatched",
        resource_type="ci_cd_integration",
        resource_id=integration.integration_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "suite_id": integration.suite_id,
            "batch_id": result.batch_id,
            "created_count": result.created_count,
            "skipped_count": result.skipped_count,
            "commit_sha": payload.commit_sha,
        },
    )
    return result


def _load_test_suite_record(session: Session, suite_id: str) -> TestSuite:
    suite = session.scalar(select(TestSuite).where(TestSuite.suite_id == suite_id))
    if suite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"test suite {suite_id!r} not found")
    return suite


def _load_code_repository(session: Session, repo_id: str) -> CodeRepository:
    repository = session.scalar(
        select(CodeRepository).where(
            CodeRepository.repo_id == repo_id,
            CodeRepository.deleted_at.is_(None),
        )
    )
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repository {repo_id!r} not found")
    return repository


def _load_execution_batch_record(session: Session, batch_id: str) -> ExecutionBatch:
    batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == batch_id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution batch {batch_id!r} not found")
    return batch
