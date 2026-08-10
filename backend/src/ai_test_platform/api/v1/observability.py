from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import FailureMemoryIndexRead, SystemAlertRead, SystemMetricsRead
from ai_test_platform.application.services import acknowledge_system_alert, get_failure_memory_index, get_system_metrics, list_system_alerts, resolve_system_alert


router = APIRouter()


@router.get("/metrics", response_model=SystemMetricsRead)
def get_metrics_endpoint(
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> SystemMetricsRead:
    """响应 GET /metrics，读取指定指标并保持不存在时的 404 语义。"""
    return get_system_metrics(session)


@router.get("/failure-memory", response_model=FailureMemoryIndexRead)
def get_failure_memory_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> FailureMemoryIndexRead:
    """响应 GET /failure-memory，读取指定失败记忆并保持不存在时的 404 语义。"""
    return get_failure_memory_index(session, limit=limit)


@router.get("/alerts", response_model=list[SystemAlertRead])
def list_alerts_endpoint(
    trace_id: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    category: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> list[SystemAlertRead]:
    """响应 GET /alerts，按查询参数分页返回告警列表。"""
    return list_system_alerts(
        session,
        trace_id=trace_id,
        status_value=status_value,
        severity=severity,
        category=category,
        resource_type=resource_type,
        resource_id=resource_id,
        offset=offset,
        limit=limit,
    )


@router.post("/alerts/{alert_id}/acknowledge", response_model=SystemAlertRead)
def acknowledge_alert_endpoint(
    alert_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> SystemAlertRead:
    """响应 POST /alerts/{alert_id}/acknowledge，触发告警动作并返回可追踪结果。"""
    return acknowledge_system_alert(session, alert_id, actor)


@router.post("/alerts/{alert_id}/resolve", response_model=SystemAlertRead)
def resolve_alert_endpoint(
    alert_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> SystemAlertRead:
    """响应 POST /alerts/{alert_id}/resolve，触发告警动作并返回可追踪结果。"""
    return resolve_system_alert(session, alert_id, actor)
