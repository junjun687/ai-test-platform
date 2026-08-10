from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from ai_test_platform.adapters.execution import (
    ExecutionAdapterRegistry,
    ExecutionAdapterRequest,
    PlaywrightAgentCliExecutionAdapter,
)
from ai_test_platform.adapters.process_control import terminate_process_tree
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.settings import Settings


def test_registry_uses_playwright_agent_stub_until_cli_is_enabled(tmp_path):
    """Playwright Agent stays in contract-stub mode until the CLI adapter is explicitly enabled."""
    stub_registry = ExecutionAdapterRegistry(
        settings=Settings(artifact_root=str(tmp_path / "artifacts"), playwright_agent_enabled=False)
    )
    assert stub_registry.get("playwright_agent").adapter_name == "playwright_agent_contract_stub"

    fake_cli = _write_fake_playwright_cli(tmp_path)
    cli_registry = ExecutionAdapterRegistry(
        settings=Settings(
            artifact_root=str(tmp_path / "artifacts"),
            playwright_agent_enabled=True,
            playwright_agent_command=f"{sys.executable} {fake_cli}",
            playwright_agent_timeout_seconds=5,
        )
    )
    assert cli_registry.get("playwright_agent").adapter_name == "playwright_agent_cli"


def test_playwright_agent_cli_adapter_executes_process_and_collects_artifacts(tmp_path):
    """The CLI adapter records stdout/stderr, JUnit, screenshot, result trace, and MCP config."""
    fake_cli = _write_fake_playwright_cli(tmp_path)
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        playwright_agent_enabled=True,
        playwright_agent_command=f"{sys.executable} {fake_cli}",
        playwright_agent_timeout_seconds=5,
    )
    adapter = PlaywrightAgentCliExecutionAdapter(settings)
    artifact_dir = tmp_path / "run"

    result = adapter.execute(
        ExecutionAdapterRequest(
            run_id="RUN-PW-AGENT-001",
            trace_id="TRACE-PW-AGENT-001",
            case_id="FC-PW-LOGIN-001",
            case_version=1,
            executor="playwright_agent",
            env_id="web_test_env",
            data_bundle_ids=[],
            artifact_dir=artifact_dir,
            payload={
                "env_profile": {
                    "base_url": "https://example.test/login",
                    "evidence": {"screenshots": True},
                },
                "playwright_agent": {
                    "session_id": "pytest-playwright-agent",
                    "url": "https://example.test/login",
                    "commands": [
                        ["open", "https://example.test/login"],
                        ["snapshot"],
                        ["screenshot", "--filename=screenshots/playwright-agent.png"],
                    ],
                },
            },
        )
    )

    assert result.status == ExecutionStatus.PASSED
    assert result.metrics["adapter_name"] == "playwright_agent_cli"
    assert result.metrics["playwright_command_count"] == 3
    assert result.artifact_manifest["playwright_mcp_config"].endswith("mcp/playwright-mcp.json")
    assert result.artifact_manifest["screenshots"][0].endswith("screenshots/playwright-agent.png")

    artifact_types = {artifact.artifact_type for artifact in result.artifacts}
    assert {"agent_log", "evidence_manifest", "junit_xml", "planner_log", "screenshot", "trace"}.issubset(
        artifact_types
    )

    stdout_log = (artifact_dir / "stdout.log").read_text(encoding="utf-8")
    assert "fake playwright cli" in stdout_log
    assert "snapshot: accessibility tree" in stdout_log

    mcp_config = json.loads((artifact_dir / "mcp" / "playwright-mcp.json").read_text(encoding="utf-8"))
    assert mcp_config["mcpServers"]["playwright"]["command"] == "npx"
    assert "@playwright/mcp@latest" in mcp_config["mcpServers"]["playwright"]["args"]


def test_bundled_playwright_runner_collects_browser_evidence(tmp_path: Path) -> None:
    node_path, runner_path, browsers_path = _bundled_runner_dependencies()
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        playwright_agent_enabled=True,
        playwright_node_path=str(node_path),
        playwright_runner_path=str(runner_path),
        playwright_browsers_path=str(browsers_path),
        playwright_agent_timeout_seconds=30,
        playwright_mcp_config_enabled=False,
    )
    adapter = PlaywrightAgentCliExecutionAdapter(settings)
    artifact_dir = tmp_path / "run"
    html = "<h1>Ready</h1><button onclick=\"document.querySelector('#result').textContent='Complete'\">Run</button><div id=result></div>"

    result = adapter.execute(
        ExecutionAdapterRequest(
            run_id="RUN-PW-BUNDLED-001",
            trace_id="TRACE-PW-BUNDLED-001",
            case_id="FC-PW-BUNDLED-001",
            case_version=1,
            executor="playwright_agent",
            env_id="web_test_env",
            data_bundle_ids=[],
            artifact_dir=artifact_dir,
            payload={
                "playwright_agent": {
                    "target_url": f"data:text/html,{quote(html)}",
                    "headless": True,
                    "actions": [
                        {"action": "goto"},
                        {"action": "click", "role": "button", "name": "Run"},
                        {"action": "expect_text", "css": "#result", "value": "Complete"},
                    ],
                }
            },
        )
    )

    assert result.status == ExecutionStatus.PASSED, result.error_message
    assert result.metrics["adapter_contract_mode"] == "bundled_runner"
    artifact_types = {artifact.artifact_type for artifact in result.artifacts}
    assert {"evidence_manifest", "junit_xml", "network_log", "screenshot", "trace", "video"}.issubset(
        artifact_types
    )
    assert (artifact_dir / "screenshots" / "final-page.png").stat().st_size > 100
    assert (artifact_dir / "traces" / "playwright-trace.zip").read_bytes().startswith(b"PK")
    assert any(path.stat().st_size > 100 for path in (artifact_dir / "videos").glob("*.webm"))


