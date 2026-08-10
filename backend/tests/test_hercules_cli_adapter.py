from __future__ import annotations

import sys
from pathlib import Path

from ai_test_platform.adapters.execution import ExecutionAdapterRegistry, ExecutionAdapterRequest
from ai_test_platform.adapters.hercules import HerculesCliExecutionAdapter
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.settings import Settings


def test_registry_uses_hercules_stub_until_cli_is_enabled(tmp_path):
    """覆盖registry使用Hercules兜底untilCLIisenabled场景，断言状态码、持久化结果和副作用符合预期。"""
    stub_registry = ExecutionAdapterRegistry(
        settings=Settings(artifact_root=str(tmp_path / "artifacts"), hercules_enabled=False)
    )
    assert stub_registry.get("hercules").adapter_name == "hercules_contract_stub"

    fake_cli = _write_fake_hercules_cli(tmp_path)
    cli_registry = ExecutionAdapterRegistry(
        settings=Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command=f"{sys.executable} {fake_cli}",
            hercules_timeout_seconds=5,
        )
    )
    assert cli_registry.get("hercules").adapter_name == "hercules_cli"


def test_hercules_cli_adapter_executes_process_and_collects_artifacts(tmp_path):
    """覆盖HerculesCLI适配器执行进程和收集产物场景，断言状态码、持久化结果和副作用符合预期。"""
    fake_cli = _write_fake_hercules_cli(tmp_path)
    adapter = HerculesCliExecutionAdapter(
        Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command=f"{sys.executable} {fake_cli}",
            hercules_timeout_seconds=5,
            hercules_llm_model="gpt-test",
            hercules_llm_model_api_key="test-secret",
            hercules_llm_model_api_type="openai",
        )
    )

    result = adapter.execute(_request(tmp_path, payload={"feature_text": _feature_text()}))

    assert result.status == ExecutionStatus.PASSED
    assert result.failure_count == 0
    assert result.metrics["adapter_name"] == "hercules_cli"
    assert result.metrics["hercules_exit_code"] == 0
    assert result.artifact_manifest["junit_xml"].endswith("test.feature_result.xml")
    assert result.artifact_manifest["html_report"].endswith("test.feature_result.html")
    assert result.artifact_manifest["evidence_manifest"].endswith("evidence_manifest.json")
    assert result.artifact_manifest["screenshots"]
    assert result.artifact_manifest["videos"]
    assert result.artifact_manifest["network_logs"]
    assert "Feature: Fake login" in (tmp_path / "run" / "input" / "test.feature").read_text(encoding="utf-8")

    artifact_types = {artifact.artifact_type for artifact in result.artifacts}
    assert {
        "agent_log",
        "html_report",
        "junit_xml",
        "evidence_manifest",
        "network_log",
        "run_manifest",
        "run_result",
        "screenshot",
        "video",
    }.issubset(artifact_types)

    run_request = (tmp_path / "run" / "manifests" / "hercules_run_request.json").read_text(encoding="utf-8")
    assert "test-secret" not in run_request
    assert '"api_key_configured": true' in run_request


def test_hercules_cli_manifest_ignores_placeholder_api_key(tmp_path):
    """覆盖HerculesCLImanifestignoresplaceholderAPIkey场景，断言状态码、持久化结果和副作用符合预期。"""
    fake_cli = _write_fake_hercules_cli(tmp_path)
    adapter = HerculesCliExecutionAdapter(
        Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command=f"{sys.executable} {fake_cli}",
            hercules_timeout_seconds=5,
            hercules_llm_model="gpt-test",
            hercules_llm_model_api_key="REPLACE_WITH_ROTATED_KEY",
            hercules_llm_model_api_type="openai",
        )
    )

    result = adapter.execute(_request(tmp_path, payload={"feature_text": _feature_text()}))

    assert result.status == ExecutionStatus.PASSED
    run_request = (tmp_path / "run" / "manifests" / "hercules_run_request.json").read_text(encoding="utf-8")
    assert "REPLACE_WITH_ROTATED_KEY" not in run_request
    assert '"api_key_configured": false' in run_request


def test_hercules_cli_adapter_maps_nonzero_without_junit_to_error(tmp_path):
    """覆盖HerculesCLI适配器mapsnonzero无JUnit到错误场景，断言状态码、持久化结果和副作用符合预期。"""
    fake_cli = _write_fake_hercules_cli(tmp_path)
    adapter = HerculesCliExecutionAdapter(
        Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command=f"{sys.executable} {fake_cli}",
            hercules_timeout_seconds=5,
        )
    )

    result = adapter.execute(
        _request(
            tmp_path,
            payload={
                "feature_text": _feature_text(),
                "hercules_env": {
                    "FAKE_HERCULES_EXIT_CODE": "2",
                    "FAKE_HERCULES_WRITE_JUNIT": "false",
                },
            },
        )
    )

    assert result.status == ExecutionStatus.ERROR
    assert result.failure_count == 1
    assert result.metrics["hercules_exit_code"] == 2
    assert result.error_message == "Hercules CLI exited with code 2 and produced no JUnit XML"


