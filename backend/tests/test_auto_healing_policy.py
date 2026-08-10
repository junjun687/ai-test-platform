from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.code import CodeRepairChange
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, ExecutionRunArtifact, WorkerCommand


def test_auto_healing_policy_low_risk_creates_pr_command_without_merge(client, app, test_case_payload, tmp_path):
    """覆盖自动自愈策略低风险创建PR命令无合并场景，断言状态码、持久化结果和副作用符合预期。"""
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
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )

    repo_path = tmp_path / "auto-heal-product"
    source_file = repo_path / "src" / "app.py"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("def label():\n    return 'old login copy'\n", encoding="utf-8")
    repo_response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": "REPO-AUTO-HEAL-001",
            "name": "Auto heal target",
            "provider": "local",
            "default_branch": "main",
            "local_path": str(repo_path),
            "status": "active",
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert repo_response.status_code == 201, repo_response.text

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "auto_healing",
            "worker_id": "pytest-auto-heal-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
            "payload": {
                "repo_id": "REPO-AUTO-HEAL-001",
                "confidence_threshold": 0.70,
                "dry_run_mode": "lint_only",
                "code_change_payload": {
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
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202, command_response.text
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed", command
    result = command["result"]
    assert result["auto_healing_status"] == "pr_opened", result
    assert result["merge_auto_dispatch"] is False
    assert result["repair_suggestion_id"].startswith("RS-")
    assert result["dry_run_id"].startswith("DR-")
    assert result["approval_id"].startswith("APPROVAL-")
    assert result["code_change_id"].startswith("CRCH-")
    assert result["code_change_status"] == "pr_opened"
    assert result["pr_url"].startswith("local-pr://REPO-AUTO-HEAL-001/")

    latest_response = client.get(f"/api/v1/execution-runs/{run['run_id']}/auto-healing/latest")
    assert latest_response.status_code == 200, latest_response.text
    latest = latest_response.json()
    assert latest["command_id"] == command_response.json()["command_id"]
    assert latest["result"]["auto_healing_status"] == "pr_opened"

    with app.state.session_factory() as session:
        merge_commands = list(
            session.scalars(
                select(WorkerCommand).where(
                    WorkerCommand.target_run_id == run["run_id"],
                    WorkerCommand.command_type == "merge_code_repair",
                )
            )
        )
        assert merge_commands == []
        open_pr_commands = list(
            session.scalars(
                select(WorkerCommand).where(
                    WorkerCommand.target_run_id == run["run_id"],
                    WorkerCommand.command_type == "open_code_repair_pr",
                )
            )
        )
        assert open_pr_commands == []
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == result["code_change_id"]))
        assert change is not None
        assert change.status == "pr_opened"
        assert (change.merge_result_json or {}).get("pull_request", {}).get("draft") is True


def test_auto_healing_policy_blocks_mobile_context_before_repair(client, app, test_case_payload):
    """覆盖自动自愈策略阻断移动端上下文之前repair场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json={**test_case_payload.model_dump(mode="json"), "environment_requirements": ["mobile_test_env"]},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client, env_id="mobile_test_env", executor="appium")
    _complete_run_with_junit(
        app,
        run["run_id"],
        status_value="failed",
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )

    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "auto_healing",
            "worker_id": "pytest-auto-heal-worker",
            "target_run_id": run["run_id"],
            "max_jobs": 1,
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202, command_response.text
    command = client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()
    assert command["status"] == "completed"
    assert command["result"]["auto_healing_status"] == "blocked"
    assert "mobile execution contexts are paused" in command["result"]["blocked_reasons"][0]

    suggestions = client.get(f"/api/v1/execution-runs/{run['run_id']}/repair-suggestions").json()
    assert suggestions == []


def test_latest_auto_healing_result_returns_404_when_run_has_no_auto_healing(client, test_case_payload):
    """覆盖最新自动自愈结果返回404当运行存在无自动自愈场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201
    run = _create_login_run(client)

    response = client.get(f"/api/v1/execution-runs/{run['run_id']}/auto-healing/latest")

    assert response.status_code == 404
    assert "auto-healing result" in response.json()["detail"]


