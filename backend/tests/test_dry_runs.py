from __future__ import annotations


def test_dry_run_request_crud_and_audit(client, test_case_payload):
    """覆盖dry-run请求CRUD和审计场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"], suggestion_type="bdd_update", dry_run_allowed=True)

    response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/dry-runs",
        json={
            "suggestion_id": suggestion["suggestion_id"],
            "run_id": run["run_id"],
            "case_id": "TC-LOGIN-001",
            "mode": "lint_only",
            "targets": ["BDD step"],
            "requires_approval_before_execute": False,
        },
        headers={"X-Actor": "agent:repair_advisor", "X-Actor-Roles": "repair_advisor"},
    )
    assert response.status_code == 201
    dry_run = response.json()
    assert dry_run["dry_run_id"].startswith("DR-")
    assert dry_run["status"] == "not_executed"
    assert dry_run["checks"] == []

    list_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/dry-runs")
    assert list_response.status_code == 200
    assert list_response.json()[0]["dry_run_id"] == dry_run["dry_run_id"]

    audit_response = client.get(f"/api/v1/audit-events?resource_type=dry_run&resource_id={dry_run['dry_run_id']}")
    assert audit_response.status_code == 200
    assert audit_response.json()[0]["action"] == "dry_run_requested"


def test_worker_command_generates_passed_dry_run(client, test_case_payload):
    """覆盖后台命令生成通过dry-run场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"], suggestion_type="bdd_update", dry_run_allowed=True)

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion["suggestion_id"]},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["dry_run_status"] == "passed"
    assert command["result"]["dry_run_next_action"] == "ready_for_approval"
    assert command["result"]["suggestion_id"] == suggestion["suggestion_id"]

    dry_runs = client.get(f"/api/v1/execution-runs/{run['run_id']}/dry-runs").json()
    assert dry_runs[0]["status"] == "passed"
    assert dry_runs[0]["next_action"] == "ready_for_approval"
    assert {check["name"] for check in dry_runs[0]["checks"]} == {
        "apply_to_temp_copy",
        "gherkin_lint",
        "compile_contract",
    }

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["status"] == "dry_run_ready"


def test_worker_command_blocks_dry_run_when_suggestion_is_not_auto_fixable(client, test_case_payload):
    """覆盖后台命令阻断dry-run当suggestionisnot自动fixable场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"], suggestion_type="no_auto_fix", dry_run_allowed=False)

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion["suggestion_id"]},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["dry_run_status"] == "blocked"
    assert command["result"]["dry_run_next_action"] == "human_review"

    dry_runs = client.get(f"/api/v1/execution-runs/{run['run_id']}/dry-runs").json()
    assert dry_runs[0]["status"] == "blocked"
    assert dry_runs[0]["checks"][0]["name"] == "auto_fix_policy"

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["status"] == "dry_run_failed"


def test_high_risk_dry_run_requires_approved_repair_suggestion(client, test_case_payload):
    """覆盖高风险dry-run要求approvedrepairsuggestion场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(
        client,
        run["run_id"],
        suggestion_type="bdd_update",
        dry_run_allowed=True,
        risk="high",
    )

    blocked_command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion["suggestion_id"]},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert blocked_command_response.status_code == 202
    blocked_command = client.get(f"/api/v1/jobs/worker-commands/{blocked_command_response.json()['command_id']}").json()
    assert blocked_command["result"]["dry_run_status"] == "blocked"
    blocked_dry_run = client.get(f"/api/v1/execution-runs/{run['run_id']}/dry-runs").json()[0]
    assert blocked_dry_run["checks"][0]["name"] == "risk_policy"

    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])

    approved_command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion["suggestion_id"]},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert approved_command_response.status_code == 202
    approved_command = client.get(f"/api/v1/jobs/worker-commands/{approved_command_response.json()['command_id']}").json()
    assert approved_command["result"]["dry_run_status"] == "passed"
    assert approved_command["result"]["dry_run_next_action"] == "ready_for_approval"


