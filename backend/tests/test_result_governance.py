from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.application import result_analysis
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, ExecutionRunArtifact


def test_assertion_reviews_and_failure_classifications_crud(client, test_case_payload):
    """覆盖assertionreviews和失败classificationsCRUD场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)

    assertion_payload = {
        "run_id": run["run_id"],
        "case_id": "TC-LOGIN-001",
        "status": "failed",
        "assertions": [
            {
                "assertion_id": "AS-LOGIN-001",
                "status": "failed",
                "expected": {"url_contains": "/home"},
                "actual": {"url": "https://test.example.com/login"},
                "evidence_refs": ["EV-RUN-001"],
                "llm_judged": False,
                "message": "URL did not contain /home after login action.",
            }
        ],
        "evidence_gaps": [],
    }
    assertion_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews",
        json=assertion_payload,
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer"},
    )
    assert assertion_response.status_code == 201
    assertion_review = assertion_response.json()
    assert assertion_review["review_id"].startswith("AREV-")
    assert assertion_review["status"] == "failed"
    assert assertion_review["assertions"][0]["assertion_id"] == "AS-LOGIN-001"

    assertion_list = client.get(f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews")
    assert assertion_list.status_code == 200
    assert assertion_list.json()[0]["review_id"] == assertion_review["review_id"]

    classification_payload = {
        "run_id": run["run_id"],
        "case_id": "TC-LOGIN-001",
        "primary_category": "locator_issue",
        "confidence": 0.82,
        "evidence_refs": ["EV-RUN-001", "EV-RUN-002"],
        "rationale": "Button text changed and locator no longer matches.",
        "requires_human_review": True,
    }
    classification_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/failure-classifications",
        json=classification_payload,
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer"},
    )
    assert classification_response.status_code == 201
    classification = classification_response.json()
    assert classification["classification_id"].startswith("FCLS-")
    assert classification["primary_category"] == "locator_issue"
    assert classification["confidence"] == 0.82

    classification_list = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications")
    assert classification_list.status_code == 200
    assert classification_list.json()[0]["classification_id"] == classification["classification_id"]

    assertion_audit = client.get(
        f"/api/v1/audit-events?resource_type=assertion_review&resource_id={assertion_review['review_id']}"
    )
    assert assertion_audit.status_code == 200
    assert assertion_audit.json()[0]["action"] == "assertion_review_created"

    classification_audit = client.get(
        f"/api/v1/audit-events?resource_type=failure_classification&resource_id={classification['classification_id']}"
    )
    assert classification_audit.status_code == 200
    assert classification_audit.json()[0]["action"] == "failure_classification_created"


def test_result_governance_rejects_bad_role_and_case_mismatch(client, test_case_payload):
    """覆盖结果治理拒绝非法角色和用例不匹配场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)

    payload = {
        "run_id": run["run_id"],
        "case_id": "TC-LOGIN-001",
        "status": "passed",
        "assertions": [
            {
                "assertion_id": "AS-LOGIN-001",
                "status": "passed",
                "expected": {"url_contains": "/home"},
                "actual": {"url": "https://test.example.com/home"},
                "evidence_refs": ["EV-RUN-001"],
                "llm_judged": False,
            }
        ],
        "evidence_gaps": [],
    }

    forbidden = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews",
        json=payload,
        headers={"X-Actor": "user:viewer", "X-Actor-Roles": "executor"},
    )
    assert forbidden.status_code == 403

    mismatch = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews",
        json={**payload, "case_id": "TC-OTHER-001"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer"},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["detail"] == "payload case_id does not match execution run case_id"


def test_worker_command_generates_passed_assertion_review_from_junit(client, app, test_case_payload):
    """覆盖后台命令生成通过assertion复核从JUnit场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    _complete_run_with_junit(app, run["run_id"], status_value="passed", junit_xml=_passed_junit(run["run_id"]))

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command_id = command_response.json()["command_id"]

    command = client.get(f"/api/v1/jobs/worker-commands/{command_id}").json()
    assert command["status"] == "completed"
    assert command["result"]["processed_runs"] == 1
    assert command["result"]["assertion_review_status"] == "passed"
    assert command["result"]["failure_classification_id"] is None

    reviews = client.get(f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews")
    assert reviews.status_code == 200
    assert reviews.json()[0]["status"] == "passed"
    assert reviews.json()[0]["assertions"][0]["assertion_id"] == "AS-LOGIN-001"

    classifications = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications")
    assert classifications.status_code == 200
    assert classifications.json() == []


def test_worker_command_generates_failure_classification_from_junit_failure(client, app, test_case_payload):
    """覆盖后台命令生成失败分类从JUnit失败场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    _complete_run_with_junit(
        app,
        run["run_id"],
        status_value="failed",
        junit_xml=_failed_junit(run["run_id"], "locator '#login-button' element not found"),
    )

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["assertion_review_status"] == "failed"
    assert command["result"]["failure_classification_category"] == "locator_issue"

    reviews = client.get(f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews").json()
    assert reviews[0]["status"] == "failed"
    assert "element not found" in reviews[0]["assertions"][0]["message"]

    classifications = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications").json()
    assert classifications[0]["primary_category"] == "locator_issue"
    assert classifications[0]["evidence_refs"]
    assert classifications[0]["requires_human_review"] is True


def test_result_governance_persists_failure_memory_and_quality_metrics(client, app, test_case_payload):
    """覆盖结果治理持久化失败记忆和quality指标场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    _complete_run_with_junit(
        app,
        run["run_id"],
        status_value="failed",
        junit_xml=_failed_junit(run["run_id"], "selector '#login-button' element not found"),
    )

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["failure_classification_category"] == "locator_issue"

    refreshed_run = client.get(f"/api/v1/execution-runs/{run['run_id']}").json()
    failure_memory = refreshed_run["metrics"]["failure_memory"]
    assert failure_memory["classification"]["primary_category"] == "locator_issue"
    assert failure_memory["verify_profile"]["name"] == "hercules"
    assert refreshed_run["harness"]["memory"]["failure_memory"]["classification"]["primary_category"] == "locator_issue"
    assert refreshed_run["harness"]["memory"]["failure_memory"]["next_action"]

    metrics_response = client.get(
        "/api/v1/observability/metrics",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor,qa_lead"},
    )
    assert metrics_response.status_code == 200
    counts = metrics_response.json()["counts"]
    assert counts["quality_failure_classifications_total"] >= 1
    assert counts["quality_runs_with_failure_memory"] >= 1

    memory_response = client.get(
        "/api/v1/observability/failure-memory",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor,qa_lead"},
    )
    assert memory_response.status_code == 200
    memory_index = memory_response.json()
    assert memory_index["total_runs_with_memory"] >= 1
    assert memory_index["pattern_count"] >= 1
    pattern = memory_index["patterns"][0]
    assert pattern["primary_category"] == "locator_issue"
    assert pattern["verify_profile_name"] == "hercules"
    assert run["run_id"] in pattern["affected_run_ids"]
    assert pattern["occurrences"][0]["run_id"] == run["run_id"]
    assert pattern["occurrences"][0]["junit"]["failure_messages"]

    followup_run = _create_login_run(client)
    related_memory = followup_run["harness"]["memory"]["related_failure_memory"]
    assert related_memory["case_id"] == run["case_id"]
    assert related_memory["executor"] == run["executor"]
    assert related_memory["occurrence_count"] >= 1
    assert related_memory["patterns"][0]["primary_category"] == "locator_issue"
    agents_file = Path(followup_run["harness"]["memory"]["agents_file"])
    assert "Related Failure Memory" in agents_file.read_text(encoding="utf-8")


def test_worker_command_uses_llm_failure_classification_when_available(client, app, monkeypatch, test_case_payload):
    """覆盖后台命令使用LLM失败分类当available场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    _complete_run_with_junit(
        app,
        run["run_id"],
        status_value="failed",
        junit_xml=_failed_junit(run["run_id"], "selector '#login-button' element not found"),
    )

    monkeypatch.setattr(app.state.settings, "hercules_llm_model_api_key", "secret", raising=False)
    monkeypatch.setattr(app.state.settings, "hercules_llm_model", "governance-test-model", raising=False)

    seen: dict[str, object] = {}

    def fake_llm(config, *, messages):
        """替换真实调用并返回可控的fakeLLM结果，用于覆盖成功或异常分支。"""
        seen["source"] = config.source
        seen["model"] = config.model
        seen["messages"] = messages
        return {
            "primary_category": "locator_issue",
            "confidence": 0.93,
            "rationale": "The button selector drifted and the failure is consistent with a locator change.",
            "requires_human_review": False,
            "evidence_refs": [],
        }

    monkeypatch.setattr(result_analysis, "call_openai_compatible_chat_completion_json", fake_llm)

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["failure_classification_category"] == "locator_issue"
    assert command["result"]["failure_classification_analysis_source"] == "hercules_llm"
    assert command["result"]["failure_classification_analysis_model"] == "governance-test-model"
    assert seen["source"] == "hercules_llm"
    assert seen["model"] == "governance-test-model"

    classifications = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications").json()
    assert classifications[0]["primary_category"] == "locator_issue"
    assert classifications[0]["analysis"]["mode"] == "llm"
    assert classifications[0]["analysis"]["source"] == "hercules_llm"
    assert classifications[0]["analysis"]["model"] == "governance-test-model"
    assert classifications[0]["requires_human_review"] is False


def test_worker_command_generates_inconclusive_review_when_junit_missing(client, app, test_case_payload):
    """覆盖后台命令生成无结论复核当JUnit缺失场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    _complete_run_without_artifacts(app, run["run_id"], status_value="error")

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["assertion_review_status"] == "inconclusive"
    assert command["result"]["failure_classification_category"] == "executor_issue"

    reviews = client.get(f"/api/v1/execution-runs/{run['run_id']}/assertion-reviews").json()
    assert reviews[0]["status"] == "inconclusive"
    assert any("missing evidence: junit_xml" in item for item in reviews[0]["evidence_gaps"])

    classifications = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications").json()
    assert classifications[0]["primary_category"] == "executor_issue"
    assert classifications[0]["evidence_refs"] == [f"run:{run['run_id']}"]


def test_worker_command_generates_test_case_issue_for_api_direct_contract_mismatch(client, app):
    """覆盖后台命令生成用例问题用于API直连契约不匹配场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json={
            "case_id": "TC-API-LOGIN-001",
            "version": 1,
            "requirement_id": "REQ-API-LOGIN-001",
            "test_point_id": "TP-API-LOGIN-001",
            "title": "API 登录成功",
            "description": "验证登录接口在正确凭据下返回成功响应。",
            "type": "api",
            "method": "blackbox",
            "priority": "P1",
            "automation_level": "api",
            "automation_candidate": True,
            "executor_hint": "api_direct",
            "preconditions": ["API 服务可访问"],
            "steps": ["POST /api/v1/login with valid credentials"],
            "expected_results": ["返回 200 和 token"],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "assertions": [
                {
                    "assertion_id": "AS-API-LOGIN-001",
                    "assertion_type": "http_status",
                    "target": "api",
                    "expected": {"status_code": 200},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "risk_level": "low",
            "risk_flags": ["read_only"],
            "review_status": "reviewed",
            "tags": ["api", "login"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    run = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-API-LOGIN-001",
            "case_version": 1,
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    ).json()

    _complete_run_with_junit(
        app,
        run["run_id"],
        status_value="failed",
        junit_xml=_failed_junit(run["run_id"], "HTTP 404 Not Found for /api/v1/login"),
    )

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["assertion_review_status"] == "failed"
    assert command["result"]["failure_classification_category"] == "test_case_issue"

    classifications = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications").json()
    assert classifications[0]["primary_category"] == "test_case_issue"

    repair_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "repair_suggestion",
            "worker_id": "pytest-repair-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert repair_response.status_code == 202
    repair_command = client.get(f"/api/v1/jobs/worker-commands/{repair_response.json()['command_id']}").json()
    assert repair_command["status"] == "completed"
    assert repair_command["result"]["repair_suggestion_type"] == "bdd_update"

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["type"] == "bdd_update"
    assert suggestions[0]["classification_id"] == classifications[0]["classification_id"]


def test_worker_command_generates_executor_issue_for_unit_runner_import_failure(client, app):
    """覆盖后台命令生成执行器问题用于单元测试执行器导入失败场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json={
            "case_id": "TC-UNIT-IMPORT-001",
            "version": 1,
            "requirement_id": "REQ-UNIT-IMPORT-001",
            "test_point_id": "TP-UNIT-IMPORT-001",
            "title": "单元测试导入失败识别",
            "description": "验证单元执行器对导入失败的分类。",
            "type": "unit",
            "method": "whitebox",
            "priority": "P1",
            "automation_level": "unit",
            "automation_candidate": True,
            "executor_hint": "unit_runner",
            "preconditions": ["单元测试目标模块可导入"],
            "steps": ["Run unit test suite"],
            "expected_results": ["所有单元测试通过"],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "assertions": [
                {
                    "assertion_id": "AS-UNIT-IMPORT-001",
                    "assertion_type": "module_import",
                    "target": "unit",
                    "expected": {"importable": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "risk_level": "low",
            "risk_flags": ["read_only"],
            "review_status": "reviewed",
            "tags": ["unit"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    run = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-UNIT-IMPORT-001",
            "case_version": 1,
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    ).json()

    _complete_run_with_junit(
        app,
        run["run_id"],
        status_value="failed",
        junit_xml=_failed_junit(run["run_id"], "ModuleNotFoundError: No module named 'pytest_mock'"),
    )

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "result_governance",
            "worker_id": "pytest-governance-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["failure_classification_category"] == "executor_issue"

    classifications = client.get(f"/api/v1/execution-runs/{run['run_id']}/failure-classifications").json()
    assert classifications[0]["primary_category"] == "executor_issue"


def _create_login_run(client) -> dict:
    """准备创建login运行测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-LOGIN-001",
            "case_version": 1,
            "executor": "hercules",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 201
    return response.json()


def _complete_run_with_junit(app, run_id: str, *, status_value: str, junit_xml: str) -> None:
    """封装测试中的complete运行带有JUnit辅助步骤，让用例只关注被验证行为。"""
    artifact_dir = Path(app.state.settings.artifact_root) / "pytest-governance" / run_id
    artifact_dir.mkdir(parents=True, exist_ok=True)
    junit_path = artifact_dir / "junit.xml"
    screenshot_path = artifact_dir / "final.txt"
    junit_path.write_text(junit_xml, encoding="utf-8")
    screenshot_path.write_text("screenshot evidence placeholder\n", encoding="utf-8")
    with app.state.session_factory() as session:
        run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
        assert run is not None
        run.status = status_value
        run.failure_count = 1 if status_value == "failed" else 0
        run.finished_at = utcnow()
        session.add(
            ExecutionRunArtifact(
                run_id=run_id,
                artifact_type="junit_xml",
                path=str(junit_path),
                hash="sha256:pytest-junit",
                metadata_json={"generated_by": "pytest"},
            )
        )
        session.add(
            ExecutionRunArtifact(
                run_id=run_id,
                artifact_type="screenshot",
                path=str(screenshot_path),
                hash="sha256:pytest-screenshot",
                metadata_json={"generated_by": "pytest"},
            )
        )
        session.commit()


def _complete_run_without_artifacts(app, run_id: str, *, status_value: str) -> None:
    """封装测试中的complete运行无产物辅助步骤，让用例只关注被验证行为。"""
    with app.state.session_factory() as session:
        run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
        assert run is not None
        run.status = status_value
        run.failure_count = 1
        run.finished_at = utcnow()
        session.commit()


def _passed_junit(run_id: str) -> str:
    """封装测试中的通过JUnit辅助步骤，让用例只关注被验证行为。"""
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        f"<testsuite name=\"{run_id}\" tests=\"1\" failures=\"0\" errors=\"0\" skipped=\"0\">\n"
        "  <testcase classname=\"hercules\" name=\"TC-LOGIN-001\" />\n"
        "</testsuite>\n"
    )


def _failed_junit(run_id: str, message: str) -> str:
    """封装测试中的失败JUnit辅助步骤，让用例只关注被验证行为。"""
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        f"<testsuite name=\"{run_id}\" tests=\"1\" failures=\"1\" errors=\"0\" skipped=\"0\">\n"
        "  <testcase classname=\"hercules\" name=\"TC-LOGIN-001\">\n"
        f"    <failure message=\"{message}\" />\n"
        "  </testcase>\n"
        "</testsuite>\n"
    )
