from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    CodeRepairChangeCreateResult,
    CodeRepairChangeRead,
    CodeRepairChangeRequest,
    CodeRepairMergeCommandRequest,
    CodeRepairMergeRequest,
    CodeRepairOpenPullRequestCommandRequest,
    CodeRepairOpenPullRequestRequest,
    CodeRepairRegressionRequest,
    CodeRepairStatusSyncRequest,
    CodeRepairWebhookRead,
    ExecutionRunBatchCreateRequest,
    ExecutionRunBatchCreateResult,
    TestSuiteDispatchRequest,
    WorkerCommandCreate,
    WorkerCommandRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.code_repository import load_code_repository as _load_code_repository
from ai_test_platform.application.common import bind_session_tenant, make_id
from ai_test_platform.application.execution_run import load_execution_run_record as _load_execution_run_record
from ai_test_platform.application.functional_case_builders import _safe_business_id
from ai_test_platform.domain.enums import ApprovalStatus, AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.code import CodeRepository, CodeRepairChange
from ai_test_platform.infrastructure.db.models.execution import ExecutionBatch, ExecutionRun, RepairApplication, RepairSuggestion
from ai_test_platform.infrastructure.db.models.governance import ApprovalRequest
from ai_test_platform.infrastructure.storage.artifacts import sync_artifact_path
from ai_test_platform.settings import Settings


from importlib import import_module

from ai_test_platform.application.code_repair_remote_gates import (
    _all_optional_check_runs_passed,
    _check_state_failed,
    _check_state_passed,
    _code_repair_remote_gate_summary,
    _github_approval_policy_summary,
    _github_branch_protection_summary,
    _github_branch_restrictions_summary,
    _github_check_runs_state,
    _github_commit_signature_summary,
    _github_enabled_value,
    _github_required_contexts,
    _github_required_pull_request_reviews_summary,
    _github_required_signatures_summary,
    _github_required_status_checks_checks,
    _github_required_status_checks_summary,
    _gitlab_approval_groups_summary,
    _gitlab_approval_people_summary,
    _gitlab_approval_policy_summary,
    _gitlab_approval_rules_summary,
    _gitlab_branch_protection_summary,
)

IGNORED_WORKTREE_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    "__pycache__",
}


@dataclass(frozen=True)
class WorktreeApplyResult:
    patch: list[dict[str, Any]]
    changed_files: list[dict[str, Any]]
    diff_path: Path
    manifest_path: Path
    validation: dict[str, Any]


@dataclass(frozen=True)
class PullRequestRecord:
    provider: str
    pr_number: int
    pr_url: str
    title: str
    body: str
    draft: bool
    metadata: dict[str, Any]


@dataclass(frozen=True)
class MergeRecord:
    provider: str
    pr_url: str
    status: str
    metadata: dict[str, Any]


@dataclass(frozen=True)
class PullRequestStatusRecord:
    provider: str
    pr_url: str
    status: str
    mergeable: bool | None
    metadata: dict[str, Any]


@dataclass(frozen=True)
class CommitStatusRecord:
    provider: str
    repository_id: str
    commit_sha: str
    gate_status: str
    provider_state: str
    context: str
    description: str
    target_url: str | None
    request: dict[str, Any]
    response: dict[str, Any]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class CodeRepairCredentialVault:
    settings: Settings

    def resolve_secret_ref(self, secret_ref: str | None) -> str | None:
        """从显式 secret_ref、仓库配置和环境变量中解析代码修复密钥。"""
        return _resolve_code_repair_secret_ref(self.settings, secret_ref)

    def resolve_repository_token(self, repository: CodeRepository) -> str:
        """解析仓库操作 token，并按提供方规则避免把明文写入记录。"""
        token = self.resolve_secret_ref(repository.auth_secret_ref)
        if not token:
            raise CodeRepairProviderError("auth_secret_ref_not_resolved")
        return token

    def resolve_webhook_secret(self, provider: str) -> str | None:
        """解析代码修复 Webhook 签名密钥，供回调验签使用。"""
        provider_name = provider.strip().lower()
        if provider_name == "github":
            return self._resolve_provider_webhook_secret(self.settings.code_repair_github_webhook_secret)
        if provider_name == "gitlab":
            return self._resolve_provider_webhook_secret(self.settings.code_repair_gitlab_webhook_secret)
        return None

    def _resolve_provider_webhook_secret(self, secret_value: str | None) -> str | None:
        """从请求、配置、密钥引用和默认值中解析提供方 Webhook 密钥，没有可用值时返回降级结果或显式错误。"""
        if secret_value is None:
            return None
        value = secret_value.strip()
        if not value:
            return None
        if value.startswith("env:") or value.startswith("secret_ref:"):
            return self.resolve_secret_ref(value)
        return value


class CodeRepairProviderError(RuntimeError):
    pass


CreateWorkerCommandFn = Callable[[Session, WorkerCommandCreate, ActorContext], WorkerCommandRead]
CreateExecutionRunsFromExecutableSpecsFn = Callable[
    [Session, ExecutionRunBatchCreateRequest, ActorContext],
    ExecutionRunBatchCreateResult,
]
DispatchTestSuiteFn = Callable[[Session, str, TestSuiteDispatchRequest, ActorContext], ExecutionRunBatchCreateResult]
GetExecutionBatchDetailFn = Callable[[Session, str], Any]
PullRequestProviderGetter = Callable[[str | None], Any]
SyncCodeRepairChangeStatusFn = Callable[
    [Session, str, str, ActorContext],
    CodeRepairChangeRead,
]


class PullRequestProvider(Protocol):
    provider_name: str

    def open_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        title: str,
        body: str,
        draft: bool,
        metadata: dict[str, Any],
    ) -> PullRequestRecord:
        """定义打开远端 PR/MR 的提供方接口，具体平台实现负责提交请求。"""
        ...

    def merge_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        metadata: dict[str, Any],
    ) -> MergeRecord:
        """定义合并远端 PR/MR 的提供方接口，保留门禁检查由服务层控制。"""
        ...

    def get_pull_request_status(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
    ) -> PullRequestStatusRecord:
        """定义查询远端 PR/MR 状态的提供方接口，供同步 worker 更新平台记录。"""
        ...


