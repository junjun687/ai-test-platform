"""Execution run harness assembly and snapshot persistence."""

from __future__ import annotations

import re
from typing import Any

from ai_test_platform.application.execution_control import (
    append_jsonl_artifact,
    execution_run_harness_paths,
    write_json_artifact,
    write_text_artifact,
)
from ai_test_platform.application.redaction import redact_sensitive_data
from ai_test_platform.application.verify_profiles import VerifyProfile, VerifyProfileRegistry
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun
from ai_test_platform.settings import Settings


# Artifact manifests come from multiple adapters; aliases keep evidence checks
# stable while older/newer adapters use singular or plural keys.
_ARTIFACT_MANIFEST_KEY_ALIASES: dict[str, tuple[str, ...]] = {
    "junit_xml": ("junit_xml",),
    "html_report": ("html_report", "html_reports"),
    "agent_log": ("agent_log", "agent_logs"),
    "network_log": ("network_log", "network_logs"),
    "screenshot": ("screenshot", "screenshots"),
    "video": ("video", "videos"),
    "api_response": ("api_response", "api_responses"),
    "trace": ("trace", "traces"),
    "evidence_manifest": ("evidence_manifest",),
    "appium_request": ("appium_request",),
    "appium_result": ("appium_result",),
    "planner_log": ("planner_log", "planner_logs"),
    "db_query": ("db_query", "db_queries"),
}


def _execution_run_harness_paths(settings: Settings, run_id: str) -> dict[str, str]:
    """整理执行运行 harness 路径上下文、状态或产物，支撑执行详情和 harness 快照展示。"""

    paths = execution_run_harness_paths(settings, run_id)
    return {
        "root": str(paths.root),
        "memory_dir": str(paths.memory_dir),
        "agents_file": str(paths.agents_file),
        "plan_file": str(paths.plan_file),
        "state_file": str(paths.state_file),
        "verify_dir": str(paths.verify_dir),
        "verify_checklist_file": str(paths.verify_checklist_file),
        "verify_result_file": str(paths.verify_result_file),
        "logs_dir": str(paths.logs_dir),
        "trace_file": str(paths.trace_file),
        "tool_calls_file": str(paths.tool_calls_file),
        "errors_file": str(paths.errors_file),
    }


def _execution_run_harness_step_statuses(task_status: str) -> dict[str, str]:
    """整理执行运行 harnessstep 状态上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    if task_status == "blocked":
        return {"1": "done", "2": "blocked", "3": "blocked", "4": "blocked"}
    if task_status == "running":
        return {"1": "done", "2": "done", "3": "in_progress", "4": "pending"}
    if task_status == "verifying":
        return {"1": "done", "2": "done", "3": "done", "4": "in_progress"}
    if task_status == "completed":
        return {"1": "done", "2": "done", "3": "done", "4": "done"}
    if task_status == "failed":
        return {"1": "done", "2": "done", "3": "failed", "4": "blocked"}
    if task_status == "cancelled":
        return {"1": "done", "2": "done", "3": "blocked", "4": "blocked"}
    return {"1": "done", "2": "pending", "3": "pending", "4": "pending"}


def _execution_run_harness_plan(
    run: ExecutionRun,
    *,
    requested_by: str,
    requested_executor: str,
    route_decision: str,
    route_reasons: list[str],
    approval_required: bool,
    task_status: str,
) -> dict[str, Any]:
    """整理执行运行 harnessplan上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    step_statuses = _execution_run_harness_step_statuses(task_status)
    return {
        "goal": f"Execute {run.case_id} on {run.env_id}",
        "entrypoint": "executable_spec" if run.executable_spec_id else "legacy_test_case",
        "requested_by": requested_by,
        "requested_executor": requested_executor,
        "selected_executor": run.executor,
        "route_decision": route_decision,
        "route_reasons": route_reasons,
        "approval_required": approval_required,
        "suite_id": run.suite_id,
        "executable_spec_id": run.executable_spec_id,
        "functional_case_id": run.functional_case_id,
        "functional_case_version": run.functional_case_version,
        "case_id": run.case_id,
        "case_version": run.case_version,
        "env_id": run.env_id,
        "data_bundle_ids": list(run.data_bundle_ids_json or []),
        "success_criteria": [
            "Execution job is queued or explicitly blocked with a reason",
            "Adapter result is captured with artifact metadata",
            "Verification result is recorded before completion",
            "Trace events are persisted for each lifecycle transition",
        ],
        "open_questions": [],
        "risks": [
            "Approval is required before execution" if approval_required else "No approval gate required",
            "Route is blocked" if route_decision == "blocked" else "Route is routable",
        ],
        "steps": [
            {
                "id": "1",
                "name": "Intake and planning",
                "status": "done",
                "output_path": "harness/plan.md",
                "verify": "run metadata and harness layout recorded",
            },
            {
                "id": "2",
                "name": "Queue and claim",
                "status": step_statuses["2"],
                "output_path": "harness/state.json",
                "verify": "worker claim or block decision recorded",
            },
            {
                "id": "3",
                "name": "Execute adapter",
                "status": step_statuses["3"],
                "output_path": "harness/logs/trace.jsonl",
                "verify": "adapter outcome and artifacts captured",
            },
            {
                "id": "4",
                "name": "Verify and close",
                "status": step_statuses["4"],
                "output_path": "harness/verify/result.json",
                "verify": "verification result is written before closeout",
            },
        ],
    }