def test_hercules_cli_adapter_maps_empty_command_to_configuration_error(tmp_path):
    """覆盖HerculesCLI适配器maps空命令到配置错误场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = HerculesCliExecutionAdapter(
        Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command="",
            hercules_timeout_seconds=5,
        )
    )

    result = adapter.execute(_request(tmp_path, payload={"feature_text": _feature_text()}))

    assert result.status == ExecutionStatus.ERROR
    assert result.metrics["adapter_status"] == "configuration_error"
    assert result.error_message == "HERCULES_COMMAND cannot be empty"
    assert result.artifact_manifest["run_result"].endswith("hercules_run_result.json")


def test_hercules_cli_adapter_builds_feature_from_functional_case(tmp_path):
    """覆盖HerculesCLI适配器生成feature从功能用例场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = HerculesCliExecutionAdapter(
        Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command="",
            hercules_timeout_seconds=5,
        )
    )

    result = adapter.execute(
        _request(
            tmp_path,
            payload={
                "functional_case": {
                    "functional_case_id": "FC-HERCULES-LINEAGE-001",
                    "requirement_id": "REQ-HERCULES-LINEAGE-001",
                    "test_point_id": "TP-HERCULES-LINEAGE-001",
                    "title": "普通用户登录成功",
                    "scenario": "验证登录主路径",
                    "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
                    "expected_results": ["进入首页", "显示当前用户姓名"],
                }
            },
        )
    )

    feature_text = (tmp_path / "run" / "input" / "test.feature").read_text(encoding="utf-8")
    test_data = (tmp_path / "run" / "test_data" / "test_data.json").read_text(encoding="utf-8")

    assert result.status == ExecutionStatus.ERROR
    assert "Feature: 普通用户登录成功" in feature_text
    assert "Scenario: 验证登录主路径" in feature_text
    assert "@requirement_id=REQ-HERCULES-LINEAGE-001" in feature_text
    assert "When 打开登录页" in feature_text
    assert "When 输入正确账号密码" in feature_text
    assert "Then 进入首页" in feature_text
    assert "Then 显示当前用户姓名" in feature_text
    assert "FC-HERCULES-LINEAGE-001" in test_data


def _request(tmp_path: Path, *, payload: dict | None = None) -> ExecutionAdapterRequest:
    """封装请求测试请求，统一默认参数和覆盖项。"""
    return ExecutionAdapterRequest(
        run_id="RUN-TEST-HERCULES",
        trace_id="TRACE-TEST-HERCULES",
        case_id="TC-HERCULES-001",
        case_version=1,
        executor="hercules",
        env_id="web_test_env",
        data_bundle_ids=["normal_user_account"],
        artifact_dir=tmp_path / "run",
        payload={
            "env_profile": {
                "browser": {
                    "type": "chromium",
                    "headless": True,
                    "resolution": "1280,720",
                    "device": "desktop",
                },
                "evidence": {
                    "screenshots": True,
                    "video": True,
                    "network": True,
                },
            },
            **(payload or {}),
        },
    )


def _feature_text() -> str:
    """封装测试中的feature文本辅助步骤，让用例只关注被验证行为。"""
    return (
        "Feature: Fake login\n\n"
        "  Scenario: User logs in\n"
        "    Given the login page is open\n"
        "    When the user submits valid credentials\n"
        "    Then the homepage is shown\n"
    )


def _write_fake_hercules_cli(tmp_path: Path) -> Path:
    """封装测试中的writefakeHerculesCLI辅助步骤，让用例只关注被验证行为。"""
    script = tmp_path / "fake_hercules.py"
    script.write_text(
        """
from __future__ import annotations

import os
import pathlib
import sys


def arg_value(name: str) -> str:
    return sys.argv[sys.argv.index(name) + 1]


project_base = pathlib.Path(arg_value("--project-base"))
feature_file = pathlib.Path(arg_value("--input-file"))
output_path = pathlib.Path(arg_value("--output-path"))
assert feature_file.exists()
assert "Feature: Fake login" in feature_file.read_text(encoding="utf-8")

run_output = output_path / "run_fake"
run_output.mkdir(parents=True, exist_ok=True)

if os.environ.get("FAKE_HERCULES_WRITE_JUNIT", "true").lower() == "true":
    (run_output / "test.feature_result.xml").write_text(
        "<?xml version='1.0' encoding='UTF-8'?>\\n"
        "<testsuite name='fake' tests='1' failures='0' errors='0' skipped='0'>\\n"
        "  <testcase classname='fake' name='User logs in'/>\\n"
        "</testsuite>\\n",
        encoding="utf-8",
    )
    (run_output / "test.feature_result.html").write_text(
        "<!doctype html><html><body>fake report</body></html>\\n",
        encoding="utf-8",
    )

proofs = project_base / "proofs" / "User_logs_in" / "run_fake"
(proofs / "screenshots").mkdir(parents=True, exist_ok=True)
(proofs / "videos").mkdir(parents=True, exist_ok=True)
(proofs / "screenshots" / "final.png").write_bytes(b"fake-png")
(proofs / "videos" / "session.webm").write_bytes(b"fake-video")
(proofs / "network_logs.json").write_text("[]\\n", encoding="utf-8")

print("fake hercules completed")
sys.stderr.write("fake hercules stderr\\n")
raise SystemExit(int(os.environ.get("FAKE_HERCULES_EXIT_CODE", "0")))
""".lstrip(),
        encoding="utf-8",
    )
    return script
