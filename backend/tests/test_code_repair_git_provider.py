from __future__ import annotations

import json
import shutil
import subprocess
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest

from ai_test_platform.application import code_repair
from ai_test_platform.application.code_repair import (
    CodeRepairCredentialVault,
    CodeRepairProviderError,
    GitHubPullRequestProvider,
    GitLabPullRequestProvider,
    apply_patch_to_controlled_worktree,
    resolve_secret_ref,
)
from ai_test_platform.infrastructure.db.models.code import CodeRepairChange, CodeRepository
from ai_test_platform.settings import Settings


def test_resolve_secret_ref_supports_env_secret_ref_and_map(monkeypatch):
    """覆盖解析密钥引用支持环境变量密钥引用和映射表场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("GITHUB_TOKEN_FOR_TEST", "env-token")
    monkeypatch.setenv("CODE_REPAIR_SECRET_GITHUB_MAIN", "normalized-token")
    settings = Settings(
        code_repair_secret_map_json=json.dumps(
            {
                "env:GITHUB_TOKEN_FOR_TEST": "mapped-env-token",
                "secret_ref:github/main": "mapped-token",
                "secret_ref:github/webhook": "mapped-webhook-token",
            }
        ),
        code_repair_github_webhook_secret="secret_ref:github/webhook",
    )
    vault = CodeRepairCredentialVault(settings)

    assert resolve_secret_ref(settings, "env:GITHUB_TOKEN_FOR_TEST") == "mapped-env-token"
    assert resolve_secret_ref(settings, "secret_ref:github/main") == "mapped-token"
    assert resolve_secret_ref(settings, "secret_ref:missing/path") is None
    assert vault.resolve_webhook_secret("github") == "mapped-webhook-token"

    with pytest.raises(CodeRepairProviderError):
        resolve_secret_ref(Settings(code_repair_secret_map_json="{not-json"), "secret_ref:github/main")


def test_provider_http_errors_redact_secret_values(monkeypatch, tmp_path):
    """覆盖提供方httperrorsredact密钥values场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("GITHUB_TOKEN_FOR_PROVIDER_TEST", "provider-token")
    settings = Settings(artifact_root=str(tmp_path / "artifacts"))
    repository = CodeRepository(
        repo_id="REPO-GITHUB-REDACT-001",
        name="GitHub redact target",
        provider="github",
        default_branch="main",
        local_path=str(tmp_path / "source"),
        remote_url="https://github.com/acme/widget.git",
        auth_secret_ref="env:GITHUB_TOKEN_FOR_PROVIDER_TEST",
        status="active",
        metadata_json={"owner": "acme", "repo": "widget"},
        payload_json={},
    )
    change = _change("CRCH-GITHUB-REDACT-001", repository.repo_id, branch_name="ai-repair/github-redact")

    def fake_urlopen(request, timeout=30):
        """替换真实调用并返回可控的fakeurlopen结果，用于覆盖成功或异常分支。"""
        raise HTTPError(
            getattr(request, "full_url", "https://api.github.com/repos/acme/widget"),
            401,
            "unauthorized provider-token",
            hdrs=None,
            fp=BytesIO(b"provider-token leaked in body"),
        )

    monkeypatch.setattr(code_repair, "urlopen", fake_urlopen)

    provider = GitHubPullRequestProvider()
    with pytest.raises(CodeRepairProviderError) as exc_info:
        provider.get_pull_request_status(settings=settings, repository=repository, change=change)

    assert "provider-token" not in str(exc_info.value)