class LocalPullRequestProvider:
    provider_name = "local"

    def open_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        title: str,
        body: str,
        draft: bool,
        metadata: dict[str, Any],
    ) -> PullRequestRecord:
        """打开拉取请求远端流程并记录 URL、编号和提供方返回的状态。"""
        artifact_dir = code_repair_artifact_dir(settings, change.change_id)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        pr_number = _stable_pr_number(change.change_id)
        pr_url = f"local-pr://{repository.repo_id}/{pr_number}"
        record = {
            "provider": self.provider_name,
            "repo_id": repository.repo_id,
            "change_id": change.change_id,
            "application_id": change.application_id,
            "suggestion_id": change.suggestion_id,
            "pr_number": pr_number,
            "pr_url": pr_url,
            "title": title,
            "body": body,
            "draft": draft,
            "base_branch": change.base_branch,
            "branch_name": change.branch_name,
            "worktree_path": (change.validation_json or {}).get("worktree_path"),
            "diff_path": change.diff_path,
            "metadata": metadata,
        }
        path = artifact_dir / "pull-request.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        sync_artifact_path(settings, path)
        return PullRequestRecord(
            provider=self.provider_name,
            pr_number=pr_number,
            pr_url=pr_url,
            title=title,
            body=body,
            draft=draft,
            metadata={**metadata, "record_path": str(path)},
        )

    def merge_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        metadata: dict[str, Any],
    ) -> MergeRecord:
        """在门禁满足后合并拉取请求，并把远端结果同步回平台记录。"""
        artifact_dir = code_repair_artifact_dir(settings, change.change_id)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        pr_url = change.pr_url or f"local-pr://{repository.repo_id}/{_stable_pr_number(change.change_id)}"
        record = {
            "provider": self.provider_name,
            "repo_id": repository.repo_id,
            "change_id": change.change_id,
            "pr_url": pr_url,
            "status": "merged",
            "base_branch": change.base_branch,
            "branch_name": change.branch_name,
            "worktree_path": (change.validation_json or {}).get("worktree_path"),
            "diff_path": change.diff_path,
            "metadata": metadata,
        }
        path = artifact_dir / "merge.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        sync_artifact_path(settings, path)
        return MergeRecord(
            provider=self.provider_name,
            pr_url=pr_url,
            status="merged",
            metadata={**metadata, "record_path": str(path)},
        )

    def get_pull_request_status(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
    ) -> PullRequestStatusRecord:
        """按标识读取拉取请求状态记录；缺失时保持调用方约定的错误或空值语义。"""
        merge = dict((change.merge_result_json or {}).get("merge") or {})
        status_value = "merged" if merge.get("status") == "merged" or change.status == "merged" else "open"
        return PullRequestStatusRecord(
            provider=self.provider_name,
            pr_url=change.pr_url or f"local-pr://{repository.repo_id}/{_stable_pr_number(change.change_id)}",
            status=status_value,
            mergeable=status_value == "open",
            metadata={"source": "local_provider", "merged": status_value == "merged"},
        )


class GitHubPullRequestProvider:
    provider_name = "github"

    def open_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        title: str,
        body: str,
        draft: bool,
        metadata: dict[str, Any],
    ) -> PullRequestRecord:
        """打开拉取请求远端流程并记录 URL、编号和提供方返回的状态。"""
        token = _resolve_repository_token(settings, repository)
        owner, repo = _github_owner_repo(repository)
        api_base = _github_api_base(repository)
        commit = _commit_and_push_controlled_worktree(
            settings,
            repository,
            change,
            title=title,
            provider_name=self.provider_name,
            token=token,
            username="x-access-token",
        )
        response = _provider_json_request(
            f"{api_base}/repos/{quote(owner)}/{quote(repo)}/pulls",
            method="POST",
            provider=self.provider_name,
            token=token,
            payload={
                "title": title,
                "head": change.branch_name,
                "base": change.base_branch,
                "body": body,
                "draft": draft,
            },
            timeout=settings.code_repair_api_timeout_seconds,
        )
        pr_number = int(response.get("number") or 0)
        pr_url = str(response.get("html_url") or response.get("url") or "")
        if pr_number <= 0 or not pr_url:
            raise CodeRepairProviderError("github_pull_request_response_missing_number_or_url")
        record_path = _write_provider_record(
            settings,
            change,
            "pull-request.json",
            {
                "provider": self.provider_name,
                "repo_id": repository.repo_id,
                "owner": owner,
                "repo": repo,
                "change_id": change.change_id,
                "pr_number": pr_number,
                "pr_url": pr_url,
                "title": title,
                "draft": draft,
                "base_branch": change.base_branch,
                "branch_name": change.branch_name,
                "commit_sha": commit["commit_sha"],
                "metadata": _safe_provider_metadata(metadata),
            },
        )
        return PullRequestRecord(
            provider=self.provider_name,
            pr_number=pr_number,
            pr_url=pr_url,
            title=title,
            body=body,
            draft=draft,
            metadata={
                **_safe_provider_metadata(metadata),
                **commit,
                "record_path": str(record_path),
                "api_owner": owner,
                "api_repo": repo,
            },
        )

    def get_pull_request_status(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
    ) -> PullRequestStatusRecord:
        """按标识读取拉取请求状态记录；缺失时保持调用方约定的错误或空值语义。"""
        token = _resolve_repository_token(settings, repository)
        owner, repo = _github_owner_repo(repository)
        api_base = _github_api_base(repository)
        pr_number = _pull_request_number(change)
        response = _provider_json_request(
            f"{api_base}/repos/{quote(owner)}/{quote(repo)}/pulls/{pr_number}",
            method="GET",
            provider=self.provider_name,
            token=token,
            timeout=settings.code_repair_api_timeout_seconds,
        )
        state = str(response.get("state") or "unknown")
        merged = bool(response.get("merged") or False)
        mergeable = response.get("mergeable")
        mergeable_state = response.get("mergeable_state")
        head_sha = (response.get("head") or {}).get("sha") if isinstance(response.get("head"), dict) else None
        base_ref = (response.get("base") or {}).get("ref") if isinstance(response.get("base"), dict) else None
        remote_gates = _github_remote_gates(
            token=token,
            api_base=api_base,
            owner=owner,
            repo=repo,
            base_branch=str(base_ref or change.base_branch),
            head_sha=str(head_sha or ""),
            pr_number=pr_number,
            pr_status=state,
            mergeable=bool(mergeable) if isinstance(mergeable, bool) else None,
            mergeable_state=str(mergeable_state) if mergeable_state else None,
            timeout=settings.code_repair_api_timeout_seconds,
        )
        status_value = "merged" if merged else state
        return PullRequestStatusRecord(
            provider=self.provider_name,
            pr_url=str(response.get("html_url") or change.pr_url or ""),
            status=status_value,
            mergeable=bool(mergeable) if isinstance(mergeable, bool) else None,
            metadata={
                "pr_number": pr_number,
                "state": state,
                "merged": merged,
                "draft": bool(response.get("draft") or False),
                "mergeable_state": mergeable_state,
                "head_sha": head_sha,
                "base_ref": base_ref,
                **remote_gates,
            },
        )

    def merge_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        metadata: dict[str, Any],
    ) -> MergeRecord:
        """在门禁满足后合并拉取请求，并把远端结果同步回平台记录。"""
        status_record = self.get_pull_request_status(settings=settings, repository=repository, change=change)
        if status_record.status != "open":
            raise CodeRepairProviderError(f"github_pull_request_not_open:{status_record.status}")
        token = _resolve_repository_token(settings, repository)
        owner, repo = _github_owner_repo(repository)
        api_base = _github_api_base(repository)
        pr_number = _pull_request_number(change)
        merge_method = str(metadata.get("merge_method") or "merge")
        response = _provider_json_request(
            f"{api_base}/repos/{quote(owner)}/{quote(repo)}/pulls/{pr_number}/merge",
            method="PUT",
            provider=self.provider_name,
            token=token,
            payload={
                "commit_title": str(metadata.get("commit_title") or f"Merge code repair {change.change_id}"),
                "merge_method": merge_method,
            },
            timeout=settings.code_repair_api_timeout_seconds,
        )
        merged = bool(response.get("merged") or False)
        if not merged:
            raise CodeRepairProviderError(str(response.get("message") or "github_pull_request_merge_rejected"))
        record_path = _write_provider_record(
            settings,
            change,
            "merge.json",
            {
                "provider": self.provider_name,
                "repo_id": repository.repo_id,
                "change_id": change.change_id,
                "pr_number": pr_number,
                "pr_url": status_record.pr_url or change.pr_url,
                "status": "merged",
                "sha": response.get("sha"),
                "merge_method": merge_method,
                "metadata": _safe_provider_metadata(metadata),
            },
        )
        return MergeRecord(
            provider=self.provider_name,
            pr_url=status_record.pr_url or change.pr_url or "",
            status="merged",
            metadata={
                **_safe_provider_metadata(metadata),
                "record_path": str(record_path),
                "sha": response.get("sha"),
                "merge_method": merge_method,
            },
        )


