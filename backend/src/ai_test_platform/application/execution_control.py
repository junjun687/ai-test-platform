from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_test_platform.application.redaction import redact_sensitive_data
from ai_test_platform.infrastructure.storage.artifacts import sync_artifact_path
from ai_test_platform.settings import Settings


def execution_run_artifact_dir(settings: Settings, run_id: str) -> Path:
    """整理执行运行产物目录上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return Path(settings.artifact_root).expanduser().resolve() / "execution-runs" / run_id


def execution_run_cancellation_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 cancellation 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_artifact_dir(settings, run_id) / "control" / "cancel_requested.json"


def execution_run_harness_dir(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harness 目录上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_artifact_dir(settings, run_id) / "harness"


def execution_run_harness_memory_dir(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harness 记忆目录上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_dir(settings, run_id) / "memory"


def execution_run_harness_agents_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessagents 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_memory_dir(settings, run_id) / "AGENTS.md"


def execution_run_harness_plan_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessplan 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_dir(settings, run_id) / "plan.md"


def execution_run_harness_state_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessstate 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_dir(settings, run_id) / "state.json"


def execution_run_harness_verify_dir(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessverify 目录上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_dir(settings, run_id) / "verify"


def execution_run_harness_verify_checklist_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessverifychecklist 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_verify_dir(settings, run_id) / "checklist.md"


def execution_run_harness_verify_result_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessverify 结果文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_verify_dir(settings, run_id) / "result.json"


def execution_run_harness_logs_dir(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnesslogs 目录上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_dir(settings, run_id) / "logs"


def execution_run_harness_trace_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnessTrace 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_logs_dir(settings, run_id) / "trace.jsonl"


def execution_run_harness_tool_calls_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnesstoolcalls 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_logs_dir(settings, run_id) / "tool_calls.jsonl"


def execution_run_harness_errors_file(settings: Settings, run_id: str) -> Path:
    """整理执行运行 harnesserrors 文件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return execution_run_harness_logs_dir(settings, run_id) / "errors.jsonl"


@dataclass(frozen=True)
class ExecutionRunHarnessPaths:
    root: Path
    memory_dir: Path
    agents_file: Path
    plan_file: Path
    state_file: Path
    verify_dir: Path
    verify_checklist_file: Path
    verify_result_file: Path
    logs_dir: Path
    trace_file: Path
    tool_calls_file: Path
    errors_file: Path


def _normalized_harness_file_key(file_key: str) -> str:
    """规范化 harness 文件键，并限制只能访问白名单文件。"""
    return file_key.strip().lower().replace("_", "-")


def execution_run_harness_file_path(settings: Settings, run_id: str, file_key: str) -> Path:
    """整理执行运行 harness 文件路径上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    normalized_key = _normalized_harness_file_key(file_key)
    mapping = {
        "plan": execution_run_harness_plan_file(settings, run_id),
        "state": execution_run_harness_state_file(settings, run_id),
        "verify-checklist": execution_run_harness_verify_checklist_file(settings, run_id),
        "verify-result": execution_run_harness_verify_result_file(settings, run_id),
        "trace": execution_run_harness_trace_file(settings, run_id),
        "agents": execution_run_harness_agents_file(settings, run_id),
        "tool-calls": execution_run_harness_tool_calls_file(settings, run_id),
        "errors": execution_run_harness_errors_file(settings, run_id),
    }
    try:
        return mapping[normalized_key]
    except KeyError as exc:  # pragma: no cover - defensive guard for caller input
        raise KeyError(f"unsupported harness file key: {file_key!r}") from exc


def execution_run_harness_paths(settings: Settings, run_id: str) -> ExecutionRunHarnessPaths:
    """整理执行运行 harness 路径上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    root = execution_run_harness_dir(settings, run_id)
    memory_dir = execution_run_harness_memory_dir(settings, run_id)
    verify_dir = execution_run_harness_verify_dir(settings, run_id)
    logs_dir = execution_run_harness_logs_dir(settings, run_id)
    return ExecutionRunHarnessPaths(
        root=root,
        memory_dir=memory_dir,
        agents_file=execution_run_harness_agents_file(settings, run_id),
        plan_file=execution_run_harness_plan_file(settings, run_id),
        state_file=execution_run_harness_state_file(settings, run_id),
        verify_dir=verify_dir,
        verify_checklist_file=execution_run_harness_verify_checklist_file(settings, run_id),
        verify_result_file=execution_run_harness_verify_result_file(settings, run_id),
        logs_dir=logs_dir,
        trace_file=execution_run_harness_trace_file(settings, run_id),
        tool_calls_file=execution_run_harness_tool_calls_file(settings, run_id),
        errors_file=execution_run_harness_errors_file(settings, run_id),
    )


def write_text_artifact(path: Path, content: str, *, settings: Settings | None = None) -> None:
    """把文本产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if settings is not None:
        sync_artifact_path(settings, path)


def write_json_artifact(path: Path, payload: dict[str, Any], *, settings: Settings | None = None) -> None:
    """把JSON 产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    redacted_payload = redact_sensitive_data(payload)
    write_text_artifact(path, json.dumps(redacted_payload, ensure_ascii=False, indent=2, default=str) + "\n", settings=settings)


def append_jsonl_artifact(path: Path, payload: dict[str, Any], *, settings: Settings | None = None) -> None:
    """向 JSONL artifact 追加一条事件记录，并确保父目录存在。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    redacted_payload = redact_sensitive_data(payload)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(redacted_payload, ensure_ascii=False, default=str) + "\n")
    if settings is not None:
        sync_artifact_path(settings, path)


def write_execution_run_cancellation_file(
    path: Path,
    payload: dict[str, Any],
    *,
    settings: Settings | None = None,
) -> None:
    """把执行运行 cancellation 文件写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    write_json_artifact(path, payload, settings=settings)
