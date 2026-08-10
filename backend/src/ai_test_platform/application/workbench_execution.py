"""Desktop workbench execution entrypoint and read models.

The workbench binds validated schema/example files to the existing execution
queue and adapter registry. It deliberately does not introduce a second
executor or accept arbitrary commands from the desktop shell.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import WorkbenchExecutionRequest
from ai_test_platform.application.common import make_id, normalize_trace_id
from ai_test_platform.application.execution_control import (
    execution_run_cancellation_file,
    write_execution_run_cancellation_file,
)
from ai_test_platform.application.execution_harness import update_execution_run_harness
from ai_test_platform.application.execution_run import get_execution_run_trace_events
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import (
    ExecutionBatch,
    ExecutionRun,
    ExecutionRunArtifact,
    JobQueue,
    WorkerCommand,
)
from ai_test_platform.infrastructure.db.models.test_case import EnvProfile
from ai_test_platform.settings import Settings


SUPPORTED_SCHEMA_EXECUTORS: dict[str, str | None] = {
    "workbench_execution.schema.json": None,
    "execution_run.schema.json": None,
    "hercules_run_request.schema.json": "hercules",
    "appium_run_request.schema.json": "appium",
    "unit_runner_request.schema.json": "unit_runner",
}
SUPPORTED_EXECUTORS = {"hercules", "playwright_agent", "appium", "api_direct", "unit_runner", "manual"}
ACTIVE_STATUSES = {ExecutionStatus.QUEUED.value, ExecutionStatus.RUNNING.value}
TERMINAL_STATUSES = {
    ExecutionStatus.PASSED.value,
    ExecutionStatus.FAILED.value,
    ExecutionStatus.ERROR.value,
    ExecutionStatus.SKIPPED.value,
    ExecutionStatus.BLOCKED.value,
    ExecutionStatus.CANCELLED.value,
}


def list_workbench_catalog(settings: Settings) -> dict[str, Any]:
    """List supported schema/example pairs from the configured immutable asset root."""
    root = _asset_root(settings)
    schemas_root = root / "schemas"
    examples_root = root / "examples"
    schemas: list[dict[str, Any]] = []
    if not schemas_root.is_dir() or not examples_root.is_dir():
        return {"root": str(root), "schemas": [], "available": False}

    example_paths = sorted(path for path in examples_root.glob("*.json") if path.is_file())
    for schema_name, configured_executor in SUPPORTED_SCHEMA_EXECUTORS.items():
        schema_path = schemas_root / schema_name
        if not schema_path.is_file():
            continue
        schema = _read_json_file(schema_path, "schema")
        prefix = schema_name.removesuffix(".schema.json")
        examples = [
            _catalog_example(root, path)
            for path in example_paths
            if path.name == f"{prefix}.json" or path.name.startswith(f"{prefix}.")
        ]
        if not examples:
            continue
        schemas.append(
            {
                "schemaPath": _relative_asset_path(root, schema_path),
                "name": schema_path.name,
                "title": str(schema.get("title") or prefix.replace("_", " ").title()),
                "executor": configured_executor,
                "examples": examples,
            }
        )
    return {"root": str(root), "schemas": schemas, "available": True}


def create_workbench_executions(
    session: Session,
    settings: Settings,
    payload: WorkbenchExecutionRequest,
    actor: ActorContext,
) -> dict[str, Any]:
    """Validate asset pairs and enqueue them through the existing worker contract."""
    root = _asset_root(settings)
    batch_id = make_id("WBATCH")
    trace_id = normalize_trace_id(None)
    now = utcnow()
    runs: list[ExecutionRun] = []
    jobs: list[JobQueue] = []
    selection_records: list[dict[str, Any]] = []

    for index, selection in enumerate(payload.selections, start=1):
        schema_path = _resolve_asset(root, selection.schema_path, "schemas")
        example_path = _resolve_asset(root, selection.example_path, "examples")
        configured_executor = SUPPORTED_SCHEMA_EXECUTORS.get(schema_path.name)
        if schema_path.name not in SUPPORTED_SCHEMA_EXECUTORS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"schema {selection.schema_path!r} is not executable by the workbench",
            )
        _ensure_matching_pair(schema_path.name, example_path.name)
        schema = _read_json_file(schema_path, "schema")
        example = _read_json_file(example_path, "example")
        _validate_example(schema, example, example_path.name)

        executor = str(configured_executor or example.get("executor") or "manual")
        if executor not in SUPPORTED_EXECUTORS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"unsupported workbench executor {executor!r}",
            )

        run_id = make_id("RUN")
        run_trace_id = make_id("TRACE")
        job_id = make_id("JOB")
        case_id = str(example.get("case_id") or f"WB-{example_path.stem.upper().replace('.', '-')}")[:64]
        case_version = _positive_int(example.get("case_version"), default=1)
        env_id = str(example.get("env_id") or f"workbench_{executor}")[:64]
        effective_delay_ms = max(payload.delay_ms, _non_negative_int(example.get("delay_ms"), default=0))
        adapter_payload = _adapter_payload(schema_path.name, example)
        _ensure_workbench_env(session, env_id, executor, adapter_payload)

        workbench_metadata = {
            "schema_path": selection.schema_path,
            "example_path": selection.example_path,
            "service_origin": payload.service_origin,
            "batch_id": batch_id,
            "selection_index": index,
        }
        job_payload = {
            "run_id": run_id,
            "trace_id": run_trace_id,
            "route_id": f"workbench:{batch_id}:{index}",
            "case_id": case_id,
            "case_version": case_version,
            "executor": executor,
            "env_id": env_id,
            "data_bundle_ids": [],
            "batch_id": batch_id,
            "workbench_delay_ms": effective_delay_ms,
            "workbench": workbench_metadata,
            **adapter_payload,
        }
        run = ExecutionRun(
            run_id=run_id,
            trace_id=run_trace_id,
            suite_id=None,
            executable_spec_id=None,
            functional_case_id=None,
            functional_case_version=None,
            case_id=case_id,
            case_version=case_version,
            feature_file_hash=None,
            executor=executor,
            env_id=env_id,
            data_bundle_ids_json=[],
            status=ExecutionStatus.QUEUED,
            failure_count=0,
            started_at=None,
            finished_at=None,
            harness_json={},
            artifacts_json={"workbench_source": workbench_metadata},
            metrics_json={
                "entrypoint": "workbench_asset",
                "queue_status": "queued",
                "job_id": job_id,
                "batch_id": batch_id,
                "workbench": workbench_metadata,
            },
        )
        job = JobQueue(
            job_id=job_id,
            job_type="execution_run_execute",
            status="queued",
            priority=0,
            payload_json=job_payload,
            run_at=now,
        )
        session.add_all([run, job])
        session.flush()
        update_execution_run_harness(
            run,
            settings,
            task_status="planned",
            current_step_id="2",
            actor=actor.actor,
            event_type="task_created",
            message="workbench asset execution queued",
            payload={
                "job_id": job_id,
                "batch_id": batch_id,
                "schema_path": selection.schema_path,
                "example_path": selection.example_path,
                "service_origin": payload.service_origin,
                "progress": 0,
                "level": "stdout",
            },
        )
        runs.append(run)
        jobs.append(job)
        selection_records.append({**workbench_metadata, "run_id": run_id, "job_id": job_id, "executor": executor})

    command: WorkerCommand | None = None
    if payload.dispatch_worker:
        command_id = make_id("WCMD")
        command = WorkerCommand(
            command_id=command_id,
            command_type="run_once",
            status="queued",
            requested_by=actor.actor,
            trace_id=trace_id,
            worker_id=payload.worker_id or f"desktop-workbench:{actor.actor}",
            target_run_id=runs[0].run_id if len(runs) == 1 else None,
            target_job_id=jobs[0].job_id if len(jobs) == 1 else None,
            max_jobs=len(jobs),
            payload_json={
                "source": "desktop_workbench",
                "batch_id": batch_id,
                "run_ids": [run.run_id for run in runs],
                "service_origin": payload.service_origin,
            },
            result_json={},
        )
        session.add(command)
        for job in jobs:
            job.worker_command_id = command_id

    batch = ExecutionBatch(
        batch_id=batch_id,
        trace_id=trace_id,
        suite_id=None,
        status="queued",
        source="desktop_workbench",
        requested_by=actor.actor,
        worker_command_id=command.command_id if command else None,
        requested_spec_ids_json=[selection.example_path for selection in payload.selections],
        run_ids_json=[run.run_id for run in runs],
        skipped_json=[],
        summary_json={
            "total": len(runs),
            "queued": len(runs),
            "service_origin": payload.service_origin,
        },
        payload_json={"selections": selection_records},
    )
    session.add(batch)
    session.flush()
    _record_workbench_audit(
        session,
        trace_id=trace_id,
        actor=actor.actor,
        action="workbench_execution_batch_created",
        resource_type="execution_batch",
        resource_id=batch_id,
        details={
            "run_ids": [run.run_id for run in runs],
            "worker_command_id": command.command_id if command else None,
            "service_origin": payload.service_origin,
            "selections": selection_records,
        },
    )
    return {
        "batchId": batch_id,
        "traceId": trace_id,
        "workerCommandId": command.command_id if command else None,
        "runIds": [run.run_id for run in runs],
        "runs": [_run_summary(run, command.command_id if command else None) for run in runs],
    }


def list_workbench_runs(session: Session, *, limit: int = 100) -> list[dict[str, Any]]:
    query = (
        select(ExecutionRun)
        .where(
            or_(
                ExecutionRun.metrics_json["entrypoint"].as_string() == "workbench_asset",
                ExecutionRun.metrics_json["entrypoint"].as_string() == "executable_spec",
            )
        )
        .order_by(ExecutionRun.created_at.desc(), ExecutionRun.run_id.desc())
        .limit(limit)
    )
    return [_run_summary(run, _worker_command_id_for_run(session, run)) for run in session.scalars(query)]


def get_workbench_run_snapshot(
    session: Session,
    settings: Settings,
    run_id: str,
) -> dict[str, Any]:
    run = _load_workbench_run(session, run_id)
    artifacts = list(
        session.scalars(
            select(ExecutionRunArtifact)
            .where(ExecutionRunArtifact.run_id == run_id)
            .order_by(ExecutionRunArtifact.id.asc())
        )
    )
    trace = get_execution_run_trace_events(session, settings, run_id)
    command_id = _worker_command_id_for_run(session, run)
    summary = _run_summary(run, command_id, trace_events=[event.model_dump(mode="json") for event in trace.events])
    return {
        "summary": summary,
        "trace": trace.model_dump(mode="json"),
        "logs": _run_logs(settings, artifacts, trace.events),
        "artifacts": [_artifact_read(settings, artifact) for artifact in artifacts],
    }


def cancel_workbench_run(
    session: Session,
    settings: Settings,
    run_id: str,
    actor: ActorContext,
) -> dict[str, Any]:
    run = _load_workbench_run(session, run_id)
    if str(run.status) not in ACTIVE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"execution run {run_id!r} is {run.status} and cannot be cancelled",
        )

    now = utcnow()
    job = _job_for_run(session, run_id, statuses={"queued", "running", "cancel_requested"})
    if str(run.status) == ExecutionStatus.QUEUED.value:
        run.status = ExecutionStatus.CANCELLED
        run.finished_at = now
        if job is not None:
            job.status = "cancelled"
            job.last_error = f"cancelled by {actor.actor} before worker claim"
        message = "workbench execution cancelled before worker claim"
        event_type = "cancelled"
        progress = 100
    else:
        cancellation_file = execution_run_cancellation_file(settings, run_id)
        write_execution_run_cancellation_file(
            cancellation_file,
            {
                "run_id": run_id,
                "trace_id": run.trace_id,
                "requested_at": now.isoformat(),
                "requested_by": actor.actor,
                "reason": "desktop workbench cancellation",
                "batch_id": (run.metrics_json or {}).get("batch_id"),
            },
            settings=settings,
        )
        run.metrics_json = {
            **(run.metrics_json or {}),
            "cancel_requested": True,
            "cancel_requested_at": now.isoformat(),
            "cancel_requested_by": actor.actor,
                "cancellation_file": str(cancellation_file),
            }
        if job is not None:
            session.execute(
                update(JobQueue)
                .where(JobQueue.id == job.id, JobQueue.status.in_({"queued", "running", "cancel_requested"}))
                .values(status="cancel_requested", last_error=f"cancel requested by {actor.actor}")
                .execution_options(synchronize_session=False)
            )
        message = "workbench execution cancellation requested"
        event_type = "cancel_requested"
        progress = _progress_for_run(run, [])

    update_execution_run_harness(
        run,
        settings,
        task_status="cancelled" if str(run.status) == ExecutionStatus.CANCELLED.value else "running",
        current_step_id="4" if str(run.status) == ExecutionStatus.CANCELLED.value else "3",
        actor=actor.actor,
        event_type=event_type,
        message=message,
        payload={"level": "stderr", "progress": progress, "job_id": job.job_id if job else None},
    )
    session.flush()
    return get_workbench_run_snapshot(session, settings, run_id)


def compare_workbench_runs(
    session: Session,
    settings: Settings,
    left_run_id: str,
    right_run_id: str,
) -> dict[str, Any]:
    if left_run_id == right_run_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="select two different runs")
    left = _load_workbench_run(session, left_run_id)
    right = _load_workbench_run(session, right_run_id)
    left_artifacts = list(session.scalars(select(ExecutionRunArtifact).where(ExecutionRunArtifact.run_id == left_run_id)))
    right_artifacts = list(session.scalars(select(ExecutionRunArtifact).where(ExecutionRunArtifact.run_id == right_run_id)))

    left_fields = _comparison_fields(left)
    right_fields = _comparison_fields(right)
    field_diffs = []
    for path in sorted(set(left_fields) | set(right_fields)):
        left_value = left_fields.get(path)
        right_value = right_fields.get(path)
        if left_value != right_value:
            field_diffs.append({"field": path, "left": left_value, "right": right_value})

    evidence_diffs = _artifact_diffs(settings, left_artifacts, right_artifacts)
    return {
        "left": _run_summary(left, _worker_command_id_for_run(session, left)),
        "right": _run_summary(right, _worker_command_id_for_run(session, right)),
        "statusChanged": str(left.status) != str(right.status),
        "durationDeltaMs": _duration_ms(right) - _duration_ms(left),
        "fieldDiffs": field_diffs,
        "evidenceDiffs": evidence_diffs,
    }


def _asset_root(settings: Settings) -> Path:
    root = Path(settings.workbench_asset_root).expanduser().resolve()
    if not root.is_dir():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"workbench asset root {root} is unavailable")
    return root


def _resolve_asset(root: Path, relative: str, expected_root: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or not path.parts or path.parts[0] != expected_root or any(part in {"", ".", ".."} for part in path.parts):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"invalid {expected_root} asset path")
    resolved = (root / path).resolve()
    expected = (root / expected_root).resolve()
    if not resolved.is_file() or not resolved.is_relative_to(expected):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"asset {relative!r} not found")
    return resolved


def _read_json_file(path: Path, kind: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"invalid {kind} {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{kind} {path.name} must be a JSON object")
    return value


def _validate_example(schema: dict[str, Any], example: dict[str, Any], example_name: str) -> None:
    try:
        validator = Draft202012Validator(schema)
        validator.check_schema(schema)
    except SchemaError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"invalid JSON schema: {exc.message}") from exc
    errors = sorted(validator.iter_errors(example), key=lambda error: list(error.absolute_path))
    if errors:
        details = [
            {"path": "/" + "/".join(str(part) for part in error.absolute_path), "message": error.message}
            for error in errors[:20]
        ]
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": f"example {example_name} does not match schema", "errors": details},
        )


def _ensure_matching_pair(schema_name: str, example_name: str) -> None:
    prefix = schema_name.removesuffix(".schema.json")
    if example_name != f"{prefix}.json" and not example_name.startswith(f"{prefix}."):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"example {example_name!r} is not paired with schema {schema_name!r}",
        )


def _adapter_payload(schema_name: str, example: dict[str, Any]) -> dict[str, Any]:
    if schema_name == "workbench_execution.schema.json":
        payload = example.get("adapter_payload")
        return dict(payload) if isinstance(payload, dict) else {}
    if schema_name == "appium_run_request.schema.json":
        return {"appium_request": example}
    if schema_name == "unit_runner_request.schema.json":
        return {"unit_request": example}
    if schema_name == "hercules_run_request.schema.json":
        return {"hercules_run_request": example}
    metrics = example.get("metrics")
    return dict(metrics) if isinstance(metrics, dict) else {}


def _ensure_workbench_env(session: Session, env_id: str, executor: str, adapter_payload: dict[str, Any]) -> None:
    if session.scalar(select(EnvProfile.id).where(EnvProfile.env_id == env_id)) is not None:
        return
    api_request = adapter_payload.get("api_request") if isinstance(adapter_payload.get("api_request"), dict) else {}
    base_url = str(api_request.get("url") or "")
    if "/" in base_url.removeprefix("http://").removeprefix("https://"):
        scheme, separator, rest = base_url.partition("://")
        base_url = f"{scheme}{separator}{rest.split('/', 1)[0]}" if separator else None
    session.add(
        EnvProfile(
            env_id=env_id,
            name=f"Workbench {executor}",
            base_url=base_url or None,
            app_type=_executor_app_type(executor),
            executor=executor,
            browser_json={"type": "chromium", "headless": True},
            evidence_json={"screenshots": True, "video": True, "network": True},
            secrets_json={},
            health_checks_json=[],
            risk_policy_json={"allow_write": False, "allow_delete": False, "allow_payment": False, "allow_production": False},
            allow_write=False,
            allow_delete=False,
            allow_payment=False,
            allow_production=False,
            payload_json={"source": "desktop_workbench"},
        )
    )


def _executor_app_type(executor: str) -> str:
    if executor == "api_direct":
        return "api"
    if executor == "appium":
        return "mobile_native"
    if executor in {"unit_runner", "manual"}:
        return "service"
    return "web"


def _load_workbench_run(session: Session, run_id: str) -> ExecutionRun:
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    if (run.metrics_json or {}).get("entrypoint") not in {"workbench_asset", "executable_spec"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"execution run {run_id!r} is not managed by the workbench")
    return run


def _job_for_run(session: Session, run_id: str, *, statuses: set[str]) -> JobQueue | None:
    query = select(JobQueue).where(JobQueue.status.in_(statuses)).order_by(JobQueue.created_at.desc())
    return next((job for job in session.scalars(query) if (job.payload_json or {}).get("run_id") == run_id), None)


def _worker_command_id_for_run(session: Session, run: ExecutionRun) -> str | None:
    job_id = str((run.metrics_json or {}).get("job_id") or "")
    if not job_id:
        return None
    return session.scalar(select(JobQueue.worker_command_id).where(JobQueue.job_id == job_id))


def _run_summary(
    run: ExecutionRun,
    worker_command_id: str | None,
    *,
    trace_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    events = trace_events or []
    metrics = run.metrics_json or {}
    workbench = dict(metrics.get("workbench") or {})
    traceability = dict(metrics.get("functional_case_traceability") or {})
    return {
        "runId": run.run_id,
        "traceId": run.trace_id,
        "batchId": (run.metrics_json or {}).get("batch_id"),
        "workerCommandId": worker_command_id,
        "caseId": run.case_id,
        "executor": run.executor,
        "envId": run.env_id,
        "status": str(run.status),
        "stage": _stage_for_run(run),
        "progress": _progress_for_run(run, events),
        "durationMs": _duration_ms(run),
        "startedAt": _iso(run.started_at),
        "finishedAt": _iso(run.finished_at),
        "createdAt": _iso(run.created_at),
        "schemaPath": workbench.get("schema_path") or (f"functional-case:{traceability.get('functional_case_id')}" if traceability.get("functional_case_id") else None),
        "examplePath": workbench.get("example_path") or (f"executable-spec:{metrics.get('executable_spec_id')}" if metrics.get("executable_spec_id") else None),
        "serviceOrigin": workbench.get("service_origin") or metrics.get("service_origin") or "external_service",
        "failureCount": run.failure_count,
        "artifactCount": len(run.artifacts),
        "result": {
            "executionOutcome": (run.metrics_json or {}).get("execution_outcome"),
            "adapter": (run.metrics_json or {}).get("adapter_name"),
            "error": (run.metrics_json or {}).get("adapter_error_message"),
        },
    }


def _stage_for_run(run: ExecutionRun) -> str:
    status_value = str(run.status)
    if status_value == ExecutionStatus.QUEUED.value:
        return "queued"
    if status_value == ExecutionStatus.RUNNING.value:
        return "executing"
    if status_value == ExecutionStatus.CANCELLED.value:
        return "cancelled"
    if status_value in TERMINAL_STATUSES:
        return "completed"
    return status_value


def _progress_for_run(run: ExecutionRun, events: list[dict[str, Any]]) -> int:
    if str(run.status) not in ACTIVE_STATUSES:
        return 100
    progress_values = []
    for event in events:
        payload = event.get("payload")
        if isinstance(payload, dict) and isinstance(payload.get("progress"), (int, float)):
            progress_values.append(int(payload["progress"]))
    if progress_values:
        return max(0, min(100, progress_values[-1]))
    if str(run.status) == ExecutionStatus.QUEUED.value:
        return 0
    if str(run.status) == ExecutionStatus.RUNNING.value:
        return 45
    return 100


def _duration_ms(run: ExecutionRun) -> int:
    start = run.started_at or run.created_at
    end = run.finished_at or (utcnow() if str(run.status) in ACTIVE_STATUSES else run.updated_at)
    if start is None or end is None:
        return 0
    return max(0, int((_aware(end) - _aware(start)).total_seconds() * 1000))


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return _aware(value).isoformat() if value is not None else None


def _artifact_read(settings: Settings, artifact: ExecutionRunArtifact) -> dict[str, Any]:
    path = Path(artifact.path)
    size = path.stat().st_size if path.is_file() else None
    return {
        "id": artifact.id,
        "artifactType": artifact.artifact_type,
        "name": path.name,
        "path": artifact.path,
        "assetPath": _artifact_asset_path(settings, path),
        "hash": artifact.hash,
        "sizeBytes": size,
        "previewKind": _preview_kind(path),
        "category": _artifact_category(artifact.artifact_type),
        "metadata": artifact.metadata_json or {},
        "local": _path_under_artifact_root(settings, path),
    }


def _run_logs(settings: Settings, artifacts: list[ExecutionRunArtifact], trace_events: list[Any]) -> list[dict[str, Any]]:
    logs: list[dict[str, Any]] = []
    for event in trace_events:
        event_data = event.model_dump(mode="json") if hasattr(event, "model_dump") else dict(event)
        payload = event_data.get("payload") if isinstance(event_data.get("payload"), dict) else {}
        level = str(payload.get("level") or event_data.get("event_type") or "stdout")
        if level not in {"stdout", "stderr"}:
            level = "stderr" if event_data.get("event_type") in {"error", "verification_failed", "cancel_requested"} else "stdout"
        logs.append(
            {
                "id": f"trace:{event_data.get('line_no')}",
                "timestamp": event_data.get("timestamp"),
                "level": level,
                "text": event_data.get("message"),
                "source": "trace",
            }
        )
    for artifact in artifacts:
        name = Path(artifact.path).name.lower()
        if artifact.artifact_type != "agent_log" or ("stdout" not in name and "stderr" not in name):
            continue
        path = Path(artifact.path)
        if not _path_under_artifact_root(settings, path) or not path.is_file():
            continue
        level = "stderr" if "stderr" in name else "stdout"
        for index, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines()[-200:], start=1):
            logs.append(
                {
                    "id": f"artifact:{artifact.id}:{index}",
                    "timestamp": _iso(artifact.created_at),
                    "level": level,
                    "text": line,
                    "source": name,
                }
            )
    return logs[-400:]


def _artifact_diffs(
    settings: Settings,
    left_artifacts: list[ExecutionRunArtifact],
    right_artifacts: list[ExecutionRunArtifact],
) -> list[dict[str, Any]]:
    left = {_artifact_key(artifact): artifact for artifact in left_artifacts}
    right = {_artifact_key(artifact): artifact for artifact in right_artifacts}
    diffs: list[dict[str, Any]] = []
    for key in sorted(set(left) | set(right)):
        left_item = left.get(key)
        right_item = right.get(key)
        change = "changed"
        if left_item is None:
            change = "added"
        elif right_item is None:
            change = "removed"
        elif left_item.hash == right_item.hash:
            continue
        diffs.append(
            {
                "key": key,
                "change": change,
                "left": _artifact_read(settings, left_item) if left_item else None,
                "right": _artifact_read(settings, right_item) if right_item else None,
            }
        )
    return diffs


def _artifact_key(artifact: ExecutionRunArtifact) -> str:
    return f"{artifact.artifact_type}:{Path(artifact.path).name}"


def _comparison_fields(run: ExecutionRun) -> dict[str, Any]:
    fields = {
        "status": str(run.status),
        "executor": run.executor,
        "env_id": run.env_id,
        "failure_count": run.failure_count,
        "result.execution_outcome": (run.metrics_json or {}).get("execution_outcome"),
        "result.adapter": (run.metrics_json or {}).get("adapter_name"),
        "result.error": (run.metrics_json or {}).get("adapter_error_message"),
    }
    fields.update(_flatten("metrics", _stable_metrics(run.metrics_json or {})))
    fields.update(_flatten("artifacts", run.artifacts_json or {}))
    return fields


def _stable_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    volatile = {
        "worker_id",
        "worker_completed_at",
        "artifact_dir",
        "cancellation_file",
        "job_id",
        "batch_id",
        "workbench",
    }
    return {key: value for key, value in metrics.items() if key not in volatile}


def _flatten(prefix: str, value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key in sorted(value):
            result.update(_flatten(f"{prefix}.{key}", value[key]))
        return result
    if isinstance(value, list):
        return {prefix: value}
    return {prefix: value}


def _catalog_example(root: Path, path: Path) -> dict[str, Any]:
    return {"path": _relative_asset_path(root, path), "name": path.name, "sizeBytes": path.stat().st_size}


def _relative_asset_path(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _preview_kind(path: Path) -> str:
    extension = path.suffix.lower()
    if extension == ".json":
        return "json"
    if extension in {".html", ".htm"}:
        return "html"
    if extension in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
        return "image"
    if extension in {".mp4", ".webm", ".mov"}:
        return "video"
    if extension in {".xml", ".txt", ".log", ".md", ".csv", ".yaml", ".yml"}:
        return "text"
    return "binary"


def _artifact_category(artifact_type: str) -> str:
    if artifact_type in {"junit_xml", "html_report"}:
        return "report"
    if artifact_type in {"screenshot", "video", "evidence_manifest"}:
        return "evidence"
    if artifact_type in {"agent_log", "planner_log", "network_log", "trace", "api_response"}:
        return "log"
    return "other"


def _path_under_artifact_root(settings: Settings, path: Path) -> bool:
    try:
        return path.expanduser().resolve().is_relative_to(Path(settings.artifact_root).expanduser().resolve())
    except OSError:
        return False


def _artifact_asset_path(settings: Settings, path: Path) -> str | None:
    try:
        relative = path.expanduser().resolve().relative_to(Path(settings.workbench_asset_root).expanduser().resolve())
    except (OSError, ValueError):
        return None
    parts = relative.parts
    if len(parts) < 3 or parts[:2] != ("artifacts", "execution-runs"):
        return None
    return relative.as_posix()


def _positive_int(value: Any, *, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _non_negative_int(value: Any, *, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(30_000, parsed))


def _record_workbench_audit(
    session: Session,
    *,
    trace_id: str,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any],
) -> None:
    from ai_test_platform.application.audit import record_audit_event

    record_audit_event(
        session,
        trace_id=trace_id,
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=AuditOutcome.SUCCESS,
        details=details,
    )
