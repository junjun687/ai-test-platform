"""Worker command and job queue application services."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    ExecutionRunRead,
    ExecutionRunRetryRequest,
    JobQueueRead,
    WorkerCommandActionResponse,
    WorkerCommandCreate,
    WorkerCommandRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import _apply_pagination, bind_session_tenant, make_id, normalize_trace_id
from ai_test_platform.application.execution_control import execution_run_cancellation_file, write_execution_run_cancellation_file
from ai_test_platform.application.execution_harness import update_execution_run_harness
from ai_test_platform.application.execution_reconciliation import _run_ids_from_worker_command
from ai_test_platform.application.execution_run import load_execution_run_record as _load_execution_run_record
from ai_test_platform.application.execution_run import serialize_execution_run
from ai_test_platform.application.serializers import serialize_job_queue, serialize_worker_command
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, JobQueue, WorkerCommand
from ai_test_platform.settings import Settings


def _session_settings(session: Session) -> Settings | None:
    """从数据库会话中读取绑定的 Settings，缺失时返回 None。"""
    settings = session.info.get("settings")
    return settings if isinstance(settings, Settings) else None


def list_job_queue(
    session: Session,
    *,
    run_id: str | None = None,
    job_type: str | None = None,
    status_value: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[JobQueueRead]:
    """按筛选条件和分页参数查询作业队列列表，返回给 API 层或前端列表页使用。"""
    query = select(JobQueue)
    if job_type is not None:
        query = query.where(JobQueue.job_type == job_type)
    if status_value is not None:
        query = query.where(JobQueue.status == status_value)
    query = _apply_pagination(query.order_by(JobQueue.created_at.desc(), JobQueue.priority.desc()), offset=offset, limit=limit)
    jobs = list(session.scalars(query))
    if run_id is not None:
        jobs = [job for job in jobs if (job.payload_json or {}).get("run_id") == run_id]
    return [serialize_job_queue(job) for job in jobs]


def _target_run_id_from_worker_command(payload: WorkerCommandCreate) -> str | None:
    """从 worker command payload 中解析目标 run ID。"""
    raw = payload.target_run_id or payload.payload.get("target_run_id") or payload.payload.get("selected_run_id")
    if raw is None:
        return None
    value = str(raw).strip()
    return value or None


def _find_queued_job_for_run(session: Session, run_id: str) -> JobQueue | None:
    """查找指定 run 已排队但尚未执行的作业。"""
    query = (
        select(JobQueue)
        .where(JobQueue.job_type == "execution_run_execute", JobQueue.status == "queued")
        .order_by(JobQueue.priority.desc(), JobQueue.created_at.asc())
    )
    for job in session.scalars(query):
        if (job.payload_json or {}).get("run_id") == run_id:
            return job
    return None


def _find_active_job_for_run(session: Session, run_id: str) -> JobQueue | None:
    """查找指定 run 正在执行且锁未释放的作业。"""
    query = (
        select(JobQueue)
        .where(JobQueue.job_type == "execution_run_execute", JobQueue.status.in_(["running", "cancel_requested"]))
        .order_by(JobQueue.locked_at.desc(), JobQueue.created_at.desc())
    )
    for job in session.scalars(query):
        if (job.payload_json or {}).get("run_id") == run_id:
            return job
    return None


def _load_job_by_id(session: Session, job_id: str | None) -> JobQueue | None:
    """从数据库、配置或文件中加载作业 ID，并把缺失情况转换成调用方可处理的结果。"""
    if not job_id:
        return None
    return session.scalar(select(JobQueue).where(JobQueue.job_id == job_id))


def _execution_run_retry_origin(*, run_id: str | None = None, command_id: str | None = None) -> dict[str, Any]:
    """提取执行 run 的重试来源信息，保留原始 run 和批次引用。"""
    origin: dict[str, Any] = {}
    if run_id:
        origin["retry_of_run_id"] = run_id
    if command_id:
        origin["retry_of_command_id"] = command_id
    return origin


def _requeue_execution_run(
    session: Session,
    run: ExecutionRun,
    actor: ActorContext,
    *,
    retry_origin: dict[str, Any] | None = None,
    source_job: JobQueue | None = None,
    source_reason: str,
) -> JobQueue:
    """把失败或取消的执行 run 重新排队，并复制原始执行上下文。"""
    existing = _find_queued_job_for_run(session, run.run_id)
    if existing is not None:
        return existing

    now = utcnow()
    job_id = make_id("JOB")
    payload = {
        **(dict(source_job.payload_json or {}) if source_job is not None else {}),
        "run_id": run.run_id,
        "trace_id": run.trace_id,
        "route_id": (run.metrics_json or {}).get("route_id"),
        "executable_spec_id": run.executable_spec_id,
        "functional_case_id": run.functional_case_id,
        "functional_case_version": run.functional_case_version,
        "case_id": run.case_id,
        "case_version": run.case_version,
        "executor": run.executor,
        "env_id": run.env_id,
        "data_bundle_ids": run.data_bundle_ids_json,
        "retry_origin": retry_origin or {},
        "retry_source": source_reason,
    }
    job = JobQueue(
        job_id=job_id,
        job_type="execution_run_execute",
        status="queued",
        priority=source_job.priority if source_job is not None else 0,
        payload_json=payload,
        run_at=now,
    )
    session.add(job)
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="job_queue_requeued",
        resource_type="job_queue",
        resource_id=job_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "source_job_id": source_job.job_id if source_job is not None else None,
            "source_reason": source_reason,
            "executor": run.executor,
            "env_id": run.env_id,
            **(retry_origin or {}),
        },
    )

    run.status = ExecutionStatus.QUEUED
    run.started_at = None
    run.finished_at = None
    run.failure_count = 0
    settings = _session_settings(session)
    if settings is not None:
        execution_run_cancellation_file(settings, run.run_id).unlink(missing_ok=True)
    retry_metrics = {
        key: value
        for key, value in (run.metrics_json or {}).items()
        if key
        not in {
            "cancel_requested",
            "cancel_requested_at",
            "cancel_requested_by",
            "cancel_reason",
            "cancel_requested_batch_id",
            "cancel_requested_worker_command_id",
        }
    }
    run.metrics_json = {
        **retry_metrics,
        "job_id": job_id,
        "queue_status": "retry_queued",
        "retry_requested_at": now.isoformat(),
        "retry_requested_by": actor.actor,
        "retry_origin": retry_origin or {},
        "retry_source": source_reason,
    }
    if settings is not None:
        update_execution_run_harness(
            run,
            settings,
            task_status="planned",
            current_step_id="2",
            actor=actor.actor,
            event_type="resume",
            message="execution run requeued for retry",
            payload={
                "job_id": job_id,
                "source_job_id": source_job.job_id if source_job is not None else None,
                "source_reason": source_reason,
                **(retry_origin or {}),
            },
        )
    return job


def _request_execution_run_cancel(
    run: ExecutionRun,
    *,
    actor: ActorContext,
    now: Any,
    reason: str,
    settings: Settings | None,
    batch_id: str | None = None,
    worker_command_id: str | None = None,
) -> str | None:
    """为执行运行取消创建显式请求记录或后台命令，避免同步接口直接执行高风险动作。"""
    metrics = dict(run.metrics_json or {})
    cancellation_file = metrics.get("cancellation_file")
    if (not isinstance(cancellation_file, str) or not cancellation_file.strip()) and settings is not None:
        cancellation_file = str(execution_run_cancellation_file(settings, run.run_id))

    payload = {
        "run_id": run.run_id,
        "trace_id": run.trace_id,
        "requested_at": now.isoformat(),
        "requested_by": actor.actor,
        "reason": reason,
        "batch_id": batch_id,
        "worker_command_id": worker_command_id,
    }
    if isinstance(cancellation_file, str) and cancellation_file.strip():
        write_execution_run_cancellation_file(Path(cancellation_file), payload, settings=settings)
    else:
        cancellation_file = None

    run.metrics_json = {
        **metrics,
        "cancel_requested": True,
        "cancel_requested_at": now.isoformat(),
        "cancel_requested_by": actor.actor,
        "cancel_reason": reason,
        "cancel_requested_batch_id": batch_id,
        "cancel_requested_worker_command_id": worker_command_id,
        **({"cancellation_file": cancellation_file} if cancellation_file else {}),
    }
    return cancellation_file


def _requeue_target_run_if_needed(session: Session, command: WorkerCommand, actor: ActorContext) -> JobQueue | None:
    """在批次重试时判断目标 run 是否需要重新排队。"""
    if not command.target_run_id:
        return None
    existing = _find_queued_job_for_run(session, command.target_run_id)
    if existing is not None:
        return existing

    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == command.target_run_id))
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"target execution run {command.target_run_id!r} not found",
        )

    source_job = _load_job_by_id(session, command.target_job_id) or _load_job_by_id(
        session,
        str((run.metrics_json or {}).get("job_id") or ""),
    )
    retry_origin = _execution_run_retry_origin(run_id=run.run_id, command_id=command.command_id)
    retry_origin["retry_requested_status"] = str(run.status)
    job = _requeue_execution_run(
        session,
        run,
        actor,
        retry_origin=retry_origin,
        source_job=source_job,
        source_reason="worker_command_retry",
    )
    return job


def retry_execution_run(
    session: Session,
    run_id: str,
    payload: ExecutionRunRetryRequest,
    actor: ActorContext,
) -> ExecutionRunRead:
    """根据原始上下文重新排队执行运行，复制必要参数并保留重试血缘。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)

    if run.status not in {ExecutionStatus.FAILED, ExecutionStatus.ERROR, ExecutionStatus.CANCELLED, ExecutionStatus.BLOCKED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"execution run {run_id!r} is {run.status} and cannot be retried",
        )

    if _find_queued_job_for_run(session, run_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"execution run {run_id!r} already has a queued retry",
        )
    if _find_active_job_for_run(session, run_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"execution run {run_id!r} is still active",
        )

    source_status = str(run.status)
    source_job = _load_job_by_id(session, str((run.metrics_json or {}).get("job_id") or ""))
    retry_origin = _execution_run_retry_origin(run_id=run.run_id)
    retry_origin["retry_requested_status"] = source_status
    if payload.trace_id:
        retry_origin["retry_request_trace_id"] = payload.trace_id
    if payload.worker_id:
        retry_origin["retry_request_worker_id"] = payload.worker_id
    retry_origin["retry_dispatch_worker"] = payload.dispatch_worker

    job = _requeue_execution_run(
        session,
        run,
        actor,
        retry_origin=retry_origin,
        source_job=source_job,
        source_reason="execution_run_retry",
    )

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="execution_run_retry_requested",
        resource_type="execution_run",
        resource_id=run.run_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "source_status": source_status,
            "source_job_id": source_job.job_id if source_job is not None else None,
            "job_id": job.job_id,
            "dispatch_worker": payload.dispatch_worker,
            "worker_id": payload.worker_id,
            "max_jobs": payload.max_jobs,
            **retry_origin,
        },
    )
    return serialize_execution_run(run)


