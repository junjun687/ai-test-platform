"""CI gate evaluation, reporting, and status publishing services."""

from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    CiGateCheckRead,
    CiGateEvaluationRead,
    CiStatusPayloadRead,
    ExecutionRunBatchCreateSkip,
)
from ai_test_platform.application.code_repair import CodeRepairProviderError, publish_commit_status
from ai_test_platform.application.redaction import redact_sensitive_data
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.audit import AuditEvent
from ai_test_platform.infrastructure.db.models.ci import CiCdIntegration, CiGateEvaluation
from ai_test_platform.infrastructure.db.models.code import CodeRepository
from ai_test_platform.infrastructure.db.models.execution import ExecutionBatch, ExecutionRun, ExecutionRunArtifact
from ai_test_platform.infrastructure.db.models.governance import ApprovalRequest
from ai_test_platform.infrastructure.db.models.test_case import FunctionalTestCase
from ai_test_platform.infrastructure.storage.artifacts import sync_artifact_path
from ai_test_platform.settings import Settings


@dataclass(frozen=True)
class _CiRunDetail:
    run: ExecutionRun
    artifacts: list[ExecutionRunArtifact]


@dataclass(frozen=True)
class _CiBatchDetail:
    batch_id: str
    trace_id: str
    suite_id: str
    skipped: list[ExecutionRunBatchCreateSkip]
    run_details: list[_CiRunDetail]


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def _session_settings(session: Session) -> Settings | None:
    settings = session.info.get("settings")
    return settings if isinstance(settings, Settings) else None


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
    event = AuditEvent(
        event_id=_make_id("AUDIT"),
        trace_id=trace_id,
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details_json=redact_sensitive_data(details),
        redacted=redacted,
    )
    session.add(event)
    return event


