from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from ai_test_platform.api.auth import ActorContext
from ai_test_platform.api.schemas import WorkerCommandCreate
from ai_test_platform.application import result_analysis
from ai_test_platform.application import services
from ai_test_platform.application.code_repair import MergeRecord, PullRequestStatusRecord
from ai_test_platform.infrastructure.db.models.code import CodeRepairChange, CodeRepository
from ai_test_platform.infrastructure.db.models.execution import ExecutionBatch, ExecutionRun, WorkerCommand
from ai_test_platform.workers.execution import (
    enqueue_scheduled_code_repair_status_sync,
    process_pending_worker_commands_once,
)


def test_repair_suggestions_crud_and_audit(client, test_case_payload):
    """覆盖repairsuggestionsCRUD和审计场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    classification = _create_failure_classification(client, run["run_id"], category="locator_issue")

    payload = {
        "run_id": run["run_id"],
        "case_id": "TC-LOGIN-001",
        "classification_id": classification["classification_id"],
        "type": "bdd_update",
        "summary": "将登录按钮描述改为稳定业务含义。",
        "proposed_changes": [
            {
                "target": "BDD step",
                "change": "Use the login button with stable business label.",
                "reason": "Failure classification indicates locator drift.",
            }
        ],
        "risk": "low",
        "requires_review": True,
        "dry_run_allowed": True,
        "status": "review_required",
    }
    response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions",
        json=payload,
        headers={"X-Actor": "agent:repair_advisor", "X-Actor-Roles": "repair_advisor"},
    )
    assert response.status_code == 201
    suggestion = response.json()
    assert suggestion["suggestion_id"].startswith("RS-")
    assert suggestion["classification_id"] == classification["classification_id"]
    assert suggestion["type"] == "bdd_update"
    assert suggestion["dry_run_allowed"] is True

    list_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions")
    assert list_response.status_code == 200
    assert list_response.json()[0]["suggestion_id"] == suggestion["suggestion_id"]

    audit_response = client.get(
        f"/api/v1/audit-events?resource_type=repair_suggestion&resource_id={suggestion['suggestion_id']}"
    )
    assert audit_response.status_code == 200
    assert audit_response.json()[0]["action"] == "repair_suggestion_created"


def test_worker_command_generates_repair_suggestion_from_failure_classification(client, test_case_payload):
    """覆盖后台命令生成repairsuggestion从失败分类场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    classification = _create_failure_classification(client, run["run_id"], category="locator_issue")

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "repair_suggestion",
            "worker_id": "pytest-repair-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["repair_suggestion_type"] == "bdd_update"
    assert command["result"]["repair_suggestion_risk"] == "low"
    assert command["result"]["repair_suggestion_dry_run_allowed"] is True
    assert command["result"]["source_classification_id"] == classification["classification_id"]

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["type"] == "bdd_update"
    assert suggestions[0]["classification_id"] == classification["classification_id"]
    assert suggestions[0]["requires_review"] is True


def test_worker_command_uses_llm_repair_suggestion_when_available(client, test_case_payload, app, monkeypatch):
    """覆盖后台命令使用LLMrepairsuggestion当available场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    classification = _create_failure_classification(client, run["run_id"], category="locator_issue")

    monkeypatch.setattr(app.state.settings, "hercules_llm_model_api_key", "secret", raising=False)
    monkeypatch.setattr(app.state.settings, "hercules_llm_model", "repair-test-model", raising=False)

    seen: dict[str, object] = {}

    def fake_llm(config, *, messages):
        """替换真实调用并返回可控的fakeLLM结果，用于覆盖成功或异常分支。"""
        seen["source"] = config.source
        seen["model"] = config.model
        seen["messages"] = messages
        return {
            "type": "bdd_update",
            "summary": "LLM suggests replacing the brittle selector with a stable login label.",
            "proposed_changes": [
                {
                    "target": "BDD step",
                    "change": "Use the login button by stable accessibility label.",
                    "reason": "The failing run points to selector drift rather than business logic.",
                }
            ],
            "risk": "low",
            "dry_run_allowed": True,
            "requires_review": True,
            "confidence": 0.92,
            "rationale": "The evidence supports a locator drift fix.",
        }

    monkeypatch.setattr(result_analysis, "call_openai_compatible_chat_completion_json", fake_llm)

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "repair_suggestion",
            "worker_id": "pytest-repair-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["repair_suggestion_type"] == "bdd_update"
    assert command["result"]["repair_suggestion_analysis_source"] == "hercules_llm"
    assert command["result"]["repair_suggestion_analysis_model"] == "repair-test-model"
    assert seen["source"] == "hercules_llm"
    assert seen["model"] == "repair-test-model"

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["type"] == "bdd_update"
    assert suggestions[0]["classification_id"] == classification["classification_id"]
    assert suggestions[0]["analysis"]["mode"] == "llm"
    assert suggestions[0]["analysis"]["source"] == "hercules_llm"
    assert suggestions[0]["analysis"]["model"] == "repair-test-model"
    assert suggestions[0]["summary"] == "LLM suggests replacing the brittle selector with a stable login label."


def test_worker_command_generates_no_auto_fix_without_classification(client, test_case_payload):
    """覆盖后台命令生成无自动fix无分类场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "repair_suggestion",
            "worker_id": "pytest-repair-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["repair_suggestion_type"] == "no_auto_fix"
    assert command["result"]["source_classification_id"] is None

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["type"] == "no_auto_fix"
    assert suggestions[0]["dry_run_allowed"] is False


