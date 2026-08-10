"""Execution adapter contracts and built-in adapter implementations.

Adapters convert an ExecutionRun into concrete artifacts plus a normalized
ExecutionAdapterResult. Real adapters and stubs share the same contract so the
worker can persist results uniformly.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Protocol
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest
from xml.sax.saxutils import escape

from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.settings import Settings, get_settings


EVIDENCE_MANIFEST_ARTIFACT_TYPES = {
    "junit_xml",
    "html_report",
    "screenshot",
    "video",
    "network_log",
    "agent_log",
    "planner_log",
    "api_response",
    "db_query",
    "trace",
    "appium_request",
    "appium_result",
}


@dataclass(frozen=True)
class ExecutionAdapterRequest:
    """Read-only request envelope passed from worker to adapter."""

    run_id: str
    trace_id: str
    case_id: str
    case_version: int
    executor: str
    env_id: str
    data_bundle_ids: list[str]
    artifact_dir: Path
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionAdapterArtifact:
    """Artifact returned by an adapter before it is persisted as a DB record."""

    artifact_type: str
    path: Path
    hash: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionAdapterResult:
    """Normalized adapter outcome persisted back to the execution run."""

    status: ExecutionStatus
    started_at: datetime
    finished_at: datetime
    failure_count: int
    artifacts: list[ExecutionAdapterArtifact]
    artifact_manifest: dict[str, Any]
    metrics: dict[str, Any]
    error_message: str | None = None


class ExecutionAdapter(Protocol):
    """Minimal protocol every execution backend must implement."""

    executor_name: str
    adapter_name: str

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """定义执行适配器统一入口，接收执行请求并返回标准化结果与证据产物。"""
        ...


def _write_text_artifact(
    path: Path,
    content: str,
    *,
    artifact_type: str,
    metadata: dict[str, Any],
) -> ExecutionAdapterArtifact:
    """把文本产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    digest = sha256(content.encode("utf-8")).hexdigest()
    return ExecutionAdapterArtifact(
        artifact_type=artifact_type,
        path=path,
        hash=f"sha256:{digest}",
        metadata=metadata,
    )


def _file_artifact(path: Path, *, artifact_type: str, metadata: dict[str, Any]) -> ExecutionAdapterArtifact:
    """Wrap an existing file as an adapter artifact with a stable sha256 hash."""
    digest = sha256(path.read_bytes()).hexdigest()
    return ExecutionAdapterArtifact(
        artifact_type=artifact_type,
        path=path,
        hash=f"sha256:{digest}",
        metadata=metadata,
    )


def build_evidence_manifest_artifact(
    request: ExecutionAdapterRequest,
    artifacts: list[ExecutionAdapterArtifact],
) -> ExecutionAdapterArtifact:
    """根据当前记录和输入参数生成证据清单产物，供后续校验、导出、回写或执行使用。"""

    evidence: list[dict[str, Any]] = []
    created_at = utcnow().isoformat()
    evidence_index = 0
    for artifact in artifacts:
        if artifact.artifact_type not in EVIDENCE_MANIFEST_ARTIFACT_TYPES:
            continue
        evidence_index += 1
        entry: dict[str, Any] = {
            "evidence_id": f"EVID-{request.run_id}-{evidence_index:03d}",
            "case_id": request.case_id,
            "type": artifact.artifact_type,
            "path": str(artifact.path),
            "created_at": created_at,
            "retention_policy": "90d",
            "redaction_status": "not_required",
        }
        if artifact.hash:
            entry["hash"] = artifact.hash
        step = artifact.metadata.get("step") or artifact.metadata.get("evidence_role")
        if step:
            entry["step"] = str(step)
        evidence.append(entry)

    payload = {
        "manifest_id": f"EVID-MANIFEST-{request.run_id}",
        "run_id": request.run_id,
        "evidence": evidence,
    }
    return _write_text_artifact(
        request.artifact_dir / "manifests" / "evidence_manifest.json",
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        artifact_type="evidence_manifest",
        metadata={
            "generated_by": "execution_adapter",
            "run_id": request.run_id,
            "case_id": request.case_id,
            "manifest_id": payload["manifest_id"],
            "evidence_count": len(evidence),
        },
    )


def build_artifact_manifest(
    request: ExecutionAdapterRequest,
    artifacts: list[ExecutionAdapterArtifact],
    request_summary: dict[str, Any],
    *,
    adapter_contract_mode: str,
) -> dict[str, Any]:
    """根据当前记录和输入参数生成产物清单，供后续校验、导出、回写或执行使用。"""

    logs_root = request.artifact_dir / "logs"
    proofs_root = request.artifact_dir / "proofs"
    logs_root.mkdir(parents=True, exist_ok=True)
    proofs_root.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, Any] = {
        "logs_root": str(logs_root),
        "proofs_root": str(proofs_root),
        "screenshots": [],
        "videos": [],
        "network_logs": [],
        "agent_logs": [],
        "planner_logs": [],
        "api_responses": [],
        "traces": [],
        "adapter_contract_mode": adapter_contract_mode,
        "request_summary": request_summary,
    }
    for artifact in artifacts:
        path = str(artifact.path)
        if artifact.artifact_type == "junit_xml":
            manifest["junit_xml"] = path
        elif artifact.artifact_type == "html_report":
            manifest.setdefault("html_reports", []).append(path)
            manifest.setdefault("html_report", path)
        elif artifact.artifact_type == "evidence_manifest":
            manifest["evidence_manifest"] = path
        elif artifact.artifact_type == "screenshot":
            manifest["screenshots"].append(path)
        elif artifact.artifact_type == "video":
            manifest["videos"].append(path)
        elif artifact.artifact_type == "network_log":
            manifest["network_logs"].append(path)
        elif artifact.artifact_type == "agent_log":
            manifest["agent_logs"].append(path)
        elif artifact.artifact_type == "planner_log":
            manifest["planner_logs"].append(path)
            if artifact.metadata.get("evidence_role") == "playwright_mcp_config":
                manifest["playwright_mcp_config"] = path
        elif artifact.artifact_type == "api_response":
            manifest["api_responses"].append(path)
            manifest.setdefault("api_response", path)
        elif artifact.artifact_type == "trace":
            manifest["traces"].append(path)
            manifest.setdefault("trace", path)
        elif artifact.artifact_type == "appium_request":
            manifest["appium_request"] = path
        elif artifact.artifact_type == "appium_result":
            manifest["appium_result"] = path
    return manifest


def _result_status(payload: dict[str, Any]) -> ExecutionStatus:
    """把适配器成功标记和错误信息映射为平台执行状态。"""
    simulate_status = payload.get("simulate_status")
    if simulate_status in {status.value for status in ExecutionStatus}:
        return ExecutionStatus(str(simulate_status))
    return ExecutionStatus.PASSED