def test_bundled_playwright_runner_honors_cancellation_file(tmp_path: Path) -> None:
    node_path, runner_path, browsers_path = _bundled_runner_dependencies()
    cancellation_file = tmp_path / "cancel.json"
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        playwright_agent_enabled=True,
        playwright_node_path=str(node_path),
        playwright_runner_path=str(runner_path),
        playwright_browsers_path=str(browsers_path),
        playwright_agent_timeout_seconds=30,
        playwright_mcp_config_enabled=False,
    )
    adapter = PlaywrightAgentCliExecutionAdapter(settings)

    def cancel() -> None:
        time.sleep(0.7)
        cancellation_file.write_text('{"reason":"pytest"}\n', encoding="utf-8")

    thread = threading.Thread(target=cancel)
    thread.start()
    result = adapter.execute(
        ExecutionAdapterRequest(
            run_id="RUN-PW-CANCEL-001",
            trace_id="TRACE-PW-CANCEL-001",
            case_id="FC-PW-CANCEL-001",
            case_version=1,
            executor="playwright_agent",
            env_id="web_test_env",
            data_bundle_ids=[],
            artifact_dir=tmp_path / "cancelled-run",
            payload={
                "cancellation_file": str(cancellation_file),
                "playwright_agent": {
                    "target_url": "data:text/html,<h1>Waiting</h1>",
                    "actions": [
                        {"action": "goto"},
                        {"action": "wait_for", "css": "#never", "timeout_ms": 15000},
                    ],
                },
            },
        )
    )
    thread.join(timeout=2)

    assert result.status == ExecutionStatus.CANCELLED
    assert result.metrics["adapter_contract_mode"] == "bundled_runner"


def test_windows_playwright_termination_uses_taskkill_tree(monkeypatch) -> None:
    calls: list[list[str]] = []

    class FakeProcess:
        pid = 4321

        def poll(self):
            return None

        def wait(self, timeout):
            assert timeout == 2
            return 0

        def kill(self):
            raise AssertionError("taskkill success should not fall back to direct kill")

    def fake_run(command, **kwargs):
        calls.append(command)
        assert kwargs == {"capture_output": True, "text": True, "check": False}
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("ai_test_platform.adapters.process_control.os.name", "nt")
    terminate_process_tree(FakeProcess())

    assert calls == [["taskkill", "/PID", "4321", "/T", "/F"]]


def _bundled_runner_dependencies() -> tuple[Path, Path, Path]:
    platform_root = Path(__file__).resolve().parents[2]
    flow_root = platform_root.parent / "curl-agent-skill"
    node_path = Path(shutil.which("node") or "")
    runner_path = flow_root / "src" / "playwright-workbench-runner.js"
    browsers_path = Path.home() / "Library" / "Caches" / "ms-playwright"
    if not node_path.is_file() or not runner_path.is_file() or not browsers_path.is_dir():
        pytest.skip("local Node/Playwright runtime is unavailable")
    return node_path, runner_path, browsers_path


def _write_fake_playwright_cli(tmp_path: Path) -> Path:
    script = tmp_path / "fake_playwright_cli.py"
    script.write_text(
        (
            "from __future__ import annotations\n"
            "import sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "print('fake playwright cli', ' '.join(args))\n"
            "if 'snapshot' in args:\n"
            "    print('snapshot: accessibility tree')\n"
            "if 'screenshot' in args:\n"
            "    filename = next((arg.split('=', 1)[1] for arg in args if arg.startswith('--filename=')), 'screenshots/playwright-agent.png')\n"
            "    path = Path(filename)\n"
            "    path.parent.mkdir(parents=True, exist_ok=True)\n"
            "    path.write_bytes(b'fake-png')\n"
            "raise SystemExit(0)\n"
        ),
        encoding="utf-8",
    )
    return script
