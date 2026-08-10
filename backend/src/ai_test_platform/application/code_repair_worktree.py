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


from ai_test_platform.application.code_repair import (
    CodeRepairProviderError,
    WorktreeApplyResult,
    _git_askpass_env,
    _git_global_run,
    _git_provider_username,
    _redacted_remote,
    code_repair_artifact_dir,
    resolve_secret_ref,
)

IGNORED_WORKTREE_NAMES = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules",
    "dist", "build", "coverage", ".pytest_cache", ".mypy_cache", "__pycache__",
}

def apply_patch_to_controlled_worktree(
    *,
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    patch_entries: list[dict[str, Any]],
) -> WorktreeApplyResult:
    """把补丁 controlled 工作树应用到目标记录、工作树或配置文件，并返回执行结果。"""
    artifact_dir = code_repair_artifact_dir(settings, change.change_id)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    worktree_path = artifact_dir / "worktree"
    source_path, source_checks, source_metadata = _prepare_repository_source(
        settings,
        repository,
        change,
        artifact_dir,
    )

    setup_checks, setup_blockers, worktree_metadata = _create_controlled_worktree(
        source_path,
        worktree_path,
        base_branch=change.base_branch,
        branch_name=change.branch_name,
    )
    applied = _apply_patch_operations(worktree_path, patch_entries)
    blockers = [*setup_blockers, *applied["blockers"]]
    checks = [*source_checks, *setup_checks, *applied["checks"]]
    diff_path = artifact_dir / "patch.diff"
    diff_path.write_text(applied["diff_text"], encoding="utf-8")
    sync_artifact_path(settings, diff_path)

    validation_status = "failed" if blockers else "passed"
    validation = {
        "status": validation_status,
        "checks": checks,
        "blockers": blockers,
        "worktree_applied": validation_status == "passed" and bool(applied["changed_files"]),
        "worktree_path": str(worktree_path),
        "source_metadata": source_metadata,
        "worktree_metadata": worktree_metadata,
        "base_branch": change.base_branch,
        "branch_name": change.branch_name,
        "preview_only": False,
        "error": "; ".join(blockers) if blockers else None,
    }
    manifest = {
        "change_id": change.change_id,
        "repo_id": repository.repo_id,
        "status": validation_status,
        "diff_path": str(diff_path),
        "patch": patch_entries,
        "changed_files": applied["changed_files"],
        "validation": validation,
    }
    manifest_path = artifact_dir / "worktree-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    sync_artifact_path(settings, manifest_path)
    return WorktreeApplyResult(
        patch=patch_entries,
        changed_files=applied["changed_files"],
        diff_path=diff_path,
        manifest_path=manifest_path,
        validation=validation,
    )


def _prepare_repository_source(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    artifact_dir: Path,
) -> tuple[Path, list[dict[str, str]], dict[str, Any]]:
    """准备代码修复源仓库，支持本地路径和远端 clone 两种来源。"""
    if repository.local_path:
        source_path = _repository_local_path(repository)
        return (
            source_path,
            [_check("repository_source", "passed", f"using configured local_path {source_path}")],
            {
                "mode": "local_path",
                "source_path": str(source_path),
                "provider": repository.provider,
            },
        )

    if repository.provider not in {"github", "gitlab"}:
        raise ValueError("local_path_required")
    if not repository.remote_url:
        raise ValueError("remote_url_required_when_local_path_missing")

    clone_path = artifact_dir / "source-clone"
    if clone_path.exists():
        shutil.rmtree(clone_path, ignore_errors=True)
    clone_result = _clone_remote_repository(
        settings,
        repository,
        change,
        clone_path,
        artifact_dir,
    )
    return (
        clone_path,
        clone_result["checks"],
        {
            "mode": "remote_clone",
            "source_path": str(clone_path),
            "provider": repository.provider,
            "remote_url": _redacted_remote(str(repository.remote_url)),
            "base_branch": change.base_branch,
            "base_commit": clone_result.get("base_commit"),
            "auth_secret_ref_configured": bool(repository.auth_secret_ref),
        },
    )


def _clone_remote_repository(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    clone_path: Path,
    artifact_dir: Path,
) -> dict[str, Any]:
    """用受控凭据 clone 远端仓库到临时目录。"""
    checks: list[dict[str, str]] = []
    remote_url = str(repository.remote_url or "").strip()
    if not remote_url:
        raise ValueError("remote_url_required_when_local_path_missing")

    token = resolve_secret_ref(settings, repository.auth_secret_ref)
    username = _git_provider_username(repository.provider)
    env = None
    askpass_context = _git_askpass_env(artifact_dir, provider_name=repository.provider, username=username, token=token) if token else None
    try:
        if askpass_context is not None:
            env = askpass_context.__enter__()
        _git_global_run(
            "clone",
            "--no-tags",
            "--branch",
            change.base_branch or repository.default_branch or "main",
            "--single-branch",
            remote_url,
            str(clone_path),
            env=env,
            timeout=settings.code_repair_git_timeout_seconds,
            redactions=[token] if token else None,
        )
    except CodeRepairProviderError:
        raise
    finally:
        if askpass_context is not None:
            askpass_context.__exit__(None, None, None)

    base_commit = _git_output(clone_path, "rev-parse", "HEAD")
    checks.append(_check("repository_source", "passed", f"remote cloned into {clone_path}"))
    return {"checks": checks, "base_commit": base_commit}