def _execution_run_harness_agents_markdown(
    run: ExecutionRun,
    *,
    task_status: str,
    current_step_id: str,
    route_decision: str,
    approval_required: bool,
) -> str:
    """整理执行运行 harnessagentsmarkdown上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    lines: list[str] = [
        "# AGENTS.md",
        "",
        "## Output Preferences",
        "",
        "- 先给结论，再给依据。",
        "- 时间敏感信息必须写明具体日期。",
        "- 大输出写入文件，不要直接塞进上下文。",
        "- 失败时先保留证据，再修改状态。",
        "",
        "## Workflow Rules",
        "",
        "- 长任务必须先写 plan.md。",
        "- 每完成一步必须更新 state.json。",
        "- 工具调用必须写入 logs/tool_calls.jsonl。",
        "- 错误必须写入 logs/errors.jsonl。",
        "- 最终输出前必须执行 verify。",
        "- 高风险操作必须走审批。",
        "",
        "## Run Context",
        "",
        f"- run_id: {run.run_id}",
        f"- trace_id: {run.trace_id}",
        f"- case_id: {run.case_id}",
        f"- env_id: {run.env_id}",
        f"- task_status: {task_status}",
        f"- current_step_id: {current_step_id}",
        f"- route_decision: {route_decision}",
        f"- approval_required: {approval_required}",
        "",
    ]
    related_memory = _execution_run_related_failure_memory(run)
    if related_memory:
        lines.extend(_render_execution_run_related_failure_memory_markdown(related_memory))
    lines.extend([
        "## Recovery",
        "",
        "- 恢复时先读 plan.md 和 state.json。",
        "- 需要复盘时再看 logs/trace.jsonl、logs/tool_calls.jsonl 和 logs/errors.jsonl。",
        "- 发现失败后不要直接宣布完成，先检查 verify/result.json。",
        "",
    ])
    return "\n".join(lines)


def _execution_run_related_failure_memory(run: ExecutionRun) -> dict[str, Any] | None:
    """提取当前 harness 中与本次执行相关的历史失败记忆。"""
    harness = run.harness_json if isinstance(run.harness_json, dict) else {}
    memory = harness.get("memory") if isinstance(harness.get("memory"), dict) else {}
    related = memory.get("related_failure_memory") if isinstance(memory.get("related_failure_memory"), dict) else None
    if not related or int(related.get("occurrence_count") or 0) <= 0:
        return None
    return related


def _render_execution_run_related_failure_memory_markdown(memory: dict[str, Any]) -> list[str]:
    """把历史失败记忆摘要渲染进 AGENTS.md，供执行器在重试前读取。"""
    lines = [
        "## Related Failure Memory",
        "",
        f"- matched_case_id: {memory.get('case_id') or '-'}",
        f"- matched_executor: {memory.get('executor') or '-'}",
        f"- occurrence_count: {memory.get('occurrence_count') or 0}",
    ]
    patterns = memory.get("patterns") if isinstance(memory.get("patterns"), list) else []
    for pattern in patterns[:3]:
        if not isinstance(pattern, dict):
            continue
        sample_messages = pattern.get("sample_failure_messages") if isinstance(pattern.get("sample_failure_messages"), list) else []
        next_actions = pattern.get("next_actions") if isinstance(pattern.get("next_actions"), list) else []
        lines.append(
            "- pattern: "
            f"{pattern.get('primary_category') or 'unknown'}"
            f" · {pattern.get('occurrence_count') or 0} occurrence(s)"
            f" · latest={pattern.get('latest_updated_at') or '-'}"
        )
        if sample_messages:
            lines.append(f"  sample_failure: {_trim_text(str(sample_messages[0]), 180)}")
        if next_actions:
            lines.append(f"  suggested_next_action: {_trim_text(str(next_actions[0]), 180)}")
    lines.append("")
    return lines


def _trim_text(value: str, limit: int) -> str:
    """压缩长文本，避免历史记忆把执行上下文撑得过大。"""
    text = re.sub(r"\s+", " ", value).strip()
    return f"{text[:limit]}..." if len(text) > limit else text


def _execution_run_harness_state(
    run: ExecutionRun,
    *,
    task_status: str,
    current_step_id: str,
    approval_required: bool,
    last_event: dict[str, Any] | None,
    route_decision: str,
    route_reasons: list[str],
) -> dict[str, Any]:
    """整理执行运行 harnessstate上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    step_statuses = _execution_run_harness_step_statuses(task_status)
    resume_instruction = {
        "blocked": "Resolve the blocking route or approval gate, then resume from step 2.",
        "running": "Continue from step 3 and record adapter output in the trace file.",
        "verifying": "Finish verification in step 4 before marking the run complete.",
        "completed": "Run is complete; review trace and verification only if follow-up is needed.",
        "failed": "Inspect trace, artifacts, and verification output, then triage the failure.",
        "cancelled": "Run was cancelled; inspect the cancellation event before retrying.",
    }.get(task_status, "Continue from the current step and keep the trace in sync.")
    return {
        "task_status": task_status,
        "execution_status": run.status.value if hasattr(run.status, "value") else str(run.status),
        "current_step_id": current_step_id,
        "approval_required": approval_required,
        "route_decision": route_decision,
        "route_reasons": route_reasons,
        "risk_level": "high" if approval_required or route_decision == "blocked" else "medium",
        "failure_count": run.failure_count,
        "resume_instruction": resume_instruction,
        "last_event": last_event,
        "steps": [
            {"id": "1", "status": step_statuses["1"]},
            {"id": "2", "status": step_statuses["2"]},
            {"id": "3", "status": step_statuses["3"]},
            {"id": "4", "status": step_statuses["4"]},
        ],
    }


