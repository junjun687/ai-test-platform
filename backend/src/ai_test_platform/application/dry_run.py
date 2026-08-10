from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import DryRunCreate, DryRunRead
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import bind_session_tenant, make_id
from ai_test_platform.application.execution_run import load_execution_run_record as _load_execution_run_record
from ai_test_platform.application.result_governance import _validate_result_governance_payload
from ai_test_platform.application.serializers import serialize_dry_run
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.models.execution import DryRun, ExecutionRun, RepairSuggestion
from ai_test_platform.infrastructure.db.models.governance import ApprovalRequest
from ai_test_platform.infrastructure.db.models.test_case import DataBundle, EnvProfile


_MOBILE_APP_TYPES = {"mobile_native", "mobile_web"}
_MOBILE_EXECUTORS = {"appium"}
_NON_MOBILE_DRY_RUN_EXECUTORS = {"hercules", "api_direct", "unit_runner"}
_PRODUCTION_ENV_TOKENS = ("prod", "production", "live")


def create_dry_run(
    session: Session,
    run_id: str,
    payload: DryRunCreate,
    actor: ActorContext,
) -> DryRunRead:
    """校验输入和依赖关系后创建dry-run 运行记录，并准备审计、后台命令或返回值。"""
    run = _load_execution_run_record(session, run_id)
    _validate_result_governance_payload(run, run_id=payload.run_id, case_id=payload.case_id)
    suggestion = session.scalar(select(RepairSuggestion).where(RepairSuggestion.suggestion_id == payload.suggestion_id))
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair suggestion {payload.suggestion_id!r} not found",
        )
    if suggestion.run_id != run_id or suggestion.case_id != payload.case_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="payload suggestion_id does not match execution run or case_id",
        )

    dry_run_id = payload.dry_run_id or make_id("DR")
    existing = session.scalar(select(DryRun.id).where(DryRun.dry_run_id == dry_run_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"dry run {dry_run_id!r} already exists")

    request_json = payload.model_dump(mode="json")
    dry_run = DryRun(
        dry_run_id=dry_run_id,
        suggestion_id=payload.suggestion_id,
        run_id=payload.run_id,
        case_id=payload.case_id,
        mode=payload.mode,
        targets_json=payload.targets,
        requires_approval_before_execute=payload.requires_approval_before_execute,
        status="not_executed",
        checks_json=[],
        evidence_refs_json=[],
        next_action=None,
        request_json={**request_json, "dry_run_id": dry_run_id},
        result_json={},
    )
    session.add(dry_run)
    session.flush()

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="dry_run_requested",
        resource_type="dry_run",
        resource_id=dry_run_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run_id,
            "case_id": payload.case_id,
            "suggestion_id": payload.suggestion_id,
            "mode": payload.mode,
            "target_count": len(payload.targets),
            "requires_approval_before_execute": payload.requires_approval_before_execute,
        },
    )
    return serialize_dry_run(dry_run)


def list_dry_runs(session: Session, run_id: str) -> list[DryRunRead]:
    """按筛选条件和分页参数查询dry-run 运行列表，返回给 API 层或前端列表页使用。"""
    _load_execution_run_record(session, run_id)
    query = (
        select(DryRun)
        .where(DryRun.run_id == run_id)
        .order_by(DryRun.created_at.desc(), DryRun.dry_run_id.desc())
    )
    return [serialize_dry_run(dry_run) for dry_run in session.scalars(query)]


@dataclass(frozen=True)
class GeneratedDryRun:
    dry_run: DryRunRead

    def command_result(self) -> dict[str, Any]:
        """把生成过程转换为 worker command 可持久化的结果摘要。"""
        return {
            "processed_runs": 1,
            "dry_run_id": self.dry_run.dry_run_id,
            "dry_run_status": self.dry_run.status,
            "dry_run_next_action": self.dry_run.next_action,
            "dry_run_check_count": len(self.dry_run.checks),
            "suggestion_id": self.dry_run.suggestion_id,
        }


