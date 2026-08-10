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
    _code_repair_remote_gate_summary,
    apply_patch_to_controlled_worktree,
    code_repair_artifact_dir,
    get_pull_request_provider,
)


def serialize_code_repair_change(
    change: CodeRepairChange,
    session: Session | None = None,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn | None = None,
) -> CodeRepairChangeRead:
    """把代码修复变更转换为 API 响应，展开 PR、回归、合并和远端门禁状态。"""
    validation = dict(change.validation_json or {})
    merge_result = dict(change.merge_result_json or {})
    display_status = change.status
    if session is not None and get_execution_batch_detail is not None:
        live_regression = _code_repair_regression_snapshot(
            session,
            change,
            get_execution_batch_detail=get_execution_batch_detail,
        )
        if live_regression is not None:
            merge_result["pre_merge_regression"] = {
                **dict(merge_result.get("pre_merge_regression") or {}),
                **live_regression,
            }
            if change.status in {
                "regression_requested",
                "regression_running",
                "regression_passed",
                "regression_failed",
                "merge_ready",
            }:
                display_status = str(live_regression["status"])
    pr_metadata = dict(merge_result.get("pull_request") or {})
    regression = dict(merge_result.get("pre_merge_regression") or {})
    return CodeRepairChangeRead(
        change_id=change.change_id,
        application_id=change.application_id,
        run_id=change.run_id,
        suggestion_id=change.suggestion_id,
        repo_id=change.repo_id,
        branch_name=change.branch_name,
        base_branch=change.base_branch,
        status=display_status,
        patch=change.patch_json,
        changed_files=change.changed_files_json,
        diff_path=change.diff_path,
        worktree_path=validation.get("worktree_path"),
        validation=validation,
        pr_url=change.pr_url,
        pr_provider=pr_metadata.get("provider"),
        pr_number=pr_metadata.get("pr_number"),
        regression_batch_id=regression.get("batch_id"),
        merge_result=merge_result,
        worker_command_id=change.worker_command_id,
        approval_id=change.approval_id,
        created_by=change.created_by,
        evidence_refs=change.evidence_refs_json,
        payload=change.payload_json,
        error=change.error,
        created_at=change.created_at,
        updated_at=change.updated_at,
    )


