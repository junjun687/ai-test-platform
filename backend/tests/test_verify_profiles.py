from __future__ import annotations

from ai_test_platform.application.services import (
    _execution_run_harness_verify_result,
    _render_execution_run_harness_verify_checklist_markdown,
)
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun


def test_verify_profile_enforces_executor_specific_artifacts_for_hercules():
    """覆盖验证配置档强制要求执行器特定产物用于Hercules场景，断言状态码、持久化结果和副作用符合预期。"""
    run = _make_run(
        run_id="RUN-VERIFY-001",
        trace_id="TRACE-VERIFY-001",
        case_id="TC-VERIFY-001",
        executor="hercules",
        status=ExecutionStatus.PASSED.value,
        artifacts_json={
            "junit_xml": "artifact:/execution-runs/RUN-VERIFY-001/junit.xml",
            "html_report": "artifact:/execution-runs/RUN-VERIFY-001/report.html",
            "agent_logs": ["artifact:/execution-runs/RUN-VERIFY-001/stdout.log"],
            "evidence_manifest": "artifact:/execution-runs/RUN-VERIFY-001/evidence_manifest.json",
        },
    )

    verify = _execution_run_harness_verify_result(
        run,
        task_status="completed",
        approval_required=False,
        last_event={"event_type": "verification_passed", "timestamp": "2026-06-23T12:00:00+08:00"},
    )

    profile = verify["profile"]
    assert profile["name"] == "hercules"
    assert profile["selected_executor"] == "hercules"
    assert profile["is_fallback"] is False

    result = verify["result"]
    assert result["status"] == "passed"
    assert result["profile"]["name"] == "hercules"
    assert result["profile"]["selected_executor"] == "hercules"

    artifact_checks = {item["artifact_type"]: item for item in result["checks"] if item.get("artifact_type")}
    assert artifact_checks["junit_xml"]["status"] == "passed"
    assert artifact_checks["html_report"]["status"] == "passed"
    assert artifact_checks["agent_log"]["status"] == "passed"
    assert artifact_checks["evidence_manifest"]["status"] == "passed"

    markdown = _render_execution_run_harness_verify_checklist_markdown(verify)
    assert "## Profile" in markdown
    assert "name: hercules" in markdown
    assert "required_artifacts: junit_xml, html_report, agent_log, evidence_manifest" in markdown


def test_verify_profile_enforces_appium_mobile_artifacts():
    """覆盖验证配置档强制要求Appium移动端产物场景，断言状态码、持久化结果和副作用符合预期。"""
    run = _make_run(
        run_id="RUN-VERIFY-002",
        trace_id="TRACE-VERIFY-002",
        case_id="TC-VERIFY-002",
        executor="appium",
        status=ExecutionStatus.PASSED.value,
        artifacts_json={
            "junit_xml": "artifact:/execution-runs/RUN-VERIFY-002/junit.xml",
            "appium_request": "artifact:/execution-runs/RUN-VERIFY-002/appium_run_request.json",
            "appium_result": "artifact:/execution-runs/RUN-VERIFY-002/appium_run_result.json",
            "agent_logs": ["artifact:/execution-runs/RUN-VERIFY-002/device.log"],
            "screenshots": ["artifact:/execution-runs/RUN-VERIFY-002/screenshots/final.txt"],
            "videos": ["artifact:/execution-runs/RUN-VERIFY-002/videos/session.txt"],
            "evidence_manifest": "artifact:/execution-runs/RUN-VERIFY-002/evidence_manifest.json",
        },
    )

    verify = _execution_run_harness_verify_result(
        run,
        task_status="completed",
        approval_required=False,
        last_event={"event_type": "verification_passed", "timestamp": "2026-06-23T12:00:00+08:00"},
    )

    profile = verify["profile"]
    assert profile["name"] == "appium"
    assert profile["selected_executor"] == "appium"
    assert profile["matched_executor"] == "appium"
    assert profile["is_fallback"] is False

    result = verify["result"]
    assert result["status"] == "passed"
    assert result["profile"]["name"] == "appium"
    assert result["profile"]["is_fallback"] is False

    artifact_checks = {item["artifact_type"]: item for item in result["checks"] if item.get("artifact_type")}
    assert artifact_checks["junit_xml"]["status"] == "passed"
    assert artifact_checks["appium_request"]["status"] == "passed"
    assert artifact_checks["appium_result"]["status"] == "passed"
    assert artifact_checks["agent_log"]["status"] == "passed"
    assert artifact_checks["screenshot"]["status"] == "passed"
    assert artifact_checks["video"]["status"] == "passed"
    assert artifact_checks["evidence_manifest"]["status"] == "passed"

    markdown = _render_execution_run_harness_verify_checklist_markdown(verify)
    assert "name: appium" in markdown
    assert "selected_executor: appium" in markdown
    assert "required_artifacts: junit_xml, appium_request, appium_result, agent_log, screenshot, video, evidence_manifest" in markdown
    assert "note: Appium 执行必须保留请求、结果、设备日志、截图、视频和 JUnit。" in markdown


def test_verify_profile_blocks_appium_when_request_result_evidence_missing():
    """覆盖验证配置档阻断Appium当请求结果证据缺失场景，断言状态码、持久化结果和副作用符合预期。"""
    run = _make_run(
        run_id="RUN-VERIFY-003",
        trace_id="TRACE-VERIFY-003",
        case_id="TC-VERIFY-003",
        executor="appium",
        status=ExecutionStatus.PASSED.value,
        artifacts_json={
            "junit_xml": "artifact:/execution-runs/RUN-VERIFY-003/junit.xml",
            "agent_logs": ["artifact:/execution-runs/RUN-VERIFY-003/device.log"],
            "screenshots": ["artifact:/execution-runs/RUN-VERIFY-003/screenshots/final.txt"],
            "videos": ["artifact:/execution-runs/RUN-VERIFY-003/videos/session.txt"],
            "evidence_manifest": "artifact:/execution-runs/RUN-VERIFY-003/evidence_manifest.json",
        },
    )

    verify = _execution_run_harness_verify_result(
        run,
        task_status="completed",
        approval_required=False,
        last_event={"event_type": "verification_failed", "timestamp": "2026-06-23T12:00:00+08:00"},
    )

    result = verify["result"]
    assert result["status"] == "failed"
    artifact_checks = {item["artifact_type"]: item for item in result["checks"] if item.get("artifact_type")}
    assert artifact_checks["appium_request"]["status"] == "failed"
    assert artifact_checks["appium_result"]["status"] == "failed"


def _make_run(
    *,
    run_id: str,
    trace_id: str,
    case_id: str,
    executor: str,
    status: str,
    artifacts_json: dict[str, object],
) -> ExecutionRun:
    """生成make运行测试对象，减少用例中重复字段装配。"""
    return ExecutionRun(
        run_id=run_id,
        trace_id=trace_id,
        case_id=case_id,
        case_version=1,
        executor=executor,
        env_id="web_test_env",
        data_bundle_ids_json=[],
        status=status,
        failure_count=0,
        artifacts_json=artifacts_json,
        metrics_json={},
    )
