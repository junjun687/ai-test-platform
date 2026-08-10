from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_actor_context, get_session, require_roles
from ai_test_platform.api.schemas import (
    ApprovalDecisionCreate,
    ApprovalDecisionRead,
    ApprovalInboxRead,
    ApprovalRuleCreate,
    ApprovalRuleRead,
    ApprovalRequestCreate,
    ApprovalRequestRead,
    ApprovalTimelineEventRead,
    ExecutorRouteDecisionRead,
    RiskEvaluationCreate,
    RiskEvaluationRead,
)
from ai_test_platform.application.services import (
    create_approval_request,
    decide_approval,
    evaluate_risk,
    get_approval_timeline,
    get_approval_request,
    get_route_decision,
    list_approval_inbox,
    list_approval_requests,
    list_risk_evaluations,
    make_id,
)
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.runtime_env import default_secrets_env_path


router = APIRouter()


def _approval_rules_path():
    """解析审批规则配置文件路径，保持和其他项目级配置一致。"""
    return default_secrets_env_path().parent / "approval_rules.json"


def _load_approval_rules() -> list[dict]:
    """读取审批规则配置；文件缺失时返回空列表，让前端可从页面内创建。"""
    path = _approval_rules_path()
    if not path.exists():
        return []
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"failed to read approval rules: {path}") from exc
    return parsed if isinstance(parsed, list) else []


def _save_approval_rules(rows: list[dict]) -> None:
    """持久化审批规则配置，避免重启后审批配置丢失。"""
    path = _approval_rules_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _approval_rule_read(row: dict) -> ApprovalRuleRead:
    """把 JSON 中的审批规则转换为 API 响应模型。"""
    return ApprovalRuleRead(**row)


@router.get("/risk-evaluations", response_model=list[RiskEvaluationRead])
def list_risk_evaluations_endpoint(
    decision: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[RiskEvaluationRead]:
    """响应 GET /risk-evaluations，按查询参数分页返回风险评估列表。"""
    return list_risk_evaluations(
        session,
        decision=decision,
        resource_type=resource_type,
        resource_id=resource_id,
        offset=offset,
        limit=limit,
    )


@router.post("/risk-evaluations", response_model=RiskEvaluationRead, status_code=status.HTTP_201_CREATED)
def create_risk_evaluation(
    payload: RiskEvaluationCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("repair_advisor", "qa_lead", "reviewer")),
) -> RiskEvaluationRead:
    """响应 POST /risk-evaluations，校验请求体后创建或更新风险评估并提交事务。"""
    return evaluate_risk(session, payload, actor)


@router.get("/approval-requests", response_model=list[ApprovalRequestRead])
def list_approval_requests_endpoint(
    status_value: str | None = Query(default=None, alias="status"),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    required_role: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[ApprovalRequestRead]:
    """响应 GET /approval-requests，按查询参数分页返回审批请求列表。"""
    return list_approval_requests(
        session,
        status_value=status_value,
        resource_type=resource_type,
        resource_id=resource_id,
        required_role=required_role,
        offset=offset,
        limit=limit,
    )


@router.get("/approval-inbox", response_model=ApprovalInboxRead)
def get_approval_inbox_endpoint(
    view: Literal["pending_for_me", "requested_by_me", "processed"] = Query(default="pending_for_me"),
    status_value: str | None = Query(default=None, alias="status"),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    required_role: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(get_actor_context),
) -> ApprovalInboxRead:
    """响应 GET /approval-inbox，按当前操作者返回“我的待办/我发起/已处理”审批视图。"""
    return list_approval_inbox(
        session,
        actor,
        view=view,
        status_value=status_value,
        resource_type=resource_type,
        resource_id=resource_id,
        required_role=required_role,
        offset=offset,
        limit=limit,
    )


@router.get("/approval-rules", response_model=list[ApprovalRuleRead])
def list_approval_rules_endpoint(
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead", "reviewer")),
) -> list[ApprovalRuleRead]:
    """响应 GET /approval-rules，返回页面可编辑的审批规则配置。"""
    rows = _load_approval_rules()
    rows = sorted(rows, key=lambda item: (int(item.get("priority") or 100), str(item.get("resource_type") or ""), str(item.get("action") or "")))
    return [_approval_rule_read(row) for row in rows]


@router.post("/approval-rules", response_model=ApprovalRuleRead, status_code=status.HTTP_201_CREATED)
def create_approval_rule_endpoint(
    payload: ApprovalRuleCreate,
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead")),
) -> ApprovalRuleRead:
    """响应 POST /approval-rules，新建一条可版本外持久化的审批规则。"""
    rows = _load_approval_rules()
    rule_id = (payload.rule_id or make_id("RULE")).strip()
    if any(row.get("rule_id") == rule_id for row in rows):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"approval rule {rule_id!r} already exists")
    now = utcnow().isoformat()
    row = {
        **payload.model_dump(mode="json", exclude={"rule_id"}),
        "rule_id": rule_id,
        "created_at": now,
        "updated_at": now,
    }
    rows.append(row)
    _save_approval_rules(rows)
    return _approval_rule_read(row)