def create_code_repair_change_for_application(
    session: Session,
    run_id: str,
    application_id: str,
    payload: CodeRepairChangeRequest,
    actor: ActorContext,
    *,
    create_worker_command: CreateWorkerCommandFn | None = None,
) -> CodeRepairChangeCreateResult:
    """根据修复申请创建代码修复变更，生成补丁预览并绑定仓库配置。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    application = _load_repair_application_record(session, application_id)
    if application.run_id != run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="repair application does not match execution run")
    if application.status in {"failed", "archived"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"repair application {application_id!r} is {application.status} and cannot create code repair changes",
        )

    repository = _load_code_repository(session, payload.repo_id)
    if repository.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"code repository {repository.repo_id!r} is {repository.status}",
        )

    approval_id = payload.approval_id or application.approval_id
    _validate_code_repair_approval(session, approval_id, application)

    suggestion = session.scalar(select(RepairSuggestion).where(RepairSuggestion.suggestion_id == application.suggestion_id))
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair suggestion {application.suggestion_id!r} not found",
        )

    change_id = make_id("CRCH")
    base_branch = (payload.base_branch or repository.default_branch or "main").strip()
    branch_name = (payload.branch_name or _default_code_repair_branch(application.application_id, change_id)).strip()
    if not base_branch or not branch_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="base_branch and branch_name cannot be empty")

    patch_entries = _patch_entries_from_repair_application(application, suggestion, payload.payload)
    evidence_refs = [
        f"repair_application:{application.application_id}",
        f"repair_suggestion:{application.suggestion_id}",
        f"approval:{approval_id}",
        f"code_repository:{repository.repo_id}",
    ]
    if application.dry_run_id:
        evidence_refs.append(f"dry_run:{application.dry_run_id}")

    change = CodeRepairChange(
        change_id=change_id,
        application_id=application.application_id,
        run_id=run.run_id,
        suggestion_id=application.suggestion_id,
        repo_id=repository.repo_id,
        branch_name=branch_name,
        base_branch=base_branch,
        status="requested",
        patch_json=patch_entries,
        changed_files_json=[],
        diff_path=None,
        validation_json={},
        pr_url=None,
        merge_result_json={},
        worker_command_id=None,
        approval_id=approval_id,
        created_by=actor.actor,
        evidence_refs_json=evidence_refs,
        payload_json={
            **payload.model_dump(mode="json"),
            "change_id": change_id,
            "source": "repair_application_code_change",
        },
        error=None,
    )
    session.add(change)
    session.flush()

    worker_command: WorkerCommandRead | None = None
    if payload.dispatch_worker:
        if create_worker_command is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="worker command factory is required when dispatch_worker=true",
            )
        worker_command = create_worker_command(
            session,
            WorkerCommandCreate(
                command_type="apply_code_repair",
                worker_id=payload.worker_id or f"code-repair:{actor.actor}",
                target_run_id=run.run_id,
                max_jobs=payload.max_jobs,
                trace_id=run.trace_id,
                payload={
                    "source": "code_repair_change_create",
                    "code_change_id": change.change_id,
                    "change_id": change.change_id,
                    "application_id": application.application_id,
                    "repo_id": repository.repo_id,
                    "preview_only": True,
                },
            ),
            actor,
        )
        change.worker_command_id = worker_command.command_id
        change.evidence_refs_json = [*change.evidence_refs_json, f"worker_command:{worker_command.command_id}"]

    application.result_json = {
        **(application.result_json or {}),
        "last_code_change_id": change.change_id,
        "last_code_change_status": change.status,
        "last_code_change_repo_id": repository.repo_id,
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="code_repair_change_requested",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": application.application_id,
            "suggestion_id": application.suggestion_id,
            "repo_id": repository.repo_id,
            "branch_name": branch_name,
            "base_branch": base_branch,
            "worker_command_id": worker_command.command_id if worker_command is not None else None,
            "preview_only": True,
        },
    )
    return CodeRepairChangeCreateResult(
        code_change=serialize_code_repair_change(change),
        worker_command=worker_command,
    )


def apply_code_repair_change_for_run(
    session: Session,
    run_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """把代码修复补丁应用到受控工作树，并生成预览产物供人工复核。"""
    change_id = str(payload.get("code_change_id") or payload.get("change_id") or "").strip()
    if not change_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="apply_code_repair worker command requires payload.code_change_id",
        )

    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match target_run_id")
    if change.status in {"merged", "archived"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"code repair change {change_id!r} is {change.status} and cannot be previewed",
        )

    worker_command_id = str(payload.get("worker_command_id") or "").strip() or change.worker_command_id
    repository = _load_code_repository(session, change.repo_id)
    application = _load_repair_application_record(session, change.application_id)
    suggestion = session.scalar(select(RepairSuggestion).where(RepairSuggestion.suggestion_id == change.suggestion_id))
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair suggestion {change.suggestion_id!r} not found",
        )

    request_payload = dict(change.payload_json or {})
    apply_to_worktree = bool(request_payload.get("apply_to_worktree", True))
    if apply_to_worktree and _has_executable_patch_entries(change.patch_json):
        result = _apply_code_repair_to_controlled_worktree(settings, repository, change)
    else:
        result = _generate_code_repair_preview_artifacts(settings, repository, change, application, suggestion)

    if result["validation"]["status"] == "failed":
        next_status = "failed"
    elif result["validation"].get("worktree_applied"):
        next_status = "worktree_applied"
    else:
        next_status = "previewed"
    change.status = next_status
    change.patch_json = result["patch"]
    change.changed_files_json = result["changed_files"]
    change.diff_path = result["diff_path"]
    change.validation_json = result["validation"]
    change.worker_command_id = worker_command_id
    change.error = result["validation"].get("error")
    if worker_command_id and f"worker_command:{worker_command_id}" not in change.evidence_refs_json:
        change.evidence_refs_json = [*change.evidence_refs_json, f"worker_command:{worker_command_id}"]
    if result["manifest_path"] not in change.evidence_refs_json:
        change.evidence_refs_json = [*change.evidence_refs_json, result["manifest_path"]]

    application.result_json = {
        **(application.result_json or {}),
        "last_code_change_id": change.change_id,
        "last_code_change_status": change.status,
        "last_code_change_diff_path": change.diff_path,
        "last_code_change_worktree_path": result["validation"].get("worktree_path"),
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action=_code_repair_apply_audit_action(next_status),
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.FAILED if next_status == "failed" else AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": application.application_id,
            "suggestion_id": suggestion.suggestion_id,
            "repo_id": repository.repo_id,
            "worker_command_id": worker_command_id,
            "status": next_status,
            "diff_path": change.diff_path,
            "worktree_path": result["validation"].get("worktree_path"),
            "changed_file_count": len(change.changed_files_json or []),
            "preview_only": not bool(result["validation"].get("worktree_applied")),
            "blockers": result["validation"].get("blockers", []),
        },
    )
    return {
        "processed_runs": 1,
        "code_change_id": change.change_id,
        "code_change_status": change.status,
        "repo_id": repository.repo_id,
        "diff_path": change.diff_path,
        "worktree_path": result["validation"].get("worktree_path"),
        "changed_file_count": len(change.changed_files_json or []),
        "preview_only": not bool(result["validation"].get("worktree_applied")),
        "next_action": _code_repair_apply_next_action(next_status),
    }


def open_code_repair_pull_request(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairOpenPullRequestRequest,
    actor: ActorContext,
    settings: Settings,
    *,
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> CodeRepairChangeRead:
    """调用代码托管 provider 打开 PR/MR，并记录编号、URL 和远端状态。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")

    repository = _load_code_repository(session, change.repo_id)
    validation = dict(change.validation_json or {})
    if not validation.get("worktree_applied") and change.status not in {"worktree_applied", "regression_requested", "regression_running"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="worktree application is required before opening a pull request",
        )

    provider_getter = get_pull_request_provider or globals()["get_pull_request_provider"]
    provider = provider_getter(payload.provider or repository.provider)
    title = (payload.title or f"Code repair {change.change_id}").strip()
    body = (
        payload.body
        or "\n".join(
            [
                f"Automated code repair for {change.change_id}.",
                f"Repository: {repository.repo_id}",
                f"Branch: {change.branch_name}",
                f"Base branch: {change.base_branch}",
            ]
        )
    )
    try:
        record = provider.open_pull_request(
            settings=settings,
            repository=repository,
            change=change,
            title=title,
            body=body,
            draft=payload.draft,
            metadata={
                **payload.metadata,
                "actor": actor.actor,
                "run_id": run.run_id,
                "application_id": change.application_id,
                "change_id": change.change_id,
            },
        )
    except NotImplementedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CodeRepairProviderError as exc:
        change.status = "failed"
        change.error = str(exc)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    change.pr_url = record.pr_url
    change.status = "pr_opened"
    change.merge_result_json = {
        **(change.merge_result_json or {}),
        "pull_request": {
            "provider": record.provider,
            "pr_number": record.pr_number,
            "pr_url": record.pr_url,
            "title": record.title,
            "draft": record.draft,
            "opened_by": actor.actor,
        },
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="code_repair_pull_request_opened",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": repository.repo_id,
            "pr_url": record.pr_url,
            "pr_number": record.pr_number,
            "provider": record.provider,
            "draft": record.draft,
        },
    )
    return serialize_code_repair_change(change)


def open_code_repair_pull_request_for_run(
    session: Session,
    run_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> dict[str, Any]:
    """按执行 run 找到代码修复变更并打开对应 PR/MR。"""
    change_id = str(payload.get("code_change_id") or payload.get("change_id") or "").strip()
    if not change_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="open_code_repair_pr worker command requires payload.code_change_id",
        )
    request_payload = payload.get("open_pr_request")
    if not isinstance(request_payload, dict):
        request_payload = {}
    change = open_code_repair_pull_request(
        session,
        run_id,
        change_id,
        CodeRepairOpenPullRequestRequest(**request_payload),
        actor,
        settings,
        get_pull_request_provider=get_pull_request_provider,
    )
    return {
        "processed_runs": 1,
        "code_change_id": change.change_id,
        "code_change_status": change.status,
        "repo_id": change.repo_id,
        "pr_url": change.pr_url,
        "pr_provider": change.pr_provider,
        "pr_number": change.pr_number,
        "next_action": "request_pre_merge_regression",
    }