def test_approval_decision_updates_repair_suggestion_status(client, test_case_payload):
    """覆盖审批decision更新repairsuggestion状态场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    classification = _create_failure_classification(client, run["run_id"], category="locator_issue")

    suggestion_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions",
        json={
            "run_id": run["run_id"],
            "case_id": "TC-LOGIN-001",
            "classification_id": classification["classification_id"],
            "type": "bdd_update",
            "summary": "Update brittle login wording.",
            "proposed_changes": [{"target": "BDD step", "change": "Use stable business wording."}],
            "risk": "low",
            "requires_review": True,
            "dry_run_allowed": True,
            "status": "review_required",
        },
        headers={"X-Actor": "agent:repair_advisor", "X-Actor-Roles": "repair_advisor"},
    )
    assert suggestion_response.status_code == 201
    suggestion = suggestion_response.json()

    risk_response = client.post(
        "/api/v1/risk-evaluations",
        json={
            "trace_id": "TRACE-REPAIR-APPROVAL-001",
            "requested_by": "user:frontend_operator",
            "resource_type": "repair_suggestion",
            "resource_id": suggestion["suggestion_id"],
            "action": "approve_repair",
            "risk_flags": ["write_data"],
            "payload": {"suggestion_id": suggestion["suggestion_id"], "run_id": run["run_id"]},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,reviewer"},
    )
    assert risk_response.status_code == 201
    risk = risk_response.json()

    approval_response = client.post(
        "/api/v1/approval-requests",
        json={
            "trace_id": risk["trace_id"],
            "requested_by": "user:frontend_operator",
            "resource_type": "repair_suggestion",
            "resource_id": suggestion["suggestion_id"],
            "action": "approve_repair",
            "risk_evaluation_id": risk["evaluation_id"],
            "required_role": "reviewer",
            "payload": {"suggestion_id": suggestion["suggestion_id"], "run_id": run["run_id"]},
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
            "reason": "Dry-run scope is limited and proposal is low risk.",
            "conditions": ["Keep audit trail"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer,executor"},
    )
    assert decision_response.status_code == 201

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["suggestion_id"] == suggestion["suggestion_id"]
    assert suggestions[0]["status"] == "approved"

    audit_response = client.get(
        f"/api/v1/audit-events?resource_type=repair_suggestion&resource_id={suggestion['suggestion_id']}"
    )
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert {"approval_decision_recorded", "repair_suggestion_approved"}.issubset(actions)


def test_apply_repair_suggestion_requires_approval_and_latest_passed_dry_run(client, test_case_payload):
    """覆盖applyrepairsuggestion要求审批和最新通过dry-run场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"])

    missing_approval_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={"suggestion_id": suggestion["suggestion_id"]},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert missing_approval_response.status_code == 409
    assert "approval" in missing_approval_response.json()["detail"]

    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])
    missing_dry_run_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={"suggestion_id": suggestion["suggestion_id"]},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert missing_dry_run_response.status_code == 409
    assert "dry-run" in missing_dry_run_response.json()["detail"]


