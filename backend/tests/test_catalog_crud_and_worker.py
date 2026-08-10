from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from ai_test_platform.api.auth import ActorContext
from ai_test_platform.api.schemas import WorkerCommandCreate
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.application.services import create_worker_command
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, ExecutionRunArtifact, JobQueue
from ai_test_platform.workers.execution import process_pending_execution_jobs_once


def test_env_and_data_crud_and_execution_worker(client, app, test_case_payload):
    """覆盖环境变量和数据CRUD和执行后台场景，断言状态码、持久化结果和副作用符合预期。"""
    env_payload = {
        "env_id": "crud_web_env",
        "name": "CRUD Web Env",
        "base_url": "https://crud.example.com",
        "app_type": "web",
        "executor": "hercules",
        "browser": {
            "type": "chromium",
            "headless": True,
            "resolution": "1280,720",
            "device": "desktop",
        },
        "evidence": {
            "screenshots": True,
            "video": False,
            "network": True,
            "playwright_trace": False,
        },
        "secrets": {
            "test_account_pool": "secret_ref:accounts/web/crud",
        },
        "health_checks": [
            {
                "name": "homepage",
                "type": "http",
                "target": "https://crud.example.com/login",
                "expected": {"status_code": 200},
            }
        ],
        "risk_policy": {
            "allow_write": True,
            "allow_delete": False,
            "allow_payment": False,
            "allow_production": False,
            "requires_approval_for_security_scan": True,
            "sandbox_tenant_id": "restricted_agent",
        },
    }

    create_env = client.post("/api/v1/env-profiles", json=env_payload, headers={"X-Actor": "user:platform_admin"})
    assert create_env.status_code == 201
    assert create_env.json()["env_id"] == "crud_web_env"

    update_env_payload = {
        **env_payload,
        "name": "CRUD Web Env v2",
        "base_url": "https://crud-v2.example.com",
    }
    update_env = client.put(
        "/api/v1/env-profiles/crud_web_env",
        json=update_env_payload,
        headers={"X-Actor": "user:platform_admin"},
    )
    assert update_env.status_code == 200
    assert update_env.json()["name"] == "CRUD Web Env v2"

    list_env = client.get("/api/v1/env-profiles?app_type=web&executor=hercules")
    assert list_env.status_code == 200
    assert any(item["env_id"] == "crud_web_env" for item in list_env.json())

    data_bundle_payload = {
        "data_bundle_id": "crud_login_bundle",
        "scope": "case",
        "data_type": "account_pool",
        "values": {
            "username": "secret_ref:accounts/crud/username",
            "password": "secret_ref:accounts/crud/password",
        },
        "files": ["fixtures/crud_login_bundle.json"],
        "setup": {
            "strategy": "reuse",
            "health_check": "login_precheck",
        },
        "teardown": {
            "strategy": "none",
        },
        "isolation": {
            "namespace": "run_id",
            "unique_suffix": True,
        },
        "status": "ready",
    }

    create_bundle = client.post(
        "/api/v1/data-bundles",
        json=data_bundle_payload,
        headers={"X-Actor": "user:platform_admin"},
    )
    assert create_bundle.status_code == 201
    assert create_bundle.json()["data_bundle_id"] == "crud_login_bundle"

    update_bundle_payload = {
        **data_bundle_payload,
        "status": "ready",
        "files": ["fixtures/crud_login_bundle.json", "fixtures/crud_login_bundle_extra.json"],
    }
    update_bundle = client.put(
        "/api/v1/data-bundles/crud_login_bundle",
        json=update_bundle_payload,
        headers={"X-Actor": "user:platform_admin"},
    )
    assert update_bundle.status_code == 200
    assert update_bundle.json()["files"] == [
        "fixtures/crud_login_bundle.json",
        "fixtures/crud_login_bundle_extra.json",
    ]

    list_bundle = client.get("/api/v1/data-bundles?scope=case&status=ready")
    assert list_bundle.status_code == 200
    assert any(item["data_bundle_id"] == "crud_login_bundle" for item in list_bundle.json())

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
            "env_id": "crud_web_env",
            "data_bundle_ids": ["crud_login_bundle"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run = run_response.json()
    assert run["status"] == "queued"
    assert run["metrics"]["job_id"]
    assert run["harness"]["state"]["task_status"] == "planned"
    assert run["harness"]["state"]["current_step_id"] == "2"
    assert run["harness"]["trace"]["event_count"] == 1
    assert run["harness"]["memory"]["agents_file"].endswith("AGENTS.md")
    assert run["harness"]["logs"]["tool_calls_file"].endswith("tool_calls.jsonl")
    assert run["harness"]["verify"]["result"]["status"] == "pending"
    assert run["harness"]["verify"]["profile"]["name"] == "playwright_agent"
    assert run["harness"]["verify"]["profile"]["selected_executor"] == "playwright_agent"

    agents_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/harness-files/agents/file")
    assert agents_response.status_code == 200
    assert "## Workflow Rules" in agents_response.text

    processed = process_pending_execution_jobs_once(
        app.state.session_factory,
        app.state.settings,
        worker_id="pytest-worker",
        max_jobs=10,
    )
    assert processed == 1

    refreshed_run = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert refreshed_run.status_code == 200
    refreshed = refreshed_run.json()
    assert refreshed["status"] == "passed"
    assert refreshed["started_at"] is not None
    assert refreshed["finished_at"] is not None
    assert refreshed["harness"]["state"]["task_status"] == "completed"
    assert refreshed["harness"]["state"]["execution_status"] == "passed"
    assert refreshed["harness"]["state"]["current_step_id"] == "4"
    assert refreshed["harness"]["trace"]["event_count"] >= 2
    assert refreshed["harness"]["verify"]["result"]["status"] == "passed"
    assert refreshed["harness"]["verify"]["profile"]["name"] == "playwright_agent"
    assert refreshed["harness"]["verify"]["result"]["profile"]["name"] == "playwright_agent"

    tool_calls_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/harness-files/tool-calls/file")
    assert tool_calls_response.status_code == 200
    tool_call_lines = [line for line in tool_calls_response.text.splitlines() if line.strip()]
    assert tool_call_lines
    assert any(json.loads(line)["event_type"] == "tool_call" for line in tool_call_lines)

    errors_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/harness-files/errors/file")
    assert errors_response.status_code == 200

    artifacts_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts")
    assert artifacts_response.status_code == 200
    artifacts = artifacts_response.json()
    artifact_types = {artifact["artifact_type"] for artifact in artifacts}
    assert artifact_types == {"agent_log", "evidence_manifest", "junit_xml", "planner_log", "trace"}
    junit_artifact = next(artifact for artifact in artifacts if artifact["artifact_type"] == "junit_xml")
    assert junit_artifact["metadata"]["artifact_type"] == "junit_xml"
    assert junit_artifact["metadata"]["artifact_role"] == "junit_xml"
    assert junit_artifact["metadata"]["verify_profile"] == "playwright_agent"
    assert junit_artifact["metadata"]["executor"] == "playwright_agent"
    assert junit_artifact["metadata"]["size_bytes"] > 0

    metrics_response = client.get(
        "/api/v1/observability/metrics",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor,qa_lead"},
    )
    assert metrics_response.status_code == 200
    counts = metrics_response.json()["counts"]
    assert counts["quality_artifacts_with_enriched_metadata"] >= 3

    inline_file = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts/{junit_artifact['id']}/file")
    assert inline_file.status_code == 200
    assert "<testsuite" in inline_file.text
    assert inline_file.headers["content-disposition"].startswith("inline")

    download_file = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/artifacts/{junit_artifact['id']}/file?disposition=attachment"
    )
    assert download_file.status_code == 200
    assert download_file.headers["content-disposition"].startswith("attachment")

    delete_bundle = client.delete("/api/v1/data-bundles/crud_login_bundle", headers={"X-Actor": "user:platform_admin"})
    assert delete_bundle.status_code == 200
    assert delete_bundle.json()["deleted_at"] is not None

    bundle_after_delete = client.get("/api/v1/data-bundles/crud_login_bundle")
    assert bundle_after_delete.status_code == 404

    delete_env = client.delete("/api/v1/env-profiles/crud_web_env", headers={"X-Actor": "user:platform_admin"})
    assert delete_env.status_code == 200
    assert delete_env.json()["deleted_at"] is not None

    env_after_delete = client.get("/api/v1/env-profiles/crud_web_env")
    assert env_after_delete.status_code == 404