def request_code_repair_pull_request_open(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairOpenPullRequestCommandRequest,
    actor: ActorContext,
    *,
    create_worker_command: CreateWorkerCommandFn,
) -> WorkerCommandRead:
    """创建打开代码修复 PR 的后台命令，避免同步接口直接调用外部 provider。"""
    run = _load_execution_run_record(session, run_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")

    command = create_worker_command(
        session,
        WorkerCommandCreate(
            command_type="open_code_repair_pr",
            worker_id=payload.worker_id or f"code-repair-pr:{actor.actor}",
            target_run_id=run.run_id,
            max_jobs=payload.max_jobs,
            trace_id=payload.trace_id or run.trace_id,
            payload={
                "source": "code_repair_open_pr_request",
                "code_change_id": change.change_id,
                "application_id": change.application_id,
                "repo_id": change.repo_id,
                "open_pr_request": payload.model_dump(
                    mode="json",
                    exclude={"worker_id", "max_jobs", "trace_id"},
                ),
            },
        ),
        actor,
    )
    change.worker_command_id = command.command_id
    if f"worker_command:{command.command_id}" not in change.evidence_refs_json:
        change.evidence_refs_json = [*change.evidence_refs_json, f"worker_command:{command.command_id}"]
    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="code_repair_pull_request_open_requested",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": change.repo_id,
            "worker_command_id": command.command_id,
        },
    )
    return command


def request_code_repair_pre_merge_regression(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairRegressionRequest,
    actor: ActorContext,
    *,
    dispatch_test_suite: DispatchTestSuiteFn,
    create_execution_runs_from_executable_specs: CreateExecutionRunsFromExecutableSpecsFn,
) -> ExecutionRunBatchCreateResult:
    """创建代码修复合并前回归命令，确保 PR 合并前重新跑验证。"""
    run = _load_execution_run_record(session, run_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")
    repository = _load_code_repository(session, change.repo_id)
    if not (change.pr_url or (change.merge_result_json or {}).get("pull_request", {}).get("pr_url")):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="pull request is required before pre-merge regression")

    if payload.suite_id:
        dispatch_payload_data: dict[str, Any] = {
            "env_id": payload.env_id,
            "trace_id": run.trace_id,
            "dispatch_worker": payload.dispatch_worker,
            "worker_id": payload.worker_id,
            "max_jobs": payload.max_jobs,
        }
        if payload.data_bundle_ids is not None:
            dispatch_payload_data["data_bundle_ids"] = payload.data_bundle_ids
        dispatch_payload = TestSuiteDispatchRequest(**dispatch_payload_data)
        result = dispatch_test_suite(session, payload.suite_id, dispatch_payload, actor)
    else:
        spec_ids = list(dict.fromkeys(payload.spec_ids))
        if not spec_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="either suite_id or spec_ids is required for pre-merge regression",
            )
        batch_payload_data = {
            "spec_ids": spec_ids,
            "suite_id": None,
            "trace_id": run.trace_id,
            "env_id": payload.env_id,
            "allowed_statuses": ["compiled", "runnable"],
            "dispatch_worker": payload.dispatch_worker,
            "worker_id": payload.worker_id,
            "max_jobs": payload.max_jobs,
        }
        if payload.data_bundle_ids is not None:
            batch_payload_data["data_bundle_ids"] = payload.data_bundle_ids
        batch_payload = ExecutionRunBatchCreateRequest(**batch_payload_data)
        result = create_execution_runs_from_executable_specs(session, batch_payload, actor)

    change.status = "regression_requested"
    regression_result = {
        "batch_id": result.batch_id,
        "created_count": result.created_count,
        "skipped_count": result.skipped_count,
        "requested_spec_ids": result.requested_spec_ids,
        "requested_by": actor.actor,
        "suite_id": payload.suite_id,
        "spec_ids": payload.spec_ids,
        "dispatch_worker": payload.dispatch_worker,
        "regression_scope": "suite" if payload.suite_id else "spec_ids",
    }
    change.merge_result_json = {
        **(change.merge_result_json or {}),
        "pre_merge_regression": regression_result,
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="code_repair_pre_merge_regression_requested",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": repository.repo_id,
            "batch_id": result.batch_id,
            "created_count": result.created_count,
            "skipped_count": result.skipped_count,
            "suite_id": payload.suite_id,
            "spec_ids": payload.spec_ids,
            "dispatch_worker": payload.dispatch_worker,
        },
    )
    return result


def request_code_repair_merge(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairMergeCommandRequest,
    actor: ActorContext,
    *,
    create_worker_command: CreateWorkerCommandFn,
) -> WorkerCommandRead:
    """创建代码修复合并后台命令，让 worker 在门禁满足后执行远端合并。"""
    run = _load_execution_run_record(session, run_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")

    command = create_worker_command(
        session,
        WorkerCommandCreate(
            command_type="merge_code_repair",
            worker_id=payload.worker_id or f"code-repair-merge:{actor.actor}",
            target_run_id=run.run_id,
            max_jobs=payload.max_jobs,
            trace_id=payload.trace_id or run.trace_id,
            payload={
                "source": "code_repair_merge_request",
                "code_change_id": change.change_id,
                "application_id": change.application_id,
                "repo_id": change.repo_id,
                "merge_request": payload.model_dump(
                    mode="json",
                    exclude={"worker_id", "max_jobs", "trace_id"},
                ),
            },
        ),
        actor,
    )
    change.worker_command_id = command.command_id
    if f"worker_command:{command.command_id}" not in change.evidence_refs_json:
        change.evidence_refs_json = [*change.evidence_refs_json, f"worker_command:{command.command_id}"]
    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="code_repair_merge_requested",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": change.repo_id,
            "worker_command_id": command.command_id,
        },
    )
    return command