def create_worker_command(
    session: Session,
    payload: WorkerCommandCreate,
    actor: ActorContext,
) -> WorkerCommandRead:
    """校验输入和依赖关系后创建后台命令记录，并准备审计、后台命令或返回值。"""

    command_id = make_id("WCMD")
    trace_id = normalize_trace_id(payload.trace_id)
    worker_id = payload.worker_id or f"api-worker:{actor.actor}"
    target_run_id = _target_run_id_from_worker_command(payload)
    if payload.command_type in {
        "result_governance",
        "auto_healing",
        "repair_suggestion",
        "apply_repair_suggestion",
        "apply_code_repair",
        "open_code_repair_pr",
        "merge_code_repair",
        "sync_code_repair_status",
        "dry_run",
    }:
        if not target_run_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{payload.command_type} worker command requires target_run_id",
            )
        exists = session.scalar(select(ExecutionRun.id).where(ExecutionRun.run_id == target_run_id))
        if exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"target execution run {target_run_id!r} not found",
            )
    target_job = _find_queued_job_for_run(session, target_run_id) if target_run_id and payload.command_type == "run_once" else None
    command_payload = dict(payload.payload)
    if target_run_id:
        command_payload["target_run_id"] = target_run_id
    command = WorkerCommand(
        command_id=command_id,
        command_type=payload.command_type,
        status="queued",
        requested_by=actor.actor,
        trace_id=trace_id,
        worker_id=worker_id,
        target_run_id=target_run_id,
        target_job_id=target_job.job_id if target_job is not None else None,
        max_jobs=payload.max_jobs,
        payload_json=command_payload,
        result_json={},
    )
    if target_job is not None:
        target_job.worker_command_id = command_id
        record_audit_event(
            session,
            trace_id=trace_id,
            actor=actor.actor,
            action="job_queue_worker_command_attached",
            resource_type="job_queue",
            resource_id=target_job.job_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "worker_command_id": command_id,
                "command_type": payload.command_type,
                "target_run_id": target_run_id,
                "worker_id": worker_id,
            },
        )
    session.add(command)
    session.flush()

    record_audit_event(
        session,
        trace_id=trace_id,
        actor=actor.actor,
        action="worker_command_created",
        resource_type="worker_command",
        resource_id=command_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "command_type": payload.command_type,
            "worker_id": worker_id,
            "max_jobs": payload.max_jobs,
            "target_run_id": target_run_id,
            "target_job_id": target_job.job_id if target_job is not None else None,
        },
    )
    return serialize_worker_command(command)


