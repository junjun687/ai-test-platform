from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_test_platform.application import code_repair, services
from ai_test_platform.application.code_repair import PullRequestStatusRecord
from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.infrastructure.db.models.code import CodeRepairChange, CodeRepository
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun, RepairApplication, RepairSuggestion
from ai_test_platform.main import create_app
from ai_test_platform.settings import Settings
from conftest import seed_reference_data


def test_github_webhook_signature_validation_and_status_sync(tmp_path, monkeypatch):
    """覆盖GitHubWebhook签名校验和状态同步场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        github_secret="github-webhook-secret",
    )
    repo, change = _seed_code_repair_change(
        client,
        provider="github",
        repo_id="REPO-GITHUB-WEBHOOK-001",
        change_id="CRCH-GITHUB-WEBHOOK-001",
        owner="acme",
        repo_name="widget",
        branch_name="ai-repair/github-webhook",
        pr_number=17,
        pr_url="https://github.com/acme/widget/pull/17",
    )

    monkeypatch.setattr(
        code_repair.GitHubPullRequestProvider,
        "get_pull_request_status",
        lambda self, *, settings, repository, change: PullRequestStatusRecord(
            provider="github",
            pr_url=change.pr_url or "",
            status="merged",
            mergeable=False,
            metadata={
                "state": "closed",
                "merged": True,
                "draft": False,
                "mergeable_state": "clean",
                "head_sha": "head-sha-001",
                "base_ref": "main",
                "branch_protection": {
                    "status": "protected",
                    "required_status_checks_enabled": True,
                    "required_pull_request_reviews_enabled": True,
                    "required_status_checks": {"contexts": ["ci/test"]},
                    "required_pull_request_reviews": {"required_approving_review_count": 1},
                    "restrictions": {"users": ["lead"]},
                },
                "required_checks": {"state": "passed", "required": ["ci/test"], "missing": []},
            },
        ),
    )

    payload = {
        "action": "closed",
        "pull_request": {
            "number": 17,
            "html_url": change.pr_url,
            "merged": True,
            "head": {"ref": change.branch_name, "sha": "head-sha-001"},
            "base": {"ref": "main"},
        },
        "repository": {
            "full_name": "acme/widget",
            "name": "widget",
            "owner": {"login": "acme"},
            "html_url": "https://github.com/acme/widget",
        },
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    rejected = client.post(
        "/api/v1/code-repair/webhooks/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "delivery-github-001",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert rejected.status_code == 401
    assert rejected.json()["detail"] == "github webhook signature verification failed"

    signature = "sha256=" + hmac.new(b"github-webhook-secret", body, hashlib.sha256).hexdigest()
    response = client.post(
        "/api/v1/code-repair/webhooks/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "delivery-github-001",
            "X-Hub-Signature-256": signature,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ignored"] is False
    assert payload["sync_performed"] is True
    assert payload["status"] == "merged"
    assert payload["summary"]["event"] == "pull_request"
    assert payload["summary"]["delivery_id"] == "delivery-github-001"
    assert payload["merge_result"]["pull_request_status"]["metadata"]["branch_protection"]["required_status_checks_enabled"] is True
    assert payload["merge_result"]["remote_gate"]["status"] == "passed"

    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change.change_id))
        assert refreshed_change is not None
        assert refreshed_change.status == "merged"
        assert refreshed_change.merge_result_json["pull_request_status"]["status"] == "merged"
        assert refreshed_change.merge_result_json["webhook_events"][-1]["event"] == "pull_request"
        assert any(ref.startswith("webhook:") for ref in refreshed_change.evidence_refs_json)
        artifact_path = Path(payload["webhook_record_path"])
        assert artifact_path.exists()
        stored = json.loads(artifact_path.read_text(encoding="utf-8"))
        assert stored["summary"]["delivery_id"] == "delivery-github-001"
        assert stored["payload"]["repository"]["full_name"] == "acme/widget"


def test_gitlab_webhook_token_validation_and_status_sync(tmp_path, monkeypatch):
    """覆盖GitLabWebhook令牌校验和状态同步场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        gitlab_secret="gitlab-webhook-secret",
    )
    _, change = _seed_code_repair_change(
        client,
        provider="gitlab",
        repo_id="REPO-GITLAB-WEBHOOK-001",
        change_id="CRCH-GITLAB-WEBHOOK-001",
        project_path="acme/widget",
        branch_name="ai-repair/gitlab-webhook",
        pr_number=23,
        pr_url="https://gitlab.com/acme/widget/-/merge_requests/23",
    )

    monkeypatch.setattr(
        code_repair.GitLabPullRequestProvider,
        "get_pull_request_status",
        lambda self, *, settings, repository, change: PullRequestStatusRecord(
            provider="gitlab",
            pr_url=change.pr_url or "",
            status="merged",
            mergeable=True,
            metadata={
                "state": "merged",
                "draft": False,
                "detailed_merge_status": "mergeable",
                "sha": "head-sha-002",
                "source_branch": change.branch_name,
                "target_branch": "main",
                "branch_protection": {
                    "status": "protected",
                    "name": "main",
                    "push_access_levels": [{"access_level": 30}],
                    "merge_access_levels": [{"access_level": 40}],
                    "allowed_to_push": [{"user_id": 1001}],
                    "allowed_to_merge": [{"group_id": 2001}],
                    "allowed_to_unprotect": [{"group_id": 2002}],
                    "allow_force_push": False,
                    "code_owner_approval_required": True,
                    "merge_method": "merge",
                    "deploy_key_id": 321,
                },
                "required_checks": {
                    "state": "passed",
                    "required": ["head_pipeline", "merge_status"],
                    "missing": [],
                },
            },
        ),
    )

    payload = {
        "object_kind": "merge_request",
        "object_attributes": {
            "action": "close",
            "iid": 23,
            "url": change.pr_url,
            "source_branch": change.branch_name,
            "target_branch": "main",
            "state": "merged",
            "last_commit": {"id": "head-sha-002"},
        },
        "merge_request": {
            "iid": 23,
            "web_url": change.pr_url,
            "source_branch": change.branch_name,
            "target_branch": "main",
            "state": "merged",
            "sha": "head-sha-002",
        },
        "project": {
            "id": 991,
            "path_with_namespace": "acme/widget",
            "name_with_namespace": "Acme / Widget",
            "web_url": "https://gitlab.com/acme/widget",
        },
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    response = client.post(
        "/api/v1/code-repair/webhooks/gitlab",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Gitlab-Event": "Merge Request Hook",
            "X-Gitlab-Event-UUID": "delivery-gitlab-001",
            "X-Gitlab-Token": "gitlab-webhook-secret",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ignored"] is False
    assert payload["sync_performed"] is True
    assert payload["status"] == "merged"
    assert payload["summary"]["event"] == "merge_request"
    assert payload["summary"]["delivery_id"] == "delivery-gitlab-001"
    assert payload["merge_result"]["pull_request_status"]["metadata"]["branch_protection"]["merge_method"] == "merge"
    assert payload["merge_result"]["remote_gate"]["status"] == "passed"

    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change.change_id))
        assert refreshed_change is not None
        assert refreshed_change.status == "merged"
        assert refreshed_change.merge_result_json["pull_request_status"]["status"] == "merged"
        assert refreshed_change.merge_result_json["webhook_events"][-1]["event"] == "merge_request"
        artifact_path = Path(payload["webhook_record_path"])
        assert artifact_path.exists()
        stored = json.loads(artifact_path.read_text(encoding="utf-8"))
        assert stored["summary"]["event"] == "merge_request"
        assert stored["payload"]["project"]["path_with_namespace"] == "acme/widget"


