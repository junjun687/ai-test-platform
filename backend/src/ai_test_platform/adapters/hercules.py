"""Hercules CLI execution adapter.

The adapter materializes the run into a Hercules-compatible project directory,
launches the CLI, then normalizes logs, reports, and evidence files back into
the platform adapter contract.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
import xml.etree.ElementTree as ET
from hashlib import sha256
from pathlib import Path
from typing import Any

from ai_test_platform.adapters.execution import (
    ExecutionAdapterArtifact,
    ExecutionAdapterRequest,
    ExecutionAdapterResult,
    build_evidence_manifest_artifact,
)
from ai_test_platform.adapters.process_control import process_group_options, terminate_process_tree
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.settings import Settings, is_configured_secret


SENSITIVE_ARG_NAMES = {
    "--llm-model-api-key",
    "--portkey-api-key",
}
SENSITIVE_ENV_FRAGMENTS = (
    "API_KEY",
    "ACCESS_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
)


class HerculesCliExecutionAdapter:
    executor_name = "hercules"
    adapter_name = "hercules_cli"

    def __init__(self, settings: Settings) -> None:
        """保存HerculesCliExecutionAdapter运行所需的依赖和配置，供后续方法复用。"""
        self.settings = settings

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """准备 Hercules 项目并启动 CLI 执行，持续跟踪取消、超时和结果产物。"""
        started_at = utcnow()
        # Prepare all input files before launching the external process so
        # configuration errors still produce inspectable artifacts.
        project = self._prepare_project(request, started_at)
        env = self._build_env(request, project)
        try:
            command = self._build_command(project)
        except ValueError as exc:
            self._write_run_request(request, project, [], env, started_at)
            return self._finalize(
                request,
                project,
                started_at,
                stdout="",
                stderr=str(exc),
                exit_code=None,
                adapter_status="configuration_error",
                error_message=str(exc),
            )
        self._write_run_request(request, project, command, env, started_at)

        try:
            # stdout/stderr are captured for debugging and evidence review.
            process = subprocess.Popen(
                command,
                cwd=self._cli_cwd(),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                **process_group_options(),
            )
            self._write_process_state(request, project, process.pid, started_at)
            stdout, stderr, exit_code, adapter_status, error_message = self._wait_for_process(request, process)
        except OSError as exc:
            return self._finalize(
                request,
                project,
                started_at,
                stdout="",
                stderr=str(exc),
                exit_code=None,
                adapter_status="launch_error",
                error_message=f"Hercules CLI launch failed: {exc}",
            )

        return self._finalize(
            request,
            project,
            started_at,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            adapter_status=adapter_status,
            error_message=error_message,
        )

    def _prepare_project(self, request: ExecutionAdapterRequest, started_at: Any) -> dict[str, Path]:
        """为 Hercules 执行创建临时项目目录，并写入 Feature、数据和 manifest。"""

        project_base = request.artifact_dir
        paths = {
            "project_base": project_base,
            "input_dir": project_base / "input",
            "feature_file": project_base / "input" / "test.feature",
            "output_dir": project_base / "output",
            "test_data_dir": project_base / "test_data",
            "proofs_root": project_base / "proofs",
            "logs_root": project_base / "log_files",
            "gherkin_dir": project_base / "gherkin_files",
            "manifests_dir": project_base / "manifests",
            "stdout_path": project_base / "stdout.log",
            "stderr_path": project_base / "stderr.log",
            "result_path": project_base / "hercules_run_result.json",
        }
        for path in paths.values():
            if path.suffix:
                path.parent.mkdir(parents=True, exist_ok=True)
            else:
                path.mkdir(parents=True, exist_ok=True)

        feature_text = self._feature_text(request)
        paths["feature_file"].write_text(feature_text, encoding="utf-8")
        self._write_test_data(request, paths["test_data_dir"])
        self._write_project_manifest(request, paths, feature_text, started_at)
        return paths

    def _feature_text(self, request: ExecutionAdapterRequest) -> str:
        # Prefer compiled BDD, then explicit feature files, then synthesize a
        # minimal feature so the CLI receives a valid project every time.
        """选择可执行规格中的 Feature 文本；缺失时从功能用例生成 Feature。"""
        payload = request.payload
        for key in ("feature_text", "feature_content"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.rstrip() + "\n"

        bdd = payload.get("bdd")
        if isinstance(bdd, dict):
            value = bdd.get("feature_text")
            if isinstance(value, str) and value.strip():
                return value.rstrip() + "\n"

        feature_file = payload.get("feature_file")
        if isinstance(feature_file, str):
            path = Path(feature_file).expanduser()
            if path.exists() and path.is_file():
                return path.read_text(encoding="utf-8").rstrip() + "\n"

        feature_from_case = self._feature_text_from_functional_case(request)
        if feature_from_case:
            return feature_from_case

        return (
            f"@case_id={request.case_id}\n"
            f"@env={request.env_id}\n"
            f"@executor={request.executor}\n"
            f"Feature: Executable case {request.case_id}\n\n"
            f"  Scenario: Run {request.case_id} version {request.case_version}\n"
            f"    Given test environment {request.env_id} is available\n"
            f"    When I execute test case {request.case_id}\n"
            "    Then the expected result should be verified\n"
        )

    def _feature_text_from_functional_case(self, request: ExecutionAdapterRequest) -> str | None:
        """把功能用例标题、前置条件、步骤和预期结果渲染为 Gherkin Feature。"""
        functional_case = request.payload.get("functional_case")
        if not isinstance(functional_case, dict):
            compiled_artifact = request.payload.get("compiled_artifact")
            if isinstance(compiled_artifact, dict):
                functional_case = compiled_artifact
            else:
                executable_spec = request.payload.get("executable_spec")
                nested_artifact = executable_spec.get("compiled_artifact") if isinstance(executable_spec, dict) else None
                functional_case = nested_artifact if isinstance(nested_artifact, dict) else {}
        business_steps = _string_list(functional_case.get("business_steps"))
        expected_results = _string_list(functional_case.get("expected_results"))
        if not business_steps and not expected_results:
            return None
        title = str(functional_case.get("title") or request.case_id)
        scenario = str(functional_case.get("scenario") or title)
        requirement_id = str(functional_case.get("requirement_id") or "")
        test_point_id = str(functional_case.get("test_point_id") or "")
        lines = [
            f"@case_id={request.case_id}",
            f"@env={request.env_id}",
            f"@executor={request.executor}",
        ]
        if requirement_id:
            lines.append(f"@requirement_id={requirement_id}")
        if test_point_id:
            lines.append(f"@test_point_id={test_point_id}")
        lines.extend(
            [
                f"Feature: {title}",
                "",
                f"  Scenario: {scenario}",
                f"    Given test environment {request.env_id} is available",
            ]
        )
        for step in business_steps:
            lines.append(f"    When {step}")
        for expected in expected_results:
            lines.append(f"    Then {expected}")
        return "\n".join(lines).rstrip() + "\n"

    def _write_test_data(self, request: ExecutionAdapterRequest, test_data_dir: Path) -> None:
        """把测试数据写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        test_data_dir.mkdir(parents=True, exist_ok=True)
        data_payload = {
            "run_id": request.run_id,
            "case_id": request.case_id,
            "case_version": request.case_version,
            "env_id": request.env_id,
            "data_bundle_ids": request.data_bundle_ids,
            "data_bundles": request.payload.get("data_bundles", []),
            "functional_case": request.payload.get("functional_case", {}),
            "test_data": request.payload.get("test_data", {}),
        }
        (test_data_dir / "test_data.json").write_text(
            json.dumps(data_payload, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        (test_data_dir / "test_data.txt").write_text(
            self._plain_test_data(data_payload),
            encoding="utf-8",
        )

    def _plain_test_data(self, data_payload: dict[str, Any]) -> str:
        """从测试数据包中剥离敏感字段，仅保留 Hercules 可读取的明文测试数据。"""
        lines = [
            f"run_id: {data_payload['run_id']}",
            f"case_id: {data_payload['case_id']}",
            f"case_version: {data_payload['case_version']}",
            f"env_id: {data_payload['env_id']}",
            f"data_bundle_ids: {', '.join(data_payload['data_bundle_ids'])}",
            "",
            "Structured test data is available in test_data.json.",
        ]
        return "\n".join(lines).rstrip() + "\n"

    def _write_project_manifest(
        self,
        request: ExecutionAdapterRequest,
        paths: dict[str, Path],
        feature_text: str,
        started_at: Any,
    ) -> None:
        """把项目清单写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        feature_hash = f"sha256:{sha256(feature_text.encode('utf-8')).hexdigest()}"
        manifest = {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "case_version": request.case_version,
            "executor": request.executor,
            "project_base": str(paths["project_base"]),
            "input_feature": str(paths["feature_file"]),
            "test_data_path": str(paths["test_data_dir"]),
            "output_path": str(paths["output_dir"]),
            "proofs_path": str(paths["proofs_root"]),
            "logs_path": str(paths["logs_root"]),
            "manifests_path": str(paths["manifests_dir"]),
            "feature_hash": feature_hash,
            "created_at": started_at.isoformat(),
            "bdd": self._manifest_bdd(request),
        }
        self._write_json(paths["manifests_dir"] / "hercules_project_manifest.json", manifest)
        self._write_json(
            paths["manifests_dir"] / "test_data_manifest.json",
            {
                "run_id": request.run_id,
                "data_bundle_ids": request.data_bundle_ids,
                "test_data_path": str(paths["test_data_dir"]),
            },
        )

    def _manifest_bdd(self, request: ExecutionAdapterRequest) -> dict[str, Any]:
        """生成 Hercules manifest 中的 BDD 配置段，指向 feature 和测试数据文件。"""
        bdd = request.payload.get("bdd")
        if not isinstance(bdd, dict):
            return {}
        return {
            "request_id": bdd.get("request_id"),
            "feature_file_name": bdd.get("feature_file_name"),
            "feature_hash": bdd.get("feature_hash"),
            "compiler_version": bdd.get("compiler_version"),
        }

    def _write_run_request(
        self,
        request: ExecutionAdapterRequest,
        paths: dict[str, Path],
        command: list[str],
        env: dict[str, str],
        started_at: Any,
    ) -> None:
        """把 Hercules 运行请求写入产物目录，便于复现 CLI 输入。"""
        payload = {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "feature_file": str(paths["feature_file"]),
            "project_base": str(paths["project_base"]),
            "test_data_path": str(paths["test_data_dir"]),
            "env": self._redacted_env(env),
            "env_keys": sorted(env.keys()),
            "llm": {
                "model": env.get("LLM_MODEL_NAME"),
                "api_type": env.get("LLM_MODEL_API_TYPE"),
                "base_url": env.get("LLM_MODEL_BASE_URL"),
                "temperature": env.get("LLM_MODEL_TEMPERATURE"),
                "api_key_configured": is_configured_secret(env.get("LLM_MODEL_API_KEY")),
            },
            "command": self._redacted_command(command),
            "timeout_seconds": self.settings.hercules_timeout_seconds,
            "cancellation_file": request.payload.get("cancellation_file"),
            "created_at": started_at.isoformat(),
        }
        self._write_json(paths["manifests_dir"] / "hercules_run_request.json", payload)

    def _write_process_state(
        self,
        request: ExecutionAdapterRequest,
        paths: dict[str, Path],
        pid: int,
        started_at: Any,
    ) -> None:
        """记录 Hercules 子进程启动、退出码、超时和取消状态。"""
        self._write_json(
            paths["manifests_dir"] / "hercules_process_state.json",
            {
                "run_id": request.run_id,
                "trace_id": request.trace_id,
                "pid": pid,
                "cancellation_file": request.payload.get("cancellation_file"),
                "started_at": started_at.isoformat(),
            },
        )

    def _wait_for_process(
        self,
        request: ExecutionAdapterRequest,
        process: subprocess.Popen[str],
    ) -> tuple[str, str, int | None, str, str | None]:
        # Poll in short intervals so cancel requests can interrupt long CLI runs.
        """等待 Hercules 子进程结束，并在超时或取消时返回对应状态。"""
        deadline = time.monotonic() + max(self.settings.hercules_timeout_seconds, 1)
        while True:
            if self._cancel_requested(request):
                stdout, stderr = self._terminate_process(process)
                return (
                    stdout,
                    stderr,
                    None,
                    "cancelled",
                    "Hercules CLI cancelled by execution control request",
                )

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                stdout, stderr = self._terminate_process(process)
                return (
                    stdout,
                    stderr,
                    None,
                    "timeout",
                    f"Hercules CLI timed out after {self.settings.hercules_timeout_seconds}s",
                )

            try:
                stdout, stderr = process.communicate(timeout=min(1.0, remaining))
                return stdout, stderr, process.returncode, "completed", None
            except subprocess.TimeoutExpired:
                continue

    def _terminate_process(self, process: subprocess.Popen[str]) -> tuple[str, str]:
        """终止 Hercules 子进程；温和停止失败时升级为 kill。"""
        terminate_process_tree(process, timeout_seconds=5)
        stdout, stderr = process.communicate()
        return stdout, stderr

    def _cancel_requested(self, request: ExecutionAdapterRequest) -> bool:
        """检查执行取消文件是否出现，用于在等待 CLI 时安全停止。"""
        cancellation_file = request.payload.get("cancellation_file")
        if not isinstance(cancellation_file, str) or not cancellation_file.strip():
            return False
        return Path(cancellation_file).expanduser().exists()

    def _build_command(self, paths: dict[str, Path]) -> list[str]:
        """根据当前记录和输入参数生成命令，供后续校验、导出、回写或执行使用。"""
        command = shlex.split(self.settings.hercules_command)
        if not command:
            raise ValueError("HERCULES_COMMAND cannot be empty")
        return [
            *command,
            "--project-base",
            str(paths["project_base"]),
            "--input-file",
            str(paths["feature_file"]),
            "--output-path",
            str(paths["output_dir"]),
            "--test-data-path",
            str(paths["test_data_dir"]),
        ]

    def _build_env(self, request: ExecutionAdapterRequest, paths: dict[str, Path]) -> dict[str, str]:
        """根据当前记录和输入参数生成环境变量，供后续校验、导出、回写或执行使用。"""
        env = dict(os.environ)
        env.update(
            {
                "AUTO_MODE": "1",
                "TELEMETRY_ENABLED": "0",
                "EXECUTE_BULK": "false",
                "PROJECT_SOURCE_ROOT": str(paths["project_base"]),
                "INPUT_GHERKIN_FILE_PATH": str(paths["feature_file"]),
                "JUNIT_XML_BASE_PATH": str(paths["output_dir"]),
                "TEST_DATA_PATH": str(paths["test_data_dir"]),
                "SCREEN_SHOT_PATH": str(paths["proofs_root"]),
                "SOURCE_LOG_FOLDER_PATH": str(paths["logs_root"]),
                "TMP_GHERKIN_PATH": str(paths["gherkin_dir"]),
                "SAVE_CHAT_LOGS_TO_FILE": "true",
                "LOG_MESSAGES_FORMAT": "json",
                "PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION": "python",
            }
        )
        env.update(self._browser_env(request))
        env.update(self._llm_env())

        runtime_env = request.payload.get("hercules_env")
        if isinstance(runtime_env, dict):
            env.update({str(key): str(value) for key, value in runtime_env.items() if value is not None})
        return env

    def _browser_env(self, request: ExecutionAdapterRequest) -> dict[str, str]:
        """根据环境配置生成浏览器相关环境变量。"""
        env_profile = request.payload.get("env_profile")
        browser = env_profile.get("browser", {}) if isinstance(env_profile, dict) else {}
        evidence = env_profile.get("evidence", {}) if isinstance(env_profile, dict) else {}
        return {
            "BROWSER_TYPE": str(browser.get("type") or "chromium"),
            "HEADLESS": self._bool_string(browser.get("headless", True)),
            "BROWSER_RESOLUTION": str(browser.get("resolution") or "1920,1080"),
            "RUN_DEVICE": str(browser.get("device") or "desktop"),
            "RECORD_VIDEO": self._bool_string(evidence.get("video", True)),
            "TAKE_SCREENSHOTS": self._bool_string(evidence.get("screenshots", True)),
            "CAPTURE_NETWORK": self._bool_string(evidence.get("network", True)),
        }

    def _llm_env(self) -> dict[str, str]:
        """根据模型配置生成 Hercules CLI 所需的 LLM 环境变量。"""
        values = {
            "LLM_MODEL_NAME": self.settings.hercules_llm_model,
            "LLM_MODEL_API_KEY": self.settings.hercules_llm_model_api_key,
            "LLM_MODEL_API_TYPE": self.settings.hercules_llm_model_api_type,
            "LLM_MODEL_BASE_URL": self.settings.hercules_llm_model_base_url,
            "LLM_MODEL_TEMPERATURE": (
                str(self.settings.hercules_llm_temperature)
                if self.settings.hercules_llm_temperature is not None
                else None
            ),
        }
        return {key: str(value) for key, value in values.items() if value is not None}

    def _cli_cwd(self) -> str | None:
        """解析 Hercules CLI 工作目录，优先使用显式配置。"""
        if not self.settings.hercules_cli_cwd:
            return None
        return str(Path(self.settings.hercules_cli_cwd).expanduser().resolve())

    def _finalize(
        self,
        request: ExecutionAdapterRequest,
        paths: dict[str, Path],
        started_at: Any,
        *,
        stdout: str,
        stderr: str,
        exit_code: int | None,
        adapter_status: str,
        error_message: str | None,
    ) -> ExecutionAdapterResult:
        """收集 Hercules 执行结果、产物和错误信息并生成标准化适配器结果。"""
        stdout_artifact = self._write_text_artifact(paths["stdout_path"], stdout, "agent_log", request)
        stderr_artifact = self._write_text_artifact(paths["stderr_path"], stderr, "agent_log", request)

        junit_xml = self._latest_file(paths["output_dir"], "*.xml")
        html_report = self._latest_file(paths["output_dir"], "*.html")
        junit_summary = self._junit_summary(junit_xml) if junit_xml else {"failures": 0, "errors": 0}

        status, resolved_error = self._status_from_result(
            exit_code=exit_code,
            adapter_status=adapter_status,
            junit_xml=junit_xml,
            failures=junit_summary["failures"],
            errors=junit_summary["errors"],
            error_message=error_message,
        )
        finished_at = utcnow()
        duration_seconds = max((finished_at - started_at).total_seconds(), 0)

        artifacts = [stdout_artifact, stderr_artifact]
        artifacts.extend(self._known_result_artifacts(request, paths, junit_xml, html_report))
        artifacts.extend(self._evidence_artifacts(request, paths["proofs_root"]))
        result_artifact = self._write_run_result(
            request,
            paths,
            started_at,
            finished_at,
            duration_seconds,
            exit_code,
            status,
            resolved_error,
            artifacts,
            junit_xml,
            html_report,
        )
        artifacts.append(result_artifact)
        artifacts.append(build_evidence_manifest_artifact(request, artifacts))

        artifact_manifest = self._artifact_manifest(paths, artifacts, junit_xml, html_report)
        failure_count = int(junit_summary["failures"]) + int(junit_summary["errors"])
        if status in {ExecutionStatus.FAILED, ExecutionStatus.ERROR} and failure_count == 0:
            failure_count = 1

        return ExecutionAdapterResult(
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            failure_count=failure_count,
            artifacts=artifacts,
            artifact_manifest=artifact_manifest,
            metrics={
                "adapter_name": self.adapter_name,
                "adapter_executor": self.executor_name,
                "adapter_status": adapter_status,
                "adapter_contract_mode": "cli",
                "hercules_exit_code": exit_code,
                "hercules_project_base": str(paths["project_base"]),
                "hercules_cli_cwd": self._cli_cwd(),
                "hercules_duration_seconds": duration_seconds,
                "hercules_artifact_count": len(artifacts),
                "junit_failures": junit_summary["failures"],
                "junit_errors": junit_summary["errors"],
            },
            error_message=resolved_error,
        )

    def _status_from_result(
        self,
        *,
        exit_code: int | None,
        adapter_status: str,
        junit_xml: Path | None,
        failures: int,
        errors: int,
        error_message: str | None,
    ) -> tuple[ExecutionStatus, str | None]:
        """把 Hercules 结果状态映射为平台执行状态枚举。"""
        if adapter_status == "configuration_error":
            return ExecutionStatus.ERROR, error_message
        if adapter_status == "cancelled":
            return ExecutionStatus.CANCELLED, error_message
        if adapter_status == "timeout":
            return ExecutionStatus.ERROR, error_message
        if adapter_status == "launch_error":
            return ExecutionStatus.ERROR, error_message
        if exit_code not in (0, None) and junit_xml is None:
            return ExecutionStatus.ERROR, f"Hercules CLI exited with code {exit_code} and produced no JUnit XML"
        if junit_xml is None:
            return ExecutionStatus.ERROR, "Hercules CLI produced no JUnit XML"
        if errors > 0:
            return ExecutionStatus.ERROR, f"Hercules JUnit reported {errors} error(s)"
        if failures > 0:
            return ExecutionStatus.FAILED, f"Hercules JUnit reported {failures} failure(s)"
        if exit_code not in (0, None):
            return ExecutionStatus.FAILED, f"Hercules CLI exited with code {exit_code}"
        return ExecutionStatus.PASSED, None

    def _known_result_artifacts(
        self,
        request: ExecutionAdapterRequest,
        paths: dict[str, Path],
        junit_xml: Path | None,
        html_report: Path | None,
    ) -> list[ExecutionAdapterArtifact]:
        """枚举 Hercules 运行目录中约定名称的结果产物。"""
        artifacts: list[ExecutionAdapterArtifact] = []
        manifest_dir = paths["manifests_dir"]
        for manifest in sorted(manifest_dir.glob("*.json")):
            artifacts.append(self._file_artifact(manifest, "run_manifest", request))
        if junit_xml:
            artifacts.append(self._file_artifact(junit_xml, "junit_xml", request))
        if html_report:
            artifacts.append(self._file_artifact(html_report, "html_report", request))
        return artifacts

    def _evidence_artifacts(
        self,
        request: ExecutionAdapterRequest,
        proofs_root: Path,
    ) -> list[ExecutionAdapterArtifact]:
        """从 Hercules 输出中筛选截图、视频、日志等证据产物。"""
        if not proofs_root.exists():
            return []
        artifacts: list[ExecutionAdapterArtifact] = []
        for path in sorted(proofs_root.rglob("*")):
            if not path.is_file():
                continue
            artifact_type = self._evidence_type(path)
            if artifact_type:
                artifacts.append(self._file_artifact(path, artifact_type, request))
        return artifacts

    def _evidence_type(self, path: Path) -> str | None:
        """根据文件扩展名推断证据类型。"""
        suffix = path.suffix.lower()
        path_text = str(path).lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp"} or "screenshots" in path_text:
            return "screenshot"
        if suffix in {".mp4", ".webm", ".mov"} or "videos" in path_text:
            return "video"
        if "network" in path_text:
            return "network_log"
        if suffix in {".log", ".json", ".txt"}:
            return "agent_log"
        return None

    def _write_run_result(
        self,
        request: ExecutionAdapterRequest,
        paths: dict[str, Path],
        started_at: Any,
        finished_at: Any,
        duration_seconds: float,
        exit_code: int | None,
        status: ExecutionStatus,
        error_message: str | None,
        artifacts: list[ExecutionAdapterArtifact],
        junit_xml: Path | None,
        html_report: Path | None,
    ) -> ExecutionAdapterArtifact:
        """把结果写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        payload = {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "status": status.value,
            "exit_code": exit_code,
            "junit_xml": str(junit_xml) if junit_xml else None,
            "html_report": str(html_report) if html_report else None,
            "proofs_root": str(paths["proofs_root"]),
            "logs_root": str(paths["logs_root"]),
            "stdout_path": str(paths["stdout_path"]),
            "stderr_path": str(paths["stderr_path"]),
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_seconds": duration_seconds,
            "error_message": error_message,
            "artifact_paths": [str(artifact.path) for artifact in artifacts],
        }
        return self._write_json_artifact(paths["result_path"], payload, "run_result", request)

    def _artifact_manifest(
        self,
        paths: dict[str, Path],
        artifacts: list[ExecutionAdapterArtifact],
        junit_xml: Path | None,
        html_report: Path | None,
    ) -> dict[str, Any]:
        """汇总适配器产物路径、请求摘要和执行模式，形成前端可展示的产物清单。"""
        manifest: dict[str, Any] = {
            "project_base": str(paths["project_base"]),
            "input_feature": str(paths["feature_file"]),
            "test_data_path": str(paths["test_data_dir"]),
            "output_path": str(paths["output_dir"]),
            "logs_root": str(paths["logs_root"]),
            "proofs_root": str(paths["proofs_root"]),
            "stdout_path": str(paths["stdout_path"]),
            "stderr_path": str(paths["stderr_path"]),
            "screenshots": [],
            "videos": [],
            "network_logs": [],
            "agent_logs": [],
            "run_manifests": [],
        }
        if junit_xml:
            manifest["junit_xml"] = str(junit_xml)
        if html_report:
            manifest["html_report"] = str(html_report)
            manifest["html_reports"] = [str(html_report)]

        for artifact in artifacts:
            path = str(artifact.path)
            if artifact.artifact_type == "evidence_manifest":
                manifest["evidence_manifest"] = path
            elif artifact.artifact_type == "screenshot":
                manifest["screenshots"].append(path)
            elif artifact.artifact_type == "video":
                manifest["videos"].append(path)
            elif artifact.artifact_type == "network_log":
                manifest["network_logs"].append(path)
            elif artifact.artifact_type == "agent_log":
                manifest["agent_logs"].append(path)
            elif artifact.artifact_type == "run_manifest":
                manifest["run_manifests"].append(path)
            elif artifact.artifact_type == "run_result":
                manifest["run_result"] = path
        return manifest

    def _junit_summary(self, path: Path) -> dict[str, int]:
        """解析 JUnit XML 中的 tests、failures、errors 和 skipped 汇总。"""
        try:
            root = ET.fromstring(path.read_text(encoding="utf-8"))
        except (ET.ParseError, OSError, UnicodeDecodeError):
            return {"failures": 0, "errors": 1}

        failures = self._sum_junit_attr(root, "failures")
        errors = self._sum_junit_attr(root, "errors")
        if failures == 0:
            failures = sum(1 for element in root.iter() if self._tag_name(element.tag) == "failure")
        if errors == 0:
            errors = sum(1 for element in root.iter() if self._tag_name(element.tag) == "error")
        return {"failures": failures, "errors": errors}

    def _sum_junit_attr(self, root: ET.Element, name: str) -> int:
        """累加 JUnit XML 节点中的指定数值属性。"""
        total = 0
        for element in root.iter():
            if self._tag_name(element.tag) != "testsuite":
                continue
            value = element.attrib.get(name)
            if value is None:
                continue
            try:
                total += int(value)
            except ValueError:
                continue
        return total

    def _tag_name(self, tag: str) -> str:
        """去掉 XML 命名空间后返回标签本名。"""
        return tag.rsplit("}", 1)[-1]

    def _latest_file(self, root: Path, pattern: str) -> Path | None:
        """从候选路径中选择最近修改的文件。"""
        if not root.exists():
            return None
        candidates = [path for path in root.rglob(pattern) if path.is_file()]
        if not candidates:
            return None
        return max(candidates, key=lambda path: path.stat().st_mtime)

    def _write_text_artifact(
        self,
        path: Path,
        content: str,
        artifact_type: str,
        request: ExecutionAdapterRequest,
    ) -> ExecutionAdapterArtifact:
        """把文本产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        digest = sha256(content.encode("utf-8")).hexdigest()
        return ExecutionAdapterArtifact(
            artifact_type=artifact_type,
            path=path,
            hash=f"sha256:{digest}",
            metadata=self._artifact_metadata(request),
        )

    def _write_json_artifact(
        self,
        path: Path,
        payload: dict[str, Any],
        artifact_type: str,
        request: ExecutionAdapterRequest,
    ) -> ExecutionAdapterArtifact:
        """把JSON 产物写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        content = json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n"
        return self._write_text_artifact(path, content, artifact_type, request)

    def _file_artifact(
        self,
        path: Path,
        artifact_type: str,
        request: ExecutionAdapterRequest,
    ) -> ExecutionAdapterArtifact:
        """把已有文件包装为执行产物记录，并计算 hash 和 metadata。"""
        return ExecutionAdapterArtifact(
            artifact_type=artifact_type,
            path=path,
            hash=self._file_hash(path),
            metadata=self._artifact_metadata(request),
        )

    def _artifact_metadata(self, request: ExecutionAdapterRequest) -> dict[str, Any]:
        """为文件产物生成类型、大小、时间和来源 metadata。"""
        return {
            "adapter": self.adapter_name,
            "executor": self.executor_name,
            "run_id": request.run_id,
            "case_id": request.case_id,
            "env_id": request.env_id,
        }

    def _file_hash(self, path: Path) -> str | None:
        """计算产物文件 SHA-256，用于证据完整性和追溯。"""
        try:
            digest = sha256(path.read_bytes()).hexdigest()
        except OSError:
            return None
        return f"sha256:{digest}"

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        """把JSON写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )

    def _redacted_env(self, env: dict[str, str]) -> dict[str, str]:
        # Only persist a whitelisted env snapshot and mask secret-like keys.
        """对脱敏后环境变量中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
        keys = {
            "AUTO_MODE",
            "TELEMETRY_ENABLED",
            "HEADLESS",
            "RECORD_VIDEO",
            "TAKE_SCREENSHOTS",
            "CAPTURE_NETWORK",
            "RUN_DEVICE",
            "BROWSER_TYPE",
            "BROWSER_RESOLUTION",
            "PROJECT_SOURCE_ROOT",
            "INPUT_GHERKIN_FILE_PATH",
            "JUNIT_XML_BASE_PATH",
            "TEST_DATA_PATH",
            "LLM_MODEL_NAME",
            "LLM_MODEL_API_TYPE",
            "LLM_MODEL_BASE_URL",
            "LLM_MODEL_TEMPERATURE",
        }
        return {
            key: ("***" if self._is_sensitive_key(key) else value)
            for key, value in env.items()
            if key in keys or key.startswith("HERCULES_")
        }

    def _redacted_command(self, command: list[str]) -> str:
        """对脱敏后命令中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
        redacted: list[str] = []
        previous_sensitive = False
        for token in command:
            if previous_sensitive:
                redacted.append("***")
                previous_sensitive = False
                continue
            if token in SENSITIVE_ARG_NAMES:
                redacted.append(token)
                previous_sensitive = True
                continue
            if any(token.startswith(f"{name}=") for name in SENSITIVE_ARG_NAMES):
                name, _value = token.split("=", 1)
                redacted.append(f"{name}=***")
                continue
            redacted.append(token)
        return shlex.join(redacted)

    def _is_sensitive_key(self, key: str) -> bool:
        """判断敏感 key条件是否成立，供分支选择、门禁或输入校验使用。"""
        upper_key = key.upper()
        return any(fragment in upper_key for fragment in SENSITIVE_ENV_FRAGMENTS)

    def _bool_string(self, value: Any) -> str:
        """把布尔配置转换为 Hercules CLI 期望的字符串值。"""
        if isinstance(value, str):
            return "true" if value.lower() in {"1", "true", "yes", "on"} else "false"
        return "true" if bool(value) else "false"

    def _decode_process_output(self, output: str | bytes | None) -> str:
        """把子进程输出按 UTF-8 解码，失败时保留替换字符。"""
        if output is None:
            return ""
        if isinstance(output, bytes):
            return output.decode("utf-8", errors="replace")
        return output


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