def _repository_local_path(repository: CodeRepository) -> Path:
    """解析仓库配置中的本地路径，并展开用户目录。"""
    if repository.provider not in {"local", "github", "gitlab"}:
        raise ValueError(f"provider_{repository.provider}_not_supported_for_worktree")
    if not repository.local_path:
        raise ValueError("local_path_required")
    source_path = Path(repository.local_path).expanduser().resolve()
    if not source_path.exists() or not source_path.is_dir():
        raise ValueError("local_path_not_found")
    return source_path


def _create_controlled_worktree(
    source_path: Path,
    worktree_path: Path,
    *,
    base_branch: str,
    branch_name: str,
) -> tuple[list[dict[str, str]], list[str], dict[str, Any]]:
    """校验输入和依赖关系后创建controlled 工作树记录，并准备审计、后台命令或返回值。"""
    if worktree_path.exists():
        _remove_existing_worktree(source_path, worktree_path)
    checks: list[dict[str, str]] = []
    blockers: list[str] = []
    metadata: dict[str, Any] = {"source_path": str(source_path), "mode": "copied-tree"}

    if _is_git_repository(source_path):
        git_result = _create_git_worktree(source_path, worktree_path, base_branch=base_branch, branch_name=branch_name)
        if git_result["ok"]:
            checks.extend(git_result["checks"])
            metadata.update(git_result["metadata"])
            return checks, blockers, metadata
        checks.extend(git_result["checks"])
        _remove_existing_worktree(source_path, worktree_path)

    try:
        shutil.copytree(source_path, worktree_path, ignore=_copytree_ignore)
        checks.append(_check("controlled_worktree", "passed", "repository copied into controlled worktree"))
    except OSError as exc:
        blockers.append("controlled_worktree_create_failed")
        checks.append(_check("controlled_worktree", "failed", str(exc)))
    return checks, blockers, metadata


def _remove_existing_worktree(source_path: Path, worktree_path: Path) -> None:
    """清理existing 工作树对应的本地文件或数据库标记，保证保留期执行可追踪。"""
    if _is_git_repository(source_path):
        subprocess.run(
            ["git", "-C", str(source_path), "worktree", "remove", "--force", str(worktree_path)],
            check=False,
            capture_output=True,
            text=True,
        )
    shutil.rmtree(worktree_path, ignore_errors=True)


def _create_git_worktree(
    source_path: Path,
    worktree_path: Path,
    *,
    base_branch: str,
    branch_name: str,
) -> dict[str, Any]:
    """校验输入和依赖关系后创建Git 工作树记录，并准备审计、后台命令或返回值。"""
    checks: list[dict[str, str]] = []
    blockers: list[str] = []
    metadata: dict[str, Any] = {"mode": "git-worktree"}
    base_ref = base_branch or "HEAD"
    try:
        subprocess.run(
            ["git", "-C", str(source_path), "worktree", "add", "--force", "--detach", str(worktree_path), base_ref],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["git", "-C", str(worktree_path), "checkout", "-B", branch_name],
            check=True,
            capture_output=True,
            text=True,
        )
        base_commit = _git_output(worktree_path, "rev-parse", "HEAD")
        checks.append(_check("git_worktree", "passed", f"controlled git worktree created at {worktree_path}"))
        metadata.update({"base_ref": base_ref, "base_commit": base_commit, "branch_name": branch_name})
        return {"ok": True, "checks": checks, "blockers": blockers, "metadata": metadata}
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        message = str(exc)
        stderr = getattr(exc, "stderr", None)
        if stderr:
            message = stderr.strip()
        checks.append(_check("git_worktree", "warning", message))
        blockers.append("git_worktree_create_failed")
        return {"ok": False, "checks": checks, "blockers": blockers, "metadata": metadata}


def _is_git_repository(path: Path) -> bool:
    """判断Git 仓库条件是否成立，供分支选择、门禁或输入校验使用。"""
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
    """执行或封装Gitoutput操作，并把凭据、输出和错误限制在受控范围内。"""
    result = subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True)
    return result.stdout.strip()


def _copytree_ignore(_directory: str, names: list[str]) -> set[str]:
    """返回复制仓库时需要忽略的目录名称。"""
    return {name for name in names if name in IGNORED_WORKTREE_NAMES}