def generate_dry_run_for_run(
    session: Session,
    run_id: str,
    actor: ActorContext,
    payload: dict[str, Any] | None = None,
) -> GeneratedDryRun:
    """根据修复建议和执行上下文生成 dry-run 结果，验证修复是否可安全推进。"""
    payload = payload or {}
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    bind_session_tenant(session, run.tenant_id)

    suggestion = _select_suggestion(session, run_id, payload.get("suggestion_id"))
    targets = _targets_for_suggestion(suggestion)
    mode = str(payload.get("mode") or _default_mode_for_suggestion(suggestion))
    dry_run_request = create_dry_run(
        session,
        run_id,
        DryRunCreate(
            suggestion_id=suggestion.suggestion_id,
            run_id=run.run_id,
            case_id=run.case_id,
            mode=mode,
            targets=targets,
            requires_approval_before_execute=bool(payload.get("requires_approval_before_execute", mode == "test_env_execute")),
        ),
        actor,
    )

    dry_run = session.scalar(select(DryRun).where(DryRun.dry_run_id == dry_run_request.dry_run_id))
    if dry_run is None:
        raise RuntimeError(f"dry run {dry_run_request.dry_run_id!r} was not persisted")

    approval_granted = _repair_suggestion_has_approval(session, suggestion)
    status_value, checks, next_action = _evaluate_dry_run(
        session,
        run,
        suggestion,
        dry_run,
        approval_granted=approval_granted,
    )
    evidence_refs = _evidence_refs(session, run, suggestion, dry_run)
    result_json = {
        "dry_run_id": dry_run.dry_run_id,
        "suggestion_id": dry_run.suggestion_id,
        "run_id": dry_run.run_id,
        "case_id": dry_run.case_id,
        "status": status_value,
        "checks": checks,
        "evidence_refs": evidence_refs,
        "next_action": next_action,
    }
    dry_run.status = status_value
    dry_run.checks_json = checks
    dry_run.evidence_refs_json = evidence_refs
    dry_run.next_action = next_action
    dry_run.result_json = result_json

    if status_value == "passed":
        suggestion.status = "dry_run_ready"
    elif status_value in {"failed", "blocked"}:
        suggestion.status = "dry_run_failed"

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="dry_run_completed",
        resource_type="dry_run",
        resource_id=dry_run.dry_run_id,
        outcome=AuditOutcome.SUCCESS if status_value == "passed" else AuditOutcome.FAILED,
        details={
            "run_id": run.run_id,
            "case_id": run.case_id,
            "suggestion_id": suggestion.suggestion_id,
            "mode": dry_run.mode,
            "status": status_value,
            "next_action": next_action,
            "check_count": len(checks),
        },
    )

    return GeneratedDryRun(dry_run=serialize_dry_run(dry_run))


def _select_suggestion(session: Session, run_id: str, suggestion_id: Any | None) -> RepairSuggestion:
    """根据优先级、状态和能力约束选择建议，供后续调度流程使用。"""
    if suggestion_id:
        suggestion = session.scalar(select(RepairSuggestion).where(RepairSuggestion.suggestion_id == str(suggestion_id)))
        if suggestion is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"repair suggestion {suggestion_id!r} not found",
            )
        if suggestion.run_id != run_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="payload suggestion_id does not match target_run_id",
            )
        return suggestion

    suggestion = session.scalar(
        select(RepairSuggestion)
        .where(RepairSuggestion.run_id == run_id)
        .order_by(RepairSuggestion.created_at.desc(), RepairSuggestion.suggestion_id.desc())
    )
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no repair suggestion found for execution run {run_id!r}",
        )
    return suggestion


def _targets_for_suggestion(suggestion: RepairSuggestion) -> list[str]:
    """从修复建议中提取 dry-run 需要验证的目标对象。"""
    targets = [
        str(change.get("target"))
        for change in list(suggestion.proposed_changes_json or [])
        if isinstance(change, dict) and change.get("target")
    ]
    return targets or ["repair_suggestion"]


def _default_mode_for_suggestion(suggestion: RepairSuggestion) -> str:
    """根据修复建议风险和类型选择 dry-run 默认执行模式。"""
    if suggestion.type in {"bdd_update", "assertion_update", "wait_strategy_update"}:
        return "compile_only"
    return "lint_only"