class GitLabPullRequestProvider:
    provider_name = "gitlab"

    def open_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        title: str,
        body: str,
        draft: bool,
        metadata: dict[str, Any],
    ) -> PullRequestRecord:
        """打开拉取请求远端流程并记录 URL、编号和提供方返回的状态。"""
        token = _resolve_repository_token(settings, repository)
        project = _gitlab_project(repository)
        api_base = _gitlab_api_base(repository)
        effective_title = title if not draft or title.lower().startswith(("draft:", "wip:")) else f"Draft: {title}"
        commit = _commit_and_push_controlled_worktree(
            settings,
            repository,
            change,
            title=title,
            provider_name=self.provider_name,
            token=token,
            username="oauth2",
        )
        response = _provider_json_request(
            f"{api_base}/projects/{quote(project, safe='')}/merge_requests",
            method="POST",
            provider=self.provider_name,
            token=token,
            payload={
                "source_branch": change.branch_name,
                "target_branch": change.base_branch,
                "title": effective_title,
                "description": body,
                "remove_source_branch": False,
                "draft": draft,
            },
            timeout=settings.code_repair_api_timeout_seconds,
        )
        pr_number = int(response.get("iid") or response.get("id") or 0)
        pr_url = str(response.get("web_url") or response.get("url") or "")
        if pr_number <= 0 or not pr_url:
            raise CodeRepairProviderError("gitlab_merge_request_response_missing_iid_or_url")
        record_path = _write_provider_record(
            settings,
            change,
            "pull-request.json",
            {
                "provider": self.provider_name,
                "repo_id": repository.repo_id,
                "project": project,
                "change_id": change.change_id,
                "mr_iid": pr_number,
                "pr_url": pr_url,
                "title": effective_title,
                "draft": draft,
                "base_branch": change.base_branch,
                "branch_name": change.branch_name,
                "commit_sha": commit["commit_sha"],
                "metadata": _safe_provider_metadata(metadata),
            },
        )
        return PullRequestRecord(
            provider=self.provider_name,
            pr_number=pr_number,
            pr_url=pr_url,
            title=effective_title,
            body=body,
            draft=draft,
            metadata={
                **_safe_provider_metadata(metadata),
                **commit,
                "record_path": str(record_path),
                "api_project": project,
            },
        )

    def get_pull_request_status(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
    ) -> PullRequestStatusRecord:
        """按标识读取拉取请求状态记录；缺失时保持调用方约定的错误或空值语义。"""
        token = _resolve_repository_token(settings, repository)
        project = _gitlab_project(repository)
        api_base = _gitlab_api_base(repository)
        mr_iid = _pull_request_number(change)
        response = _provider_json_request(
            f"{api_base}/projects/{quote(project, safe='')}/merge_requests/{mr_iid}",
            method="GET",
            provider=self.provider_name,
            token=token,
            timeout=settings.code_repair_api_timeout_seconds,
        )
        state = str(response.get("state") or "unknown")
        detailed_merge_status = response.get("detailed_merge_status") or response.get("merge_status")
        mergeable = detailed_merge_status in {"mergeable", "can_be_merged"}
        remote_gates = _gitlab_remote_gates(
            token=token,
            api_base=api_base,
            project=project,
            target_branch=str(response.get("target_branch") or change.base_branch),
            response=response,
            timeout=settings.code_repair_api_timeout_seconds,
        )
        return PullRequestStatusRecord(
            provider=self.provider_name,
            pr_url=str(response.get("web_url") or change.pr_url or ""),
            status="merged" if state == "merged" else state,
            mergeable=mergeable,
            metadata={
                "mr_iid": mr_iid,
                "state": state,
                "draft": bool(response.get("draft") or response.get("work_in_progress") or False),
                "detailed_merge_status": detailed_merge_status,
                "sha": response.get("sha"),
                "source_branch": response.get("source_branch"),
                "target_branch": response.get("target_branch"),
                **remote_gates,
            },
        )

    def merge_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        metadata: dict[str, Any],
    ) -> MergeRecord:
        """在门禁满足后合并拉取请求，并把远端结果同步回平台记录。"""
        status_record = self.get_pull_request_status(settings=settings, repository=repository, change=change)
        if status_record.status != "opened":
            raise CodeRepairProviderError(f"gitlab_merge_request_not_opened:{status_record.status}")
        token = _resolve_repository_token(settings, repository)
        project = _gitlab_project(repository)
        api_base = _gitlab_api_base(repository)
        mr_iid = _pull_request_number(change)
        response = _provider_json_request(
            f"{api_base}/projects/{quote(project, safe='')}/merge_requests/{mr_iid}/merge",
            method="PUT",
            provider=self.provider_name,
            token=token,
            payload={
                "should_remove_source_branch": bool(metadata.get("remove_source_branch") or False),
                "squash": bool(metadata.get("squash") or False),
            },
            timeout=settings.code_repair_api_timeout_seconds,
        )
        state = str(response.get("state") or "")
        if state not in {"merged", "merge"} and not response.get("merged_at"):
            raise CodeRepairProviderError(str(response.get("message") or "gitlab_merge_request_merge_rejected"))
        record_path = _write_provider_record(
            settings,
            change,
            "merge.json",
            {
                "provider": self.provider_name,
                "repo_id": repository.repo_id,
                "change_id": change.change_id,
                "mr_iid": mr_iid,
                "pr_url": status_record.pr_url or change.pr_url,
                "status": "merged",
                "sha": response.get("sha"),
                "metadata": _safe_provider_metadata(metadata),
            },
        )
        return MergeRecord(
            provider=self.provider_name,
            pr_url=status_record.pr_url or change.pr_url or "",
            status="merged",
            metadata={
                **_safe_provider_metadata(metadata),
                "record_path": str(record_path),
                "sha": response.get("sha"),
            },
        )