def test_apply_repair_suggestion_creates_worker_command_and_audit(client, test_case_payload):
    """覆盖applyrepairsuggestion创建后台命令和审计场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"])
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])
    dry_run_command = _run_dry_run_command(client, run["run_id"], suggestion["suggestion_id"])
    assert dry_run_command["result"]["dry_run_status"] == "passed"

    response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={
            "suggestion_id": suggestion["suggestion_id"],
            "worker_id": "pytest-apply-worker",
            "payload": {"source": "pytest"},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["command_type"] == "apply_repair_suggestion"
    assert command["result"]["apply_status"] == "validated"
    assert command["result"]["application_status"] == "patch_previewed"
    assert command["result"]["applied"] is False
    assert command["result"]["repair_application_id"].startswith("RAPP-")
    assert command["result"]["repair_suggestion_id"] == suggestion["suggestion_id"]

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions[0]["status"] == "dry_run_ready"

    applications_response = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications?suggestion_id={suggestion['suggestion_id']}"
    )
    assert applications_response.status_code == 200
    applications = applications_response.json()
    assert applications[0]["application_id"] == command["result"]["repair_application_id"]
    assert applications[0]["suggestion_id"] == suggestion["suggestion_id"]
    assert applications[0]["approval_id"] == command["result"]["approval_id"]
    assert applications[0]["dry_run_id"] == command["result"]["dry_run_id"]
    assert applications[0]["status"] == "patch_previewed"
    assert applications[0]["applied"] is False
    assert applications[0]["patch_preview"][0]["operation"] == "preview"
    assert applications[0]["patch_preview"][0]["applicability"] == "executable_spec_patch_preview"
    assert f"repair_suggestion:{suggestion['suggestion_id']}" in applications[0]["evidence_refs"]

    audit_response = client.get(
        f"/api/v1/audit-events?resource_type=repair_suggestion&resource_id={suggestion['suggestion_id']}"
    )
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert {"repair_suggestion_apply_requested", "repair_suggestion_apply_validated"}.issubset(actions)

    application_audit_response = client.get(
        f"/api/v1/audit-events?resource_type=repair_application&resource_id={applications[0]['application_id']}"
    )
    assert application_audit_response.status_code == 200
    assert application_audit_response.json()[0]["action"] == "repair_application_patch_previewed"


def test_repair_application_creates_executable_spec_draft(client):
    """覆盖repair申请创建可执行规格草稿场景，断言状态码、持久化结果和副作用符合预期。"""
    run = _create_executable_spec_run(client)
    suggestion = _create_repair_suggestion_for_case(client, run["run_id"], run["case_id"])
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])
    dry_run_command = _run_dry_run_command(client, run["run_id"], suggestion["suggestion_id"])
    assert dry_run_command["result"]["dry_run_status"] == "passed"

    apply_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={"suggestion_id": suggestion["suggestion_id"], "worker_id": "pytest-apply-worker"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert apply_response.status_code == 202
    command = client.get(f"/api/v1/jobs/worker-commands/{apply_response.json()['command_id']}").json()
    application_id = command["result"]["repair_application_id"]

    draft_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/draft-executable-spec",
        json={"spec_id": "XSPEC-REPAIR-DRAFT-001", "status": "draft"},
        headers={"X-Actor": "user:reviewer", "X-Actor-Roles": "reviewer"},
    )
    assert draft_response.status_code == 201
    result = draft_response.json()
    assert result["application"]["status"] == "draft_created"
    assert result["application"]["result"]["draft_spec_id"] == "XSPEC-REPAIR-DRAFT-001"
    assert result["executable_spec"]["spec_id"] == "XSPEC-REPAIR-DRAFT-001"
    assert result["executable_spec"]["status"] == "draft"
    assert result["executable_spec"]["functional_case_id"] == run["functional_case_id"]
    assert result["executable_spec"]["compiled_artifact"]["source_spec_id"] == run["executable_spec_id"]
    assert result["executable_spec"]["compiled_artifact"]["repair_application_id"] == application_id
    assert result["executable_spec"]["compiled_artifact"]["requires_compile"] is True

    validate_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/validate-draft",
        json={"language": "zh-CN", "create_run": True, "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert validate_response.status_code == 200
    validation = validate_response.json()
    assert validation["application"]["status"] == "validated"
    assert validation["application"]["result"]["draft_spec_id"] == "XSPEC-REPAIR-DRAFT-001"
    assert validation["application"]["result"]["draft_validation_status"] == "compiled"
    assert validation["compile_result"]["status"] == "compiled"
    assert validation["compile_result"]["executable_spec_id"] == "XSPEC-REPAIR-DRAFT-001"
    assert validation["execution_batch"]["created_count"] == 1
    assert validation["execution_batch"]["runs"][0]["executable_spec_id"] == "XSPEC-REPAIR-DRAFT-001"

    duplicate_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/draft-executable-spec",
        json={"spec_id": "XSPEC-REPAIR-DRAFT-002"},
        headers={"X-Actor": "user:reviewer", "X-Actor-Roles": "reviewer"},
    )
    assert duplicate_response.status_code == 409

    audit_response = client.get(f"/api/v1/audit-events?resource_type=repair_application&resource_id={application_id}")
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert {"repair_application_draft_spec_created", "repair_application_draft_validated"}.issubset(actions)


def test_repair_application_code_change_preview_worker(client, tmp_path):
    """覆盖repair申请code变更预览后台场景，断言状态码、持久化结果和副作用符合预期。"""
    run = _create_executable_spec_run(client)
    suggestion = _create_repair_suggestion_for_case(client, run["run_id"], run["case_id"])
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])
    dry_run_command = _run_dry_run_command(client, run["run_id"], suggestion["suggestion_id"])
    assert dry_run_command["result"]["dry_run_status"] == "passed"

    apply_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={"suggestion_id": suggestion["suggestion_id"], "worker_id": "pytest-apply-worker"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert apply_response.status_code == 202
    apply_command = client.get(f"/api/v1/jobs/worker-commands/{apply_response.json()['command_id']}").json()
    application_id = apply_command["result"]["repair_application_id"]

    repo_path = tmp_path / "target-product"
    repo_path.mkdir()
    (repo_path / ".git").mkdir()
    create_repo_response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": "REPO-LOCAL-REPAIR-001",
            "name": "Local repair target",
            "provider": "local",
            "default_branch": "main",
            "local_path": str(repo_path),
            "status": "active",
            "metadata": {"purpose": "pytest"},
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert create_repo_response.status_code == 201, create_repo_response.text
    assert create_repo_response.json()["auth_secret_ref"] is None

    code_change_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes",
        json={
            "repo_id": "REPO-LOCAL-REPAIR-001",
            "worker_id": "pytest-code-repair-worker",
            "dispatch_worker": True,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert code_change_response.status_code == 202, code_change_response.text
    code_change_result = code_change_response.json()
    change_id = code_change_result["code_change"]["change_id"]
    worker_command_id = code_change_result["worker_command"]["command_id"]

    command = client.get(f"/api/v1/jobs/worker-commands/{worker_command_id}").json()
    assert command["status"] == "completed"
    assert command["command_type"] == "apply_code_repair"
    assert command["result"]["code_change_id"] == change_id
    assert command["result"]["code_change_status"] == "previewed"
    assert command["result"]["preview_only"] is True

    detail_response = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}"
    )
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["status"] == "previewed"
    assert detail["repo_id"] == "REPO-LOCAL-REPAIR-001"
    assert detail["branch_name"].startswith("ai-repair/")
    assert detail["validation"]["status"] == "passed"
    assert detail["changed_files"][0]["path"] == "AI_REPAIR_PREVIEW.md"
    assert detail["changed_files"][0]["preview_only"] is True
    assert Path(detail["diff_path"]).exists()
    assert "AI Repair Preview" in Path(detail["diff_path"]).read_text(encoding="utf-8")

    list_response = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes"
    )
    assert list_response.status_code == 200
    assert list_response.json()[0]["change_id"] == change_id

    audit_response = client.get(f"/api/v1/audit-events?resource_type=code_repair_change&resource_id={change_id}")
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert {"code_repair_change_requested", "code_repair_change_previewed"}.issubset(actions)


def test_code_repair_worktree_pr_regression_and_merge_flow(client, app, tmp_path):
    """覆盖coderepair工作树PR回归和合并流程场景，断言状态码、持久化结果和副作用符合预期。"""
    run = _create_executable_spec_run(client)
    suggestion = _create_repair_suggestion_for_case(client, run["run_id"], run["case_id"])
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])
    dry_run_command = _run_dry_run_command(client, run["run_id"], suggestion["suggestion_id"])
    assert dry_run_command["result"]["dry_run_status"] == "passed"

    apply_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={"suggestion_id": suggestion["suggestion_id"], "worker_id": "pytest-apply-worker"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert apply_response.status_code == 202
    apply_command = client.get(f"/api/v1/jobs/worker-commands/{apply_response.json()['command_id']}").json()
    application_id = apply_command["result"]["repair_application_id"]

    repo_path = tmp_path / "target-product-code"
    source_file = repo_path / "src" / "app.py"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("def label():\n    return 'old login copy'\n", encoding="utf-8")

    create_repo_response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": "REPO-WORKTREE-REPAIR-001",
            "name": "Local worktree repair target",
            "provider": "local",
            "default_branch": "main",
            "local_path": str(repo_path),
            "status": "active",
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert create_repo_response.status_code == 201, create_repo_response.text

    code_change_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes",
        json={
            "repo_id": "REPO-WORKTREE-REPAIR-001",
            "worker_id": "pytest-code-repair-worker",
            "dispatch_worker": True,
            "payload": {
                "patch": [
                    {
                        "operation": "replace_text",
                        "file_path": "src/app.py",
                        "find": "old login copy",
                        "replace": "stable login copy",
                    }
                ]
            },
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert code_change_response.status_code == 202, code_change_response.text
    change_id = code_change_response.json()["code_change"]["change_id"]
    worker_command_id = code_change_response.json()["worker_command"]["command_id"]
    command = client.get(f"/api/v1/jobs/worker-commands/{worker_command_id}").json()
    assert command["status"] == "completed"
    assert command["result"]["code_change_status"] == "worktree_applied"

    detail = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}"
    ).json()
    assert detail["status"] == "worktree_applied"
    assert detail["validation"]["worktree_applied"] is True
    assert detail["changed_files"][0]["path"] == "src/app.py"
    worktree_file = Path(detail["worktree_path"]) / "src" / "app.py"
    assert "stable login copy" in worktree_file.read_text(encoding="utf-8")
    assert "old login copy" in source_file.read_text(encoding="utf-8")

    pr_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/open-pr",
        json={"title": "Repair login copy", "draft": True},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert pr_response.status_code == 200, pr_response.text
    pr_change = pr_response.json()
    assert pr_change["status"] == "pr_opened"
    assert pr_change["pr_url"].startswith("local-pr://REPO-WORKTREE-REPAIR-001/")
    assert pr_change["pr_provider"] == "local"

    regression_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
        json={
            "spec_ids": [run["executable_spec_id"]],
            "dispatch_worker": False,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert regression_response.status_code == 202, regression_response.text
    regression = regression_response.json()
    assert regression["created_count"] == 1

    blocked_merge_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert blocked_merge_response.status_code == 409

    session_factory = app.state.session_factory
    with session_factory() as session:
        batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == regression["batch_id"]))
        assert batch is not None
        for regression_run in session.scalars(select(ExecutionRun).where(ExecutionRun.run_id.in_(batch.run_ids_json))):
            regression_run.status = "passed"
        session.commit()

    merge_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert merge_response.status_code == 200, merge_response.text
    merged = merge_response.json()
    assert merged["status"] == "merged"
    assert merged["merge_result"]["merge"]["status"] == "merged"
    assert merged["regression_batch_id"] == regression["batch_id"]


def test_code_repair_pr_status_sync_and_merge_worker_commands(client, app, tmp_path):
    """覆盖coderepairPR状态同步和合并后台commands场景，断言状态码、持久化结果和副作用符合预期。"""
    run, application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-WORKTREE-REPAIR-WORKER-001",
    )

    open_command_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/open-pr/commands",
        json={"title": "Repair login copy through worker", "draft": True},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert open_command_response.status_code == 202, open_command_response.text
    open_command = client.get(f"/api/v1/jobs/worker-commands/{open_command_response.json()['command_id']}").json()
    assert open_command["status"] == "completed"
    assert open_command["command_type"] == "open_code_repair_pr"
    assert open_command["result"]["code_change_status"] == "pr_opened"
    assert open_command["result"]["pr_url"].startswith("local-pr://REPO-WORKTREE-REPAIR-WORKER-001/")

    regression_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
        json={
            "spec_ids": [run["executable_spec_id"]],
            "dispatch_worker": False,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert regression_response.status_code == 202, regression_response.text
    regression = regression_response.json()

    session_factory = app.state.session_factory
    with session_factory() as session:
        batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == regression["batch_id"]))
        assert batch is not None
        for regression_run in session.scalars(select(ExecutionRun).where(ExecutionRun.run_id.in_(batch.run_ids_json))):
            regression_run.status = "passed"
        session.commit()

    sync_command_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/sync-status/commands",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert sync_command_response.status_code == 202, sync_command_response.text
    sync_command = client.get(f"/api/v1/jobs/worker-commands/{sync_command_response.json()['command_id']}").json()
    assert sync_command["status"] == "completed"
    assert sync_command["command_type"] == "sync_code_repair_status"
    assert sync_command["result"]["code_change_status"] == "regression_passed"
    assert sync_command["result"]["regression_batch_id"] == regression["batch_id"]

    synced_detail = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}"
    ).json()
    assert synced_detail["status"] == "regression_passed"
    assert synced_detail["merge_result"]["pre_merge_regression"]["status"] == "regression_passed"

    merge_command_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge/commands",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert merge_command_response.status_code == 202, merge_command_response.text
    merge_command = client.get(f"/api/v1/jobs/worker-commands/{merge_command_response.json()['command_id']}").json()
    assert merge_command["status"] == "completed"
    assert merge_command["command_type"] == "merge_code_repair"
    assert merge_command["result"]["code_change_status"] == "merged"

    merged_detail = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}"
    ).json()
    assert merged_detail["status"] == "merged"
    assert merged_detail["merge_result"]["merge"]["status"] == "merged"

    audit_response = client.get(f"/api/v1/audit-events?resource_type=code_repair_change&resource_id={change_id}")
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert {
        "code_repair_pull_request_open_requested",
        "code_repair_pull_request_opened",
        "code_repair_status_sync_requested",
        "code_repair_status_synced",
        "code_repair_merge_requested",
        "code_repair_change_merged",
    }.issubset(actions)


def test_code_repair_open_pr_blocks_unsupported_provider(client, app, tmp_path):
    """覆盖coderepair打开PR阻断不支持提供方场景，断言状态码、持久化结果和副作用符合预期。"""
    run, application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-UNSUPPORTED-PR-PROVIDER-001",
    )

    session_factory = app.state.session_factory
    with session_factory() as session:
        repository = session.scalar(select(CodeRepository).where(CodeRepository.repo_id == "REPO-UNSUPPORTED-PR-PROVIDER-001"))
        assert repository is not None
        repository.provider = "bitbucket"
        session.commit()

    pr_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/open-pr",
        json={"title": "Repair login copy", "draft": True},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )

    assert pr_response.status_code == 409
    assert "unsupported_pull_request_provider:bitbucket" in pr_response.json()["detail"]

    detail = client.get(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}"
    ).json()
    assert detail["status"] != "pr_opened"
    assert detail["pr_url"] is None


def test_code_repair_merge_gate_requires_remote_checks(monkeypatch, client, app, tmp_path):
    """覆盖coderepair合并门禁要求远端checks场景，断言状态码、持久化结果和副作用符合预期。"""
    run, application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-REMOTE-GATE-001",
    )
    regression_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
        json={"spec_ids": [run["executable_spec_id"]], "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert regression_response.status_code == 409

    session_factory = app.state.session_factory
    with session_factory() as session:
        repository = session.scalar(select(CodeRepository).where(CodeRepository.repo_id == "REPO-REMOTE-GATE-001"))
        assert repository is not None
        repository.provider = "github"
        repository.remote_url = "https://github.com/acme/widget.git"
        repository.auth_secret_ref = "env:PYTEST_FAKE_GITHUB_TOKEN"
        repository.metadata_json = {"owner": "acme", "repo": "widget"}
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.pr_url = "https://github.com/acme/widget/pull/42"
        change.merge_result_json = {
            "pull_request": {
                "provider": "github",
                "pr_number": 42,
                "pr_url": change.pr_url,
            },
            "pre_merge_regression": {
                "batch_id": "BATCH-REMOTE-GATE-001",
                "status": "regression_passed",
            },
        }
        session.commit()

    regression_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
        json={"spec_ids": [run["executable_spec_id"]], "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert regression_response.status_code == 202, regression_response.text
    regression = regression_response.json()
    with session_factory() as session:
        batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == regression["batch_id"]))
        assert batch is not None
        for regression_run in session.scalars(select(ExecutionRun).where(ExecutionRun.run_id.in_(batch.run_ids_json))):
            regression_run.status = "passed"
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.pr_url = "https://github.com/acme/widget/pull/42"
        change.merge_result_json = {
            **(change.merge_result_json or {}),
            "pull_request": {
                "provider": "github",
                "pr_number": 42,
                "pr_url": change.pr_url,
            },
        }
        session.commit()

    fake_provider = _FakeRemoteGateProvider(required_checks_state="failed")
    monkeypatch.setattr(services, "get_pull_request_provider", lambda _provider_name: fake_provider)
    blocked = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert blocked.status_code == 409
    assert fake_provider.merge_called is False

    fake_provider.required_checks_state = "passed"
    allowed = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "merged"
    assert fake_provider.merge_called is True


def test_code_repair_merge_gate_requires_remote_approvals(monkeypatch, client, app, tmp_path):
    """覆盖coderepair合并门禁要求远端审批场景，断言状态码、持久化结果和副作用符合预期。"""
    run, application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-REMOTE-APPROVAL-GATE-001",
    )
    regression_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
        json={"spec_ids": [run["executable_spec_id"]], "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert regression_response.status_code == 409

    session_factory = app.state.session_factory
    with session_factory() as session:
        repository = session.scalar(select(CodeRepository).where(CodeRepository.repo_id == "REPO-REMOTE-APPROVAL-GATE-001"))
        assert repository is not None
        repository.provider = "github"
        repository.remote_url = "https://github.com/acme/widget.git"
        repository.auth_secret_ref = "env:PYTEST_FAKE_GITHUB_TOKEN"
        repository.metadata_json = {"owner": "acme", "repo": "widget"}
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.pr_url = "https://github.com/acme/widget/pull/43"
        change.merge_result_json = {
            "pull_request": {
                "provider": "github",
                "pr_number": 43,
                "pr_url": change.pr_url,
            },
            "pre_merge_regression": {
                "batch_id": "BATCH-REMOTE-APPROVAL-GATE-001",
                "status": "regression_passed",
            },
        }
        session.commit()

    regression_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
        json={"spec_ids": [run["executable_spec_id"]], "dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert regression_response.status_code == 202, regression_response.text
    regression = regression_response.json()
    with session_factory() as session:
        batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == regression["batch_id"]))
        assert batch is not None
        for regression_run in session.scalars(select(ExecutionRun).where(ExecutionRun.run_id.in_(batch.run_ids_json))):
            regression_run.status = "passed"
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.pr_url = "https://github.com/acme/widget/pull/43"
        change.merge_result_json = {
            **(change.merge_result_json or {}),
            "pull_request": {
                "provider": "github",
                "pr_number": 43,
                "pr_url": change.pr_url,
            },
        }
        session.commit()

    fake_provider = _FakeRemoteGateProvider(required_checks_state="passed", approval_policy_state="blocked")
    monkeypatch.setattr(services, "get_pull_request_provider", lambda _provider_name: fake_provider)
    blocked = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert blocked.status_code == 409
    assert fake_provider.merge_called is False

    fake_provider.approval_policy_state = "passed"
    allowed = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes/{change_id}/merge",
        json={},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "merged"
    assert fake_provider.merge_called is True


def test_bulk_code_repair_status_sync_worker_command(client, app, tmp_path):
    """覆盖批量coderepair状态同步后台命令场景，断言状态码、持久化结果和副作用符合预期。"""
    run, _application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-BULK-SYNC-001",
    )
    session_factory = app.state.session_factory
    with session_factory() as session:
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.status = "pr_opened"
        change.pr_url = "local-pr://REPO-BULK-SYNC-001/42"
        change.merge_result_json = {
            "pull_request": {
                "provider": "local",
                "pr_number": 42,
                "pr_url": change.pr_url,
            }
        }
        session.commit()

    response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "sync_code_repair_statuses",
            "worker_id": "pytest-bulk-code-repair-sync",
            "max_jobs": 10,
            "payload": {"repo_id": "REPO-BULK-SYNC-001", "limit": 10},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert response.status_code == 202, response.text
    command = client.get(f"/api/v1/jobs/worker-commands/{response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["command_type"] == "sync_code_repair_statuses"
    assert command["result"]["processed_changes"] == 1
    assert command["result"]["synced"][0]["change_id"] == change_id

    detail = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{_application_id}/code-changes/{change_id}").json()
    assert detail["merge_result"]["pull_request_status"]["status"] == "open"


def test_worker_loop_processes_queued_bulk_code_repair_status_sync_command(client, app, tmp_path):
    """覆盖后台循环处理排队批量coderepair状态同步命令场景，断言状态码、持久化结果和副作用符合预期。"""
    run, _application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-BULK-SYNC-LOOP-001",
    )
    session_factory = app.state.session_factory
    with session_factory() as session:
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.status = "pr_opened"
        change.pr_url = "local-pr://REPO-BULK-SYNC-LOOP-001/42"
        change.merge_result_json = {
            "pull_request": {
                "provider": "local",
                "pr_number": 42,
                "pr_url": change.pr_url,
            }
        }
        command = services.create_worker_command(
            session,
            WorkerCommandCreate(
                command_type="sync_code_repair_statuses",
                worker_id="queued-worker-placeholder",
                max_jobs=1,
                payload={"repo_id": "REPO-BULK-SYNC-LOOP-001", "limit": 10},
            ),
            ActorContext(
                actor="user:qa_lead",
                roles=("executor",),
                auth_type="dev_header",
                authenticated=True,
            ),
        )
        session.commit()
        command_id = command.command_id

    processed = process_pending_worker_commands_once(
        session_factory,
        app.state.settings,
        worker_id="pytest-loop-worker",
        max_commands=1,
    )
    assert processed == 1

    with session_factory() as session:
        command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == command_id))
        assert command is not None
        assert command.status == "completed"
        assert command.worker_id == "pytest-loop-worker"
        assert command.result_json["processed_changes"] == 1
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        assert change.merge_result_json["pull_request_status"]["status"] == "open"
        assert change.run_id == run["run_id"]


def test_scheduled_code_repair_status_sync_command_is_deduplicated_and_processed(client, app, tmp_path):
    """覆盖定时coderepair状态同步命令is去重和处理完成场景，断言状态码、持久化结果和副作用符合预期。"""
    run, _application_id, change_id, _source_file = _prepare_worktree_code_change(
        client,
        tmp_path,
        repo_id="REPO-SCHEDULED-BULK-SYNC-001",
    )
    session_factory = app.state.session_factory
    with session_factory() as session:
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.status = "pr_opened"
        change.pr_url = "local-pr://REPO-SCHEDULED-BULK-SYNC-001/42"
        change.merge_result_json = {
            "pull_request": {
                "provider": "local",
                "pr_number": 42,
                "pr_url": change.pr_url,
            }
        }
        session.commit()

    first_command_id = enqueue_scheduled_code_repair_status_sync(
        session_factory,
        app.state.settings,
        worker_id="pytest-scheduled-sync",
        limit=10,
    )
    second_command_id = enqueue_scheduled_code_repair_status_sync(
        session_factory,
        app.state.settings,
        worker_id="pytest-scheduled-sync",
        limit=10,
    )
    assert first_command_id is not None
    assert second_command_id is None

    processed = process_pending_worker_commands_once(
        session_factory,
        app.state.settings,
        worker_id="pytest-scheduled-sync",
        max_commands=1,
    )
    assert processed == 1

    with session_factory() as session:
        command = session.scalar(select(WorkerCommand).where(WorkerCommand.command_id == first_command_id))
        assert command is not None
        assert command.status == "completed"
        assert command.payload_json["scheduled"] is True
        assert command.payload_json["source"] == "worker_loop"
        assert command.result_json["processed_changes"] == 1
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        assert change.merge_result_json["pull_request_status"]["status"] == "open"
        assert change.run_id == run["run_id"]


def test_archive_repair_suggestion_updates_status_and_audit(client, test_case_payload):
    """覆盖归档repairsuggestion更新状态和审计场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)
    suggestion = _create_repair_suggestion(client, run["run_id"])

    response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/archive",
        json={"reason": "superseded by manual fix"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "archived"

    second_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/archive",
        json={"reason": "already archived"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer"},
    )
    assert second_response.status_code == 409

    audit_response = client.get(
        f"/api/v1/audit-events?resource_type=repair_suggestion&resource_id={suggestion['suggestion_id']}"
    )
    assert audit_response.status_code == 200
    assert "repair_suggestion_archived" in {item["action"] for item in audit_response.json()}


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


def _create_repair_suggestion(client, run_id: str) -> dict:
    """准备创建repairsuggestion测试数据，供后续 API 调用、worker 流程或断言复用。"""
    return _create_repair_suggestion_for_case(client, run_id, "TC-LOGIN-001")


def _create_repair_suggestion_for_case(client, run_id: str, case_id: str, suggestion_type: str = "bdd_update") -> dict:
    """准备创建repairsuggestion用于用例测试数据，供后续 API 调用、worker 流程或断言复用。"""
    classification = _create_failure_classification(client, run_id, category="locator_issue", case_id=case_id)
    response = client.post(
        f"/api/v1/execution-runs/{run_id}/repair-suggestions",
        json={
            "run_id": run_id,
            "case_id": case_id,
            "classification_id": classification["classification_id"],
            "type": suggestion_type,
            "summary": "Update brittle login wording.",
            "proposed_changes": [{"target": "BDD step", "change": "Use stable business wording."}],
            "risk": "low",
            "requires_review": True,
            "dry_run_allowed": True,
            "status": "review_required",
        },
        headers={"X-Actor": "agent:repair_advisor", "X-Actor-Roles": "repair_advisor"},
    )
    assert response.status_code == 201
    return response.json()


def _create_executable_spec_run(client) -> dict:
    """准备创建可执行规格运行测试数据，供后续 API 调用、worker 流程或断言复用。"""
    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-REPAIR-SPEC-001",
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-REPAIR-SPEC",
            "test_point_id": "TP-REPAIR-SPEC",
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
                    "assertion_id": "FA-REPAIR-SPEC-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["repair"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-REPAIR-SOURCE-001",
            "functional_case_id": "FC-REPAIR-SPEC-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "compiled",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "repair-source.feature", "feature_hash": "sha256:source"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201

    run_response = client.post(
        "/api/v1/execution-runs",
        json={"executable_spec_id": "XSPEC-REPAIR-SOURCE-001", "status": "queued"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    return run_response.json()


class _FakeRemoteGateProvider:
    provider_name = "github"

    def __init__(self, *, required_checks_state: str, approval_policy_state: str = "passed") -> None:
        """封装测试中的init辅助步骤，让用例只关注被验证行为。"""
        self.required_checks_state = required_checks_state
        self.approval_policy_state = approval_policy_state
        self.merge_called = False

    def get_pull_request_status(self, *, settings, repository, change) -> PullRequestStatusRecord:
        """支撑测试中的get拉取请求状态路径，提供稳定夹具或断言辅助。"""
        approval_blocked = self.approval_policy_state != "passed"
        return PullRequestStatusRecord(
            provider="github",
            pr_url=change.pr_url,
            status="open",
            mergeable=True,
            metadata={
                "branch_protection": {"status": "protected"},
                "required_checks": {
                    "state": self.required_checks_state,
                    "required": ["ci/test"],
                    "missing": [] if self.required_checks_state == "passed" else ["ci/test"],
                    "passed": ["ci/test"] if self.required_checks_state == "passed" else [],
                    "failed": [] if self.required_checks_state == "passed" else ["ci/test"],
                    "details": {"ci/test": {"state": self.required_checks_state}},
                },
                "approval_policy": {
                    "status": self.approval_policy_state,
                    "required": True,
                    "required_approving_review_count": 1,
                    "approving_review_count": 1 if not approval_blocked else 0,
                    "approving_reviewers": [] if approval_blocked else ["lead"],
                    "blocking_reviewers": [] if not approval_blocked else ["reviewer"],
                    "stale_approvals": [],
                    "review_count": 1 if not approval_blocked else 0,
                    "blocking_reasons": [] if not approval_blocked else ["missing_approvals:1"],
                    "source": "test",
                },
                "merge_gate": {
                    "provider": "github",
                    "status": "passed" if self.required_checks_state == "passed" and not approval_blocked else "blocked",
                    "can_merge": self.required_checks_state == "passed" and not approval_blocked,
                    "blockers": ([] if self.required_checks_state == "passed" else ["required_checks:failed"])
                    + ([] if not approval_blocked else ["approval_policy:blocked"]),
                    "pull_request_status": "open",
                    "branch_protection_status": "protected",
                    "required_checks_state": self.required_checks_state,
                    "approval_policy_status": self.approval_policy_state,
                    "approval_required": True,
                    "mergeable": True,
                    "branch_protection": {"status": "protected"},
                    "required_checks": {
                        "state": self.required_checks_state,
                        "required": ["ci/test"],
                        "missing": [] if self.required_checks_state == "passed" else ["ci/test"],
                        "passed": ["ci/test"] if self.required_checks_state == "passed" else [],
                        "failed": [] if self.required_checks_state == "passed" else ["ci/test"],
                        "details": {"ci/test": {"state": self.required_checks_state}},
                    },
                },
            },
        )

    def merge_pull_request(self, *, settings, repository, change, metadata) -> MergeRecord:
        """支撑测试中的合并拉取请求路径，提供稳定夹具或断言辅助。"""
        self.merge_called = True
        return MergeRecord(
            provider="github",
            pr_url=change.pr_url,
            status="merged",
            metadata={"sha": "fake-merge-sha"},
        )


def _prepare_worktree_code_change(client, tmp_path, *, repo_id: str) -> tuple[dict, str, str, Path]:
    """封装测试中的prepare工作树code变更辅助步骤，让用例只关注被验证行为。"""
    run = _create_executable_spec_run(client)
    suggestion = _create_repair_suggestion_for_case(client, run["run_id"], run["case_id"])
    _approve_repair_suggestion(client, suggestion["suggestion_id"], run["run_id"])
    dry_run_command = _run_dry_run_command(client, run["run_id"], suggestion["suggestion_id"])
    assert dry_run_command["result"]["dry_run_status"] == "passed"

    apply_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions/{suggestion['suggestion_id']}/apply",
        json={"suggestion_id": suggestion["suggestion_id"], "worker_id": "pytest-apply-worker"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert apply_response.status_code == 202
    apply_command = client.get(f"/api/v1/jobs/worker-commands/{apply_response.json()['command_id']}").json()
    application_id = apply_command["result"]["repair_application_id"]

    repo_path = tmp_path / repo_id.lower()
    source_file = repo_path / "src" / "app.py"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("def label():\n    return 'old login copy'\n", encoding="utf-8")

    create_repo_response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": repo_id,
            "name": "Local worktree repair target",
            "provider": "local",
            "default_branch": "main",
            "local_path": str(repo_path),
            "status": "active",
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert create_repo_response.status_code == 201, create_repo_response.text

    code_change_response = client.post(
        f"/api/v1/execution-runs/{run['run_id']}/repair-applications/{application_id}/code-changes",
        json={
            "repo_id": repo_id,
            "worker_id": "pytest-code-repair-worker",
            "dispatch_worker": True,
            "payload": {
                "patch": [
                    {
                        "operation": "replace_text",
                        "file_path": "src/app.py",
                        "find": "old login copy",
                        "replace": "stable login copy",
                    }
                ]
            },
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert code_change_response.status_code == 202, code_change_response.text
    change_id = code_change_response.json()["code_change"]["change_id"]
    worker_command_id = code_change_response.json()["worker_command"]["command_id"]
    command = client.get(f"/api/v1/jobs/worker-commands/{worker_command_id}").json()
    assert command["status"] == "completed"
    assert command["result"]["code_change_status"] == "worktree_applied"
    return run, application_id, change_id, source_file


def _run_dry_run_command(client, run_id: str, suggestion_id: str) -> dict:
    """封装测试中的运行dry-run命令辅助步骤，让用例只关注被验证行为。"""
    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "dry_run",
            "worker_id": "pytest-dry-run-worker",
            "target_run_id": run_id,
            "max_jobs": 1,
            "payload": {"suggestion_id": suggestion_id},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202
    return client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()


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
            "reason": "Approved for controlled repair apply.",
            "conditions": ["Keep audit trail"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer,executor"},
    )
    assert decision_response.status_code == 201


def _create_failure_classification(client, run_id: str, *, category: str, case_id: str = "TC-LOGIN-001") -> dict:
    """准备创建失败分类测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
        f"/api/v1/execution-runs/{run_id}/failure-classifications",
        json={
            "run_id": run_id,
            "case_id": case_id,
            "primary_category": category,
            "confidence": 0.76,
            "evidence_refs": ["artifact:1:junit_xml"],
            "rationale": "Element lookup failed after UI changed.",
            "requires_human_review": True,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "reviewer"},
    )
    assert response.status_code == 201
    return response.json()
