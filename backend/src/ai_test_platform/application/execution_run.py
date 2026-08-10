"""Execution run read-model application services."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.schemas import (
    ExecutionRunArtifactRead,
    ExecutionRunRead,
    ExecutionRunTraceRead,
    TraceEventRead,
)
from ai_test_platform.application.execution_control import execution_run_harness_paths
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, ExecutionRunArtifact
from ai_test_platform.infrastructure.storage.artifacts import ArtifactStorageError, materialize_artifact_path
from ai_test_platform.settings import Settings


logger = logging.getLogger(__name__)


def _apply_pagination(query: Any, *, offset: int = 0, limit: int = 100) -> Any:
    if offset:
        query = query.offset(max(offset, 0))
    return query.limit(limit)


def serialize_execution_run(run: ExecutionRun) -> ExecutionRunRead:
    """把数据库中的执行运行记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ExecutionRunRead(
        run_id=run.run_id,
        trace_id=run.trace_id,
        suite_id=run.suite_id,
        executable_spec_id=run.executable_spec_id,
        functional_case_id=run.functional_case_id,
        functional_case_version=run.functional_case_version,
        case_id=run.case_id,
        case_version=run.case_version,
        feature_file_hash=run.feature_file_hash,
        executor=run.executor,
        env_id=run.env_id,
        data_bundle_ids=run.data_bundle_ids_json,
        status=run.status,
        failure_count=run.failure_count,
        started_at=run.started_at,
        finished_at=run.finished_at,
        harness=run.harness_json or {},
        artifacts=run.artifacts_json,
        metrics=run.metrics_json,
    )