def test_unknown_pull_request_provider_is_blocked(tmp_path):
    """覆盖未知拉取请求提供方is被阻断场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(artifact_root=str(tmp_path / "artifacts"))
    repository = CodeRepository(
        repo_id="REPO-UNKNOWN-PROVIDER-001",
        name="Unsupported provider target",
        provider="bitbucket",
        default_branch="main",
        local_path=str(tmp_path / "source"),
        remote_url="https://example.invalid/acme/widget.git",
        status="active",
        metadata_json={},
        payload_json={},
    )
    change = _change("CRCH-UNKNOWN-PROVIDER-001", repository.repo_id, branch_name="ai-repair/fallback-provider")

    provider = code_repair.get_pull_request_provider("bitbucket")
    with pytest.raises(CodeRepairProviderError, match="unsupported_pull_request_provider:bitbucket"):
        provider.open_pull_request(
            settings=settings,
            repository=repository,
            change=change,
            title="Fallback repair",
            body="Recorded fallback PR.",
            draft=True,
            metadata={"actor": "pytest"},
        )

    with pytest.raises(CodeRepairProviderError, match="unsupported_pull_request_provider:bitbucket"):
        provider.get_pull_request_status(settings=settings, repository=repository, change=change)

    with pytest.raises(CodeRepairProviderError, match="unsupported_pull_request_provider:bitbucket"):
        provider.merge_pull_request(
            settings=settings,
            repository=repository,
            change=change,
            metadata={"actor": "pytest"},
        )


def test_github_provider_commits_pushes_opens_status_and_merges(monkeypatch, tmp_path):
    """覆盖GitHub提供方提交推送打开状态和合并场景，断言状态码、持久化结果和副作用符合预期。"""
    _require_git()
    monkeypatch.setenv("GITHUB_TOKEN_FOR_PROVIDER_TEST", "provider-token")
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        code_repair_git_author_name="Pytest Repair Bot",
        code_repair_git_author_email="pytest@example.local",
    )
    source_repo = _create_source_repo(tmp_path / "source")
    bare_remote = tmp_path / "remote.git"
    _git(None, "init", "--bare", str(bare_remote))

    repository = CodeRepository(
        repo_id="REPO-GITHUB-PROVIDER-001",
        name="GitHub provider target",
        provider="github",
        default_branch="main",
        local_path=str(source_repo),
        remote_url="https://github.com/acme/widget.git",
        auth_secret_ref="env:GITHUB_TOKEN_FOR_PROVIDER_TEST",
        status="active",
        metadata_json={"push_remote": str(bare_remote)},
        payload_json={},
    )
    change = _change("CRCH-GITHUB-PROVIDER-001", repository.repo_id, branch_name="ai-repair/github-provider")
    result = apply_patch_to_controlled_worktree(
        settings=settings,
        repository=repository,
        change=change,
        patch_entries=[
            {
                "operation": "replace_text",
                "file_path": "src/app.py",
                "find": "old login copy",
                "replace": "stable login copy",
            }
        ],
    )
    change.patch_json = result.patch
    change.changed_files_json = result.changed_files
    change.diff_path = str(result.diff_path)
    change.validation_json = result.validation

    calls: list[dict[str, Any]] = []

    def fake_http_json(url: str, *, method: str, headers: dict[str, str], payload=None, timeout=30, redactions=None):
        """替换真实调用并返回可控的fakehttpjson结果，用于覆盖成功或异常分支。"""
        calls.append({"url": url, "method": method, "headers": headers, "payload": payload})
        assert headers["Authorization"] == "Bearer provider-token"
        if method == "POST":
            assert payload["head"] == change.branch_name
            return {"number": 42, "html_url": "https://github.com/acme/widget/pull/42"}
        if method == "GET":
            if url.endswith("/branches/main/protection"):
                return {
                    "required_status_checks": {
                        "enforcement_level": "non_admins",
                        "contexts": ["ci/test"],
                        "checks": [{"context": "lint", "app_slug": "github-actions", "strict": True}],
                        "url": "https://api.github.com/repos/acme/widget/branches/main/protection/required_status_checks",
                    },
                    "required_pull_request_reviews": {
                        "required_approving_review_count": 2,
                        "dismiss_stale_reviews": True,
                        "require_code_owner_reviews": True,
                        "require_last_push_approval": True,
                        "bypass_pull_request_allowances": {"users": ["bot"]},
                        "dismissal_restrictions": {"users": ["lead"]},
                        "url": "https://api.github.com/repos/acme/widget/branches/main/protection/required_pull_request_reviews",
                    },
                    "restrictions": {"users": ["alice"], "teams": ["platform"], "apps": ["dependabot"]},
                    "enforce_admins": {"enabled": True},
                    "required_linear_history": {"enabled": True},
                    "required_conversation_resolution": {"enabled": True},
                    "allow_force_pushes": {"enabled": False},
                    "allow_deletions": {"enabled": True},
                    "block_creations": {"enabled": False},
                    "lock_branch": {"enabled": False},
                    "allow_fork_syncing": {"enabled": True},
                }
            if url.endswith("/branches/main/protection/required_signatures"):
                return {
                    "enabled": True,
                    "url": "https://api.github.com/repos/acme/widget/branches/main/protection/required_signatures",
                }
            if url.endswith("/commits/abc123"):
                return {
                    "sha": "abc123",
                    "commit": {
                        "verification": {
                            "verified": True,
                            "reason": "valid",
                            "verified_at": "2026-06-16T09:59:00Z",
                        }
                    },
                }
            if url.endswith("/pulls/42/reviews"):
                return [
                    {
                        "id": 101,
                        "user": {"login": "alice"},
                        "state": "APPROVED",
                        "commit_id": "abc123",
                        "submitted_at": "2026-06-16T10:00:00Z",
                    },
                    {
                        "id": 102,
                        "user": {"login": "bob"},
                        "state": "APPROVED",
                        "commit_id": "abc123",
                        "submitted_at": "2026-06-16T11:00:00Z",
                    },
                ]
            if url.endswith(f"/commits/abc123/status"):
                return {"state": "success", "statuses": [{"context": "ci/test", "state": "success"}]}
            if url.endswith(f"/commits/abc123/check-runs"):
                return {"check_runs": [{"name": "lint", "status": "completed", "conclusion": "success"}]}
            return {
                "state": "open",
                "merged": False,
                "mergeable": True,
                "mergeable_state": "clean",
                "html_url": "https://github.com/acme/widget/pull/42",
                "head": {"sha": "abc123"},
                "base": {"ref": "main"},
            }
        if method == "PUT":
            assert payload["merge_method"] == "merge"
            return {"merged": True, "sha": "merge-sha"}
        raise AssertionError(f"unexpected method {method}")

    monkeypatch.setattr(code_repair, "_http_json", fake_http_json)

    provider = GitHubPullRequestProvider()
    record = provider.open_pull_request(
        settings=settings,
        repository=repository,
        change=change,
        title="Repair login copy",
        body="Generated repair.",
        draft=True,
        metadata={"actor": "pytest"},
    )
    assert record.pr_number == 42
    assert record.pr_url == "https://github.com/acme/widget/pull/42"
    assert _git_bare_output(bare_remote, "rev-parse", f"refs/heads/{change.branch_name}")

    pull_request_record = Path(record.metadata["record_path"]).read_text(encoding="utf-8")
    assert "provider-token" not in pull_request_record
    assert "commit_sha" in record.metadata

    change.pr_url = record.pr_url
    change.merge_result_json = {
        "pull_request": {
            "provider": record.provider,
            "pr_number": record.pr_number,
            "pr_url": record.pr_url,
        }
    }
    status_record = provider.get_pull_request_status(settings=settings, repository=repository, change=change)
    assert status_record.status == "open"
    assert status_record.mergeable is True
    github_branch_protection = status_record.metadata["branch_protection"]
    assert github_branch_protection["required_status_checks_enabled"] is True
    assert github_branch_protection["required_status_checks"]["enforcement_level"] == "non_admins"
    assert github_branch_protection["required_status_checks"]["contexts"] == ["ci/test"]
    assert github_branch_protection["required_status_checks"]["checks"][0]["app_slug"] == "github-actions"
    assert github_branch_protection["required_pull_request_reviews_enabled"] is True
    assert github_branch_protection["required_pull_request_reviews"]["required_approving_review_count"] == 2
    assert github_branch_protection["required_pull_request_reviews"]["require_code_owner_reviews"] is True
    assert github_branch_protection["restrictions"]["teams"] == ["platform"]
    assert github_branch_protection["allow_force_pushes_enabled"] is False
    assert github_branch_protection["allow_deletions_enabled"] is True
    assert github_branch_protection["required_signatures_enabled"] is True
    assert github_branch_protection["required_signatures"]["status"] == "passed"
    assert github_branch_protection["required_signatures"]["verified"] is True
    assert status_record.metadata["approval_policy"]["status"] == "passed"
    assert status_record.metadata["approval_policy"]["approving_review_count"] == 2
    assert status_record.metadata["required_signatures"]["status"] == "passed"
    assert status_record.metadata["merge_gate"]["status"] == "passed"
    assert status_record.metadata["merge_gate"]["can_merge"] is True

    merge_record = provider.merge_pull_request(
        settings=settings,
        repository=repository,
        change=change,
        metadata={"merge_method": "merge"},
    )
    assert merge_record.status == "merged"
    assert merge_record.metadata["sha"] == "merge-sha"
    assert {call["method"] for call in calls} == {"POST", "GET", "PUT"}


def test_remote_clone_creates_controlled_worktree_when_local_path_missing(tmp_path):
    """覆盖远端克隆创建受控工作树当本地路径缺失场景，断言状态码、持久化结果和副作用符合预期。"""
    _require_git()
    settings = Settings(artifact_root=str(tmp_path / "artifacts"))
    source_repo = _create_source_repo(tmp_path / "source")
    bare_remote = tmp_path / "remote.git"
    _git(None, "init", "--bare", str(bare_remote))
    _git(source_repo, "remote", "add", "origin", str(bare_remote))
    _git(source_repo, "push", "origin", "main")

    repository = CodeRepository(
        repo_id="REPO-GITHUB-REMOTE-CLONE-001",
        name="GitHub remote clone target",
        provider="github",
        default_branch="main",
        local_path=None,
        remote_url=str(bare_remote),
        auth_secret_ref=None,
        status="active",
        metadata_json={},
        payload_json={},
    )
    change = _change("CRCH-GITHUB-REMOTE-CLONE-001", repository.repo_id, branch_name="ai-repair/remote-clone")

    result = apply_patch_to_controlled_worktree(
        settings=settings,
        repository=repository,
        change=change,
        patch_entries=[
            {
                "operation": "replace_text",
                "file_path": "src/app.py",
                "find": "old login copy",
                "replace": "stable login copy",
            }
        ],
    )

    source_metadata = result.validation["source_metadata"]
    assert source_metadata["mode"] == "remote_clone"
    assert source_metadata["provider"] == "github"
    assert Path(source_metadata["source_path"]).exists()
    assert result.validation["worktree_applied"] is True
    assert "stable login copy" in (Path(result.validation["worktree_path"]) / "src" / "app.py").read_text(encoding="utf-8")
    assert "old login copy" in (source_repo / "src" / "app.py").read_text(encoding="utf-8")
    assert result.changed_files[0]["path"] == "src/app.py"


def test_gitlab_provider_uses_private_token_and_merge_request_api(monkeypatch, tmp_path):
    """覆盖GitLab提供方使用私有令牌和合并请求API场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("GITLAB_TOKEN_FOR_PROVIDER_TEST", "gitlab-token")
    settings = Settings(artifact_root=str(tmp_path / "artifacts"))
    repository = CodeRepository(
        repo_id="REPO-GITLAB-PROVIDER-001",
        name="GitLab provider target",
        provider="gitlab",
        default_branch="main",
        local_path=str(tmp_path / "source"),
        remote_url="git@gitlab.com:group/subgroup/widget.git",
        auth_secret_ref="env:GITLAB_TOKEN_FOR_PROVIDER_TEST",
        status="active",
        metadata_json={"push_remote": str(tmp_path / "remote.git")},
        payload_json={},
    )
    change = _change("CRCH-GITLAB-PROVIDER-001", repository.repo_id, branch_name="ai-repair/gitlab-provider")
    monkeypatch.setattr(
        code_repair,
        "_commit_and_push_controlled_worktree",
        lambda *_, **__: {
            "commit_sha": "commit-sha",
            "pushed_branch": change.branch_name,
            "push_remote": "<redacted>",
            "worktree_path": str(tmp_path / "worktree"),
        },
    )

    calls: list[dict[str, Any]] = []

    def fake_http_json(url: str, *, method: str, headers: dict[str, str], payload=None, timeout=30, redactions=None):
        """替换真实调用并返回可控的fakehttpjson结果，用于覆盖成功或异常分支。"""
        calls.append({"url": url, "method": method, "headers": headers, "payload": payload})
        assert headers["PRIVATE-TOKEN"] == "gitlab-token"
        if method == "POST":
            assert url.endswith("/projects/group%2Fsubgroup%2Fwidget/merge_requests")
            assert payload["source_branch"] == change.branch_name
            return {"iid": 7, "web_url": "https://gitlab.com/group/subgroup/widget/-/merge_requests/7"}
        if method == "GET":
            if url.endswith("/protected_branches/main"):
                return {
                    "name": "main",
                    "push_access_levels": [{"access_level": 30, "access_level_description": "Developer"}],
                    "merge_access_levels": [{"access_level": 40, "access_level_description": "Maintainer"}],
                    "unprotect_access_levels": [{"access_level": 40, "access_level_description": "Maintainer"}],
                    "allowed_to_push": [{"user_id": 1001, "access_level": 30}],
                    "allowed_to_merge": [{"group_id": 2001, "access_level": 40}],
                    "allowed_to_unprotect": [{"group_id": 2002, "access_level": 40}],
                    "allow_force_push": False,
                    "code_owner_approval_required": True,
                    "merge_method": "merge",
                    "deploy_key_id": 321,
                }
            if url.endswith("/merge_requests/7/approvals"):
                return {
                    "approvals_required": 1,
                    "approvals_left": 0,
                    "approved_by": [
                        {
                            "user": {"id": 1001, "username": "maintainer", "name": "Maintainer"},
                            "state": "approved",
                        }
                    ],
                    "rules": [
                        {
                            "id": 1,
                            "name": "default",
                            "rule_type": "regular",
                            "approvals_required": 1,
                            "approved": True,
                            "eligible_approvers": [
                                {"id": 1001, "username": "maintainer", "name": "Maintainer"}
                            ],
                            "users": [{"id": 1001, "username": "maintainer", "name": "Maintainer"}],
                            "groups": [{"id": 2001, "name": "Platform", "full_path": "acme/platform"}],
                            "contains_hidden_groups": False,
                            "applies_to_all_protected_branches": True,
                            "protected_branches": [{"name": "main"}],
                        }
                    ],
                }
            return {
                "iid": 7,
                "state": "opened",
                "detailed_merge_status": "mergeable",
                "head_pipeline": {"status": "success"},
                "web_url": "https://gitlab.com/group/subgroup/widget/-/merge_requests/7",
                "sha": "commit-sha",
                "source_branch": change.branch_name,
                "target_branch": "main",
            }
        if method == "PUT":
            return {"iid": 7, "state": "merged", "sha": "merge-sha", "merged_at": "2026-06-16T00:00:00Z"}
        raise AssertionError(f"unexpected method {method}")

    monkeypatch.setattr(code_repair, "_http_json", fake_http_json)

    provider = GitLabPullRequestProvider()
    record = provider.open_pull_request(
        settings=settings,
        repository=repository,
        change=change,
        title="Repair login copy",
        body="Generated repair.",
        draft=True,
        metadata={"actor": "pytest"},
    )
    assert record.pr_number == 7
    assert record.title.startswith("Draft:")
    change.pr_url = record.pr_url
    change.merge_result_json = {
        "pull_request": {
            "provider": record.provider,
            "pr_number": record.pr_number,
            "pr_url": record.pr_url,
        }
    }

    status_record = provider.get_pull_request_status(settings=settings, repository=repository, change=change)
    assert status_record.status == "opened"
    assert status_record.mergeable is True
    gitlab_branch_protection = status_record.metadata["branch_protection"]
    assert gitlab_branch_protection["status"] == "protected"
    assert gitlab_branch_protection["push_access_levels"][0]["access_level"] == 30
    assert gitlab_branch_protection["allowed_to_merge"][0]["group_id"] == 2001
    assert gitlab_branch_protection["allowed_to_unprotect"][0]["group_id"] == 2002
    assert gitlab_branch_protection["code_owner_approval_required"] is True
    assert gitlab_branch_protection["merge_method"] == "merge"
    assert gitlab_branch_protection["deploy_key_id"] == 321
    assert status_record.metadata["approval_policy"]["status"] == "passed"
    assert status_record.metadata["approval_policy"]["approvals_left"] == 0
    assert status_record.metadata["approval_policy"]["approval_rules_count"] == 1
    assert status_record.metadata["approval_policy"]["approval_rules"][0]["rule_type"] == "regular"
    assert status_record.metadata["approval_policy"]["approval_rules"][0]["groups"][0]["group_id"] == 2001
    assert status_record.metadata["merge_gate"]["status"] == "passed"

    merge_record = provider.merge_pull_request(settings=settings, repository=repository, change=change, metadata={})
    assert merge_record.status == "merged"
    assert {call["method"] for call in calls} == {"POST", "GET", "PUT"}