def serialize_ci_gate_evaluation(evaluation: CiGateEvaluation) -> CiGateEvaluationRead:
    """把数据库中的CI 门禁评估记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return CiGateEvaluationRead(
        evaluation_id=evaluation.evaluation_id,
        integration_id=evaluation.integration_id,
        batch_id=evaluation.batch_id,
        trace_id=evaluation.trace_id,
        status=evaluation.status,
        evaluated_by=evaluation.evaluated_by,
        checks=evaluation.checks_json,
        summary=evaluation.summary_json,
        gates=evaluation.gates_json,
        reporting=evaluation.reporting_json,
        writeback=evaluation.writeback_json,
        evaluated_at=evaluation.evaluated_at,
    )


def maybe_auto_publish_ci_gate_for_batch(
    session: Session,
    batch: ExecutionBatch,
    *,
    actor: ActorContext,
) -> CiGateEvaluationRead | None:
    """当执行批次进入终态时按配置自动发布 CI 门禁结果。"""
    session.flush()
    integration_id = _execution_batch_ci_integration_id(batch)
    if not integration_id:
        return None
    if _ci_batch_commit_sha(batch) is None:
        return None
    runs = _load_execution_batch_runs(session, batch)
    if any(str(run.status) in {"queued", "running", "cancel_requested"} for run in runs):
        return None
    existing = session.scalar(
        select(CiGateEvaluation)
        .where(
            CiGateEvaluation.integration_id == integration_id,
            CiGateEvaluation.batch_id == batch.batch_id,
        )
        .order_by(CiGateEvaluation.created_at.desc(), CiGateEvaluation.id.desc())
    )
    if existing is not None:
        if existing.writeback_json:
            return serialize_ci_gate_evaluation(existing)
        evaluation = existing
    else:
        evaluation = evaluate_ci_gate_for_batch(session, integration_id, batch.batch_id, actor)
    return publish_ci_gate_evaluation(session, evaluation.evaluation_id, actor=actor)


def maybe_auto_publish_ci_gate_for_run(
    session: Session,
    run: ExecutionRun,
    *,
    actor: ActorContext,
) -> CiGateEvaluationRead | None:
    """当单个 run 结束后检查所属批次是否可自动发布 CI 门禁。"""
    batch = _load_execution_batch_for_run(session, run.run_id)
    if batch is None:
        batch_batch_id = str((run.metrics_json or {}).get("batch_id") or "").strip()
        if not batch_batch_id:
            return None
        batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == batch_batch_id))
        if batch is None:
            return None
    return maybe_auto_publish_ci_gate_for_batch(session, batch, actor=actor)


def evaluate_ci_gate_for_batch(
    session: Session,
    integration_id: str,
    batch_id: str,
    actor: ActorContext,
) -> CiGateEvaluationRead:
    """汇总运行、风险、审批和证据数据评估CI 门禁批次，产出可持久化的结论。"""

    integration = _load_ci_cd_integration(session, integration_id)
    detail = _load_ci_batch_detail(session, batch_id)
    gates = dict(integration.gates_json or {})
    reporting = dict(integration.reporting_json or {})
    run_statuses = [str(item.run.status) for item in detail.run_details]
    active_statuses = {"queued", "running", "cancel_requested"}
    failed_statuses = {"failed", "error", "blocked"}
    terminal_statuses = {"passed", "failed", "error", "blocked", "cancelled", "skipped"}
    failure_count = sum(int(item.run.failure_count or 0) for item in detail.run_details)
    artifact_types_by_run = {
        item.run.run_id: {artifact.artifact_type for artifact in item.artifacts}
        for item in detail.run_details
    }

    checks: list[CiGateCheckRead] = []
    checks.append(_ci_gate_check(
        "batch_has_runs",
        "passed" if detail.run_details else "failed",
        "batch has execution runs" if detail.run_details else "batch has no execution runs",
        {"run_count": len(detail.run_details), "skipped_count": len(detail.skipped)},
    ))
    checks.append(_ci_gate_check(
        "batch_finished",
        "blocked" if any(status_value in active_statuses for status_value in run_statuses) else "passed",
        "all runs are terminal" if set(run_statuses) <= terminal_statuses else "batch still has active runs",
        {"statuses": run_statuses},
    ))

    if gates.get("block_on_failure", True):
        failed_run_ids = [
            item.run.run_id
            for item in detail.run_details
            if str(item.run.status) in failed_statuses
        ]
        checks.append(_ci_gate_check(
            "block_on_failure",
            "failed" if failed_run_ids else "passed",
            "failed/error/blocked runs found" if failed_run_ids else "no failed/error/blocked runs",
            {"failed_run_ids": failed_run_ids},
        ))

    raw_max_failure_count = gates.get("max_failure_count", 0)
    max_failure_count, max_failure_count_valid = _ci_int_field(raw_max_failure_count, 0)
    if max_failure_count_valid:
        checks.append(_ci_gate_check(
            "max_failure_count",
            "failed" if failure_count > max_failure_count else "passed",
            f"failure_count={failure_count}, max={max_failure_count}",
            {"failure_count": failure_count, "max_failure_count": max_failure_count},
        ))
    else:
        checks.append(_ci_gate_check(
            "max_failure_count",
            "blocked",
            f"invalid max_failure_count={raw_max_failure_count!r}",
            {
                "failure_count": failure_count,
                "max_failure_count": max_failure_count,
                "raw_value": raw_max_failure_count,
            },
        ))

    if not bool(gates.get("allow_skipped_specs", False)):
        checks.append(_ci_gate_check(
            "no_skipped_specs",
            "failed" if detail.skipped else "passed",
            "skipped specs found" if detail.skipped else "no skipped specs",
            {"skipped": [item.model_dump(mode="json") for item in detail.skipped]},
        ))

    missing_artifact_checks = _ci_required_artifact_checks(reporting, detail.run_details, artifact_types_by_run)
    checks.extend(missing_artifact_checks)

    if gates.get("require_approval_for_high_risk", False):
        missing_approval_run_ids = _ci_high_risk_runs_without_approval(session, detail.run_details)
        checks.append(_ci_gate_check(
            "high_risk_approval",
            "blocked" if missing_approval_run_ids else "passed",
            "high risk runs require approval" if missing_approval_run_ids else "no high risk approval gaps",
            {"run_ids": missing_approval_run_ids},
        ))

    status_value = _ci_overall_gate_status(checks)
    summary = {
        "run_count": len(detail.run_details),
        "skipped_count": len(detail.skipped),
        "passed_count": sum(1 for status_value in run_statuses if status_value == "passed"),
        "failed_count": sum(1 for status_value in run_statuses if status_value in failed_statuses),
        "cancelled_count": sum(1 for status_value in run_statuses if status_value == "cancelled"),
        "active_count": sum(1 for status_value in run_statuses if status_value in active_statuses),
        "failure_count": failure_count,
        "suite_id": detail.suite_id,
        "integration_suite_id": integration.suite_id,
    }
    evaluation = CiGateEvaluation(
        evaluation_id=_make_id("GATE"),
        integration_id=integration.integration_id,
        batch_id=detail.batch_id,
        trace_id=detail.trace_id,
        status=status_value,
        evaluated_by=actor.actor,
        evaluated_at=utcnow(),
        checks_json=[check.model_dump(mode="json") for check in checks],
        summary_json=summary,
        gates_json=gates,
        reporting_json=reporting,
    )
    session.add(evaluation)
    session.flush()
    read = serialize_ci_gate_evaluation(evaluation)
    _record_audit_event(
        session,
        trace_id=detail.trace_id,
        actor=actor.actor,
        action="ci_gate_evaluated",
        resource_type="ci_gate_evaluation",
        resource_id=evaluation.evaluation_id,
        outcome=AuditOutcome.SUCCESS if status_value == "passed" else AuditOutcome.FAILED,
        details=read.model_dump(mode="json"),
    )
    _record_audit_event(
        session,
        trace_id=detail.trace_id,
        actor=actor.actor,
        action="ci_gate_evaluated_for_batch",
        resource_type="execution_batch",
        resource_id=detail.batch_id,
        outcome=AuditOutcome.SUCCESS if status_value == "passed" else AuditOutcome.FAILED,
        details={
            "evaluation_id": evaluation.evaluation_id,
            "integration_id": integration.integration_id,
            "status": status_value,
            "summary": summary,
        },
    )
    return read


def publish_ci_gate_evaluation(
    session: Session,
    evaluation_id: str,
    *,
    details_url: str | None = None,
    actor: ActorContext | None = None,
) -> CiGateEvaluationRead:
    """把CI 门禁评估发布到平台记录或外部集成，并保留回写状态供追踪。"""
    evaluation = _load_ci_gate_evaluation(session, evaluation_id)
    integration = _load_ci_cd_integration(session, evaluation.integration_id)
    batch = _load_execution_batch_record(session, evaluation.batch_id)
    settings = _session_settings(session)
    if settings is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="application settings are not configured")

    actor_context = actor or ActorContext(actor="system:ci_gate_publish", roles=())
    status_payload = build_ci_status_payload(session, evaluation_id, details_url=details_url)
    reporting = dict(integration.reporting_json or {})
    repository_id = (status_payload.repository_id or integration.repository_id or "").strip()
    status_context = (status_payload.status_context or integration.status_context or "ai-test-platform/gate").strip() or "ai-test-platform/gate"
    commit_sha = _ci_batch_commit_sha(batch)
    published_at = utcnow().isoformat()

    writeback: dict[str, Any]
    if not bool(reporting.get("status_check", False)):
        writeback = {
            "published": False,
            "status": "skipped",
            "reason": "status_check_disabled",
            "evaluation_id": evaluation.evaluation_id,
            "integration_id": evaluation.integration_id,
            "batch_id": evaluation.batch_id,
            "gate_status": evaluation.status,
            "repository_id": repository_id or None,
            "commit_sha": commit_sha,
            "context": status_context,
            "target_url": details_url,
            "published_at": published_at,
        }
        outcome = AuditOutcome.SUCCESS
        action = "ci_gate_status_publish_skipped"
    elif not repository_id:
        writeback = {
            "published": False,
            "status": "failed",
            "reason": "missing_repository_id",
            "evaluation_id": evaluation.evaluation_id,
            "integration_id": evaluation.integration_id,
            "batch_id": evaluation.batch_id,
            "gate_status": evaluation.status,
            "commit_sha": commit_sha,
            "context": status_context,
            "target_url": details_url,
            "published_at": published_at,
        }
        outcome = AuditOutcome.FAILED
        action = "ci_gate_status_publish_failed"
    elif not commit_sha:
        writeback = {
            "published": False,
            "status": "failed",
            "reason": "missing_commit_sha",
            "evaluation_id": evaluation.evaluation_id,
            "integration_id": evaluation.integration_id,
            "batch_id": evaluation.batch_id,
            "gate_status": evaluation.status,
            "repository_id": repository_id,
            "context": status_context,
            "target_url": details_url,
            "published_at": published_at,
        }
        outcome = AuditOutcome.FAILED
        action = "ci_gate_status_publish_failed"
    else:
        repository = _load_code_repository(session, repository_id)
        try:
            status_record = publish_commit_status(
                settings=settings,
                repository=repository,
                commit_sha=commit_sha,
                gate_status=evaluation.status,
                context=status_context,
                description=status_payload.summary,
                target_url=details_url,
                metadata={
                    "evaluation_id": evaluation.evaluation_id,
                    "integration_id": evaluation.integration_id,
                    "batch_id": evaluation.batch_id,
                    "details_url": details_url,
                },
            )
        except CodeRepairProviderError as exc:
            writeback = {
                "published": False,
                "status": "failed",
                "reason": str(exc),
                "evaluation_id": evaluation.evaluation_id,
                "integration_id": evaluation.integration_id,
                "batch_id": evaluation.batch_id,
                "gate_status": evaluation.status,
                "repository_id": repository_id,
                "commit_sha": commit_sha,
                "context": status_context,
                "target_url": details_url,
                "published_at": published_at,
            }
            outcome = AuditOutcome.FAILED
            action = "ci_gate_status_publish_failed"
        else:
            writeback = {
                "published": True,
                "status": "published",
                "evaluation_id": evaluation.evaluation_id,
                "integration_id": evaluation.integration_id,
                "batch_id": evaluation.batch_id,
                "gate_status": evaluation.status,
                "provider": status_record.provider,
                "provider_state": status_record.provider_state,
                "repository_id": status_record.repository_id,
                "commit_sha": status_record.commit_sha,
                "context": status_record.context,
                "description": status_record.description,
                "target_url": status_record.target_url,
                "request": status_record.request,
                "response": status_record.response,
                "metadata": {
                    **status_record.metadata,
                    "details_url": details_url,
                },
                "published_at": published_at,
            }
            outcome = AuditOutcome.SUCCESS
            action = "ci_gate_status_published"

    evaluation.writeback_json = writeback
    session.flush()
    _record_audit_event(
        session,
        trace_id=evaluation.trace_id,
        actor=actor_context.actor,
        action=action,
        resource_type="ci_gate_evaluation",
        resource_id=evaluation.evaluation_id,
        outcome=outcome,
        details=writeback,
    )
    _record_audit_event(
        session,
        trace_id=evaluation.trace_id,
        actor=actor_context.actor,
        action="ci_gate_status_publish_recorded",
        resource_type="execution_batch",
        resource_id=evaluation.batch_id,
        outcome=outcome,
        details={
            "evaluation_id": evaluation.evaluation_id,
            "integration_id": evaluation.integration_id,
            "gate_status": evaluation.status,
            "repository_id": repository_id or None,
            "commit_sha": commit_sha,
            "published": bool(writeback.get("published")),
            "status": writeback.get("status"),
        },
    )
    return serialize_ci_gate_evaluation(evaluation)


def list_ci_gate_evaluations(
    session: Session,
    *,
    integration_id: str | None = None,
    batch_id: str | None = None,
    status_value: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[CiGateEvaluationRead]:
    """按筛选条件和分页参数查询CI 门禁评估列表，返回给 API 层或前端列表页使用。"""
    query = select(CiGateEvaluation)
    if integration_id is not None:
        query = query.where(CiGateEvaluation.integration_id == integration_id)
    if batch_id is not None:
        query = query.where(CiGateEvaluation.batch_id == batch_id)
    if status_value is not None:
        query = query.where(CiGateEvaluation.status == status_value)
    query = query.order_by(CiGateEvaluation.created_at.desc(), CiGateEvaluation.id.desc()).offset(max(0, offset)).limit(limit)
    return [serialize_ci_gate_evaluation(evaluation) for evaluation in session.scalars(query)]


def get_ci_gate_evaluation(session: Session, evaluation_id: str) -> CiGateEvaluationRead:
    """按标识读取CI 门禁评估记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_ci_gate_evaluation(_load_ci_gate_evaluation(session, evaluation_id))