def get_worker_command(session: Session, command_id: str) -> WorkerCommandRead:
    """按标识读取后台命令记录；缺失时保持调用方约定的错误或空值语义。"""
    command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == command_id))
    if command is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"worker command {command_id!r} not found")
    return serialize_worker_command(command)


def get_latest_auto_healing_command_for_run(session: Session, run_id: str) -> WorkerCommandRead:
    """读取指定 run 最近一次自愈后台命令，供执行详情展示策略结果。"""
    _load_execution_run_record(session, run_id)
    command = session.scalar(
        select(WorkerCommand)
        .where(
            WorkerCommand.target_run_id == run_id,
            WorkerCommand.command_type == "auto_healing",
        )
        .order_by(WorkerCommand.created_at.desc(), WorkerCommand.command_id.desc())
    )
    if command is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"auto-healing result for run {run_id!r} not found")
    return serialize_worker_command(command)


def list_worker_commands(
    session: Session,
    *,
    status_value: str | None = None,
    command_type: str | None = None,
    target_run_id: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[WorkerCommandRead]:
    """按筛选条件和分页参数查询后台命令列表，返回给 API 层或前端列表页使用。"""
    query = select(WorkerCommand)
    if status_value is not None:
        query = query.where(WorkerCommand.status == status_value)
    if command_type is not None:
        query = query.where(WorkerCommand.command_type == command_type)
    if target_run_id is not None:
        query = query.where(WorkerCommand.target_run_id == target_run_id)
    query = _apply_pagination(query.order_by(WorkerCommand.created_at.desc(), WorkerCommand.command_id.desc()), offset=offset, limit=limit)
    return [serialize_worker_command(command) for command in session.scalars(query)]


def cancel_worker_command(
    session: Session,
    command_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
) -> WorkerCommandActionResponse:
    """写入或读取后台命令取消信号，并让 worker 在安全检查点停止后续动作。"""
    command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == command_id))
    if command is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"worker command {command_id!r} not found")
    if command.status not in {"queued", "running"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"worker command {command_id!r} is {command.status} and cannot be cancelled",
        )

    now = utcnow()
    if command.status == "running":
        cancel_requested_run_ids: list[str] = []
        cancel_requested_job_ids: list[str] = []
        cancellation_files: list[str] = []
        for run_id in _run_ids_from_worker_command(command):
            run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
            if run is None:
                continue
            job = _load_job_by_id(session, command.target_job_id) or _find_active_job_for_run(session, run.run_id)
            if job is not None and job.status == "running":
                job.status = "cancel_requested"
                job.last_error = f"cancel requested by worker command {command_id}"
                job.worker_command_id = job.worker_command_id or command.command_id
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
                        "worker_command_id": command_id,
                        "reason": f"worker command {command_id} cancelled",
                    },
                )
            if str(run.status) == ExecutionStatus.RUNNING.value:
                cancellation_file = _request_execution_run_cancel(
                    run,
                    actor=actor,
                    now=now,
                    reason=f"worker command {command_id} cancelled",
                    settings=settings,
                    worker_command_id=command_id,
                )
                if cancellation_file:
                    cancellation_files.append(cancellation_file)
                cancel_requested_run_ids.append(run.run_id)

        command.status = "cancel_requested"
        command.result_json = {
            **(command.result_json or {}),
            "cancel_requested": True,
            "cancel_requested_at": now.isoformat(),
            "cancel_requested_by": actor.actor,
            "cancel_requested_run_ids": cancel_requested_run_ids,
            "cancel_requested_job_ids": cancel_requested_job_ids,
            "cancellation_files": cancellation_files,
        }
        record_audit_event(
            session,
            trace_id=command.trace_id,
            actor=actor.actor,
            action="worker_command_cancel_requested",
            resource_type="worker_command",
            resource_id=command.command_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "target_run_id": command.target_run_id,
                "target_job_id": command.target_job_id,
                "cancel_requested_run_ids": cancel_requested_run_ids,
                "cancel_requested_job_ids": cancel_requested_job_ids,
            },
        )
        return WorkerCommandActionResponse(command=serialize_worker_command(command))

    command.status = "cancelled"
    command.finished_at = now
    command.error = None
    command.result_json = {"cancelled": True, "processed_jobs": 0}

    job = _load_job_by_id(session, command.target_job_id)
    if job is None and command.target_run_id:
        job = _find_queued_job_for_run(session, command.target_run_id)
    if job is not None and job.status == "queued":
        command.target_job_id = command.target_job_id or job.job_id
        job.worker_command_id = job.worker_command_id or command.command_id
        job.status = "cancelled"
        job.last_error = f"cancelled by worker command {command_id}"
        run_id = (job.payload_json or {}).get("run_id")
        record_audit_event(
            session,
            trace_id=command.trace_id,
            actor=actor.actor,
            action="job_queue_cancelled",
            resource_type="job_queue",
            resource_id=job.job_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "run_id": run_id,
                "worker_command_id": command_id,
                "reason": f"worker command {command_id} cancelled",
            },
        )
        if run_id:
            run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
            if run is not None and run.status == ExecutionStatus.QUEUED:
                run.status = ExecutionStatus.CANCELLED
                run.finished_at = now

    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="worker_command_cancelled",
        resource_type="worker_command",
        resource_id=command.command_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "target_run_id": command.target_run_id,
            "target_job_id": command.target_job_id,
        },
    )
    return WorkerCommandActionResponse(command=serialize_worker_command(command))