class UnsupportedPullRequestProvider:
    def __init__(self, provider_name: str) -> None:
        """保存UnsupportedPullRequestProvider运行所需的依赖和配置，供后续方法复用。"""
        self.provider_name = provider_name or "unknown"

    def _raise_unsupported(self) -> None:
        """对未支持的 PR 提供方抛出显式错误，避免记录成看似成功的 fallback。"""
        raise CodeRepairProviderError(
            f"unsupported_pull_request_provider:{self.provider_name}; configure provider as local, github, or gitlab"
        )

    def open_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        title: str,
        body: str,
        draft: bool,
        metadata: dict[str, Any],
    ) -> PullRequestRecord:
        """打开拉取请求远端流程并记录 URL、编号和提供方返回的状态。"""
        self._raise_unsupported()

    def merge_pull_request(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
        metadata: dict[str, Any],
    ) -> MergeRecord:
        """在门禁满足后合并拉取请求，并把远端结果同步回平台记录。"""
        self._raise_unsupported()

    def get_pull_request_status(
        self,
        *,
        settings: Settings,
        repository: CodeRepository,
        change: CodeRepairChange,
    ) -> PullRequestStatusRecord:
        """按标识读取拉取请求状态记录；缺失时保持调用方约定的错误或空值语义。"""
        self._raise_unsupported()


def code_repair_artifact_dir(settings: Settings, change_id: str) -> Path:
    """返回代码修复变更的产物目录，并确保路径位于平台 artifact 根目录下。"""
    return Path(settings.artifact_root).expanduser().resolve() / "code-repairs" / change_id


def resolve_secret_ref(settings: Settings, secret_ref: str | None) -> str | None:
    """从请求、配置、密钥引用和默认值中解析密钥 ref，没有可用值时返回降级结果或显式错误。"""
    return _resolve_code_repair_secret_ref(settings, secret_ref)


def resolve_provider_webhook_secret(settings: Settings, provider: str) -> str | None:
    """从请求、配置、密钥引用和默认值中解析提供方 Webhook 密钥，没有可用值时返回降级结果或显式错误。"""
    return CodeRepairCredentialVault(settings).resolve_webhook_secret(provider)


def _resolve_code_repair_secret_ref(settings: Settings, secret_ref: str | None) -> str | None:
    """按 secret_ref、仓库 ID 和环境变量候选解析代码修复密钥。"""
    if not secret_ref:
        return None
    value = secret_ref.strip()
    if not value:
        return None

    secret_map = _secret_map(settings.code_repair_secret_map_json)
    for candidate in _secret_lookup_candidates(value):
        if candidate in secret_map:
            return str(secret_map[candidate])
    for env_name in _secret_environment_candidates(value):
        env_value = os.environ.get(env_name)
        if env_value is not None:
            return env_value
    return None


def get_pull_request_provider(provider_name: str | None) -> PullRequestProvider:
    """按标识读取拉取请求提供方记录；缺失时保持调用方约定的错误或空值语义。"""
    normalized_name = str(provider_name or "").strip().lower()
    if normalized_name in {"", "local"}:
        return LocalPullRequestProvider()
    if normalized_name == "github":
        return GitHubPullRequestProvider()
    if normalized_name == "gitlab":
        return GitLabPullRequestProvider()
    return UnsupportedPullRequestProvider(normalized_name or "unknown")


def _resolve_repository_token(settings: Settings, repository: CodeRepository) -> str:
    """从请求、配置、密钥引用和默认值中解析仓库令牌，没有可用值时返回降级结果或显式错误。"""
    return CodeRepairCredentialVault(settings).resolve_repository_token(repository)


def publish_commit_status(
    *,
    settings: Settings,
    repository: CodeRepository,
    commit_sha: str,
    gate_status: str,
    context: str,
    description: str,
    target_url: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> CommitStatusRecord:
    """把平台 CI 门禁结果发布到 GitHub/GitLab commit status；未知提供方会显式阻断。"""
    repository_provider = str(repository.provider or "").strip().lower()
    effective_provider = repository_provider or "unknown"
    sha = commit_sha.strip()
    if not sha:
        raise CodeRepairProviderError("ci_commit_sha_required")
    metadata_dict = dict(metadata or {})
    description_text = description.strip()
    if repository_provider == "gitlab":
        description_value = description_text[:255]
    elif repository_provider == "github":
        description_value = description_text[:140]
    else:
        description_value = description_text
    request_payload: dict[str, Any] = {
        "state": _commit_status_state(repository_provider, gate_status),
        "context": context.strip() or "ai-test-platform/gate",
        "description": description_value,
    }
    if target_url:
        request_payload["target_url"] = target_url

    if repository_provider not in {"local", "github", "gitlab"}:
        raise CodeRepairProviderError(
            f"unsupported_commit_status_provider:{effective_provider}; configure provider as local, github, or gitlab"
        )

    if repository_provider == "local":
        record_path = _local_commit_status_record_path(settings, repository, sha, metadata_dict)
        record_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "provider": effective_provider,
            "repository_id": repository.repo_id,
            "commit_sha": sha,
            "gate_status": gate_status,
            "provider_state": str(request_payload["state"]),
            "context": str(request_payload["context"]),
            "description": str(request_payload["description"]),
            "target_url": target_url,
            "request": dict(request_payload),
            "metadata": _safe_provider_metadata(metadata_dict),
            "status": "recorded",
            "fallback_mode": "local",
        }
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        sync_artifact_path(settings, record_path)
        record_metadata = {
            **_safe_provider_metadata(metadata_dict),
            "record_path": str(record_path),
            "fallback_mode": "local",
        }
        return CommitStatusRecord(
            provider=effective_provider,
            repository_id=repository.repo_id,
            commit_sha=sha,
            gate_status=gate_status,
            provider_state=str(request_payload["state"]),
            context=str(request_payload["context"]),
            description=str(request_payload["description"]),
            target_url=target_url,
            request=dict(request_payload),
            response={
                "provider": effective_provider,
                "record_path": str(record_path),
                "status": "recorded",
                "fallback_mode": record_metadata["fallback_mode"],
            },
            metadata=record_metadata,
        )

    token = _resolve_repository_token(settings, repository)
    if repository_provider == "github":
        owner, repo = _github_owner_repo(repository)
        api_base = _github_api_base(repository)
        response = _provider_json_request(
            f"{api_base}/repos/{quote(owner)}/{quote(repo)}/statuses/{quote(sha, safe='')}",
            method="POST",
            provider="github",
            token=token,
            payload=request_payload,
            timeout=settings.code_repair_api_timeout_seconds,
        )
        record_metadata = {
            **_safe_provider_metadata(metadata or {}),
            "api_owner": owner,
            "api_repo": repo,
        }
    else:
        project = _gitlab_project(repository)
        api_base = _gitlab_api_base(repository)
        response = _provider_json_request(
            f"{api_base}/projects/{quote(project, safe='')}/statuses/{quote(sha, safe='')}",
            method="POST",
            provider="gitlab",
            token=token,
            payload=request_payload,
            timeout=settings.code_repair_api_timeout_seconds,
        )
        record_metadata = {
            **_safe_provider_metadata(metadata or {}),
            "api_project": project,
        }

    return CommitStatusRecord(
        provider=repository_provider,
        repository_id=repository.repo_id,
        commit_sha=sha,
        gate_status=gate_status,
        provider_state=str(request_payload["state"]),
        context=str(request_payload["context"]),
        description=str(request_payload["description"]),
        target_url=target_url,
        request=dict(request_payload),
        response=response if isinstance(response, dict) else {"raw": response},
        metadata=record_metadata,
    )