def serialize_execution_artifact(artifact: ExecutionRunArtifact) -> ExecutionRunArtifactRead:
    """把数据库中的执行产物记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ExecutionRunArtifactRead(
        id=artifact.id,
        artifact_type=artifact.artifact_type,
        path=artifact.path,
        hash=artifact.hash,
        metadata=artifact.metadata_json,
    )


def get_execution_run(session: Session, run_id: str) -> ExecutionRunRead:
    """按标识读取执行运行记录；缺失时保持调用方约定的错误或空值语义。"""
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    return serialize_execution_run(run)


def _read_execution_run_trace_events(
    settings: Settings,
    run_id: str,
    trace_id: str,
) -> tuple[list[TraceEventRead], list[str]]:
    """读取执行 run 的 Trace JSONL 事件，按时间顺序返回给详情页。"""
    trace_path = execution_run_harness_paths(settings, run_id).trace_file
    warnings: list[str] = []
    events: list[TraceEventRead] = []

    try:
        materialized = materialize_artifact_path(settings, trace_path)
    except ArtifactStorageError as exc:
        warnings.append(str(exc))
        return events, warnings

    try:
        if not materialized.path.exists() or not materialized.path.is_file():
            warnings.append(f"trace file {trace_path} is not available")
            return events, warnings

        raw_text = materialized.path.read_text(encoding="utf-8", errors="replace")
        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError as exc:
                warnings.append(f"line {line_no}: {exc.msg}")
                continue
            if not isinstance(parsed, dict):
                warnings.append(f"line {line_no}: trace event is not an object")
                continue

            event_timestamp = _trace_event_string_value(parsed, "timestamp")
            event_run_id = _trace_event_string_value(parsed, "run_id")
            event_trace_id = _trace_event_string_value(parsed, "trace_id")
            event_type = _trace_event_string_value(parsed, "event_type")
            actor = _trace_event_string_value(parsed, "actor")
            message = _trace_event_string_value(parsed, "message")
            if not all([event_timestamp, event_run_id, event_trace_id, event_type, actor, message]):
                warnings.append(f"line {line_no}: missing required trace event field(s)")
                continue

            payload_value = parsed.get("payload")
            if payload_value is None:
                payload: dict[str, Any] = {}
            elif isinstance(payload_value, dict):
                payload = payload_value
            else:
                warnings.append(f"line {line_no}: payload is not an object")
                payload = {"value": payload_value}

            step_id = _trace_event_optional_string_value(parsed, "step_id")
            if event_run_id != run_id:
                warnings.append(f"line {line_no}: run_id mismatch ({event_run_id!r})")
            if event_trace_id != trace_id:
                warnings.append(f"line {line_no}: trace_id mismatch ({event_trace_id!r})")

            events.append(
                TraceEventRead(
                    line_no=line_no,
                    timestamp=event_timestamp,
                    run_id=event_run_id,
                    trace_id=event_trace_id,
                    event_type=event_type,
                    step_id=step_id,
                    actor=actor,
                    message=message,
                    payload=payload,
                )
            )
        return events, warnings
    finally:
        cleanup = materialized.cleanup
        if cleanup is not None:
            try:
                cleanup.func(*cleanup.args, **cleanup.kwargs)
            except Exception:  # pragma: no cover - best effort cleanup
                logger.exception("failed to clean up materialized trace file %s", materialized.path)


def _trace_event_string_value(record: dict[str, Any], key: str) -> str:
    """从 Trace 事件中读取必填字符串字段，缺失时抛出解析错误。"""
    value = record.get(key)
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def _trace_event_optional_string_value(record: dict[str, Any], key: str) -> str | None:
    """从 Trace 事件中读取可选字符串字段，非字符串时返回 None。"""
    value = record.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        return value or None
    text = str(value)
    return text or None


def get_execution_run_trace_events(session: Session, settings: Settings, run_id: str) -> ExecutionRunTraceRead:
    """读取指定执行 run 的 Trace 事件并应用类型、级别和数量过滤。"""
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")

    trace_summary = dict((run.harness_json or {}).get("trace") or {})
    events, warnings = _read_execution_run_trace_events(settings, run_id, run.trace_id)
    parsed_count = len(events)
    expected_count = int(trace_summary.get("event_count") or 0)
    if expected_count != parsed_count:
        warnings.append(f"harness summary reports {expected_count} event(s), parsed {parsed_count}")

    return ExecutionRunTraceRead(
        run_id=run_id,
        trace_id=run.trace_id,
        event_count=parsed_count,
        events=events,
        warnings=warnings,
    )


def list_execution_runs(
    session: Session,
    *,
    executable_spec_id: str | None = None,
    functional_case_id: str | None = None,
    case_id: str | None = None,
    env_id: str | None = None,
    executor: str | None = None,
    status_value: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[ExecutionRunRead]:
    """按筛选条件和分页参数查询执行运行列表，返回给 API 层或前端列表页使用。"""
    query = select(ExecutionRun)
    if executable_spec_id is not None:
        query = query.where(ExecutionRun.executable_spec_id == executable_spec_id)
    if functional_case_id is not None:
        query = query.where(ExecutionRun.functional_case_id == functional_case_id)
    if case_id is not None:
        query = query.where(ExecutionRun.case_id == case_id)
    if env_id is not None:
        query = query.where(ExecutionRun.env_id == env_id)
    if executor is not None:
        query = query.where(ExecutionRun.executor == executor)
    if status_value is not None:
        query = query.where(ExecutionRun.status == status_value)
    query = _apply_pagination(query.order_by(ExecutionRun.created_at.desc(), ExecutionRun.run_id.desc()), offset=offset, limit=limit)
    return [serialize_execution_run(run) for run in session.scalars(query)]


def list_execution_artifacts(session: Session, run_id: str) -> list[ExecutionRunArtifactRead]:
    """按筛选条件和分页参数查询执行产物列表，返回给 API 层或前端列表页使用。"""
    exists = session.scalar(select(ExecutionRun.id).where(ExecutionRun.run_id == run_id))
    if exists is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    query = select(ExecutionRunArtifact).where(
        ExecutionRunArtifact.run_id == run_id,
        ExecutionRunArtifact.deleted_at.is_(None),
    )
    return [serialize_execution_artifact(artifact) for artifact in session.scalars(query)]


def get_execution_artifact_record(
    session: Session,
    run_id: str,
    artifact_id: int,
) -> ExecutionRunArtifact:
    """按标识读取执行产物记录；缺失时保持调用方约定的错误或空值语义。"""
    exists = session.scalar(select(ExecutionRun.id).where(ExecutionRun.run_id == run_id))
    if exists is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    artifact = session.scalar(
        select(ExecutionRunArtifact).where(
            ExecutionRunArtifact.id == artifact_id,
            ExecutionRunArtifact.run_id == run_id,
            ExecutionRunArtifact.deleted_at.is_(None),
        )
    )
    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"artifact {artifact_id!r} not found for run {run_id!r}",
        )
    return artifact


def load_execution_run_record(session: Session, run_id: str) -> ExecutionRun:
    """从数据库、配置或文件中加载执行运行，并把缺失情况转换成调用方可处理的结果。"""
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    return run
