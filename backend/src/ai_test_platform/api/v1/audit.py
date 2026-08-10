from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import get_session
from ai_test_platform.api.schemas import AuditEventRead
from ai_test_platform.application.services import list_audit_events


router = APIRouter()


@router.get("", response_model=list[AuditEventRead])
def list_audit_events_endpoint(
    trace_id: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    action: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[AuditEventRead]:
    """响应 GET /，按查询参数分页返回审计事件列表。"""
    return list_audit_events(
        session,
        trace_id=trace_id,
        resource_type=resource_type,
        resource_id=resource_id,
        actor=actor,
        action=action,
        outcome=outcome,
        offset=offset,
        limit=limit,
    )
