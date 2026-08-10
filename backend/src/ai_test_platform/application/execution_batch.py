"""Execution batch application services."""

from __future__ import annotations

import json
from collections.abc import Callable
from html import escape
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    ExecutionBatchDetailRead,
    ExecutionBatchRead,
    ExecutionBatchRetryRequest,
    ExecutionBatchRunDetailRead,
    ExecutionRunArtifactRead,
    ExecutionRunBatchCreateRequest,
    ExecutionRunBatchCreateResult,
    ExecutionRunBatchCreateSkip,
    ExecutionRunRead,
    WorkerCommandRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.ci_gate import _execution_batch_ci_context, maybe_auto_publish_ci_gate_for_batch
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionBatch, ExecutionRun, ExecutionRunArtifact, JobQueue, WorkerCommand
from ai_test_platform.infrastructure.storage.artifacts import sync_artifact_path
from ai_test_platform.settings import Settings


SerializeExecutionRun = Callable[[ExecutionRun], ExecutionRunRead]
SerializeExecutionArtifact = Callable[[ExecutionRunArtifact], ExecutionRunArtifactRead]
SerializeWorkerCommand = Callable[[WorkerCommand], WorkerCommandRead]


def _apply_pagination(query: Any, *, offset: int = 0, limit: int = 100) -> Any:
    if offset:
        query = query.offset(max(offset, 0))
    return query.limit(limit)


def _execution_batch_live_status(
    batch: ExecutionBatch,
    runs: list[ExecutionRun],
    worker_command: WorkerCommand | None,
) -> str:
    """整理执行批次 live 状态上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    if worker_command is not None and worker_command.status in {"queued", "running", "cancel_requested"}:
        return worker_command.status
    statuses = {str(run.status) for run in runs}
    if any(str(run.status) == ExecutionStatus.RUNNING.value and (run.metrics_json or {}).get("cancel_requested") for run in runs):
        return "cancel_requested"
    if ExecutionStatus.RUNNING.value in statuses:
        return "running"
    if ExecutionStatus.QUEUED.value in statuses:
        return "queued"
    if not runs:
        return "completed" if batch.skipped_json else batch.status
    if statuses <= {ExecutionStatus.PASSED.value}:
        return "passed"
    if statuses & {ExecutionStatus.FAILED.value, ExecutionStatus.ERROR.value}:
        return "failed"
    if statuses <= {ExecutionStatus.CANCELLED.value}:
        return "cancelled"
    if statuses & {ExecutionStatus.BLOCKED.value}:
        return "blocked"
    if statuses & {ExecutionStatus.CANCELLED.value}:
        return "cancelled"
    return "completed"


def _load_execution_batch_runs(session: Session, batch: ExecutionBatch) -> list[ExecutionRun]:
    """从数据库、配置或文件中加载执行批次运行，并把缺失情况转换成调用方可处理的结果。"""
    run_ids = list(batch.run_ids_json or [])
    if not run_ids:
        return []
    runs = list(session.scalars(select(ExecutionRun).where(ExecutionRun.run_id.in_(run_ids))))
    by_id = {run.run_id: run for run in runs}
    return [by_id[run_id] for run_id in run_ids if run_id in by_id]


def _load_execution_batch_worker_command(session: Session, batch: ExecutionBatch) -> WorkerCommand | None:
    """从数据库、配置或文件中加载执行批次后台命令，并把缺失情况转换成调用方可处理的结果。"""
    if not batch.worker_command_id:
        return None
    return session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == batch.worker_command_id))


def serialize_execution_batch(
    batch: ExecutionBatch,
    *,
    runs: list[ExecutionRun],
    worker_command: WorkerCommand | None,
) -> ExecutionBatchRead:
    """把数据库中的执行批次记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ExecutionBatchRead(
        batch_id=batch.batch_id,
        trace_id=batch.trace_id,
        suite_id=batch.suite_id,
        status=_execution_batch_live_status(batch, runs, worker_command),
        source=batch.source,
        requested_by=batch.requested_by,
        worker_command_id=batch.worker_command_id,
        requested_spec_ids=batch.requested_spec_ids_json,
        run_ids=batch.run_ids_json,
        skipped=[ExecutionRunBatchCreateSkip(**item) for item in batch.skipped_json],
        summary=batch.summary_json,
        created_at=batch.created_at,
        updated_at=batch.updated_at,
    )