def _require_git() -> None:
    """封装测试中的requiregit辅助步骤，让用例只关注被验证行为。"""
    if shutil.which("git") is None:
        pytest.skip("git is required for provider tests")


def _create_source_repo(path: Path) -> Path:
    """准备创建源repo测试数据，供后续 API 调用、worker 流程或断言复用。"""
    path.mkdir(parents=True)
    _git(path, "init")
    _git(path, "checkout", "-B", "main")
    _git(path, "config", "user.name", "Pytest")
    _git(path, "config", "user.email", "pytest@example.local")
    source = path / "src" / "app.py"
    source.parent.mkdir(parents=True)
    source.write_text("def label():\n    return 'old login copy'\n", encoding="utf-8")
    _git(path, "add", "--all")
    _git(path, "commit", "-m", "initial")
    return path


def _change(change_id: str, repo_id: str, *, branch_name: str) -> CodeRepairChange:
    """封装测试中的变更辅助步骤，让用例只关注被验证行为。"""
    return CodeRepairChange(
        change_id=change_id,
        application_id=f"RAPP-{change_id}",
        run_id=f"RUN-{change_id}",
        suggestion_id=f"RS-{change_id}",
        repo_id=repo_id,
        branch_name=branch_name,
        base_branch="main",
        status="worktree_applied",
        patch_json=[],
        changed_files_json=[],
        diff_path=None,
        validation_json={},
        pr_url=None,
        merge_result_json={},
        worker_command_id=None,
        approval_id=None,
        created_by="pytest",
        evidence_refs_json=[],
        payload_json={},
        error=None,
    )


def _git(cwd: Path | None, *args: str) -> str:
    """封装测试中的git辅助步骤，让用例只关注被验证行为。"""
    command = ["git", *args] if cwd is None else ["git", "-C", str(cwd), *args]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def _git_bare_output(repo: Path, *args: str) -> str:
    """封装测试中的gitbareoutput辅助步骤，让用例只关注被验证行为。"""
    result = subprocess.run(["git", "--git-dir", str(repo), *args], check=True, capture_output=True, text=True)
    return result.stdout.strip()
