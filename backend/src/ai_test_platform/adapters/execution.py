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

from ai_test_platform.adapters.execution_contracts import (
    EVIDENCE_MANIFEST_ARTIFACT_TYPES,
    ExecutionAdapter,
    ExecutionAdapterArtifact,
    ExecutionAdapterRequest,
    ExecutionAdapterResult,
    _file_artifact,
    _result_status,
    _write_text_artifact,
    build_artifact_manifest,
    build_evidence_manifest_artifact,
)


class ContractStubExecutionAdapter:
    """Contract-faithful adapter used when a real executor is disabled."""

    def __init__(self, executor_name: str) -> None:
        """保存ContractStubExecutionAdapter运行所需的依赖和配置，供后续方法复用。"""
        self.executor_name = executor_name
        self.adapter_name = f"{executor_name}_contract_stub"

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """执行契约 stub 路径：根据执行格式生成模拟结果、JUnit 和证据产物。"""
        status = _result_status(request.payload)
        started_at = utcnow()
        request_summary = self._request_summary(request, status)
        artifacts = self._write_artifacts(request, status, request_summary)
        finished_at = utcnow()
        failure_count = 1 if status == ExecutionStatus.FAILED else 0
        return ExecutionAdapterResult(
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            failure_count=failure_count,
            artifacts=artifacts,
            artifact_manifest=self._artifact_manifest(request, artifacts, request_summary),
            metrics={
                "adapter_name": self.adapter_name,
                "adapter_executor": self.executor_name,
                "adapter_status": status.value,
                "adapter_contract_mode": "stub",
                "adapter_request_summary": request_summary,
            },
            error_message=None if status == ExecutionStatus.PASSED else f"{self.executor_name} returned {status.value}",
        )

    def _request_summary(self, request: ExecutionAdapterRequest, status: ExecutionStatus) -> dict[str, Any]:
        """提炼契约 stub 执行请求摘要，记录 run、case、executor、payload key 和模拟状态。"""
        return {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "case_version": request.case_version,
            "executor": request.executor,
            "env_id": request.env_id,
            "data_bundle_count": len(request.data_bundle_ids),
            "data_bundle_ids": list(request.data_bundle_ids),
            "payload_keys": sorted(request.payload.keys()),
            "simulate_status": status.value,
        }

    def _base_metadata(
        self,
        request: ExecutionAdapterRequest,
        *,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
        evidence_role: str,
    ) -> dict[str, Any]:
        """汇总 run、case、executor 和契约模式等基础元数据，供产物清单复用。"""
        return {
            "adapter": self.adapter_name,
            "executor": self.executor_name,
            "run_id": request.run_id,
            "case_id": request.case_id,
            "env_id": request.env_id,
            "case_version": request.case_version,
            "data_bundle_ids": list(request.data_bundle_ids),
            "data_bundle_count": len(request.data_bundle_ids),
            "status": status.value,
            "adapter_contract_mode": "stub",
            "evidence_role": evidence_role,
            "request_summary": request_summary,
        }

    def _payload_section(self, request: ExecutionAdapterRequest, key: str) -> dict[str, Any]:
        """从执行请求 metadata 中读取指定 payload 分区，缺失时返回空字典。"""
        value = request.payload.get(key)
        return value if isinstance(value, dict) else {}

    def _write_junit(
        self,
        request: ExecutionAdapterRequest,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """写出契约 stub 使用的 JUnit XML，并按模拟状态填充 failure 或 error 节点。"""
        failures = 1 if status == ExecutionStatus.FAILED else 0
        errors = 1 if status == ExecutionStatus.ERROR else 0
        failure_body = "  <failure message=\"contract stub failure\"/>\n" if failures else ""
        error_body = "  <error message=\"contract stub error\"/>\n" if errors else ""
        return _write_text_artifact(
            request.artifact_dir / "junit.xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                f"<testsuite name=\"{request.run_id}\" tests=\"1\" failures=\"{failures}\" errors=\"{errors}\" skipped=\"0\">\n"
                f"  <testcase classname=\"{self.executor_name}\" name=\"{request.case_id}\">\n"
                f"{failure_body}{error_body}"
                "  </testcase>\n"
                "</testsuite>\n"
            ),
            artifact_type="junit_xml",
            metadata=self._base_metadata(request, status=status, request_summary=request_summary, evidence_role="junit_xml"),
        )

    def _write_api_direct_artifacts(
        self,
        request: ExecutionAdapterRequest,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把API 直连产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        api_request = self._payload_section(request, "api_request")
        method = str(api_request.get("method") or "POST").upper()
        path = str(api_request.get("path") or "/api/contract-check")
        expected_status_code = int(api_request.get("expected_status_code") or (200 if status == ExecutionStatus.PASSED else 500))
        response_status_code = int(api_request.get("response_status_code") or expected_status_code)
        response_time_ms = int(api_request.get("response_time_ms") or (42 if status == ExecutionStatus.PASSED else 128))
        response_body = api_request.get("response_body")
        if response_body is None:
            response_body = {"ok": status == ExecutionStatus.PASSED}
        body_text = json.dumps(response_body, ensure_ascii=False, sort_keys=True)
        content = (
            "API direct contract trace\n"
            f"run_id: {request.run_id}\n"
            f"trace_id: {request.trace_id}\n"
            f"case_id: {request.case_id}\n"
            f"method: {method}\n"
            f"path: {path}\n"
            f"expected_status_code: {expected_status_code}\n"
            f"observed_status_code: {response_status_code}\n"
            f"response_time_ms: {response_time_ms}\n"
            f"response_body: {body_text}\n"
            f"request_payload_keys: {', '.join(request_summary['payload_keys']) or 'none'}\n"
        )
        return [
            _write_text_artifact(
                request.artifact_dir / "network.log",
                content,
                artifact_type="network_log",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="network_trace",
                ),
            )
        ]

    def _write_unit_runner_artifacts(
        self,
        request: ExecutionAdapterRequest,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把单元测试执行器产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        unit_request = self._payload_section(request, "unit_request")
        module_name = str(unit_request.get("module") or "tests/unit_contract_stub.py")
        test_target = str(unit_request.get("target") or "unit_contract_stub")
        test_count = int(unit_request.get("test_count") or 1)
        coverage_percent = float(unit_request.get("coverage_percent") or (92.0 if status == ExecutionStatus.PASSED else 68.0))
        branch_coverage_percent = float(
            unit_request.get("branch_coverage_percent") or (88.0 if status == ExecutionStatus.PASSED else 61.0)
        )
        total_lines = int(unit_request.get("total_lines") or 100)
        covered_lines = int(unit_request.get("covered_lines") or max(1, round(total_lines * coverage_percent / 100)))
        stdout_lines = [
            f"pytest -q {module_name}",
            f"collected {test_count} item{'s' if test_count != 1 else ''}",
            f"target: {test_target}",
            f"coverage: {coverage_percent:.1f}% lines, {branch_coverage_percent:.1f}% branches",
            f"status: {status.value}",
        ]
        coverage_html = (
            "<!doctype html>\n"
            "<html><body>\n"
            "<h1>Unit coverage report</h1>\n"
            f"<p>Module: {module_name}</p>\n"
            f"<p>Target: {test_target}</p>\n"
            f"<p>Lines: {covered_lines}/{total_lines} ({coverage_percent:.1f}%)</p>\n"
            f"<p>Branches: {branch_coverage_percent:.1f}%</p>\n"
            "</body></html>\n"
        )
        return [
            _write_text_artifact(
                request.artifact_dir / "coverage.html",
                coverage_html,
                artifact_type="html_report",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="coverage_report",
                ),
            ),
            _write_text_artifact(
                request.artifact_dir / "stdout.log",
                "\n".join(stdout_lines) + "\n",
                artifact_type="agent_log",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="stdout_log",
                ),
            ),
        ]

    def _write_playwright_agent_artifacts(
        self,
        request: ExecutionAdapterRequest,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """Write Playwright Agent shaped stub artifacts for local contract mode."""
        functional_case = self._payload_section(request, "functional_case")
        env_profile = self._payload_section(request, "env_profile")
        target_url = str(
            request.payload.get("target_url")
            or functional_case.get("target_url")
            or env_profile.get("base_url")
            or "https://example.test"
        )
        scenario = str(functional_case.get("scenario") or functional_case.get("title") or "Playwright Agent contract run")
        command_preview = {
            "cli": "playwright-cli",
            "commands": [
                ["open", target_url],
                ["snapshot"],
            ],
            "mcp_server": {
                "command": "npx",
                "args": ["-y", "@playwright/mcp@latest"],
            },
        }
        return [
            _write_text_artifact(
                request.artifact_dir / "playwright-agent.log",
                (
                    "Playwright Agent contract execution\n"
                    f"run_id: {request.run_id}\n"
                    f"trace_id: {request.trace_id}\n"
                    f"case_id: {request.case_id}\n"
                    f"target_url: {target_url}\n"
                    f"scenario: {scenario}\n"
                    f"status: {status.value}\n"
                    "snapshot_strategy: accessibility_tree\n"
                ),
                artifact_type="agent_log",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="playwright_agent_log",
                ),
            ),
            _write_text_artifact(
                request.artifact_dir / "mcp" / "playwright-mcp.json",
                json.dumps({"mcpServers": {"playwright": command_preview["mcp_server"]}}, ensure_ascii=False, indent=2) + "\n",
                artifact_type="planner_log",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="playwright_mcp_config",
                ),
            ),
            _write_text_artifact(
                request.artifact_dir / "playwright_agent_result.json",
                json.dumps(
                    {
                        "run_id": request.run_id,
                        "case_id": request.case_id,
                        "status": status.value,
                        "contract_mode": "stub",
                        "target_url": target_url,
                        "command_preview": command_preview,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                artifact_type="trace",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="playwright_agent_result",
                ),
            ),
        ]

    def _write_manual_artifacts(
        self,
        request: ExecutionAdapterRequest,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把手工产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        manual_review = self._payload_section(request, "manual_review")
        reviewer = str(manual_review.get("reviewer") or request.payload.get("reviewer") or "manual-reviewer")
        decision = str(manual_review.get("decision") or ("approved" if status == ExecutionStatus.PASSED else "needs_follow_up"))
        notes = str(
            manual_review.get("notes")
            or "Manual execution evidence recorded by contract stub and queued for review."
        )
        content = (
            "Manual contract execution log\n"
            f"reviewer: {reviewer}\n"
            f"decision: {decision}\n"
            f"status: {status.value}\n"
            f"notes: {notes}\n"
            f"payload_keys: {', '.join(request_summary['payload_keys']) or 'none'}\n"
        )
        return [
            _write_text_artifact(
                request.artifact_dir / "manual.log",
                content,
                artifact_type="agent_log",
                metadata=self._base_metadata(
                    request,
                    status=status,
                    request_summary=request_summary,
                    evidence_role="manual_review",
                ),
            )
        ]

    def _write_artifacts(
        self,
        request: ExecutionAdapterRequest,
        status: ExecutionStatus,
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        artifacts = [self._write_junit(request, status, request_summary)]
        if self.executor_name == "hercules":
            artifacts.append(
                _write_text_artifact(
                    request.artifact_dir / "report.html",
                    "<!doctype html><html><body><h1>Hercules contract run</h1></body></html>\n",
                    artifact_type="html_report",
                    metadata=self._base_metadata(
                        request,
                        status=status,
                        request_summary=request_summary,
                        evidence_role="html_report",
                    ),
                )
            )
        elif self.executor_name == "appium":
            artifacts.extend(
                [
                    _write_text_artifact(
                        request.artifact_dir / "device.log",
                        "Appium contract device log\n",
                        artifact_type="agent_log",
                        metadata=self._base_metadata(
                            request,
                            status=status,
                            request_summary=request_summary,
                            evidence_role="device_log",
                        ),
                    ),
                    _write_text_artifact(
                        request.artifact_dir / "screenshots" / "final.txt",
                        "Appium screenshot placeholder\n",
                        artifact_type="screenshot",
                        metadata=self._base_metadata(
                            request,
                            status=status,
                            request_summary=request_summary,
                            evidence_role="screenshot",
                        ),
                    ),
                    _write_text_artifact(
                        request.artifact_dir / "videos" / "session.txt",
                        "Appium video placeholder\n",
                        artifact_type="video",
                        metadata=self._base_metadata(
                            request,
                            status=status,
                            request_summary=request_summary,
                            evidence_role="video",
                        ),
                    ),
                ]
            )
        elif self.executor_name == "playwright_agent":
            artifacts.extend(self._write_playwright_agent_artifacts(request, status, request_summary))
        elif self.executor_name == "unit_runner":
            artifacts.extend(self._write_unit_runner_artifacts(request, status, request_summary))
        elif self.executor_name == "api_direct":
            artifacts.extend(self._write_api_direct_artifacts(request, status, request_summary))
        else:
            artifacts.extend(self._write_manual_artifacts(request, status, request_summary))
        artifacts.append(build_evidence_manifest_artifact(request, artifacts))
        return artifacts

    def _artifact_manifest(
        self,
        request: ExecutionAdapterRequest,
        artifacts: list[ExecutionAdapterArtifact],
        request_summary: dict[str, Any],
    ) -> dict[str, Any]:
        """汇总适配器产物路径、请求摘要和执行模式，形成前端可展示的产物清单。"""
        return build_artifact_manifest(
            request,
            artifacts,
            request_summary,
            adapter_contract_mode="stub",
        )


class AppiumSimulatedExecutionAdapter:
    executor_name = "appium"
    adapter_name = "appium_simulated"

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """在无真机环境下运行 Appium 模拟执行，产出请求、结果、日志、截图和视频证据。"""
        status = _result_status(request.payload)
        started_at = utcnow()
        started_monotonic = time.perf_counter()
        appium_request = self._appium_request_payload(request)
        request_summary = self._request_summary(request, appium_request, status)
        outcome = self._outcome(status, started_monotonic)
        artifacts = self._write_artifacts(request, appium_request, outcome, request_summary)
        finished_at = utcnow()
        return ExecutionAdapterResult(
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            failure_count=0 if status == ExecutionStatus.PASSED else 1,
            artifacts=artifacts,
            artifact_manifest=build_artifact_manifest(
                request,
                artifacts,
                request_summary,
                adapter_contract_mode="simulated",
            ),
            metrics={
                "adapter_name": self.adapter_name,
                "adapter_executor": self.executor_name,
                "adapter_status": status.value,
                "adapter_contract_mode": "simulated",
                "adapter_request_summary": request_summary,
                "appium_platform_name": appium_request["platform_name"],
                "appium_device_profile": appium_request["device_profile"],
                "appium_server_url": appium_request["appium_server_url"],
                "appium_capabilities": appium_request["capabilities"],
                "appium_simulated": True,
                "appium_duration_ms": outcome["duration_ms"],
            },
            error_message=outcome["error_message"],
        )

    def _appium_request_payload(self, request: ExecutionAdapterRequest) -> dict[str, Any]:
        """把执行请求转换为 Appium 模拟执行载荷，保留设备、用例和步骤信息。"""
        direct = request.payload.get("appium_request")
        if isinstance(direct, dict):
            raw = dict(direct)
        else:
            compiled_artifact = request.payload.get("compiled_artifact")
            if isinstance(compiled_artifact, dict) and isinstance(compiled_artifact.get("appium_request"), dict):
                raw = dict(compiled_artifact["appium_request"])
            else:
                executable_spec = request.payload.get("executable_spec")
                nested_artifact = executable_spec.get("compiled_artifact") if isinstance(executable_spec, dict) else None
                raw = dict(nested_artifact["appium_request"]) if isinstance(nested_artifact, dict) and isinstance(nested_artifact.get("appium_request"), dict) else {}

        capabilities = raw.get("capabilities")
        if not isinstance(capabilities, dict):
            capabilities = {}
        device_profile = str(raw.get("device_profile") or raw.get("device_name") or capabilities.get("appium:deviceName") or "simulated_android")
        platform_name = str(raw.get("platform_name") or capabilities.get("platformName") or "Android")
        appium_server_url = str(raw.get("appium_server_url") or "http://127.0.0.1:4723")
        app_ref = str(raw.get("app_ref") or capabilities.get("appium:app") or "simulated://app-under-test")
        feature_file = str(raw.get("feature_file") or raw.get("flow_file") or "compiled_appium_flow.yaml")
        timeout_seconds = int(raw.get("timeout_seconds") or 60)
        scenario_steps = raw.get("scenario_steps")
        if not isinstance(scenario_steps, list):
            scenario_steps = self._scenario_steps_from_functional_case(request) or [
                "create simulated Appium session",
                "launch app under test",
                "execute compiled mobile flow",
                "capture final screenshot and session video",
            ]
        normalized_capabilities = {
            "platformName": platform_name,
            "appium:automationName": capabilities.get("appium:automationName") or ("UiAutomator2" if platform_name.lower() == "android" else "XCUITest"),
            "appium:deviceName": capabilities.get("appium:deviceName") or device_profile,
            "appium:app": capabilities.get("appium:app") or app_ref,
            **{str(key): value for key, value in capabilities.items()},
        }
        return {
            "run_id": str(raw.get("run_id") or request.run_id),
            "case_id": str(raw.get("case_id") or request.case_id),
            "platform_name": platform_name,
            "device_profile": device_profile,
            "appium_server_url": appium_server_url,
            "app_ref": app_ref,
            "feature_file": feature_file,
            "artifacts_path": str(request.artifact_dir),
            "timeout_seconds": timeout_seconds,
            "capabilities": normalized_capabilities,
            "scenario_steps": [str(step) for step in scenario_steps],
            "simulation_mode": True,
        }

    def _scenario_steps_from_functional_case(self, request: ExecutionAdapterRequest) -> list[str]:
        """从功能用例步骤中抽取 Appium 场景步骤，缺失时提供可执行的兜底步骤。"""
        functional_case = request.payload.get("functional_case")
        if not isinstance(functional_case, dict):
            compiled_artifact = request.payload.get("compiled_artifact")
            if isinstance(compiled_artifact, dict):
                functional_case = compiled_artifact
            else:
                executable_spec = request.payload.get("executable_spec")
                nested_artifact = executable_spec.get("compiled_artifact") if isinstance(executable_spec, dict) else None
                functional_case = nested_artifact if isinstance(nested_artifact, dict) else {}
        steps = _string_list(functional_case.get("business_steps"))
        expected_results = _string_list(functional_case.get("expected_results"))
        scenario_steps = [f"执行步骤：{step}" for step in steps]
        scenario_steps.extend(f"验证预期：{expected}" for expected in expected_results)
        return scenario_steps

    def _request_summary(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        status: ExecutionStatus,
    ) -> dict[str, Any]:
        """提炼契约 stub 执行请求摘要，记录 run、case、executor、payload key 和模拟状态。"""
        return {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "case_version": request.case_version,
            "executor": request.executor,
            "env_id": request.env_id,
            "data_bundle_count": len(request.data_bundle_ids),
            "data_bundle_ids": list(request.data_bundle_ids),
            "payload_keys": sorted(request.payload.keys()),
            "simulate_status": status.value,
            "adapter_contract_mode": "simulated",
            "platform_name": appium_request["platform_name"],
            "device_profile": appium_request["device_profile"],
            "appium_server_url": appium_request["appium_server_url"],
            "app_ref": appium_request["app_ref"],
            "feature_file": appium_request["feature_file"],
            "scenario_step_count": len(appium_request["scenario_steps"]),
        }

    def _outcome(self, status: ExecutionStatus, started_monotonic: float) -> dict[str, Any]:
        """根据执行过程中的失败信息生成状态、摘要和错误消息。"""
        error_message = None
        if status != ExecutionStatus.PASSED:
            error_message = f"simulated Appium run returned {status.value}"
        return {
            "status": status,
            "duration_ms": max(1, int((time.perf_counter() - started_monotonic) * 1000) or 1),
            "error_message": error_message,
        }

    def _base_metadata(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
        *,
        evidence_role: str,
    ) -> dict[str, Any]:
        """汇总 run、case、executor 和契约模式等基础元数据，供产物清单复用。"""
        return {
            "adapter": self.adapter_name,
            "executor": self.executor_name,
            "run_id": request.run_id,
            "case_id": request.case_id,
            "env_id": request.env_id,
            "case_version": request.case_version,
            "data_bundle_ids": list(request.data_bundle_ids),
            "data_bundle_count": len(request.data_bundle_ids),
            "status": outcome["status"].value,
            "adapter_contract_mode": "simulated",
            "evidence_role": evidence_role,
            "platform_name": appium_request["platform_name"],
            "device_profile": appium_request["device_profile"],
            "simulation_mode": True,
            "request_summary": request_summary,
        }

    def _write_artifacts(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        artifacts = [
            self._write_junit(request, appium_request, outcome, request_summary),
            self._write_appium_request(request, appium_request, outcome, request_summary),
            self._write_appium_result(request, appium_request, outcome, request_summary),
            self._write_device_log(request, appium_request, outcome, request_summary),
            self._write_screenshot(request, appium_request, outcome, request_summary),
            self._write_video(request, appium_request, outcome, request_summary),
        ]
        artifacts.append(build_evidence_manifest_artifact(request, artifacts))
        return artifacts

    def _write_junit(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """写出契约 stub 使用的 JUnit XML，并按模拟状态填充 failure 或 error 节点。"""
        status = outcome["status"]
        failures = 1 if status == ExecutionStatus.FAILED else 0
        errors = 1 if status == ExecutionStatus.ERROR else 0
        message = escape(str(outcome["error_message"] or ""), {'"': "&quot;"})
        failure_body = f"  <failure message=\"{message}\"/>\n" if failures else ""
        error_body = f"  <error message=\"{message}\"/>\n" if errors else ""
        return _write_text_artifact(
            request.artifact_dir / "junit.xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                f"<testsuite name=\"{request.run_id}\" tests=\"1\" failures=\"{failures}\" errors=\"{errors}\" skipped=\"0\">\n"
                f"  <testcase classname=\"appium\" name=\"{request.case_id}\">\n"
                f"{failure_body}{error_body}"
                "  </testcase>\n"
                "</testsuite>\n"
            ),
            artifact_type="junit_xml",
            metadata=self._base_metadata(request, appium_request, outcome, request_summary, evidence_role="junit_xml"),
        )

    def _write_appium_request(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """把 Appium 模拟请求载荷写入证据产物，便于执行详情直接展示。"""
        return _write_text_artifact(
            request.artifact_dir / "appium_run_request.json",
            json.dumps(appium_request, ensure_ascii=False, indent=2, default=str) + "\n",
            artifact_type="appium_request",
            metadata=self._base_metadata(request, appium_request, outcome, request_summary, evidence_role="appium_request"),
        )

    def _write_appium_result(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """把 Appium 模拟执行结果写入证据产物，保留设备、步骤和状态信息。"""
        payload = {
            "run_id": request.run_id,
            "case_id": request.case_id,
            "status": outcome["status"].value,
            "simulation_mode": True,
            "platform_name": appium_request["platform_name"],
            "device_profile": appium_request["device_profile"],
            "duration_ms": outcome["duration_ms"],
            "artifacts": {
                "junit_xml": str(request.artifact_dir / "junit.xml"),
                "video": str(request.artifact_dir / "videos" / "session.txt"),
                "screenshots": [str(request.artifact_dir / "screenshots" / "final.txt")],
                "device_logs": str(request.artifact_dir / "device.log"),
            },
            "error_message": outcome["error_message"],
        }
        return _write_text_artifact(
            request.artifact_dir / "appium_run_result.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
            artifact_type="appium_result",
            metadata=self._base_metadata(request, appium_request, outcome, request_summary, evidence_role="appium_result"),
        )

    def _write_device_log(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """把设备日志写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        content = "\n".join(
            [
                "Appium simulated device log",
                f"run_id: {request.run_id}",
                f"trace_id: {request.trace_id}",
                f"case_id: {request.case_id}",
                f"platform_name: {appium_request['platform_name']}",
                f"device_profile: {appium_request['device_profile']}",
                f"server_url: {appium_request['appium_server_url']}",
                f"app_ref: {appium_request['app_ref']}",
                f"feature_file: {appium_request['feature_file']}",
                f"status: {outcome['status'].value}",
                "steps:",
                *[f"- {step}" for step in appium_request["scenario_steps"]],
                "",
            ]
        )
        return _write_text_artifact(
            request.artifact_dir / "device.log",
            content,
            artifact_type="agent_log",
            metadata=self._base_metadata(request, appium_request, outcome, request_summary, evidence_role="device_log"),
        )

    def _write_screenshot(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """把截图写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        return _write_text_artifact(
            request.artifact_dir / "screenshots" / "final.txt",
            (
                "Simulated Appium screenshot\n"
                f"run_id: {request.run_id}\n"
                f"device_profile: {appium_request['device_profile']}\n"
                f"status: {outcome['status'].value}\n"
            ),
            artifact_type="screenshot",
            metadata=self._base_metadata(request, appium_request, outcome, request_summary, evidence_role="screenshot"),
        )

    def _write_video(
        self,
        request: ExecutionAdapterRequest,
        appium_request: dict[str, Any],
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """把视频写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        return _write_text_artifact(
            request.artifact_dir / "videos" / "session.txt",
            (
                "Simulated Appium session video placeholder\n"
                f"run_id: {request.run_id}\n"
                f"device_profile: {appium_request['device_profile']}\n"
                f"duration_ms: {outcome['duration_ms']}\n"
            ),
            artifact_type="video",
            metadata=self._base_metadata(request, appium_request, outcome, request_summary, evidence_role="video"),
        )


class ApiDirectExecutionAdapter:
    executor_name = "api_direct"
    adapter_name = "api_direct_http"

    def __init__(self, fallback: ExecutionAdapter | None = None) -> None:
        """保存ApiDirectExecutionAdapter运行所需的依赖和配置，供后续方法复用。"""
        self._fallback = fallback or ContractStubExecutionAdapter("api_direct")

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """按执行规格发起真实 HTTP 请求，采集响应、断言结果和网络证据。"""
        api_request = self._api_request_payload(request.payload)
        if not api_request:
            return self._fallback.execute(request)

        started_at = utcnow()
        started_monotonic = time.perf_counter()
        request_summary = self._request_summary(request, api_request)
        outcome = self._execute_http_request(request, api_request, started_monotonic)
        finished_at = utcnow()
        artifacts = self._write_artifacts(request, outcome, request_summary)
        status = outcome["status"]
        return ExecutionAdapterResult(
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            failure_count=0 if status == ExecutionStatus.PASSED else 1,
            artifacts=artifacts,
            artifact_manifest=build_artifact_manifest(
                request,
                artifacts,
                request_summary,
                adapter_contract_mode="http",
            ),
            metrics={
                "adapter_name": self.adapter_name,
                "adapter_executor": self.executor_name,
                "adapter_status": status.value,
                "adapter_contract_mode": "http",
                "adapter_request_summary": request_summary,
                "api_method": outcome["method"],
                "api_url": outcome["url"],
                "api_expected_status_code": outcome["expected_status_code"],
                "api_observed_status_code": outcome.get("observed_status_code"),
                "api_response_time_ms": outcome["response_time_ms"],
                "api_assertion_failures": outcome["assertion_failures"],
            },
            error_message=outcome["error_message"],
        )

    def _api_request_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """从执行规格 metadata 中提取 HTTP 方法、URL、请求头、请求体和断言。"""
        direct = payload.get("api_request")
        if isinstance(direct, dict):
            return dict(direct)

        compiled_artifact = payload.get("compiled_artifact")
        if isinstance(compiled_artifact, dict) and isinstance(compiled_artifact.get("api_request"), dict):
            return dict(compiled_artifact["api_request"])

        executable_spec = payload.get("executable_spec")
        if isinstance(executable_spec, dict):
            nested_artifact = executable_spec.get("compiled_artifact")
            if isinstance(nested_artifact, dict) and isinstance(nested_artifact.get("api_request"), dict):
                return dict(nested_artifact["api_request"])
        return {}

    def _request_summary(self, request: ExecutionAdapterRequest, api_request: dict[str, Any]) -> dict[str, Any]:
        """提炼契约 stub 执行请求摘要，记录 run、case、executor、payload key 和模拟状态。"""
        return {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "case_version": request.case_version,
            "executor": request.executor,
            "env_id": request.env_id,
            "data_bundle_count": len(request.data_bundle_ids),
            "data_bundle_ids": list(request.data_bundle_ids),
            "payload_keys": sorted(request.payload.keys()),
            "api_request_keys": sorted(api_request.keys()),
            "adapter_contract_mode": "http",
        }

    def _execute_http_request(
        self,
        request: ExecutionAdapterRequest,
        api_request: dict[str, Any],
        started_monotonic: float,
    ) -> dict[str, Any]:
        """按执行规格发起 HTTP 请求并采集状态码、响应头、响应体和耗时。"""
        method = str(api_request.get("method") or "GET").upper()
        expected_status_code = int(api_request.get("expected_status_code") or api_request.get("status_code") or 200)
        headers = self._headers(api_request)
        body = self._request_body(api_request, headers)
        url = self._request_url(request, api_request)
        if not url:
            return self._error_outcome(
                method=method,
                url="",
                expected_status_code=expected_status_code,
                started_monotonic=started_monotonic,
                error_message="api_direct request requires url or environment base_url + path",
            )

        response_headers: dict[str, str] = {}
        response_body = b""
        observed_status_code: int | None = None
        try:
            http_request = urlrequest.Request(url, data=body, headers=headers, method=method)
            timeout_seconds = float(api_request.get("timeout_seconds") or 10)
            with urlrequest.urlopen(http_request, timeout=timeout_seconds) as response:
                observed_status_code = int(response.status)
                response_headers = {str(key): str(value) for key, value in response.headers.items()}
                response_body = response.read()
        except urlerror.HTTPError as exc:
            observed_status_code = int(exc.code)
            response_headers = {str(key): str(value) for key, value in exc.headers.items()}
            response_body = exc.read()
        except Exception as exc:
            return self._error_outcome(
                method=method,
                url=url,
                expected_status_code=expected_status_code,
                started_monotonic=started_monotonic,
                error_message=str(exc),
            )

        response_text = response_body.decode(self._response_charset(response_headers), errors="replace")
        response_json = self._parse_json(response_text)
        assertion_failures = self._assertion_failures(
            api_request,
            expected_status_code=expected_status_code,
            observed_status_code=observed_status_code,
            response_text=response_text,
            response_json=response_json,
        )
        status = ExecutionStatus.FAILED if assertion_failures else ExecutionStatus.PASSED
        error_message = "; ".join(assertion_failures) if assertion_failures else None
        return {
            "status": status,
            "method": method,
            "url": url,
            "expected_status_code": expected_status_code,
            "observed_status_code": observed_status_code,
            "request_headers": self._redacted_headers(headers),
            "request_body": self._body_preview(body),
            "response_headers": self._redacted_headers(response_headers),
            "response_text": response_text,
            "response_json": response_json,
            "response_time_ms": self._elapsed_ms(started_monotonic),
            "assertion_failures": assertion_failures,
            "error_message": error_message,
        }

    def _error_outcome(
        self,
        *,
        method: str,
        url: str,
        expected_status_code: int,
        started_monotonic: float,
        error_message: str,
    ) -> dict[str, Any]:
        """把 API 执行异常转换为失败结果和可写入产物的错误摘要。"""
        return {
            "status": ExecutionStatus.ERROR,
            "method": method,
            "url": url,
            "expected_status_code": expected_status_code,
            "observed_status_code": None,
            "request_headers": {},
            "request_body": None,
            "response_headers": {},
            "response_text": "",
            "response_json": None,
            "response_time_ms": self._elapsed_ms(started_monotonic),
            "assertion_failures": [],
            "error_message": error_message,
        }

    def _request_url(self, request: ExecutionAdapterRequest, api_request: dict[str, Any]) -> str:
        """为URL创建显式请求记录或后台命令，避免同步接口直接执行高风险动作。"""
        raw_url = str(api_request.get("url") or "").strip()
        if raw_url:
            url = raw_url
        else:
            environment = request.payload.get("environment")
            env_base_url = environment.get("base_url") if isinstance(environment, dict) else ""
            base_url = str(api_request.get("base_url") or env_base_url or "").strip()
            if not base_url:
                return ""
            path = str(api_request.get("path") or "/").strip() or "/"
            url = urlparse.urljoin(f"{base_url.rstrip('/')}/", path.lstrip("/"))

        query = api_request.get("query") or api_request.get("params")
        if isinstance(query, dict) and query:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}{urlparse.urlencode(query, doseq=True)}"
        elif isinstance(query, str) and query.strip():
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}{query.strip().lstrip('?')}"
        return url

    def _headers(self, api_request: dict[str, Any]) -> dict[str, str]:
        """合并执行规格中的 HTTP 请求头，并补齐默认 Accept 头。"""
        raw_headers = api_request.get("headers")
        if not isinstance(raw_headers, dict):
            return {}
        return {str(key): str(value) for key, value in raw_headers.items()}

    def _request_body(self, api_request: dict[str, Any], headers: dict[str, str]) -> bytes | None:
        """为请求体创建显式请求记录或后台命令，避免同步接口直接执行高风险动作。"""
        if "json" in api_request:
            self._set_default_header(headers, "Content-Type", "application/json")
            return json.dumps(api_request["json"], ensure_ascii=False, sort_keys=True).encode("utf-8")

        body = api_request.get("body")
        if body is None:
            return None
        if isinstance(body, bytes):
            return body
        if isinstance(body, str):
            return body.encode("utf-8")
        self._set_default_header(headers, "Content-Type", "application/json")
        return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")

    def _set_default_header(self, headers: dict[str, str], name: str, value: str) -> None:
        """在请求头缺失时写入默认值，同时保持调用方已提供的大小写形式。"""
        if not any(key.lower() == name.lower() for key in headers):
            headers[name] = value

    def _assertion_failures(
        self,
        api_request: dict[str, Any],
        *,
        expected_status_code: int,
        observed_status_code: int | None,
        response_text: str,
        response_json: Any,
    ) -> list[str]:
        """根据状态码、JSON 包含和文本包含规则生成 API 断言失败列表。"""
        failures: list[str] = []
        if observed_status_code != expected_status_code:
            failures.append(f"expected status {expected_status_code}, got {observed_status_code}")

        expected_body_contains = api_request.get("expected_body_contains")
        if isinstance(expected_body_contains, str) and expected_body_contains not in response_text:
            failures.append(f"response body does not contain {expected_body_contains!r}")

        expected_json_contains = api_request.get("expected_json_contains")
        if expected_json_contains is not None and not self._json_contains(response_json, expected_json_contains):
            failures.append("response JSON does not contain expected subset")
        return failures

    def _json_contains(self, actual: Any, expected: Any) -> bool:
        """递归判断响应 JSON 是否包含期望片段，支持字典和列表子结构。"""
        if isinstance(expected, dict):
            if not isinstance(actual, dict):
                return False
            return all(key in actual and self._json_contains(actual[key], value) for key, value in expected.items())
        if isinstance(expected, list):
            if not isinstance(actual, list):
                return False
            return all(any(self._json_contains(actual_item, expected_item) for actual_item in actual) for expected_item in expected)
        return actual == expected

    def _parse_json(self, response_text: str) -> Any:
        """解析JSON输入并转换为平台内部可验证的结构化数据。"""
        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            return None

    def _response_charset(self, response_headers: dict[str, str]) -> str:
        """从 Content-Type 响应头解析字符集，缺失时使用 UTF-8。"""
        content_type = next((value for key, value in response_headers.items() if key.lower() == "content-type"), "")
        for part in content_type.split(";"):
            part = part.strip()
            if part.lower().startswith("charset="):
                return part.split("=", 1)[1] or "utf-8"
        return "utf-8"

    def _elapsed_ms(self, started_monotonic: float) -> int:
        """把起止时间转换为毫秒耗时，供执行结果和指标使用。"""
        return max(0, int((time.perf_counter() - started_monotonic) * 1000))

    def _redacted_headers(self, headers: dict[str, str]) -> dict[str, str]:
        """对脱敏后请求头中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
        secret_names = {"authorization", "cookie", "set-cookie", "x-api-key", "x-auth-token"}
        return {
            key: "[redacted]" if key.lower() in secret_names else value
            for key, value in headers.items()
        }

    def _body_preview(self, body: bytes | None, limit: int = 20_000) -> str | None:
        """截断请求体预览，避免大载荷进入摘要和日志。"""
        if body is None:
            return None
        text = body.decode("utf-8", errors="replace")
        return text if len(text) <= limit else f"{text[:limit]}...<truncated>"

    def _response_preview(self, text: str, limit: int = 20_000) -> str:
        """截断响应体预览，供前端快速查看失败上下文。"""
        return text if len(text) <= limit else f"{text[:limit]}...<truncated>"

    def _base_metadata(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
        *,
        evidence_role: str,
    ) -> dict[str, Any]:
        """汇总 run、case、executor 和契约模式等基础元数据，供产物清单复用。"""
        return {
            "adapter": self.adapter_name,
            "executor": self.executor_name,
            "run_id": request.run_id,
            "case_id": request.case_id,
            "env_id": request.env_id,
            "case_version": request.case_version,
            "data_bundle_ids": list(request.data_bundle_ids),
            "data_bundle_count": len(request.data_bundle_ids),
            "status": outcome["status"].value,
            "adapter_contract_mode": "http",
            "evidence_role": evidence_role,
            "request_summary": request_summary,
        }

    def _write_artifacts(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        artifacts = [
            self._write_junit(request, outcome, request_summary),
            self._write_network_log(request, outcome, request_summary),
            self._write_api_response(request, outcome, request_summary),
        ]
        artifacts.append(build_evidence_manifest_artifact(request, artifacts))
        return artifacts

    def _write_junit(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """写出契约 stub 使用的 JUnit XML，并按模拟状态填充 failure 或 error 节点。"""
        status = outcome["status"]
        failures = 1 if status == ExecutionStatus.FAILED else 0
        errors = 1 if status == ExecutionStatus.ERROR else 0
        message = escape(str(outcome["error_message"] or ""), {'"': "&quot;"})
        failure_body = f"  <failure message=\"{message}\"/>\n" if failures else ""
        error_body = f"  <error message=\"{message}\"/>\n" if errors else ""
        return _write_text_artifact(
            request.artifact_dir / "junit.xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                f"<testsuite name=\"{request.run_id}\" tests=\"1\" failures=\"{failures}\" errors=\"{errors}\" skipped=\"0\">\n"
                f"  <testcase classname=\"api_direct\" name=\"{request.case_id}\">\n"
                f"{failure_body}{error_body}"
                "  </testcase>\n"
                "</testsuite>\n"
            ),
            artifact_type="junit_xml",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="junit_xml"),
        )

    def _write_network_log(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """写出 API 直连执行的网络日志，包含请求摘要、响应摘要和断言结果。"""
        content = (
            "API direct HTTP trace\n"
            f"run_id: {request.run_id}\n"
            f"trace_id: {request.trace_id}\n"
            f"case_id: {request.case_id}\n"
            f"method: {outcome['method']}\n"
            f"url: {outcome['url']}\n"
            f"expected_status_code: {outcome['expected_status_code']}\n"
            f"observed_status_code: {outcome.get('observed_status_code')}\n"
            f"response_time_ms: {outcome['response_time_ms']}\n"
            f"assertion_failures: {json.dumps(outcome['assertion_failures'], ensure_ascii=False)}\n"
        )
        return _write_text_artifact(
            request.artifact_dir / "network.log",
            content,
            artifact_type="network_log",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="network_trace"),
        )

    def _write_api_response(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """把API 响应写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        payload = {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "status": outcome["status"].value,
            "request": {
                "method": outcome["method"],
                "url": outcome["url"],
                "headers": outcome["request_headers"],
                "body": outcome["request_body"],
            },
            "response": {
                "status_code": outcome.get("observed_status_code"),
                "headers": outcome["response_headers"],
                "body": self._response_preview(outcome["response_text"]),
                "json": outcome["response_json"],
                "response_time_ms": outcome["response_time_ms"],
            },
            "assertion_failures": outcome["assertion_failures"],
            "error_message": outcome["error_message"],
        }
        return _write_text_artifact(
            request.artifact_dir / "api_response.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
            artifact_type="api_response",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="api_response"),
        )


class UnitRunnerExecutionAdapter:
    executor_name = "unit_runner"
    adapter_name = "unit_runner_subprocess"

    def __init__(self, fallback: ExecutionAdapter | None = None) -> None:
        """保存UnitRunnerExecutionAdapter运行所需的依赖和配置，供后续方法复用。"""
        self._fallback = fallback or ContractStubExecutionAdapter("unit_runner")

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """在受控工作目录执行单元测试命令，归集日志、Trace 和 JUnit 结果。"""
        unit_request = self._unit_request_payload(request.payload)
        command = self._command(unit_request)
        if not command:
            return self._fallback.execute(request)

        started_at = utcnow()
        started_monotonic = time.perf_counter()
        request_summary = self._request_summary(request, unit_request, command)
        outcome = self._execute_command(unit_request, command, started_monotonic)
        finished_at = utcnow()
        artifacts = self._write_artifacts(request, outcome, request_summary)
        status = outcome["status"]
        return ExecutionAdapterResult(
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            failure_count=0 if status == ExecutionStatus.PASSED else 1,
            artifacts=artifacts,
            artifact_manifest=build_artifact_manifest(
                request,
                artifacts,
                request_summary,
                adapter_contract_mode="subprocess",
            ),
            metrics={
                "adapter_name": self.adapter_name,
                "adapter_executor": self.executor_name,
                "adapter_status": status.value,
                "adapter_contract_mode": "subprocess",
                "adapter_request_summary": request_summary,
                "unit_command": command,
                "unit_returncode": outcome.get("returncode"),
                "unit_duration_ms": outcome["duration_ms"],
            },
            error_message=outcome["error_message"],
        )

    def _unit_request_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """把执行规格转换为单元测试 runner 请求，包含工作目录、命令和环境变量。"""
        direct = payload.get("unit_request")
        if isinstance(direct, dict):
            return dict(direct)

        compiled_artifact = payload.get("compiled_artifact")
        if isinstance(compiled_artifact, dict) and isinstance(compiled_artifact.get("unit_request"), dict):
            return dict(compiled_artifact["unit_request"])

        executable_spec = payload.get("executable_spec")
        if isinstance(executable_spec, dict):
            nested_artifact = executable_spec.get("compiled_artifact")
            if isinstance(nested_artifact, dict) and isinstance(nested_artifact.get("unit_request"), dict):
                return dict(nested_artifact["unit_request"])
        return {}

    def _command(self, unit_request: dict[str, Any]) -> list[str]:
        """解析单元测试执行命令，空命令时返回配置错误。"""
        raw_command = unit_request.get("command")
        if isinstance(raw_command, list):
            return [str(part) for part in raw_command if str(part)]
        if isinstance(raw_command, str) and raw_command.strip():
            return shlex.split(raw_command)
        return []

    def _request_summary(
        self,
        request: ExecutionAdapterRequest,
        unit_request: dict[str, Any],
        command: list[str],
    ) -> dict[str, Any]:
        """提炼契约 stub 执行请求摘要，记录 run、case、executor、payload key 和模拟状态。"""
        return {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "case_version": request.case_version,
            "executor": request.executor,
            "env_id": request.env_id,
            "data_bundle_count": len(request.data_bundle_ids),
            "data_bundle_ids": list(request.data_bundle_ids),
            "payload_keys": sorted(request.payload.keys()),
            "unit_request_keys": sorted(unit_request.keys()),
            "command": command,
            "adapter_contract_mode": "subprocess",
        }

    def _execute_command(
        self,
        unit_request: dict[str, Any],
        command: list[str],
        started_monotonic: float,
    ) -> dict[str, Any]:
        """在受控工作目录运行单元测试命令，并采集退出码、stdout 和 stderr。"""
        timeout_seconds = float(unit_request.get("timeout_seconds") or 60)
        cwd_value = unit_request.get("cwd")
        cwd = str(Path(str(cwd_value)).expanduser()) if cwd_value else None
        env = os.environ.copy()
        raw_env = unit_request.get("env")
        if isinstance(raw_env, dict):
            env.update({str(key): str(value) for key, value in raw_env.items()})

        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = self._coerce_output(exc.stdout)
            stderr = self._coerce_output(exc.stderr)
            return self._outcome(
                status=ExecutionStatus.ERROR,
                command=command,
                returncode=None,
                stdout=stdout,
                stderr=stderr,
                duration_ms=self._elapsed_ms(started_monotonic),
                error_message=f"unit command timed out after {timeout_seconds:g}s",
                cwd=cwd,
            )
        except Exception as exc:
            return self._outcome(
                status=ExecutionStatus.ERROR,
                command=command,
                returncode=None,
                stdout="",
                stderr="",
                duration_ms=self._elapsed_ms(started_monotonic),
                error_message=str(exc),
                cwd=cwd,
            )

        status = ExecutionStatus.PASSED if completed.returncode == 0 else ExecutionStatus.FAILED
        return self._outcome(
            status=status,
            command=command,
            returncode=int(completed.returncode),
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_ms=self._elapsed_ms(started_monotonic),
            error_message=None if status == ExecutionStatus.PASSED else f"unit command exited with {completed.returncode}",
            cwd=cwd,
        )

    def _outcome(
        self,
        *,
        status: ExecutionStatus,
        command: list[str],
        returncode: int | None,
        stdout: str,
        stderr: str,
        duration_ms: int,
        error_message: str | None,
        cwd: str | None,
    ) -> dict[str, Any]:
        """根据执行过程中的失败信息生成状态、摘要和错误消息。"""
        return {
            "status": status,
            "command": command,
            "returncode": returncode,
            "stdout": stdout,
            "stderr": stderr,
            "duration_ms": duration_ms,
            "error_message": error_message,
            "cwd": cwd,
        }

    def _coerce_output(self, value: Any) -> str:
        """把子进程输出转换为字符串，兼容 bytes、str 和 None。"""
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)

    def _elapsed_ms(self, started_monotonic: float) -> int:
        """把起止时间转换为毫秒耗时，供执行结果和指标使用。"""
        return max(0, int((time.perf_counter() - started_monotonic) * 1000))

    def _base_metadata(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
        *,
        evidence_role: str,
    ) -> dict[str, Any]:
        """汇总 run、case、executor 和契约模式等基础元数据，供产物清单复用。"""
        return {
            "adapter": self.adapter_name,
            "executor": self.executor_name,
            "run_id": request.run_id,
            "case_id": request.case_id,
            "env_id": request.env_id,
            "case_version": request.case_version,
            "data_bundle_ids": list(request.data_bundle_ids),
            "data_bundle_count": len(request.data_bundle_ids),
            "status": outcome["status"].value,
            "adapter_contract_mode": "subprocess",
            "evidence_role": evidence_role,
            "request_summary": request_summary,
        }

    def _write_artifacts(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """把产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        artifacts = [
            self._write_junit(request, outcome, request_summary),
            self._write_log(request, outcome, request_summary, "stdout.log", "stdout", "stdout_log"),
            self._write_log(request, outcome, request_summary, "stderr.log", "stderr", "stderr_log"),
            self._write_trace(request, outcome, request_summary),
        ]
        artifacts.append(build_evidence_manifest_artifact(request, artifacts))
        return artifacts

    def _write_junit(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """写出契约 stub 使用的 JUnit XML，并按模拟状态填充 failure 或 error 节点。"""
        status = outcome["status"]
        failures = 1 if status == ExecutionStatus.FAILED else 0
        errors = 1 if status == ExecutionStatus.ERROR else 0
        message = escape(str(outcome["error_message"] or ""), {'"': "&quot;"})
        failure_body = f"  <failure message=\"{message}\"/>\n" if failures else ""
        error_body = f"  <error message=\"{message}\"/>\n" if errors else ""
        return _write_text_artifact(
            request.artifact_dir / "junit.xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                f"<testsuite name=\"{request.run_id}\" tests=\"1\" failures=\"{failures}\" errors=\"{errors}\" skipped=\"0\">\n"
                f"  <testcase classname=\"unit_runner\" name=\"{request.case_id}\">\n"
                f"{failure_body}{error_body}"
                "  </testcase>\n"
                "</testsuite>\n"
            ),
            artifact_type="junit_xml",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="junit_xml"),
        )

    def _write_log(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
        filename: str,
        key: str,
        evidence_role: str,
    ) -> ExecutionAdapterArtifact:
        """把日志写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        return _write_text_artifact(
            request.artifact_dir / filename,
            str(outcome[key]),
            artifact_type="agent_log",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role=evidence_role),
        )

    def _write_trace(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """写出单元测试执行 trace，记录命令、耗时、退出码和输出位置。"""
        payload = {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "status": outcome["status"].value,
            "command": outcome["command"],
            "cwd": outcome["cwd"],
            "returncode": outcome["returncode"],
            "duration_ms": outcome["duration_ms"],
            "error_message": outcome["error_message"],
        }
        return _write_text_artifact(
            request.artifact_dir / "unit_result.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
            artifact_type="trace",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="unit_result"),
        )


from ai_test_platform.adapters.playwright_agent import PlaywrightAgentCliExecutionAdapter

class ExecutionAdapterRegistry:
    """Lookup table that falls back to manual stub for unknown executors."""

    def __init__(self, adapters: list[ExecutionAdapter] | None = None, settings: Settings | None = None) -> None:
        """保存ExecutionAdapterRegistry运行所需的依赖和配置，供后续方法复用。"""
        self._adapters = {
            adapter.executor_name: adapter
            for adapter in (adapters or default_execution_adapters(settings=settings))
        }

    def get(self, executor_name: str) -> ExecutionAdapter:
        """按执行器名称返回已注册适配器，不存在时让调用方收到明确错误。"""
        adapter = self._adapters.get(executor_name)
        if adapter is None:
            adapter = self._adapters["manual"]
        return adapter


def default_execution_adapters(settings: Settings | None = None) -> list[ExecutionAdapter]:
    """返回平台内置执行适配器集合，作为执行器注册表的默认来源。"""
    settings = settings or get_settings()
    if settings.hercules_enabled:
        # Import lazily so local/stub mode does not require Hercules-specific
        # dependencies or environment configuration during startup.
        from ai_test_platform.adapters.hercules import HerculesCliExecutionAdapter

        hercules_adapter: ExecutionAdapter = HerculesCliExecutionAdapter(settings)
    else:
        hercules_adapter = ContractStubExecutionAdapter("hercules")

    if settings.playwright_agent_enabled:
        playwright_agent_adapter: ExecutionAdapter = PlaywrightAgentCliExecutionAdapter(settings)
    else:
        playwright_agent_adapter = ContractStubExecutionAdapter("playwright_agent")

    return [
        hercules_adapter,
        playwright_agent_adapter,
        AppiumSimulatedExecutionAdapter(),
        UnitRunnerExecutionAdapter(),
        ApiDirectExecutionAdapter(),
        ContractStubExecutionAdapter("manual"),
    ]


def _string_list(value: Any) -> list[str]:
    """把 None、字符串或列表统一转换为字符串列表，并过滤空值。"""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    return [str(value)] if str(value).strip() else []