def merge_code_repair_change(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairMergeRequest,
    actor: ActorContext,
    settings: Settings,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn,
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> CodeRepairChangeRead:
    """在审批、回归和远端门禁通过后合并代码修复 PR/MR。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")
    repository = _load_code_repository(session, change.repo_id)
    if payload.require_pr_open and not change.pr_url:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="pull request is required before merge")
    if payload.require_regression_passed and not _code_repair_regression_passed(
        session,
        change,
        get_execution_batch_detail=get_execution_batch_detail,
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="pre-merge regression must pass before merge")

    provider_getter = get_pull_request_provider or globals()["get_pull_request_provider"]
    provider = provider_getter(repository.provider)
    if payload.require_remote_checks_passed:
        _validate_code_repair_remote_merge_gate(session, settings, run, change, repository, provider, actor)
    try:
        merge_record = provider.merge_pull_request(
            settings=settings,
            repository=repository,
            change=change,
            metadata={
                **payload.metadata,
                "actor": actor.actor,
                "run_id": run.run_id,
                "change_id": change.change_id,
            },
        )
    except NotImplementedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CodeRepairProviderError as exc:
        change.status = "merge_failed"
        change.error = str(exc)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    change.status = "merged"
    remote_gate = dict((change.merge_result_json or {}).get("remote_gate") or {})
    if not remote_gate:
        pull_request_status = dict((change.merge_result_json or {}).get("pull_request_status") or {})
        metadata = dict(pull_request_status.get("metadata") or {})
        if any(
            key in metadata
            for key in {
                "branch_protection",
                "required_checks",
                "approval_policy",
                "required_signatures",
                "mergeable_state",
                "detailed_merge_status",
            }
        ):
            remote_gate = _code_repair_remote_gate_summary(
                provider=repository.provider,
                pull_request_status=str(pull_request_status.get("status") or "unknown"),
                branch_protection=dict(metadata.get("branch_protection") or {}),
                required_checks=dict(metadata.get("required_checks") or {}),
                approval_policy=dict(metadata.get("approval_policy") or {}),
                required_signatures=dict(metadata.get("required_signatures") or {}),
                mergeable=pull_request_status.get("mergeable") if isinstance(pull_request_status.get("mergeable"), bool) else None,
                mergeable_state=str(metadata.get("mergeable_state")) if metadata.get("mergeable_state") else None,
                detailed_merge_status=str(metadata.get("detailed_merge_status")) if metadata.get("detailed_merge_status") else None,
            )
    change.merge_result_json = {
        **(change.merge_result_json or {}),
        "remote_gate": remote_gate,
        "merge": {
            "provider": merge_record.provider,
            "pr_url": merge_record.pr_url,
            "status": merge_record.status,
            "merged_by": actor.actor,
        },
        "merged_at": utcnow().isoformat(),
        "merged_by": actor.actor,
    }
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="code_repair_change_merged",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": repository.repo_id,
            "pr_url": merge_record.pr_url,
            "status": "merged",
            "remote_gate_status": (change.merge_result_json or {}).get("remote_gate", {}).get("status"),
            "remote_gate_blockers": (change.merge_result_json or {}).get("remote_gate", {}).get("blockers", []),
        },
    )
    return serialize_code_repair_change(change)


def _code_repair_remote_gate_from_status_record(status_record: Any) -> dict[str, Any]:
    """从远端 PR 状态记录中提取合并门禁快照。"""
    metadata = dict(getattr(status_record, "metadata", {}) or {})
    merge_gate = dict(metadata.get("merge_gate") or {})
    if merge_gate:
        return merge_gate
    return _code_repair_remote_gate_summary(
        provider=str(getattr(status_record, "provider", "unknown")),
        pull_request_status=str(getattr(status_record, "status", "unknown")),
        branch_protection=dict(metadata.get("branch_protection") or {}),
        required_checks=dict(metadata.get("required_checks") or {}),
        approval_policy=dict(metadata.get("approval_policy") or {}),
        required_signatures=dict(metadata.get("required_signatures") or {}),
        mergeable=getattr(status_record, "mergeable", None),
        mergeable_state=str(metadata.get("mergeable_state")) if metadata.get("mergeable_state") else None,
        detailed_merge_status=str(metadata.get("detailed_merge_status")) if metadata.get("detailed_merge_status") else None,
    )


def _validate_code_repair_remote_merge_gate(
    session: Session,
    settings: Settings,
    run: ExecutionRun,
    change: CodeRepairChange,
    repository: CodeRepository,
    provider: Any,
    actor: ActorContext,
) -> None:
    """校验远端状态检查、审批和分支保护是否允许代码修复合并。"""
    if repository.provider not in {"github", "gitlab"}:
        return
    try:
        status_record = provider.get_pull_request_status(
            settings=settings,
            repository=repository,
            change=change,
        )
    except NotImplementedError:
        return
    except CodeRepairProviderError as exc:
        change.merge_result_json = {
            **(change.merge_result_json or {}),
            "pull_request_status": {
                "status": "sync_failed",
                "error": str(exc),
                "synced_by": actor.actor,
                "synced_at": utcnow().isoformat(),
            },
        }
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"remote pull request status unavailable: {exc}") from exc

    remote_gate = _code_repair_remote_gate_from_status_record(status_record)
    pr_status = {
        "provider": status_record.provider,
        "pr_url": status_record.pr_url,
        "status": status_record.status,
        "mergeable": status_record.mergeable,
        "metadata": status_record.metadata,
        "synced_by": actor.actor,
        "synced_at": utcnow().isoformat(),
    }
    change.merge_result_json = {
        **(change.merge_result_json or {}),
        "pull_request_status": pr_status,
        "remote_gate": remote_gate,
    }
    if remote_gate.get("status") != "passed":
        blockers = [str(item) for item in remote_gate.get("blockers") or [] if item]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "remote merge gate blocked: " + "; ".join(blockers)
                if blockers
                else "remote merge gate blocked"
            ),
        )
    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="code_repair_remote_merge_gate_passed",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "repo_id": repository.repo_id,
            "provider": repository.provider,
            "pull_request_status": status_record.status,
            "mergeable": status_record.mergeable,
            "required_checks_state": remote_gate.get("required_checks_state"),
            "branch_protection_status": remote_gate.get("branch_protection_status"),
            "approval_policy_status": remote_gate.get("approval_policy_status"),
            "merge_gate": remote_gate,
        },
    )


def merge_code_repair_change_for_run(
    session: Session,
    run_id: str,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
    get_execution_batch_detail: GetExecutionBatchDetailFn,
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> dict[str, Any]:
    """按执行 run 找到代码修复变更并执行受控合并。"""
    change_id = str(payload.get("code_change_id") or payload.get("change_id") or "").strip()
    if not change_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="merge_code_repair worker command requires payload.code_change_id",
        )
    request_payload = payload.get("merge_request")
    if not isinstance(request_payload, dict):
        request_payload = {}
    change = merge_code_repair_change(
        session,
        run_id,
        change_id,
        CodeRepairMergeRequest(**request_payload),
        actor,
        settings,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )
    return {
        "processed_runs": 1,
        "code_change_id": change.change_id,
        "code_change_status": change.status,
        "repo_id": change.repo_id,
        "pr_url": change.pr_url,
        "merge_status": (change.merge_result.get("merge") or {}).get("status"),
        "next_action": "monitor_post_merge_regression",
    }


def request_code_repair_status_sync(
    session: Session,
    run_id: str,
    change_id: str,
    payload: CodeRepairStatusSyncRequest,
    actor: ActorContext,
    *,
    create_worker_command: CreateWorkerCommandFn,
) -> WorkerCommandRead:
    """创建代码修复状态同步命令，让 worker 拉取最新 PR/MR 状态。"""
    run = _load_execution_run_record(session, run_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")

    command = create_worker_command(
        session,
        WorkerCommandCreate(
            command_type="sync_code_repair_status",
            worker_id=payload.worker_id or f"code-repair-sync:{actor.actor}",
            target_run_id=run.run_id,
            max_jobs=payload.max_jobs,
            trace_id=payload.trace_id or run.trace_id,
            payload={
                **payload.payload,
                "source": "code_repair_status_sync_request",
                "code_change_id": change.change_id,
                "application_id": change.application_id,
                "repo_id": change.repo_id,
            },
        ),
        actor,
    )
    change.worker_command_id = command.command_id
    if f"worker_command:{command.command_id}" not in change.evidence_refs_json:
        change.evidence_refs_json = [*change.evidence_refs_json, f"worker_command:{command.command_id}"]
    record_audit_event(
        session,
        trace_id=command.trace_id,
        actor=actor.actor,
        action="code_repair_status_sync_requested",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": change.repo_id,
            "worker_command_id": command.command_id,
        },
    )
    return command


def sync_code_repair_change_status_for_run(
    session: Session,
    run_id: str,
    settings: Settings | None,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
    get_execution_batch_detail: GetExecutionBatchDetailFn,
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> dict[str, Any]:
    """按执行 run 同步对应代码修复变更的远端 PR/MR 状态。"""
    change_id = str(payload.get("code_change_id") or payload.get("change_id") or "").strip()
    if not change_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="sync_code_repair_status worker command requires payload.code_change_id",
        )
    change = sync_code_repair_change_status(
        session,
        run_id,
        change_id,
        actor,
        settings=settings,
        get_execution_batch_detail=get_execution_batch_detail,
        get_pull_request_provider=get_pull_request_provider,
    )
    return {
        "processed_runs": 1,
        "code_change_id": change.change_id,
        "code_change_status": change.status,
        "repo_id": change.repo_id,
        "pull_request_status": (change.merge_result.get("pull_request_status") or {}).get("status"),
        "regression_batch_id": change.regression_batch_id,
        "regression_status": (change.merge_result.get("pre_merge_regression") or {}).get("status"),
        "next_action": "merge_when_allowed" if change.status == "regression_passed" else "inspect_status",
    }


def sync_code_repair_change_statuses(
    session: Session,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
    get_execution_batch_detail: GetExecutionBatchDetailFn,
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> dict[str, Any]:
    """批量同步待刷新的代码修复变更状态，并汇总成功和失败数量。"""
    default_statuses = [
        "pr_opened",
        "regression_requested",
        "regression_running",
        "regression_passed",
        "regression_failed",
        "merge_ready",
        "merge_failed",
    ]
    raw_statuses = payload.get("statuses")
    statuses = [str(item) for item in raw_statuses if item] if isinstance(raw_statuses, list) else default_statuses
    limit = int(payload.get("limit") or payload.get("max_changes") or 50)
    limit = max(1, min(limit, 500))
    repo_id = str(payload.get("repo_id") or "").strip() or None
    provider = str(payload.get("provider") or "").strip() or None
    dry_run = bool(payload.get("dry_run") or False)

    query = (
        select(CodeRepairChange)
        .where(
            CodeRepairChange.deleted_at.is_(None),
            CodeRepairChange.pr_url.is_not(None),
            CodeRepairChange.status.in_(statuses),
        )
        .order_by(CodeRepairChange.updated_at.asc(), CodeRepairChange.created_at.asc())
        .limit(limit)
    )
    if repo_id:
        query = query.where(CodeRepairChange.repo_id == repo_id)
    changes = list(session.scalars(query))
    if provider:
        changes = [
            change
            for change in changes
            if (session.scalar(select(CodeRepository.provider).where(CodeRepository.repo_id == change.repo_id)) == provider)
        ]

    synced: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for change in changes:
        if dry_run:
            synced.append({"change_id": change.change_id, "status": change.status, "dry_run": True})
            continue
        try:
            result = sync_code_repair_change_status(
                session,
                change.run_id,
                change.change_id,
                actor,
                settings=settings,
                get_execution_batch_detail=get_execution_batch_detail,
                get_pull_request_provider=get_pull_request_provider,
            )
            synced.append(
                {
                    "change_id": result.change_id,
                    "status": result.status,
                    "repo_id": result.repo_id,
                    "pull_request_status": (result.merge_result.get("pull_request_status") or {}).get("status"),
                    "regression_status": (result.merge_result.get("pre_merge_regression") or {}).get("status"),
                }
            )
        except HTTPException as exc:
            failed.append({"change_id": change.change_id, "error": str(exc.detail)})
        except Exception as exc:  # pragma: no cover - defensive batch isolation
            failed.append({"change_id": change.change_id, "error": str(exc)})

    trace_id = str(payload.get("trace_id") or make_id("TRACE"))
    record_audit_event(
        session,
        trace_id=trace_id,
        actor=actor.actor,
        action="code_repair_statuses_synced",
        resource_type="code_repair_status_sync",
        resource_id=trace_id,
        outcome=AuditOutcome.FAILED if failed and not synced else AuditOutcome.SUCCESS,
        details={
            "requested_statuses": statuses,
            "repo_id": repo_id,
            "provider": provider,
            "limit": limit,
            "dry_run": dry_run,
            "synced_count": len(synced),
            "failed_count": len(failed),
        },
    )
    return {
        "processed_jobs": len(synced),
        "processed_changes": len(synced),
        "failed_changes": len(failed),
        "dry_run": dry_run,
        "synced": synced,
        "failed": failed,
    }


def sync_code_repair_change_status(
    session: Session,
    run_id: str,
    change_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn,
    get_pull_request_provider: PullRequestProviderGetter | None = None,
) -> CodeRepairChangeRead:
    """从代码托管 provider 拉取单条 PR/MR 状态并更新平台记录。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    change = _load_code_repair_change_record(session, change_id)
    if change.run_id != run.run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code repair change does not match execution run")

    previous_status = change.status
    pr_status: dict[str, Any] | None = None
    if settings is not None and (change.pr_url or (change.merge_result_json or {}).get("pull_request")):
        repository = _load_code_repository(session, change.repo_id)
        provider_getter = get_pull_request_provider or globals()["get_pull_request_provider"]
        provider = provider_getter(repository.provider)
        try:
            status_record = provider.get_pull_request_status(
                settings=settings,
                repository=repository,
                change=change,
            )
            pr_status = {
                "provider": status_record.provider,
                "pr_url": status_record.pr_url,
                "status": status_record.status,
                "mergeable": status_record.mergeable,
                "metadata": status_record.metadata,
                "synced_by": actor.actor,
                "synced_at": utcnow().isoformat(),
            }
            remote_gate = _code_repair_remote_gate_from_status_record(status_record)
            change.merge_result_json = {
                **(change.merge_result_json or {}),
                "pull_request_status": pr_status,
                "remote_gate": remote_gate,
            }
            if status_record.status == "merged":
                change.status = "merged"
        except NotImplementedError:
            pr_status = None
        except CodeRepairProviderError as exc:
            pr_status = {
                "status": "sync_failed",
                "error": str(exc),
                "synced_by": actor.actor,
                "synced_at": utcnow().isoformat(),
            }
            existing_remote_gate = dict((change.merge_result_json or {}).get("remote_gate") or {})
            if not existing_remote_gate:
                fallback_pull_request_status = dict((change.merge_result_json or {}).get("pull_request_status") or {})
                fallback_metadata = dict(fallback_pull_request_status.get("metadata") or {})
                if any(
                    key in fallback_metadata
                    for key in {"branch_protection", "required_checks", "approval_policy", "required_signatures"}
                ):
                    existing_remote_gate = _code_repair_remote_gate_summary(
                        provider=repository.provider,
                        pull_request_status=str(fallback_pull_request_status.get("status") or "unknown"),
                        branch_protection=dict(fallback_metadata.get("branch_protection") or {}),
                        required_checks=dict(fallback_metadata.get("required_checks") or {}),
                        approval_policy=dict(fallback_metadata.get("approval_policy") or {}),
                        required_signatures=dict(fallback_metadata.get("required_signatures") or {}),
                        mergeable=fallback_pull_request_status.get("mergeable")
                        if isinstance(fallback_pull_request_status.get("mergeable"), bool)
                        else None,
                        mergeable_state=str(fallback_metadata.get("mergeable_state"))
                        if fallback_metadata.get("mergeable_state")
                        else None,
                        detailed_merge_status=str(fallback_metadata.get("detailed_merge_status"))
                        if fallback_metadata.get("detailed_merge_status")
                        else None,
                    )
            change.merge_result_json = {
                **(change.merge_result_json or {}),
                "pull_request_status": pr_status,
                "remote_gate": existing_remote_gate,
            }

    live_regression = _code_repair_regression_snapshot(
        session,
        change,
        get_execution_batch_detail=get_execution_batch_detail,
    )
    if live_regression is not None:
        change.merge_result_json = {
            **(change.merge_result_json or {}),
            "pre_merge_regression": {
                **dict((change.merge_result_json or {}).get("pre_merge_regression") or {}),
                **live_regression,
                "synced_by": actor.actor,
                "synced_at": utcnow().isoformat(),
            },
        }
        if change.status not in {"merged", "merge_failed", "archived"}:
            change.status = str(live_regression["status"])

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="code_repair_status_synced",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run.run_id,
            "application_id": change.application_id,
            "repo_id": change.repo_id,
            "previous_status": previous_status,
            "status": change.status,
            "pull_request_status": pr_status.get("status") if pr_status else None,
            "remote_gate_status": (change.merge_result_json or {}).get("remote_gate", {}).get("status"),
            "regression_batch_id": live_regression.get("batch_id") if live_regression else None,
        },
    )
    return serialize_code_repair_change(
        change,
        session=session,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def attach_worker_command_to_code_repair_regression(
    session: Session,
    change_id: str,
    command: WorkerCommandRead,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn | None = None,
) -> CodeRepairChangeRead:
    """把回归执行命令 ID 写入代码修复变更，便于前端追踪合并前验证。"""
    change = _load_code_repair_change_record(session, change_id)
    regression = dict((change.merge_result_json or {}).get("pre_merge_regression") or {})
    regression["worker_command_id"] = command.command_id
    regression["worker_status"] = command.status
    regression["worker_id"] = command.worker_id
    change.status = "regression_running"
    change.merge_result_json = {
        **(change.merge_result_json or {}),
        "pre_merge_regression": regression,
    }
    return serialize_code_repair_change(
        change,
        session=session,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def _code_repair_regression_passed(
    session: Session,
    change: CodeRepairChange,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn,
) -> bool:
    """判断代码修复合并前回归是否已经成功通过。"""
    live_regression = _code_repair_regression_snapshot(
        session,
        change,
        get_execution_batch_detail=get_execution_batch_detail,
    )
    return bool(live_regression and live_regression.get("status") == "regression_passed")


def _code_repair_regression_snapshot(
    session: Session,
    change: CodeRepairChange,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn,
) -> dict[str, Any] | None:
    """汇总代码修复回归执行的状态、run ID 和失败原因。"""
    regression = (change.merge_result_json or {}).get("pre_merge_regression")
    if not isinstance(regression, dict):
        return None
    batch_id = regression.get("batch_id")
    if not isinstance(batch_id, str) or not batch_id:
        return None
    batch = session.scalar(select(ExecutionBatch).where(ExecutionBatch.batch_id == batch_id))
    if batch is None:
        return {
            **regression,
            "batch_id": batch_id,
            "status": "regression_failed",
            "batch_status": "missing",
            "error": f"execution batch {batch_id!r} not found",
        }
    detail = get_execution_batch_detail(session, batch.batch_id)
    run_statuses = {item.run.run_id: str(item.run.status) for item in detail.run_details}
    executable_statuses = [
        str(item.run.status)
        for item in detail.run_details
        if item.run.executable_spec_id
    ]
    failed_statuses = {
        ExecutionStatus.FAILED.value,
        ExecutionStatus.ERROR.value,
        ExecutionStatus.BLOCKED.value,
        ExecutionStatus.CANCELLED.value,
    }
    active_statuses = {
        ExecutionStatus.QUEUED.value,
        ExecutionStatus.RUNNING.value,
    }
    if detail.status == "passed" and executable_statuses and all(
        run_status == ExecutionStatus.PASSED.value for run_status in executable_statuses
    ):
        status_value = "regression_passed"
    elif detail.status in {"failed", "error", "blocked", "cancelled"} or set(executable_statuses) & failed_statuses:
        status_value = "regression_failed"
    elif detail.status in {"queued", "running", "cancel_requested"} or set(executable_statuses) & active_statuses:
        status_value = "regression_running"
    else:
        status_value = "regression_failed" if not executable_statuses else "regression_requested"
    return {
        **regression,
        "batch_id": batch_id,
        "status": status_value,
        "batch_status": detail.status,
        "run_statuses": run_statuses,
        "passed_count": sum(1 for run_status in executable_statuses if run_status == ExecutionStatus.PASSED.value),
        "failed_count": sum(1 for run_status in executable_statuses if run_status in failed_statuses),
        "active_count": sum(1 for run_status in executable_statuses if run_status in active_statuses),
        "run_count": len(executable_statuses),
    }


def _load_repair_application_record(session: Session, application_id: str) -> RepairApplication:
    """从数据库、配置或文件中加载修复申请，并把缺失情况转换成调用方可处理的结果。"""
    application = session.scalar(select(RepairApplication).where(RepairApplication.application_id == application_id))
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"repair application {application_id!r} not found",
        )
    return application


def _load_code_repair_change_record(session: Session, change_id: str) -> CodeRepairChange:
    """从数据库、配置或文件中加载代码修复变更，并把缺失情况转换成调用方可处理的结果。"""
    change = session.scalar(
        select(CodeRepairChange).where(
            CodeRepairChange.change_id == change_id,
            CodeRepairChange.deleted_at.is_(None),
        )
    )
    if change is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    return change


def list_code_repair_changes(
    session: Session,
    *,
    run_id: str | None = None,
    application_id: str | None = None,
    repo_id: str | None = None,
    status_value: str | None = None,
    limit: int = 100,
    get_execution_batch_detail: GetExecutionBatchDetailFn | None = None,
) -> list[CodeRepairChangeRead]:
    """按修复申请查询代码修复变更列表，供修复详情页展示 PR 闭环状态。"""
    query = select(CodeRepairChange).where(CodeRepairChange.deleted_at.is_(None))
    if run_id is not None:
        _load_execution_run_record(session, run_id)
        query = query.where(CodeRepairChange.run_id == run_id)
    if application_id is not None:
        query = query.where(CodeRepairChange.application_id == application_id)
    if repo_id is not None:
        query = query.where(CodeRepairChange.repo_id == repo_id)
    if status_value is not None:
        query = query.where(CodeRepairChange.status == status_value)
    query = query.order_by(CodeRepairChange.created_at.desc(), CodeRepairChange.change_id.desc()).limit(limit)
    return [
        serialize_code_repair_change(
            change,
            session=session,
            get_execution_batch_detail=get_execution_batch_detail,
        )
        for change in session.scalars(query)
    ]


def get_code_repair_change(
    session: Session,
    change_id: str,
    *,
    get_execution_batch_detail: GetExecutionBatchDetailFn | None = None,
) -> CodeRepairChangeRead:
    """读取单条代码修复变更，并展开 PR、回归、合并和远端门禁信息。"""
    return serialize_code_repair_change(
        _load_code_repair_change_record(session, change_id),
        session=session,
        get_execution_batch_detail=get_execution_batch_detail,
    )


def _validate_code_repair_approval(
    session: Session,
    approval_id: str | None,
    application: RepairApplication,
) -> None:
    """在打开 PR、回归或合并前确认代码修复变更已获得必要审批。"""
    if not approval_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="approved repair approval is required before code repair")
    approval = session.scalar(select(ApprovalRequest).where(ApprovalRequest.approval_id == approval_id))
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"approval request {approval_id!r} not found")
    if approval.status != ApprovalStatus.APPROVED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"approval request {approval_id!r} is {approval.status}; approved status is required",
        )
    allowed_resources = {application.suggestion_id, application.application_id}
    if approval.resource_id not in allowed_resources:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="approval request does not belong to the repair suggestion or application",
        )