def test_github_check_run_webhook_matches_change_by_head_sha(tmp_path, monkeypatch):
    """覆盖GitHub检查运行Webhook匹配变更byheadsha场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        github_secret="github-webhook-secret",
    )
    _seed_code_repair_change(
        client,
        provider="github",
        repo_id="REPO-GITHUB-CHECK-RUN-001",
        change_id="CRCH-GITHUB-CHECK-RUN-001",
        owner="acme",
        repo_name="widget",
        branch_name="ai-repair/github-check-run",
        pr_number=27,
        pr_url="https://github.com/acme/widget/pull/27",
        head_sha="head-sha-003",
    )

    monkeypatch.setattr(
        code_repair.GitHubPullRequestProvider,
        "get_pull_request_status",
        lambda self, *, settings, repository, change: PullRequestStatusRecord(
            provider="github",
            pr_url=change.pr_url or "",
            status="open",
            mergeable=True,
            metadata={
                "state": "open",
                "merged": False,
                "draft": False,
                "mergeable_state": "clean",
                "head_sha": "head-sha-003",
                "base_ref": "main",
                "branch_protection": {
                    "status": "protected",
                    "required_status_checks_enabled": True,
                    "required_pull_request_reviews_enabled": True,
                    "required_status_checks": {"contexts": ["ci/test"]},
                    "required_pull_request_reviews": {"required_approving_review_count": 1},
                    "restrictions": {"users": ["lead"]},
                },
                "required_checks": {"state": "passed", "required": ["ci/test"], "missing": []},
            },
        ),
    )

    payload = {
        "action": "completed",
        "check_run": {
            "head_sha": "head-sha-003",
            "head_branch": "ai-repair/github-check-run",
            "status": "completed",
            "conclusion": "success",
            "html_url": "https://github.com/acme/widget/actions/runs/1001",
        },
        "repository": {
            "full_name": "acme/widget",
            "name": "widget",
            "owner": {"login": "acme"},
            "html_url": "https://github.com/acme/widget",
        },
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = "sha256=" + hmac.new(b"github-webhook-secret", body, hashlib.sha256).hexdigest()

    response = client.post(
        "/api/v1/code-repair/webhooks/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "check_run",
            "X-GitHub-Delivery": "delivery-github-check-run-001",
            "X-Hub-Signature-256": signature,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ignored"] is False
    assert payload["sync_performed"] is True
    assert payload["summary"]["event"] == "check_run"
    assert payload["summary"]["status_hint"] == "success"
    assert payload["merge_result"]["pull_request_status"]["metadata"]["head_sha"] == "head-sha-003"

    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(
            select(CodeRepairChange).where(CodeRepairChange.change_id == "CRCH-GITHUB-CHECK-RUN-001")
        )
        assert refreshed_change is not None
        assert refreshed_change.merge_result_json["pull_request_status"]["metadata"]["head_sha"] == "head-sha-003"
        assert refreshed_change.merge_result_json["webhook_events"][-1]["event"] == "check_run"


def test_github_pull_request_review_webhook_marks_approval_status(tmp_path, monkeypatch):
    """覆盖GitHub拉取请求复核Webhookmarks审批状态场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        github_secret="github-webhook-secret",
    )
    _seed_code_repair_change(
        client,
        provider="github",
        repo_id="REPO-GITHUB-REVIEW-001",
        change_id="CRCH-GITHUB-REVIEW-001",
        owner="acme",
        repo_name="widget",
        branch_name="ai-repair/github-review",
        pr_number=29,
        pr_url="https://github.com/acme/widget/pull/29",
        head_sha="head-sha-005",
    )

    monkeypatch.setattr(
        code_repair.GitHubPullRequestProvider,
        "get_pull_request_status",
        lambda self, *, settings, repository, change: PullRequestStatusRecord(
            provider="github",
            pr_url=change.pr_url or "",
            status="open",
            mergeable=True,
            metadata={
                "state": "open",
                "merged": False,
                "draft": False,
                "mergeable_state": "clean",
                "head_sha": "head-sha-005",
                "base_ref": "main",
                "branch_protection": {
                    "status": "protected",
                    "required_status_checks_enabled": True,
                    "required_pull_request_reviews_enabled": True,
                    "required_signatures_enabled": True,
                    "required_signatures": {"status": "passed", "required": True, "enabled": True},
                },
                "required_checks": {"state": "passed", "required": ["ci/test"], "missing": []},
                "approval_policy": {"status": "passed", "required": True},
                "required_signatures": {"status": "passed", "required": True, "enabled": True},
                "merge_gate": {"status": "passed", "can_merge": True, "blockers": []},
            },
        ),
    )

    payload = {
        "action": "submitted",
        "review": {
            "state": "approved",
            "html_url": "https://github.com/acme/widget/pull/29#pullrequestreview-1",
            "commit_id": "head-sha-005",
        },
        "pull_request": {
            "number": 29,
            "html_url": "https://github.com/acme/widget/pull/29",
            "head": {"ref": "ai-repair/github-review", "sha": "head-sha-005"},
            "base": {"ref": "main"},
        },
        "repository": {
            "full_name": "acme/widget",
            "name": "widget",
            "owner": {"login": "acme"},
            "html_url": "https://github.com/acme/widget",
        },
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = "sha256=" + hmac.new(b"github-webhook-secret", body, hashlib.sha256).hexdigest()

    response = client.post(
        "/api/v1/code-repair/webhooks/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request_review",
            "X-GitHub-Delivery": "delivery-github-review-001",
            "X-Hub-Signature-256": signature,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ignored"] is False
    assert payload["sync_performed"] is True
    assert payload["summary"]["event"] == "pull_request_review"
    assert payload["summary"]["status_hint"] == "approved"
    assert payload["merge_result"]["pull_request_status"]["metadata"]["branch_protection"]["required_signatures"]["status"] == "passed"

    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(
            select(CodeRepairChange).where(CodeRepairChange.change_id == "CRCH-GITHUB-REVIEW-001")
        )
        assert refreshed_change is not None
        assert refreshed_change.merge_result_json["webhook_events"][-1]["status_hint"] == "approved"


def test_webhook_sync_failure_persists_error_into_merge_result(tmp_path, monkeypatch):
    """覆盖Webhook同步失败持久化错误写入合并结果场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        github_secret="github-webhook-secret",
    )
    _, change = _seed_code_repair_change(
        client,
        provider="github",
        repo_id="REPO-GITHUB-WEBHOOK-SYNC-FAIL-001",
        change_id="CRCH-GITHUB-WEBHOOK-SYNC-FAIL-001",
        owner="acme",
        repo_name="widget",
        branch_name="ai-repair/github-webhook-failure",
        pr_number=31,
        pr_url="https://github.com/acme/widget/pull/31",
    )
    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(
            select(CodeRepairChange).where(CodeRepairChange.change_id == change.change_id)
        )
        assert refreshed_change is not None
        refreshed_change.merge_result_json = {
            "pull_request": {
                "provider": "github",
                "pr_number": 31,
                "pr_url": "https://github.com/acme/widget/pull/31",
            },
            "pull_request_status": {
                "provider": "github",
                "pr_url": "https://github.com/acme/widget/pull/31",
                "status": "open",
                "mergeable": True,
                "metadata": {
                    "branch_protection": {
                        "status": "protected",
                        "required_signatures_enabled": True,
                        "required_signatures": {"status": "passed", "required": True, "enabled": True},
                    },
                    "required_checks": {"state": "passed", "required": ["ci/test"], "missing": []},
                    "approval_policy": {"status": "passed", "required": True},
                    "required_signatures": {"status": "passed", "required": True, "enabled": True},
                },
            },
        }
        session.commit()

    def _sync_failure(session, run_id, change_id, actor, settings=None):  # noqa: ANN001
        """封装测试中的同步失败辅助步骤，让用例只关注被验证行为。"""
        change = session.scalar(select(CodeRepairChange).where(CodeRepairChange.change_id == change_id))
        assert change is not None
        change.merge_result_json = {
            **(change.merge_result_json or {}),
            "remote_gate": {"status": "passed", "can_merge": True, "blockers": []},
        }
        session.commit()
        raise HTTPException(status_code=503, detail="remote status sync unavailable")

    monkeypatch.setattr(services, "sync_code_repair_change_status", _sync_failure)

    payload = {
        "action": "opened",
        "pull_request": {
            "number": 31,
            "html_url": "https://github.com/acme/widget/pull/31",
            "head": {"ref": "ai-repair/github-webhook-failure", "sha": "head-sha-004"},
            "base": {"ref": "main"},
        },
        "repository": {
            "full_name": "acme/widget",
            "name": "widget",
            "owner": {"login": "acme"},
            "html_url": "https://github.com/acme/widget",
        },
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = "sha256=" + hmac.new(b"github-webhook-secret", body, hashlib.sha256).hexdigest()

    response = client.post(
        "/api/v1/code-repair/webhooks/github",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "delivery-github-sync-fail-001",
            "X-Hub-Signature-256": signature,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["action"] == "recorded"
    assert payload["sync_performed"] is False
    assert payload["status"] == "sync_failed"
    assert payload["merge_result"]["webhook_sync_error"] == "remote status sync unavailable"
    assert payload["merge_result"]["remote_gate"]["status"] == "passed"

    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(
            select(CodeRepairChange).where(CodeRepairChange.change_id == "CRCH-GITHUB-WEBHOOK-SYNC-FAIL-001")
        )
        assert refreshed_change is not None
        assert refreshed_change.merge_result_json["webhook_sync_error"] == "remote status sync unavailable"
        assert refreshed_change.merge_result_json["last_webhook_event"]["delivery_id"] == "delivery-github-sync-fail-001"
        assert refreshed_change.merge_result_json["remote_gate"]["status"] == "passed"


def test_gitlab_merge_request_approval_webhook_marks_status_hint(tmp_path, monkeypatch):
    """覆盖GitLab合并请求审批Webhookmarks状态hint场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        gitlab_secret="gitlab-webhook-secret",
    )
    _, change = _seed_code_repair_change(
        client,
        provider="gitlab",
        repo_id="REPO-GITLAB-APPROVAL-001",
        change_id="CRCH-GITLAB-APPROVAL-001",
        project_path="acme/widget",
        branch_name="ai-repair/gitlab-approval",
        pr_number=35,
        pr_url="https://gitlab.com/acme/widget/-/merge_requests/35",
        head_sha="head-sha-006",
    )

    monkeypatch.setattr(
        code_repair.GitLabPullRequestProvider,
        "get_pull_request_status",
        lambda self, *, settings, repository, change: PullRequestStatusRecord(
            provider="gitlab",
            pr_url=change.pr_url or "",
            status="opened",
            mergeable=True,
            metadata={
                "state": "opened",
                "draft": False,
                "detailed_merge_status": "mergeable",
                "sha": "head-sha-006",
                "source_branch": change.branch_name,
                "target_branch": "main",
                "branch_protection": {
                    "status": "protected",
                    "name": "main",
                    "push_access_levels": [{"access_level": 30}],
                    "merge_access_levels": [{"access_level": 40}],
                    "allowed_to_merge": [{"group_id": 2001}],
                    "allowed_to_unprotect": [{"group_id": 2002}],
                    "allow_force_push": False,
                    "code_owner_approval_required": True,
                    "merge_method": "merge",
                    "deploy_key_id": 321,
                },
                "required_checks": {
                    "state": "passed",
                    "required": ["head_pipeline", "merge_status"],
                    "missing": [],
                },
                "approval_policy": {
                    "status": "passed",
                    "required": True,
                    "approvals_left": 0,
                },
                "merge_gate": {"status": "passed", "can_merge": True, "blockers": []},
            },
        ),
    )

    payload = {
        "object_kind": "merge_request",
        "object_attributes": {
            "action": "approved",
            "iid": 35,
            "url": change.pr_url,
            "source_branch": change.branch_name,
            "target_branch": "main",
            "state": "opened",
            "last_commit": {"id": "head-sha-006"},
        },
        "merge_request": {
            "iid": 35,
            "web_url": change.pr_url,
            "source_branch": change.branch_name,
            "target_branch": "main",
            "state": "opened",
            "sha": "head-sha-006",
        },
        "project": {
            "id": 992,
            "path_with_namespace": "acme/widget",
            "name_with_namespace": "Acme / Widget",
            "web_url": "https://gitlab.com/acme/widget",
        },
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    response = client.post(
        "/api/v1/code-repair/webhooks/gitlab",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Gitlab-Event": "Merge Request Hook",
            "X-Gitlab-Event-UUID": "delivery-gitlab-approval-001",
            "X-Gitlab-Token": "gitlab-webhook-secret",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ignored"] is False
    assert payload["sync_performed"] is True
    assert payload["summary"]["event"] == "merge_request"
    assert payload["summary"]["status_hint"] == "approved"
    assert payload["merge_result"]["pull_request_status"]["metadata"]["branch_protection"]["code_owner_approval_required"] is True

    with client.app.state.session_factory() as session:
        refreshed_change = session.scalar(
            select(CodeRepairChange).where(CodeRepairChange.change_id == "CRCH-GITLAB-APPROVAL-001")
        )
        assert refreshed_change is not None
        assert refreshed_change.merge_result_json["webhook_events"][-1]["status_hint"] == "approved"


def _client(
    tmp_path,
    *,
    auth_required: bool,
    github_secret: str | None = None,
    gitlab_secret: str | None = None,
) -> TestClient:
    """装配绑定测试数据库和依赖覆盖的 FastAPI 测试客户端。"""
    database_path = tmp_path / "code_repair_webhooks.db"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{database_path}",
        artifact_root=str(tmp_path / "artifacts"),
        auth_required=auth_required,
        auth_dev_headers_enabled=False,
        code_repair_github_webhook_secret=github_secret,
        code_repair_gitlab_webhook_secret=gitlab_secret,
    )
    app = create_app(settings)
    assert app.state.engine is not None
    Base.metadata.create_all(bind=app.state.engine)
    assert app.state.session_factory is not None
    with app.state.session_factory() as session:
        seed_reference_data(session)
    return TestClient(app)


def _seed_code_repair_change(
    client: TestClient,
    *,
    provider: str,
    repo_id: str,
    change_id: str,
    branch_name: str,
    pr_number: int,
    pr_url: str,
    head_sha: str | None = None,
    owner: str | None = None,
    repo_name: str | None = None,
    project_path: str | None = None,
) -> tuple[CodeRepository, CodeRepairChange]:
    """准备seedcoderepair变更测试数据，供后续 API 调用、worker 流程或断言复用。"""
    assert client.app.state.session_factory is not None
    with client.app.state.session_factory() as session:
        repository = CodeRepository(
            repo_id=repo_id,
            name=repo_name or "Webhook Target",
            provider=provider,
            default_branch="main",
            local_path=None,
            remote_url=(
                f"https://github.com/{owner or 'acme'}/{repo_name or 'widget'}.git"
                if provider == "github"
                else f"https://gitlab.com/{project_path or 'acme/widget'}.git"
            ),
            auth_secret_ref=None,
            status="active",
            metadata_json={
                "owner": owner or "acme",
                "repo": repo_name or "widget",
                "project_path": project_path or "acme/widget",
            },
            payload_json={},
        )
        run = ExecutionRun(
            run_id=f"RUN-{change_id}",
            trace_id=f"TRACE-{change_id}",
            case_id="FC-WEBHOOK-001",
            case_version=1,
            executor="hercules",
            env_id="web_test_env",
            status="running",
            data_bundle_ids_json=[],
            artifacts_json={},
            metrics_json={},
        )
        suggestion = RepairSuggestion(
            suggestion_id=f"RS-{change_id}",
            run_id=run.run_id,
            case_id=run.case_id,
            type="content_update",
            summary="Generated webhook test repair suggestion",
            proposed_changes_json=[],
            risk="low",
            requires_review=True,
            dry_run_allowed=True,
            status="proposed",
            payload_json={},
        )
        application = RepairApplication(
            application_id=f"RAPP-{change_id}",
            suggestion_id=suggestion.suggestion_id,
            run_id=run.run_id,
            case_id=run.case_id,
            status="applied",
            applied=True,
            patch_preview_json=[],
            evidence_refs_json=[],
            result_json={},
            payload_json={},
        )
        change = CodeRepairChange(
            change_id=change_id,
            application_id=application.application_id,
            run_id=run.run_id,
            suggestion_id=suggestion.suggestion_id,
            repo_id=repository.repo_id,
            branch_name=branch_name,
            base_branch="main",
            status="pr_opened",
            patch_json=[],
            changed_files_json=[],
            diff_path=None,
            validation_json={},
            pr_url=pr_url,
            merge_result_json={
                "pull_request": {
                    "provider": provider,
                    "pr_number": pr_number,
                    "pr_url": pr_url,
                    **({"head_sha": head_sha} if head_sha else {}),
                },
                "pull_request_status": {
                    "provider": provider,
                    "pr_url": pr_url,
                    "status": "open",
                    "mergeable": True,
                    "metadata": {
                        **({"head_sha": head_sha} if head_sha else {}),
                    },
                }
            },
            worker_command_id=None,
            approval_id=None,
            created_by="pytest",
            evidence_refs_json=[],
            payload_json={},
            error=None,
        )
        session.add_all([repository, run, suggestion, application, change])
        session.commit()
        return repository, change
