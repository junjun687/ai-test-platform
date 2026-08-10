from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ai_test_platform.application import code_repair
from ai_test_platform.infrastructure.db.models.code import CodeRepository
from ai_test_platform.workers.execution import process_pending_execution_jobs_once


def _create_ci_writeback_fixture(
    client,
    *,
    provider: str,
    integration_provider: str,
    repo_id: str,
    integration_id: str,
    suite_id: str,
    case_id: str,
    spec_id: str,
    local_path: str | None = None,
) -> None:
    """准备创建CIwritebackfixture测试数据，供后续 API 调用、worker 流程或断言复用。"""
    if provider == "github":
        repo_payload = {
            "repo_id": repo_id,
            "name": "GitHub CI target",
            "provider": "github",
            "default_branch": "main",
            "remote_url": "https://github.com/acme/ci-target.git",
            "auth_secret_ref": "env:CI_STATUS_TOKEN",
            "status": "active",
            "metadata": {
                "owner": "acme",
                "repo": "ci-target",
            },
        }
    elif provider == "gitlab":
        repo_payload = {
            "repo_id": repo_id,
            "name": "GitLab CI target",
            "provider": "gitlab",
            "default_branch": "main",
            "remote_url": "https://gitlab.com/acme/ci-target.git",
            "auth_secret_ref": "env:CI_STATUS_TOKEN",
            "status": "active",
            "metadata": {
                "project_path": "acme/ci-target",
            },
        }
    elif provider == "local":
        repo_payload = {
            "repo_id": repo_id,
            "name": "Local CI target",
            "provider": "local",
            "default_branch": "main",
            "local_path": local_path,
            "status": "active",
            "metadata": {
                "purpose": "ci-writeback",
            },
        }
    else:
        raise ValueError(f"unsupported provider {provider!r}")

    repo_response = client.post(
        "/api/v1/code-repositories",
        json=repo_payload,
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert repo_response.status_code == 201, repo_response.text

    functional_case_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": case_id,
            "version": 1,
            "source_id": None,
            "requirement_id": f"REQ-{case_id}",
            "test_point_id": f"TP-{case_id}",
            "title": "CI writeback gate",
            "scenario": "verify status writeback",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开页面", "完成写回验证"],
            "expected_results": ["状态写回成功"],
            "assertions": [],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["ci", "writeback"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_case_response.status_code == 201, functional_case_response.text

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": spec_id,
            "functional_case_id": case_id,
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "runnable",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": f"{spec_id}.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201, spec_response.text

    suite_response = client.post(
        "/api/v1/test-suites",
        json={
            "suite_id": suite_id,
            "name": "CI Status Writeback Suite",
            "description": "suite used for provider writeback",
            "status": "active",
            "owner": "qa-platform",
            "spec_ids": [spec_id],
            "default_env_id": "web_test_env",
            "default_data_bundle_ids": ["normal_user_account"],
            "tags": ["ci", "writeback"],
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert suite_response.status_code == 201, suite_response.text

    integration_response = client.post(
        "/api/v1/ci/integrations",
        json={
            "integration_id": integration_id,
            "provider": integration_provider,
            "trigger": "manual_dispatch",
            "suite_id": suite_id,
            "repository_id": repo_id,
            "status_context": "ai-test-platform/gate",
            "gates": {"block_on_failure": True, "require_approval_for_high_risk": True},
            "reporting": {"status_check": True, "junit_artifact": True, "html_report": True, "evidence_manifest": True},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert integration_response.status_code == 201, integration_response.text


@pytest.mark.parametrize(
    ("provider", "integration_provider", "expected_header_key", "expected_header_prefix"),
    [
        ("github", "github_actions", "Authorization", "Bearer "),
        ("gitlab", "gitlab_ci", "PRIVATE-TOKEN", ""),
    ],
)
def test_ci_gate_evaluation_writes_back_status_to_provider(
    client,
    app,
    monkeypatch,
    provider: str,
    integration_provider: str,
    expected_header_key: str,
    expected_header_prefix: str,
):
    """覆盖CI门禁评估回写回状态到提供方场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("CI_STATUS_TOKEN", "ci-status-token")
    repo_id = f"REPO-CI-WRITEBACK-{provider.upper()}"
    integration_id = f"CI-WRITEBACK-{provider.upper()}"
    suite_id = f"SUITE-CI-WRITEBACK-{provider.upper()}"
    case_id = f"FC-CI-WRITEBACK-{provider.upper()}"
    spec_id = f"XSPEC-CI-WRITEBACK-{provider.upper()}"
    _create_ci_writeback_fixture(
        client,
        provider=provider,
        integration_provider=integration_provider,
        repo_id=repo_id,
        integration_id=integration_id,
        suite_id=suite_id,
        case_id=case_id,
        spec_id=spec_id,
    )

    calls: list[dict[str, Any]] = []

    def fake_http_json(
        url: str,
        *,
        method: str,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
        timeout: int = 30,
        redactions: list[str] | None = None,
    ) -> dict[str, Any]:
        """替换真实调用并返回可控的fakehttpjson结果，用于覆盖成功或异常分支。"""
        assert method == "POST"
        calls.append({"url": url, "headers": headers, "payload": payload})
        assert expected_header_key in headers
        if expected_header_prefix:
            assert headers[expected_header_key].startswith(expected_header_prefix)
        else:
            assert headers[expected_header_key] == "ci-status-token"
        assert payload is not None
        assert payload["context"] == "ai-test-platform/gate"
        assert payload["state"] == "pending"
        assert payload["description"]
        assert payload["target_url"].startswith("http://testserver/api/v1/ci/gate-evaluations/")
        return {
            "provider": provider,
            "url": url,
            "payload": payload,
            "state": payload["state"],
        }

    monkeypatch.setattr(code_repair, "_http_json", fake_http_json)

    dispatch_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/dispatch",
        json={
            "dispatch_worker": False,
            "commit_sha": "abc123",
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert dispatch_response.status_code == 202, dispatch_response.text
    batch_id = dispatch_response.json()["batch_id"]
    batch_response = client.get(f"/api/v1/execution-batches/{batch_id}")
    assert batch_response.status_code == 200, batch_response.text
    batch_summary = batch_response.json()["summary"]
    assert batch_summary["ci_integration_id"] == integration_id
    assert batch_summary["ci_provider"] == integration_provider
    assert batch_summary["ci_repository_id"] == repo_id
    assert batch_summary["ci_status_context"] == "ai-test-platform/gate"
    assert batch_summary["ci_commit_sha"] == "abc123"

    gate_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/execution-batches/{batch_id}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert gate_response.status_code == 200, gate_response.text
    gate = gate_response.json()
    assert gate["status"] == "blocked"
    assert gate["writeback"]["published"] is True
    assert gate["writeback"]["provider"] == provider
    assert gate["writeback"]["provider_state"] == "pending"
    assert gate["writeback"]["commit_sha"] == "abc123"
    assert gate["writeback"]["target_url"].startswith("http://testserver/api/v1/ci/gate-evaluations/")
    assert len(calls) == 1
    assert calls[0]["url"].endswith("/statuses/abc123")

    status_payload_response = client.get(f"/api/v1/ci/gate-evaluations/{gate['evaluation_id']}/status-payload")
    assert status_payload_response.status_code == 200, status_payload_response.text
    status_payload = status_payload_response.json()
    assert status_payload["repository_id"] == repo_id
    assert status_payload["status_context"] == "ai-test-platform/gate"


def test_ci_gate_evaluation_records_local_writeback_without_http(client, app, tmp_path, monkeypatch):
    """覆盖CI门禁评估记录本地writeback无http场景，断言状态码、持久化结果和副作用符合预期。"""
    repo_path = tmp_path / "local-ci-target"
    repo_path.mkdir()
    repo_id = "REPO-CI-WRITEBACK-LOCAL"
    integration_id = "CI-WRITEBACK-LOCAL"
    suite_id = "SUITE-CI-WRITEBACK-LOCAL"
    case_id = "FC-CI-WRITEBACK-LOCAL"
    spec_id = "XSPEC-CI-WRITEBACK-LOCAL"
    _create_ci_writeback_fixture(
        client,
        provider="local",
        integration_provider="github_actions",
        repo_id=repo_id,
        integration_id=integration_id,
        suite_id=suite_id,
        case_id=case_id,
        spec_id=spec_id,
        local_path=str(repo_path),
    )

    def unexpected_http_json(*_: Any, **__: Any) -> dict[str, Any]:
        """支撑测试中的unexpectedhttpjson路径，提供稳定夹具或断言辅助。"""
        pytest.fail("local CI gate writeback should not call external HTTP")

    monkeypatch.setattr(code_repair, "_http_json", unexpected_http_json)

    dispatch_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/dispatch",
        json={
            "dispatch_worker": False,
            "commit_sha": "abc123",
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert dispatch_response.status_code == 202, dispatch_response.text
    batch_id = dispatch_response.json()["batch_id"]

    gate_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/execution-batches/{batch_id}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert gate_response.status_code == 200, gate_response.text
    gate = gate_response.json()
    assert gate["status"] == "blocked"
    assert gate["writeback"]["published"] is True
    assert gate["writeback"]["provider"] == "local"
    assert gate["writeback"]["provider_state"] == "pending"
    assert gate["writeback"]["request"]["state"] == "pending"
    assert gate["writeback"]["response"]["status"] == "recorded"

    record_path = Path(gate["writeback"]["response"]["record_path"])
    assert record_path.exists()
    assert record_path.name == "commit-status.json"
    assert f"/ci-gate-evaluations/{gate['evaluation_id']}/" in str(record_path)

    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["provider"] == "local"
    assert record["repository_id"] == repo_id
    assert record["commit_sha"] == "abc123"
    assert record["metadata"]["evaluation_id"] == gate["evaluation_id"]
    assert record["metadata"]["integration_id"] == integration_id
    assert record["request"]["context"] == "ai-test-platform/gate"


def test_ci_gate_evaluation_list_and_detail_endpoints(client, app, tmp_path, monkeypatch):
    """覆盖CI门禁评估列表和detailendpoints场景，断言状态码、持久化结果和副作用符合预期。"""
    repo_path = tmp_path / "gate-list-target"
    repo_path.mkdir()
    repo_id = "REPO-CI-GATE-LIST"
    integration_id = "CI-GATE-LIST"
    suite_id = "SUITE-CI-GATE-LIST"
    case_id = "FC-CI-GATE-LIST"
    spec_id = "XSPEC-CI-GATE-LIST"
    _create_ci_writeback_fixture(
        client,
        provider="local",
        integration_provider="manual",
        repo_id=repo_id,
        integration_id=integration_id,
        suite_id=suite_id,
        case_id=case_id,
        spec_id=spec_id,
        local_path=str(repo_path),
    )

    dispatch_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/dispatch",
        json={"dispatch_worker": False, "commit_sha": "abc123"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert dispatch_response.status_code == 202, dispatch_response.text
    batch_id = dispatch_response.json()["batch_id"]

    gate_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/execution-batches/{batch_id}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert gate_response.status_code == 200, gate_response.text
    gate = gate_response.json()

    list_response = client.get("/api/v1/ci/gate-evaluations")
    assert list_response.status_code == 200, list_response.text
    rows = list_response.json()
    assert rows
    assert rows[0]["evaluation_id"] == gate["evaluation_id"]

    detail_response = client.get(f"/api/v1/ci/gate-evaluations/{gate['evaluation_id']}")
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["evaluation_id"] == gate["evaluation_id"]
    assert detail["writeback"]["published"] is True

    offset_response = client.get("/api/v1/ci/gate-evaluations?limit=1&offset=1")
    assert offset_response.status_code == 200, offset_response.text


def test_ci_gate_invalid_max_failure_count_is_reported_as_blocked_check(client, tmp_path):
    """覆盖CI门禁无效最大失败数量is报告为as被阻断检查场景，断言状态码、持久化结果和副作用符合预期。"""
    repo_path = tmp_path / "invalid-gate-config-target"
    repo_path.mkdir()
    repo_id = "REPO-CI-INVALID-GATE"
    integration_id = "CI-INVALID-GATE"
    suite_id = "SUITE-CI-INVALID-GATE"
    case_id = "FC-CI-INVALID-GATE"
    spec_id = "XSPEC-CI-INVALID-GATE"
    _create_ci_writeback_fixture(
        client,
        provider="local",
        integration_provider="manual",
        repo_id=repo_id,
        integration_id=integration_id,
        suite_id=suite_id,
        case_id=case_id,
        spec_id=spec_id,
        local_path=str(repo_path),
    )

    update_response = client.put(
        f"/api/v1/ci/integrations/{integration_id}",
        json={
            "gates": {"block_on_failure": True, "max_failure_count": "not-an-int"},
            "reporting": {"status_check": False},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert update_response.status_code == 200, update_response.text

    dispatch_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/dispatch",
        json={"dispatch_worker": False},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert dispatch_response.status_code == 202, dispatch_response.text
    batch_id = dispatch_response.json()["batch_id"]

    gate_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/execution-batches/{batch_id}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert gate_response.status_code == 200, gate_response.text
    gate = gate_response.json()
    max_failure_check = next(check for check in gate["checks"] if check["name"] == "max_failure_count")
    assert max_failure_check["status"] == "blocked"
    assert max_failure_check["details"]["raw_value"] == "not-an-int"
    assert gate["writeback"]["status"] == "skipped"


def test_ci_gate_auto_publish_runs_when_batch_becomes_terminal(client, app, monkeypatch):
    """覆盖CI门禁自动发布运行当batch变为终态场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("CI_STATUS_TOKEN", "ci-status-token")
    repo_id = "REPO-CI-AUTO-PUBLISH"
    integration_id = "CI-AUTO-PUBLISH"
    suite_id = "SUITE-CI-AUTO-PUBLISH"
    case_id = "FC-CI-AUTO-PUBLISH"
    spec_id = "XSPEC-CI-AUTO-PUBLISH"
    _create_ci_writeback_fixture(
        client,
        provider="github",
        integration_provider="github_actions",
        repo_id=repo_id,
        integration_id=integration_id,
        suite_id=suite_id,
        case_id=case_id,
        spec_id=spec_id,
    )

    calls: list[dict[str, Any]] = []

    def fake_http_json(
        url: str,
        *,
        method: str,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
        timeout: int = 30,
        redactions: list[str] | None = None,
    ) -> dict[str, Any]:
        """替换真实调用并返回可控的fakehttpjson结果，用于覆盖成功或异常分支。"""
        assert method == "POST"
        call_index = len(calls)
        calls.append({"url": url, "headers": headers, "payload": payload})
        assert "Authorization" in headers
        assert headers["Authorization"].startswith("Bearer ")
        assert payload is not None
        assert payload["context"] == "ai-test-platform/gate"
        assert payload["state"] == "success"
        assert payload["description"]
        target_url = payload.get("target_url")
        if call_index == 0:
            assert target_url is None
        else:
            assert isinstance(target_url, str)
            assert target_url.startswith("http://testserver/api/v1/ci/gate-evaluations/")
        return {
            "provider": "github",
            "url": url,
            "payload": payload,
            "state": payload["state"],
        }

    monkeypatch.setattr(code_repair, "_http_json", fake_http_json)

    dispatch_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/dispatch",
        json={"dispatch_worker": False, "commit_sha": "abc123"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert dispatch_response.status_code == 202, dispatch_response.text
    batch_id = dispatch_response.json()["batch_id"]

    processed = process_pending_execution_jobs_once(
        app.state.session_factory,
        app.state.settings,
        worker_id="pytest-ci-auto-worker",
        max_jobs=10,
    )
    assert processed == 1

    batch_response = client.get(f"/api/v1/execution-batches/{batch_id}")
    assert batch_response.status_code == 200, batch_response.text
    batch = batch_response.json()
    assert batch["summary"]["ci_integration_id"] == integration_id
    assert batch["status"] == "passed"

    gate_list_response = client.get(f"/api/v1/ci/gate-evaluations?batch_id={batch_id}")
    assert gate_list_response.status_code == 200, gate_list_response.text
    gate_rows = gate_list_response.json()
    assert len(gate_rows) == 1
    gate = gate_rows[0]
    assert gate["integration_id"] == integration_id
    assert gate["batch_id"] == batch_id
    assert gate["status"] == "passed"
    assert gate["writeback"]["published"] is True
    assert gate["writeback"]["provider"] == "github"
    assert gate["writeback"]["provider_state"] == "success"
    assert gate["writeback"]["commit_sha"] == "abc123"
    assert gate["writeback"]["target_url"] is None

    status_payload_response = client.get(f"/api/v1/ci/gate-evaluations/{gate['evaluation_id']}/status-payload")
    assert status_payload_response.status_code == 200, status_payload_response.text
    status_payload = status_payload_response.json()
    assert status_payload["payload"]["status_api"]["context"] == "ai-test-platform/gate"
    assert status_payload["payload"]["status_api"]["description"]
    assert status_payload["payload"]["status_api"]["target_url"].startswith(
        f"http://testserver/api/v1/ci/gate-evaluations/{gate['evaluation_id']}/report"
    )
    assert len(calls) == 1
    assert calls[0]["url"].endswith("/statuses/abc123")
    assert calls[0]["headers"]["Authorization"].startswith("Bearer ")
    assert calls[0]["payload"]["state"] == "success"
    assert calls[0]["payload"]["context"] == "ai-test-platform/gate"
    assert calls[0]["payload"].get("target_url") is None

    repeat_gate_response = client.post(
        f"/api/v1/ci/integrations/{integration_id}/execution-batches/{batch_id}/gate",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead,executor"},
    )
    assert repeat_gate_response.status_code == 200, repeat_gate_response.text
    repeat_gate = repeat_gate_response.json()
    assert repeat_gate["evaluation_id"] != gate["evaluation_id"]
    assert repeat_gate["status"] == gate["status"]
    assert repeat_gate["writeback"]["published"] is True


def test_ci_integration_validates_suite_id_on_create_and_update(client, tmp_path):
    """覆盖CIintegration校验suiteidon创建和update场景，断言状态码、持久化结果和副作用符合预期。"""
    create_response = client.post(
        "/api/v1/ci/integrations",
        json={
            "integration_id": "CI-MISSING-SUITE",
            "provider": "manual",
            "trigger": "manual_dispatch",
            "suite_id": "SUITE-MISSING",
            "repository_id": None,
            "status_context": "ai-test-platform/gate",
            "gates": {},
            "reporting": {"status_check": False},
        },
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert create_response.status_code == 404, create_response.text
    assert "test suite" in create_response.json()["detail"]

    repo_path = tmp_path / "suite-validation-target"
    repo_path.mkdir()
    _create_ci_writeback_fixture(
        client,
        provider="local",
        integration_provider="manual",
        repo_id="REPO-CI-SUITE-VALIDATION",
        integration_id="CI-SUITE-VALIDATION",
        suite_id="SUITE-CI-SUITE-VALIDATION",
        case_id="FC-CI-SUITE-VALIDATION",
        spec_id="XSPEC-CI-SUITE-VALIDATION",
        local_path=str(repo_path),
    )

    update_response = client.put(
        "/api/v1/ci/integrations/CI-SUITE-VALIDATION",
        json={"suite_id": "SUITE-MISSING-UPDATE"},
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "qa_lead"},
    )
    assert update_response.status_code == 404, update_response.text
    assert "test suite" in update_response.json()["detail"]


def test_commit_status_blocks_unknown_repository_provider(app):
    """覆盖提交状态阻断未知仓库提供方场景，断言状态码、持久化结果和副作用符合预期。"""
    repository = CodeRepository(
        repo_id="REPO-CI-UNKNOWN-PROVIDER",
        name="Unknown CI target",
        provider="bitbucket",
        default_branch="main",
        remote_url="https://bitbucket.example/acme/widget.git",
        status="active",
        metadata_json={},
        payload_json={},
    )

    with pytest.raises(code_repair.CodeRepairProviderError) as exc_info:
        code_repair.publish_commit_status(
            settings=app.state.settings,
            repository=repository,
            commit_sha="abc123",
            gate_status="passed",
            context="ai-test-platform/gate",
            description="unknown provider status should be blocked",
            target_url="http://testserver/api/v1/ci/gate-evaluations/CIGATE-UNKNOWN",
            metadata={"evaluation_id": "CIGATE-UNKNOWN"},
        )

    assert str(exc_info.value) == (
        "unsupported_commit_status_provider:bitbucket; configure provider as local, github, or gitlab"
    )
