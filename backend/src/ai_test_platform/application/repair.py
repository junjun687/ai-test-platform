from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    RepairSuggestionArchiveRequest,
    RepairSuggestionChange,
    RepairSuggestionCreate,
    RepairSuggestionRead,
)
from ai_test_platform.application import result_analysis
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import bind_session_tenant, make_id
from ai_test_platform.application.execution_run import load_execution_run_record as _load_execution_run_record
from ai_test_platform.application.result_governance import _validate_result_governance_payload
from ai_test_platform.application.serializers import serialize_repair_suggestion
from ai_test_platform.domain.enums import ApprovalStatus, AuditOutcome
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import (
    AssertionReview,
    DryRun,
    ExecutionRun,
    FailureClassification,
    RepairApplication,
    RepairSuggestion,
)
from ai_test_platform.infrastructure.db.models.governance import ApprovalRequest
from ai_test_platform.settings import Settings


ALLOWED_REPAIR_TYPES = {
    "bdd_update",
    "assertion_update",
    "data_update",
    "env_update",
    "wait_strategy_update",
    "sandbox_helper_update",
    "no_auto_fix",
}

CATEGORY_TO_ALLOWED_TYPES = {
    "locator_issue": {"bdd_update"},
    "assertion_issue": {"assertion_update"},
    "test_case_issue": {"bdd_update"},
    "test_data_issue": {"data_update"},
    "environment_issue": {"env_update", "no_auto_fix"},
    "flaky_timing_issue": {"wait_strategy_update"},
    "permission_issue": {"no_auto_fix"},
    "product_bug": {"no_auto_fix"},
    "executor_issue": {"sandbox_helper_update", "no_auto_fix"},
    "model_tool_issue": {"no_auto_fix"},
    "unknown": {"no_auto_fix"},
}


def list_repair_suggestions(session: Session, run_id: str) -> list[RepairSuggestionRead]:
    """按筛选条件和分页参数查询修复建议列表，返回给 API 层或前端列表页使用。"""
    _load_execution_run_record(session, run_id)
    query = (
        select(RepairSuggestion)
        .where(RepairSuggestion.run_id == run_id)
        .order_by(RepairSuggestion.created_at.desc(), RepairSuggestion.suggestion_id.desc())
    )
    return [serialize_repair_suggestion(suggestion) for suggestion in session.scalars(query)]


def _load_repair_suggestion_record(
    session: Session,
    run_id: str,
    suggestion_id: str,
) -> tuple[ExecutionRun, RepairSuggestion]:
    """从数据库、配置或文件中加载修复建议，并把缺失情况转换成调用方可处理的结果。"""
    run = _load_execution_run_record(session, run_id)
    suggestion = session.scalar(select(RepairSuggestion).where(RepairSuggestion.suggestion_id == suggestion_id))
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair suggestion {suggestion_id!r} not found",
        )
    if suggestion.run_id != run_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="repair suggestion does not match execution run",
        )
    return run, suggestion


def create_repair_suggestion(
    session: Session,
    run_id: str,
    payload: RepairSuggestionCreate,
    actor: ActorContext,
) -> RepairSuggestionRead:
    """校验输入和依赖关系后创建修复建议记录，并准备审计、后台命令或返回值。"""
    run = _load_execution_run_record(session, run_id)
    _validate_result_governance_payload(run, run_id=payload.run_id, case_id=payload.case_id)
    if payload.classification_id is not None:
        classification = session.scalar(
            select(FailureClassification).where(FailureClassification.classification_id == payload.classification_id)
        )
        if classification is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"failure classification {payload.classification_id!r} not found",
            )
        if classification.run_id != run_id or classification.case_id != payload.case_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="payload classification_id does not match execution run or case_id",
            )

    suggestion_id = payload.suggestion_id or make_id("RS")
    existing = session.scalar(select(RepairSuggestion.id).where(RepairSuggestion.suggestion_id == suggestion_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair suggestion {suggestion_id!r} already exists",
        )

    payload_json = payload.model_dump(mode="json")
    suggestion = RepairSuggestion(
        suggestion_id=suggestion_id,
        run_id=payload.run_id,
        case_id=payload.case_id,
        classification_id=payload.classification_id,
        type=payload.type,
        summary=payload.summary,
        proposed_changes_json=[change.model_dump(mode="json") for change in payload.proposed_changes],
        risk=payload.risk,
        requires_review=payload.requires_review,
        dry_run_allowed=payload.dry_run_allowed,
        status=payload.status,
        payload_json={**payload_json, "suggestion_id": suggestion_id},
    )
    session.add(suggestion)
    session.flush()

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_suggestion_created",
        resource_type="repair_suggestion",
        resource_id=suggestion_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run_id,
            "case_id": payload.case_id,
            "classification_id": payload.classification_id,
            "type": payload.type,
            "risk": payload.risk,
            "requires_review": payload.requires_review,
            "dry_run_allowed": payload.dry_run_allowed,
        },
    )
    return serialize_repair_suggestion(suggestion)


