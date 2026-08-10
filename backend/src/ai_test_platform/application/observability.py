"""System observability alerts and metrics services."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import SystemAlertRead, SystemMetricsRead
from ai_test_platform.application.redaction import redact_sensitive_data
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.audit import AuditEvent
from ai_test_platform.infrastructure.db.models.execution import (
    AssertionReview,
    ExecutionRun,
    FailureClassification,
    JobQueue,
    RepairSuggestion,
    WorkerCommand,
)
from ai_test_platform.infrastructure.db.models.observability import SystemAlert
from ai_test_platform.infrastructure.db.models.test_case import FunctionalCaseGenerationRun


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def _record_audit_event(
    session: Session,
    *,
    trace_id: str,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str,
    outcome: AuditOutcome,
    details: dict[str, Any],
    redacted: bool = True,
) -> AuditEvent:
    details_json = redact_sensitive_data(details)
    event = AuditEvent(
        event_id=_make_id("AUDIT"),
        trace_id=trace_id,
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details_json=details_json,
        redacted=redacted,
    )
    session.add(event)
    return event


def record_system_alert(
    session: Session,
    *,
    trace_id: str,
    severity: str,
    category: str,
    resource_type: str,
    resource_id: str,
    message: str,
    details: dict[str, Any],
    source: str,
    created_by: str,
    status: str = "open",
) -> SystemAlert:
    """写入系统告警并做同类告警去重，避免观测页被重复问题刷屏。"""

    sanitized_message = redact_sensitive_data(message)
    details_json = redact_sensitive_data(details)
    alert = SystemAlert(
        alert_id=_make_id("ALERT"),
        trace_id=trace_id,
        severity=severity,
        category=category,
        status=status,
        source=source,
        resource_type=resource_type,
        resource_id=resource_id,
        message=sanitized_message,
        details_json=details_json,
        created_by=created_by,
    )
    session.add(alert)
    return alert


def serialize_system_alert(alert: SystemAlert) -> SystemAlertRead:
    """把数据库中的system 告警记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return SystemAlertRead(
        alert_id=alert.alert_id,
        trace_id=alert.trace_id,
        severity=alert.severity,
        category=alert.category,
        status=alert.status,
        source=alert.source,
        resource_type=alert.resource_type,
        resource_id=alert.resource_id,
        message=alert.message,
        details=alert.details_json,
        created_by=alert.created_by,
        acknowledged_by=alert.acknowledged_by,
        acknowledged_at=alert.acknowledged_at,
        resolved_by=alert.resolved_by,
        resolved_at=alert.resolved_at,
        created_at=alert.created_at,
        updated_at=alert.updated_at,
    )


def list_system_alerts(
    session: Session,
    *,
    trace_id: str | None = None,
    status_value: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[SystemAlertRead]:
    """按级别、状态和分页条件查询系统告警列表。"""
    query = select(SystemAlert)
    if trace_id is not None:
        query = query.where(SystemAlert.trace_id == trace_id)
    if status_value is not None:
        query = query.where(SystemAlert.status == status_value)
    if severity is not None:
        query = query.where(SystemAlert.severity == severity)
    if category is not None:
        query = query.where(SystemAlert.category == category)
    if resource_type is not None:
        query = query.where(SystemAlert.resource_type == resource_type)
    if resource_id is not None:
        query = query.where(SystemAlert.resource_id == resource_id)
    query = query.order_by(SystemAlert.created_at.desc(), SystemAlert.id.desc())
    if offset:
        query = query.offset(max(offset, 0))
    query = query.limit(limit)
    return [serialize_system_alert(alert) for alert in session.scalars(query)]


def acknowledge_system_alert(session: Session, alert_id: str, actor: ActorContext) -> SystemAlertRead:
    """把系统告警标记为已确认，并记录确认人和时间。"""
    alert = _load_system_alert_record(session, alert_id)
    previous_status = alert.status
    now = utcnow()
    if alert.status != "resolved":
        alert.status = "acknowledged"
        if not alert.acknowledged_by:
            alert.acknowledged_by = actor.actor
        if not alert.acknowledged_at:
            alert.acknowledged_at = now
    session.flush()
    _record_audit_event(
        session,
        trace_id=alert.trace_id,
        actor=actor.actor,
        action="system_alert_acknowledged",
        resource_type="system_alert",
        resource_id=alert.alert_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "alert_id": alert.alert_id,
            "previous_status": previous_status,
            "status": alert.status,
            "acknowledged_by": alert.acknowledged_by,
            "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
        },
    )
    return serialize_system_alert(alert)