def _apply_patch_operations(worktree_path: Path, patch_entries: list[dict[str, Any]]) -> dict[str, Any]:
    """把补丁 operations应用到目标记录、工作树或配置文件，并返回执行结果。"""
    checks: list[dict[str, str]] = []
    blockers: list[str] = []
    changed_files: list[dict[str, Any]] = []
    diff_chunks: list[str] = []

    if not patch_entries:
        blockers.append("patch_entries_empty")
        checks.append(_check("patch_entries", "failed", "No patch entries are available."))
        return {"checks": checks, "blockers": blockers, "changed_files": changed_files, "diff_text": ""}

    for index, entry in enumerate(patch_entries, start=1):
        try:
            operation_result = _apply_patch_entry(worktree_path, entry, index)
        except ValueError as exc:
            blockers.append(str(exc))
            checks.append(_check(f"patch_entry_{index}", "failed", str(exc)))
            continue
        checks.append(_check(f"patch_entry_{index}", "passed", operation_result["message"]))
        if operation_result["changed_file"] is not None:
            changed_files.append(operation_result["changed_file"])
            diff_chunks.append(operation_result["diff_text"])

    if not changed_files and not blockers:
        blockers.append("patch_produced_no_file_changes")
        checks.append(_check("patch_application", "failed", "Patch operations produced no file changes."))
    return {
        "checks": checks,
        "blockers": blockers,
        "changed_files": changed_files,
        "diff_text": "\n".join(chunk for chunk in diff_chunks if chunk.strip()) + ("\n" if diff_chunks else ""),
    }


def _apply_patch_entry(worktree_path: Path, entry: dict[str, Any], index: int) -> dict[str, Any]:
    """把补丁 entry应用到目标记录、工作树或配置文件，并返回执行结果。"""
    operation = str(entry.get("operation") or "").strip()
    if operation in {"", "preview"}:
        raise ValueError("patch_requires_code_mapping")
    if operation not in {"write_file", "create_file", "append_file", "replace_text", "delete_file"}:
        raise ValueError(f"unsupported_patch_operation_{operation}")

    relative_path = _safe_relative_path(entry.get("file_path"))
    target = (worktree_path / relative_path).resolve()
    if not _is_subpath(target, worktree_path.resolve()):
        raise ValueError("patch_path_outside_worktree")

    before_exists = target.exists()
    before_text = _read_text(target) if before_exists else ""

    if operation in {"write_file", "create_file"}:
        content = _required_text(entry, "content")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    elif operation == "append_file":
        content = _required_text(entry, "content")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(content)
    elif operation == "replace_text":
        if not before_exists:
            raise ValueError(f"patch_target_missing:{relative_path}")
        find_text = _required_text(entry, "find")
        replace_text = _required_text(entry, "replace")
        if find_text not in before_text:
            raise ValueError(f"patch_find_text_not_found:{relative_path}")
        target.write_text(before_text.replace(find_text, replace_text, 1), encoding="utf-8")
    elif operation == "delete_file":
        if before_exists:
            target.unlink()

    after_exists = target.exists()
    after_text = _read_text(target) if after_exists else ""
    if before_exists == after_exists and before_text == after_text:
        return {"changed_file": None, "diff_text": "", "message": f"{relative_path} unchanged"}

    changed_file = {
        "path": relative_path,
        "operation": operation,
        "preview_only": False,
        "before_exists": before_exists,
        "after_exists": after_exists,
        "before_hash": _hash_text(before_text) if before_exists else None,
        "after_hash": _hash_text(after_text) if after_exists else None,
        "before_line_count": len(before_text.splitlines()),
        "after_line_count": len(after_text.splitlines()),
    }
    return {
        "changed_file": changed_file,
        "diff_text": _render_unified_diff(relative_path, before_text, after_text, before_exists, after_exists),
        "message": f"{operation} applied to {relative_path}",
    }


def _safe_relative_path(raw: Any) -> str:
    """把relative 路径转换为可用于 ID、路径或日志的安全表示。"""
    value = str(raw or "").strip()
    if not value:
        raise ValueError("patch_file_path_required")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("patch_file_path_must_be_relative")
    return path.as_posix()


def _is_subpath(path: Path, root: Path) -> bool:
    """判断subpath条件是否成立，供分支选择、门禁或输入校验使用。"""
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _required_text(entry: dict[str, Any], field_name: str) -> str:
    """读取必填文本字段，缺失时抛出代码修复 provider 错误。"""
    value = entry.get(field_name)
    if not isinstance(value, str):
        raise ValueError(f"patch_{field_name}_required")
    return value


def _read_text(path: Path) -> str:
    """读取文本内容并做空值、编码或格式兼容处理，供后续解析步骤使用。"""
    return path.read_text(encoding="utf-8", errors="replace")


def _hash_text(value: str) -> str:
    """计算hash 文本摘要值，用于产物元数据、变更检测或可追溯校验。"""
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


def _render_unified_diff(
    relative_path: str,
    before_text: str,
    after_text: str,
    before_exists: bool,
    after_exists: bool,
) -> str:
    """把unifiedDiff渲染成文本格式，供导出文件、报告或执行器消费。"""
    before_lines = before_text.splitlines(keepends=True)
    after_lines = after_text.splitlines(keepends=True)
    fromfile = f"a/{relative_path}" if before_exists else "/dev/null"
    tofile = f"b/{relative_path}" if after_exists else "/dev/null"
    return "".join(difflib.unified_diff(before_lines, after_lines, fromfile=fromfile, tofile=tofile))


def _check(name: str, status: str, message: str) -> dict[str, str]:
    """生成代码修复门禁检查项，包含名称、状态和说明。"""
    return {"name": name, "status": status, "message": message}
