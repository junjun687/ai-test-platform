from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.main import create_app
from ai_test_platform.settings import Settings


DESKTOP_HEADERS = {
    "X-Actor": "desktop:test-asset-workbench",
    "X-Actor-Roles": "executor,qa_lead,reviewer",
}


@pytest.fixture()
def workbench_client(tmp_path: Path) -> Iterator[TestClient]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    asset_root = tmp_path / "ai-test-platform"
    _write_workbench_assets(asset_root, f"http://127.0.0.1:{server.server_port}")
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'workbench.sqlite3'}",
        artifact_root=str(asset_root / "artifacts"),
        workbench_asset_root=str(asset_root),
        embedded_worker_enabled=True,
        embedded_worker_id="pytest-desktop-worker",
        embedded_worker_poll_interval_seconds=0.02,
    )
    app = create_app(settings)
    assert app.state.engine is not None
    Base.metadata.create_all(bind=app.state.engine)

    try:
        with TestClient(app, headers=DESKTOP_HEADERS) as client:
            yield client
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_workbench_single_execution_links_reports_logs_and_evidence(workbench_client: TestClient) -> None:
    catalog_response = workbench_client.get("/api/v1/workbench/catalog")
    assert catalog_response.status_code == 200
    schema = catalog_response.json()["schemas"][0]
    assert schema["schemaPath"] == "schemas/workbench_execution.schema.json"
    assert len(schema["examples"]) == 2

    create_response = workbench_client.post(
        "/api/v1/workbench/executions",
        json={
            "selections": [
                {
                    "schema_path": schema["schemaPath"],
                    "example_path": schema["examples"][0]["path"],
                }
            ],
            "service_origin": "desktop_managed",
            "dispatch_worker": True,
            "worker_id": "pytest-workbench",
        },
    )
    assert create_response.status_code == 202, create_response.text
    run_id = create_response.json()["runIds"][0]

    snapshot = _wait_for_terminal(workbench_client, run_id)
    assert snapshot["summary"]["status"] == "passed"
    assert snapshot["summary"]["serviceOrigin"] == "desktop_managed"
    assert snapshot["summary"]["progress"] == 100
    assert snapshot["summary"]["durationMs"] > 0
    assert any(item["source"] == "trace" for item in snapshot["logs"])

    artifact_types = {item["artifactType"] for item in snapshot["artifacts"]}
    assert {"api_response", "evidence_manifest", "junit_xml", "network_log"}.issubset(artifact_types)
    assert all(item["local"] for item in snapshot["artifacts"])
    assert all(item["assetPath"].startswith(f"artifacts/execution-runs/{run_id}/") for item in snapshot["artifacts"])
    assert {item["category"] for item in snapshot["artifacts"]} >= {"report", "log", "evidence"}


def test_workbench_batch_runs_each_asset_and_compares_results(workbench_client: TestClient) -> None:
    catalog = workbench_client.get("/api/v1/workbench/catalog").json()
    schema = catalog["schemas"][0]
    create_response = workbench_client.post(
        "/api/v1/workbench/executions",
        json={
            "selections": [
                {"schema_path": schema["schemaPath"], "example_path": example["path"]}
                for example in schema["examples"]
            ],
            "service_origin": "external_service",
            "dispatch_worker": True,
            "worker_id": "pytest-workbench-batch",
        },
    )
    assert create_response.status_code == 202, create_response.text
    result = create_response.json()
    assert len(result["runIds"]) == 2

    snapshots = [_wait_for_terminal(workbench_client, run_id) for run_id in result["runIds"]]
    assert [snapshot["summary"]["status"] for snapshot in snapshots] == ["passed", "passed"]
    assert all(snapshot["summary"]["serviceOrigin"] == "external_service" for snapshot in snapshots)
    assert all(snapshot["artifacts"] for snapshot in snapshots)

    compare_response = workbench_client.post(
        "/api/v1/workbench/compare",
        json={"run_ids": result["runIds"]},
    )
    assert compare_response.status_code == 200, compare_response.text
    comparison = compare_response.json()
    assert comparison["left"]["runId"] == result["runIds"][0]
    assert comparison["right"]["runId"] == result["runIds"][1]
    assert isinstance(comparison["durationDeltaMs"], int)
    assert any(item["field"] == "artifacts.workbench_source.example_path" for item in comparison["fieldDiffs"])
    assert comparison["evidenceDiffs"]


