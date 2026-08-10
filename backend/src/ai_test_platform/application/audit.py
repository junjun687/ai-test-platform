"""Audit event application services."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.schemas import AuditEventRead
from ai_test_platform.application.redaction import redact_sensitive_data
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.models.audit import AuditEvent


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def record_audit_event(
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
    """写入审计事件并附带操作者、租户、trace 和资源引用，支撑审计页追踪。"""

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


def serialize_audit_event(event: AuditEvent) -> AuditEventRead:
    """把数据库中的审计事件记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return AuditEventRead(
        event_id=event.event_id,
        trace_id=event.trace_id,
        actor=event.actor,
        action=event.action,
        resource_type=event.resource_type,
        resource_id=event.resource_id,
        outcome=event.outcome,
        details=event.details_json,
        redacted=event.redacted,
        created_at=event.created_at,
    )


def list_audit_events(
    session: Session,
    *,
    trace_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    actor: str | None = None,
    action: str | None = None,
    outcome: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[AuditEventRead]:
    """按筛选条件和分页参数查询审计事件列表，返回给 API 层或前端列表页使用。"""
    query = select(AuditEvent)
    if trace_id:
        query = query.where(AuditEvent.trace_id == trace_id)
    if resource_type:
        query = query.where(AuditEvent.resource_type == resource_type)
    if resource_id:
        query = query.where(AuditEvent.resource_id == resource_id)
    if actor:
        query = query.where(AuditEvent.actor == actor)
    if action:
        query = query.where(AuditEvent.action == action)
    if outcome:
        query = query.where(AuditEvent.outcome == outcome)
    query = query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    if offset:
        query = query.offset(max(offset, 0))
    query = query.limit(limit)
    return [serialize_audit_event(event) for event in session.scalars(query)]