def _execution_run_harness_verify_result(
    run: ExecutionRun,
    *,
    task_status: str,
    approval_required: bool,
    last_event: dict[str, Any] | None,
) -> dict[str, Any]:
    """整理执行运行 harnessverify 结果上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    profile, profile_metadata = _execution_run_harness_verify_profile(run)
    run_status_value = str(run.status.value if hasattr(run.status, "value") else run.status)
    if task_status in {"queued", "planned", "running", "verifying"}:
        status_value = "pending"
        summary = f"Execution has not completed verification yet for profile {profile.name}."
    elif task_status == "blocked":
        status_value = "blocked"
        summary = f"Execution is blocked before verification can complete for profile {profile.name}."
    elif task_status == "cancelled":
        status_value = "cancelled"
        summary = f"Execution was cancelled before verification could complete for profile {profile.name}."
    elif task_status == "completed":
        status_value = "passed" if run_status_value in {ExecutionStatus.PASSED.value, ExecutionStatus.SKIPPED.value} else run_status_value
        summary = f"Run finished with status {status_value} under profile {profile.name}."
    else:
        status_value = "failed" if run_status_value in {ExecutionStatus.FAILED.value, ExecutionStatus.ERROR.value} else run_status_value
        summary = f"Run finished with status {status_value} under profile {profile.name}."

    artifact_manifest = {
        key: value
        for key, value in dict(run.artifacts_json or {}).items()
        if key != "compiled_artifact"
    }
    artifact_checks = _execution_run_harness_verify_artifact_checks(profile, artifact_manifest, status_value, run_status_value)
    checklist = _execution_run_harness_verify_checklist(
        profile=profile,
        profile_metadata=profile_metadata,
        artifact_manifest=artifact_manifest,
        task_status=task_status,
        status_value=status_value,
        approval_required=approval_required,
        last_event=last_event,
        artifact_checks=artifact_checks,
        run_status_value=run_status_value,
    )
    checks = list(checklist)
    if status_value == "passed":
        blocking_failures = [item for item in checklist if item.get("blocking", False) and item["status"] == "failed"]
        blocking_blocked = [item for item in checklist if item.get("blocking", False) and item["status"] == "blocked"]
        if blocking_failures:
            status_value = "failed"
            summary = f"Run finished with status failed under profile {profile.name} because required checks failed."
        elif blocking_blocked:
            status_value = "blocked"
            summary = f"Run finished with status blocked under profile {profile.name} because approval or verification is still pending."
    return {
        "profile": profile_metadata,
        "checklist": checklist,
        "result": {
            "status": status_value,
            "summary": summary,
            "checks": checks,
            "artifact_types": sorted(artifact_manifest.keys()),
            "artifact_manifest_keys": sorted(artifact_manifest.keys()),
            "profile": profile_metadata,
            "last_event": last_event,
        },
    }


def _execution_run_harness_verify_profile(run: ExecutionRun) -> tuple[VerifyProfile, dict[str, Any]]:
    """整理执行运行 harnessverify 配置档上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    executor_name = str(run.executor).strip().lower().replace("-", "_")
    profile = VerifyProfileRegistry.default().profile_for(executor_name)
    matched_executor = executor_name if executor_name in profile.executors else None
    profile_metadata = profile.to_dict()
    profile_metadata.update(
        {
            "selected_executor": str(run.executor),
            "normalized_selected_executor": executor_name or None,
            "matched_executor": matched_executor,
            "is_fallback": matched_executor is None,
        }
    )
    return profile, profile_metadata