def _default_code_repair_branch(application_id: str, change_id: str) -> str:
    """根据仓库配置和变更 ID 生成默认代码修复分支名。"""
    suffix = change_id.rsplit("-", maxsplit=1)[-1].lower()
    safe_application = _safe_business_id(application_id).lower()
    return f"ai-repair/{safe_application}-{suffix}"


def _patch_entries_from_repair_application(
    application: RepairApplication,
    suggestion: RepairSuggestion,
    request_payload: dict[str, Any],
) -> list[dict[str, Any]]:
    """从修复申请 metadata 中提取补丁条目列表。"""
    explicit_patch = request_payload.get("patch")
    if isinstance(explicit_patch, list):
        return [dict(item) for item in explicit_patch if isinstance(item, dict)]

    patch_entries: list[dict[str, Any]] = []
    for index, preview in enumerate(application.patch_preview_json or [], start=1):
        patch_entries.append(
            {
                "index": index,
                "operation": "preview",
                "file_path": "AI_REPAIR_PREVIEW.md",
                "target": preview.get("target") or f"repair change {index}",
                "change": preview.get("change"),
                "reason": preview.get("reason"),
                "suggestion_type": suggestion.type,
                "application_id": application.application_id,
                "requires_code_mapping": True,
            }
        )
    return patch_entries