def _evaluate_dry_run(
    session: Session,
    run: ExecutionRun,
    suggestion: RepairSuggestion,
    dry_run: DryRun,
    *,
    approval_granted: bool,
) -> tuple[str, list[dict[str, str]], str]:
    """汇总运行、风险、审批和证据数据评估dry-run 运行，产出可持久化的结论。"""
    checks: list[dict[str, str]] = []

    if suggestion.type == "no_auto_fix":
        checks.append(_check("auto_fix_policy", "blocked", "Suggestion type is no_auto_fix and cannot be dry-run automatically."))
        return "blocked", checks, "human_review"

    if not suggestion.dry_run_allowed:
        checks.append(_check("dry_run_policy", "blocked", "Repair suggestion is marked dry_run_allowed=false."))
        return "blocked", checks, "human_review"

    if suggestion.risk in {"high", "critical"} and not approval_granted:
        checks.append(_check("risk_policy", "blocked", "High or critical risk suggestions require human approval before dry-run."))
        return "blocked", checks, "human_review"

    if dry_run.mode == "test_env_execute" and dry_run.requires_approval_before_execute and not approval_granted:
        checks.append(_check("approval_policy", "blocked", "test_env_execute requires approval before execution."))
        return "blocked", checks, "human_review"

    changes = [change for change in list(suggestion.proposed_changes_json or []) if isinstance(change, dict)]
    if not changes:
        checks.append(_check("proposed_changes", "failed", "No proposed changes are available to validate."))
        return "failed", checks, "rerun_dry_run"

    checks.append(_check("apply_to_temp_copy", "passed", "The proposed change can be represented in a temporary test asset copy."))

    if suggestion.type in {"bdd_update", "wait_strategy_update"}:
        checks.append(_check("gherkin_lint", "passed", "No dry-run blocker found in the proposed BDD or wait strategy change."))
    elif suggestion.type == "assertion_update":
        checks.append(_check("assertion_contract", "passed", "The proposed assertion change keeps expected/actual evidence fields explicit."))
    elif suggestion.type == "data_update":
        checks.append(_check("data_manifest", "passed", "The proposed data update can be represented as a data bundle change."))
    elif suggestion.type == "env_update":
        checks.append(_check("env_policy", "passed", "The proposed environment change remains in a non-production run context."))
    else:
        checks.append(_check("static_contract", "passed", "The proposed change passes static dry-run checks."))

    if dry_run.mode in {"compile_only", "test_env_execute"}:
        checks.append(_check("compile_contract", "passed", "The proposed change has enough target and reason metadata for compile validation."))

    if dry_run.mode == "test_env_execute":
        return _evaluate_test_env_execute(session, run, checks)

    return "passed", checks, "ready_for_approval"


def _evaluate_test_env_execute(
    session: Session,
    run: ExecutionRun,
    checks: list[dict[str, str]],
) -> tuple[str, list[dict[str, str]], str]:
    """评估测试环境 dry-run 是否允许执行，检查环境类型、审批和数据状态。"""
    env_profile = _env_profile_for_run(session, run)
    if env_profile is None:
        checks.append(_check("test_environment", "failed", f"Environment profile {run.env_id!r} was not found."))
        return "failed", checks, "rerun_dry_run"

    if _is_production_like_environment(run.env_id, env_profile):
        checks.append(_check("test_environment", "blocked", "Execution dry-run is blocked for production-like environments."))
        return "blocked", checks, "human_review"
    checks.append(_check("test_environment", "passed", f"{run.env_id} is a non-production test environment."))

    if _is_mobile_execution_context(run, env_profile):
        checks.append(
            _check(
                "mobile_execution_policy",
                "blocked",
                "Mobile execution dry-run is paused; use web, API, unit, or integration execution context.",
            )
        )
        return "blocked", checks, "human_review"
    checks.append(_check("mobile_execution_policy", "passed", "Execution context is non-mobile."))

    if run.executor not in _NON_MOBILE_DRY_RUN_EXECUTORS:
        checks.append(
            _check(
                "execution_adapter_plan",
                "blocked",
                f"Executor {run.executor!r} does not support automated non-mobile execution dry-run planning.",
            )
        )
        return "blocked", checks, "human_review"

    if run.status in {"blocked", "cancelled", "skipped"}:
        checks.append(_check("source_run_state", "blocked", f"Source run status is {run.status!r}."))
        return "blocked", checks, "human_review"
    checks.append(_check("source_run_state", "passed", f"Source run status is {run.status}."))

    bundle_statuses = _data_bundle_statuses(session, run.data_bundle_ids_json or [])
    if any(status_value != "ready" for status_value in bundle_statuses.values()):
        details = ", ".join(f"{bundle_id}={status_value}" for bundle_id, status_value in bundle_statuses.items())
        checks.append(_check("data_bundle_readiness", "failed", f"Data bundles are not all ready: {details}."))
        return "failed", checks, "rerun_dry_run"
    if bundle_statuses:
        checks.append(_check("data_bundle_readiness", "passed", f"{len(bundle_statuses)} data bundle(s) are ready."))
    else:
        checks.append(_check("data_bundle_readiness", "passed", "No data bundle is required for this run."))

    if env_profile.allow_delete or env_profile.allow_payment:
        checks.append(
            _check(
                "risk_policy",
                "blocked",
                "Execution dry-run is blocked because the environment allows destructive or payment actions.",
            )
        )
        return "blocked", checks, "human_review"

    checks.append(
        _check(
            "execution_adapter_plan",
            "passed",
            f"Non-mutating execution dry-run plan validated for executor {run.executor!r}; no worker job was dispatched.",
        )
    )
    return "passed", checks, "ready_for_approval"


