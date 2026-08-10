"""Risk evaluation and approval workflow services."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    ApprovalDecisionCreate,
    ApprovalDecisionRead,
    ApprovalInboxRead,
    ApprovalRequestCreate,
    ApprovalRequestRead,
    ApprovalTimelineEventRead,
    RiskEvaluationCreate,
    RiskEvaluationRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.serializers import (
    serialize_approval_request,
    serialize_decision,
    serialize_risk_evaluation,
)
from ai_test_platform.domain.enums import ApprovalDecision, ApprovalStatus, AuditOutcome, RiskDecision
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.audit import AuditEvent
from ai_test_platform.infrastructure.db.models.execution import RepairSuggestion
from ai_test_platform.infrastructure.db.models.governance import (
    ApprovalDecision as ApprovalDecisionORM,
    ApprovalRequest,
    RiskEvaluation,
)


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def _normalize_trace_id(trace_id: str | None) -> str:
    return trace_id or _make_id("TRACE")


def _apply_pagination(query: Any, *, offset: int = 0, limit: int = 100) -> Any:
    if offset:
        query = query.offset(max(offset, 0))
    return query.limit(limit)


def evaluate_risk(session: Session, payload: RiskEvaluationCreate, actor: ActorContext) -> RiskEvaluationRead:
    """汇总运行、风险、审批和证据数据评估风险，产出可持久化的结论。"""
    trace_id = _normalize_trace_id(payload.trace_id)
    flags = list(dict.fromkeys(payload.risk_flags))
    reasons: list[str] = []
    required_roles: list[str] = []
    decision = RiskDecision.ALLOW

    if payload.resource_type == "repair_suggestion":
        decision = RiskDecision.REQUIRE_APPROVAL
        required_roles.append("reviewer")
        reasons.append("repair suggestions can change executable test assets")

    if payload.resource_type in {"executor_config_change", "production_readonly", "security_scan"}:
        decision = RiskDecision.REQUIRE_APPROVAL

    if "delete_data" in flags or "payment" in flags or "production" in flags:
        decision = RiskDecision.BLOCK
        required_roles = ["release_owner", "security_approver"]
        reasons.append("high-risk destructive or production-affecting action requires hard block")
    elif "permission_change" in flags or payload.resource_type == "executor_config_change":
        decision = RiskDecision.REQUIRE_APPROVAL
        required_roles.append("admin")
        reasons.append("permission or executor configuration changes need approval")
    elif "write_data" in flags:
        decision = RiskDecision.REQUIRE_APPROVAL
        required_roles.append("reviewer")
        reasons.append("write-data actions need approval")
    elif payload.resource_type == "security_scan":
        decision = RiskDecision.REQUIRE_APPROVAL
        required_roles.append("security_approver")
        reasons.append("security scans require security approval")

    if not reasons:
        reasons.append("risk policy evaluated the action as low risk")

    required_roles = list(dict.fromkeys(required_roles))
    evaluation = RiskEvaluation(
        evaluation_id=_make_id("RISK"),
        trace_id=trace_id,
        requested_by=payload.requested_by,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        action=payload.action,
        decision=decision,
        risk_flags_json=flags,
        reasons_json=reasons,
        required_approval_roles_json=required_roles,
        payload_json=payload.payload,
    )
    session.add(evaluation)

    record_audit_event(
        session,
        trace_id=trace_id,
        actor=payload.requested_by,
        action="risk_evaluated",
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        outcome=AuditOutcome.SUCCESS,
        details={"decision": decision, "risk_flags": flags, "required_roles": required_roles},
    )

    return RiskEvaluationRead(
        evaluation_id=evaluation.evaluation_id,
        trace_id=evaluation.trace_id,
        requested_by=evaluation.requested_by,
        resource_type=evaluation.resource_type,
        resource_id=evaluation.resource_id,
        action=evaluation.action,
        decision=decision,
        risk_flags=flags,
        reasons=reasons,
        required_approval_roles=required_roles,
        payload=payload.payload,
    )


def list_risk_evaluations(
    session: Session,
    *,
    decision: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[RiskEvaluationRead]:
    """按筛选条件和分页参数查询风险评估列表，返回给 API 层或前端列表页使用。"""
    query = select(RiskEvaluation)
    if decision:
        query = query.where(RiskEvaluation.decision == decision)
    if resource_type:
        query = query.where(RiskEvaluation.resource_type == resource_type)
    if resource_id:
        query = query.where(RiskEvaluation.resource_id == resource_id)
    rows = session.scalars(_apply_pagination(query.order_by(RiskEvaluation.created_at.desc(), RiskEvaluation.evaluation_id.desc()), offset=offset, limit=limit))
    return [serialize_risk_evaluation(row) for row in rows]


def create_approval_request(
    session: Session,
    payload: ApprovalRequestCreate,
    actor: ActorContext,
) -> ApprovalRequestRead:
    """校验输入和依赖关系后创建审批请求记录，并准备审计、后台命令或返回值。"""
    risk = session.scalar(select(RiskEvaluation).where(RiskEvaluation.evaluation_id == payload.risk_evaluation_id))
    if risk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"risk evaluation {payload.risk_evaluation_id!r} not found",
        )
    if risk.decision == RiskDecision.ALLOW:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="risk evaluation does not require approval")
    if payload.required_role not in risk.required_approval_roles_json:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="requested approval role is not required by the risk policy",
        )

    approval = ApprovalRequest(
        approval_id=_make_id("APPROVAL"),
        trace_id=payload.trace_id,
        requested_by=payload.requested_by,
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        action=payload.action,
        risk_evaluation_id=payload.risk_evaluation_id,
        required_role=payload.required_role,
        status=ApprovalStatus.REQUESTED,
        expires_at=payload.expires_at,
        payload_json=payload.payload,
    )
    session.add(approval)

    record_audit_event(
        session,
        trace_id=payload.trace_id,
        actor=actor.actor,
        action="approval_requested",
        resource_type=payload.resource_type,
        resource_id=payload.resource_id,
        outcome=AuditOutcome.SUCCESS,
        details={"approval_id": approval.approval_id, "risk_evaluation_id": payload.risk_evaluation_id},
    )

    session.flush()
    return serialize_approval_request(approval)


def list_approval_requests(
    session: Session,
    *,
    status_value: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    required_role: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[ApprovalRequestRead]:
    """按筛选条件和分页参数查询审批请求列表，返回给 API 层或前端列表页使用。"""
    query = select(ApprovalRequest).options(selectinload(ApprovalRequest.decision))
    if status_value:
        query = query.where(ApprovalRequest.status == status_value)
    if resource_type:
        query = query.where(ApprovalRequest.resource_type == resource_type)
    if resource_id:
        query = query.where(ApprovalRequest.resource_id == resource_id)
    if required_role:
        query = query.where(ApprovalRequest.required_role == required_role)
    rows = session.scalars(_apply_pagination(query.order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.approval_id.desc()), offset=offset, limit=limit))
    return [serialize_approval_request(row) for row in rows]


def get_approval_request(session: Session, approval_id: str) -> ApprovalRequestRead:
    """按标识读取审批请求记录；缺失时保持调用方约定的错误或空值语义。"""
    approval = session.scalar(
        select(ApprovalRequest)
        .options(selectinload(ApprovalRequest.decision))
        .where(ApprovalRequest.approval_id == approval_id)
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"approval {approval_id!r} not found")
    return serialize_approval_request(approval)


def _approval_inbox_query(
    actor: ActorContext,
    view: str,
    *,
    status_value: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    required_role: str | None = None,
):
    """根据当前操作者和待办视图生成审批查询，保证“我”的语义由后端裁决。"""
    query = select(ApprovalRequest).options(selectinload(ApprovalRequest.decision))
    actor_roles = set(actor.roles)
    if view == "pending_for_me":
        query = query.where(ApprovalRequest.status == ApprovalStatus.REQUESTED.value)
        if "admin" not in actor_roles and "platform_admin" not in actor_roles:
            query = query.where(ApprovalRequest.required_role.in_(tuple(actor_roles)))
    elif view == "requested_by_me":
        query = query.where(ApprovalRequest.requested_by == actor.actor)
        if status_value:
            query = query.where(ApprovalRequest.status == status_value)
    elif view == "processed":
        query = query.join(
            ApprovalDecisionORM,
            ApprovalDecisionORM.approval_id == ApprovalRequest.approval_id,
        ).where(ApprovalDecisionORM.decided_by == actor.actor)
        if status_value:
            query = query.where(ApprovalRequest.status == status_value)
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"unknown approval inbox view {view!r}")

    if view == "pending_for_me" and status_value:
        query = query.where(ApprovalRequest.status == status_value)
    if resource_type:
        query = query.where(ApprovalRequest.resource_type == resource_type)
    if resource_id:
        query = query.where(ApprovalRequest.resource_id == resource_id)
    if required_role:
        query = query.where(ApprovalRequest.required_role == required_role)
    return query


def _count_approval_rows(session: Session, query) -> int:
    """执行轻量 count 查询，供待办中心标签统计使用。"""
    return int(session.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)


def list_approval_inbox(
    session: Session,
    actor: ActorContext,
    *,
    view: str,
    status_value: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    required_role: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> ApprovalInboxRead:
    """返回当前操作者的审批待办视图，包括待审批、我发起和我已处理计数。"""
    count_filters = {
        "resource_type": resource_type,
        "resource_id": resource_id,
        "required_role": required_role,
    }
    counts = {
        "pending_for_me": _count_approval_rows(session, _approval_inbox_query(actor, "pending_for_me", **count_filters)),
        "requested_by_me": _count_approval_rows(session, _approval_inbox_query(actor, "requested_by_me", **count_filters)),
        "processed": _count_approval_rows(session, _approval_inbox_query(actor, "processed", **count_filters)),
    }
    query = _approval_inbox_query(
        actor,
        view,
        status_value=status_value,
        resource_type=resource_type,
        resource_id=resource_id,
        required_role=required_role,
    ).order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.approval_id.desc())
    rows = session.scalars(_apply_pagination(query, offset=offset, limit=limit))
    return ApprovalInboxRead(
        actor=actor.actor,
        roles=list(actor.roles),
        view=view,  # type: ignore[arg-type]
        counts=counts,
        rows=[serialize_approval_request(row) for row in rows],
    )


def get_approval_timeline(session: Session, approval_id: str) -> list[ApprovalTimelineEventRead]:
    """汇总审批请求、风险评估、决策和审计事件，形成前端可直接渲染的时间线。"""
    approval = session.scalar(
        select(ApprovalRequest)
        .options(selectinload(ApprovalRequest.decision))
        .where(ApprovalRequest.approval_id == approval_id)
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"approval {approval_id!r} not found")

    events: list[ApprovalTimelineEventRead] = [
        ApprovalTimelineEventRead(
            event_id=f"{approval.approval_id}:created",
            kind="request",
            title="审批请求已创建",
            actor=approval.requested_by,
            outcome=approval.status,
            resource_type=approval.resource_type,
            resource_id=approval.resource_id,
            occurred_at=approval.created_at,
            details={
                "approval_id": approval.approval_id,
                "required_role": approval.required_role,
                "action": approval.action,
            },
        )
    ]

    risk = session.scalar(select(RiskEvaluation).where(RiskEvaluation.evaluation_id == approval.risk_evaluation_id))
    if risk is not None:
        events.append(
            ApprovalTimelineEventRead(
                event_id=f"{risk.evaluation_id}:risk",
                kind="risk",
                title="风险评估完成",
                actor=risk.requested_by,
                outcome=risk.decision,
                resource_type=risk.resource_type,
                resource_id=risk.resource_id,
                occurred_at=risk.created_at,
                details={
                    "evaluation_id": risk.evaluation_id,
                    "risk_flags": risk.risk_flags_json,
                    "required_roles": risk.required_approval_roles_json,
                    "reasons": risk.reasons_json,
                },
            )
        )

    audit_rows = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.trace_id == approval.trace_id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .limit(100)
    )
    for audit in audit_rows:
        details = dict(audit.details_json or {})
        if (
            audit.resource_type != approval.resource_type
            or audit.resource_id != approval.resource_id
            or details.get("approval_id") == approval.approval_id
            or details.get("risk_evaluation_id") == approval.risk_evaluation_id
        ):
            events.append(
                ApprovalTimelineEventRead(
                    event_id=audit.event_id,
                    kind="audit",
                    title=audit.action,
                    actor=audit.actor,
                    outcome=audit.outcome,
                    resource_type=audit.resource_type,
                    resource_id=audit.resource_id,
                    occurred_at=audit.created_at,
                    details=details,
                )
            )

    if approval.decision is not None:
        decision_title = "审批已通过" if approval.decision.decision == ApprovalDecision.APPROVED.value else "审批已退回"
        events.append(
            ApprovalTimelineEventRead(
                event_id=approval.decision.decision_id,
                kind="decision",
                title=decision_title,
                actor=approval.decision.decided_by,
                outcome=approval.decision.decision,
                resource_type=approval.resource_type,
                resource_id=approval.resource_id,
                occurred_at=approval.decision.decided_at,
                details={
                    "approval_id": approval.approval_id,
                    "reason": approval.decision.reason,
                    "conditions": approval.decision.conditions_json,
                },
            )
        )

    return sorted(events, key=lambda event: (event.occurred_at, event.event_id))


def decide_approval(
    session: Session,
    approval_id: str,
    payload: ApprovalDecisionCreate,
    actor: ActorContext,
) -> ApprovalDecisionRead:
    """写入审批决策并更新审批请求状态，同时记录审计事件。"""
    approval = session.scalar(
        select(ApprovalRequest).where(ApprovalRequest.approval_id == approval_id)
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"approval {approval_id!r} not found")
    if approval.status != ApprovalStatus.REQUESTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="approval is no longer pending")
    if approval.required_role not in actor.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="actor lacks the required role")

    decision_row = ApprovalDecisionORM(
        approval_id=approval.approval_id,
        decision_id=_make_id("DECISION"),
        decision=payload.decision,
        decided_by=payload.decided_by,
        decided_at=utcnow(),
        reason=payload.reason,
        conditions_json=payload.conditions,
    )
    session.add(decision_row)
    approval.status = ApprovalStatus.APPROVED if payload.decision == ApprovalDecision.APPROVED else ApprovalStatus.REJECTED
    synced_resource: dict[str, Any] = {"resource_synced": False}
    if approval.resource_type == "repair_suggestion":
        suggestion = session.scalar(
            select(RepairSuggestion).where(RepairSuggestion.suggestion_id == approval.resource_id)
        )
        if suggestion is not None:
            previous_status = suggestion.status
            next_status = "approved" if payload.decision == ApprovalDecision.APPROVED else "rejected"
            suggestion.status = next_status
            suggestion.payload_json = {
                **(suggestion.payload_json or {}),
                "approval_id": approval.approval_id,
                "approval_decision_id": decision_row.decision_id,
                "approval_decision": payload.decision,
                "approval_decided_by": payload.decided_by,
                "approval_reason": payload.reason,
                "approval_conditions": payload.conditions,
            }
            synced_resource = {
                "resource_synced": True,
                "resource_type": approval.resource_type,
                "resource_id": approval.resource_id,
                "previous_status": previous_status,
                "next_status": next_status,
            }
            record_audit_event(
                session,
                trace_id=approval.trace_id,
                actor=actor.actor,
                action=f"repair_suggestion_{next_status}",
                resource_type="repair_suggestion",
                resource_id=suggestion.suggestion_id,
                outcome=AuditOutcome.SUCCESS,
                details={
                    "approval_id": approval.approval_id,
                    "decision_id": decision_row.decision_id,
                    "decision": payload.decision,
                    "previous_status": previous_status,
                    "next_status": next_status,
                },
            )

    record_audit_event(
        session,
        trace_id=approval.trace_id,
        actor=actor.actor,
        action="approval_decision_recorded",
        resource_type=approval.resource_type,
        resource_id=approval.resource_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "approval_id": approval.approval_id,
            "decision_id": decision_row.decision_id,
            "decision": payload.decision,
            **synced_resource,
        },
    )

    return serialize_decision(decision_row)