def test_auto_healing_policy_blocks_low_confidence_classification(client, app, test_case_payload):
    """覆盖自动自愈策略阻断低置信度分类场景，断言状态码、持久化结果和副作用符合预期。"""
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
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )

    command = _run_auto_healing_command(client, run["run_id"], payload={"confidence_threshold": 0.90})

    assert command["status"] == "completed"
    result = command["result"]
    assert result["auto_healing_status"] == "blocked"
    assert "classification confidence" in result["blocked_reasons"][0]
    assert result["next_action"] == "human_review"


def test_auto_healing_policy_blocks_repeated_failure_memory(client, app, test_case_payload):
    """覆盖自动自愈策略阻断重复失败记忆场景，断言状态码、持久化结果和副作用符合预期。"""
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
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )
    _seed_failure_memory(app, case_id=run["case_id"], executor=run["executor"], category="locator_issue", count=4)

    command = _run_auto_healing_command(client, run["run_id"])

    assert command["status"] == "completed"
    result = command["result"]
    assert result["auto_healing_status"] == "blocked"
    assert result["policy"]["failure_memory"]["similar_occurrence_count"] == 4
    assert "failure memory" in result["blocked_reasons"][0]


def test_auto_healing_policy_blocks_non_low_repair_suggestion_risk(client, app, test_case_payload, monkeypatch):
    """覆盖自动自愈策略阻断非低repairsuggestion风险场景，断言状态码、持久化结果和副作用符合预期。"""
    import ai_test_platform.application.auto_healing as auto_healing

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
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )
    monkeypatch.setattr(
        auto_healing,
        "generate_repair_suggestion_for_run",
        lambda *_args, **_kwargs: _GeneratedSuggestion(
            _Suggestion(suggestion_id="RS-POLICY-MEDIUM", type="bdd_update", risk="medium", dry_run_allowed=True)
        ),
    )

    command = _run_auto_healing_command(client, run["run_id"])

    assert command["status"] == "completed"
    result = command["result"]
    assert result["auto_healing_status"] == "blocked"
    assert result["policy"]["repair_suggestion"]["risk"] == "medium"
    assert "repair suggestion risk 'medium' is not low" in result["blocked_reasons"][0]


def test_auto_healing_policy_blocks_when_dry_run_fails(client, app, test_case_payload, monkeypatch):
    """覆盖自动自愈策略阻断当dry-run失败场景，断言状态码、持久化结果和副作用符合预期。"""
    import ai_test_platform.application.auto_healing as auto_healing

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
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )
    monkeypatch.setattr(
        auto_healing,
        "generate_dry_run_for_run",
        lambda *_args, **_kwargs: _GeneratedDryRun(
            {
                "dry_run_id": "DR-POLICY-FAILED",
                "dry_run_status": "failed",
                "dry_run_next_action": "rerun_dry_run",
            }
        ),
    )

    command = _run_auto_healing_command(client, run["run_id"])

    assert command["status"] == "completed"
    result = command["result"]
    assert result["auto_healing_status"] == "blocked"
    assert result["next_action"] == "rerun_dry_run"
    assert "dry-run did not pass auto-healing gate" in result["blocked_reasons"][0]


def test_auto_healing_policy_stops_after_dry_run_when_repository_missing(client, app, test_case_payload):
    """覆盖自动自愈策略停止之后dry-run当仓库缺失场景，断言状态码、持久化结果和副作用符合预期。"""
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
        junit_xml=_failed_junit(run["run_id"], "Element '#login-button' not found during login"),
    )

    command = _run_auto_healing_command(client, run["run_id"], payload={"confidence_threshold": 0.70})

    assert command["status"] == "completed"
    result = command["result"]
    assert result["auto_healing_status"] == "dry_run_ready"
    assert result["next_action"] == "repository_required"
    assert result["merge_auto_dispatch"] is False
    assert result["repair_suggestion_id"].startswith("RS-")
    assert result["dry_run_id"].startswith("DR-")
    assert result["approval_id"].startswith("APPROVAL-")
    assert "code_change_id" not in result


