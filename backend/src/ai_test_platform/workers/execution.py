"""Background worker for execution jobs and higher-level commands.

The worker processes WorkerCommand rows for orchestration tasks first, then
JobQueue rows for concrete execution_run_execute jobs.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from ai_test_platform.api.auth import ActorContext
from ai_test_platform.api.schemas import WorkerCommandCreate
from ai_test_platform.adapters.execution import ExecutionAdapterRegistry, ExecutionAdapterRequest
from ai_test_platform.application.auto_healing import run_auto_healing_for_run
from ai_test_platform.application.dry_run import generate_dry_run_for_run
from ai_test_platform.application.execution_control import execution_run_cancellation_file
from ai_test_platform.application.repair import generate_repair_suggestion_for_run
from ai_test_platform.application.result_governance import generate_result_governance_for_run
from ai_test_platform.application.services import (
    bind_session_tenant,
    apply_code_repair_change_for_run,
    apply_repair_suggestion_for_run,
    cleanup_artifacts,
    create_worker_command,
    generate_functional_cases_for_source,
    make_id,
    merge_code_repair_change_for_run,
    open_code_repair_pull_request_for_run,
    maybe_auto_publish_ci_gate_for_run,
    reconcile_stale_executions,
    record_audit_event,
    record_system_alert,
    update_execution_run_harness,
    sync_code_repair_change_status_for_run,
    sync_code_repair_change_statuses,
)
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.domain.worker_commands import WORKER_COMMAND_TYPES_SET
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, ExecutionRunArtifact, JobQueue, WorkerCommand
from ai_test_platform.infrastructure.db.models.test_case import BddCompilation, DataBundle, EnvProfile, ExecutableSpec, FunctionalTestCase
from ai_test_platform.infrastructure.db.session import create_db_engine, create_session_factory
from ai_test_platform.settings import Settings, get_settings


EXECUTION_JOB_TYPE = "execution_run_execute"
JOB_STATUS_QUEUED = "queued"
JOB_STATUS_RUNNING = "running"
JOB_STATUS_COMPLETED = "completed"
JOB_STATUS_FAILED = "failed"
JOB_STATUS_CANCELLED = "cancelled"
JOB_STATUS_CANCEL_REQUESTED = "cancel_requested"
WORKER_COMMAND_STATUS_QUEUED = "queued"
WORKER_COMMAND_STATUS_RUNNING = "running"
WORKER_COMMAND_STATUS_COMPLETED = "completed"
WORKER_COMMAND_STATUS_FAILED = "failed"
WORKER_COMMAND_STATUS_CANCELLED = "cancelled"
WORKER_COMMAND_STATUS_CANCEL_REQUESTED = "cancel_requested"


@dataclass(frozen=True)
class ClaimedExecutionJob:
    """Immutable snapshot of a queue row after it has been locked/claimed."""

    job_id: str
    run_id: str
    trace_id: str
    route_id: str | None
    executor: str
    env_id: str
    data_bundle_ids: list[str]
    payload: dict[str, Any]


def _harness_task_status_from_execution_status(status: ExecutionStatus) -> str:
    """把执行状态映射为 harness 任务状态。"""
    if status in {ExecutionStatus.PASSED, ExecutionStatus.SKIPPED}:
        return "completed"
    if status == ExecutionStatus.CANCELLED:
        return "cancelled"
    if status in {ExecutionStatus.FAILED, ExecutionStatus.ERROR}:
        return "failed"
    if status == ExecutionStatus.BLOCKED:
        return "blocked"
    if status == ExecutionStatus.RUNNING:
        return "running"
    return "planned"


def _artifact_root(settings: Settings) -> Path:
    """解析 artifact 根目录并确保 worker 写入位置受控。"""
    return Path(settings.artifact_root).expanduser().resolve()


def _job_directory(settings: Settings, run_id: str) -> Path:
    """返回单个执行作业的工作目录路径。"""
    return _artifact_root(settings) / "execution-runs" / run_id


def _latest_bdd_compilation(session: Session, run: ExecutionRun) -> BddCompilation | None:
    """读取执行规格最近一次 BDD 编译结果。"""
    query = (
        select(BddCompilation)
        .where(
            BddCompilation.case_id == run.case_id,
            BddCompilation.version == run.case_version,
            BddCompilation.env_id == run.env_id,
            BddCompilation.status == "compiled",
            BddCompilation.feature_text.is_not(None),
        )
        .order_by(BddCompilation.created_at.desc(), BddCompilation.id.desc())
    )
    candidates = list(session.scalars(query))
    for compilation in candidates:
        if compilation.data_bundle_ids_json == run.data_bundle_ids_json:
            return compilation
    return None


def _execution_context_payload(session: Session, run: ExecutionRun) -> dict[str, Any]:
    """汇总执行 run 关联的环境、数据包、可执行规格和编译产物上下文。"""
    payload: dict[str, Any] = {}

    env_profile = session.scalar(select(EnvProfile).where(EnvProfile.env_id == run.env_id))
    if env_profile is not None:
        payload["env_profile"] = {
            "env_id": env_profile.env_id,
            "name": env_profile.name,
            "base_url": env_profile.base_url,
            "app_type": env_profile.app_type,
            "executor": env_profile.executor,
            "browser": env_profile.browser_json,
            "evidence": env_profile.evidence_json,
            "risk_policy": env_profile.risk_policy_json,
        }

    if run.data_bundle_ids_json:
        data_bundles = session.scalars(
            select(DataBundle).where(DataBundle.data_bundle_id.in_(run.data_bundle_ids_json))
        ).all()
        payload["data_bundles"] = [
            {
                "data_bundle_id": bundle.data_bundle_id,
                "scope": bundle.scope,
                "data_type": bundle.data_type,
                "values": bundle.values_json,
                "files": bundle.files_json,
                "setup": bundle.setup_json,
                "teardown": bundle.teardown_json,
                "isolation": bundle.isolation_json,
                "status": bundle.status,
            }
            for bundle in data_bundles
        ]

    if run.executable_spec_id:
        spec = session.scalar(select(ExecutableSpec).where(ExecutableSpec.spec_id == run.executable_spec_id))
        if spec is not None:
            compiled_artifact = dict(spec.compiled_artifact_json or {})
            functional_case = session.scalar(
                select(FunctionalTestCase).where(
                    FunctionalTestCase.functional_case_id == spec.functional_case_id,
                    FunctionalTestCase.version == spec.functional_case_version,
                )
            )
            if functional_case is not None:
                payload["functional_case"] = {
                    "source_id": functional_case.source_id,
                    "functional_case_id": functional_case.functional_case_id,
                    "functional_case_version": functional_case.version,
                    "requirement_id": functional_case.requirement_id,
                    "test_point_id": functional_case.test_point_id,
                    "title": functional_case.title,
                    "scenario": functional_case.scenario,
                    "preconditions": functional_case.preconditions_json,
                    "business_steps": functional_case.business_steps_json,
                    "expected_results": functional_case.expected_results_json,
                    "assertions": functional_case.assertions_json,
                    "data_requirements": functional_case.data_requirements_json,
                    "environment_requirements": functional_case.environment_requirements_json,
                    "tags": functional_case.tags_json,
                }
            payload["executable_spec"] = {
                "spec_id": spec.spec_id,
                "functional_case_id": spec.functional_case_id,
                "functional_case_version": spec.functional_case_version,
                "channel": spec.channel,
                "executor": spec.executor,
                "format": spec.format,
                "status": spec.status,
                "env_id": spec.env_id,
                "data_bundle_ids": spec.data_bundle_ids_json,
                "compiled_artifact": compiled_artifact,
            }
            feature_text = compiled_artifact.get("feature_text")
            if isinstance(feature_text, str) and feature_text.strip():
                payload["bdd"] = {
                    "request_id": compiled_artifact.get("request_id"),
                    "feature_file_name": compiled_artifact.get("feature_file_name"),
                    "feature_text": feature_text,
                    "feature_hash": compiled_artifact.get("feature_hash"),
                    "compiler_version": compiled_artifact.get("compiler_version"),
                }
                payload["feature_text"] = feature_text
                if compiled_artifact.get("feature_hash"):
                    payload["feature_hash"] = compiled_artifact["feature_hash"]
                return payload

    bdd = _latest_bdd_compilation(session, run)
    if bdd is not None:
        payload["bdd"] = {
            "request_id": bdd.request_id,
            "feature_file_name": bdd.feature_file_name,
            "feature_text": bdd.feature_text,
            "feature_hash": bdd.feature_hash,
            "compiler_version": bdd.compiler_version,
        }
        payload["feature_text"] = bdd.feature_text
        if bdd.feature_hash:
            payload["feature_hash"] = bdd.feature_hash

    return payload


def _select_next_job(
    session: Session,
    now: Any,
    target_run_id: str | None = None,
    target_run_ids: list[str] | None = None,
    worker_command_id: str | None = None,
) -> JobQueue | None:
    """按优先级和创建时间选择下一个可领取执行作业。"""
    target_ids = _target_run_ids(target_run_id, target_run_ids)
    owned_query = _queued_job_query().where(JobQueue.worker_command_id == worker_command_id) if worker_command_id else None
    if owned_query is not None:
        # Commands that created their own jobs should consume those first.
        owned_job = _first_matching_job(session, owned_query, target_ids)
        if owned_job is not None:
            return owned_job

    query = _queued_job_query().where(
        or_(JobQueue.run_at.is_(None), JobQueue.run_at <= now),
    )
    if not target_ids:
        return session.scalars(query).first()
    return _first_matching_job(session, query, target_ids)


def _queued_job_query() -> Any:
    """生成待领取执行作业的数据库查询。"""
    return (
        select(JobQueue)
        .where(
            JobQueue.job_type == EXECUTION_JOB_TYPE,
            JobQueue.status == JOB_STATUS_QUEUED,
        )
        .order_by(JobQueue.priority.desc(), JobQueue.created_at.asc())
        .with_for_update(skip_locked=True)
    )


def _first_matching_job(session: Session, query: Any, target_ids: set[str]) -> JobQueue | None:
    """从候选作业中选出第一个满足目标 run 限制的记录。"""
    limit = max(100, len(target_ids) * 10) if target_ids else 100
    for job in session.scalars(query.limit(limit)):
        if not target_ids:
            return job
        if str((job.payload_json or {}).get("run_id") or "") in target_ids:
            return job
    return None


def _target_run_ids(target_run_id: str | None, target_run_ids: list[str] | None) -> set[str]:
    """从 worker 命令中解析本次调度允许处理的 run ID 集合。"""
    values: list[str] = []
    if target_run_id:
        values.append(target_run_id)
    if target_run_ids:
        values.extend(target_run_ids)
    return {str(value).strip() for value in values if str(value).strip()}


def _target_run_ids_from_command_payload(
    target_run_id: str | None,
    command_payload: dict[str, Any],
) -> list[str]:
    """从命令 payload 中提取目标 run ID 列表。"""
    values: list[str] = []
    if target_run_id:
        values.append(target_run_id)
    raw_run_ids = command_payload.get("run_ids")
    if isinstance(raw_run_ids, list):
        values.extend(str(run_id) for run_id in raw_run_ids if run_id)
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


def _claim_next_execution_job(
    session: Session,
    worker_id: str,
    now: Any,
    *,
    settings: Settings | None = None,
    target_run_id: str | None = None,
    target_run_ids: list[str] | None = None,
    worker_command_id: str | None = None,
) -> ClaimedExecutionJob | None:
    """领取下一个可执行作业并写入锁信息，避免多个 worker 重复执行。"""
    job = _select_next_job(session, now, target_run_id, target_run_ids, worker_command_id)
    if job is None:
        return None

    # Claim and audit in a short transaction; adapter execution happens after
    # commit so long-running runs do not hold queue locks.
    payload = dict(job.payload_json or {})
    run_id = payload.get("run_id")
    trace_id = payload.get("trace_id") or make_id("TRACE")
    job.status = JOB_STATUS_RUNNING
    job.lock_owner = worker_id
    job.locked_at = now
    job.last_error = None
    job.attempts += 1
    if worker_command_id:
        job.worker_command_id = worker_command_id

    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id)) if run_id else None
    bind_session_tenant(session, (run.tenant_id if run is not None else job.tenant_id))
    record_audit_event(
        session,
        trace_id=trace_id,
        actor=f"worker:{worker_id}",
        action="job_queue_started",
        resource_type="job_queue",
        resource_id=job.job_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run_id,
            "route_id": payload.get("route_id"),
            "executor": payload.get("executor"),
            "worker_id": worker_id,
            "worker_command_id": worker_command_id,
            "attempts": job.attempts,
        },
    )
    if run is not None and run.status == ExecutionStatus.QUEUED:
        run.status = ExecutionStatus.RUNNING
        if run.started_at is None:
            run.started_at = now
        if settings is not None:
            update_execution_run_harness(
                run,
                settings,
                task_status="running",
                current_step_id="3",
                actor=f"worker:{worker_id}",
                event_type="step_started",
                message="worker claimed execution job and adapter execution started",
                payload={
                    "job_id": job.job_id,
                    "route_id": payload.get("route_id"),
                    "executor": payload.get("executor"),
                    "worker_id": worker_id,
                },
            )
        record_audit_event(
            session,
            trace_id=trace_id,
            actor=f"worker:{worker_id}",
            action="execution_run_started",
            resource_type="execution_run",
            resource_id=run_id,
            outcome=AuditOutcome.SUCCESS,
            details={"job_id": job.job_id, "route_id": payload.get("route_id"), "executor": payload.get("executor")},
        )
    session.flush()

    return ClaimedExecutionJob(
        job_id=job.job_id,
        run_id=str(run_id or ""),
        trace_id=trace_id,
        route_id=payload.get("route_id"),
        executor=str(payload.get("executor") or "manual"),
        env_id=str(payload.get("env_id") or (run.env_id if run is not None else "")),
        data_bundle_ids=list(payload.get("data_bundle_ids") or []),
        payload=payload,
    )


def _complete_execution_job(
    session: Session,
    settings: Settings,
    worker_id: str,
    claimed: ClaimedExecutionJob,
) -> None:
    """把执行作业标记为完成，写入结果、产物、指标和审计事件。"""
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == claimed.run_id))
    job = session.scalar(select(JobQueue).where(JobQueue.job_id == claimed.job_id))
    if run is None or job is None:
        raise RuntimeError(f"execution job {claimed.job_id!r} lost its backing rows")
    bind_session_tenant(session, run.tenant_id)

    run_dir = _job_directory(settings, claimed.run_id)
    cancellation_file = execution_run_cancellation_file(settings, claimed.run_id)
    run.metrics_json = {
        **run.metrics_json,
        "worker_id": worker_id,
        "artifact_dir": str(run_dir),
        "cancellation_file": str(cancellation_file),
        "job_id": claimed.job_id,
    }
    session.flush()
    if _execution_run_cancel_requested(run, cancellation_file):
        _cancel_execution_job(session, settings, worker_id, claimed, "cancel requested before adapter start")
        return

    # Enrich adapter input with environment, data bundle, spec, case, and BDD.
    context_payload = _execution_context_payload(session, run)
    if context_payload.get("feature_hash") and not run.feature_file_hash:
        run.feature_file_hash = str(context_payload["feature_hash"])
    adapter = ExecutionAdapterRegistry(settings=settings).get(run.executor)

    # Workbench requests can expose a bounded, cancellable preparation window
    # so the desktop shell can show live progress and exercise the same
    # cancellation file used by long-running adapters.
    workbench_delay_ms = int(claimed.payload.get("workbench_delay_ms") or 0)
    if workbench_delay_ms > 0:
        elapsed_ms = 0
        while elapsed_ms < min(workbench_delay_ms, 30_000):
            if _execution_run_cancel_requested(run, cancellation_file):
                _cancel_execution_job(session, settings, worker_id, claimed, "cancel requested during workbench preparation")
                return
            elapsed_ms = min(workbench_delay_ms, elapsed_ms + 100)
            update_execution_run_harness(
                run,
                settings,
                task_status="running",
                current_step_id="3",
                actor=f"worker:{worker_id}",
                event_type="stdout",
                message=f"workbench preparation {elapsed_ms}/{workbench_delay_ms} ms",
                payload={
                    "level": "stdout",
                    "progress": min(80, int(elapsed_ms * 80 / workbench_delay_ms)),
                    "elapsed_ms": elapsed_ms,
                },
            )
            time.sleep(0.1)

    if settings is not None:
        update_execution_run_harness(
            run,
            settings,
            task_status="running",
            current_step_id="3",
            actor=f"worker:{worker_id}",
            event_type="tool_call",
            message="execution adapter invoked",
            payload={
                "job_id": claimed.job_id,
                "route_id": claimed.route_id,
                "executor": run.executor,
                "adapter": adapter.adapter_name,
                "worker_id": worker_id,
                "artifact_dir": str(run_dir),
            },
        )

    adapter_result = adapter.execute(
        ExecutionAdapterRequest(
            run_id=run.run_id,
            trace_id=run.trace_id,
            case_id=run.case_id,
            case_version=run.case_version,
            executor=run.executor,
            env_id=run.env_id,
            data_bundle_ids=run.data_bundle_ids_json,
            artifact_dir=run_dir,
            payload={
                **context_payload,
                **claimed.payload,
                "job_id": claimed.job_id,
                "route_id": claimed.route_id,
                "worker_id": worker_id,
                "cancellation_file": str(cancellation_file),
            },
        )
    )

    # Persist adapter output in summary fields, denormalized manifest, and
    # normalized ExecutionRunArtifact rows.
    run.artifacts_json = {
        **run.artifacts_json,
        **adapter_result.artifact_manifest,
    }
    harness_verify = dict((run.harness_json or {}).get("verify") or {})
    verify_profile = dict(harness_verify.get("profile") or {})
    verify_profile_name = str(verify_profile.get("name") or run.executor)
    cancel_payload = _read_cancellation_payload(cancellation_file)
    metrics = {
        **run.metrics_json,
        "worker_id": worker_id,
        "worker_completed_at": adapter_result.finished_at.isoformat(),
        "execution_outcome": adapter_result.status.value,
        **adapter_result.metrics,
    }
    if cancel_payload:
        metrics.update(
            {
                "cancel_requested": True,
                "cancel_requested_at": cancel_payload.get("requested_at"),
                "cancel_requested_by": cancel_payload.get("requested_by"),
                "cancel_reason": cancel_payload.get("reason"),
                "cancel_requested_batch_id": cancel_payload.get("batch_id"),
                "cancel_requested_worker_command_id": cancel_payload.get("worker_command_id"),
            }
        )
    if adapter_result.error_message:
        metrics["adapter_error_message"] = adapter_result.error_message
    run.metrics_json = metrics
    run.status = adapter_result.status
    run.started_at = run.started_at or adapter_result.started_at
    run.finished_at = adapter_result.finished_at
    run.failure_count = adapter_result.failure_count

    harness_task_status = _harness_task_status_from_execution_status(adapter_result.status)
    harness_event_type = (
        "verification_passed"
        if adapter_result.status in {ExecutionStatus.PASSED, ExecutionStatus.SKIPPED}
        else "verification_failed"
        if adapter_result.status in {ExecutionStatus.FAILED, ExecutionStatus.ERROR}
        else "completed"
    )
    update_execution_run_harness(
        run,
        settings,
        task_status=harness_task_status,
        current_step_id="4" if harness_task_status in {"completed", "failed"} else "2",
        actor=f"worker:{worker_id}",
        event_type=harness_event_type,
        message=f"execution run finished with status {adapter_result.status.value}",
        payload={
            "job_id": claimed.job_id,
            "route_id": claimed.route_id,
            "executor": run.executor,
            "adapter": adapter_result.metrics.get("adapter_name"),
            "status": adapter_result.status.value,
            "failure_count": adapter_result.failure_count,
            "artifact_types": [artifact.artifact_type for artifact in adapter_result.artifacts],
        },
    )

    for artifact in adapter_result.artifacts:
        artifact_metadata = dict(artifact.metadata or {})
        artifact_metadata.update(
            {
                "generated_by": worker_id,
                "job_id": claimed.job_id,
                "route_id": claimed.route_id,
                "artifact_type": artifact.artifact_type,
                "artifact_role": artifact_metadata.get("evidence_role") or artifact.artifact_type,
                "executor": run.executor,
                "verify_profile": verify_profile_name,
                "run_status": adapter_result.status.value,
                "content_hash": artifact.hash,
                "size_bytes": artifact.path.stat().st_size if artifact.path.exists() else None,
            }
        )
        session.add(ExecutionRunArtifact(
            run_id=run.run_id,
            artifact_type=artifact.artifact_type,
            path=str(artifact.path),
            hash=artifact.hash,
            metadata_json=artifact_metadata,
        ))
    if adapter_result.status in {ExecutionStatus.ERROR, ExecutionStatus.FAILED}:
        # Failed executions become visible operational alerts immediately.
        record_system_alert(
            session,
            trace_id=claimed.trace_id,
            severity="error",
            category="execution_run_failed",
            resource_type="execution_run",
            resource_id=claimed.run_id,
            message=adapter_result.error_message or f"execution run {claimed.run_id} finished with {adapter_result.status.value}",
            details={
                "job_id": claimed.job_id,
                "route_id": claimed.route_id,
                "executor": run.executor,
                "adapter": adapter_result.metrics.get("adapter_name"),
                "status": adapter_result.status.value,
                "error_message": adapter_result.error_message,
            },
            source="execution_worker",
            created_by=f"worker:{worker_id}",
        )
    job.status = JOB_STATUS_CANCELLED if adapter_result.status == ExecutionStatus.CANCELLED else JOB_STATUS_COMPLETED
    job.lock_owner = None
    job.locked_at = None
    job.last_error = None

    record_audit_event(
        session,
        trace_id=claimed.trace_id,
        actor=f"worker:{worker_id}",
        action="execution_run_completed",
        resource_type="execution_run",
        resource_id=claimed.run_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "job_id": claimed.job_id,
            "route_id": claimed.route_id,
            "executor": run.executor,
            "adapter": adapter_result.metrics.get("adapter_name"),
            "status": adapter_result.status.value,
            "artifact_hashes": {
                artifact.artifact_type: artifact.hash
                for artifact in adapter_result.artifacts
                if artifact.hash
            },
        },
    )
    record_audit_event(
        session,
        trace_id=claimed.trace_id,
        actor=f"worker:{worker_id}",
        action="job_queue_completed",
        resource_type="job_queue",
        resource_id=claimed.job_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": claimed.run_id,
            "route_id": claimed.route_id,
            "executor": run.executor,
            "status": job.status,
            "adapter": adapter_result.metrics.get("adapter_name"),
            "failure_count": run.failure_count,
        },
    )
    maybe_auto_publish_ci_gate_for_run(
        session,
        run,
        actor=ActorContext(
            actor=f"worker:{worker_id}",
            roles=("executor", "qa_lead"),
            auth_type="worker",
            authenticated=True,
        ),
    )


def _execution_run_cancel_requested(run: ExecutionRun, cancellation_file: Path) -> bool:
    """检查执行 run 是否已经收到取消信号。"""
    metrics = dict(run.metrics_json or {})
    return bool(metrics.get("cancel_requested")) or cancellation_file.exists()


def _read_cancellation_payload(cancellation_file: Path) -> dict[str, Any]:
    """读取取消文件中的原因、操作者和时间戳，非法 JSON 时返回空字典。"""
    if not cancellation_file.exists():
        return {}
    try:
        value = json.loads(cancellation_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _cancel_execution_job(
    session: Session,
    settings: Settings,
    worker_id: str,
    claimed: ClaimedExecutionJob,
    reason: str,
) -> None:
    """写入或读取执行作业取消信号，并让 worker 在安全检查点停止后续动作。"""
    now = utcnow()
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == claimed.run_id))
    job = session.scalar(select(JobQueue).where(JobQueue.job_id == claimed.job_id))
    if run is not None:
        bind_session_tenant(session, run.tenant_id)
    elif job is not None:
        bind_session_tenant(session, job.tenant_id)
    if job is not None:
        job.status = JOB_STATUS_CANCELLED
        job.lock_owner = None
        job.locked_at = None
        job.last_error = reason
    if run is not None:
        bind_session_tenant(session, run.tenant_id)
        run.status = ExecutionStatus.CANCELLED
        run.finished_at = now
        run.failure_count = 0
        run.metrics_json = {
            **run.metrics_json,
            "worker_id": worker_id,
            "worker_cancelled_at": now.isoformat(),
            "execution_outcome": ExecutionStatus.CANCELLED.value,
            "cancel_reason": reason,
        }
        update_execution_run_harness(
            run,
            settings,
            task_status="cancelled",
            current_step_id="2",
            actor=f"worker:{worker_id}",
            event_type="error",
            message=reason,
            payload={
                "job_id": claimed.job_id,
                "route_id": claimed.route_id,
                "executor": claimed.executor,
                "reason": reason,
            },
        )
    record_audit_event(
        session,
        trace_id=claimed.trace_id,
        actor=f"worker:{worker_id}",
        action="execution_run_cancelled",
        resource_type="execution_run",
        resource_id=claimed.run_id,
        outcome=AuditOutcome.SUCCESS,
        details={"job_id": claimed.job_id, "reason": reason},
    )
    record_audit_event(
        session,
        trace_id=claimed.trace_id,
        actor=f"worker:{worker_id}",
        action="job_queue_cancelled",
        resource_type="job_queue",
        resource_id=claimed.job_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": claimed.run_id,
            "route_id": claimed.route_id,
            "executor": claimed.executor,
            "reason": reason,
        },
    )


def _fail_execution_job(
    session: Session,
    settings: Settings,
    worker_id: str,
    claimed: ClaimedExecutionJob,
    error: Exception,
) -> None:
    """把执行作业标记为失败，并记录错误摘要和失败审计事件。"""
    now = utcnow()
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == claimed.run_id))
    job = session.scalar(select(JobQueue).where(JobQueue.job_id == claimed.job_id))
    if run is not None:
        bind_session_tenant(session, run.tenant_id)
    elif job is not None:
        bind_session_tenant(session, job.tenant_id)
    if job is not None:
        job.status = JOB_STATUS_FAILED
        job.lock_owner = None
        job.locked_at = None
        job.last_error = str(error)
    if run is not None:
        bind_session_tenant(session, run.tenant_id)
        run.status = ExecutionStatus.ERROR
        run.finished_at = now
        run.metrics_json = {
            **run.metrics_json,
            "worker_id": worker_id,
            "worker_failed_at": now.isoformat(),
            "execution_outcome": "error",
            "error": str(error),
        }
        update_execution_run_harness(
            run,
            settings,
            task_status="failed",
            current_step_id="4",
            actor=f"worker:{worker_id}",
            event_type="error",
            message=str(error),
            payload={
                "job_id": claimed.job_id,
                "route_id": claimed.route_id,
                "executor": claimed.executor,
                "error": str(error),
            },
        )
    record_audit_event(
        session,
        trace_id=claimed.trace_id,
        actor=f"worker:{worker_id}",
        action="execution_run_failed",
        resource_type="execution_run",
        resource_id=claimed.run_id,
        outcome=AuditOutcome.FAILED,
        details={"job_id": claimed.job_id, "error": str(error)},
    )
    record_audit_event(
        session,
        trace_id=claimed.trace_id,
        actor=f"worker:{worker_id}",
        action="job_queue_failed",
        resource_type="job_queue",
        resource_id=claimed.job_id,
        outcome=AuditOutcome.FAILED,
        details={
            "run_id": claimed.run_id,
            "route_id": claimed.route_id,
            "executor": claimed.executor,
            "error": str(error),
        },
    )
    record_system_alert(
        session,
        trace_id=claimed.trace_id,
        severity="error",
        category="execution_run_failed",
        resource_type="execution_run",
        resource_id=claimed.run_id,
        message=str(error),
        details={
            "job_id": claimed.job_id,
            "route_id": claimed.route_id,
            "executor": claimed.executor,
            "error": str(error),
        },
        source="execution_worker",
        created_by=f"worker:{worker_id}",
    )


def process_pending_execution_jobs_once(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    worker_id: str | None = None,
    max_jobs: int = 1,
    target_run_id: str | None = None,
    target_run_ids: list[str] | None = None,
    worker_command_id: str | None = None,
) -> int:
    """单轮领取并处理一个待执行作业，供 worker loop 和测试调用。"""

    worker_id = worker_id or f"worker-{uuid4().hex[:8]}"
    processed = 0
    for _ in range(max_jobs):
        with session_factory() as session:
            claimed = _claim_next_execution_job(
                session,
                worker_id,
                utcnow(),
                settings=settings,
                target_run_id=target_run_id,
                target_run_ids=target_run_ids,
                worker_command_id=worker_command_id,
            )
            session.commit()
        if claimed is None:
            break

        try:
            with session_factory() as session:
                _complete_execution_job(session, settings, worker_id, claimed)
                session.commit()
            processed += 1
        except Exception as exc:  # pragma: no cover - exercised via failure paths
            with session_factory() as session:
                _fail_execution_job(session, settings, worker_id, claimed, exc)
                session.commit()
    return processed


def _select_next_worker_command_id(session: Session, command_types: tuple[str, ...] | None = None) -> str | None:
    """按优先级和创建时间选择下一个待处理后台命令 ID。"""
    query = select(WorkerCommand.command_id).where(WorkerCommand.status == WORKER_COMMAND_STATUS_QUEUED)
    if command_types:
        query = query.where(WorkerCommand.command_type.in_(command_types))
    query = query.order_by(WorkerCommand.created_at.asc(), WorkerCommand.command_id.asc()).limit(1).with_for_update(skip_locked=True)
    command_id = session.scalar(query)
    return str(command_id) if command_id else None


def process_pending_worker_commands_once(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    worker_id: str | None = None,
    max_commands: int = 1,
    command_types: tuple[str, ...] | None = None,
) -> int:
    """单轮领取并处理一个后台命令，返回是否实际执行。"""

    worker_id = worker_id or f"worker-{uuid4().hex[:8]}"
    processed = 0
    for _ in range(max(1, max_commands)):
        with session_factory() as session:
            command_id = _select_next_worker_command_id(session, command_types)
        if command_id is None:
            break
        processed += process_worker_command(
            session_factory,
            settings,
            command_id=command_id,
            worker_id=worker_id,
        )
    return processed


def _csv_values(value: str | None) -> list[str]:
    """把逗号分隔配置解析为去空白的字符串列表。"""
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _scheduled_code_repair_status_sync_payload(settings: Settings, *, limit: int | None = None) -> dict[str, Any]:
    """生成定时代码修复状态同步命令的 payload，限定批量大小和触发来源。"""
    max_changes = int(limit if limit is not None else settings.code_repair_status_sync_limit)
    max_changes = max(1, min(max_changes, 500))
    payload: dict[str, Any] = {
        "scheduled": True,
        "source": "worker_loop",
        "limit": max_changes,
    }
    statuses = _csv_values(settings.code_repair_status_sync_statuses)
    if statuses:
        payload["statuses"] = statuses
    return payload


def _has_active_code_repair_status_sync_command(session: Session) -> bool:
    """判断队列里是否已有活跃的代码修复状态同步命令，避免重复入队。"""
    command_id = session.scalar(
        select(WorkerCommand.command_id)
        .where(
            WorkerCommand.command_type == "sync_code_repair_statuses",
            WorkerCommand.status.in_((WORKER_COMMAND_STATUS_QUEUED, WORKER_COMMAND_STATUS_RUNNING)),
        )
        .limit(1)
    )
    return command_id is not None


def enqueue_scheduled_code_repair_status_sync(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    worker_id: str,
    limit: int | None = None,
) -> str | None:
    """在 worker 循环中按间隔投递代码修复状态同步命令。"""
    with session_factory() as session:
        if _has_active_code_repair_status_sync_command(session):
            return None
        command = create_worker_command(
            session,
            WorkerCommandCreate(
                command_type="sync_code_repair_statuses",
                worker_id=worker_id,
                max_jobs=1,
                payload=_scheduled_code_repair_status_sync_payload(settings, limit=limit),
            ),
            ActorContext(
                actor=f"worker:{worker_id}",
                roles=("executor", "qa_lead"),
                auth_type="worker",
                authenticated=True,
            ),
        )
        session.commit()
        return command.command_id


def process_worker_command(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    command_id: str,
    worker_id: str | None = None,
) -> int:
    """根据后台命令类型分发到执行、治理、修复、CI 或清理流程。"""
    with session_factory() as session:
        command = session.scalar(
            select(WorkerCommand).where(WorkerCommand.command_id == command_id).with_for_update(skip_locked=True)
        )
        if command is None:
            raise RuntimeError(f"worker command {command_id!r} not found")
        if command.status != WORKER_COMMAND_STATUS_QUEUED:
            return int((command.result_json or {}).get("processed_jobs") or 0)

        worker_id = worker_id or command.worker_id
        bind_session_tenant(session, command.tenant_id)
        command.worker_id = worker_id
        max_jobs = command.max_jobs
        target_run_id = command.target_run_id
        command_type = command.command_type
        command_payload = dict(command.payload_json or {})
        target_run_ids = _target_run_ids_from_command_payload(target_run_id, command_payload)
        now = utcnow()
        command.status = WORKER_COMMAND_STATUS_RUNNING
        command.started_at = now
        command.error = None
        command.result_json = {}
        record_audit_event(
            session,
            trace_id=command.trace_id,
            actor=f"worker:{command.worker_id}",
            action="worker_command_started",
            resource_type="worker_command",
            resource_id=command.command_id,
            outcome=AuditOutcome.SUCCESS,
            details={
                "command_type": command_type,
                "worker_id": worker_id,
                "max_jobs": max_jobs,
                "target_run_id": target_run_id,
                "target_run_ids": target_run_ids,
            },
        )
        session.commit()

    command_result: dict[str, Any] = {}
    try:
        # Each command type delegates to an application service and records a
        # compact result payload back onto the WorkerCommand row.
        if command_type not in WORKER_COMMAND_TYPES_SET:
            raise RuntimeError(f"unsupported worker command type {command_type!r}")
        if command_type == "run_once":
            processed = process_pending_execution_jobs_once(
                session_factory,
                settings,
                worker_id=worker_id,
                max_jobs=max_jobs,
                target_run_id=target_run_id,
                target_run_ids=target_run_ids,
                worker_command_id=command_id,
            )
        elif command_type == "result_governance":
            if not target_run_id:
                raise RuntimeError("result_governance worker command requires target_run_id")
            with session_factory() as session:
                generated = generate_result_governance_for_run(
                    session,
                    target_run_id,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "reviewer"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    settings,
                )
                command_result = generated.command_result()
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "auto_healing":
            if not target_run_id:
                raise RuntimeError("auto_healing worker command requires target_run_id")
            with session_factory() as session:
                command_result = run_auto_healing_for_run(
                    session,
                    target_run_id,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "repair_advisor", "reviewer", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    settings,
                    payload={**command_payload, "worker_command_id": command_id},
                )
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "repair_suggestion":
            if not target_run_id:
                raise RuntimeError("repair_suggestion worker command requires target_run_id")
            with session_factory() as session:
                generated = generate_repair_suggestion_for_run(
                    session,
                    target_run_id,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "repair_advisor"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    settings,
                )
                command_result = generated.command_result()
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "dry_run":
            if not target_run_id:
                raise RuntimeError("dry_run worker command requires target_run_id")
            with session_factory() as session:
                generated = generate_dry_run_for_run(
                    session,
                    target_run_id,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "repair_advisor"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload=command_payload,
                )
                command_result = generated.command_result()
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "apply_repair_suggestion":
            if not target_run_id:
                raise RuntimeError("apply_repair_suggestion worker command requires target_run_id")
            with session_factory() as session:
                command_result = apply_repair_suggestion_for_run(
                    session,
                    target_run_id,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "repair_advisor"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload={**command_payload, "worker_command_id": command_id},
                )
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "apply_code_repair":
            if not target_run_id:
                raise RuntimeError("apply_code_repair worker command requires target_run_id")
            with session_factory() as session:
                command_result = apply_code_repair_change_for_run(
                    session,
                    target_run_id,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "repair_advisor"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload={**command_payload, "worker_command_id": command_id},
                )
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "open_code_repair_pr":
            if not target_run_id:
                raise RuntimeError("open_code_repair_pr worker command requires target_run_id")
            with session_factory() as session:
                command_result = open_code_repair_pull_request_for_run(
                    session,
                    target_run_id,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload={**command_payload, "worker_command_id": command_id},
                )
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "merge_code_repair":
            if not target_run_id:
                raise RuntimeError("merge_code_repair worker command requires target_run_id")
            with session_factory() as session:
                command_result = merge_code_repair_change_for_run(
                    session,
                    target_run_id,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload={**command_payload, "worker_command_id": command_id},
                )
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "sync_code_repair_status":
            if not target_run_id:
                raise RuntimeError("sync_code_repair_status worker command requires target_run_id")
            with session_factory() as session:
                command_result = sync_code_repair_change_status_for_run(
                    session,
                    target_run_id,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload={**command_payload, "worker_command_id": command_id},
                )
                session.commit()
            processed = int(command_result.get("processed_runs") or 1)
        elif command_type == "sync_code_repair_statuses":
            with session_factory() as session:
                command_result = sync_code_repair_change_statuses(
                    session,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload={**command_payload, "worker_command_id": command_id, "trace_id": command_payload.get("trace_id")},
                )
                session.commit()
            processed = int(command_result.get("processed_changes") or 0)
        elif command_type == "cleanup_artifacts":
            with session_factory() as session:
                command_result = cleanup_artifacts(
                    session,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload=command_payload,
                )
                session.commit()
            processed = int(command_result.get("processed_jobs") or command_result.get("processed_artifacts") or 0)
        elif command_type == "generate_functional_cases":
            source_id = str(command_payload.get("source_id") or "").strip()
            if not source_id:
                raise RuntimeError("generate_functional_cases worker command requires payload.source_id")
            with session_factory() as session:
                command_result = generate_functional_cases_for_source(
                    session,
                    source_id,
                    settings,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor", "qa_lead"),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    payload=command_payload,
                )
                session.commit()
            processed = int(command_result.get("processed_sources") or 1)
        elif command_type == "reconcile_stale_executions":
            with session_factory() as session:
                command_result = reconcile_stale_executions(
                    session,
                    ActorContext(
                        actor=f"worker:{worker_id}",
                        roles=("executor",),
                        auth_type="worker",
                        authenticated=True,
                    ),
                    stale_after_seconds=int(command_payload.get("stale_after_seconds") or 1800),
                    limit=int(command_payload.get("limit") or max_jobs),
                    dry_run=bool(command_payload.get("dry_run") or False),
                )
                session.commit()
            processed = int(command_result.get("processed_jobs") or 0)
        else:
            raise RuntimeError(f"unsupported worker command type {command_type!r}")
    except Exception as exc:
        with session_factory() as session:
            command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == command_id))
            if command is not None:
                bind_session_tenant(session, command.tenant_id)
                now = utcnow()
                command.status = WORKER_COMMAND_STATUS_FAILED
                command.finished_at = now
                command.error = str(exc)
                command.result_json = {"processed_jobs": 0}
                record_audit_event(
                    session,
                    trace_id=command.trace_id,
                    actor=f"worker:{command.worker_id}",
                    action="worker_command_failed",
                    resource_type="worker_command",
                    resource_id=command.command_id,
                    outcome=AuditOutcome.FAILED,
                    details={"error": str(exc)},
                )
                command_payload = dict(command.payload_json or {})
                code_change_id = str(command_payload.get("code_change_id") or command_payload.get("change_id") or "").strip()
                if command.command_type in {
                    "apply_code_repair",
                    "open_code_repair_pr",
                    "merge_code_repair",
                    "sync_code_repair_status",
                } and code_change_id:
                    record_audit_event(
                        session,
                        trace_id=command.trace_id,
                        actor=f"worker:{command.worker_id}",
                        action="code_repair_worker_command_failed",
                        resource_type="code_repair_change",
                        resource_id=code_change_id,
                        outcome=AuditOutcome.FAILED,
                        details={
                            "command_id": command.command_id,
                            "command_type": command.command_type,
                            "target_run_id": command.target_run_id,
                            "error": str(exc),
                        },
                    )
                record_system_alert(
                    session,
                    trace_id=command.trace_id,
                    severity="error",
                    category="worker_command_failed",
                    resource_type="worker_command",
                    resource_id=command.command_id,
                    message=str(exc),
                    details={
                        "command_type": command.command_type,
                        "target_run_id": command.target_run_id,
                        "worker_id": command.worker_id,
                    },
                    source="worker_command_executor",
                    created_by=f"worker:{command.worker_id}",
                )
                session.commit()
        raise

    with session_factory() as session:
        command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == command_id))
        if command is not None:
            bind_session_tenant(session, command.tenant_id)
            now = utcnow()
            cancel_requested = command.status == WORKER_COMMAND_STATUS_CANCEL_REQUESTED
            command.status = WORKER_COMMAND_STATUS_CANCELLED if cancel_requested else WORKER_COMMAND_STATUS_COMPLETED
            command.finished_at = now
            command.result_json = {
                "processed_jobs": processed,
                "target_run_id": command.target_run_id,
                "target_job_id": command.target_job_id,
                **({"cancelled": True} if cancel_requested else {}),
                **command_result,
            }
            command.error = None
            record_audit_event(
                session,
                trace_id=command.trace_id,
                actor=f"worker:{command.worker_id}",
                action="worker_command_cancelled" if cancel_requested else "worker_command_completed",
                resource_type="worker_command",
                resource_id=command.command_id,
                outcome=AuditOutcome.SUCCESS,
                details={
                    "command_type": command.command_type,
                    "status": command.status,
                    "processed_jobs": processed,
                    "worker_id": command.worker_id,
                    "target_run_id": command.target_run_id,
                    "target_job_id": command.target_job_id,
                    **command_result,
                },
            )
            session.commit()
    return processed


def run_worker_loop(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    worker_id: str | None = None,
    poll_interval: float = 1.0,
    sync_code_repair_statuses_interval: float | None = None,
    sync_code_repair_statuses_limit: int | None = None,
    stop_event: Event | None = None,
    wake_event: Event | None = None,
) -> None:
    """持续轮询执行作业和后台命令，并按间隔投递定时同步任务。"""

    worker_id = worker_id or f"worker-{uuid4().hex[:8]}"
    status_sync_interval = (
        float(settings.code_repair_status_sync_interval_seconds)
        if sync_code_repair_statuses_interval is None
        else float(sync_code_repair_statuses_interval)
    )
    next_status_sync_at = time.monotonic() if status_sync_interval > 0 else None
    while stop_event is None or not stop_event.is_set():
        processed = process_pending_worker_commands_once(
            session_factory,
            settings,
            worker_id=worker_id,
            max_commands=1,
        )
        if processed == 0:
            processed = process_pending_execution_jobs_once(
                session_factory,
                settings,
                worker_id=worker_id,
                max_jobs=1,
            )
        now = time.monotonic()
        if next_status_sync_at is not None and now >= next_status_sync_at:
            command_id = enqueue_scheduled_code_repair_status_sync(
                session_factory,
                settings,
                worker_id=worker_id,
                limit=sync_code_repair_statuses_limit,
            )
            if command_id:
                processed += process_worker_command(
                    session_factory,
                    settings,
                    command_id=command_id,
                    worker_id=worker_id,
                )
            next_status_sync_at = now + status_sync_interval
        if processed == 0:
            if wake_event is not None:
                wake_event.wait(max(poll_interval, 0.01))
                wake_event.clear()
            elif stop_event is not None:
                stop_event.wait(max(poll_interval, 0.01))
            else:
                time.sleep(poll_interval)


def main() -> None:
    """解析命令行参数并串联后台 worker主流程，异常时以非零退出码暴露给调用方。"""
    parser = argparse.ArgumentParser(description="Poll the MySQL job queue and execute pending runs.")
    parser.add_argument("--once", action="store_true", help="Process available jobs and exit.")
    parser.add_argument("--worker-id", default=None, help="Stable worker identifier for logs and audit records.")
    parser.add_argument("--poll-interval", type=float, default=1.0, help="Seconds to sleep when no jobs are available.")
    parser.add_argument("--max-jobs", type=int, default=1, help="Maximum jobs to process when --once is set.")
    parser.add_argument(
        "--sync-code-repair-statuses-interval",
        type=float,
        default=None,
        help="Seconds between scheduled PR/MR status sync commands. Uses CODE_REPAIR_STATUS_SYNC_INTERVAL_SECONDS when omitted.",
    )
    parser.add_argument(
        "--sync-code-repair-statuses-limit",
        type=int,
        default=None,
        help="Maximum code repair changes per scheduled PR/MR status sync command.",
    )
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(
        engine,
        default_tenant_id=settings.auth_default_tenant_id,
        settings=settings,
    )
    if session_factory is None:
        raise SystemExit("DATABASE_URL is not configured")

    if args.once:
        processed_commands = process_pending_worker_commands_once(
            session_factory,
            settings,
            worker_id=args.worker_id,
            max_commands=args.max_jobs,
        )
        processed_jobs = process_pending_execution_jobs_once(
            session_factory,
            settings,
            worker_id=args.worker_id,
            max_jobs=args.max_jobs,
        )
        print(f"processed={processed_commands + processed_jobs}")
        return

    run_worker_loop(
        session_factory,
        settings,
        worker_id=args.worker_id,
        poll_interval=args.poll_interval,
        sync_code_repair_statuses_interval=args.sync_code_repair_statuses_interval,
        sync_code_repair_statuses_limit=args.sync_code_repair_statuses_limit,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
