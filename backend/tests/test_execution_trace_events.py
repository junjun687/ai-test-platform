from __future__ import annotations

import json

from ai_test_platform.application.execution_control import execution_run_harness_trace_file, write_text_artifact


def test_execution_run_trace_events_endpoint_returns_events_and_warnings(client, app, test_case_payload):
    """覆盖执行运行traceeventsendpoint返回events和warnings场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    run_response = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-LOGIN-001",
            "case_version": 1,
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run = run_response.json()

    trace_path = execution_run_harness_trace_file(app.state.settings, run["run_id"])
    valid_event = {
        "timestamp": "2026-06-26T10:11:12.000000+00:00",
        "run_id": run["run_id"],
        "trace_id": run["trace_id"],
        "event_type": "step_started",
        "step_id": "2",
        "actor": "worker:pytest",
        "message": "step started",
        "payload": {"phase": "intake"},
    }
    malformed_line = "{not-json"
    missing_field_event = {
        "timestamp": "2026-06-26T10:11:13.000000+00:00",
        "run_id": run["run_id"],
        "trace_id": run["trace_id"],
        "event_type": "step_finished",
        "step_id": "2",
        "actor": "worker:pytest",
        "payload": {"phase": "closeout"},
    }
    write_text_artifact(
        trace_path,
        "\n".join(
            [
                json.dumps(valid_event, ensure_ascii=False),
                malformed_line,
                json.dumps(missing_field_event, ensure_ascii=False),
                "",
            ]
        ),
        settings=app.state.settings,
    )

    response = client.get(f"/api/v1/execution-runs/{run['run_id']}/trace-events")
    assert response.status_code == 200
    payload = response.json()

    assert payload["run_id"] == run["run_id"]
    assert payload["trace_id"] == run["trace_id"]
    assert payload["event_count"] == 1
    assert len(payload["events"]) == 1
    assert payload["events"][0]["line_no"] == 1
    assert payload["events"][0]["event_type"] == "step_started"
    assert payload["events"][0]["payload"] == {"phase": "intake"}
    assert any("line 2" in warning for warning in payload["warnings"])
    assert any("line 3" in warning for warning in payload["warnings"])


def test_execution_run_trace_events_endpoint_handles_missing_trace_file(client, app, test_case_payload):
    """覆盖执行运行traceeventsendpointhandles缺失tracefile场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    run_response = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-LOGIN-001",
            "case_version": 1,
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run = run_response.json()

    trace_path = execution_run_harness_trace_file(app.state.settings, run["run_id"])
    trace_path.unlink(missing_ok=True)

    response = client.get(f"/api/v1/execution-runs/{run['run_id']}/trace-events")
    assert response.status_code == 200
    payload = response.json()

    assert payload["event_count"] == 0
    assert payload["events"] == []
    assert any("not available" in warning for warning in payload["warnings"])