def _commit_status_state(provider: str, gate_status: str) -> str:
    """执行或封装提交状态 state操作，并把凭据、输出和错误限制在受控范围内。"""
    normalized_status = gate_status.strip().lower()
    if provider == "gitlab":
        return {
            "passed": "success",
            "failed": "failed",
            "blocked": "pending",
            "inconclusive": "failed",
        }.get(normalized_status, "failed")
    return {
        "passed": "success",
        "failed": "failure",
        "blocked": "pending",
        "inconclusive": "error",
    }.get(normalized_status, "error")


@lru_cache(maxsize=32)
def _secret_map(secret_map_json: str | None) -> dict[str, Any]:
    """读取代码修复密钥映射配置，过滤非法条目。"""
    if not secret_map_json:
        return {}
    try:
        parsed = json.loads(secret_map_json)
    except json.JSONDecodeError as exc:
        raise CodeRepairProviderError("code_repair_secret_map_json_invalid") from exc
    if not isinstance(parsed, dict):
        raise CodeRepairProviderError("code_repair_secret_map_json_must_be_object")
    return parsed


def _secret_lookup_candidates(secret_ref_value: str) -> list[str]:
    """生成 secret_ref 的查找候选键，兼容仓库级和全局级配置。"""
    candidates: list[str] = []
    if secret_ref_value.startswith("env:"):
        env_name = secret_ref_value.removeprefix("env:").strip()
        if env_name:
            candidates.extend([secret_ref_value, env_name])
        return candidates
    if secret_ref_value.startswith("secret_ref:"):
        ref_value = secret_ref_value.removeprefix("secret_ref:").strip()
        candidates.append(secret_ref_value)
        if ref_value:
            candidates.append(ref_value)
        env_name = _secret_ref_env_name(ref_value)
        candidates.append(env_name)
        return candidates
    candidates.append(secret_ref_value)
    return candidates


def _secret_environment_candidates(secret_ref_value: str) -> list[str]:
    """生成 secret_ref 可匹配的环境变量名称候选。"""
    if secret_ref_value.startswith("env:"):
        env_name = secret_ref_value.removeprefix("env:").strip()
        return [env_name] if env_name else []
    if secret_ref_value.startswith("secret_ref:"):
        ref_value = secret_ref_value.removeprefix("secret_ref:").strip()
        return [_secret_ref_env_name(ref_value)] if ref_value else []
    return [secret_ref_value]


def _secret_ref_env_name(secret_ref_value: str) -> str:
    """把 secret_ref 转换为规范化环境变量名。"""
    safe = re.sub(r"[^A-Za-z0-9]+", "_", secret_ref_value.strip()).strip("_").upper()
    if not safe:
        raise CodeRepairProviderError("secret_ref_empty")
    return f"CODE_REPAIR_SECRET_{safe}"


def _commit_and_push_controlled_worktree(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    *,
    title: str,
    provider_name: str,
    token: str,
    username: str,
) -> dict[str, Any]:
    """执行或封装提交推送 controlled 工作树操作，并把凭据、输出和错误限制在受控范围内。"""
    worktree_path = _validated_git_worktree_path(change)
    artifact_dir = code_repair_artifact_dir(settings, change.change_id)
    _git_run(worktree_path, "config", "user.name", settings.code_repair_git_author_name, timeout=settings.code_repair_git_timeout_seconds)
    _git_run(worktree_path, "config", "user.email", settings.code_repair_git_author_email, timeout=settings.code_repair_git_timeout_seconds)
    _git_run(worktree_path, "checkout", "-B", change.branch_name, timeout=settings.code_repair_git_timeout_seconds)
    _git_run(worktree_path, "add", "--all", timeout=settings.code_repair_git_timeout_seconds)
    if not _has_staged_git_changes(worktree_path, settings):
        raise CodeRepairProviderError("controlled_worktree_has_no_staged_changes")

    commit_message = "\n\n".join(
        [
            title.strip() or f"Code repair {change.change_id}",
            f"Code repair change: {change.change_id}",
            f"Repair application: {change.application_id}",
        ]
    )
    _git_run(worktree_path, "commit", "-m", commit_message, timeout=settings.code_repair_git_timeout_seconds)
    commit_sha = _git_output(worktree_path, "rev-parse", "HEAD")
    push_remote = _provider_push_remote(repository)
    with _git_askpass_env(artifact_dir, provider_name=provider_name, username=username, token=token) as env:
        _git_run(
            worktree_path,
            "push",
            "--force-with-lease",
            push_remote,
            f"HEAD:refs/heads/{change.branch_name}",
            env=env,
            timeout=settings.code_repair_git_timeout_seconds,
            redactions=[token],
        )
    return {
        "commit_sha": commit_sha,
        "pushed_branch": change.branch_name,
        "push_remote": _redacted_remote(push_remote),
        "worktree_path": str(worktree_path),
    }


def _validated_git_worktree_path(change: CodeRepairChange) -> Path:
    """校验工作树路径存在且是 Git 仓库，失败时抛出 provider 错误。"""
    worktree_path = Path(str((change.validation_json or {}).get("worktree_path") or "")).expanduser().resolve()
    if not worktree_path.exists() or not worktree_path.is_dir():
        raise CodeRepairProviderError("controlled_worktree_path_not_found")
    if not _is_git_repository(worktree_path):
        raise CodeRepairProviderError("controlled_worktree_must_be_git_repository")
    return worktree_path


def _provider_push_remote(repository: CodeRepository) -> str:
    """执行或封装提供方推送远端操作，并把凭据、输出和错误限制在受控范围内。"""
    metadata = dict(repository.metadata_json or {})
    push_remote = metadata.get("push_remote") or repository.remote_url or "origin"
    value = str(push_remote).strip()
    if not value:
        raise CodeRepairProviderError("push_remote_not_configured")
    return value


def _git_provider_username(provider_name: str) -> str:
    """执行或封装Git 提供方 username操作，并把凭据、输出和错误限制在受控范围内。"""
    if provider_name == "gitlab":
        return "oauth2"
    return "x-access-token"


def _has_staged_git_changes(worktree_path: Path, settings: Settings) -> bool:
    """判断stagedGitchanges条件是否成立，供分支选择、门禁或输入校验使用。"""
    result = subprocess.run(
        ["git", "-C", str(worktree_path), "diff", "--cached", "--quiet"],
        check=False,
        capture_output=True,
        text=True,
        timeout=settings.code_repair_git_timeout_seconds,
    )
    if result.returncode == 0:
        return False
    if result.returncode == 1:
        return True
    raise CodeRepairProviderError(_redact_text(result.stderr.strip() or "git_diff_cached_failed"))