def build_ci_status_payload(
    session: Session,
    evaluation_id: str,
    *,
    details_url: str | None = None,
) -> CiStatusPayloadRead:
    """根据当前记录和输入参数生成CI 状态，供后续校验、导出、回写或执行使用。"""
    evaluation = _load_ci_gate_evaluation(session, evaluation_id)
    integration = session.scalar(select(CiCdIntegration).where(CiCdIntegration.integration_id == evaluation.integration_id))
    provider = integration.provider if integration is not None else "manual"
    repository_id = integration.repository_id if integration is not None else None
    status_context = (integration.status_context if integration is not None else None) or "ai-test-platform/gate"
    status_value = str(evaluation.status)
    state, conclusion = _ci_provider_state(provider, status_value)
    title = f"AI Test Gate {status_value}"
    summary = _ci_status_summary(evaluation)
    return CiStatusPayloadRead(
        evaluation_id=evaluation.evaluation_id,
        integration_id=evaluation.integration_id,
        repository_id=repository_id,
        status_context=status_context,
        provider=provider,
        status=status_value,
        state=state,
        conclusion=conclusion,
        title=title,
        summary=summary,
        details_url=details_url,
        payload=_ci_provider_payload(
            provider=provider,
            state=state,
            conclusion=conclusion,
            title=title,
            summary=summary,
            details_url=details_url,
            status_context=status_context,
            evaluation=serialize_ci_gate_evaluation(evaluation).model_dump(mode="json"),
        ),
    )