@router.put("/approval-rules/{rule_id}", response_model=ApprovalRuleRead)
def update_approval_rule_endpoint(
    rule_id: str,
    payload: ApprovalRuleCreate,
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead")),
) -> ApprovalRuleRead:
    """响应 PUT /approval-rules/{rule_id}，更新审批规则并保留创建时间。"""
    rows = _load_approval_rules()
    now = utcnow().isoformat()
    for index, row in enumerate(rows):
        if row.get("rule_id") != rule_id:
            continue
        next_row = {
            **payload.model_dump(mode="json", exclude={"rule_id"}),
            "rule_id": rule_id,
            "created_at": row.get("created_at") or now,
            "updated_at": now,
        }
        rows[index] = next_row
        _save_approval_rules(rows)
        return _approval_rule_read(next_row)
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"approval rule {rule_id!r} not found")


@router.post("/approval-requests", response_model=ApprovalRequestRead, status_code=status.HTTP_201_CREATED)
def create_approval_request_endpoint(
    payload: ApprovalRequestCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("repair_advisor", "qa_lead", "reviewer")),
) -> ApprovalRequestRead:
    """响应 POST /approval-requests，校验请求体后创建或更新审批请求并提交事务。"""
    return create_approval_request(session, payload, actor)


@router.get("/approval-requests/{approval_id}", response_model=ApprovalRequestRead)
def get_approval_request_endpoint(
    approval_id: str,
    session: Session = Depends(get_session),
) -> ApprovalRequestRead:
    """响应 GET /approval-requests/{approval_id}，读取指定审批请求并保持不存在时的 404 语义。"""
    return get_approval_request(session, approval_id)


@router.get("/approval-requests/{approval_id}/timeline", response_model=list[ApprovalTimelineEventRead])
def get_approval_timeline_endpoint(
    approval_id: str,
    session: Session = Depends(get_session),
    _actor: ActorContext = Depends(get_actor_context),
) -> list[ApprovalTimelineEventRead]:
    """响应 GET /approval-requests/{approval_id}/timeline，返回审批记录时间线。"""
    return get_approval_timeline(session, approval_id)


@router.post("/approval-requests/{approval_id}/decisions", response_model=ApprovalDecisionRead, status_code=status.HTTP_201_CREATED)
def decide_approval_endpoint(
    approval_id: str,
    payload: ApprovalDecisionCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(get_actor_context),
) -> ApprovalDecisionRead:
    """响应 POST /approval-requests/{approval_id}/decisions，触发审批动作并返回可追踪结果。"""
    return decide_approval(session, approval_id, payload, actor)


@router.get("/executor-route-decisions/{route_id}", response_model=ExecutorRouteDecisionRead)
def get_route_decision_endpoint(
    route_id: str,
    session: Session = Depends(get_session),
) -> ExecutorRouteDecisionRead:
    """响应 GET /executor-route-decisions/{route_id}，读取指定路由决策并保持不存在时的 404 语义。"""
    return get_route_decision(session, route_id)