def retry_worker_command(
    session: Session,
    command_id: str,
    actor: ActorContext,
) -> WorkerCommandActionResponse:
    """根据原始上下文重新排队后台命令，复制必要参数并保留重试血缘。"""
    command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == command_id))
    if command is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"worker command {command_id!r} not found")
    if command.status in {"queued", "running"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"worker command {command_id!r} is {command.status} and cannot be retried",
        )

    if command.command_type == "run_once":
        _requeue_target_run_if_needed(session, command, actor)
    retry_payload = dict(command.payload_json or {})
    retry_payload["retry_of_command_id"] = command.command_id
    replacement = create_worker_command(
        session,
        WorkerCommandCreate(
            command_type=command.command_type,
            worker_id=command.worker_id,
            target_run_id=command.target_run_id,
            max_jobs=command.max_jobs,
            trace_id=command.trace_id,
            payload=retry_payload,
        ),
        actor,
    )
    command.result_json = {
        **(command.result_json or {}),
        "replacement_command_id": replacement.command_id,
    }
    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="worker_command_retry_requested",
        resource_type="worker_command",
        resource_id=command.command_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "replacement_command_id": replacement.command_id,
            "target_run_id": command.target_run_id,
            "target_job_id": command.target_job_id,
        },
    )
    return WorkerCommandActionResponse(
        command=serialize_worker_command(command),
        replacement_command=replacement,
    )
