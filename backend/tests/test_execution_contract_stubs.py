from __future__ import annotations

from pathlib import Path

import json

from ai_test_platform.adapters.execution import AppiumSimulatedExecutionAdapter, ContractStubExecutionAdapter, ExecutionAdapterRequest
from ai_test_platform.domain.enums import ExecutionStatus


def test_api_direct_contract_stub_records_request_summary_and_network_log(tmp_path):
    """覆盖API直连契约兜底记录请求摘要和网络日志场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = ContractStubExecutionAdapter("api_direct")
    result = adapter.execute(
        _request(
            tmp_path,
            executor="api_direct",
            payload={
                "simulate_status": "failed",
                "api_request": {
                    "method": "GET",
                    "path": "/api/v1/login",
                    "expected_status_code": 200,
                    "response_status_code": 404,
                    "response_time_ms": 37,
                    "response_body": {"error": "not found"},
                },
            },
        )
    )

    assert result.status == ExecutionStatus.FAILED
    assert result.failure_count == 1
    assert result.metrics["adapter_contract_mode"] == "stub"
    assert result.metrics["adapter_request_summary"]["case_id"] == "TC-CONTRACT-001"
    assert result.artifact_manifest["request_summary"]["payload_keys"] == ["api_request", "simulate_status"]
    assert result.artifact_manifest["evidence_manifest"].endswith("evidence_manifest.json")
    assert result.artifact_manifest["network_logs"]

    network_log = Path(result.artifact_manifest["network_logs"][0]).read_text(encoding="utf-8")
    assert "API direct contract trace" in network_log
    assert "method: GET" in network_log
    assert "path: /api/v1/login" in network_log
    assert "observed_status_code: 404" in network_log
    assert "response_body: {\"error\": \"not found\"}" in network_log

    artifact = next(item for item in result.artifacts if item.artifact_type == "network_log")
    assert artifact.metadata["evidence_role"] == "network_trace"
    assert artifact.metadata["request_summary"]["case_id"] == "TC-CONTRACT-001"


def test_unit_runner_contract_stub_records_coverage_and_stdout(tmp_path):
    """覆盖单元测试执行器契约兜底记录覆盖率和标准输出场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = ContractStubExecutionAdapter("unit_runner")
    result = adapter.execute(
        _request(
            tmp_path,
            executor="unit_runner",
            payload={
                "unit_request": {
                    "module": "tests/test_login_service.py",
                    "target": "login_service",
                    "test_count": 12,
                    "coverage_percent": 93.0,
                    "branch_coverage_percent": 88.0,
                    "covered_lines": 186,
                    "total_lines": 200,
                }
            },
        )
    )

    assert result.status == ExecutionStatus.PASSED
    assert result.failure_count == 0
    assert result.artifact_manifest["request_summary"]["payload_keys"] == ["unit_request"]
    assert result.artifact_manifest["evidence_manifest"].endswith("evidence_manifest.json")
    assert result.artifact_manifest["html_reports"]
    assert result.artifact_manifest["agent_logs"]

    coverage_report = Path(result.artifact_manifest["html_reports"][0]).read_text(encoding="utf-8")
    stdout_log = Path(result.artifact_manifest["agent_logs"][0]).read_text(encoding="utf-8")
    assert "Unit coverage report" in coverage_report
    assert "Module: tests/test_login_service.py" in coverage_report
    assert "Lines: 186/200 (93.0%)" in coverage_report
    assert "pytest -q tests/test_login_service.py" in stdout_log
    assert "collected 12 items" in stdout_log
    assert "coverage: 93.0% lines, 88.0% branches" in stdout_log

    coverage_artifact = next(item for item in result.artifacts if item.artifact_type == "html_report")
    stdout_artifact = next(item for item in result.artifacts if item.artifact_type == "agent_log")
    assert coverage_artifact.metadata["evidence_role"] == "coverage_report"
    assert stdout_artifact.metadata["evidence_role"] == "stdout_log"