@contextmanager
def _git_askpass_env(
    artifact_dir: Path,
    *,
    provider_name: str,
    username: str,
    token: str,
) -> Iterator[dict[str, str]]:
    """执行或封装Gitaskpass 环境变量操作，并把凭据、输出和错误限制在受控范围内。"""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    askpass_path = artifact_dir / ".git-askpass.sh"
    askpass_path.write_text(
        "\n".join(
            [
                "#!/bin/sh",
                "case \"$1\" in",
                "  *Username*|*username*) printf '%s\\n' \"$GIT_AUTH_USERNAME\" ;;",
                "  *) printf '%s\\n' \"$GIT_AUTH_TOKEN\" ;;",
                "esac",
                "",
            ]
        ),
        encoding="utf-8",
    )
    askpass_path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": str(askpass_path),
        "GIT_AUTH_USERNAME": username,
        "GIT_AUTH_TOKEN": token,
        "AI_TEST_PLATFORM_GIT_PROVIDER": provider_name,
    }
    try:
        yield env
    finally:
        try:
            askpass_path.unlink()
        except OSError:
            pass


def _git_run(
    path: Path,
    *args: str,
    env: dict[str, str] | None = None,
    timeout: int = 120,
    redactions: list[str] | None = None,
) -> str:
    """执行或封装Git 运行操作，并把凭据、输出和错误限制在受控范围内。"""
    try:
        result = subprocess.run(
            ["git", "-C", str(path), *args],
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise CodeRepairProviderError(_redact_text(str(exc), redactions)) from exc
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or f"git command failed: {' '.join(args)}"
        raise CodeRepairProviderError(_redact_text(message, redactions))
    return result.stdout.strip()


def _git_global_run(
    *args: str,
    env: dict[str, str] | None = None,
    timeout: int = 120,
    redactions: list[str] | None = None,
) -> str:
    """执行或封装Gitglobal 运行操作，并把凭据、输出和错误限制在受控范围内。"""
    try:
        result = subprocess.run(
            ["git", *args],
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise CodeRepairProviderError(_redact_text(str(exc), redactions)) from exc
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or f"git command failed: {' '.join(args)}"
        raise CodeRepairProviderError(_redact_text(message, redactions))
    return result.stdout.strip()


def _is_git_repository(path: Path) -> bool:
    """Return whether path belongs to a Git working tree."""
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def _git_output(path: Path, *args: str) -> str:
    """Run a read-only Git command and return its stripped output."""
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _provider_json_request(
    url: str,
    *,
    method: str,
    provider: str,
    token: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """执行或封装提供方 JSON 请求操作，并把凭据、输出和错误限制在受控范围内。"""
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "ai-test-platform-code-repair/0.1",
    }
    if provider == "gitlab":
        headers["PRIVATE-TOKEN"] = token
    else:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    parsed = _http_json(url, method=method, headers=headers, payload=payload, timeout=timeout, redactions=[token])
    if not isinstance(parsed, dict):
        raise CodeRepairProviderError("http_response_json_must_be_object")
    return parsed


def _provider_json_request_any(
    url: str,
    *,
    method: str,
    provider: str,
    token: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 30,
) -> Any:
    """执行或封装提供方 JSON 请求 any操作，并把凭据、输出和错误限制在受控范围内。"""
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "ai-test-platform-code-repair/0.1",
    }
    if provider == "gitlab":
        headers["PRIVATE-TOKEN"] = token
    else:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    return _http_json(url, method=method, headers=headers, payload=payload, timeout=timeout, redactions=[token])


def _http_json(
    url: str,
    *,
    method: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
    timeout: int = 30,
    redactions: list[str] | None = None,
) -> Any:
    """执行 HTTP 请求并解析 JSON 响应，非 2xx 时抛出 provider 错误。"""
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, method=method, data=body, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise CodeRepairProviderError(
            _redact_text(f"http_{method.lower()}_failed:{exc.code}:{_truncate(error_body)}", redactions)
        ) from exc
    except URLError as exc:
        raise CodeRepairProviderError(_redact_text(f"http_{method.lower()}_failed:{exc.reason}", redactions)) from exc
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CodeRepairProviderError("http_response_json_invalid") from exc
    return parsed


def _provider_json_request_optional(
    url: str,
    *,
    method: str,
    provider: str,
    token: str,
    timeout: int = 30,
) -> dict[str, Any] | None:
    """执行或封装提供方 JSON 请求可选值操作，并把凭据、输出和错误限制在受控范围内。"""
    try:
        return _provider_json_request(
            url,
            method=method,
            provider=provider,
            token=token,
            timeout=timeout,
        )
    except CodeRepairProviderError:
        return None


def _github_remote_gates(
    *,
    token: str,
    api_base: str,
    owner: str,
    repo: str,
    base_branch: str,
    head_sha: str,
    pr_number: int,
    pr_status: str,
    mergeable: bool | None,
    mergeable_state: str | None,
    timeout: int,
) -> dict[str, Any]:
    """解析GitHub 远端门禁提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    protection = _provider_json_request_optional(
        f"{api_base}/repos/{quote(owner)}/{quote(repo)}/branches/{quote(base_branch, safe='')}/protection",
        method="GET",
        provider="github",
        token=token,
        timeout=timeout,
    )
    required_signatures = _provider_json_request_optional(
        f"{api_base}/repos/{quote(owner)}/{quote(repo)}/branches/{quote(base_branch, safe='')}/protection/required_signatures",
        method="GET",
        provider="github",
        token=token,
        timeout=timeout,
    )
    required_signatures_enabled = _github_enabled_value(
        (required_signatures or {}).get("enabled") if isinstance(required_signatures, dict) else None
    )
    commit_signature = None
    if required_signatures_enabled and head_sha:
        commit_response = _provider_json_request_optional(
            f"{api_base}/repos/{quote(owner)}/{quote(repo)}/commits/{quote(head_sha, safe='')}",
            method="GET",
            provider="github",
            token=token,
            timeout=timeout,
        )
        commit_signature = _github_commit_signature_summary(commit_response)
    required_signatures_summary = _github_required_signatures_summary(
        required_signatures=required_signatures,
        commit_signature=commit_signature,
    )
    branch_protection = _github_branch_protection_summary(
        protection,
        required_signatures=required_signatures_summary,
        required_signatures_raw=required_signatures,
    )
    required_contexts = _github_required_contexts(protection)
    checks = _github_commit_checks(
        token=token,
        api_base=api_base,
        owner=owner,
        repo=repo,
        head_sha=head_sha,
        required_contexts=required_contexts,
        timeout=timeout,
    )
    reviews_raw: Any | None = None
    try:
        reviews_raw = _provider_json_request_any(
            f"{api_base}/repos/{quote(owner)}/{quote(repo)}/pulls/{pr_number}/reviews",
            method="GET",
            provider="github",
            token=token,
            timeout=timeout,
        )
    except CodeRepairProviderError:
        reviews_raw = None
    approval_policy = _github_approval_policy_summary(
        branch_protection=branch_protection,
        reviews=reviews_raw if isinstance(reviews_raw, list) else None,
        head_sha=head_sha,
    )
    merge_gate = _code_repair_remote_gate_summary(
        provider="github",
        pull_request_status=pr_status,
        mergeable=mergeable,
        mergeable_state=mergeable_state,
        branch_protection=branch_protection,
        required_checks=checks,
        approval_policy=approval_policy,
        required_signatures=required_signatures_summary,
    )
    return {
        "branch_protection": branch_protection,
        "required_checks": checks,
        "approval_policy": approval_policy,
        "required_signatures": required_signatures_summary,
        "merge_gate": merge_gate,
    }


def _github_commit_checks(
    *,
    token: str,
    api_base: str,
    owner: str,
    repo: str,
    head_sha: str,
    required_contexts: list[str],
    timeout: int,
) -> dict[str, Any]:
    """解析GitHub 提交检查提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not head_sha:
        return {
            "state": "unknown",
            "required": required_contexts,
            "missing": required_contexts,
            "passed": [],
            "failed": [],
            "details": {},
        }
    combined_status = _provider_json_request_optional(
        f"{api_base}/repos/{quote(owner)}/{quote(repo)}/commits/{quote(head_sha, safe='')}/status",
        method="GET",
        provider="github",
        token=token,
        timeout=timeout,
    ) or {}
    check_runs = _provider_json_request_optional(
        f"{api_base}/repos/{quote(owner)}/{quote(repo)}/commits/{quote(head_sha, safe='')}/check-runs",
        method="GET",
        provider="github",
        token=token,
        timeout=timeout,
    ) or {}

    details: dict[str, dict[str, Any]] = {}
    statuses = combined_status.get("statuses")
    if isinstance(statuses, list):
        for item in statuses:
            if not isinstance(item, dict) or not item.get("context"):
                continue
            context = str(item["context"])
            details[context] = {
                "source": "status",
                "state": item.get("state"),
                "description": item.get("description"),
            }
    runs = check_runs.get("check_runs")
    if isinstance(runs, list):
        for item in runs:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            name = str(item["name"])
            details[name] = {
                "source": "check_run",
                "state": item.get("conclusion") or item.get("status"),
                "status": item.get("status"),
                "conclusion": item.get("conclusion"),
                "app": item.get("app"),
                "details_url": item.get("details_url"),
            }

    combined_state = combined_status.get("state")
    check_runs_state = _github_check_runs_state(details)
    if not required_contexts:
        state = "passed" if (combined_state in {None, "", "success"} and check_runs_state in {None, "", "success"}) else "failed"
        return {
            "state": state,
            "required": [],
            "missing": [],
            "passed": [name for name, detail in details.items() if _check_state_passed(detail.get("state"))],
            "failed": [name for name, detail in details.items() if _check_state_failed(detail.get("state"))],
            "details": details,
            "combined_status": combined_status,
            "check_runs_state": check_runs_state,
        }

    missing: list[str] = []
    passed: list[str] = []
    failed: list[str] = []
    for context in required_contexts:
        detail = details.get(context)
        if detail is None:
            missing.append(context)
        elif _check_state_passed(detail.get("state")):
            passed.append(context)
        else:
            failed.append(context)
    state = "passed" if not missing and not failed else "failed"
    return {
        "state": state,
        "required": required_contexts,
        "missing": missing,
        "passed": passed,
        "failed": failed,
        "details": details,
        "combined_status": combined_status,
        "check_runs_state": check_runs_state,
    }


def _gitlab_remote_gates(
    *,
    token: str,
    api_base: str,
    project: str,
    target_branch: str,
    response: dict[str, Any],
    timeout: int,
) -> dict[str, Any]:
    """解析GitLab 远端门禁提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    protected_branch = _provider_json_request_optional(
        f"{api_base}/projects/{quote(project, safe='')}/protected_branches/{quote(target_branch, safe='')}",
        method="GET",
        provider="gitlab",
        token=token,
        timeout=timeout,
    )
    approvals_response = _provider_json_request_optional(
        f"{api_base}/projects/{quote(project, safe='')}/merge_requests/{quote(str(response.get('iid') or response.get('id') or ''), safe='')}/approvals",
        method="GET",
        provider="gitlab",
        token=token,
        timeout=timeout,
    )
    pipeline = response.get("head_pipeline") if isinstance(response.get("head_pipeline"), dict) else None
    pipeline_status = pipeline.get("status") if pipeline else None
    detailed_merge_status = response.get("detailed_merge_status") or response.get("merge_status")
    checks_state = "passed"
    failed: list[str] = []
    missing: list[str] = []
    if pipeline_status and pipeline_status not in {"success", "skipped"}:
        checks_state = "failed"
        failed.append(f"pipeline:{pipeline_status}")
    if detailed_merge_status and detailed_merge_status not in {"mergeable", "can_be_merged", "unchecked"}:
        checks_state = "failed"
        failed.append(f"merge_status:{detailed_merge_status}")
    if not pipeline_status:
        checks_state = "unknown"
        missing.append("head_pipeline")
    branch_protection = _gitlab_branch_protection_summary(protected_branch)
    approval_policy = _gitlab_approval_policy_summary(
        protected_branch=branch_protection,
        approvals_response=approvals_response,
    )
    merge_gate = _code_repair_remote_gate_summary(
        provider="gitlab",
        pull_request_status=str(response.get("state") or "unknown"),
        mergeable=bool(response.get("mergeable")) if isinstance(response.get("mergeable"), bool) else None,
        detailed_merge_status=str(detailed_merge_status) if detailed_merge_status else None,
        branch_protection=branch_protection,
        required_checks={
            "state": checks_state,
            "required": ["head_pipeline", "merge_status"],
            "missing": missing,
            "passed": [] if checks_state != "passed" else ["head_pipeline", "merge_status"],
            "failed": failed,
            "details": {
                "head_pipeline": pipeline or {},
                "head_pipeline_status": pipeline_status,
                "detailed_merge_status": detailed_merge_status,
                "merge_status": response.get("merge_status"),
                "mergeable": response.get("mergeable"),
            },
        },
        approval_policy=approval_policy,
    )
    return {
        "branch_protection": branch_protection,
        "required_checks": merge_gate["required_checks"],
        "approval_policy": approval_policy,
        "merge_gate": merge_gate,
    }


def _github_owner_repo(repository: CodeRepository) -> tuple[str, str]:
    """解析GitHubowner 仓库提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    metadata = dict(repository.metadata_json or {})
    owner = metadata.get("owner")
    repo = metadata.get("repo")
    if owner and repo:
        return str(owner), _strip_git_suffix(str(repo))
    path = _remote_path(repository)
    parts = [part for part in path.strip("/").split("/") if part]
    if len(parts) < 2:
        raise CodeRepairProviderError("github_remote_url_cannot_determine_owner_repo")
    return parts[-2], _strip_git_suffix(parts[-1])


def _github_api_base(repository: CodeRepository) -> str:
    """解析GitHubAPIbase提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    metadata = dict(repository.metadata_json or {})
    return str(metadata.get("api_base_url") or "https://api.github.com").rstrip("/")


def _gitlab_project(repository: CodeRepository) -> str:
    """解析GitLab 项目提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    metadata = dict(repository.metadata_json or {})
    project = metadata.get("project_id") or metadata.get("project_path")
    if project:
        return str(project).strip()
    path = _remote_path(repository).strip("/")
    if not path:
        raise CodeRepairProviderError("gitlab_remote_url_cannot_determine_project")
    return _strip_git_suffix(path)


def _gitlab_api_base(repository: CodeRepository) -> str:
    """解析GitLabAPIbase提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    metadata = dict(repository.metadata_json or {})
    remote = repository.remote_url or ""
    if metadata.get("api_base_url"):
        return str(metadata["api_base_url"]).rstrip("/")
    parsed = urlparse(remote)
    host = parsed.netloc
    if not host and remote.startswith("git@") and ":" in remote:
        host = remote.split(":", maxsplit=1)[0].removeprefix("git@")
    if host:
        return f"https://{host}/api/v4"
    return "https://gitlab.com/api/v4"


def _remote_path(repository: CodeRepository) -> str:
    """从远端 URL 中提取 owner/repo 或 namespace/project 路径。"""
    remote = str(repository.remote_url or "").strip()
    if not remote:
        raise CodeRepairProviderError("remote_url_required")
    if remote.startswith("git@") and ":" in remote:
        return remote.split(":", maxsplit=1)[1]
    parsed = urlparse(remote)
    if parsed.path:
        return parsed.path
    raise CodeRepairProviderError("remote_url_path_missing")


def _strip_git_suffix(value: str) -> str:
    """去除仓库路径末尾的 .git 后缀。"""
    return value.removesuffix(".git")


def _pull_request_number(change: CodeRepairChange) -> int:
    """从 PR/MR URL 或编号字段中解析数字编号。"""
    pull_request = dict((change.merge_result_json or {}).get("pull_request") or {})
    value = pull_request.get("pr_number") or pull_request.get("mr_iid")
    if value is None:
        raise CodeRepairProviderError("pull_request_number_missing")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise CodeRepairProviderError("pull_request_number_invalid") from exc
    if number <= 0:
        raise CodeRepairProviderError("pull_request_number_invalid")
    return number


def _write_provider_record(settings: Settings, change: CodeRepairChange, filename: str, record: dict[str, Any]) -> Path:
    """把提供方写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    artifact_dir = code_repair_artifact_dir(settings, change.change_id)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / filename
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    sync_artifact_path(settings, path)
    return path


def _safe_artifact_component(value: str, fallback: str = "unknown") -> str:
    """把产物 component转换为可用于 ID、路径或日志的安全表示。"""
    component = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._-")
    return component or fallback


def _local_commit_status_record_path(
    settings: Settings,
    repository: CodeRepository,
    commit_sha: str,
    metadata: dict[str, Any],
) -> Path:
    """返回本地 provider 记录 commit status 的 JSON 文件路径。"""
    artifact_root = Path(settings.artifact_root).expanduser().resolve()
    evaluation_id = str(metadata.get("evaluation_id") or "").strip()
    if evaluation_id:
        return artifact_root / "ci-gate-evaluations" / _safe_artifact_component(evaluation_id) / "commit-status.json"
    return artifact_root / "ci-gate-status" / _safe_artifact_component(repository.repo_id) / f"{_safe_artifact_component(commit_sha)}.json"


def _safe_provider_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """把提供方 metadata转换为可用于 ID、路径或日志的安全表示。"""
    blocked = {"token", "secret", "authorization", "private_token", "access_token"}
    return {
        key: ("<redacted>" if any(part in key.lower() for part in blocked) else value)
        for key, value in metadata.items()
    }


def _redacted_remote(remote: str) -> str:
    """对脱敏后远端中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    parsed = urlparse(remote)
    if parsed.username or parsed.password:
        host = parsed.hostname or ""
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return parsed._replace(netloc=host).geturl()
    return remote


def _redact_text(value: str, redactions: list[str] | None = None) -> str:
    """对文本中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    text = value
    for secret in redactions or []:
        if secret:
            text = text.replace(secret, "<redacted>")
    text = re.sub(r"(https?://)([^/@:\s]+):([^/@\s]+)@", r"\1<redacted>@", text)
    text = re.sub(r"(Authorization:\s*(Bearer|token)\s+)[^\s]+", r"\1<redacted>", text, flags=re.IGNORECASE)
    text = re.sub(r"(PRIVATE-TOKEN:\s*)[^\s]+", r"\1<redacted>", text, flags=re.IGNORECASE)
    return text


def _truncate(value: str, limit: int = 800) -> str:
    """截断长文本并保留结尾省略标记。"""
    return value if len(value) <= limit else f"{value[:limit]}..."


def _stable_pr_number(change_id: str) -> int:
    """根据分支和标题生成本地 provider 使用的稳定 PR 编号。"""
    digest = hashlib.sha256(change_id.encode("utf-8")).hexdigest()[:8]
    return int(digest, 16) % 900000 + 100000


def _check(name: str, status: str, message: str) -> dict[str, str]:
    """生成代码修复门禁检查项，包含名称、状态和说明。"""
    return {"name": name, "status": status, "message": message}

_LAZY_EXPORTS = {
    "create_code_repair_change_for_application": "ai_test_platform.application.code_repair_workflows",
    "apply_code_repair_change_for_run": "ai_test_platform.application.code_repair_workflows",
    "open_code_repair_pull_request": "ai_test_platform.application.code_repair_workflows",
    "open_code_repair_pull_request_for_run": "ai_test_platform.application.code_repair_workflows",
    "request_code_repair_pull_request_open": "ai_test_platform.application.code_repair_workflows",
    "request_code_repair_pre_merge_regression": "ai_test_platform.application.code_repair_workflows",
    "request_code_repair_merge": "ai_test_platform.application.code_repair_workflows",
    "merge_code_repair_change": "ai_test_platform.application.code_repair_workflows",
    "merge_code_repair_change_for_run": "ai_test_platform.application.code_repair_workflows",
    "request_code_repair_status_sync": "ai_test_platform.application.code_repair_workflows",
    "sync_code_repair_change_status_for_run": "ai_test_platform.application.code_repair_workflows",
    "sync_code_repair_change_statuses": "ai_test_platform.application.code_repair_workflows",
    "sync_code_repair_change_status": "ai_test_platform.application.code_repair_workflows",
    "list_code_repair_changes": "ai_test_platform.application.code_repair_workflows",
    "get_code_repair_change": "ai_test_platform.application.code_repair_workflows",
    "attach_worker_command_to_code_repair_regression": "ai_test_platform.application.code_repair_workflows",
    "_code_repair_regression_passed": "ai_test_platform.application.code_repair_workflows",
    "_code_repair_regression_snapshot": "ai_test_platform.application.code_repair_workflows",
    "_load_code_repair_change_record": "ai_test_platform.application.code_repair_workflows",
    "serialize_code_repair_change": "ai_test_platform.application.code_repair_workflows",
    "record_code_repair_webhook_event": "ai_test_platform.application.code_repair_webhooks",
    "apply_patch_to_controlled_worktree": "ai_test_platform.application.code_repair_worktree",
}


def __getattr__(name: str) -> Any:
    """Load workflow modules on demand while preserving this facade import path."""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY_EXPORTS))
