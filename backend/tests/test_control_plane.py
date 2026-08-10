from __future__ import annotations


def test_health_and_readiness(client):
    """覆盖health和readiness场景，断言状态码、持久化结果和副作用符合预期。"""
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ok"


def test_test_case_create_compile_and_audit(client, test_case_payload):
    """覆盖用例创建compile和审计场景，断言状态码、持久化结果和副作用符合预期。"""
    create_response = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_response.status_code == 201
    assert create_response.json()["case_id"] == "TC-LOGIN-001"

    get_response = client.get("/api/v1/test-cases/TC-LOGIN-001")
    assert get_response.status_code == 200
    assert get_response.json()["review_status"] == "reviewed"

    list_response = client.get("/api/v1/test-cases?type=ui&executor_hint=hercules")
    assert list_response.status_code == 200
    assert any(item["case_id"] == "TC-LOGIN-001" for item in list_response.json())

    compile_response = client.post(
        "/api/v1/test-cases/TC-LOGIN-001/compile",
        json={
            "version": 1,
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "language": "zh-CN",
            "include_traceability_tags": True,
            "strict_assertions": True,
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert compile_response.status_code == 200
    payload = compile_response.json()
    assert payload["status"] == "compiled"
    assert "@case_id=TC-LOGIN-001" in payload["feature_text"]
    assert "Feature: 已注册用户使用正确账号密码登录成功" in payload["feature_text"]

    audit_response = client.get("/api/v1/audit-events")
    assert audit_response.status_code == 200
    assert len(audit_response.json()) >= 2


def test_risk_approval_flow(client):
    """覆盖风险审批流程场景，断言状态码、持久化结果和副作用符合预期。"""
    risk_response = client.post(
        "/api/v1/risk-evaluations",
        json={
            "trace_id": "TRACE-20260609-0005",
            "requested_by": "agent:repair_advisor",
            "resource_type": "repair_suggestion",
            "resource_id": "RS-RUN-20260609-0002-001",
            "action": "approve_repair",
            "risk_flags": ["write_data"],
            "payload": {"suggestion_id": "RS-RUN-20260609-0002-001"},
        },
        headers={"X-Actor": "agent:repair_advisor"},
    )
    assert risk_response.status_code == 201
    risk = risk_response.json()
    assert risk["decision"] == "require_approval"
    risk_list_response = client.get("/api/v1/risk-evaluations?decision=require_approval&resource_type=repair_suggestion")
    assert risk_list_response.status_code == 200
    assert any(item["evaluation_id"] == risk["evaluation_id"] for item in risk_list_response.json())

    approval_response = client.post(
        "/api/v1/approval-requests",
        json={
            "trace_id": "TRACE-20260609-0005",
            "requested_by": "agent:repair_advisor",
            "resource_type": "repair_suggestion",
            "resource_id": "RS-RUN-20260609-0002-001",
            "action": "approve_repair",
            "risk_evaluation_id": risk["evaluation_id"],
            "required_role": "reviewer",
            "expires_at": "2026-06-10T10:20:00+08:00",
            "payload": {"suggestion_id": "RS-RUN-20260609-0002-001"},
        },
        headers={"X-Actor": "agent:repair_advisor"},
    )
    assert approval_response.status_code == 201
    approval = approval_response.json()
    assert approval["status"] == "requested"
    approval_list_response = client.get("/api/v1/approval-requests?status=requested&required_role=reviewer")
    assert approval_list_response.status_code == 200
    assert any(item["approval_id"] == approval["approval_id"] for item in approval_list_response.json())
    approval_detail_response = client.get(f"/api/v1/approval-requests/{approval['approval_id']}")
    assert approval_detail_response.status_code == 200
    assert approval_detail_response.json()["approval_id"] == approval["approval_id"]

    decision_response = client.post(
        f"/api/v1/approval-requests/{approval['approval_id']}/decisions",
        json={
            "decision": "approved",
            "decided_by": "user:qa_lead",
            "reason": "Dry-run is lint-only and scoped to a wording change.",
            "conditions": ["Run lint-only dry-run before update"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer,executor"},
    )
    assert decision_response.status_code == 201
    assert decision_response.json()["decision"] == "approved"
    decided_approval_response = client.get(f"/api/v1/approval-requests/{approval['approval_id']}")
    assert decided_approval_response.status_code == 200
    assert decided_approval_response.json()["status"] == "approved"


def test_execution_routing_and_ci_integration(client):
    """覆盖执行routing和CIintegration场景，断言状态码、持久化结果和副作用符合预期。"""
    create_response = client.post(
        "/api/v1/test-cases",
        json={
            "case_id": "TC-MOBILE-LOGIN-001",
            "version": 1,
            "requirement_id": "REQ-MOBILE-001",
            "test_point_id": "TP-MOBILE-001",
            "title": "移动端登录",
            "type": "mobile_native",
            "method": "blackbox",
            "priority": "P1",
            "automation_level": "e2e",
            "automation_candidate": True,
            "executor_hint": "appium",
            "preconditions": ["App 已安装"],
            "steps": ["打开 App", "输入账号密码", "点击登录"],
            "expected_results": ["进入首页"],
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
            "case_id": "TC-MOBILE-LOGIN-001",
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
    assert run["status"] == "queued"
    assert run["metrics"]["route_id"]
    assert run["harness"]["state"]["task_status"] == "planned"
    assert run["harness"]["trace"]["event_count"] == 1

    runs_response = client.get("/api/v1/execution-runs?status=queued&executor=appium")
    assert runs_response.status_code == 200
    assert any(item["run_id"] == run["run_id"] for item in runs_response.json())

    jobs_response = client.get(f"/api/v1/jobs?run_id={run['run_id']}")
    assert jobs_response.status_code == 200
    jobs = jobs_response.json()
    assert len(jobs) == 1
    assert jobs[0]["run_id"] == run["run_id"]
    assert jobs[0]["status"] == "queued"
    assert jobs[0]["executor"] == "appium"

    route_response = client.get(f"/api/v1/executor-route-decisions/{run['metrics']['route_id']}")
    assert route_response.status_code == 200
    assert route_response.json()["selected_executor"] == "appium"

    artifacts_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/artifacts")
    assert artifacts_response.status_code == 200
    assert artifacts_response.json() == []

    ci_response = client.get("/api/v1/ci/integrations")
    assert ci_response.status_code == 200
    assert ci_response.json()[0]["integration_id"] == "CI-SMOKE-001"

    suite_response = client.post(
        "/api/v1/test-suites",
        json={
            "suite_id": "SUITE-REGRESSION",
            "name": "Regression suite",
            "description": "suite used by CI integration CRUD",
            "status": "active",
            "owner": "qa-platform",
            "spec_ids": [],
            "default_env_id": "web_test_env",
            "default_data_bundle_ids": ["normal_user_account"],
            "tags": ["ci"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert suite_response.status_code == 201, suite_response.text

    create_ci_response = client.post(
        "/api/v1/ci/integrations",
        json={
            "integration_id": "CI-REGRESSION-001",
            "provider": "github_actions",
            "trigger": "manual_dispatch",
            "suite_id": "SUITE-REGRESSION",
            "gates": {"block_on_failure": True, "allow_skipped_specs": False},
            "reporting": {"junit_artifact": True, "html_report": False},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert create_ci_response.status_code == 201, create_ci_response.text
    assert create_ci_response.json()["integration_id"] == "CI-REGRESSION-001"

    update_ci_response = client.put(
        "/api/v1/ci/integrations/CI-REGRESSION-001",
        json={"reporting": {"junit_artifact": True, "html_report": True}},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert update_ci_response.status_code == 200, update_ci_response.text
    assert update_ci_response.json()["reporting"]["html_report"] is True

    delete_ci_response = client.delete(
        "/api/v1/ci/integrations/CI-REGRESSION-001",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert delete_ci_response.status_code == 200
    assert delete_ci_response.json()["integration_id"] == "CI-REGRESSION-001"