def test_manual_contract_stub_records_review_notes(tmp_path):
    """覆盖手工契约兜底记录复核备注场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = ContractStubExecutionAdapter("manual")
    result = adapter.execute(
        _request(
            tmp_path,
            executor="manual",
            payload={
                "manual_review": {
                    "reviewer": "user:qa_lead",
                    "decision": "approved",
                    "notes": "Checked the UI state manually and confirmed the expected flow.",
                }
            },
        )
    )

    assert result.status == ExecutionStatus.PASSED
    assert result.failure_count == 0
    assert result.artifact_manifest["request_summary"]["payload_keys"] == ["manual_review"]
    assert result.artifact_manifest["evidence_manifest"].endswith("evidence_manifest.json")
    assert result.artifact_manifest["agent_logs"]

    manual_log = Path(result.artifact_manifest["agent_logs"][0]).read_text(encoding="utf-8")
    assert "Manual contract execution log" in manual_log
    assert "reviewer: user:qa_lead" in manual_log
    assert "decision: approved" in manual_log
    assert "Checked the UI state manually" in manual_log

    artifact = next(item for item in result.artifacts if item.artifact_type == "agent_log")
    assert artifact.metadata["evidence_role"] == "manual_review"
    assert artifact.metadata["request_summary"]["case_id"] == "TC-CONTRACT-001"


def test_appium_simulated_adapter_records_appium_shaped_evidence(tmp_path):
    """覆盖Appium模拟适配器记录Appiumshaped证据场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = AppiumSimulatedExecutionAdapter()
    result = adapter.execute(
        _request(
            tmp_path,
            executor="appium",
            payload={
                "appium_request": {
                    "platform_name": "Android",
                    "device_profile": "Pixel_7_API_35",
                    "appium_server_url": "http://127.0.0.1:4723",
                    "app_ref": "file:///tmp/app-debug.apk",
                    "feature_file": "login_flow.yaml",
                    "timeout_seconds": 45,
                    "capabilities": {
                        "appium:platformVersion": "15",
                    },
                    "scenario_steps": ["tap username", "tap password", "submit login"],
                }
            },
        )
    )

    assert result.status == ExecutionStatus.PASSED
    assert result.failure_count == 0
    assert result.metrics["adapter_name"] == "appium_simulated"
    assert result.metrics["adapter_contract_mode"] == "simulated"
    assert result.metrics["appium_simulated"] is True
    assert result.metrics["appium_device_profile"] == "Pixel_7_API_35"
    assert result.metrics["appium_capabilities"]["appium:automationName"] == "UiAutomator2"
    assert result.artifact_manifest["adapter_contract_mode"] == "simulated"
    assert result.artifact_manifest["appium_request"].endswith("appium_run_request.json")
    assert result.artifact_manifest["appium_result"].endswith("appium_run_result.json")
    assert result.artifact_manifest["screenshots"]
    assert result.artifact_manifest["videos"]
    assert result.artifact_manifest["agent_logs"]

    request_payload = json.loads(Path(result.artifact_manifest["appium_request"]).read_text(encoding="utf-8"))
    result_payload = json.loads(Path(result.artifact_manifest["appium_result"]).read_text(encoding="utf-8"))
    device_log = Path(result.artifact_manifest["agent_logs"][0]).read_text(encoding="utf-8")

    assert request_payload["simulation_mode"] is True
    assert request_payload["device_profile"] == "Pixel_7_API_35"
    assert request_payload["capabilities"]["appium:platformVersion"] == "15"
    assert request_payload["scenario_steps"] == ["tap username", "tap password", "submit login"]
    assert result_payload["simulation_mode"] is True
    assert result_payload["artifacts"]["device_logs"].endswith("device.log")
    assert "Appium simulated device log" in device_log
    assert "device_profile: Pixel_7_API_35" in device_log


def test_appium_simulated_adapter_builds_steps_from_functional_case(tmp_path):
    """覆盖Appium模拟适配器生成步骤从功能用例场景，断言状态码、持久化结果和副作用符合预期。"""
    adapter = AppiumSimulatedExecutionAdapter()
    result = adapter.execute(
        _request(
            tmp_path,
            executor="appium",
            payload={
                "functional_case": {
                    "functional_case_id": "FC-APP-LINEAGE-001",
                    "business_steps": ["打开 App", "输入账号密码", "点击登录"],
                    "expected_results": ["进入首页"],
                }
            },
        )
    )

    request_payload = json.loads(Path(result.artifact_manifest["appium_request"]).read_text(encoding="utf-8"))

    assert result.status == ExecutionStatus.PASSED
    assert request_payload["scenario_steps"] == [
        "执行步骤：打开 App",
        "执行步骤：输入账号密码",
        "执行步骤：点击登录",
        "验证预期：进入首页",
    ]
    assert result.metrics["adapter_request_summary"]["scenario_step_count"] == 4


def _request(tmp_path: Path, *, executor: str, payload: dict | None = None) -> ExecutionAdapterRequest:
    """封装请求测试请求，统一默认参数和覆盖项。"""
    return ExecutionAdapterRequest(
        run_id="RUN-CONTRACT-001",
        trace_id="TRACE-CONTRACT-001",
        case_id="TC-CONTRACT-001",
        case_version=1,
        executor=executor,
        env_id="web_test_env",
        data_bundle_ids=["normal_user_account", "api_seed_bundle"],
        artifact_dir=tmp_path / executor,
        payload=payload or {},
    )
