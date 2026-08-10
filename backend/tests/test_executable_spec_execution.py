from __future__ import annotations

import json
import sys
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sqlalchemy import select

from ai_test_platform.adapters.execution import ExecutionAdapterRequest
from ai_test_platform.adapters.hercules import HerculesCliExecutionAdapter
from ai_test_platform.domain.enums import ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionBatch, ExecutionRun, JobQueue
from ai_test_platform.settings import Settings


def test_executable_spec_compile_run_and_worker_dispatch(client):
    """覆盖可执行规格compile运行和后台dispatch场景，断言状态码、持久化结果和副作用符合预期。"""
    source_response = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-SPEC-RUN-001",
            "source_type": "prd",
            "title": "登录 PRD",
            "content_text": "用户可以登录系统。",
            "file_refs": [],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert source_response.status_code == 201

    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-SPEC-RUN-001",
            "version": 1,
            "source_id": "SRC-SPEC-RUN-001",
            "requirement_id": "REQ-SPEC-RUN",
            "test_point_id": "TP-SPEC-RUN",
            "title": "普通用户登录成功",
            "scenario": "验证登录主流程。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "generated",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
            "expected_results": ["进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-SPEC-RUN-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["mainline", "login"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-SPEC-RUN-001",
            "functional_case_id": "FC-SPEC-RUN-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "login-mainline.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201

    compile_response = client.post(
        "/api/v1/executable-specs/XSPEC-SPEC-RUN-001/compile",
        json={"language": "zh-CN", "include_traceability_tags": True, "strict_assertions": True},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert compile_response.status_code == 200
    compile_result = compile_response.json()
    assert compile_result["status"] == "compiled"
    assert compile_result["executable_spec_id"] == "XSPEC-SPEC-RUN-001"
    assert compile_result["functional_case_id"] == "FC-SPEC-RUN-001"
    assert "@executable_spec_id=XSPEC-SPEC-RUN-001" in compile_result["feature_text"]
    assert compile_result["feature_hash"].startswith("sha256:")

    refreshed_spec = client.get("/api/v1/executable-specs/XSPEC-SPEC-RUN-001")
    assert refreshed_spec.status_code == 200
    assert refreshed_spec.json()["status"] == "compiled"
    assert refreshed_spec.json()["compiled_artifact"]["feature_hash"] == compile_result["feature_hash"]

    run_response = client.post(
        "/api/v1/execution-runs",
        json={"executable_spec_id": "XSPEC-SPEC-RUN-001", "status": "queued"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run = run_response.json()
    assert run["executable_spec_id"] == "XSPEC-SPEC-RUN-001"
    assert run["functional_case_id"] == "FC-SPEC-RUN-001"
    assert run["case_id"] == "FC-SPEC-RUN-001"
    assert run["env_id"] == "web_test_env"
    assert run["data_bundle_ids"] == ["normal_user_account"]
    assert run["feature_file_hash"] == compile_result["feature_hash"]
    assert run["status"] == "queued"

    worker_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={"command_type": "run_once", "worker_id": "pytest-spec-worker", "target_run_id": run["run_id"], "max_jobs": 1},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert worker_response.status_code == 202

    refreshed_run = client.get(f"/api/v1/execution-runs/{run['run_id']}")
    assert refreshed_run.status_code == 200
    assert refreshed_run.json()["status"] == "passed"

    jobs_response = client.get(f"/api/v1/jobs?run_id={run['run_id']}")
    assert jobs_response.status_code == 200
    job = jobs_response.json()[0]
    assert job["status"] == "completed"
    assert job["executable_spec_id"] == "XSPEC-SPEC-RUN-001"

    artifacts_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts")
    assert artifacts_response.status_code == 200
    assert {artifact["artifact_type"] for artifact in artifacts_response.json()} == {
        "evidence_manifest",
        "html_report",
        "junit_xml",
    }


def test_api_direct_execution_adapter_calls_http_endpoint_from_worker(client):
    """覆盖API直连执行适配器callshttpendpoint从后台场景，断言状态码、持久化结果和副作用符合预期。"""
    server, thread, base_url = _start_api_direct_server()
    try:
        functional_response = client.post(
            "/api/v1/functional-cases",
            json={
                "functional_case_id": "FC-API-DIRECT-HTTP-001",
                "version": 1,
                "source_id": None,
                "requirement_id": "REQ-API-DIRECT",
                "test_point_id": "TP-API-DIRECT",
                "title": "API 健康检查成功",
                "scenario": "验证 API direct adapter 能真实请求 HTTP endpoint。",
                "priority": "P1",
                "risk_level": "low",
                "review_status": "approved",
                "preconditions": ["API 测试服务可访问"],
                "business_steps": ["请求健康检查接口"],
                "expected_results": ["返回 ok=true"],
                "assertions": [
                    {
                        "assertion_id": "FA-API-DIRECT-HTTP-001",
                        "assertion_type": "api_response",
                        "expected": {"ok": True},
                        "required_evidence": ["junit_xml", "api_response"],
                    }
                ],
                "data_requirements": [],
                "environment_requirements": ["web_test_env"],
                "tags": ["api", "direct"],
            },
            headers={"X-Actor": "user:qa_lead"},
        )
        assert functional_response.status_code == 201

        spec_response = client.post(
            "/api/v1/executable-specs",
            json={
                "spec_id": "XSPEC-API-DIRECT-HTTP-001",
                "functional_case_id": "FC-API-DIRECT-HTTP-001",
                "functional_case_version": 1,
                "channel": "api",
                "executor": "api_direct",
                "format": "openapi_flow",
                "status": "runnable",
                "env_id": "web_test_env",
                "data_bundle_ids": [],
                "compiled_artifact": {
                    "api_request": {
                        "method": "GET",
                        "url": f"{base_url}/health",
                        "expected_status_code": 200,
                        "expected_json_contains": {"ok": True},
                    }
                },
            },
            headers={"X-Actor": "user:qa_lead"},
        )
        assert spec_response.status_code == 201

        run_response = client.post(
            "/api/v1/execution-runs",
            json={"executable_spec_id": "XSPEC-API-DIRECT-HTTP-001", "status": "queued"},
            headers={"X-Actor": "user:qa_lead"},
        )
        assert run_response.status_code == 201
        run_id = run_response.json()["run_id"]

        worker_response = client.post(
            "/api/v1/jobs/worker-commands",
            json={"command_type": "run_once", "worker_id": "pytest-api-direct-worker", "target_run_id": run_id, "max_jobs": 1},
            headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
        )
        assert worker_response.status_code == 202

        refreshed_run = client.get(f"/api/v1/execution-runs/{run_id}")
        assert refreshed_run.status_code == 200
        run = refreshed_run.json()
        assert run["status"] == "passed"
        assert run["metrics"]["adapter_name"] == "api_direct_http"
        assert run["metrics"]["adapter_contract_mode"] == "http"
        assert run["metrics"]["api_observed_status_code"] == 200
        assert run["artifacts"]["api_response"].endswith("api_response.json")

        artifacts_response = client.get(f"/api/v1/execution-runs/{run_id}/artifacts")
        assert artifacts_response.status_code == 200
        artifact_types = {artifact["artifact_type"] for artifact in artifacts_response.json()}
        assert {"api_response", "evidence_manifest", "junit_xml", "network_log"}.issubset(artifact_types)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)


def test_unit_runner_execution_adapter_runs_subprocess_from_worker(client):
    """覆盖单元测试执行器执行适配器运行subprocess从后台场景，断言状态码、持久化结果和副作用符合预期。"""
    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-UNIT-RUNNER-SUBPROCESS-001",
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-UNIT-RUNNER",
            "test_point_id": "TP-UNIT-RUNNER",
            "title": "单元测试命令执行成功",
            "scenario": "验证 unit runner adapter 能执行显式 subprocess 命令。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": ["本地 Python 可用"],
            "business_steps": ["执行最小单元测试命令"],
            "expected_results": ["命令返回 0"],
            "assertions": [
                {
                    "assertion_id": "FA-UNIT-RUNNER-SUBPROCESS-001",
                    "assertion_type": "unit_result",
                    "expected": {"returncode": 0},
                    "required_evidence": ["junit_xml", "stdout_log"],
                }
            ],
            "data_requirements": [],
            "environment_requirements": ["web_test_env"],
            "tags": ["unit", "subprocess"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-UNIT-RUNNER-SUBPROCESS-001",
            "functional_case_id": "FC-UNIT-RUNNER-SUBPROCESS-001",
            "functional_case_version": 1,
            "channel": "unit",
            "executor": "unit_runner",
            "format": "unit_spec",
            "status": "runnable",
            "env_id": "web_test_env",
            "data_bundle_ids": [],
            "compiled_artifact": {
                "unit_request": {
                    "command": [sys.executable, "-c", "print('unit ok')"],
                    "timeout_seconds": 5,
                }
            },
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201

    run_response = client.post(
        "/api/v1/execution-runs",
        json={"executable_spec_id": "XSPEC-UNIT-RUNNER-SUBPROCESS-001", "status": "queued"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run_id = run_response.json()["run_id"]

    worker_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={"command_type": "run_once", "worker_id": "pytest-unit-runner-worker", "target_run_id": run_id, "max_jobs": 1},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert worker_response.status_code == 202

    refreshed_run = client.get(f"/api/v1/execution-runs/{run_id}")
    assert refreshed_run.status_code == 200
    run = refreshed_run.json()
    assert run["status"] == "passed"
    assert run["metrics"]["adapter_name"] == "unit_runner_subprocess"
    assert run["metrics"]["adapter_contract_mode"] == "subprocess"
    assert run["metrics"]["unit_returncode"] == 0
    assert run["artifacts"]["trace"].endswith("unit_result.json")

    artifacts_response = client.get(f"/api/v1/execution-runs/{run_id}/artifacts")
    assert artifacts_response.status_code == 200
    artifact_types = {artifact["artifact_type"] for artifact in artifacts_response.json()}
    assert {"agent_log", "evidence_manifest", "junit_xml", "trace"}.issubset(artifact_types)


def test_executable_spec_batch_bdd_compile_skips_non_bdd_and_missing_specs(client):
    """覆盖可执行规格batchbddcompileskips非bdd和缺失规格场景，断言状态码、持久化结果和副作用符合预期。"""
    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-BATCH-COMPILE-001",
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-BATCH-COMPILE",
            "test_point_id": "TP-BATCH-COMPILE",
            "title": "普通用户登录成功",
            "scenario": "验证登录主流程。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
            "expected_results": ["进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-BATCH-COMPILE-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["batch"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    bdd_spec = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-BATCH-COMPILE-BDD",
            "functional_case_id": "FC-BATCH-COMPILE-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "batch-compile.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert bdd_spec.status_code == 201

    api_spec = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-BATCH-COMPILE-API",
            "functional_case_id": "FC-BATCH-COMPILE-001",
            "functional_case_version": 1,
            "channel": "api",
            "executor": "api_direct",
            "format": "openapi_flow",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert api_spec.status_code == 201

    response = client.post(
        "/api/v1/executable-specs/compile-bdd",
        json={"spec_ids": ["XSPEC-BATCH-COMPILE-BDD", "XSPEC-BATCH-COMPILE-API", "XSPEC-BATCH-MISSING"]},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["compiled_count"] == 1
    assert result["skipped_count"] == 2
    assert result["results"][0]["executable_spec_id"] == "XSPEC-BATCH-COMPILE-BDD"
    assert result["results"][0]["status"] == "compiled"
    assert {item["reason"] for item in result["skipped"]} == {"format_openapi_flow_not_bdd", "executable_spec_not_found"}

    refreshed = client.get("/api/v1/executable-specs/XSPEC-BATCH-COMPILE-BDD")
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] == "compiled"
    assert refreshed.json()["compiled_artifact"]["feature_hash"].startswith("sha256:")

    audit = client.get("/api/v1/audit-events?resource_type=executable_spec_batch")
    assert audit.status_code == 200
    assert audit.json()[0]["action"] == "executable_specs_bdd_batch_compiled"


def test_execution_run_batch_create_from_executable_specs_and_dispatch_worker(client):
    """覆盖执行运行batch创建从可执行规格和dispatch后台场景，断言状态码、持久化结果和副作用符合预期。"""
    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-BATCH-RUN-001",
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-BATCH-RUN",
            "test_point_id": "TP-BATCH-RUN",
            "title": "普通用户登录成功",
            "scenario": "验证登录主流程。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
            "expected_results": ["进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-BATCH-RUN-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["batch-run"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    compiled_spec = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-BATCH-RUN-BDD",
            "functional_case_id": "FC-BATCH-RUN-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "batch-run.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert compiled_spec.status_code == 201

    generated_spec = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-BATCH-RUN-GENERATED",
            "functional_case_id": "FC-BATCH-RUN-001",
            "functional_case_version": 1,
            "channel": "api",
            "executor": "api_direct",
            "format": "openapi_flow",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert generated_spec.status_code == 201

    compile_response = client.post(
        "/api/v1/executable-specs/XSPEC-BATCH-RUN-BDD/compile",
        json={"language": "zh-CN", "include_traceability_tags": True, "strict_assertions": True},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert compile_response.status_code == 200
    feature_hash = compile_response.json()["feature_hash"]

    stale_run_response = client.post(
        "/api/v1/execution-runs",
        json={"executable_spec_id": "XSPEC-BATCH-RUN-BDD", "status": "queued"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert stale_run_response.status_code == 201
    stale_run_id = stale_run_response.json()["run_id"]

    response = client.post(
        "/api/v1/execution-runs/from-executable-specs",
        json={
            "spec_ids": [
                "XSPEC-BATCH-RUN-BDD",
                "XSPEC-BATCH-RUN-GENERATED",
                "XSPEC-BATCH-RUN-MISSING",
            ],
            "dispatch_worker": True,
            "worker_id": "pytest-batch-worker",
            "max_jobs": 5,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert response.status_code == 201
    result = response.json()
    assert result["created_count"] == 1
    assert result["skipped_count"] == 2
    assert result["runs"][0]["executable_spec_id"] == "XSPEC-BATCH-RUN-BDD"
    assert result["runs"][0]["feature_file_hash"] == feature_hash
    assert result["worker_command"]["command_type"] == "run_once"
    assert result["worker_command"]["status"] == "queued"
    assert result["worker_command"]["payload"]["run_ids"] == [result["runs"][0]["run_id"]]
    assert {item["reason"] for item in result["skipped"]} == {
        "status_generated_not_allowed",
        "executable_spec_not_found",
    }

    command_response = client.get(f"/api/v1/jobs/worker-commands/{result['worker_command']['command_id']}")
    assert command_response.status_code == 200
    assert command_response.json()["status"] == "completed"
    assert command_response.json()["result"]["processed_jobs"] == 1

    run_id = result["runs"][0]["run_id"]
    refreshed_run = client.get(f"/api/v1/execution-runs/{run_id}")
    assert refreshed_run.status_code == 200
    assert refreshed_run.json()["status"] == "passed"
    stale_run = client.get(f"/api/v1/execution-runs/{stale_run_id}")
    assert stale_run.status_code == 200
    assert stale_run.json()["status"] == "queued"

    jobs_response = client.get(f"/api/v1/jobs?run_id={run_id}")
    assert jobs_response.status_code == 200
    job = jobs_response.json()[0]
    assert job["worker_command_id"] == result["worker_command"]["command_id"]
    assert job["status"] == "completed"
    stale_jobs_response = client.get(f"/api/v1/jobs?run_id={stale_run_id}")
    assert stale_jobs_response.status_code == 200
    assert stale_jobs_response.json()[0]["worker_command_id"] is None
    assert stale_jobs_response.json()[0]["status"] == "queued"

    job_audit_response = client.get(f"/api/v1/audit-events?resource_type=job_queue&resource_id={job['job_id']}")
    assert job_audit_response.status_code == 200
    job_actions = {item["action"] for item in job_audit_response.json()}
    assert {
        "job_queue_created",
        "job_queue_worker_command_attached",
        "job_queue_started",
        "job_queue_completed",
    }.issubset(job_actions)

    batches_response = client.get("/api/v1/execution-batches")
    assert batches_response.status_code == 200
    batch = batches_response.json()[0]
    assert batch["batch_id"] == result["batch_id"]
    assert batch["status"] == "passed"
    assert batch["worker_command_id"] == result["worker_command"]["command_id"]
    assert batch["run_ids"] == [run_id]

    passed_batches_response = client.get("/api/v1/execution-batches?status=passed")
    assert passed_batches_response.status_code == 200
    assert any(item["batch_id"] == result["batch_id"] for item in passed_batches_response.json())

    batch_detail_response = client.get(f"/api/v1/execution-batches/{result['batch_id']}")
    assert batch_detail_response.status_code == 200
    batch_detail = batch_detail_response.json()
    assert batch_detail["worker_command"]["command_id"] == result["worker_command"]["command_id"]
    assert batch_detail["run_details"][0]["run"]["run_id"] == run_id
    assert {artifact["artifact_type"] for artifact in batch_detail["run_details"][0]["artifacts"]} == {
        "evidence_manifest",
        "html_report",
        "junit_xml",
    }

    audit = client.get(f"/api/v1/audit-events?resource_type=execution_run_batch&resource_id={result['batch_id']}")
    assert audit.status_code == 200
    assert audit.json()[0]["action"] == "execution_runs_batch_created"

    failed_gate_response = client.post(
        f"/api/v1/ci/integrations/CI-SMOKE-001/execution-batches/{result['batch_id']}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert failed_gate_response.status_code == 200, failed_gate_response.text
    failed_gate = failed_gate_response.json()
    assert failed_gate["status"] == "failed"
    assert failed_gate["evaluation_id"].startswith("GATE-")
    assert failed_gate["evaluated_by"] == "user:qa_lead"
    assert any(check["name"] == "no_skipped_specs" and check["status"] == "failed" for check in failed_gate["checks"])
    assert failed_gate["writeback"]["published"] is False
    assert failed_gate["writeback"]["reason"] == "missing_repository_id"
    failed_gate_history = client.get(
        f"/api/v1/ci/integrations/CI-SMOKE-001/execution-batches/{result['batch_id']}/gates?limit=1"
    )
    assert failed_gate_history.status_code == 200
    assert failed_gate_history.json()[0]["evaluation_id"] == failed_gate["evaluation_id"]
    status_payload_response = client.get(
        f"/api/v1/ci/gate-evaluations/{failed_gate['evaluation_id']}/status-payload"
    )
    assert status_payload_response.status_code == 200
    status_payload = status_payload_response.json()
    assert status_payload["state"] == "failure"
    assert status_payload["payload"]["status_api"]["context"] == "ai-test-platform/gate"
    report_response = client.get(
        f"/api/v1/ci/gate-evaluations/{failed_gate['evaluation_id']}/report?format=json"
    )
    assert report_response.status_code == 200
    assert report_response.json()["evaluation"]["evaluation_id"] == failed_gate["evaluation_id"]

    passing_response = client.post(
        "/api/v1/execution-runs/from-executable-specs",
        json={
            "spec_ids": ["XSPEC-BATCH-RUN-BDD"],
            "dispatch_worker": True,
            "worker_id": "pytest-ci-gate-worker",
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert passing_response.status_code == 201
    passing_result = passing_response.json()
    passing_gate_response = client.post(
        f"/api/v1/ci/integrations/CI-SMOKE-001/execution-batches/{passing_result['batch_id']}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert passing_gate_response.status_code == 200, passing_gate_response.text
    passing_gate = passing_gate_response.json()
    assert passing_gate["status"] == "passed"
    assert passing_gate["evaluation_id"].startswith("GATE-")
    assert passing_gate["summary"]["run_count"] == 1
    assert {check["name"] for check in passing_gate["checks"]} >= {
        "batch_has_runs",
        "block_on_failure",
        "required_evidence_manifest",
        "required_junit_artifact",
        "required_html_report",
    }

    suite_response = client.post(
        "/api/v1/test-suites",
        json={
            "suite_id": "SUITE-SMOKE-WEB-MOBILE-001",
            "name": "Smoke Web Mobile",
            "description": "CI smoke suite",
            "status": "active",
            "owner": "qa-platform",
            "spec_ids": ["XSPEC-BATCH-RUN-BDD"],
            "default_env_id": "web_test_env",
            "default_data_bundle_ids": ["normal_user_account"],
            "tags": ["ci", "smoke"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert suite_response.status_code == 201, suite_response.text
    assert suite_response.json()["spec_ids"] == ["XSPEC-BATCH-RUN-BDD"]

    suite_preflight_response = client.post(
        "/api/v1/test-suites/SUITE-SMOKE-WEB-MOBILE-001/preflight",
        json={"dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor,reviewer"},
    )
    assert suite_preflight_response.status_code == 200, suite_preflight_response.text
    suite_preflight = suite_preflight_response.json()
    assert suite_preflight["can_dispatch"] is True
    assert suite_preflight["runnable_count"] == 1
    assert suite_preflight["blocked_count"] == 0
    assert suite_preflight["specs"][0]["effective_env_id"] == "web_test_env"

    suite_update_response = client.put(
        "/api/v1/test-suites/SUITE-SMOKE-WEB-MOBILE-001",
        json={
            "spec_ids": ["XSPEC-BATCH-RUN-BDD", "XSPEC-BATCH-RUN-GENERATED"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert suite_update_response.status_code == 200, suite_update_response.text

    partial_preflight_response = client.post(
        "/api/v1/test-suites/SUITE-SMOKE-WEB-MOBILE-001/preflight",
        json={"dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor,reviewer"},
    )
    assert partial_preflight_response.status_code == 200, partial_preflight_response.text
    partial_preflight = partial_preflight_response.json()
    assert partial_preflight["can_dispatch"] is True
    assert partial_preflight["runnable_count"] == 1
    assert partial_preflight["blocked_count"] == 1
    assert "XSPEC-BATCH-RUN-GENERATED:status_generated_not_allowed" in partial_preflight["blockers"]

    suite_dispatch_response = client.post(
        "/api/v1/test-suites/SUITE-SMOKE-WEB-MOBILE-001/dispatch",
        json={"dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert suite_dispatch_response.status_code == 202, suite_dispatch_response.text
    suite_dispatch = suite_dispatch_response.json()
    assert suite_dispatch["created_count"] == 1
    assert suite_dispatch["runs"][0]["suite_id"] == "SUITE-SMOKE-WEB-MOBILE-001"

    suite_batches_response = client.get(
        "/api/v1/execution-batches?suite_id=SUITE-SMOKE-WEB-MOBILE-001",
        headers={"X-Actor": "user:qa_lead"},
    )
    assert suite_batches_response.status_code == 200, suite_batches_response.text
    suite_batches = suite_batches_response.json()
    assert suite_batches[0]["batch_id"] == suite_dispatch["batch_id"]
    assert suite_batches[0]["suite_id"] == "SUITE-SMOKE-WEB-MOBILE-001"

    ci_dispatch_response = client.post(
        "/api/v1/ci/integrations/CI-SMOKE-001/dispatch",
        json={"dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert ci_dispatch_response.status_code == 202, ci_dispatch_response.text
    ci_dispatch = ci_dispatch_response.json()
    assert ci_dispatch["created_count"] == 1
    assert ci_dispatch["runs"][0]["suite_id"] == "SUITE-SMOKE-WEB-MOBILE-001"


def test_execution_batch_cancel_retry_and_report_export(client):
    """覆盖执行batchcancel重试和reportexport场景，断言状态码、持久化结果和副作用符合预期。"""
    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-BATCH-OPS-001",
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-BATCH-OPS",
            "test_point_id": "TP-BATCH-OPS",
            "title": "普通用户登录成功",
            "scenario": "验证登录主流程。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
            "expected_results": ["进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-BATCH-OPS-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["batch-ops"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-BATCH-OPS-BDD",
            "functional_case_id": "FC-BATCH-OPS-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "batch-ops.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201

    compile_response = client.post(
        "/api/v1/executable-specs/XSPEC-BATCH-OPS-BDD/compile",
        json={"language": "zh-CN", "include_traceability_tags": True, "strict_assertions": True},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert compile_response.status_code == 200

    batch_response = client.post(
        "/api/v1/execution-runs/from-executable-specs",
        json={"spec_ids": ["XSPEC-BATCH-OPS-BDD"], "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert batch_response.status_code == 201
    batch = batch_response.json()
    run_id = batch["runs"][0]["run_id"]

    cancel_response = client.post(
        f"/api/v1/execution-batches/{batch['batch_id']}/cancel",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert cancel_response.status_code == 200
    cancelled = cancel_response.json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["run_details"][0]["run"]["run_id"] == run_id
    assert cancelled["run_details"][0]["run"]["status"] == "cancelled"
    cancelled_jobs_response = client.get(f"/api/v1/jobs?run_id={run_id}")
    assert cancelled_jobs_response.status_code == 200
    cancelled_job = cancelled_jobs_response.json()[0]
    assert cancelled_job["status"] == "cancelled"
    cancelled_job_audit_response = client.get(f"/api/v1/audit-events?resource_type=job_queue&resource_id={cancelled_job['job_id']}")
    assert cancelled_job_audit_response.status_code == 200
    cancelled_job_actions = {item["action"] for item in cancelled_job_audit_response.json()}
    assert {"job_queue_created", "job_queue_cancelled"}.issubset(cancelled_job_actions)
    after_cancel = client.get(f"/api/v1/execution-batches/{batch['batch_id']}")
    assert after_cancel.status_code == 200, after_cancel.text

    retry_response = client.post(
        f"/api/v1/execution-batches/{batch['batch_id']}/retry",
        json={"dispatch_worker": False, "retry_statuses": ["cancelled"]},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert retry_response.status_code == 202, retry_response.text
    retry = retry_response.json()
    assert retry["created_count"] == 1
    assert retry["runs"][0]["run_id"] != run_id
    assert retry["worker_command"] is None

    report_response = client.get(
        f"/api/v1/execution-batches/{retry['batch_id']}/report?format=json",
        headers={"X-Actor": "user:qa_lead"},
    )
    assert report_response.status_code == 200
    assert report_response.json()["batch_id"] == retry["batch_id"]


def test_execution_batch_cancel_requests_running_run(client, app):
    """覆盖执行batchcancelrequestsrunning运行场景，断言状态码、持久化结果和副作用符合预期。"""
    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-BATCH-CANCEL-RUNNING-001",
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-BATCH-CANCEL-RUNNING",
            "test_point_id": "TP-BATCH-CANCEL-RUNNING",
            "title": "普通用户登录成功",
            "scenario": "验证登录主流程。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
            "expected_results": ["进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-BATCH-CANCEL-RUNNING-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["batch-cancel-running"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-BATCH-CANCEL-RUNNING-BDD",
            "functional_case_id": "FC-BATCH-CANCEL-RUNNING-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "batch-cancel-running.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201

    compile_response = client.post(
        "/api/v1/executable-specs/XSPEC-BATCH-CANCEL-RUNNING-BDD/compile",
        json={"language": "zh-CN", "include_traceability_tags": True, "strict_assertions": True},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert compile_response.status_code == 200

    batch_response = client.post(
        "/api/v1/execution-runs/from-executable-specs",
        json={"spec_ids": ["XSPEC-BATCH-CANCEL-RUNNING-BDD"], "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert batch_response.status_code == 201
    batch = batch_response.json()
    run_id = batch["runs"][0]["run_id"]

    session_factory = app.state.session_factory
    with session_factory() as session:
        run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
        assert run is not None
        job = next(
            job
            for job in session.scalars(select(JobQueue).where(JobQueue.job_type == "execution_run_execute"))
            if (job.payload_json or {}).get("run_id") == run_id
        )
        run.status = ExecutionStatus.RUNNING
        run.metrics_json = {"job_id": job.job_id}
        job.status = "running"
        job.lock_owner = "pytest-worker"
        batch_model = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == batch["batch_id"]))
        assert batch_model is not None
        batch_model.status = "running"
        session.commit()

    cancel_response = client.post(
        f"/api/v1/execution-batches/{batch['batch_id']}/cancel",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert cancel_response.status_code == 200
    cancelled = cancel_response.json()
    assert cancelled["status"] == "cancel_requested"
    assert cancelled["summary"]["cancel_requested_run_ids"] == [run_id]
    cancellation_file = Path(cancelled["summary"]["cancellation_files"][0])
    assert cancellation_file.exists()

    with session_factory() as session:
        run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
        assert run is not None
        assert run.status == ExecutionStatus.RUNNING
        assert run.metrics_json["cancel_requested"] is True
        job = next(
            job
            for job in session.scalars(select(JobQueue).where(JobQueue.job_type == "execution_run_execute"))
            if (job.payload_json or {}).get("run_id") == run_id
        )
        assert job.status == "cancel_requested"


def test_hercules_cli_adapter_stops_on_cancellation_file(tmp_path):
    """覆盖HerculesCLI适配器停止oncancellationfile场景，断言状态码、持久化结果和副作用符合预期。"""
    script = tmp_path / "sleepy_hercules.py"
    script.write_text(
        "import time\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    cancellation_file = tmp_path / "control" / "cancel_requested.json"

    def request_cancel() -> None:
        """封装请求cancel测试请求，统一默认参数和覆盖项。"""
        time.sleep(0.2)
        cancellation_file.parent.mkdir(parents=True, exist_ok=True)
        cancellation_file.write_text("{\"cancel_requested\": true}\n", encoding="utf-8")

    thread = threading.Thread(target=request_cancel)
    thread.start()
    adapter = HerculesCliExecutionAdapter(
        Settings(
            artifact_root=str(tmp_path / "artifacts"),
            hercules_enabled=True,
            hercules_command=f"{sys.executable} {script}",
            hercules_timeout_seconds=10,
        )
    )
    result = adapter.execute(
        ExecutionAdapterRequest(
            run_id="RUN-HERCULES-CANCEL-001",
            trace_id="TRACE-HERCULES-CANCEL-001",
            case_id="TC-HERCULES-CANCEL-001",
            case_version=1,
            executor="hercules",
            env_id="web_test_env",
            data_bundle_ids=[],
            artifact_dir=tmp_path / "artifacts" / "execution-runs" / "RUN-HERCULES-CANCEL-001",
            payload={
                "feature_text": "Feature: cancellation\n  Scenario: cancel\n    Given a long running CLI\n",
                "cancellation_file": str(cancellation_file),
            },
        )
    )
    thread.join(timeout=1)

    assert result.status == ExecutionStatus.CANCELLED
    assert result.metrics["adapter_status"] == "cancelled"
    assert result.error_message == "Hercules CLI cancelled by execution control request"


def test_reconcile_stale_execution_worker_command(client, app):
    """覆盖reconcilestale执行后台命令场景，断言状态码、持久化结果和副作用符合预期。"""
    session_factory = app.state.session_factory
    locked_at = utcnow() - timedelta(hours=2)
    with session_factory() as session:
        running_run = ExecutionRun(
            run_id="RUN-STALE-RUNNING-001",
            trace_id="TRACE-STALE-RUNNING-001",
            executable_spec_id="XSPEC-STALE-RUNNING-001",
            functional_case_id="FC-STALE-RUNNING-001",
            functional_case_version=1,
            case_id="XSPEC-STALE-RUNNING-001",
            case_version=1,
            executor="hercules",
            env_id="web_test_env",
            data_bundle_ids_json=[],
            status=ExecutionStatus.RUNNING,
            failure_count=0,
            metrics_json={},
            artifacts_json={},
            started_at=locked_at,
        )
        cancel_run = ExecutionRun(
            run_id="RUN-STALE-CANCEL-001",
            trace_id="TRACE-STALE-CANCEL-001",
            executable_spec_id="XSPEC-STALE-CANCEL-001",
            functional_case_id="FC-STALE-CANCEL-001",
            functional_case_version=1,
            case_id="XSPEC-STALE-CANCEL-001",
            case_version=1,
            executor="hercules",
            env_id="web_test_env",
            data_bundle_ids_json=[],
            status=ExecutionStatus.RUNNING,
            failure_count=0,
            metrics_json={"cancel_requested": True},
            artifacts_json={},
            started_at=locked_at,
        )
        session.add_all([running_run, cancel_run])
        session.add_all(
            [
                JobQueue(
                    job_id="JOB-STALE-RUNNING-001",
                    job_type="execution_run_execute",
                    status="running",
                    priority=0,
                    payload_json={
                        "run_id": running_run.run_id,
                        "trace_id": running_run.trace_id,
                        "executor": "hercules",
                        "env_id": "web_test_env",
                    },
                    locked_at=locked_at,
                    lock_owner="stale-worker",
                    attempts=1,
                ),
                JobQueue(
                    job_id="JOB-STALE-CANCEL-001",
                    job_type="execution_run_execute",
                    status="cancel_requested",
                    priority=0,
                    payload_json={
                        "run_id": cancel_run.run_id,
                        "trace_id": cancel_run.trace_id,
                        "executor": "hercules",
                        "env_id": "web_test_env",
                    },
                    locked_at=locked_at,
                    lock_owner="stale-worker",
                    attempts=1,
                ),
            ]
        )
        session.commit()

    response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "reconcile_stale_executions",
            "worker_id": "pytest-stale-reaper",
            "max_jobs": 1,
            "payload": {"stale_after_seconds": 60, "limit": 20},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert response.status_code == 202, response.text
    command_id = response.json()["command_id"]

    command_response = client.get(f"/api/v1/jobs/worker-commands/{command_id}")
    assert command_response.status_code == 200
    command = command_response.json()
    assert command["status"] == "completed"
    assert command["result"]["reconciled_count"] == 2

    with session_factory() as session:
        running_run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == "RUN-STALE-RUNNING-001"))
        cancel_run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == "RUN-STALE-CANCEL-001"))
        assert running_run is not None
        assert cancel_run is not None
        assert running_run.status == ExecutionStatus.ERROR
        assert running_run.failure_count == 1
        assert running_run.metrics_json["stale_reconciled"] is True
        assert cancel_run.status == ExecutionStatus.CANCELLED
        assert cancel_run.failure_count == 0

        running_job = session.scalar(select(JobQueue).where(JobQueue.job_id == "JOB-STALE-RUNNING-001"))
        cancel_job = session.scalar(select(JobQueue).where(JobQueue.job_id == "JOB-STALE-CANCEL-001"))
        assert running_job is not None
        assert cancel_job is not None
        assert running_job.status == "failed"
        assert running_job.lock_owner is None
        assert cancel_job.status == "cancelled"
        assert cancel_job.lock_owner is None


class _ApiDirectHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        """支撑测试中的doget路径，提供稳定夹具或断言辅助。"""
        if self.path.startswith("/health"):
            body = json.dumps({"ok": True, "service": "api-direct"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        """支撑测试中的日志message路径，提供稳定夹具或断言辅助。"""
        return


def _start_api_direct_server() -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    """封装测试中的startAPI直连server辅助步骤，让用例只关注被验证行为。"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ApiDirectHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    return server, thread, base_url