def archive_repair_suggestion(
    session: Session,
    run_id: str,
    suggestion_id: str,
    payload: RepairSuggestionArchiveRequest,
    actor: ActorContext,
) -> RepairSuggestionRead:
    """将修复建议标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    run, suggestion = _load_repair_suggestion_record(session, run_id, suggestion_id)
    if suggestion.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair suggestion {suggestion_id!r} is already archived",
        )

    now = utcnow()
    previous_status = suggestion.status
    suggestion.status = "archived"
    suggestion.payload_json = {
        **(suggestion.payload_json or {}),
        "archived_by": actor.actor,
        "archived_at": now.isoformat(),
        "archived_reason": payload.reason,
        "archived_from_status": previous_status,
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_suggestion_archived",
        resource_type="repair_suggestion",
        resource_id=suggestion.suggestion_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "case_id": suggestion.case_id,
            "previous_status": previous_status,
            "next_status": suggestion.status,
            "reason": payload.reason,
        },
    )
    return serialize_repair_suggestion(suggestion)


def _latest_approval_for_repair_suggestion(session: Session, suggestion_id: str) -> ApprovalRequest | None:
    """读取修复建议最近一次审批决策。"""
    return session.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.resource_type == "repair_suggestion",
            ApprovalRequest.resource_id == suggestion_id,
            ApprovalRequest.status == ApprovalStatus.APPROVED.value,
        )
        .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.approval_id.desc())
    )


def _latest_dry_run_for_repair_suggestion(session: Session, run_id: str, suggestion_id: str) -> DryRun | None:
    """读取修复建议最近一次 dry-run 结果。"""
    return session.scalar(
        select(DryRun)
        .where(DryRun.run_id == run_id, DryRun.suggestion_id == suggestion_id)
        .order_by(DryRun.created_at.desc(), DryRun.dry_run_id.desc())
    )


def _validate_repair_suggestion_apply_gate(
    session: Session,
    run_id: str,
    suggestion_id: str,
) -> tuple[ExecutionRun, RepairSuggestion, ApprovalRequest, DryRun]:
    """在写库、执行或发布前检查修复建议应用门禁约束，失败时用明确错误阻断后续流程。"""
    run, suggestion = _load_repair_suggestion_record(session, run_id, suggestion_id)
    if suggestion.status in {"rejected", "archived"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair suggestion {suggestion_id!r} is {suggestion.status} and cannot be applied",
        )

    approval = _latest_approval_for_repair_suggestion(session, suggestion_id)
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="approved repair suggestion approval is required before apply",
        )

    dry_run = _latest_dry_run_for_repair_suggestion(session, run_id, suggestion_id)
    if dry_run is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="a passed dry-run is required before apply",
        )
    if dry_run.status != "passed" or dry_run.next_action != "ready_for_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "latest dry-run must be passed with next_action=ready_for_approval before apply; "
                f"got {dry_run.status}/{dry_run.next_action or '-'}"
            ),
        )

    return run, suggestion, approval, dry_run


def apply_repair_suggestion_for_run(
    session: Session,
    run_id: str,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """把修复建议运行应用到目标记录、工作树或配置文件，并返回执行结果。"""
    suggestion_id = str(payload.get("suggestion_id") or "").strip()
    if not suggestion_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="apply_repair_suggestion worker command requires payload.suggestion_id",
        )

    run, suggestion, approval, dry_run = _validate_repair_suggestion_apply_gate(session, run_id, suggestion_id)
    bind_session_tenant(session, run.tenant_id)
    worker_command_id = str(payload.get("worker_command_id") or "").strip() or None
    now = utcnow()
    patch_preview = _build_repair_application_patch_preview(suggestion)
    evidence_refs = [
        f"repair_suggestion:{suggestion.suggestion_id}",
        f"approval:{approval.approval_id}",
        f"dry_run:{dry_run.dry_run_id}",
    ]
    if worker_command_id:
        evidence_refs.append(f"worker_command:{worker_command_id}")
    if suggestion.classification_id:
        evidence_refs.append(f"failure_classification:{suggestion.classification_id}")

    application_id = make_id("RAPP")
    application_result = {
        "validated_at": now.isoformat(),
        "validated_by": actor.actor,
        "applied": False,
        "next_action": "adapter_apply_or_manual_patch",
        "change_count": len(patch_preview),
    }
    application = RepairApplication(
        application_id=application_id,
        suggestion_id=suggestion.suggestion_id,
        run_id=run.run_id,
        case_id=suggestion.case_id,
        worker_command_id=worker_command_id,
        approval_id=approval.approval_id,
        dry_run_id=dry_run.dry_run_id,
        status="patch_previewed",
        applied=False,
        patch_preview_json=patch_preview,
        evidence_refs_json=evidence_refs,
        result_json=application_result,
        payload_json={
            "source": "apply_repair_suggestion",
            "worker_command_id": worker_command_id,
            "suggestion_type": suggestion.type,
            "suggestion_risk": suggestion.risk,
        },
    )
    session.add(application)
    session.flush()

    suggestion.payload_json = {
        **(suggestion.payload_json or {}),
        "last_apply_worker_command_id": worker_command_id,
        "last_repair_application_id": application.application_id,
        "last_apply_validated_at": now.isoformat(),
        "last_apply_validated_by": actor.actor,
        "last_apply_approval_id": approval.approval_id,
        "last_apply_dry_run_id": dry_run.dry_run_id,
    }
    if suggestion.status == "approved":
        suggestion.status = "dry_run_ready"

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_suggestion_apply_validated",
        resource_type="repair_suggestion",
        resource_id=suggestion.suggestion_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "case_id": suggestion.case_id,
            "approval_id": approval.approval_id,
            "dry_run_id": dry_run.dry_run_id,
            "worker_command_id": worker_command_id,
            "repair_application_id": application.application_id,
            "change_count": len(patch_preview),
            "applied": False,
            "next_action": "adapter_apply_or_manual_patch",
        },
    )
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_application_patch_previewed",
        resource_type="repair_application",
        resource_id=application.application_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "case_id": suggestion.case_id,
            "suggestion_id": suggestion.suggestion_id,
            "approval_id": approval.approval_id,
            "dry_run_id": dry_run.dry_run_id,
            "worker_command_id": worker_command_id,
            "patch_preview_count": len(patch_preview),
            "applied": False,
        },
    )
    return {
        "processed_runs": 1,
        "apply_status": "validated",
        "application_status": application.status,
        "applied": False,
        "next_action": "adapter_apply_or_manual_patch",
        "repair_application_id": application.application_id,
        "repair_suggestion_id": suggestion.suggestion_id,
        "repair_suggestion_status": suggestion.status,
        "approval_id": approval.approval_id,
        "dry_run_id": dry_run.dry_run_id,
        "worker_command_id": worker_command_id,
        "change_count": len(patch_preview),
    }


def _build_repair_application_patch_preview(suggestion: RepairSuggestion) -> list[dict[str, Any]]:
    """根据当前记录和输入参数生成修复申请补丁预览，供后续校验、导出、回写或执行使用。"""
    preview: list[dict[str, Any]] = []
    applicability = _repair_application_applicability(suggestion.type)
    for index, change in enumerate(suggestion.proposed_changes_json or [], start=1):
        preview.append(
            {
                "index": index,
                "operation": "preview",
                "target": change.get("target") or f"change:{index}",
                "change": change.get("change"),
                "reason": change.get("reason"),
                "suggestion_type": suggestion.type,
                "applicability": applicability,
            }
        )
    return preview


def _repair_application_applicability(suggestion_type: str) -> str:
    """根据修复申请目标和状态判断能否继续生成草稿或代码变更。"""
    if suggestion_type in {"bdd_update", "assertion_update", "wait_strategy_update"}:
        return "executable_spec_patch_preview"
    if suggestion_type == "data_update":
        return "data_bundle_patch_preview"
    if suggestion_type == "env_update":
        return "env_profile_patch_preview"
    if suggestion_type == "sandbox_helper_update":
        return "executor_helper_patch_preview"
    return "manual_review_only"


@dataclass(frozen=True)
class GeneratedRepairSuggestion:
    repair_suggestion: RepairSuggestionRead
    source_classification_id: str | None
    source_review_id: str | None

    def command_result(self) -> dict[str, Any]:
        """把生成过程转换为 worker command 可持久化的结果摘要。"""
        return {
            "processed_runs": 1,
            "repair_suggestion_id": self.repair_suggestion.suggestion_id,
            "repair_suggestion_type": self.repair_suggestion.type,
            "repair_suggestion_risk": self.repair_suggestion.risk,
            "repair_suggestion_dry_run_allowed": self.repair_suggestion.dry_run_allowed,
            "repair_suggestion_analysis_source": (self.repair_suggestion.analysis or {}).get("source"),
            "repair_suggestion_analysis_model": (self.repair_suggestion.analysis or {}).get("model"),
            "source_classification_id": self.source_classification_id,
            "source_review_id": self.source_review_id,
        }


def generate_repair_suggestion_for_run(
    session: Session,
    run_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
) -> GeneratedRepairSuggestion:
    """根据失败分类、断言复核和运行上下文生成修复建议。"""
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    bind_session_tenant(session, run.tenant_id)

    classification = _latest_failure_classification(session, run_id)
    review = _latest_assertion_review(session, run_id)
    payload = _build_repair_payload(run, classification, review, settings)
    suggestion = create_repair_suggestion(session, run_id, payload, actor)

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="repair_suggestion_generated",
        resource_type="execution_run",
        resource_id=run.run_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "repair_suggestion_id": suggestion.suggestion_id,
            "type": suggestion.type,
            "risk": suggestion.risk,
            "dry_run_allowed": suggestion.dry_run_allowed,
            "analysis_source": suggestion.analysis.get("source"),
            "analysis_model": suggestion.analysis.get("model"),
            "source_classification_id": classification.classification_id if classification is not None else None,
            "source_review_id": review.review_id if review is not None else None,
        },
    )

    return GeneratedRepairSuggestion(
        repair_suggestion=suggestion,
        source_classification_id=classification.classification_id if classification is not None else None,
        source_review_id=review.review_id if review is not None else None,
    )


def _latest_failure_classification(session: Session, run_id: str) -> FailureClassification | None:
    """读取指定 run 最新的失败分类结果。"""
    return session.scalar(
        select(FailureClassification)
        .where(FailureClassification.run_id == run_id)
        .order_by(FailureClassification.created_at.desc(), FailureClassification.classification_id.desc())
    )


def _latest_assertion_review(session: Session, run_id: str) -> AssertionReview | None:
    """读取指定 run 最新的断言复核结果。"""
    return session.scalar(
        select(AssertionReview)
        .where(AssertionReview.run_id == run_id)
        .order_by(AssertionReview.created_at.desc(), AssertionReview.review_id.desc())
    )


def _build_repair_payload(
    run: ExecutionRun,
    classification: FailureClassification | None,
    review: AssertionReview | None,
    settings: Settings | None,
) -> RepairSuggestionCreate:
    """根据当前记录和输入参数生成修复，供后续校验、导出、回写或执行使用。"""
    if classification is None:
        return RepairSuggestionCreate(
            run_id=run.run_id,
            case_id=run.case_id,
            classification_id=None,
            type="no_auto_fix",
            summary="没有可用的失败分类，暂不生成自动修复方案。",
            proposed_changes=[
                RepairSuggestionChange(
                    target="failure classification",
                    change="先完成失败分类或重新运行结果治理生成。",
                    reason="修复建议需要明确失败类别和证据引用。",
                )
            ],
            risk="low",
            requires_review=True,
            dry_run_allowed=False,
            status="review_required",
            analysis={
                "mode": "rule",
                "source": "rule_engine",
                "prompt_version": "rule-taxonomy-v1",
                "model": None,
            },
        )

    llm_payload = _llm_repair_payload(run, classification, review, settings)
    if llm_payload is not None:
        return llm_payload

    category = classification.primary_category
    context = _review_context(review)
    if category == "locator_issue":
        return _payload(
            run,
            classification,
            suggestion_type="bdd_update",
            risk="low",
            dry_run_allowed=True,
            summary="疑似页面结构或控件定位变化，建议收紧 BDD 步骤中的目标控件描述。",
            target="BDD step / locator hint",
            change="将相关点击、输入或校验步骤改写为包含稳定文本、角色、业务含义或测试标识的描述。",
            reason=f"失败分类为 locator_issue。{context}",
        )
    if category == "assertion_issue":
        return _payload(
            run,
            classification,
            suggestion_type="assertion_update",
            risk="low",
            dry_run_allowed=True,
            summary="疑似断言不可判定或过于脆弱，建议调整断言与证据要求。",
            target="test assertion",
            change="把断言改为可由 JUnit、截图或结构化响应稳定验证的条件，并补齐 required_evidence。",
            reason=f"失败分类为 assertion_issue。{context}",
        )
    if category == "test_case_issue":
        return _payload(
            run,
            classification,
            suggestion_type="bdd_update",
            risk="low",
            dry_run_allowed=True,
            summary="测试步骤或预期结果与当前契约不一致，建议修正用例定义。",
            target="test case / BDD step",
            change="调整步骤、请求参数或预期结果，使用例与被测 API 或单元契约保持一致。",
            reason=f"失败分类为 test_case_issue。{context}",
        )
    if category == "test_data_issue":
        return _payload(
            run,
            classification,
            suggestion_type="data_update",
            risk="medium",
            dry_run_allowed=True,
            summary="疑似测试数据缺失或状态不满足，建议更新数据包准备策略。",
            target="data bundle",
            change="补充账号、fixture 或种子数据的健康检查，并在执行前验证数据状态。",
            reason=f"失败分类为 test_data_issue。{context}",
        )
    if category == "environment_issue":
        return _payload(
            run,
            classification,
            suggestion_type="env_update",
            risk="medium",
            dry_run_allowed=False,
            summary="疑似测试环境或外部依赖异常，建议更新环境健康检查。",
            target="env profile",
            change="增加环境可用性、依赖服务和 base_url 的前置健康检查。",
            reason=f"失败分类为 environment_issue。{context}",
        )
    if category == "flaky_timing_issue":
        return _payload(
            run,
            classification,
            suggestion_type="wait_strategy_update",
            risk="low",
            dry_run_allowed=True,
            summary="疑似等待条件或异步加载导致不稳定，建议改为显式等待业务状态。",
            target="BDD wait strategy",
            change="在关键动作后加入可观察状态的显式等待，例如页面跳转、元素可用或接口完成。",
            reason=f"失败分类为 flaky_timing_issue。{context}",
        )
    if category == "permission_issue":
        return _payload(
            run,
            classification,
            suggestion_type="no_auto_fix",
            risk="high",
            dry_run_allowed=False,
            summary="失败涉及权限或策略限制，不建议自动修复。",
            target="manual review",
            change="由具备权限的审核人确认测试账号、环境策略和审批边界。",
            reason=f"失败分类为 permission_issue。{context}",
        )
    if category == "product_bug":
        return _payload(
            run,
            classification,
            suggestion_type="no_auto_fix",
            risk="medium",
            dry_run_allowed=False,
            summary="失败可能是产品缺陷，不应通过自动修改用例掩盖。",
            target="defect triage",
            change="保留失败证据并进入缺陷/需求侧人工确认。",
            reason=f"失败分类为 product_bug。{context}",
        )
    if category == "executor_issue":
        return _payload(
            run,
            classification,
            suggestion_type="sandbox_helper_update",
            risk="medium",
            dry_run_allowed=False,
            summary="疑似执行器或证据采集链路问题，建议增强执行前检查和日志采集。",
            target="executor helper",
            change="补充执行器依赖、浏览器启动、artifact 写入路径和 JUnit 输出的预检。",
            reason=f"失败分类为 executor_issue。{context}",
        )
    if category == "model_tool_issue":
        return _payload(
            run,
            classification,
            suggestion_type="no_auto_fix",
            risk="medium",
            dry_run_allowed=False,
            summary="疑似模型或工具输出问题，建议人工复核提示词、工具调用和 schema 校验。",
            target="model/tool contract",
            change="检查模型输出、工具返回和 JSON schema 错误，不自动修改测试资产。",
            reason=f"失败分类为 model_tool_issue。{context}",
        )
    return _payload(
        run,
        classification,
        suggestion_type="no_auto_fix",
        risk="low",
        dry_run_allowed=False,
        summary="当前证据不足，暂不建议自动修复。",
        target="triage evidence",
        change="补充 JUnit、截图、日志或人工分诊结论后再生成修复建议。",
        reason=f"失败分类为 {category}，置信度为 {classification.confidence:.2f}。{context}",
    )


def _payload(
    run: ExecutionRun,
    classification: FailureClassification,
    *,
    suggestion_type: str,
    risk: str,
    dry_run_allowed: bool,
    requires_review: bool = True,
    summary: str,
    target: str,
    change: str,
    reason: str,
    analysis: dict[str, Any] | None = None,
) -> RepairSuggestionCreate:
    """生成修复建议 payload，包含风险、目标、步骤和证据引用。"""
    if risk in {"high", "critical"}:
        dry_run_allowed = False
    return RepairSuggestionCreate(
        run_id=run.run_id,
        case_id=run.case_id,
        classification_id=classification.classification_id,
        type=suggestion_type,
        summary=summary,
        proposed_changes=[
            RepairSuggestionChange(
                target=target,
                change=change,
                reason=reason,
            )
        ],
        risk=risk,
        requires_review=requires_review,
        dry_run_allowed=dry_run_allowed,
        status="review_required",
        analysis=analysis
        or {
            "mode": "rule",
            "source": "rule_engine",
            "prompt_version": "rule-taxonomy-v1",
            "model": None,
        },
    )


def _llm_repair_payload(
    run: ExecutionRun,
    classification: FailureClassification,
    review: AssertionReview | None,
    settings: Settings | None,
) -> RepairSuggestionCreate | None:
    """调用 LLM 生成修复建议，并在失败时回退到规则建议。"""
    config = result_analysis.resolve_analysis_llm_config(settings)
    if config is None:
        return None

    failure_messages = _review_failure_messages(review)
    messages = [
        {
            "role": "system",
            "content": "\n".join(
                [
                    "You draft repair suggestions for a test platform.",
                    "Return JSON only.",
                    "Choose exactly one type from:",
                    "bdd_update, assertion_update, data_update, env_update, wait_strategy_update, sandbox_helper_update, no_auto_fix.",
                    "Keep no_auto_fix for cases that should go to human triage instead of automatic change proposals.",
                    "Risk must be one of low, medium, high, critical.",
                    "If risk is high or critical, dry_run_allowed must be false.",
                    "Return 1 to 3 proposed_changes items with target, change, and reason.",
                ]
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "run": {
                        "run_id": run.run_id,
                        "trace_id": run.trace_id,
                        "case_id": run.case_id,
                        "case_version": run.case_version,
                        "executor": run.executor,
                        "status": run.status,
                        "failure_count": run.failure_count,
                    },
                    "classification": {
                        "classification_id": classification.classification_id,
                        "primary_category": classification.primary_category,
                        "confidence": classification.confidence,
                        "requires_human_review": classification.requires_human_review,
                        "rationale": classification.rationale,
                        "evidence_refs": classification.evidence_refs_json,
                    },
                    "review": {
                        "review_id": review.review_id if review is not None else None,
                        "status": review.status if review is not None else None,
                        "evidence_gaps": review.evidence_gaps_json if review is not None else [],
                        "assertions": list(review.assertions_json or [])[:10] if review is not None else [],
                        "failure_messages": failure_messages[:10],
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
        },
    ]

    try:
        raw = result_analysis.call_openai_compatible_chat_completion_json(config, messages=messages)
    except Exception:
        return None

    suggestion_type = _normalize_repair_type(raw.get("type") or raw.get("suggestion_type"))
    summary = str(raw.get("summary") or "").strip()
    risk = _normalize_risk(raw.get("risk"))
    dry_run_allowed = raw.get("dry_run_allowed")
    rationale = str(raw.get("rationale") or "").strip()
    confidence = _coerce_confidence(raw.get("confidence"))
    proposed_changes = _coerce_repair_changes(raw.get("proposed_changes"))

    if (
        suggestion_type is None
        or not summary
        or not rationale
        or confidence is None
        or confidence < 0.55
        or risk is None
        or not isinstance(dry_run_allowed, bool)
        or not proposed_changes
    ):
        return None

    allowed_types = CATEGORY_TO_ALLOWED_TYPES.get(classification.primary_category, {"no_auto_fix"})
    if suggestion_type not in ALLOWED_REPAIR_TYPES or suggestion_type not in allowed_types:
        return None

    if risk in {"high", "critical"}:
        dry_run_allowed = False

    target = str(proposed_changes[0].target)
    change = str(proposed_changes[0].change)
    reason = str(proposed_changes[0].reason or rationale)
    analysis = {
        "mode": "llm",
        "source": config.source,
        "model": config.model,
        "prompt_version": "repair-suggestion-v1",
        "confidence": confidence,
    }
    return _payload(
        run,
        classification,
        suggestion_type=suggestion_type,
        risk=risk,
        dry_run_allowed=dry_run_allowed,
        summary=summary,
        target=target,
        change=change,
        reason=reason,
        analysis=analysis,
    )


def _normalize_repair_type(value: Any) -> str | None:
    """把修复类型统一到平台契约允许的字段、枚举和默认值范围内。"""
    if not isinstance(value, str):
        return None
    suggestion_type = value.strip()
    return suggestion_type if suggestion_type in ALLOWED_REPAIR_TYPES else None


def _normalize_risk(value: Any) -> str | None:
    """把风险统一到平台契约允许的字段、枚举和默认值范围内。"""
    if not isinstance(value, str):
        return None
    risk = value.strip()
    return risk if risk in {"low", "medium", "high", "critical"} else None


def _coerce_confidence(value: Any) -> float | None:
    """把模型置信度限制在 0 到 1 之间，非法输入时使用保守默认值。"""
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= confidence <= 1.0:
        return confidence
    return None


def _coerce_repair_changes(value: Any) -> list[RepairSuggestionChange]:
    """把模型或规则输出的修复变更规范化为列表，过滤无法应用的条目。"""
    if not isinstance(value, list):
        return []
    changes: list[RepairSuggestionChange] = []
    for item in value[:3]:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target") or "").strip()
        change = str(item.get("change") or "").strip()
        reason = item.get("reason")
        if target and change:
            changes.append(
                RepairSuggestionChange(
                    target=target,
                    change=change,
                    reason=str(reason).strip() if isinstance(reason, str) and reason.strip() else None,
                )
            )
    return changes


def _review_failure_messages(review: AssertionReview | None) -> list[str]:
    """从断言复核中提取失败消息，供修复建议描述原因。"""
    if review is None:
        return []
    messages: list[str] = []
    for assertion in list(review.assertions_json or [])[:4]:
        if not isinstance(assertion, dict):
            continue
        message = assertion.get("message")
        if message:
            messages.append(str(message))
    return messages


def _review_context(review: AssertionReview | None) -> str:
    """汇总断言复核上下文，提供给 LLM 或规则修复建议使用。"""
    if review is None:
        return "没有可用的断言复核记录。"
    messages = []
    for assertion in list(review.assertions_json or [])[:2]:
        message = assertion.get("message") if isinstance(assertion, dict) else None
        if message:
            messages.append(str(message))
    if messages:
        return "断言复核信息：" + "；".join(messages)
    if review.evidence_gaps_json:
        return "证据缺口：" + "；".join(str(item) for item in list(review.evidence_gaps_json)[:2])
    return f"断言复核状态为 {review.status}。"