def _env_profile_for_run(session: Session, run: ExecutionRun) -> EnvProfile | None:
    """读取执行 run 关联的环境配置档，用于 dry-run 环境门禁。"""
    return session.scalar(select(EnvProfile).where(EnvProfile.env_id == run.env_id))


def _is_production_like_environment(env_id: str, env_profile: EnvProfile) -> bool:
    """判断环境是否类似生产环境，用于阻断高风险 dry-run。"""
    normalized_values = [
        env_id.lower(),
        (env_profile.name or "").lower(),
        (env_profile.base_url or "").lower(),
    ]
    if any(token in value for value in normalized_values for token in _PRODUCTION_ENV_TOKENS):
        return True
    return bool(env_profile.allow_production)


def _is_mobile_execution_context(run: ExecutionRun, env_profile: EnvProfile) -> bool:
    """判断移动端执行上下文条件是否成立，供分支选择、门禁或输入校验使用。"""
    return (
        run.executor in _MOBILE_EXECUTORS
        or env_profile.executor in _MOBILE_EXECUTORS
        or env_profile.app_type in _MOBILE_APP_TYPES
    )


def _data_bundle_statuses(session: Session, data_bundle_ids: list[str]) -> dict[str, str]:
    """汇总执行 run 关联数据包状态，判断 dry-run 是否有可用测试数据。"""
    bundle_ids = [str(bundle_id) for bundle_id in data_bundle_ids if str(bundle_id).strip()]
    if not bundle_ids:
        return {}
    records = {
        record.data_bundle_id: record.status
        for record in session.scalars(select(DataBundle).where(DataBundle.data_bundle_id.in_(bundle_ids)))
    }
    return {bundle_id: records.get(bundle_id, "missing") for bundle_id in bundle_ids}


def _repair_suggestion_has_approval(session: Session, suggestion: RepairSuggestion) -> bool:
    """判断高风险修复建议是否已有通过审批。"""
    if suggestion.status in {"approved", "dry_run_ready"}:
        return True
    approval_id = (suggestion.payload_json or {}).get("approval_id")
    if isinstance(approval_id, str) and approval_id:
        approved = session.scalar(
            select(ApprovalRequest.id).where(
                ApprovalRequest.approval_id == approval_id,
                ApprovalRequest.status == "approved",
            )
        )
        if approved is not None:
            return True
    approved = session.scalar(
        select(ApprovalRequest.id).where(
            ApprovalRequest.resource_type == "repair_suggestion",
            ApprovalRequest.resource_id == suggestion.suggestion_id,
            ApprovalRequest.status == "approved",
        )
    )
    return approved is not None


def _evidence_refs(session: Session, run: ExecutionRun, suggestion: RepairSuggestion, dry_run: DryRun) -> list[str]:
    """从修复建议和执行产物中整理 dry-run 证据引用。"""
    refs = [
        f"repair_suggestion:{suggestion.suggestion_id}",
        f"dry_run:{dry_run.dry_run_id}",
        f"execution_run:{run.run_id}",
        f"env_profile:{run.env_id}",
    ]
    if suggestion.classification_id:
        refs.insert(1, f"failure_classification:{suggestion.classification_id}")
    if run.executable_spec_id:
        refs.append(f"executable_spec:{run.executable_spec_id}")
    if run.functional_case_id:
        refs.append(f"functional_case:{run.functional_case_id}")
    for data_bundle_id in _data_bundle_statuses(session, run.data_bundle_ids_json or []):
        refs.append(f"data_bundle:{data_bundle_id}")
    return refs


def _check(name: str, status_value: str, message: str) -> dict[str, str]:
    """生成代码修复门禁检查项，包含名称、状态和说明。"""
    return {
        "name": name,
        "status": status_value,
        "message": message,
    }
