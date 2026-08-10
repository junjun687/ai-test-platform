"""Stale execution reconciliation helpers."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.ci_gate import maybe_auto_publish_ci_gate_for_run
from ai_test_platform.application.execution_control import execution_run_cancellation_file
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, JobQueue, WorkerCommand
from ai_test_platform.settings import Settings


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def reconcile_stale_executions(
    session: Session,
    actor: ActorContext,
    *,
    stale_after_seconds: int = 1800,
    limit: int = 100,
    dry_run: bool = False,
) -> dict[str, Any]:
    """扫描超时未完成的执行和作业锁，自动标记失败并释放队列。"""
    now = utcnow()
    cutoff = now - timedelta(seconds=max(stale_after_seconds, 1))
    query = (
        select(JobQueue)
        .where(
            JobQueue.job_type == "execution_run_execute",
            JobQueue.status.in_(["running", "cancel_requested"]),
        )
        .order_by(JobQueue.locked_at.asc(), JobQueue.created_at.asc())
        .limit(max(min(limit, 500), 1))
    )
    jobs = [job for job in session.scalars(query) if _job_lock_is_stale(job.locked_at, cutoff)]

    items: list[dict[str, Any]] = []
    for job in jobs:
        payload = dict(job.payload_json or {})
        run_id = str(payload.get("run_id") or "")
        run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id)) if run_id else None
        final_status = ExecutionStatus.CANCELLED if job.status == "cancel_requested" else ExecutionStatus.ERROR
        item = {
            "job_id": job.job_id,
            "run_id": run_id or None,
            "previous_job_status": job.status,
            "final_run_status": final_status.value,
            "lock_owner": job.lock_owner,
            "locked_at": job.locked_at.isoformat() if job.locked_at else None,
            "worker_command_id": job.worker_command_id,
        }
        items.append(item)
        if dry_run:
            continue

        if final_status == ExecutionStatus.CANCELLED:
            job.status = "cancelled"
            job.last_error = "stale cancel request reconciled"
        else:
            job.status = "failed"
            job.last_error = f"stale running job exceeded {stale_after_seconds}s"
        job.lock_owner = None
        job.locked_at = None

        if run is not None:
            run.status = final_status
            run.finished_at = now
            run.failure_count = 0 if final_status == ExecutionStatus.CANCELLED else max(run.failure_count, 1)
            run.metrics_json = {
                **run.metrics_json,
                "stale_reconciled": True,
                "stale_reconciled_at": now.isoformat(),
                "stale_reconciled_by": actor.actor,
                "stale_job_id": job.job_id,
                "stale_previous_job_status": item["previous_job_status"],
                "execution_outcome": final_status.value,
            }
            record_audit_event(
                session,
                trace_id=run.trace_id,
                actor=actor.actor,
                action="execution_run_stale_cancelled" if final_status == ExecutionStatus.CANCELLED else "execution_run_stale_failed",
                resource_type="execution_run",
                resource_id=run.run_id,
                outcome=AuditOutcome.SUCCESS,
                details=item,
            )
            maybe_auto_publish_ci_gate_for_run(session, run, actor=actor)

        if job.worker_command_id:
            command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == job.worker_command_id))
            if command is not None and command.status in {"running", "cancel_requested"}:
                command.status = "cancelled" if final_status == ExecutionStatus.CANCELLED else "failed"
                command.finished_at = now
                command.error = None if final_status == ExecutionStatus.CANCELLED else job.last_error
                command.result_json = {
                    **(command.result_json or {}),
                    "stale_reconciled": True,
                    "stale_reconciled_at": now.isoformat(),
                    "stale_job_id": job.job_id,
                    "final_run_status": final_status.value,
                }

        record_audit_event(
            session,
            trace_id=payload.get("trace_id") or (run.trace_id if run is not None else _make_id("TRACE")),
            actor=actor.actor,
            action="stale_execution_reconciled",
            resource_type="job_queue",
            resource_id=job.job_id,
            outcome=AuditOutcome.SUCCESS,
            details=item,
        )

    return {
        "processed_jobs": len(items),
        "reconciled_count": 0 if dry_run else len(items),
        "dry_run": dry_run,
        "stale_after_seconds": stale_after_seconds,
        "cutoff": cutoff.isoformat(),
        "items": items,
    }


def recover_interrupted_worker_jobs(
    session: Session,
    settings: Settings,
    worker_id: str,
    *,
    limit: int = 100,
) -> dict[str, Any]:
    """Requeue jobs left by this durable worker after an API process restart.

    A desktop sidecar owns a stable worker id, so recovery is limited to jobs
    carrying that lock. Jobs with an explicit cancellation marker stay
    cancelled instead of being replayed after restart.
    """
    now = utcnow()
    query = (
        select(JobQueue)
        .where(
            JobQueue.job_type == "execution_run_execute",
            JobQueue.status.in_(["running", "cancel_requested"]),
            JobQueue.lock_owner == worker_id,
        )
        .order_by(JobQueue.locked_at.asc(), JobQueue.created_at.asc())
        .limit(max(min(limit, 500), 1))
    )
    jobs = list(session.scalars(query))
    recovered: list[dict[str, Any]] = []
    cancelled: list[dict[str, Any]] = []

    for job in jobs:
        payload = dict(job.payload_json or {})
        run_id = str(payload.get("run_id") or "")
        run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id)) if run_id else None
        cancellation_path = execution_run_cancellation_file(settings, run_id) if run_id else None
        should_cancel = job.status == "cancel_requested" or bool(cancellation_path and cancellation_path.exists())
        previous_status = job.status
        job.lock_owner = None
        job.locked_at = None

        if should_cancel:
            job.status = "cancelled"
            job.last_error = "cancelled while desktop worker was restarting"
            cancelled.append({"job_id": job.job_id, "run_id": run_id or None, "previous_status": previous_status})
            final_status = ExecutionStatus.CANCELLED
        else:
            job.status = "queued"
            job.last_error = None
            recovered.append({"job_id": job.job_id, "run_id": run_id or None, "previous_status": previous_status})
            final_status = ExecutionStatus.QUEUED

        if run is not None:
            run.status = final_status
            run.started_at = None if final_status == ExecutionStatus.QUEUED else run.started_at
            run.finished_at = now if final_status == ExecutionStatus.CANCELLED else None
            run.metrics_json = {
                **(run.metrics_json or {}),
                "worker_recovered": final_status == ExecutionStatus.QUEUED,
                "worker_recovered_at": now.isoformat(),
                "worker_recovered_by": worker_id,
                "worker_previous_status": previous_status,
            }

        if job.worker_command_id:
            command = session.scalar(
                select(WorkerCommand).where(WorkerCommand.command_id == job.worker_command_id)
            )
            if command is not None and command.status in {"running", "cancel_requested"}:
                command.status = "cancelled" if should_cancel else "queued"
                command.started_at = None if not should_cancel else command.started_at
                command.finished_at = now if should_cancel else None
                command.error = job.last_error if should_cancel else None

        record_audit_event(
            session,
            trace_id=payload.get("trace_id") or (run.trace_id if run is not None else _make_id("TRACE")),
            actor=f"worker:{worker_id}",
            action="execution_run_recovered" if not should_cancel else "execution_run_cancelled_during_restart",
            resource_type="job_queue",
            resource_id=job.job_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "run_id": run_id or None,
                "previous_status": previous_status,
                "final_status": final_status.value,
            },
        )

    return {
        "worker_id": worker_id,
        "recovered_count": len(recovered),
        "cancelled_count": len(cancelled),
        "recovered": recovered,
        "cancelled": cancelled,
    }


def _job_lock_is_stale(locked_at: Any, cutoff: Any) -> bool:
    """判断作业锁是否超过超时时间，需要被 stale reconcile 接管。"""
    if locked_at is None:
        return True
    comparable_cutoff = cutoff
    if getattr(locked_at, "tzinfo", None) is None and getattr(cutoff, "tzinfo", None) is not None:
        comparable_cutoff = cutoff.replace(tzinfo=None)
    return locked_at <= comparable_cutoff


def _run_ids_from_worker_command(command: WorkerCommand) -> list[str]:
    """串联ID 后台命令主流程中的准备、调用、等待和结果检查步骤。"""
    payload = dict(command.payload_json or {})
    run_ids: list[str] = []
    if command.target_run_id:
        run_ids.append(command.target_run_id)
    raw_run_ids = payload.get("run_ids")
    if isinstance(raw_run_ids, list):
        run_ids.extend(str(run_id) for run_id in raw_run_ids if run_id)
    return list(dict.fromkeys(run_ids))