def _execution_run_harness_verify_artifact_checks(
    profile: VerifyProfile,
    artifact_manifest: dict[str, Any],
    status_value: str,
    run_status_value: str,
) -> list[dict[str, Any]]:
    """整理执行运行 harnessverify 产物检查上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    required_types = list(dict.fromkeys(profile.required_artifacts + profile.required_non_empty_artifacts))
    required_non_empty = set(profile.required_non_empty_artifacts)
    checks: list[dict[str, Any]] = []
    for artifact_type in required_types:
        checks.append(
            _execution_run_harness_verify_artifact_check(
                artifact_manifest,
                artifact_type,
                status_value=status_value,
                run_status_value=run_status_value,
                required_non_empty=artifact_type in required_non_empty,
            )
        )
    return checks


def _execution_run_harness_verify_artifact_check(
    artifact_manifest: dict[str, Any],
    artifact_type: str,
    *,
    status_value: str,
    run_status_value: str,
    required_non_empty: bool,
) -> dict[str, Any]:
    """整理执行运行 harnessverify 产物检查上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    manifest_keys = _execution_run_harness_artifact_manifest_keys(artifact_type)
    present_keys = [key for key in manifest_keys if key in artifact_manifest]
    present = bool(present_keys)
    non_empty = any(_execution_run_harness_artifact_value_present(artifact_manifest.get(key)) for key in present_keys)
    if status_value in {"pending", "blocked", "cancelled"}:
        check_status = status_value
        detail = (
            f"Verification is {status_value}; {artifact_type} evidence will be checked when the run completes."
            if status_value == "pending"
            else f"Execution was {status_value}; {artifact_type} evidence is not being enforced yet."
        )
    elif run_status_value == ExecutionStatus.SKIPPED.value:
        check_status = "passed"
        detail = f"Run was skipped, so {artifact_type} evidence is not required."
    elif required_non_empty:
        check_status = "passed" if non_empty else "failed"
        if check_status == "passed":
            detail = f"{artifact_type} evidence is present and non-empty via {', '.join(present_keys)}."
        elif present:
            detail = f"{artifact_type} evidence is present but empty in {', '.join(present_keys)}."
        else:
            detail = f"{artifact_type} evidence is missing from the artifact manifest."
    else:
        check_status = "passed" if present else "failed"
        detail = (
            f"{artifact_type} evidence is present via {', '.join(present_keys)}."
            if present
            else f"{artifact_type} evidence is missing from the artifact manifest."
        )
    return {
        "id": f"artifact_{artifact_type}",
        "name": f"{artifact_type} artifact captured",
        "required": True,
        "blocking": True,
        "required_non_empty": required_non_empty,
        "status": check_status,
        "detail": detail,
        "artifact_type": artifact_type,
        "manifest_keys": manifest_keys,
        "present_keys": present_keys,
        "present": present,
        "non_empty": non_empty,
    }