def build_ci_gate_evaluation_report_file(
    session: Session,
    evaluation_id: str,
    settings: Settings,
    *,
    report_format: str = "html",
    details_url: str | None = None,
) -> Path:
    """根据当前记录和输入参数生成CI 门禁评估报告文件，供后续校验、导出、回写或执行使用。"""
    evaluation = _load_ci_gate_evaluation(session, evaluation_id)
    read = serialize_ci_gate_evaluation(evaluation)
    status_payload = build_ci_status_payload(session, evaluation_id, details_url=details_url)
    report_root = Path(settings.artifact_root).expanduser().resolve() / "ci-gate-evaluations" / evaluation_id
    report_root.mkdir(parents=True, exist_ok=True)
    if report_format == "json":
        path = report_root / "gate-report.json"
        path.write_text(
            json.dumps(
                {
                    "evaluation": read.model_dump(mode="json"),
                    "status_payload": status_payload.model_dump(mode="json"),
                },
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        sync_artifact_path(settings, path)
        return path
    if report_format != "html":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"unsupported report format {report_format!r}")

    check_rows = "\n".join(
        "<tr>"
        f"<td>{escape(check.name)}</td>"
        f"<td>{escape(str(check.status))}</td>"
        f"<td>{escape(check.reason)}</td>"
        f"<td><pre>{escape(json.dumps(check.details, ensure_ascii=False, default=str))}</pre></td>"
        "</tr>"
        for check in read.checks
    )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>CI Gate {escape(read.evaluation_id)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 24px; color: #1f2933; }}
    h1 {{ font-size: 22px; margin-bottom: 4px; }}
    .status {{ display: inline-block; padding: 4px 10px; border-radius: 999px; background: #eef2f6; font-weight: 700; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #e5e7eb; padding: 8px; text-align: left; vertical-align: top; }}
    pre {{ white-space: pre-wrap; margin: 0; font-size: 12px; }}
  </style>
</head>
<body>
  <h1>CI Gate {escape(read.evaluation_id)}</h1>
  <p><span class="status">{escape(str(read.status))}</span></p>
  <p>Integration: {escape(read.integration_id)} · Batch: {escape(read.batch_id)} · Evaluated by: {escape(read.evaluated_by)}</p>
  <h2>Summary</h2>
  <pre>{escape(json.dumps(read.summary, ensure_ascii=False, indent=2, default=str))}</pre>
  <h2>Writeback</h2>
  <pre>{escape(json.dumps(read.writeback, ensure_ascii=False, indent=2, default=str))}</pre>
  <h2>Checks</h2>
  <table>
    <thead><tr><th>Name</th><th>Status</th><th>Reason</th><th>Details</th></tr></thead>
    <tbody>{check_rows}</tbody>
  </table>
  <h2>Status Payload</h2>
  <pre>{escape(json.dumps(status_payload.model_dump(mode="json"), ensure_ascii=False, indent=2, default=str))}</pre>
</body>
</html>
"""
    path = report_root / "gate-report.html"
    path.write_text(html, encoding="utf-8")
    sync_artifact_path(settings, path)
    return path


def _execution_batch_ci_context(batch: ExecutionBatch) -> dict[str, Any]:
    payload = dict(batch.payload_json or {})
    ci_context = payload.get("ci_context")
    return ci_context if isinstance(ci_context, dict) else {}


def _execution_batch_ci_integration_id(batch: ExecutionBatch) -> str | None:
    summary = dict(batch.summary_json or {})
    for key in ("ci_integration_id",):
        value = summary.get(key)
        if value:
            text = str(value).strip()
            if text:
                return text
    ci_context = _execution_batch_ci_context(batch)
    for key in ("ci_integration_id",):
        value = ci_context.get(key)
        if value:
            text = str(value).strip()
            if text:
                return text
    return None


def _ci_batch_commit_sha(batch: ExecutionBatch) -> str | None:
    payload = dict(batch.payload_json or {})
    for key in ("commit_sha", "head_sha", "sha"):
        value = payload.get(key)
        if value:
            text = str(value).strip()
            if text:
                return text
    ci_context = payload.get("ci_context")
    if isinstance(ci_context, dict):
        for key in ("commit_sha", "head_sha", "sha"):
            value = ci_context.get(key)
            if value:
                text = str(value).strip()
                if text:
                    return text
    return None


def _ci_status_summary(evaluation: CiGateEvaluation) -> str:
    summary = dict(evaluation.summary_json or {})
    return (
        f"status={evaluation.status}; "
        f"runs={summary.get('run_count', 0)}; "
        f"failed={summary.get('failed_count', 0)}; "
        f"active={summary.get('active_count', 0)}; "
        f"skipped={summary.get('skipped_count', 0)}"
    )


def _ci_provider_state(provider: str, status_value: str) -> tuple[str, str]:
    if status_value == "passed":
        return "success", "success"
    if status_value == "failed":
        return "failure", "failure"
    if status_value == "blocked":
        return "pending", "action_required"
    return "error", "neutral"


def _ci_provider_payload(
    *,
    provider: str,
    state: str,
    conclusion: str,
    title: str,
    summary: str,
    details_url: str | None,
    status_context: str,
    evaluation: dict[str, Any],
) -> dict[str, Any]:
    if provider == "github_actions":
        return {
            "status_api": {
                "state": state,
                "context": status_context,
                "description": summary[:140],
                "target_url": details_url,
            },
            "checks_api": {
                "name": "AI Test Platform Gate",
                "status": "completed" if state in {"success", "failure", "error"} else "in_progress",
                "conclusion": conclusion if conclusion != "action_required" else "neutral",
                "details_url": details_url,
                "output": {
                    "title": title,
                    "summary": summary,
                },
            },
            "evaluation": evaluation,
        }
    if provider == "jenkins":
        result = {"success": "SUCCESS", "failure": "FAILURE", "pending": "ABORTED", "error": "UNSTABLE"}.get(state, "UNSTABLE")
        return {
            "result": result,
            "description": summary,
            "url": details_url,
            "context": status_context,
            "evaluation": evaluation,
        }
    return {
        "state": state,
        "conclusion": conclusion,
        "summary": summary,
        "details_url": details_url,
        "context": status_context,
        "evaluation": evaluation,
    }


def _ci_gate_check(name: str, status_value: str, reason: str, details: dict[str, Any]) -> CiGateCheckRead:
    return CiGateCheckRead(name=name, status=status_value, reason=reason, details=details)


def _ci_int_field(value: Any, default: int) -> tuple[int, bool]:
    if isinstance(value, bool):
        return default, False
    if isinstance(value, int):
        return value, True
    if isinstance(value, str):
        try:
            return int(value.strip()), True
        except ValueError:
            return default, False
    return default, False


def _ci_overall_gate_status(checks: list[CiGateCheckRead]) -> str:
    statuses = {check.status for check in checks}
    if "failed" in statuses:
        return "failed"
    if "blocked" in statuses:
        return "blocked"
    if "inconclusive" in statuses:
        return "inconclusive"
    return "passed"


def _ci_required_artifact_checks(
    reporting: dict[str, Any],
    run_details: list[_CiRunDetail],
    artifact_types_by_run: dict[str, set[str]],
) -> list[CiGateCheckRead]:
    required: list[tuple[str, str]] = []
    if reporting.get("junit_artifact", False):
        required.append(("junit_xml", "junit_artifact"))
    if reporting.get("html_report", False):
        required.append(("html_report", "html_report"))
    if reporting.get("evidence_manifest", False):
        required.append(("evidence_manifest", "evidence_manifest"))
    checks: list[CiGateCheckRead] = []
    for artifact_type, check_name in required:
        missing_run_ids = [
            item.run.run_id
            for item in run_details
            if str(item.run.status) in {"passed", "failed", "error"} and artifact_type not in artifact_types_by_run.get(item.run.run_id, set())
        ]
        checks.append(_ci_gate_check(
            f"required_{check_name}",
            "failed" if missing_run_ids else "passed",
            f"missing {artifact_type} artifacts" if missing_run_ids else f"all completed runs have {artifact_type}",
            {"artifact_type": artifact_type, "missing_run_ids": missing_run_ids},
        ))
    return checks


def _ci_high_risk_runs_without_approval(
    session: Session,
    run_details: list[_CiRunDetail],
) -> list[str]:
    missing: list[str] = []
    for item in run_details:
        run = item.run
        if not run.functional_case_id:
            continue
        functional_case = session.scalar(
            select(FunctionalTestCase).where(
                FunctionalTestCase.functional_case_id == run.functional_case_id,
                FunctionalTestCase.version == run.functional_case_version,
            )
        )
        if functional_case is None or functional_case.risk_level not in {"high", "critical"}:
            continue
        approved = session.scalar(
            select(ApprovalRequest.id).where(
                ApprovalRequest.resource_type == "execution_run",
                ApprovalRequest.resource_id == run.run_id,
                ApprovalRequest.status == "approved",
            )
        )
        if approved is None:
            missing.append(run.run_id)
    return missing


def _load_ci_batch_detail(session: Session, batch_id: str) -> _CiBatchDetail:
    batch = _load_execution_batch_record(session, batch_id)
    run_details: list[_CiRunDetail] = []
    for run in _load_execution_batch_runs(session, batch):
        artifacts = list(
            session.scalars(
                select(ExecutionRunArtifact)
                .where(ExecutionRunArtifact.run_id == run.run_id)
                .order_by(ExecutionRunArtifact.created_at.asc(), ExecutionRunArtifact.id.asc())
            )
        )
        run_details.append(_CiRunDetail(run=run, artifacts=artifacts))
    return _CiBatchDetail(
        batch_id=batch.batch_id,
        trace_id=batch.trace_id,
        suite_id=batch.suite_id,
        skipped=[ExecutionRunBatchCreateSkip(**item) for item in batch.skipped_json],
        run_details=run_details,
    )


def _load_execution_batch_record(session: Session, batch_id: str) -> ExecutionBatch:
    batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == batch_id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution batch {batch_id!r} not found")
    return batch


def _load_execution_batch_runs(session: Session, batch: ExecutionBatch) -> list[ExecutionRun]:
    run_ids = list(batch.run_ids_json or [])
    if not run_ids:
        return []
    runs = list(session.scalars(select(ExecutionRun).where(ExecutionRun.run_id.in_(run_ids))))
    by_id = {run.run_id: run for run in runs}
    return [by_id[run_id] for run_id in run_ids if run_id in by_id]


def _load_execution_batch_for_run(session: Session, run_id: str) -> ExecutionBatch | None:
    query = select(ExecutionBatch).order_by(ExecutionBatch.created_at.desc(), ExecutionBatch.batch_id.desc())
    for batch in session.scalars(query):
        if run_id in (batch.run_ids_json or []):
            return batch
    return None


def _load_ci_cd_integration(session: Session, integration_id: str) -> CiCdIntegration:
    integration = session.scalar(select(CiCdIntegration).where(CiCdIntegration.integration_id == integration_id))
    if integration is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"CI/CD integration {integration_id!r} not found")
    return integration


def _load_ci_gate_evaluation(session: Session, evaluation_id: str) -> CiGateEvaluation:
    evaluation = session.scalar(select(CiGateEvaluation).where(CiGateEvaluation.evaluation_id == evaluation_id))
    if evaluation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"CI gate evaluation {evaluation_id!r} not found")
    return evaluation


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
