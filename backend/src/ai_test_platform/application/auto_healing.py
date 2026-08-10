from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    ApprovalDecisionCreate,
    ApprovalRequestCreate,
    CodeRepairChangeRequest,
    CodeRepairOpenPullRequestRequest,
    RiskEvaluationCreate,
)
from ai_test_platform.application.approvals import create_approval_request, decide_approval, evaluate_risk
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.code_repair import (
    apply_code_repair_change_for_run,
    create_code_repair_change_for_application,
    open_code_repair_pull_request_for_run,
)
from ai_test_platform.application.common import bind_session_tenant
from ai_test_platform.application.dry_run import generate_dry_run_for_run
from ai_test_platform.application.repair import apply_repair_suggestion_for_run, generate_repair_suggestion_for_run
from ai_test_platform.application.result_governance import generate_result_governance_for_run
from ai_test_platform.domain.enums import ApprovalDecision, AuditOutcome
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, FailureClassification
from ai_test_platform.infrastructure.db.models.test_case import EnvProfile
from ai_test_platform.settings import Settings


LOW_RISK_FAILURE_CATEGORIES = {"locator_issue", "assertion_issue", "test_case_issue", "flaky_timing_issue"}
MOBILE_APP_TYPES = {"mobile_native", "mobile_web"}
MOBILE_EXECUTOR_TOKENS = ("appium", "mobile")
PRODUCTION_ENV_TOKENS = ("prod", "production", "live")


@dataclass
class AutoHealingDecision:
    status: str = "blocked"
    blocked_reasons: list[str] = field(default_factory=list)
    policy: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] = field(default_factory=dict)

    def block(self, reason: str, *, next_action: str = "human_review") -> dict[str, Any]:
        """生成被策略阻断的自愈决策，并保留阻断原因供前端展示。"""
        if reason not in self.blocked_reasons:
            self.blocked_reasons.append(reason)
        self.status = "blocked"
        self.result.update(
            {
                "processed_runs": 1,
                "auto_healing_status": self.status,
                "blocked_reasons": self.blocked_reasons,
                "policy": self.policy,
                "merge_auto_dispatch": False,
                "next_action": next_action,
            }
        )
        return self.result