def _execution_run_harness_verify_checklist(
    *,
    profile: VerifyProfile,
    profile_metadata: dict[str, Any],
    artifact_manifest: dict[str, Any],
    task_status: str,
    status_value: str,
    approval_required: bool,
    last_event: dict[str, Any] | None,
    artifact_checks: list[dict[str, Any]],
    run_status_value: str,
) -> list[dict[str, Any]]:
    """整理执行运行 harnessverifychecklist上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    checklist: list[dict[str, Any]] = []
    execution_status_check = {
        "id": "execution_status",
        "name": "Execution status recorded",
        "required": True,
        "blocking": True,
        "status": "passed" if status_value == "passed" else status_value,
        "detail": f"execution status recorded as {run_status_value}",
    }
    artifact_inventory_status = status_value
    if status_value == "passed" and not artifact_checks:
        artifact_inventory_status = "passed"
    elif status_value == "passed" and any(item["status"] == "failed" for item in artifact_checks):
        artifact_inventory_status = "failed"
    artifact_inventory_detail = _execution_run_harness_artifact_inventory_detail(
        profile,
        artifact_manifest,
        artifact_checks,
        status_value=status_value,
        run_status_value=run_status_value,
    )
    artifact_inventory_check = {
        "id": "artifact_inventory",
        "name": "Artifact inventory captured",
        "required": bool(profile.required_artifacts or profile.required_non_empty_artifacts),
        "blocking": bool(profile.required_artifacts or profile.required_non_empty_artifacts),
        "status": artifact_inventory_status,
        "detail": artifact_inventory_detail,
        "profile": profile_metadata,
        "artifact_types": sorted(artifact_manifest.keys()),
    }
    trace_check = {
        "id": "trace_written",
        "name": "Trace persisted",
        "required": True,
        "blocking": True,
        "status": "passed" if last_event else ("pending" if status_value == "pending" else "failed"),
        "detail": "trace file has at least one event" if last_event else "trace file has not been written yet",
    }
    approval_gate_required = bool(approval_required and profile.requires_approval_gate)
    approval_gate_status = "passed" if (not approval_gate_required or status_value in {"passed", "failed", "error", "cancelled"}) else "blocked"
    approval_gate_check = {
        "id": "approval_gate",
        "name": "Approval gate recorded",
        "required": approval_gate_required,
        "blocking": approval_gate_required,
        "status": approval_gate_status,
        "detail": (
            "Approval gate has been satisfied or is not required"
            if approval_gate_status == "passed"
            else "Approval gate still requires manual review"
        ),
    }
    checklist.extend([execution_status_check, artifact_inventory_check, trace_check, approval_gate_check])
    checklist.extend(artifact_checks)
    return checklist


def _execution_run_harness_artifact_inventory_detail(
    profile: VerifyProfile,
    artifact_manifest: dict[str, Any],
    artifact_checks: list[dict[str, Any]],
    *,
    status_value: str,
    run_status_value: str,
) -> str:
    """整理执行运行 harness 产物盘点 detail上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    if run_status_value == ExecutionStatus.SKIPPED.value:
        return f"Run was skipped, so profile {profile.name} does not enforce artifact requirements."
    if not (profile.required_artifacts or profile.required_non_empty_artifacts):
        return f"Profile {profile.name} does not require blocking artifact evidence."
    if status_value in {"pending", "blocked", "cancelled"}:
        return (
            f"Profile {profile.name} defines {len(artifact_checks)} artifact requirement checks, "
            f"but verification is still {status_value}."
        )
    failing = [item["artifact_type"] for item in artifact_checks if item["status"] == "failed"]
    if failing:
        return f"Missing or empty artifact evidence for: {', '.join(failing)}."
    present = [item["artifact_type"] for item in artifact_checks if item["status"] == "passed"]
    return f"{len(present)} required artifact checks passed for profile {profile.name}."