def test_execution_worker_dispatches_appium_adapter(client, app):
    """覆盖执行后台调度Appium适配器场景，断言状态码、持久化结果和副作用符合预期。"""
    create_response = client.post(
        "/api/v1/test-cases",
        json={
            "case_id": "TC-MOBILE-ADAPTER-001",
            "version": 1,
            "requirement_id": "REQ-MOBILE-ADAPTER-001",
            "test_point_id": "TP-MOBILE-ADAPTER-001",
            "title": "移动端执行器分发",
            "type": "mobile_native",
            "method": "blackbox",
            "priority": "P1",
            "automation_level": "e2e",
            "automation_candidate": True,
            "executor_hint": "appium",
            "preconditions": ["App 已安装"],
            "steps": ["打开 App", "进入登录页"],
            "expected_results": ["登录页展示"],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["mobile_test_env"],
            "assertions": [],
            "risk_level": "low",
            "risk_flags": ["read_only"],
            "review_status": "reviewed",
            "tags": ["mobile"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_response.status_code == 201

    run_response = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-MOBILE-ADAPTER-001",
            "case_version": 1,
            "env_id": "mobile_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run = run_response.json()
    assert run["executor"] == "appium"

    processed = process_pending_execution_jobs_once(
        app.state.session_factory,
        app.state.settings,
        worker_id="pytest-appium-worker",
        max_jobs=10,
    )
    assert processed == 1

    refreshed_run = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert refreshed_run.status_code == 200
    refreshed = refreshed_run.json()
    assert refreshed["status"] == "passed"
    assert refreshed["metrics"]["adapter_name"] == "appium_simulated"
    assert refreshed["metrics"]["adapter_contract_mode"] == "simulated"
    assert refreshed["metrics"]["appium_simulated"] is True
    assert refreshed["artifacts"]["screenshots"]
    assert refreshed["artifacts"]["videos"]
    assert refreshed["artifacts"]["agent_logs"]
    assert refreshed["artifacts"]["appium_request"].endswith("appium_run_request.json")
    assert refreshed["artifacts"]["appium_result"].endswith("appium_run_result.json")

    artifacts_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts")
    assert artifacts_response.status_code == 200
    artifact_types = {artifact["artifact_type"] for artifact in artifacts_response.json()}
    assert artifact_types == {
        "agent_log",
        "appium_request",
        "appium_result",
        "evidence_manifest",
        "junit_xml",
        "screenshot",
        "video",
    }


def test_worker_command_endpoint_requires_executor_role(client):
    """覆盖后台命令endpoint要求执行器角色场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post("/api/v1/jobs/worker-commands", json={"max_jobs": 1})

    assert response.status_code == 403
    assert response.json()["detail"] == "actor lacks required role: executor"


def test_worker_command_endpoint_dispatches_background_worker(client, test_case_payload):
    """覆盖后台命令endpoint调度后台后台场景，断言状态码、持久化结果和副作用符合预期。"""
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
    assert run["status"] == "queued"

    worker_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={"command_type": "run_once", "worker_id": "pytest-api-worker", "max_jobs": 1},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert worker_response.status_code == 202
    command = worker_response.json()
    assert command["command_id"].startswith("WCMD-")
    assert command["command_type"] == "run_once"
    assert command["status"] == "queued"
    assert command["requested_by"] == "user:qa_lead"
    assert command["worker_id"] == "pytest-api-worker"
    assert command["max_jobs"] == 1

    refreshed_run = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert refreshed_run.status_code == 200
    assert refreshed_run.json()["status"] == "passed"

    jobs_response = client.get(f"/api/v1/jobs?run_id={run['run_id']}")
    assert jobs_response.status_code == 200
    assert jobs_response.json()[0]["status"] == "completed"

    command_response = client.get(f"/api/v1/jobs/worker-commands/{command['command_id']}")
    assert command_response.status_code == 200
    completed_command = command_response.json()
    assert completed_command["status"] == "completed"
    assert completed_command["result"]["processed_jobs"] == 1
    assert completed_command["started_at"] is not None
    assert completed_command["finished_at"] is not None

    audit_response = client.get(f"/api/v1/audit-events?resource_type=worker_command&resource_id={command['command_id']}")
    assert audit_response.status_code == 200
    actions = {event["action"] for event in audit_response.json()}
    assert {"worker_command_created", "worker_command_started", "worker_command_completed"}.issubset(actions)


def test_worker_command_can_target_single_run(client, test_case_payload):
    """覆盖后台命令可以指定单个运行场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    run_1 = _create_login_run(client)
    run_2 = _create_login_run(client)

    worker_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "run_once",
            "worker_id": "pytest-targeted-worker",
            "target_run_id": run_2["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert worker_response.status_code == 202
    command = worker_response.json()
    assert command["target_run_id"] == run_2["run_id"]
    assert command["target_job_id"]

    refreshed_1 = client.get(f"/api/v1/execution-runs/{run_1['run_id']}")
    refreshed_2 = client.get(f"/api/v1/execution-runs/{run_2['run_id']}")
    assert refreshed_1.json()["status"] == "queued"
    assert refreshed_2.json()["status"] == "passed"

    command_response = client.get(f"/api/v1/jobs/worker-commands/{command['command_id']}")
    completed_command = command_response.json()
    assert completed_command["status"] == "completed"
    assert completed_command["result"]["processed_jobs"] == 1
    assert completed_command["result"]["target_run_id"] == run_2["run_id"]

    cancel_completed = client.post(
        f"/api/v1/jobs/worker-commands/{command['command_id']}/cancel",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert cancel_completed.status_code == 409
    assert "cannot be cancelled" in cancel_completed.json()["detail"]

    jobs_response = client.get(f"/api/v1/jobs?run_id={run_2['run_id']}")
    assert jobs_response.status_code == 200
    assert jobs_response.json()[0]["worker_command_id"] == command["command_id"]


def test_worker_command_cancel_and_retry(client, app, test_case_payload):
    """覆盖后台命令cancel和重试场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)

    with app.state.session_factory() as session:
        command = create_worker_command(
            session,
            WorkerCommandCreate(
                command_type="run_once",
                worker_id="pytest-cancel-worker",
                target_run_id=run["run_id"],
                max_jobs=1,
            ),
            ActorContext(actor="user:qa_lead", roles=("executor",), authenticated=True),
        )
        session.commit()

    retry_queued = client.post(
        f"/api/v1/jobs/worker-commands/{command.command_id}/retry",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert retry_queued.status_code == 409
    assert "cannot be retried" in retry_queued.json()["detail"]

    cancel_response = client.post(
        f"/api/v1/jobs/worker-commands/{command.command_id}/cancel",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert cancel_response.status_code == 200
    cancelled = cancel_response.json()["command"]
    assert cancelled["status"] == "cancelled"
    assert cancelled["target_run_id"] == run["run_id"]

    cancelled_run = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert cancelled_run.status_code == 200
    assert cancelled_run.json()["status"] == "cancelled"

    retry_response = client.post(
        f"/api/v1/jobs/worker-commands/{command.command_id}/retry",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert retry_response.status_code == 202
    replacement = retry_response.json()["replacement_command"]
    assert replacement["command_id"] != command.command_id
    assert replacement["target_run_id"] == run["run_id"]

    retried_run = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert retried_run.status_code == 200
    assert retried_run.json()["status"] == "passed"

    replacement_response = client.get(f"/api/v1/jobs/worker-commands/{replacement['command_id']}")
    assert replacement_response.status_code == 200
    assert replacement_response.json()["status"] == "completed"

    audit_response = client.get(f"/api/v1/audit-events?resource_type=worker_command&resource_id={command.command_id}")
    assert audit_response.status_code == 200
    actions = {event["action"] for event in audit_response.json()}
    assert {"worker_command_cancelled", "worker_command_retry_requested"}.issubset(actions)


def test_execution_run_retry_requeues_failed_run(client, app, test_case_payload):
    """覆盖执行运行重试重新排队失败运行场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    run = _create_login_run(client)
    processed = process_pending_execution_jobs_once(
        app.state.session_factory,
        app.state.settings,
        worker_id="pytest-retry-seed-worker",
        max_jobs=1,
    )
    assert processed == 1

    completed_run_response = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert completed_run_response.status_code == 200
    completed_run = completed_run_response.json()
    assert completed_run["status"] == "passed"
    original_job_id = completed_run["metrics"]["job_id"]
    original_trace_count = completed_run["harness"]["trace"]["event_count"]

    with app.state.session_factory() as session:
        run_record = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run["run_id"]))
        assert run_record is not None
        run_record.status = ExecutionStatus.FAILED
        run_record.failure_count = 1
        run_record.finished_at = utcnow()
        run_record.metrics_json = {
            **(run_record.metrics_json or {}),
            "execution_outcome": ExecutionStatus.FAILED.value,
            "worker_failed_at": utcnow().isoformat(),
        }
        session.commit()

    retry_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/retry",
        json={"dispatch_worker": False, "worker_id": "pytest-retry-worker"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert retry_response.status_code == 202, retry_response.text
    retried_run = retry_response.json()
    assert retried_run["run_id"] == run["run_id"]
    assert retried_run["status"] == "queued"
    assert retried_run["metrics"]["queue_status"] == "retry_queued"
    assert retried_run["metrics"]["job_id"] != original_job_id
    assert retried_run["harness"]["state"]["task_status"] == "planned"
    assert retried_run["harness"]["trace"]["event_count"] > original_trace_count

    retry_job_id = retried_run["metrics"]["job_id"]
    with app.state.session_factory() as session:
        retry_job = session.scalar(select(JobQueue).where(JobQueue.job_id == retry_job_id))
        assert retry_job is not None
        assert retry_job.status == "queued"

    processed_retry = process_pending_execution_jobs_once(
        app.state.session_factory,
        app.state.settings,
        worker_id="pytest-retry-worker",
        max_jobs=10,
        target_run_id=run["run_id"],
    )
    assert processed_retry == 1

    final_run_response = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert final_run_response.status_code == 200
    final_run = final_run_response.json()
    assert final_run["status"] == "passed"
    assert final_run["harness"]["state"]["task_status"] == "completed"
    assert final_run["harness"]["state"]["execution_status"] == "passed"
    assert final_run["harness"]["verify"]["result"]["status"] == "passed"
    assert final_run["metrics"]["job_id"] == retry_job_id

    with app.state.session_factory() as session:
        retry_job = session.scalar(select(JobQueue).where(JobQueue.job_id == retry_job_id))
        assert retry_job is not None
        assert retry_job.status == "completed"


def test_cleanup_artifacts_worker_command_soft_deletes_old_artifacts(client, app, test_case_payload):
    """覆盖cleanup产物后台命令软删除旧产物场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)

    processed = process_pending_execution_jobs_once(
        app.state.session_factory,
        app.state.settings,
        worker_id="pytest-artifact-worker",
        max_jobs=10,
    )
    assert processed == 1

    session_factory = app.state.session_factory
    with session_factory() as session:
        artifact = session.scalar(
            select(ExecutionRunArtifact).where(
                ExecutionRunArtifact.run_id == run["run_id"],
                ExecutionRunArtifact.artifact_type == "junit_xml",
            )
        )
        assert artifact is not None
        artifact.created_at = utcnow() - timedelta(days=2)
        artifact.updated_at = artifact.created_at
        artifact_id = artifact.id
        artifact_path = Path(artifact.path)
        session.commit()

    assert artifact_path.exists()

    cleanup_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "cleanup_artifacts",
            "worker_id": "pytest-artifact-cleanup",
            "payload": {
                "retention_days": 0,
                "limit": 50,
            },
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert cleanup_response.status_code == 202, cleanup_response.text
    command = client.get(f"/api/v1/jobs/worker-commands/{cleanup_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["command_type"] == "cleanup_artifacts"
    assert command["result"]["deleted_run_artifacts"] >= 1
    assert command["result"]["deleted_evidence_assets"] >= 0

    artifacts_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts")
    assert artifacts_response.status_code == 200
    remaining_artifacts = artifacts_response.json()
    assert all(item["id"] != artifact_id for item in remaining_artifacts)

    file_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts/{artifact_id}/file")
    assert file_response.status_code == 404
    assert not artifact_path.exists()

    with session_factory() as session:
        artifact = session.scalar(select(ExecutionRunArtifact).where(ExecutionRunArtifact.id == artifact_id))
        assert artifact is not None
        assert artifact.deleted_at is not None

    audit_response = client.get(f"/api/v1/audit-events?resource_type=artifact_retention&limit=20")
    assert audit_response.status_code == 200
    assert audit_response.json()[0]["action"] in {"artifact_retention_cleanup", "artifact_retention_cleanup_dry_run"}


def _create_login_run(client) -> dict:
    """准备创建login运行测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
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
    assert response.status_code == 201
    return response.json()