def run_auto_healing_for_run(
    session: Session,
    run_id: str,
    actor: ActorContext,
    settings: Settings,
    *,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """串联autohealing 运行主流程中的准备、调用、等待和结果检查步骤。"""
    payload = dict(payload or {})
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    bind_session_tenant(session, run.tenant_id)

    env_profile = session.scalar(select(EnvProfile).where(EnvProfile.env_id == run.env_id))
    decision = AutoHealingDecision(
        policy={
            "version": "auto-healing-policy-v1",
            "run_id": run.run_id,
            "case_id": run.case_id,
            "executor": run.executor,
            "env_id": run.env_id,
            "env_app_type": env_profile.app_type if env_profile is not None else None,
            "confidence_threshold": _float_payload(payload, "confidence_threshold", 0.70),
            "max_failure_memory_occurrences": _int_payload(payload, "max_failure_memory_occurrences", 3),
            "dry_run_mode": str(payload.get("dry_run_mode") or "lint_only"),
            "auto_open_pr": bool(payload.get("auto_open_pr", True)),
            "merge_auto_dispatch": False,
        }
    )

    preflight_block = _preflight_block_reason(run, env_profile)
    if preflight_block:
        result = decision.block(preflight_block)
        _record_policy_event(session, run, actor, result)
        return result

    generated_governance = generate_result_governance_for_run(session, run.run_id, actor, settings)
    governance_result = generated_governance.command_result()
    decision.result["result_governance"] = governance_result

    classification = _latest_failure_classification(session, run.run_id)
    if classification is None:
        result = decision.block("result governance did not produce a failure classification")
        _record_policy_event(session, run, actor, result)
        return result

    decision.policy["classification"] = {
        "classification_id": classification.classification_id,
        "primary_category": classification.primary_category,
        "confidence": classification.confidence,
        "requires_human_review": classification.requires_human_review,
    }
    if classification.primary_category not in LOW_RISK_FAILURE_CATEGORIES:
        result = decision.block(f"failure category {classification.primary_category!r} is not auto-healing eligible")
        _record_policy_event(session, run, actor, result)
        return result
    if classification.confidence < decision.policy["confidence_threshold"]:
        result = decision.block(
            f"classification confidence {classification.confidence:.2f} is below threshold "
            f"{decision.policy['confidence_threshold']:.2f}"
        )
        _record_policy_event(session, run, actor, result)
        return result

    memory_count = _similar_failure_memory_count(session, run, classification.primary_category)
    decision.policy["failure_memory"] = {
        "similar_occurrence_count": memory_count,
        "max_allowed": decision.policy["max_failure_memory_occurrences"],
    }
    if memory_count > decision.policy["max_failure_memory_occurrences"]:
        result = decision.block("failure memory shows repeated similar failures above policy threshold")
        _record_policy_event(session, run, actor, result)
        return result

    generated_suggestion = generate_repair_suggestion_for_run(session, run.run_id, actor, settings)
    suggestion = generated_suggestion.repair_suggestion
    suggestion_result = generated_suggestion.command_result()
    decision.result["repair_suggestion"] = suggestion_result
    decision.policy["repair_suggestion"] = {
        "suggestion_id": suggestion.suggestion_id,
        "type": suggestion.type,
        "risk": suggestion.risk,
        "dry_run_allowed": suggestion.dry_run_allowed,
    }

    if suggestion.type == "no_auto_fix":
        result = decision.block("repair suggestion is no_auto_fix")
        _record_policy_event(session, run, actor, result)
        return result
    if suggestion.risk != "low":
        result = decision.block(f"repair suggestion risk {suggestion.risk!r} is not low")
        _record_policy_event(session, run, actor, result)
        return result
    if not suggestion.dry_run_allowed:
        result = decision.block("repair suggestion is not allowed for dry-run")
        _record_policy_event(session, run, actor, result)
        return result

    generated_dry_run = generate_dry_run_for_run(
        session,
        run.run_id,
        actor,
        payload={
            "suggestion_id": suggestion.suggestion_id,
            "mode": decision.policy["dry_run_mode"],
            "requires_approval_before_execute": False,
        },
    )
    dry_run_result = generated_dry_run.command_result()
    decision.result["dry_run"] = dry_run_result
    if dry_run_result.get("dry_run_status") != "passed" or dry_run_result.get("dry_run_next_action") != "ready_for_approval":
        result = decision.block("dry-run did not pass auto-healing gate", next_action="rerun_dry_run")
        _record_policy_event(session, run, actor, result)
        return result

    approval_id = _auto_approve_low_risk_repair(session, run, actor, suggestion.suggestion_id, decision.policy)
    apply_result = apply_repair_suggestion_for_run(
        session,
        run.run_id,
        actor,
        payload={
            "suggestion_id": suggestion.suggestion_id,
            "approval_id": approval_id,
            "dry_run_id": dry_run_result.get("dry_run_id"),
            "worker_command_id": payload.get("worker_command_id"),
            "source": "auto_healing_policy",
        },
    )
    decision.result["approval_id"] = approval_id
    decision.result["repair_application"] = apply_result

    repo_id = str(payload.get("repo_id") or "").strip()
    if not repo_id:
        result = _complete(
            decision,
            status_value="dry_run_ready",
            next_action="repository_required",
            extra={
                "repair_suggestion_id": suggestion.suggestion_id,
                "dry_run_id": dry_run_result.get("dry_run_id"),
                "repair_application_id": apply_result.get("repair_application_id"),
                "approval_id": approval_id,
            },
        )
        _record_policy_event(session, run, actor, result)
        return result

    code_change = create_code_repair_change_for_application(
        session,
        run.run_id,
        apply_result["repair_application_id"],
        CodeRepairChangeRequest(
            repo_id=repo_id,
            branch_name=payload.get("branch_name"),
            base_branch=payload.get("base_branch"),
            approval_id=approval_id,
            apply_to_worktree=bool(payload.get("apply_to_worktree", True)),
            dispatch_worker=False,
            payload={"source": "auto_healing_policy", **dict(payload.get("code_change_payload") or {})},
        ),
        actor,
    ).code_change
    apply_code_result = apply_code_repair_change_for_run(
        session,
        run.run_id,
        settings,
        actor,
        payload={
            "code_change_id": code_change.change_id,
            "worker_command_id": payload.get("worker_command_id"),
            "source": "auto_healing_policy",
        },
    )
    decision.result["code_repair"] = apply_code_result

    if apply_code_result.get("code_change_status") != "worktree_applied":
        result = _complete(
            decision,
            status_value="code_repair_ready",
            next_action="manual_code_mapping_required",
            extra={
                "repair_suggestion_id": suggestion.suggestion_id,
                "dry_run_id": dry_run_result.get("dry_run_id"),
                "repair_application_id": apply_result.get("repair_application_id"),
                "approval_id": approval_id,
                "code_change_id": code_change.change_id,
                "code_change_status": apply_code_result.get("code_change_status"),
            },
        )
        _record_policy_event(session, run, actor, result)
        return result

    open_pr_result: dict[str, Any] | None = None
    if decision.policy["auto_open_pr"]:
        open_pr_result = open_code_repair_pull_request_for_run(
            session,
            run.run_id,
            settings,
            actor,
            payload={
                "source": "auto_healing_policy",
                "code_change_id": code_change.change_id,
                "application_id": apply_result["repair_application_id"],
                "repo_id": repo_id,
                "open_pr_request": CodeRepairOpenPullRequestRequest(
                    provider=payload.get("pr_provider"),
                    title=payload.get("pr_title") or f"Auto-healing repair for {run.case_id}",
                    body=payload.get("pr_body"),
                    draft=bool(payload.get("draft_pr", True)),
                    metadata={
                        "source": "auto_healing_policy",
                        "run_id": run.run_id,
                        "case_id": run.case_id,
                        "merge_auto_dispatch": False,
                    },
                ).model_dump(mode="json"),
            },
        )
        decision.result["open_pr"] = open_pr_result

    result = _complete(
        decision,
        status_value="pr_opened" if open_pr_result else "code_repair_ready",
        next_action="request_pre_merge_regression" if open_pr_result else "manual_pr_request",
        extra={
            "repair_suggestion_id": suggestion.suggestion_id,
            "dry_run_id": dry_run_result.get("dry_run_id"),
            "repair_application_id": apply_result.get("repair_application_id"),
            "approval_id": approval_id,
            "code_change_id": code_change.change_id,
            "code_change_status": open_pr_result.get("code_change_status") if open_pr_result else "worktree_applied",
            "pr_url": open_pr_result.get("pr_url") if open_pr_result else None,
            "pr_provider": open_pr_result.get("pr_provider") if open_pr_result else None,
            "pr_number": open_pr_result.get("pr_number") if open_pr_result else None,
        },
    )
    _record_policy_event(session, run, actor, result)
    return result


def _complete(
    decision: AutoHealingDecision,
    *,
    status_value: str,
    next_action: str,
    extra: dict[str, Any],
) -> dict[str, Any]:
    """生成自愈流程完成事件，并更新命令结果中的状态和理由。"""
    decision.status = status_value
    decision.result.update(
        {
            "processed_runs": 1,
            "auto_healing_status": status_value,
            "blocked_reasons": decision.blocked_reasons,
            "policy": decision.policy,
            "merge_auto_dispatch": False,
            "next_action": next_action,
            **extra,
        }
    )
    return decision.result


def _preflight_block_reason(run: ExecutionRun, env_profile: EnvProfile | None) -> str | None:
    """在自愈开始前检查环境、风险和移动端限制，返回阻断原因。"""
    if run.status not in {"failed", "error"} or run.failure_count <= 0:
        return "auto-healing only runs for failed/error execution runs with failures"
    if _is_mobile_context(run, env_profile):
        return "mobile execution contexts are paused for auto-healing"
    if env_profile is not None and (env_profile.allow_delete or env_profile.allow_payment or env_profile.allow_production):
        return "environment policy allows destructive/payment/production actions"
    env_name = " ".join(str(value or "") for value in [run.env_id, env_profile.name if env_profile is not None else ""]).lower()
    if any(token in env_name for token in PRODUCTION_ENV_TOKENS):
        return "production-like environments are blocked for auto-healing"
    return None


def _is_mobile_context(run: ExecutionRun, env_profile: EnvProfile | None) -> bool:
    """判断移动端上下文条件是否成立，供分支选择、门禁或输入校验使用。"""
    executor = str(run.executor or "").lower()
    if any(token in executor for token in MOBILE_EXECUTOR_TOKENS):
        return True
    env_id = str(run.env_id or "").lower()
    if "mobile" in env_id or "appium" in env_id:
        return True
    if env_profile is None:
        return False
    return env_profile.app_type in MOBILE_APP_TYPES or any(token in str(env_profile.executor or "").lower() for token in MOBILE_EXECUTOR_TOKENS)


def _latest_failure_classification(session: Session, run_id: str) -> FailureClassification | None:
    """读取指定 run 最新的失败分类结果。"""
    return session.scalar(
        select(FailureClassification)
        .where(FailureClassification.run_id == run_id)
        .order_by(FailureClassification.created_at.desc(), FailureClassification.classification_id.desc())
    )


def _similar_failure_memory_count(session: Session, run: ExecutionRun, category: str) -> int:
    """统计与当前失败分类相似的 failure memory 命中次数。"""
    rows = list(
        session.scalars(
            select(ExecutionRun)
            .where(
                ExecutionRun.case_id == run.case_id,
                ExecutionRun.executor == run.executor,
                ExecutionRun.run_id != run.run_id,
            )
            .order_by(ExecutionRun.created_at.desc(), ExecutionRun.id.desc())
            .limit(25)
        )
    )
    count = 0
    for row in rows:
        memory = dict((row.metrics_json or {}).get("failure_memory") or {})
        classification = dict(memory.get("classification") or {})
        if classification.get("primary_category") == category:
            count += 1
    return count


def _auto_approve_low_risk_repair(
    session: Session,
    run: ExecutionRun,
    actor: ActorContext,
    suggestion_id: str,
    policy: dict[str, Any],
) -> str:
    """计算autoapprovelow 风险修复策略信息，决定自愈流程是否可自动推进。"""
    risk = evaluate_risk(
        session,
        RiskEvaluationCreate(
            trace_id=run.trace_id,
            requested_by=actor.actor,
            resource_type="repair_suggestion",
            resource_id=suggestion_id,
            action="auto_healing_apply",
            risk_flags=["auto_healing", "low_risk", "non_mobile"],
            payload={"source": "auto_healing_policy", "policy": policy},
        ),
        actor,
    )
    session.flush()
    approval = create_approval_request(
        session,
        ApprovalRequestCreate(
            trace_id=run.trace_id,
            requested_by=actor.actor,
            resource_type="repair_suggestion",
            resource_id=suggestion_id,
            action="auto_healing_apply",
            risk_evaluation_id=risk.evaluation_id,
            required_role="reviewer",
            payload={"source": "auto_healing_policy", "auto_approved": True},
        ),
        actor,
    )
    decide_approval(
        session,
        approval.approval_id,
        ApprovalDecisionCreate(
            decision=ApprovalDecision.APPROVED,
            decided_by=actor.actor,
            reason="Auto-Healing Policy approved low-risk non-mobile dry-run-passed repair; merge remains gated.",
            conditions=["dry_run_passed", "low_risk_only", "no_auto_merge"],
        ),
        actor,
    )
    session.flush()
    return approval.approval_id


def _record_policy_event(session: Session, run: ExecutionRun, actor: ActorContext, result: dict[str, Any]) -> None:
    """记录策略事件事件或状态变化，并附带 trace、操作者和资源引用。"""
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="auto_healing_policy_evaluated",
        resource_type="execution_run",
        resource_id=run.run_id,
        outcome=AuditOutcome.SUCCESS if result.get("auto_healing_status") != "blocked" else AuditOutcome.FAILED,
        details={
            "auto_healing_status": result.get("auto_healing_status"),
            "blocked_reasons": result.get("blocked_reasons", []),
            "next_action": result.get("next_action"),
            "merge_auto_dispatch": False,
            "policy": result.get("policy", {}),
        },
    )


def _float_payload(payload: dict[str, Any], key: str, default: float) -> float:
    """从 payload 中读取浮点数配置，非法时使用默认值。"""
    try:
        return float(payload.get(key, default))
    except (TypeError, ValueError):
        return default


def _int_payload(payload: dict[str, Any], key: str, default: int) -> int:
    """从 payload 中读取整数配置，非法时使用默认值。"""
    try:
        return int(payload.get(key, default))
    except (TypeError, ValueError):
        return default