def _execution_run_harness_artifact_manifest_keys(artifact_type: str) -> tuple[str, ...]:
    """整理执行运行 harness 产物清单 keys上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    return _ARTIFACT_MANIFEST_KEY_ALIASES.get(artifact_type, (artifact_type,))


def _execution_run_harness_artifact_value_present(value: Any) -> bool:
    """整理执行运行 harness 产物 valuepresent上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return bool(value)
    if isinstance(value, (list, tuple, set)):
        return any(_execution_run_harness_artifact_value_present(item) for item in value)
    return True


def _execution_run_harness_trace_event(
    run: ExecutionRun,
    *,
    event_type: str,
    actor: str,
    step_id: str | None,
    message: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """整理执行运行 harnessTrace 事件上下文、状态或产物，支撑执行详情和 harness 快照展示。"""
    event = {
        "timestamp": utcnow().isoformat(),
        "run_id": run.run_id,
        "trace_id": run.trace_id,
        "event_type": event_type,
        "step_id": step_id,
        "actor": actor,
        "message": message,
        "payload": payload or {},
    }
    return event


def _write_execution_run_harness_snapshot(
    run: ExecutionRun,
    settings: Settings,
    *,
    plan: dict[str, Any] | None = None,
    state: dict[str, Any] | None = None,
    verify: dict[str, Any] | None = None,
    trace_event: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把执行运行 harnesssnapshot写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    paths = execution_run_harness_paths(settings, run.run_id)
    existing = dict(run.harness_json or {})
    workspace = dict(existing.get("workspace") or _execution_run_harness_paths(settings, run.run_id))
    memory = dict(existing.get("memory") or {})
    logs = dict(existing.get("logs") or {})
    safe_plan = redact_sensitive_data(plan) if plan is not None else None
    safe_state = redact_sensitive_data(state) if state is not None else None
    safe_verify = redact_sensitive_data(verify) if verify is not None else None
    safe_trace_event = redact_sensitive_data(trace_event) if trace_event is not None else None

    current_state = safe_state or existing.get("state") or {}
    write_text_artifact(
        paths.agents_file,
        _execution_run_harness_agents_markdown(
            run,
            task_status=str(current_state.get("task_status") or "planned"),
            current_step_id=str(current_state.get("current_step_id") or "2"),
            route_decision=str(current_state.get("route_decision") or "routed"),
            approval_required=bool(current_state.get("approval_required") or False),
        ),
        settings=settings,
    )
    if not paths.tool_calls_file.exists():
        write_text_artifact(paths.tool_calls_file, "", settings=settings)
    if not paths.errors_file.exists():
        write_text_artifact(paths.errors_file, "", settings=settings)

    if safe_plan is not None:
        write_text_artifact(paths.plan_file, _render_execution_run_harness_plan_markdown(safe_plan), settings=settings)
        existing["plan"] = safe_plan
    if safe_state is not None:
        write_json_artifact(paths.state_file, safe_state, settings=settings)
        existing["state"] = safe_state
    if safe_verify is not None:
        write_text_artifact(
            paths.verify_checklist_file,
            _render_execution_run_harness_verify_checklist_markdown(safe_verify),
            settings=settings,
        )
        write_json_artifact(paths.verify_result_file, safe_verify, settings=settings)
        existing["verify"] = safe_verify
    if safe_trace_event is not None:
        append_jsonl_artifact(paths.trace_file, safe_trace_event, settings=settings)
        if safe_trace_event.get("event_type") == "tool_call":
            append_jsonl_artifact(paths.tool_calls_file, safe_trace_event, settings=settings)
            logs["tool_call_event_count"] = int(logs.get("tool_call_event_count") or 0) + 1
            logs["last_tool_call_at"] = safe_trace_event.get("timestamp")
            logs["last_tool_call_actor"] = safe_trace_event.get("actor")
        elif safe_trace_event.get("event_type") == "error":
            append_jsonl_artifact(paths.errors_file, safe_trace_event, settings=settings)
            logs["error_event_count"] = int(logs.get("error_event_count") or 0) + 1
            logs["last_error_at"] = safe_trace_event.get("timestamp")
            logs["last_error_actor"] = safe_trace_event.get("actor")

    trace_summary = dict(existing.get("trace") or {})
    if safe_trace_event is not None:
        trace_summary["event_count"] = int(trace_summary.get("event_count") or 0) + 1
        trace_summary["last_event_type"] = safe_trace_event["event_type"]
        trace_summary["last_event_at"] = safe_trace_event["timestamp"]
        trace_summary["last_actor"] = safe_trace_event["actor"]
        trace_summary["last_step_id"] = safe_trace_event.get("step_id")
        trace_summary["path"] = str(paths.trace_file)
    elif not trace_summary:
        trace_summary = {
            "event_count": 0,
            "last_event_type": None,
            "last_event_at": None,
            "last_actor": None,
            "last_step_id": None,
            "path": str(paths.trace_file),
        }

    memory["dir"] = str(paths.memory_dir)
    memory["agents_file"] = str(paths.agents_file)
    logs["dir"] = str(paths.logs_dir)
    logs["trace_file"] = str(paths.trace_file)
    logs["tool_calls_file"] = str(paths.tool_calls_file)
    logs["errors_file"] = str(paths.errors_file)

    existing["workspace"] = workspace
    existing["memory"] = memory
    existing["logs"] = logs
    existing["trace"] = trace_summary
    run.harness_json = existing
    return existing


def _render_execution_run_harness_plan_markdown(plan: dict[str, Any]) -> str:
    """把执行运行 harnessplanmarkdown渲染成文本格式，供导出文件、报告或执行器消费。"""
    lines: list[str] = ["# Plan", ""]
    lines.extend(["## Goal", str(plan.get("goal") or ""), ""])
    lines.extend(["## Context"])
    for key in (
        "entrypoint",
        "requested_by",
        "requested_executor",
        "selected_executor",
        "route_decision",
        "approval_required",
        "suite_id",
        "executable_spec_id",
        "functional_case_id",
        "functional_case_version",
        "case_id",
        "case_version",
        "env_id",
    ):
        value = plan.get(key)
        if value is not None:
            lines.append(f"- {key}: {value}")
    lines.append("")
    lines.extend(["## Success Criteria"])
    for item in plan.get("success_criteria", []):
        lines.append(f"- {item}")
    lines.append("")
    lines.extend(["## Steps", "", "| ID | Step | Status | Output | Verify |", "| --- | --- | --- | --- | --- |"])
    for step in plan.get("steps", []):
        lines.append(
            f"| {step.get('id', '')} | {step.get('name', '')} | {step.get('status', '')} | "
            f"{step.get('output_path', '')} | {step.get('verify', '')} |"
        )
    lines.append("")
    lines.extend(["## Open Questions"])
    open_questions = plan.get("open_questions") or []
    if open_questions:
        for item in open_questions:
            lines.append(f"- {item}")
    else:
        lines.append("- None")
    lines.append("")
    lines.extend(["## Risks"])
    risks = plan.get("risks") or []
    if risks:
        for item in risks:
            lines.append(f"- {item}")
    else:
        lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def _render_execution_run_harness_verify_checklist_markdown(verify: dict[str, Any] | list[dict[str, Any]]) -> str:
    """把执行运行 harnessverifychecklistmarkdown渲染成文本格式，供导出文件、报告或执行器消费。"""
    if isinstance(verify, list):
        checklist = list(verify)
        profile: dict[str, Any] = {}
    else:
        checklist = list(verify.get("checklist") or verify.get("result", {}).get("checks") or [])
        profile = dict(verify.get("profile") or verify.get("result", {}).get("profile") or {})

    lines: list[str] = ["# Verify Checklist", ""]
    if profile:
        lines.extend(["## Profile", ""])
        for key in (
            "name",
            "selected_executor",
            "matched_executor",
            "is_fallback",
            "requires_approval_gate",
            "required_artifacts",
            "required_non_empty_artifacts",
        ):
            value = profile.get(key)
            if value is not None:
                if isinstance(value, list):
                    rendered = ", ".join(str(item) for item in value) if value else "none"
                else:
                    rendered = str(value)
                lines.append(f"- {key}: {rendered}")
        notes = [str(item).strip() for item in profile.get("checklist_notes") or [] if str(item).strip()]
        for note in notes:
            lines.append(f"- note: {note}")
        lines.append("")
    lines.append("## Checks")
    lines.append("")
    for item in checklist:
        required = "required" if item.get("required") else "optional"
        status_value = item.get("status", "pending")
        detail = item.get("detail") or ""
        lines.append(f"- [{status_value}] {item.get('id', '')}: {item.get('name', '')} ({required})")
        if detail:
            lines.append(f"  - {detail}")
    lines.append("")
    return "\n".join(lines)


def update_execution_run_harness(
    run: ExecutionRun,
    settings: Settings,
    *,
    task_status: str,
    current_step_id: str,
    actor: str,
    event_type: str,
    message: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把请求中的变更应用到执行运行 harness记录，保留未传字段并返回最新状态。"""
    harness = dict(run.harness_json or {})
    plan = dict(harness.get("plan") or {})
    state = dict(harness.get("state") or {})
    requested_by = str(plan.get("requested_by") or actor)
    requested_executor = str(plan.get("requested_executor") or run.executor)
    route_decision = str(plan.get("route_decision") or state.get("route_decision") or (run.metrics_json or {}).get("route_decision") or "routed")
    route_reasons = list(plan.get("route_reasons") or state.get("route_reasons") or (run.metrics_json or {}).get("route_reasons") or [])
    approval_required = bool(plan.get("approval_required") or state.get("approval_required") or False)
    plan = _execution_run_harness_plan(
        run,
        requested_by=requested_by,
        requested_executor=requested_executor,
        route_decision=route_decision,
        route_reasons=route_reasons,
        approval_required=approval_required,
        task_status=task_status,
    )
    trace_event = _execution_run_harness_trace_event(
        run,
        event_type=event_type,
        actor=actor,
        step_id=current_step_id,
        message=message,
        payload=payload,
    )
    state = _execution_run_harness_state(
        run,
        task_status=task_status,
        current_step_id=current_step_id,
        approval_required=approval_required,
        last_event=trace_event,
        route_decision=route_decision,
        route_reasons=route_reasons,
    )
    verify = _execution_run_harness_verify_result(
        run,
        task_status=task_status,
        approval_required=approval_required,
        last_event=trace_event,
    )
    return _write_execution_run_harness_snapshot(
        run,
        settings,
        plan=plan,
        state=state,
        verify=verify,
        trace_event=trace_event,
    )