def _run_auto_healing_command(client, run_id: str, *, payload: dict[str, Any] | None = None) -> dict:
    """封装测试中的运行自动自愈命令辅助步骤，让用例只关注被验证行为。"""
    command_response = client.post(
        "/api/v1/jobs/worker-commands",
        json={
            "command_type": "auto_healing",
            "worker_id": "pytest-auto-heal-worker",
            "target_run_id": run_id,
            "max_jobs": 1,
            "payload": payload or {},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor"},
    )
    assert command_response.status_code == 202, command_response.text
    return client.get(f"/api/v1/jobs/worker-commands/{command_response.json()['command_id']}").json()


def _create_login_run(client, *, env_id: str = "web_test_env", executor: str | None = None) -> dict:
    """准备创建login运行测试数据，供后续 API 调用、worker 流程或断言复用。"""
    payload = {
        "case_id": "TC-LOGIN-001",
        "case_version": 1,
        "env_id": env_id,
        "data_bundle_ids": ["normal_user_account"],
        "status": "queued",
    }
    if executor:
        payload["executor"] = executor
    response = client.post(
        "/api/v1/execution-runs",
        json=payload,
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _complete_run_with_junit(app, run_id: str, *, status_value: str, junit_xml: str) -> None:
    """封装测试中的complete运行带有JUnit辅助步骤，让用例只关注被验证行为。"""
    artifact_dir = Path(app.state.settings.artifact_root) / "pytest-auto-healing" / run_id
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
                hash="sha256:pytest-auto-heal-junit",
                metadata_json={"generated_by": "pytest"},
            )
        )
        session.add(
            ExecutionRunArtifact(
                run_id=run_id,
                artifact_type="screenshot",
                path=str(screenshot_path),
                hash="sha256:pytest-auto-heal-screenshot",
                metadata_json={"generated_by": "pytest"},
            )
        )
        session.commit()


def _seed_failure_memory(app, *, case_id: str, executor: str, category: str, count: int) -> None:
    """准备seed失败记忆测试数据，供后续 API 调用、worker 流程或断言复用。"""
    with app.state.session_factory() as session:
        for index in range(count):
            session.add(
                ExecutionRun(
                    run_id=f"RUN-MEM-{index}",
                    trace_id=f"TRACE-MEM-{index}",
                    case_id=case_id,
                    case_version=1,
                    executor=executor,
                    env_id="web_test_env",
                    data_bundle_ids_json=[],
                    status="failed",
                    failure_count=1,
                    metrics_json={
                        "failure_memory": {
                            "classification": {
                                "primary_category": category,
                            }
                        }
                    },
                )
            )
        session.commit()


@dataclass
class _Suggestion:
    suggestion_id: str
    type: str
    risk: str
    dry_run_allowed: bool


@dataclass
class _GeneratedSuggestion:
    repair_suggestion: _Suggestion

    def command_result(self) -> dict[str, Any]:
        """支撑测试中的命令结果路径，提供稳定夹具或断言辅助。"""
        return {
            "processed_runs": 1,
            "repair_suggestion_id": self.repair_suggestion.suggestion_id,
            "repair_suggestion_type": self.repair_suggestion.type,
            "repair_suggestion_risk": self.repair_suggestion.risk,
            "repair_suggestion_dry_run_allowed": self.repair_suggestion.dry_run_allowed,
        }


@dataclass
class _GeneratedDryRun:
    result: dict[str, Any]

    def command_result(self) -> dict[str, Any]:
        """支撑测试中的命令结果路径，提供稳定夹具或断言辅助。"""
        return self.result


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