def serialize_execution_batch_detail_core(
    session: Session,
    batch: ExecutionBatch,
    *,
    serialize_execution_run: SerializeExecutionRun,
    serialize_execution_artifact: SerializeExecutionArtifact,
    serialize_worker_command: SerializeWorkerCommand,
) -> ExecutionBatchDetailRead:
    """把数据库中的执行批次 detail记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    runs = _load_execution_batch_runs(session, batch)
    worker_command = _load_execution_batch_worker_command(session, batch)
    base = serialize_execution_batch(batch, runs=runs, worker_command=worker_command)
    run_details: list[ExecutionBatchRunDetailRead] = []
    for run in runs:
        artifacts = list(
            session.scalars(
                select(ExecutionRunArtifact)
                .where(ExecutionRunArtifact.run_id == run.run_id)
                .order_by(ExecutionRunArtifact.created_at.asc(), ExecutionRunArtifact.id.asc())
            )
        )
        run_details.append(
            ExecutionBatchRunDetailRead(
                run=serialize_execution_run(run),
                artifacts=[serialize_execution_artifact(artifact) for artifact in artifacts],
            )
        )

    return ExecutionBatchDetailRead(
        **base.model_dump(),
        worker_command=serialize_worker_command(worker_command) if worker_command is not None else None,
        run_details=run_details,
    )


def load_execution_batch_record(session: Session, batch_id: str) -> ExecutionBatch:
    """从数据库、配置或文件中加载执行批次，并把缺失情况转换成调用方可处理的结果。"""
    batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == batch_id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution batch {batch_id!r} not found")
    return batch


def load_execution_batch_for_run(session: Session, run_id: str) -> ExecutionBatch | None:
    """从数据库、配置或文件中加载执行批次运行，并把缺失情况转换成调用方可处理的结果。"""
    query = select(ExecutionBatch).order_by(ExecutionBatch.created_at.desc(), ExecutionBatch.batch_id.desc())
    for batch in session.scalars(query):
        if run_id in (batch.run_ids_json or []):
            return batch
    return None


def attach_worker_command_to_execution_batch_core(
    session: Session,
    batch_id: str,
    command: WorkerCommandRead,
    *,
    find_queued_job_for_run: Callable[[Session, str], JobQueue | None],
) -> ExecutionBatchRead:
    """把 worker 命令 ID 写回执行批次，便于前端轮询批次调度状态。"""
    batch = load_execution_batch_record(session, batch_id)
    batch.worker_command_id = command.command_id
    batch.status = command.status
    batch.summary_json = {
        **batch.summary_json,
        "worker_command_id": command.command_id,
        "worker_status": command.status,
        "worker_id": command.worker_id,
        "max_jobs": command.max_jobs,
    }
    runs = _load_execution_batch_runs(session, batch)
    for run in runs:
        job = find_queued_job_for_run(session, run.run_id)
        if job is None:
            continue
        job.worker_command_id = job.worker_command_id or command.command_id
        record_audit_event(
            session,
            trace_id=run.trace_id,
            actor=command.requested_by,
            action="job_queue_worker_command_attached",
            resource_type="job_queue",
            resource_id=job.job_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "run_id": run.run_id,
                "batch_id": batch_id,
                "worker_command_id": command.command_id,
                "worker_id": command.worker_id,
            },
        )
    worker_command = _load_execution_batch_worker_command(session, batch)
    return serialize_execution_batch(batch, runs=runs, worker_command=worker_command)


def list_execution_batches(
    session: Session,
    *,
    status_value: str | None = None,
    suite_id: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[ExecutionBatchRead]:
    """按筛选条件和分页参数查询执行批次列表，返回给 API 层或前端列表页使用。"""
    query = select(ExecutionBatch)
    if suite_id is not None:
        query = query.where(ExecutionBatch.suite_id == suite_id)
    query = query.order_by(ExecutionBatch.created_at.desc(), ExecutionBatch.batch_id.desc())
    if status_value is None:
        batches = list(session.scalars(_apply_pagination(query, offset=offset, limit=limit)))
    else:
        batches = list(session.scalars(query))
    results: list[ExecutionBatchRead] = []
    matched = 0
    for batch in batches:
        runs = _load_execution_batch_runs(session, batch)
        worker_command = _load_execution_batch_worker_command(session, batch)
        read = serialize_execution_batch(batch, runs=runs, worker_command=worker_command)
        if status_value is not None:
            if read.status != status_value:
                continue
            if matched < offset:
                matched += 1
                continue
            matched += 1
            if len(results) >= limit:
                break
        results.append(read)
    return results


def get_execution_batch_detail_core(
    session: Session,
    batch_id: str,
    *,
    serialize_execution_run: SerializeExecutionRun,
    serialize_execution_artifact: SerializeExecutionArtifact,
    serialize_worker_command: SerializeWorkerCommand,
) -> ExecutionBatchDetailRead:
    """按标识读取执行批次 detail记录；缺失时保持调用方约定的错误或空值语义。"""
    batch = load_execution_batch_record(session, batch_id)
    return serialize_execution_batch_detail_core(
        session,
        batch,
        serialize_execution_run=serialize_execution_run,
        serialize_execution_artifact=serialize_execution_artifact,
        serialize_worker_command=serialize_worker_command,
    )


def cancel_execution_batch_core(
    session: Session,
    batch_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
    *,
    find_queued_job_for_run: Callable[[Session, str], JobQueue | None],
    find_active_job_for_run: Callable[[Session, str], JobQueue | None],
    request_execution_run_cancel: Callable[..., str | None],
    serialize_execution_run: SerializeExecutionRun,
    serialize_execution_artifact: SerializeExecutionArtifact,
    serialize_worker_command: SerializeWorkerCommand,
) -> ExecutionBatchDetailRead:
    """写入或读取执行批次取消信号，并让 worker 在安全检查点停止后续动作。"""
    batch = load_execution_batch_record(session, batch_id)
    runs = _load_execution_batch_runs(session, batch)
    worker_command = _load_execution_batch_worker_command(session, batch)
    now = utcnow()
    cancelled_run_ids: list[str] = []
    cancelled_job_ids: list[str] = []
    cancel_requested_run_ids: list[str] = []
    cancel_requested_job_ids: list[str] = []
    cancellation_files: list[str] = []

    for run in runs:
        if str(run.status) == ExecutionStatus.QUEUED.value:
            job = find_queued_job_for_run(session, run.run_id)
            if job is not None:
                job.status = "cancelled"
                job.last_error = f"cancelled by execution batch {batch_id}"
                if worker_command is not None:
                    job.worker_command_id = job.worker_command_id or worker_command.command_id
                cancelled_job_ids.append(job.job_id)
                record_audit_event(
                    session,
                    trace_id=run.trace_id,
                    actor=actor.actor,
                    action="job_queue_cancelled",
                    resource_type="job_queue",
                    resource_id=job.job_id,
                    outcome=AuditOutcome.SUCCESS,
                    details={
                        "run_id": run.run_id,
                        "batch_id": batch_id,
                        "worker_command_id": job.worker_command_id,
                        "reason": f"execution batch {batch_id} cancelled",
                    },
                )
            run.status = ExecutionStatus.CANCELLED
            run.finished_at = now
            run.metrics_json = {
                **run.metrics_json,
                "batch_cancelled_at": now.isoformat(),
                "cancelled_by": actor.actor,
                "cancelled_batch_id": batch_id,
            }
            cancelled_run_ids.append(run.run_id)
            continue

        if str(run.status) == ExecutionStatus.RUNNING.value:
            job = find_active_job_for_run(session, run.run_id)
            if job is not None:
                job.status = "cancel_requested"
                job.last_error = f"cancel requested by execution batch {batch_id}"
                if worker_command is not None:
                    job.worker_command_id = job.worker_command_id or worker_command.command_id
                cancel_requested_job_ids.append(job.job_id)
                record_audit_event(
                    session,
                    trace_id=run.trace_id,
                    actor=actor.actor,
                    action="job_queue_cancel_requested",
                    resource_type="job_queue",
                    resource_id=job.job_id,
                    outcome=AuditOutcome.SUCCESS,
                    details={
                        "run_id": run.run_id,
                        "batch_id": batch_id,
                        "worker_command_id": job.worker_command_id,
                        "reason": f"execution batch {batch_id} cancelled",
                    },
                )
            cancellation_file = request_execution_run_cancel(
                run,
                actor=actor,
                now=now,
                reason=f"execution batch {batch_id} cancelled",
                settings=settings,
                batch_id=batch_id,
            )
            if cancellation_file:
                cancellation_files.append(cancellation_file)
            cancel_requested_run_ids.append(run.run_id)

    if worker_command is not None and worker_command.status == "queued":
        worker_command.status = "cancelled"
        worker_command.finished_at = now
        worker_command.result_json = {
            **(worker_command.result_json or {}),
            "cancelled": True,
            "cancelled_batch_id": batch_id,
            "cancelled_run_ids": cancelled_run_ids,
        }
    elif worker_command is not None and worker_command.status == "running" and cancel_requested_run_ids:
        worker_command.status = "cancel_requested"
        worker_command.result_json = {
            **(worker_command.result_json or {}),
            "cancel_requested": True,
            "cancel_requested_at": now.isoformat(),
            "cancel_requested_by": actor.actor,
            "cancel_requested_batch_id": batch_id,
            "cancel_requested_run_ids": cancel_requested_run_ids,
        }

    batch.status = (
        "cancel_requested"
        if cancel_requested_run_ids
        else ("cancelled" if cancelled_run_ids else _execution_batch_live_status(batch, runs, worker_command))
    )
    batch.summary_json = {
        **batch.summary_json,
        "cancelled_run_ids": cancelled_run_ids,
        "cancelled_job_ids": cancelled_job_ids,
        "cancel_requested_run_ids": cancel_requested_run_ids,
        "cancel_requested_job_ids": cancel_requested_job_ids,
        "cancellation_files": cancellation_files,
        "cancelled_at": now.isoformat(),
        "cancelled_by": actor.actor,
    }

    record_audit_event(
        session,
        trace_id=batch.trace_id,
        actor=actor.actor,
        action="execution_batch_cancel_requested" if cancel_requested_run_ids else "execution_batch_cancelled",
        resource_type="execution_batch",
        resource_id=batch.batch_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "cancelled_run_ids": cancelled_run_ids,
            "cancelled_job_ids": cancelled_job_ids,
            "cancel_requested_run_ids": cancel_requested_run_ids,
            "cancel_requested_job_ids": cancel_requested_job_ids,
            "worker_command_id": batch.worker_command_id,
        },
    )
    maybe_auto_publish_ci_gate_for_batch(session, batch, actor=actor)
    return serialize_execution_batch_detail_core(
        session,
        batch,
        serialize_execution_run=serialize_execution_run,
        serialize_execution_artifact=serialize_execution_artifact,
        serialize_worker_command=serialize_worker_command,
    )


def retry_execution_batch_core(
    session: Session,
    batch_id: str,
    payload: ExecutionBatchRetryRequest,
    actor: ActorContext,
    *,
    create_execution_runs_from_executable_specs: Callable[[Session, ExecutionRunBatchCreateRequest, ActorContext], ExecutionRunBatchCreateResult],
) -> ExecutionRunBatchCreateResult:
    """根据原始上下文重新排队执行批次，复制必要参数并保留重试血缘。"""
    batch = load_execution_batch_record(session, batch_id)
    runs = _load_execution_batch_runs(session, batch)
    retry_statuses = {status_value.value if hasattr(status_value, "value") else str(status_value) for status_value in payload.retry_statuses}
    candidate_runs = [
        run
        for run in runs
        if str(run.status) in retry_statuses and run.executable_spec_id
    ]
    if not candidate_runs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"execution batch {batch_id!r} has no retryable executable spec runs",
        )

    retry_payload = ExecutionRunBatchCreateRequest(
        spec_ids=[str(run.executable_spec_id) for run in candidate_runs],
        suite_id=batch.suite_id,
        trace_id=payload.trace_id,
        allowed_statuses=[],
        dispatch_worker=payload.dispatch_worker,
        worker_id=payload.worker_id,
        max_jobs=payload.max_jobs,
    )
    result = create_execution_runs_from_executable_specs(session, retry_payload, actor)
    replacement = load_execution_batch_record(session, result.batch_id)
    replacement.source = "execution_batch_retry"
    ci_context = _execution_batch_ci_context(batch)
    if ci_context:
        replacement.summary_json = {
            **replacement.summary_json,
            **ci_context,
        }
        replacement.payload_json = {
            **(replacement.payload_json or {}),
            "ci_context": ci_context,
        }
    replacement.summary_json = {
        **replacement.summary_json,
        "retry_of_batch_id": batch.batch_id,
        "retry_source_run_ids": [run.run_id for run in candidate_runs],
        "retry_statuses": sorted(retry_statuses),
    }
    batch.summary_json = {
        **batch.summary_json,
        "latest_retry_batch_id": replacement.batch_id,
    }
    if not result.created_count and ci_context:
        maybe_auto_publish_ci_gate_for_batch(session, replacement, actor=actor)
    record_audit_event(
        session,
        trace_id=replacement.trace_id,
        actor=actor.actor,
        action="execution_batch_retry_requested",
        resource_type="execution_batch",
        resource_id=batch.batch_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "replacement_batch_id": replacement.batch_id,
            "retry_source_run_ids": [run.run_id for run in candidate_runs],
            "created_run_ids": [run.run_id for run in result.runs],
        },
    )
    return result


def _execution_batch_report_root(settings: Settings, batch_id: str) -> Path:
    """返回执行批次报告目录，并确保位于 artifact 根目录下。"""
    return Path(settings.artifact_root).expanduser().resolve() / "execution-batches" / batch_id


def build_execution_batch_report_file_core(
    session: Session,
    batch_id: str,
    settings: Settings,
    *,
    report_format: str = "html",
    get_execution_batch_detail: Callable[[Session, str], ExecutionBatchDetailRead],
) -> Path:
    """根据当前记录和输入参数生成执行批次报告文件，供后续校验、导出、回写或执行使用。"""
    detail = get_execution_batch_detail(session, batch_id)
    report_root = _execution_batch_report_root(settings, batch_id)
    report_root.mkdir(parents=True, exist_ok=True)
    if report_format == "json":
        path = report_root / "batch-report.json"
        path.write_text(json.dumps(detail.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sync_artifact_path(settings, path)
        return path
    if report_format != "html":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"unsupported report format {report_format!r}")

    rows = "\n".join(
        "<tr>"
        f"<td>{escape(item.run.run_id)}</td>"
        f"<td>{escape(str(item.run.status))}</td>"
        f"<td>{escape(item.run.executable_spec_id or '-')}</td>"
        f"<td>{escape(str(item.run.executor))}</td>"
        f"<td>{len(item.artifacts)}</td>"
        "</tr>"
        for item in detail.run_details
    )
    skipped_rows = "\n".join(
        "<tr>"
        f"<td>{escape(item.spec_id or '-')}</td>"
        f"<td>{escape(item.reason)}</td>"
        f"<td>{escape(item.detail or '-')}</td>"
        "</tr>"
        for item in detail.skipped
    )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>Execution Batch {escape(detail.batch_id)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 24px; color: #172026; }}
    h1 {{ font-size: 24px; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0; }}
    th, td {{ border: 1px solid #d5dce3; padding: 8px; text-align: left; font-size: 13px; }}
    th {{ background: #f6f8fa; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  </style>
</head>
<body>
  <h1>Execution Batch <code>{escape(detail.batch_id)}</code></h1>
  <p>Status: <strong>{escape(detail.status)}</strong></p>
  <p>Trace: <code>{escape(detail.trace_id)}</code></p>
  <p>Requested by: {escape(detail.requested_by)}</p>
  <p>Worker command: <code>{escape(detail.worker_command.command_id if detail.worker_command else "-")}</code></p>
  <h2>Runs</h2>
  <table>
    <thead><tr><th>Run ID</th><th>Status</th><th>Spec</th><th>Executor</th><th>Artifacts</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="5">No runs</td></tr>'}</tbody>
  </table>
  <h2>Skipped</h2>
  <table>
    <thead><tr><th>Spec ID</th><th>Reason</th><th>Detail</th></tr></thead>
    <tbody>{skipped_rows or '<tr><td colspan="3">No skipped specs</td></tr>'}</tbody>
  </table>
</body>
</html>
"""
    path = report_root / "batch-report.html"
    path.write_text(html, encoding="utf-8")
    sync_artifact_path(settings, path)
    return path
