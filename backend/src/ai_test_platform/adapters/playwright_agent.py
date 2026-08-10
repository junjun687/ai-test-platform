"""Playwright Agent CLI execution adapter."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from ai_test_platform.adapters.execution_contracts import (
    ExecutionAdapter,
    ExecutionAdapterArtifact,
    ExecutionAdapterRequest,
    ExecutionAdapterResult,
    build_artifact_manifest,
    build_evidence_manifest_artifact,
    _file_artifact,
    _write_text_artifact,
)
from ai_test_platform.adapters.process_control import process_group_options, terminate_process_tree
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.settings import Settings

class PlaywrightAgentCliExecutionAdapter:
    executor_name = "playwright_agent"
    adapter_name = "playwright_agent_cli"

    def __init__(self, settings: Settings, fallback: ExecutionAdapter | None = None) -> None:
        """Store settings for invoking the official Playwright Agent CLI."""
        self._settings = settings
        if fallback is None:
            # Imported lazily because execution.py re-exports this adapter.
            from ai_test_platform.adapters.execution import ContractStubExecutionAdapter

            fallback = ContractStubExecutionAdapter("playwright_agent")
        self._fallback = fallback

    def execute(self, request: ExecutionAdapterRequest) -> ExecutionAdapterResult:
        """Run Playwright Agent CLI commands and normalize evidence into platform artifacts."""
        agent_request = self._playwright_agent_payload(request.payload)
        runner_configured = bool(self._settings.playwright_node_path and self._settings.playwright_runner_path)
        commands = self._runner_command(request) if runner_configured else self._commands(request, agent_request)
        if not commands:
            return self._fallback.execute(request)

        started_at = utcnow()
        started_monotonic = time.perf_counter()
        request_summary = self._request_summary(request, agent_request, commands)
        outcome = (
            self._execute_runner(request, agent_request, commands[0], started_monotonic)
            if runner_configured
            else self._execute_commands(request, agent_request, commands, started_monotonic)
        )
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
                adapter_contract_mode=outcome["contract_mode"],
            ),
            metrics={
                "adapter_name": self.adapter_name,
                "adapter_executor": self.executor_name,
                "adapter_status": status.value,
                "adapter_contract_mode": outcome["contract_mode"],
                "adapter_request_summary": request_summary,
                "playwright_command_count": len(commands),
                "playwright_returncodes": [record.get("returncode") for record in outcome["command_results"]],
                "playwright_duration_ms": outcome["duration_ms"],
                "playwright_session_id": outcome["session_id"],
                "playwright_mcp_configured": bool(outcome["mcp_config"]),
            },
            error_message=outcome["error_message"],
        )

    def _playwright_agent_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Extract Playwright Agent request payload from direct or compiled artifact context."""
        direct = payload.get("playwright_agent")
        if isinstance(direct, dict):
            return dict(direct)

        compiled_artifact = payload.get("compiled_artifact")
        if isinstance(compiled_artifact, dict) and isinstance(compiled_artifact.get("playwright_agent"), dict):
            return dict(compiled_artifact["playwright_agent"])

        executable_spec = payload.get("executable_spec")
        if isinstance(executable_spec, dict):
            nested_artifact = executable_spec.get("compiled_artifact")
            if isinstance(nested_artifact, dict) and isinstance(nested_artifact.get("playwright_agent"), dict):
                return dict(nested_artifact["playwright_agent"])
        return {}

    def _runner_command(self, request: ExecutionAdapterRequest) -> list[list[str]]:
        """Build the bundled Node runner command without invoking a shell."""
        node_path = str(self._settings.playwright_node_path or "").strip()
        runner_path = str(self._settings.playwright_runner_path or "").strip()
        if not node_path or not runner_path:
            return []
        return [[node_path, runner_path, "--request", str(request.artifact_dir / "playwright-request.json"), "--result", str(request.artifact_dir / "playwright-result.json")]]

    def _runner_request(
        self,
        request: ExecutionAdapterRequest,
        agent_request: dict[str, Any],
    ) -> dict[str, Any]:
        """Project the asset payload into the runner's bounded JSON protocol."""
        allowed = {
            "target_url",
            "browser",
            "channel",
            "headless",
            "viewport",
            "video_size",
            "ignore_https_errors",
            "timeout_ms",
            "screenshot",
            "full_page",
            "trace",
            "video",
            "actions",
        }
        payload = {key: agent_request[key] for key in allowed if key in agent_request}
        payload.update(
            {
                "run_id": request.run_id,
                "trace_id": request.trace_id,
                "case_id": request.case_id,
                "output_dir": str(request.artifact_dir),
            }
        )
        target_url = self._target_url(request, agent_request)
        if target_url and "target_url" not in payload:
            payload["target_url"] = target_url
        return payload

    def _execute_runner(
        self,
        request: ExecutionAdapterRequest,
        agent_request: dict[str, Any],
        command: list[str],
        started_monotonic: float,
    ) -> dict[str, Any]:
        """Run the bundled Playwright process with timeout and cancellation control."""
        request_path = request.artifact_dir / "playwright-request.json"
        result_path = request.artifact_dir / "playwright-result.json"
        request_path.parent.mkdir(parents=True, exist_ok=True)
        request_path.write_text(
            json.dumps(self._runner_request(request, agent_request), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        timeout_seconds = float(agent_request.get("timeout_seconds") or self._settings.playwright_agent_timeout_seconds)
        env = self._env(request, agent_request)
        if self._settings.playwright_browsers_path:
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(self._settings.playwright_browsers_path).expanduser().resolve())
        process: subprocess.Popen[str] | None = None
        stdout = ""
        stderr = ""
        status = ExecutionStatus.PASSED
        error_message: str | None = None
        try:
            process = subprocess.Popen(
                command,
                cwd=str(request.artifact_dir),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                **process_group_options(),
            )
            deadline = time.monotonic() + timeout_seconds
            cancellation_file = Path(str(request.payload.get("cancellation_file") or ""))
            while process.poll() is None:
                if cancellation_file and cancellation_file.is_file():
                    status = ExecutionStatus.CANCELLED
                    error_message = "playwright execution cancelled"
                    self._terminate_process_tree(process)
                    break
                if time.monotonic() >= deadline:
                    status = ExecutionStatus.ERROR
                    error_message = f"playwright runner timed out after {timeout_seconds:g}s"
                    self._terminate_process_tree(process)
                    break
                time.sleep(0.05)
            stdout, stderr = process.communicate(timeout=3)
            if status == ExecutionStatus.PASSED and process.returncode != 0:
                status = ExecutionStatus.FAILED
                error_message = f"playwright runner exited with {process.returncode}"
        except Exception as exc:
            status = ExecutionStatus.ERROR
            error_message = str(exc)
            if process is not None:
                self._terminate_process_tree(process)
                stdout, stderr = process.communicate(timeout=3)
        finally:
            request_path.unlink(missing_ok=True)

        result_payload: dict[str, Any] = {}
        if result_path.is_file():
            try:
                parsed = json.loads(result_path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    result_payload = parsed
            except (OSError, json.JSONDecodeError):
                result_payload = {}
        if status == ExecutionStatus.PASSED:
            result_status = str(result_payload.get("status") or "passed")
            if result_status == "failed":
                status = ExecutionStatus.FAILED
                error_message = str(result_payload.get("error_message") or "playwright assertion failed")
            elif result_status != "passed":
                status = ExecutionStatus.ERROR
                error_message = str(result_payload.get("error_message") or f"playwright runner returned {result_status}")

        artifact_paths = result_payload.get("artifacts") if isinstance(result_payload.get("artifacts"), dict) else {}
        return {
            "status": status,
            "contract_mode": "bundled_runner",
            "command_results": [
                {
                    "index": 1,
                    "command": command,
                    "returncode": process.returncode if process is not None else None,
                    "stdout": stdout,
                    "stderr": stderr,
                    "error": error_message,
                }
            ],
            "duration_ms": self._elapsed_ms(started_monotonic),
            "error_message": error_message,
            "cwd": str(request.artifact_dir),
            "session_id": self._session_id(request, agent_request),
            "mcp_config": {},
            "screenshot_paths": self._existing_paths(artifact_paths.get("screenshot")),
            "trace_paths": self._existing_paths(artifact_paths.get("trace")),
            "video_paths": self._existing_paths(artifact_paths.get("video")),
            "network_paths": self._existing_paths(artifact_paths.get("network")),
            "result_paths": self._existing_paths(result_path),
        }

    def _existing_paths(self, value: Any) -> list[Path]:
        values = value if isinstance(value, list) else [value]
        return [Path(str(item)) for item in values if item and Path(str(item)).is_file()]

    def _terminate_process_tree(self, process: subprocess.Popen[str]) -> None:
        """Terminate the runner process group so Chromium descendants cannot leak."""
        terminate_process_tree(process)

    def _commands(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> list[list[str]]:
        """Build concrete subprocess commands for the configured Playwright Agent CLI."""
        base = self._command_parts(agent_request.get("command") or self._settings.playwright_agent_command)
        if not base:
            return []

        session_args = self._session_args(request, agent_request)
        raw_full_commands = agent_request.get("full_commands")
        if isinstance(raw_full_commands, list):
            return [command for command in (self._command_parts(item) for item in raw_full_commands) if command]

        raw_commands = agent_request.get("commands")
        if isinstance(raw_commands, list) and raw_commands:
            commands: list[list[str]] = []
            for item in raw_commands:
                args = self._command_args(item)
                if args:
                    commands.append([*base, *session_args, *args])
            return commands

        target_url = self._target_url(request, agent_request)
        if not target_url:
            return []

        commands = [[*base, *session_args, "open", target_url], [*base, *session_args, "snapshot"]]
        if self._should_capture_screenshot(request, agent_request):
            commands.append([*base, *session_args, "screenshot", "--filename=screenshots/playwright-agent.png"])
        return commands

    def _command_parts(self, value: Any) -> list[str]:
        """Parse a command value into subprocess argv parts without using a shell."""
        if isinstance(value, list):
            return [str(part) for part in value if str(part).strip()]
        if isinstance(value, tuple):
            return [str(part) for part in value if str(part).strip()]
        if isinstance(value, str) and value.strip():
            return shlex.split(value)
        return []

    def _command_args(self, value: Any) -> list[str]:
        """Parse a per-step Playwright CLI command from string/list/dict shapes."""
        if isinstance(value, dict):
            action = value.get("action") or value.get("command")
            args = value.get("args")
            parts = [str(action)] if action else []
            if isinstance(args, list):
                parts.extend(str(part) for part in args if str(part).strip())
            elif isinstance(args, str) and args.strip():
                parts.extend(shlex.split(args))
            for key in ("url", "target", "text", "filename"):
                if key in value and value[key] is not None:
                    if key == "filename":
                        parts.append(f"--filename={value[key]}")
                    elif key in {"url", "target", "text"}:
                        parts.append(str(value[key]))
            return [part for part in parts if str(part).strip()]
        return self._command_parts(value)

    def _session_args(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> list[str]:
        """Return session selector args so repeated CLI calls share browser context."""
        session_id = self._session_id(request, agent_request)
        return [f"-s={session_id}"] if session_id else []

    def _session_id(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> str:
        """Derive a stable Playwright CLI session id for the execution run."""
        return str(agent_request.get("session_id") or agent_request.get("session") or request.run_id).strip()

    def _target_url(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> str:
        """Resolve the URL target from Flow Recorder payload, env profile, or data bundle values."""
        for key in ("url", "target_url", "base_url"):
            value = agent_request.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        env_profile = request.payload.get("env_profile")
        if isinstance(env_profile, dict):
            base_url = env_profile.get("base_url")
            if isinstance(base_url, str) and base_url.strip():
                return base_url.strip()
        data_bundles = request.payload.get("data_bundles")
        if isinstance(data_bundles, list):
            for bundle in data_bundles:
                values = bundle.get("values") if isinstance(bundle, dict) else None
                if isinstance(values, dict):
                    for key in ("target_url", "url", "base_url"):
                        value = values.get(key)
                        if isinstance(value, str) and value.strip():
                            return value.strip()
        return ""

    def _should_capture_screenshot(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> bool:
        """Honor explicit screenshot/evidence settings for generated fallback commands."""
        if "screenshot" in agent_request:
            return bool(agent_request["screenshot"])
        if "screenshots" in agent_request:
            return bool(agent_request["screenshots"])
        env_profile = request.payload.get("env_profile")
        evidence = env_profile.get("evidence") if isinstance(env_profile, dict) else None
        return bool(evidence.get("screenshots")) if isinstance(evidence, dict) else False

    def _request_summary(
        self,
        request: ExecutionAdapterRequest,
        agent_request: dict[str, Any],
        commands: list[list[str]],
    ) -> dict[str, Any]:
        """Summarize Playwright Agent execution input without sensitive data."""
        contract_mode = "bundled_runner" if self._settings.playwright_runner_path else "cli"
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
            "playwright_agent_request_keys": sorted(agent_request.keys()),
            "command_count": len(commands),
            "command_preview": [self._redacted_command(command) for command in commands],
            "target_url": self._target_url(request, agent_request),
            "adapter_contract_mode": contract_mode,
        }

    def _execute_commands(
        self,
        request: ExecutionAdapterRequest,
        agent_request: dict[str, Any],
        commands: list[list[str]],
        started_monotonic: float,
    ) -> dict[str, Any]:
        """Execute Playwright CLI commands sequentially and collect outputs."""
        timeout_seconds = float(agent_request.get("timeout_seconds") or self._settings.playwright_agent_timeout_seconds)
        cwd = self._cwd(request, agent_request)
        cwd.mkdir(parents=True, exist_ok=True)
        (cwd / "screenshots").mkdir(parents=True, exist_ok=True)
        env = self._env(request, agent_request)
        command_results: list[dict[str, Any]] = []
        status = ExecutionStatus.PASSED
        error_message: str | None = None

        for index, command in enumerate(commands, start=1):
            try:
                completed = subprocess.run(
                    command,
                    cwd=str(cwd),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                status = ExecutionStatus.ERROR
                error_message = f"playwright agent command timed out after {timeout_seconds:g}s"
                command_results.append(
                    {
                        "index": index,
                        "command": command,
                        "returncode": None,
                        "stdout": self._coerce_output(exc.stdout),
                        "stderr": self._coerce_output(exc.stderr),
                        "error": error_message,
                    }
                )
                break
            except Exception as exc:
                status = ExecutionStatus.ERROR
                error_message = str(exc)
                command_results.append(
                    {
                        "index": index,
                        "command": command,
                        "returncode": None,
                        "stdout": "",
                        "stderr": "",
                        "error": error_message,
                    }
                )
                break

            record = {
                "index": index,
                "command": command,
                "returncode": int(completed.returncode),
                "stdout": completed.stdout,
                "stderr": completed.stderr,
                "error": None if completed.returncode == 0 else f"playwright agent command exited with {completed.returncode}",
            }
            command_results.append(record)
            if completed.returncode != 0:
                status = ExecutionStatus.FAILED
                error_message = str(record["error"])
                break

        screenshot_candidates = [cwd / "screenshots" / "playwright-agent.png"]
        screenshot_paths = [path for path in screenshot_candidates if path.exists() and path.is_file()]
        return {
            "status": status,
            "contract_mode": "cli",
            "command_results": command_results,
            "duration_ms": self._elapsed_ms(started_monotonic),
            "error_message": error_message,
            "cwd": str(cwd),
            "session_id": self._session_id(request, agent_request),
            "mcp_config": self._mcp_config(agent_request),
            "screenshot_paths": screenshot_paths,
            "trace_paths": [],
            "video_paths": [],
            "network_paths": [],
            "result_paths": [],
        }

    def _cwd(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> Path:
        """Resolve CLI working directory, defaulting to this run's artifact directory."""
        cwd_value = agent_request.get("cwd") or self._settings.playwright_agent_cli_cwd
        if cwd_value:
            return Path(str(cwd_value)).expanduser().resolve()
        return request.artifact_dir

    def _env(self, request: ExecutionAdapterRequest, agent_request: dict[str, Any]) -> dict[str, str]:
        """Build subprocess environment with Playwright CLI session scoping."""
        env = os.environ.copy()
        raw_env = agent_request.get("env")
        if isinstance(raw_env, dict):
            env.update({str(key): str(value) for key, value in raw_env.items()})
        session_id = self._session_id(request, agent_request)
        if session_id:
            env["PLAYWRIGHT_CLI_SESSION"] = session_id
        if self._settings.playwright_browsers_path:
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(self._settings.playwright_browsers_path).expanduser().resolve())
        env["AI_TEST_PLATFORM_RUN_ID"] = request.run_id
        env["AI_TEST_PLATFORM_TRACE_ID"] = request.trace_id
        return env

    def _mcp_config(self, agent_request: dict[str, Any]) -> dict[str, Any]:
        """Build a copyable Playwright MCP client configuration for this run."""
        if agent_request.get("mcp_config") is False or not self._settings.playwright_mcp_config_enabled:
            return {}
        override = agent_request.get("mcp_config")
        if isinstance(override, dict):
            return override
        server: dict[str, Any] = {
            "command": self._settings.playwright_mcp_command,
            "args": shlex.split(self._settings.playwright_mcp_args),
        }
        if self._settings.playwright_mcp_port:
            server = {"url": f"http://127.0.0.1:{self._settings.playwright_mcp_port}/mcp"}
        return {"mcpServers": {"playwright": server}}

    def _coerce_output(self, value: Any) -> str:
        """Coerce subprocess output into safe text."""
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)

    def _elapsed_ms(self, started_monotonic: float) -> int:
        """Convert elapsed monotonic time into milliseconds."""
        return max(0, int((time.perf_counter() - started_monotonic) * 1000))

    def _redacted_command(self, command: list[str]) -> list[str]:
        """Redact obvious secret-bearing CLI args before metrics/artifacts."""
        redacted: list[str] = []
        previous_secret_flag = False
        for part in command:
            lower = part.lower()
            if previous_secret_flag:
                redacted.append("[redacted]")
                previous_secret_flag = False
                continue
            if any(token in lower for token in ("token", "secret", "password", "api-key", "apikey")):
                if "=" in part:
                    redacted.append(part.split("=", 1)[0] + "=[redacted]")
                else:
                    redacted.append(part)
                    previous_secret_flag = part.startswith("-")
                continue
            redacted.append(part)
        return redacted
    def _base_metadata(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
        *,
        evidence_role: str,
    ) -> dict[str, Any]:
        """Common artifact metadata for Playwright Agent CLI evidence."""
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
            "adapter_contract_mode": outcome["contract_mode"],
            "evidence_role": evidence_role,
            "request_summary": request_summary,
        }

    def _write_artifacts(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> list[ExecutionAdapterArtifact]:
        """Write normalized Playwright Agent evidence artifacts."""
        artifacts = [
            self._write_junit(request, outcome, request_summary),
            self._write_log(request, outcome, request_summary, "stdout.log", "stdout", "playwright_stdout"),
            self._write_log(request, outcome, request_summary, "stderr.log", "stderr", "playwright_stderr"),
            self._write_trace(request, outcome, request_summary),
        ]
        if outcome["mcp_config"]:
            artifacts.append(self._write_mcp_config(request, outcome, request_summary))
        for path in outcome["screenshot_paths"]:
            artifacts.append(
                _file_artifact(
                    path,
                    artifact_type="screenshot",
                    metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_screenshot"),
                )
            )
        for path in outcome["trace_paths"]:
            artifacts.append(
                _file_artifact(
                    path,
                    artifact_type="trace",
                    metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_trace"),
                )
            )
        for path in outcome["video_paths"]:
            artifacts.append(
                _file_artifact(
                    path,
                    artifact_type="video",
                    metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_video"),
                )
            )
        for path in outcome["network_paths"]:
            artifacts.append(
                _file_artifact(
                    path,
                    artifact_type="network_log",
                    metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_network"),
                )
            )
        for path in outcome["result_paths"]:
            artifacts.append(
                _file_artifact(
                    path,
                    artifact_type="trace",
                    metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_result"),
                )
            )
        artifacts.append(build_evidence_manifest_artifact(request, artifacts))
        return artifacts

    def _write_junit(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """Write a JUnit facade around the Playwright Agent CLI result."""
        status = outcome["status"]
        failures = 1 if status == ExecutionStatus.FAILED else 0
        errors = 1 if status == ExecutionStatus.ERROR else 0
        skipped = 1 if status == ExecutionStatus.CANCELLED else 0
        message = escape(str(outcome["error_message"] or ""), {'"': "&quot;"})
        failure_body = f"  <failure message=\"{message}\"/>\n" if failures else ""
        error_body = f"  <error message=\"{message}\"/>\n" if errors else ""
        skipped_body = f"  <skipped message=\"{message or 'cancelled'}\"/>\n" if skipped else ""
        return _write_text_artifact(
            request.artifact_dir / "junit.xml",
            (
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                f"<testsuite name=\"{request.run_id}\" tests=\"1\" failures=\"{failures}\" errors=\"{errors}\" skipped=\"{skipped}\">\n"
                f"  <testcase classname=\"playwright_agent\" name=\"{request.case_id}\">\n"
                f"{failure_body}{error_body}{skipped_body}"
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
        output_key: str,
        evidence_role: str,
    ) -> ExecutionAdapterArtifact:
        """Write aggregated stdout/stderr for all Playwright Agent CLI commands."""
        lines: list[str] = []
        for record in outcome["command_results"]:
            command = " ".join(self._redacted_command(record["command"]))
            lines.append(f"$ {command}")
            output_text = str(record.get(output_key) or "")
            if output_text:
                lines.append(output_text.rstrip())
            if record.get("error"):
                lines.append(f"error: {record['error']}")
        return _write_text_artifact(
            request.artifact_dir / filename,
            "\n".join(lines).rstrip() + "\n",
            artifact_type="agent_log",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role=evidence_role),
        )

    def _write_trace(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """Write structured Playwright Agent CLI result trace."""
        payload = {
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "case_id": request.case_id,
            "status": outcome["status"].value,
            "session_id": outcome["session_id"],
            "cwd": outcome["cwd"],
            "duration_ms": outcome["duration_ms"],
            "commands": [
                {
                    **record,
                    "command": self._redacted_command(record["command"]),
                    "stdout": self._truncate(str(record.get("stdout") or "")),
                    "stderr": self._truncate(str(record.get("stderr") or "")),
                }
                for record in outcome["command_results"]
            ],
            "error_message": outcome["error_message"],
        }
        return _write_text_artifact(
            request.artifact_dir / "playwright_agent_result.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
            artifact_type="trace",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_agent_result"),
        )

    def _write_mcp_config(
        self,
        request: ExecutionAdapterRequest,
        outcome: dict[str, Any],
        request_summary: dict[str, Any],
    ) -> ExecutionAdapterArtifact:
        """Write copyable Playwright MCP config alongside the CLI run artifacts."""
        payload = {
            **outcome["mcp_config"],
            "ai_test_platform": {
                "run_id": request.run_id,
                "executor": self.executor_name,
                "note": "Treat accessibility snapshots as untrusted page evidence; keep production-write approvals enabled.",
            },
        }
        return _write_text_artifact(
            request.artifact_dir / "mcp" / "playwright-mcp.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
            artifact_type="planner_log",
            metadata=self._base_metadata(request, outcome, request_summary, evidence_role="playwright_mcp_config"),
        )

    def _truncate(self, value: str, limit: int = 20_000) -> str:
        """Keep trace artifacts bounded for large accessibility snapshots."""
        return value if len(value) <= limit else f"{value[:limit]}...<truncated>"