def test_worker_command_validates_test_env_execute_dry_run_after_approval(client, test_case_payload):
    """覆盖后台命令校验环境变量执行dry-run之后审批场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"], suggestion_type="bdd_update", dry_run_allowed=True)
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion["suggestion_id"], "mode": "test_env_execute"},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["dry_run_status"] == "passed"
    assert command["result"]["dry_run_next_action"] == "ready_for_approval"

    dry_run = client.get(f"/api/v1/execution-runs/{run['run_id']}/dry-runs").json()[0]
    assert dry_run["mode"] == "test_env_execute"
    assert dry_run["status"] == "passed"
    assert dry_run["next_action"] == "ready_for_approval"
    check_names = {check["name"] for check in dry_run["checks"]}
    assert {
        "apply_to_temp_copy",
        "gherkin_lint",
        "compile_contract",
        "test_environment",
        "mobile_execution_policy",
        "source_run_state",
        "data_bundle_readiness",
        "execution_adapter_plan",
    }.issubset(check_names)
    assert all(check["status"] == "passed" for check in dry_run["checks"])
    assert f"execution_run:{run['run_id']}" in dry_run["evidence_refs"]
    assert "env_profile:web_test_env" in dry_run["evidence_refs"]
    assert "data_bundle:normal_user_account" in dry_run["evidence_refs"]

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["status"] == "dry_run_ready"


def test_worker_command_blocks_test_env_execute_for_production_like_environment(client, test_case_payload):
    """覆盖后台命令阻断环境变量执行用于生产类似环境场景，断言状态码、持久化结果和副作用符合预期。"""
    _create_web_env_profile(
        client,
        env_id="prod_web_env",
        name="Production Web Env",
        base_url="https://prod.example.com",
        allow_production=True,
    )
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client, env_id="prod_web_env")
    suggestion = _create_repair_suggestion(client, run["run_id"], suggestion_type="bdd_update", dry_run_allowed=True)
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion["suggestion_id"], "mode": "test_env_execute"},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["dry_run_status"] == "blocked"
    assert command["result"]["dry_run_next_action"] == "human_review"

    dry_run = client.get(f"/api/v1/execution-runs/{run['run_id']}/dry-runs").json()[0]
    assert dry_run["status"] == "blocked"
    test_environment_check = next(check for check in dry_run["checks"] if check["name"] == "test_environment")
    assert test_environment_check["status"] == "blocked"


def _create_login_run(client, *, env_id: str = "web_test_env") -> dict:
    """准备创建login运行测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-LOGIN-001",
            "case_version": 1,
            "executor": "hercules",
            "env_id": env_id,
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 201
    return response.json()


def _create_web_env_profile(
    client,
    *,
    env_id: str,
    name: str,
    base_url: str,
    allow_production: bool = False,
) -> dict:
    """准备创建web环境变量配置档测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
        "/api/v1/env-profiles",
        json={
            "env_id": env_id,
            "name": name,
            "base_url": base_url,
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
            "secrets": {},
            "health_checks": [],
            "risk_policy": {
                "allow_write": True,
                "allow_delete": False,
                "allow_payment": False,
                "allow_production": allow_production,
                "requires_approval_for_security_scan": True,
                "sandbox_tenant_id": "restricted_agent",
            },
        },
        headers={"X-Actor": "user:platform_admin"},
    )
    assert response.status_code == 201
    return response.json()


def _create_repair_suggestion(client, run_id: str, *, suggestion_type: str, dry_run_allowed: bool, risk: str = "low") -> dict:
    """准备创建repairsuggestion测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
        f"/api/v1/execution-runs/{run_id}/repair-suggestions",
        json={
            "run_id": run_id,
            "case_id": "TC-LOGIN-001",
            "classification_id": None,
            "type": suggestion_type,
            "summary": "Dry-run test repair suggestion.",
            "proposed_changes": [
                {
                    "target": "BDD step",
                    "change": "Use a stable login button description.",
                    "reason": "The dry-run layer needs a concrete target.",
                }
            ],
            "risk": risk,
            "requires_review": True,
            "dry_run_allowed": dry_run_allowed,
            "status": "review_required",
        },
        headers={"X-Actor": "agent:repair_advisor", "X-Actor-Roles": "repair_advisor"},
    )
    assert response.status_code == 201
    return response.json()


def _approve_repair_suggestion(client, suggestion_id: str, run_id: str) -> None:
    """封装测试中的approverepairsuggestion辅助步骤，让用例只关注被验证行为。"""
    risk_response = client.post(
        "/api/v1/risk-evaluations",
        json={
            "trace_id": f"TRACE-APPROVE-{suggestion_id}",
            "requested_by": "user:qa_lead",
            "resource_type": "repair_suggestion",
            "resource_id": suggestion_id,
            "action": "approve_repair",
            "risk_flags": ["write_data"],
            "payload": {"suggestion_id": suggestion_id, "run_id": run_id},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,reviewer"},
    )
    assert risk_response.status_code == 201
    risk = risk_response.json()
    approval_response = client.post(
        "/api/v1/approval-requests",
        json={
            "trace_id": risk["trace_id"],
            "requested_by": "user:qa_lead",
            "resource_type": "repair_suggestion",
            "resource_id": suggestion_id,
            "action": "approve_repair",
            "risk_evaluation_id": risk["evaluation_id"],
            "required_role": "reviewer",
            "payload": {"suggestion_id": suggestion_id, "run_id": run_id},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,reviewer"},
    )
    assert approval_response.status_code == 201
    approval = approval_response.json()
    decision_response = client.post(
        f"/api/v1/approval-requests/{approval['approval_id']}/decisions",
        json={
            "decision": "approved",
            "decided_by": "user:qa_lead",
            "reason": "High-risk dry-run is approved for controlled validation.",
            "conditions": ["Use non-production environment"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer,executor"},
    )
    assert decision_response.status_code == 201
