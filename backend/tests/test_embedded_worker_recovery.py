from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from ai_test_platform.application.execution_control import execution_run_cancellation_file
from ai_test_platform.application.execution_reconciliation import recover_interrupted_worker_jobs
from ai_test_platform.infrastructure.db.base import Base, utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, JobQueue, WorkerCommand
from ai_test_platform.infrastructure.db.session import create_db_engine, create_session_factory
from ai_test_platform.settings import Settings


def test_recovery_requeues_owned_jobs_preserves_cancellation_and_ignores_other_workers(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'worker.sqlite3'}",
        artifact_root=str(tmp_path / "artifacts"),
        embedded_worker_enabled=True,
        embedded_worker_id="desktop-sidecar",
    )
    engine = create_db_engine(settings.database_url)
    assert engine is not None
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine, settings=settings)
    assert session_factory is not None

    recovered_run = _run("RUN-RECOVER-001")
    cancelled_run = _run("RUN-CANCEL-001")
    foreign_run = _run("RUN-FOREIGN-001")
    recovered_command = _command("CMD-RECOVER-001", recovered_run.run_id)
    cancelled_command = _command("CMD-CANCEL-001", cancelled_run.run_id)
    foreign_command = _command("CMD-FOREIGN-001", foreign_run.run_id, worker_id="external-worker")

    with session_factory() as session:
        session.add_all([recovered_run, cancelled_run, foreign_run])
        session.add_all([recovered_command, cancelled_command, foreign_command])
        session.add_all(
            [
                _job("JOB-RECOVER-001", recovered_run, recovered_command, "desktop-sidecar"),
                _job("JOB-CANCEL-001", cancelled_run, cancelled_command, "desktop-sidecar"),
                _job("JOB-FOREIGN-001", foreign_run, foreign_command, "external-worker"),
            ]
        )
        session.commit()

    cancellation_file = execution_run_cancellation_file(settings, cancelled_run.run_id)
    cancellation_file.parent.mkdir(parents=True, exist_ok=True)
    cancellation_file.write_text('{"requested": true}\n', encoding="utf-8")

    with session_factory() as session:
        result = recover_interrupted_worker_jobs(session, settings, "desktop-sidecar")
        session.commit()

    assert result["recovered_count"] == 1
    assert result["cancelled_count"] == 1
    assert result["recovered"][0]["job_id"] == "JOB-RECOVER-001"
    assert result["cancelled"][0]["job_id"] == "JOB-CANCEL-001"

    with session_factory() as session:
        jobs = {job.job_id: job for job in session.scalars(select(JobQueue))}
        runs = {run.run_id: run for run in session.scalars(select(ExecutionRun))}
        commands = {command.command_id: command for command in session.scalars(select(WorkerCommand))}

    assert jobs["JOB-RECOVER-001"].status == "queued"
    assert jobs["JOB-RECOVER-001"].lock_owner is None
    assert runs["RUN-RECOVER-001"].status == "queued"
    assert runs["RUN-RECOVER-001"].started_at is None
    assert commands["CMD-RECOVER-001"].status == "queued"

    assert jobs["JOB-CANCEL-001"].status == "cancelled"
    assert jobs["JOB-CANCEL-001"].lock_owner is None
    assert runs["RUN-CANCEL-001"].status == "cancelled"
    assert runs["RUN-CANCEL-001"].finished_at is not None
    assert commands["CMD-CANCEL-001"].status == "cancelled"

    assert jobs["JOB-FOREIGN-001"].status == "running"
    assert jobs["JOB-FOREIGN-001"].lock_owner == "external-worker"
    assert runs["RUN-FOREIGN-001"].status == "running"
    assert commands["CMD-FOREIGN-001"].status == "running"


def _run(run_id: str) -> ExecutionRun:
    return ExecutionRun(
        run_id=run_id,
        trace_id=run_id.replace("RUN", "TRACE"),
        case_id=run_id.replace("RUN", "CASE"),
        case_version=1,
        executor="playwright_agent",
        env_id="desktop",
        data_bundle_ids_json=[],
        status="running",
        failure_count=0,
        started_at=utcnow(),
        harness_json={},
        artifacts_json={},
        metrics_json={},
    )


def _command(command_id: str, run_id: str, *, worker_id: str = "desktop-sidecar") -> WorkerCommand:
    return WorkerCommand(
        command_id=command_id,
        command_type="execute_run",
        status="running",
        requested_by="desktop:test-asset-workbench",
        trace_id=run_id.replace("RUN", "TRACE"),
        worker_id=worker_id,
        target_run_id=run_id,
        target_job_id=command_id.replace("CMD", "JOB"),
        max_jobs=1,
        payload_json={},
        result_json={},
        started_at=utcnow(),
    )


def _job(job_id: str, run: ExecutionRun, command: WorkerCommand, worker_id: str) -> JobQueue:
    return JobQueue(
        job_id=job_id,
        job_type="execution_run_execute",
        status="running",
        priority=0,
        payload_json={"run_id": run.run_id, "trace_id": run.trace_id},
        worker_command_id=command.command_id,
        locked_at=utcnow(),
        lock_owner=worker_id,
        attempts=1,
    )