def _has_executable_patch_entries(patch_entries: list[dict[str, Any]]) -> bool:
    """判断修复申请是否包含可执行补丁条目。"""
    executable_operations = {"write_file", "create_file", "append_file", "replace_text", "delete_file"}
    return any(str(entry.get("operation") or "").strip() in executable_operations for entry in patch_entries or [])


def _apply_code_repair_to_controlled_worktree(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
) -> dict[str, Any]:
    """把代码修复应用到受控工作树并把结果映射成服务层统一结构。"""
    try:
        result = apply_patch_to_controlled_worktree(
            settings=settings,
            repository=repository,
            change=change,
            patch_entries=list(change.patch_json or []),
        )
        return {
            "patch": result.patch,
            "changed_files": result.changed_files,
            "diff_path": str(result.diff_path),
            "manifest_path": f"artifact:{result.manifest_path}",
            "validation": result.validation,
        }
    except (CodeRepairProviderError, ValueError) as exc:
        return _generate_code_repair_error_artifacts(settings, repository, change, str(exc))


def _generate_code_repair_error_artifacts(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    error: str,
) -> dict[str, Any]:
    """为代码修复失败生成错误摘要和补丁上下文产物。"""
    artifact_dir = code_repair_artifact_dir(settings, change.change_id)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = artifact_dir / "worktree-error.json"
    validation = {
        "status": "failed",
        "checks": [_code_repair_check("controlled_worktree", "failed", error)],
        "blockers": [error],
        "worktree_applied": False,
        "repo_id": repository.repo_id,
        "error": error,
    }
    manifest_path.write_text(
        json.dumps(
            {
                "change_id": change.change_id,
                "repo_id": repository.repo_id,
                "status": "failed",
                "validation": validation,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )
    sync_artifact_path(settings, manifest_path)
    return {
        "patch": list(change.patch_json or []),
        "changed_files": [],
        "diff_path": None,
        "manifest_path": f"artifact:{manifest_path}",
        "validation": validation,
    }


def _code_repair_apply_audit_action(status_value: str) -> str:
    """根据补丁应用结果选择代码修复审计动作名称。"""
    if status_value == "worktree_applied":
        return "code_repair_change_worktree_applied"
    if status_value == "previewed":
        return "code_repair_change_previewed"
    return "code_repair_change_apply_failed"


def _code_repair_apply_next_action(status_value: str) -> str:
    """根据补丁应用结果给出下一步动作提示。"""
    if status_value == "worktree_applied":
        return "open_pull_request"
    if status_value == "previewed":
        return "approve_apply_to_worktree_or_manual_patch"
    return "fix_repository_or_patch_mapping"


def _generate_code_repair_preview_artifacts(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    application: RepairApplication,
    suggestion: RepairSuggestion,
) -> dict[str, Any]:
    """生成代码修复预览产物，包括补丁摘要、diff 和受影响文件。"""
    patch_entries = list(change.patch_json or _patch_entries_from_repair_application(application, suggestion, change.payload_json or {}))
    checks: list[dict[str, str]] = []
    blockers: list[str] = []
    repo_path: Path | None = None

    checks.append(_code_repair_check("repository_status", "passed" if repository.status == "active" else "failed", repository.status))
    if repository.status != "active":
        blockers.append(f"repository_status_{repository.status}")

    supported_worktree_providers = {"local", "github", "gitlab"}
    if repository.provider not in supported_worktree_providers:
        checks.append(_code_repair_check("provider_support", "failed", "Repository provider is not supported for code repair preview."))
        blockers.append(f"provider_{repository.provider}_not_supported")
    else:
        checks.append(_code_repair_check("provider_support", "passed", f"{repository.provider} repository preview is supported with local_path."))

    if repository.provider in supported_worktree_providers:
        if repository.local_path:
            repo_path = Path(repository.local_path).expanduser().resolve()
            if not repo_path.exists() or not repo_path.is_dir():
                checks.append(_code_repair_check("local_path", "failed", f"{repo_path} is not an existing directory."))
                blockers.append("local_path_not_found")
            else:
                checks.append(_code_repair_check("local_path", "passed", str(repo_path)))
                git_dir = repo_path / ".git"
                checks.append(
                    _code_repair_check(
                        "git_metadata",
                        "passed" if git_dir.exists() else "warning",
                        ".git directory found." if git_dir.exists() else "No .git directory found; preview generated without git branch validation.",
                    )
                )
        else:
            checks.append(
                _code_repair_check(
                    "local_path",
                    "warning",
                    "local_path is not configured; preview will rely on remote clone during executable patch application.",
                )
            )
            if not repository.remote_url:
                checks.append(_code_repair_check("remote_url", "failed", "remote_url is required when local_path is not configured."))
                blockers.append("remote_url_required")
            else:
                checks.append(_code_repair_check("remote_url", "passed", "remote_url configured."))

    if not patch_entries:
        checks.append(_code_repair_check("patch_entries", "failed", "No patch entries are available from repair application."))
        blockers.append("patch_entries_empty")
    else:
        checks.append(_code_repair_check("patch_entries", "passed", f"{len(patch_entries)} patch preview entries."))

    artifact_dir = Path(settings.artifact_root).expanduser().resolve() / "code-repairs" / change.change_id
    artifact_dir.mkdir(parents=True, exist_ok=True)
    diff_path = artifact_dir / "patch-preview.diff"
    manifest_path = artifact_dir / "manifest.json"

    changed_files = [
        {
            "path": entry.get("file_path") or "AI_REPAIR_PREVIEW.md",
            "operation": entry.get("operation") or "preview",
            "preview_only": True,
            "requires_code_mapping": bool(entry.get("requires_code_mapping", True)),
        }
        for entry in patch_entries
    ]
    diff_text = _render_code_repair_preview_diff(change, repository, patch_entries)
    diff_path.write_text(diff_text, encoding="utf-8")
    sync_artifact_path(settings, diff_path)

    validation_status = "failed" if blockers else "passed"
    validation = {
        "status": validation_status,
        "checks": checks,
        "blockers": blockers,
        "worktree_applied": False,
        "preview_only": True,
        "repo_id": repository.repo_id,
        "repo_path": str(repo_path) if repo_path is not None else None,
        "base_branch": change.base_branch,
        "branch_name": change.branch_name,
        "error": "; ".join(blockers) if blockers else None,
    }
    manifest = {
        "change_id": change.change_id,
        "application_id": application.application_id,
        "suggestion_id": suggestion.suggestion_id,
        "repo_id": repository.repo_id,
        "status": validation_status,
        "diff_path": str(diff_path),
        "patch": patch_entries,
        "changed_files": changed_files,
        "validation": validation,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    sync_artifact_path(settings, manifest_path)
    return {
        "patch": patch_entries,
        "changed_files": changed_files,
        "diff_path": str(diff_path),
        "manifest_path": f"artifact:{manifest_path}",
        "validation": validation,
    }


def _code_repair_check(name: str, status_value: str, message: str) -> dict[str, str]:
    """生成代码修复预览中的单项检查结果。"""
    return {"name": name, "status": status_value, "message": message}


def _render_code_repair_preview_diff(
    change: CodeRepairChange,
    repository: CodeRepository,
    patch_entries: list[dict[str, Any]],
) -> str:
    """把代码修复补丁条目渲染为统一 diff，供预览和审计查看。"""
    content_lines = [
        "# AI Repair Preview",
        "",
        f"- change_id: {change.change_id}",
        f"- repo_id: {repository.repo_id}",
        f"- base_branch: {change.base_branch}",
        f"- branch_name: {change.branch_name}",
        f"- preview_only: true",
        "",
        "## Proposed Changes",
    ]
    for entry in patch_entries:
        content_lines.extend(
            [
                "",
                f"### {entry.get('target') or entry.get('file_path') or 'repair change'}",
                "",
                f"- operation: {entry.get('operation') or 'preview'}",
                f"- file_path: {entry.get('file_path') or 'AI_REPAIR_PREVIEW.md'}",
                f"- change: {entry.get('change') or ''}",
                f"- reason: {entry.get('reason') or ''}",
                f"- requires_code_mapping: {bool(entry.get('requires_code_mapping', True))}",
            ]
        )

    diff_lines = [
        "diff --git a/AI_REPAIR_PREVIEW.md b/AI_REPAIR_PREVIEW.md",
        "new file mode 100644",
        "index 0000000..0000001",
        "--- /dev/null",
        "+++ b/AI_REPAIR_PREVIEW.md",
        f"@@ -0,0 +1,{len(content_lines)} @@",
    ]
    diff_lines.extend(f"+{line}" for line in content_lines)
    return "\n".join(diff_lines) + "\n"