def test_workbench_running_execution_can_be_cancelled_and_retried(workbench_client: TestClient) -> None:
    selection = {
        "schema_path": "schemas/workbench_execution.schema.json",
        "example_path": "examples/workbench_execution.health_one.json",
    }
    started = time.monotonic()
    create_response = workbench_client.post(
        "/api/v1/workbench/executions",
        json={
            "selections": [selection],
            "service_origin": "desktop_managed",
            "dispatch_worker": True,
            "worker_id": "pytest-workbench-cancel",
            "delay_ms": 1200,
        },
    )
    assert create_response.status_code == 202, create_response.text
    assert time.monotonic() - started < 0.8
    run_id = create_response.json()["runIds"][0]
    _wait_for_active_run(workbench_client, run_id=run_id)

    cancel_response = workbench_client.post(f"/api/v1/workbench/executions/{run_id}/cancel", json={})
    assert cancel_response.status_code == 200, cancel_response.text
    cancelled = _wait_for_terminal(workbench_client, run_id)
    assert cancelled["summary"]["status"] == "cancelled"
    assert any("cancel" in line["text"] for line in cancelled["logs"])

    retry_response = workbench_client.post(
        f"/api/v1/workbench/executions/{run_id}/retry",
        json={},
    )
    assert retry_response.status_code == 202, retry_response.text
    retried = _wait_for_terminal(workbench_client, run_id)
    assert retried["summary"]["status"] == "passed"
    assert retried["summary"]["artifactCount"] >= 4


def _wait_for_active_run(client: TestClient, *, run_id: str | None = None) -> str:
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        response = client.get("/api/v1/workbench/executions?limit=10")
        assert response.status_code == 200
        for run in response.json():
            if run_id is not None and run["runId"] != run_id:
                continue
            if run["status"] in {"queued", "running"}:
                return run["runId"]
        time.sleep(0.03)
    raise AssertionError("workbench execution did not become active")


def _wait_for_terminal(client: TestClient, run_id: str) -> dict:
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/workbench/executions/{run_id}")
        assert response.status_code == 200
        snapshot = response.json()
        if snapshot["summary"]["status"] not in {"queued", "running"}:
            return snapshot
        time.sleep(0.03)
    raise AssertionError(f"workbench execution {run_id} did not finish")


def _write_workbench_assets(root: Path, base_url: str) -> None:
    (root / "schemas").mkdir(parents=True)
    (root / "examples").mkdir(parents=True)
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Workbench execution test",
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "executor", "env_id", "adapter_payload"],
        "properties": {
            "case_id": {"type": "string", "minLength": 1},
            "executor": {"const": "api_direct"},
            "env_id": {"type": "string", "minLength": 1},
            "adapter_payload": {"type": "object"},
        },
    }
    (root / "schemas" / "workbench_execution.schema.json").write_text(json.dumps(schema), encoding="utf-8")
    for suffix, expected_case in [("one", "one"), ("two", "two")]:
        example = {
            "case_id": f"WORKBENCH-HEALTH-{suffix.upper()}",
            "executor": "api_direct",
            "env_id": f"workbench_health_{suffix}",
            "adapter_payload": {
                "api_request": {
                    "method": "GET",
                    "url": f"{base_url}/health?case={suffix}",
                    "expected_status_code": 200,
                    "expected_json_contains": {"ok": True, "case": expected_case},
                    "timeout_seconds": 2,
                }
            },
        }
        path = root / "examples" / f"workbench_execution.health_{suffix}.json"
        path.write_text(json.dumps(example), encoding="utf-8")


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        case = self.path.partition("case=")[2] or "unknown"
        body = json.dumps({"ok": True, "case": case, "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return