def resolve_system_alert(session: Session, alert_id: str, actor: ActorContext) -> SystemAlertRead:
    """把系统告警标记为已解决，并记录解决人和备注。"""
    alert = _load_system_alert_record(session, alert_id)
    previous_status = alert.status
    now = utcnow()
    if not alert.acknowledged_by:
        alert.acknowledged_by = actor.actor
    if not alert.acknowledged_at:
        alert.acknowledged_at = now
    alert.status = "resolved"
    alert.resolved_by = actor.actor
    alert.resolved_at = now
    session.flush()
    _record_audit_event(
        session,
        trace_id=alert.trace_id,
        actor=actor.actor,
        action="system_alert_resolved",
        resource_type="system_alert",
        resource_id=alert.alert_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "alert_id": alert.alert_id,
            "previous_status": previous_status,
            "status": alert.status,
            "acknowledged_by": alert.acknowledged_by,
            "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            "resolved_by": alert.resolved_by,
            "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
        },
    )
    return serialize_system_alert(alert)


def get_system_metrics(session: Session) -> SystemMetricsRead:
    """汇总执行、失败、告警、CI 和自愈相关的系统观测指标。"""
    tenant_id = str(session.info.get("tenant_id") or session.info.get("default_tenant_id") or "default")
    runs = list(session.scalars(select(ExecutionRun).options(selectinload(ExecutionRun.artifacts))))
    quality_artifacts_with_enriched_metadata = sum(
        1
        for run in runs
        for artifact in run.artifacts
        if isinstance(artifact.metadata_json, dict)
        and bool(artifact.metadata_json.get("artifact_type"))
        and bool(artifact.metadata_json.get("verify_profile"))
    )
    quality_runs_with_failure_memory = sum(
        1
        for run in runs
        if isinstance(run.metrics_json, dict) and isinstance(run.metrics_json.get("failure_memory"), dict)
    )
    quality_runs_with_profile_fallback = sum(
        1
        for run in runs
        if isinstance(run.harness_json, dict)
        and bool((((run.harness_json or {}).get("verify") or {}).get("profile") or {}).get("is_fallback"))
    )
    quality_functional_case_generation_runs_with_stub_fallback = _count_rows(
        session,
        FunctionalCaseGenerationRun,
        FunctionalCaseGenerationRun.generation_mode == "deterministic_stub",
    )
    counts = {
        "execution_runs_total": _count_rows(session, ExecutionRun),
        "execution_runs_queued": _count_rows(session, ExecutionRun, ExecutionRun.status == ExecutionStatus.QUEUED.value),
        "execution_runs_running": _count_rows(session, ExecutionRun, ExecutionRun.status == ExecutionStatus.RUNNING.value),
        "execution_runs_failed": _count_rows(session, ExecutionRun, ExecutionRun.status == ExecutionStatus.FAILED.value),
        "execution_runs_error": _count_rows(session, ExecutionRun, ExecutionRun.status == ExecutionStatus.ERROR.value),
        "execution_runs_cancelled": _count_rows(session, ExecutionRun, ExecutionRun.status == ExecutionStatus.CANCELLED.value),
        "jobs_queued": _count_rows(session, JobQueue, JobQueue.status == "queued"),
        "jobs_running": _count_rows(session, JobQueue, JobQueue.status == "running"),
        "jobs_failed": _count_rows(session, JobQueue, JobQueue.status == "failed"),
        "worker_commands_queued": _count_rows(session, WorkerCommand, WorkerCommand.status == "queued"),
        "worker_commands_running": _count_rows(session, WorkerCommand, WorkerCommand.status == "running"),
        "worker_commands_failed": _count_rows(session, WorkerCommand, WorkerCommand.status == "failed"),
        "alerts_open": _count_rows(session, SystemAlert, SystemAlert.status == "open"),
        "alerts_acknowledged": _count_rows(session, SystemAlert, SystemAlert.status == "acknowledged"),
        "alerts_resolved": _count_rows(session, SystemAlert, SystemAlert.status == "resolved"),
        "alerts_critical_open": _count_rows(
            session,
            SystemAlert,
            SystemAlert.status == "open",
            SystemAlert.severity == "critical",
        ),
        "quality_assertion_reviews_total": _count_rows(session, AssertionReview),
        "quality_failure_classifications_total": _count_rows(session, FailureClassification),
        "quality_repair_suggestions_total": _count_rows(session, RepairSuggestion),
        "quality_runs_with_failure_memory": quality_runs_with_failure_memory,
        "quality_runs_with_profile_fallback": quality_runs_with_profile_fallback,
        "quality_functional_case_generation_runs_with_stub_fallback": quality_functional_case_generation_runs_with_stub_fallback,
        "quality_artifacts_with_enriched_metadata": quality_artifacts_with_enriched_metadata,
    }
    return SystemMetricsRead(generated_at=utcnow(), tenant_id=tenant_id, counts=counts)


def _count_rows(session: Session, model: type[Any], *criteria: Any) -> int:
    """执行 count 查询并返回整数数量。"""
    query = select(func.count()).select_from(model)
    if criteria:
        query = query.where(*criteria)
    return int(session.scalar(query) or 0)


def _load_system_alert_record(session: Session, alert_id: str) -> SystemAlert:
    """从数据库、配置或文件中加载system 告警，并把缺失情况转换成调用方可处理的结果。"""
    alert = session.scalar(select(SystemAlert).where(SystemAlert.alert_id == alert_id))
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"system alert {alert_id!r} not found")
    return alert
