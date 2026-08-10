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
from ai_test_platform.application.code_repair import code_repair_artifact_dir


def record_code_repair_webhook_event(
    session: Session,
    settings: Settings,
    provider: str,
    event_name: str | None,
    payload: dict[str, Any],
    headers: Any,
    actor: ActorContext,
    *,
    sync_code_repair_change_status: Any,
) -> CodeRepairWebhookRead:
    """保存代码修复 Webhook 事件，并用事件提示更新匹配的变更状态。"""
    provider_name = provider.strip().lower()
    summary = _code_repair_webhook_summary(provider_name, event_name, payload, headers)
    webhook_actor = ActorContext(
        actor=f"system:webhook:{provider_name}",
        roles=(),
        tenant_id=actor.tenant_id,
        auth_type="webhook",
        authenticated=False,
    )

    original_tenant_id = session.info.get("tenant_id")
    bind_session_tenant(session, None)
    repository = _load_code_repair_repository_for_webhook(session, provider_name, summary)
    if repository is None:
        if original_tenant_id:
            bind_session_tenant(session, str(original_tenant_id))
        record_audit_event(
            session,
            trace_id=str(summary["delivery_id"]),
            actor=webhook_actor.actor,
            action="code_repair_webhook_ignored",
            resource_type="code_repair_webhook",
            resource_id=str(summary["delivery_id"]),
            outcome=AuditOutcome.SUCCESS,
            details={
                "provider": provider_name,
                "event": summary["event"],
                "reason": "repository_not_found",
                "repository_references": summary["repository_references"],
            },
        )
        return CodeRepairWebhookRead(
            provider=provider_name,
            event=str(summary["event"]),
            action="repository_not_found",
            ignored=True,
            status="ignored",
            sync_performed=False,
            summary=summary,
        )

    bind_session_tenant(session, repository.tenant_id)
    change = _load_code_repair_change_for_webhook(session, repository, summary)
    if change is None:
        record_audit_event(
            session,
            trace_id=str(summary["delivery_id"]),
            actor=webhook_actor.actor,
            action="code_repair_webhook_ignored",
            resource_type="code_repair_webhook",
            resource_id=str(summary["delivery_id"]),
            outcome=AuditOutcome.SUCCESS,
            details={
                "provider": provider_name,
                "event": summary["event"],
                "reason": "change_not_found",
                "repo_id": repository.repo_id,
                "repository_references": summary["repository_references"],
                "change_reference": summary["change_reference"],
            },
        )
        return CodeRepairWebhookRead(
            provider=provider_name,
            event=str(summary["event"]),
            action="change_not_found",
            ignored=True,
            repository_id=repository.repo_id,
            status="ignored",
            sync_performed=False,
            summary=summary,
        )

    webhook_record_path = _write_code_repair_webhook_record(
        settings,
        repository,
        change,
        summary,
        payload=payload,
    )
    webhook_events = list((change.merge_result_json or {}).get("webhook_events") or [])
    webhook_events.append(summary)
    change.merge_result_json = {
        **(change.merge_result_json or {}),
        "webhook_events": _trim_code_repair_webhook_events(webhook_events),
        "last_webhook_event": summary,
    }
    if summary.get("pr_url") and not change.pr_url:
        change.pr_url = str(summary["pr_url"])
    _apply_code_repair_webhook_status_hint(change, summary)

    sync_performed = False
    sync_status = change.status
    merged_result = dict(change.merge_result_json or {})
    if change.pr_url:
        try:
            synced_change = sync_code_repair_change_status(
                session,
                change.run_id,
                change.change_id,
                webhook_actor,
                settings=settings,
            )
            sync_performed = True
            sync_status = synced_change.status
            merged_result = dict(synced_change.merge_result)
        except HTTPException as exc:
            sync_status = "sync_failed"
            merged_result = dict(change.merge_result_json or merged_result)
            merged_result = {
                **merged_result,
                "webhook_sync_error": str(exc.detail),
            }
        except Exception as exc:  # pragma: no cover - defensive webhook isolation
            sync_status = "sync_failed"
            merged_result = dict(change.merge_result_json or merged_result)
            merged_result = {
                **merged_result,
                "webhook_sync_error": str(exc),
            }
        change.merge_result_json = merged_result

    record_audit_event(
        session,
        trace_id=str(summary["delivery_id"]),
        actor=webhook_actor.actor,
        action="code_repair_webhook_processed",
        resource_type="code_repair_change",
        resource_id=change.change_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "provider": provider_name,
            "event": summary["event"],
            "repo_id": repository.repo_id,
            "change_id": change.change_id,
            "pr_url": change.pr_url,
            "status": sync_status,
            "sync_performed": sync_performed,
            "webhook_record_path": str(webhook_record_path),
        },
    )
    return CodeRepairWebhookRead(
        provider=provider_name,
        event=str(summary["event"]),
        action="synced" if sync_performed else "recorded",
        ignored=False,
        repository_id=repository.repo_id,
        change_id=change.change_id,
        status=sync_status,
        pr_url=change.pr_url,
        pr_number=_code_repair_change_pull_request_number(change),
        branch_name=change.branch_name,
        webhook_record_path=str(webhook_record_path),
        sync_performed=sync_performed,
        sync_status=sync_status,
        summary=summary,
        merge_result=merged_result,
    )


def _load_code_repair_repository_for_webhook(
    session: Session,
    provider_name: str,
    summary: dict[str, Any],
) -> CodeRepository | None:
    """根据 Webhook payload 中的仓库引用定位平台代码仓库配置。"""
    repository_refs = {str(item) for item in summary.get("repository_references") or [] if item}
    query = select(CodeRepository).where(CodeRepository.deleted_at.is_(None), CodeRepository.provider == provider_name)
    repositories = list(session.scalars(query.order_by(CodeRepository.updated_at.desc(), CodeRepository.created_at.desc())))
    for repository in repositories:
        if repository.repo_id in repository_refs:
            return repository
        for candidate in _code_repair_repository_reference_candidates(repository):
            if candidate and candidate in repository_refs:
                return repository
    return None


def _code_repair_repository_reference_candidates(repository: CodeRepository) -> set[str]:
    """从 Webhook payload 中提取可匹配仓库的 URL、名称和路径候选值。"""
    metadata = dict(repository.metadata_json or {})
    candidates: set[str] = {repository.repo_id}
    remote_reference = _code_repair_remote_reference(repository)
    if remote_reference:
        candidates.add(remote_reference)
    if repository.provider == "github":
        owner = metadata.get("owner")
        repo = metadata.get("repo")
        if owner and repo:
            candidates.add(f"{owner}/{str(repo).removesuffix('.git')}")
        if repository.name:
            candidates.add(str(repository.name))
    elif repository.provider == "gitlab":
        project_id = metadata.get("project_id")
        project_path = metadata.get("project_path")
        if project_id:
            candidates.add(str(project_id))
        if project_path:
            candidates.add(str(project_path))
    return {candidate for candidate in candidates if candidate}


def _code_repair_remote_reference(repository: CodeRepository) -> str | None:
    """把仓库远端地址转成可与 Webhook payload 比对的规范化引用。"""
    remote = str(repository.remote_url or "").strip()
    metadata = dict(repository.metadata_json or {})
    if repository.provider == "github":
        owner = metadata.get("owner")
        repo = metadata.get("repo")
        if owner and repo:
            return f"{owner}/{str(repo).removesuffix('.git')}"
    if repository.provider == "gitlab":
        project_path = metadata.get("project_path")
        project_id = metadata.get("project_id")
        if project_path:
            return str(project_path)
        if project_id:
            return str(project_id)
    if remote.startswith("git@") and ":" in remote:
        remote = remote.split(":", maxsplit=1)[1]
    else:
        parsed = urlparse(remote)
        remote = parsed.path or remote
    return remote.strip("/").removesuffix(".git") or None


def _load_code_repair_change_for_webhook(
    session: Session,
    repository: CodeRepository,
    summary: dict[str, Any],
) -> CodeRepairChange | None:
    """根据 Webhook 事件中的 PR 编号、URL 或 head SHA 定位代码修复变更。"""
    query = (
        select(CodeRepairChange)
        .where(CodeRepairChange.deleted_at.is_(None), CodeRepairChange.repo_id == repository.repo_id)
        .order_by(CodeRepairChange.updated_at.desc(), CodeRepairChange.created_at.desc())
    )
    changes = list(session.scalars(query))
    for change in changes:
        if _code_repair_webhook_matches_change(change, summary):
            return change
    return None


def _code_repair_webhook_matches_change(change: CodeRepairChange, summary: dict[str, Any]) -> bool:
    """判断 Webhook 事件是否命中指定代码修复变更。"""
    reference = dict(summary.get("change_reference") or {})
    pr_number = reference.get("pr_number")
    if pr_number is not None and _code_repair_change_pull_request_number(change) == pr_number:
        return True
    pr_url = reference.get("pr_url")
    if pr_url and _code_repair_change_pull_request_url(change) == str(pr_url):
        return True
    branch_name = reference.get("branch_name")
    if branch_name and str(branch_name) == change.branch_name:
        return True
    head_sha = reference.get("head_sha")
    if head_sha and _code_repair_change_head_sha(change) == str(head_sha):
        return True
    return False


def _code_repair_change_pull_request_number(change: CodeRepairChange) -> int | None:
    """从代码修复变更 metadata 中读取 PR/MR 编号。"""
    pull_request = dict((change.merge_result_json or {}).get("pull_request") or {})
    value = pull_request.get("pr_number") or pull_request.get("mr_iid")
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _code_repair_change_pull_request_url(change: CodeRepairChange) -> str | None:
    """从代码修复变更 metadata 中读取 PR/MR URL。"""
    pull_request = dict((change.merge_result_json or {}).get("pull_request") or {})
    value = pull_request.get("pr_url") or change.pr_url
    return str(value) if value else None


def _code_repair_change_head_sha(change: CodeRepairChange) -> str | None:
    """从代码修复变更 metadata 中读取 head commit SHA。"""
    merge_result = dict(change.merge_result_json or {})
    pull_request_status = dict(merge_result.get("pull_request_status") or {})
    metadata = dict(pull_request_status.get("metadata") or {})
    value = metadata.get("head_sha") or metadata.get("sha")
    return str(value) if value else None


def _code_repair_webhook_summary(
    provider_name: str,
    event_name: str | None,
    payload: dict[str, Any],
    headers: Any,
) -> dict[str, Any]:
    """把 Webhook payload 压缩成安全摘要，供审计和排障查看。"""
    normalized_event = str(
        event_name
        or payload.get("action")
        or payload.get("object_kind")
        or payload.get("event_type")
        or "unknown"
    ).strip()
    repository_references = _code_repair_webhook_repository_references(provider_name, payload)
    change_reference = _code_repair_webhook_change_reference(provider_name, payload)
    status_hint = _code_repair_webhook_status_hint(provider_name, normalized_event, payload, change_reference)
    delivery_id = _code_repair_webhook_delivery_id(provider_name, headers)
    return {
        "provider": provider_name,
        "event": normalized_event,
        "action": str(payload.get("action") or payload.get("object_attributes", {}).get("action") or normalized_event),
        "delivery_id": delivery_id,
        "repository_references": repository_references,
        "change_reference": change_reference,
        "status_hint": status_hint,
        "pr_number": change_reference.get("pr_number"),
        "pr_url": change_reference.get("pr_url"),
        "branch_name": change_reference.get("branch_name"),
        "head_sha": change_reference.get("head_sha"),
        "received_at": utcnow().isoformat(),
        "headers": _code_repair_webhook_headers(headers),
    }


def _code_repair_webhook_delivery_id(provider_name: str, headers: Any) -> str:
    """从请求头或 payload 中提取 Webhook delivery ID。"""
    header_keys = [
        "X-GitHub-Delivery",
        "X-Gitlab-Event-UUID",
        "X-Request-Id",
        "X-Request-ID",
    ]
    for key in header_keys:
        value = headers.get(key) if headers is not None else None
        if value:
            return str(value)
    return make_id(f"{provider_name.upper()}-WEBHOOK")


def _code_repair_webhook_headers(headers: Any) -> dict[str, str]:
    """筛选并脱敏代码修复 Webhook 请求头，避免记录敏感值。"""
    allowed = {
        "x-github-event",
        "x-github-delivery",
        "x-gitlab-event",
        "x-gitlab-event-uuid",
        "x-request-id",
        "user-agent",
    }
    summary: dict[str, str] = {}
    if headers is None:
        return summary
    for key in allowed:
        value = headers.get(key)
        if value:
            summary[key] = str(value)
    return summary


def _code_repair_webhook_repository_references(provider_name: str, payload: dict[str, Any]) -> list[str]:
    """提取 Webhook payload 中的仓库引用列表用于匹配平台仓库。"""
    values: list[str] = []
    if provider_name == "github":
        repository = payload.get("repository") if isinstance(payload.get("repository"), dict) else {}
        owner = repository.get("owner") if isinstance(repository.get("owner"), dict) else {}
        full_name = repository.get("full_name")
        name = repository.get("name")
        owner_login = owner.get("login")
        if full_name:
            values.append(str(full_name))
        if owner_login and name:
            values.append(f"{owner_login}/{name}")
        if repository.get("html_url"):
            path = urlparse(str(repository["html_url"])).path.strip("/")
            if path:
                values.append(path.removesuffix(".git"))
        if repository.get("id") is not None:
            values.append(str(repository["id"]))
    elif provider_name == "gitlab":
        project = payload.get("project") if isinstance(payload.get("project"), dict) else {}
        object_attributes = payload.get("object_attributes") if isinstance(payload.get("object_attributes"), dict) else {}
        for candidate in [
            project.get("path_with_namespace"),
            project.get("name_with_namespace"),
            project.get("path"),
            project.get("id"),
            object_attributes.get("target_path_with_namespace"),
            object_attributes.get("source_path_with_namespace"),
        ]:
            if candidate is not None:
                values.append(str(candidate))
        if project.get("web_url"):
            path = urlparse(str(project["web_url"])).path.strip("/")
            if path:
                values.append(path.removesuffix(".git"))
    else:
        repository = payload.get("repository") if isinstance(payload.get("repository"), dict) else {}
        if repository.get("full_name"):
            values.append(str(repository["full_name"]))
    return list(dict.fromkeys(value for value in values if value))


def _code_repair_webhook_change_reference(provider_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """提取 Webhook payload 中的 PR/MR 编号、URL 和 head SHA。"""
    if provider_name == "github":
        pull_request = payload.get("pull_request") if isinstance(payload.get("pull_request"), dict) else {}
        check_suite = payload.get("check_suite") if isinstance(payload.get("check_suite"), dict) else {}
        check_run = payload.get("check_run") if isinstance(payload.get("check_run"), dict) else {}
        repository = payload.get("repository") if isinstance(payload.get("repository"), dict) else {}
        branch_name = (
            pull_request.get("head", {}).get("ref") if isinstance(pull_request.get("head"), dict) else None
        ) or check_suite.get("head_branch") or check_run.get("head_branch")
        head_sha = (
            pull_request.get("head", {}).get("sha") if isinstance(pull_request.get("head"), dict) else None
        ) or check_suite.get("head_sha") or check_run.get("head_sha")
        return {
            "pr_number": pull_request.get("number") or payload.get("number"),
            "pr_url": pull_request.get("html_url") or payload.get("html_url"),
            "branch_name": branch_name,
            "head_sha": head_sha,
            "repository_full_name": repository.get("full_name"),
        }
    if provider_name == "gitlab":
        object_attributes = payload.get("object_attributes") if isinstance(payload.get("object_attributes"), dict) else {}
        merge_request = payload.get("merge_request") if isinstance(payload.get("merge_request"), dict) else {}
        project = payload.get("project") if isinstance(payload.get("project"), dict) else {}
        branch_name = (
            object_attributes.get("source_branch")
            or object_attributes.get("target_branch")
            or merge_request.get("source_branch")
            or merge_request.get("target_branch")
            or payload.get("ref")
        )
        head_sha = (
            object_attributes.get("last_commit", {}).get("id")
            if isinstance(object_attributes.get("last_commit"), dict)
            else None
        ) or object_attributes.get("sha") or merge_request.get("sha") or payload.get("sha")
        return {
            "pr_number": object_attributes.get("iid") or merge_request.get("iid"),
            "pr_url": object_attributes.get("url") or merge_request.get("web_url") or payload.get("object_url"),
            "branch_name": branch_name,
            "head_sha": head_sha,
            "repository_full_name": project.get("path_with_namespace") or project.get("name_with_namespace") or project.get("id"),
        }
    return {
        "pr_number": None,
        "pr_url": payload.get("url") if isinstance(payload.get("url"), str) else None,
        "branch_name": payload.get("ref") if isinstance(payload.get("ref"), str) else None,
        "head_sha": payload.get("sha") if isinstance(payload.get("sha"), str) else None,
        "repository_full_name": None,
    }


def _code_repair_webhook_status_hint(
    provider_name: str,
    event_name: str,
    payload: dict[str, Any],
    change_reference: dict[str, Any],
) -> str:
    """把 Webhook 事件映射为平台可识别的代码修复状态提示。"""
    action = str(payload.get("action") or payload.get("object_attributes", {}).get("action") or "").lower()
    if provider_name == "github":
        if event_name == "pull_request":
            if action == "closed":
                pull_request = payload.get("pull_request") if isinstance(payload.get("pull_request"), dict) else {}
                return "merged" if pull_request.get("merged") else "closed"
            if action in {"opened", "reopened", "synchronize", "ready_for_review"}:
                return "opened" if action in {"opened", "reopened", "ready_for_review"} else "synchronize"
            if action == "converted_to_draft":
                return "draft"
            return action or "opened"
        if event_name == "pull_request_review":
            review = payload.get("review") if isinstance(payload.get("review"), dict) else {}
            review_state = str(review.get("state") or "").strip().lower()
            if review_state in {"approved", "changes_requested", "commented", "dismissed"}:
                return review_state
            return action or "submitted"
        if event_name in {"check_suite", "check_run"}:
            state = (
                payload.get("check_suite", {}).get("conclusion")
                if isinstance(payload.get("check_suite"), dict)
                else None
            ) or (
                payload.get("check_run", {}).get("conclusion")
                if isinstance(payload.get("check_run"), dict)
                else None
            ) or (
                payload.get("check_run", {}).get("status")
                if isinstance(payload.get("check_run"), dict)
                else None
            )
            return str(state or "checks").lower()
    if provider_name == "gitlab":
        if event_name == "merge_request":
            if action in {"open", "reopen"}:
                return "opened"
            if action in {"approval", "approved"}:
                return "approved"
            if action in {"unapproval", "unapproved"}:
                return "unapproved"
            if action == "merge":
                return "merged"
            if action == "close":
                merge_request = payload.get("merge_request") if isinstance(payload.get("merge_request"), dict) else {}
                return "merged" if merge_request.get("state") == "merged" else "closed"
            merge_request = payload.get("merge_request") if isinstance(payload.get("merge_request"), dict) else {}
            state = merge_request.get("state") or change_reference.get("state")
            if state:
                return str(state).lower()
        if event_name == "pipeline":
            status = payload.get("object_attributes", {}).get("status") if isinstance(payload.get("object_attributes"), dict) else None
            return str(status or "pipeline").lower()
    return action or event_name or "unknown"


def _write_code_repair_webhook_record(
    settings: Settings,
    repository: CodeRepository,
    change: CodeRepairChange,
    summary: dict[str, Any],
    *,
    payload: dict[str, Any],
) -> Path:
    """把代码修复 Webhook 事件写入变更 metadata 的最近事件列表。"""
    artifact_dir = code_repair_artifact_dir(settings, change.change_id) / "webhooks"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    path = artifact_dir / f"{summary['provider']}-{summary['event']}-{digest}.json"
    record = {
        "provider": summary["provider"],
        "event": summary["event"],
        "repo_id": repository.repo_id,
        "change_id": change.change_id,
        "summary": summary,
        "payload": payload,
        "recorded_at": utcnow().isoformat(),
    }
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    sync_artifact_path(settings, path)
    if f"webhook:{path.name}" not in change.evidence_refs_json:
        change.evidence_refs_json = [*change.evidence_refs_json, f"webhook:{path.name}"]
    return path


def _trim_code_repair_webhook_events(events: list[dict[str, Any]], limit: int = 20) -> list[dict[str, Any]]:
    """限制每个代码修复变更保留的 Webhook 事件数量，避免 metadata 膨胀。"""
    if len(events) <= limit:
        return events
    return events[-limit:]


def _apply_code_repair_webhook_status_hint(change: CodeRepairChange, summary: dict[str, Any]) -> None:
    """根据 Webhook 状态提示更新代码修复变更的 PR、合并或失败状态。"""
    status_hint = str(summary.get("status_hint") or "").lower()
    if status_hint == "merged":
        change.status = "merged"
        return
    if status_hint == "closed" and change.status != "merged":
        change.status = "merge_failed"
        return
    if status_hint in {"opened", "reopened"} and change.status in {"requested", "previewed", "worktree_applied", "failed", "pr_ready"}:
        change.status = "pr_opened"
        return
    if status_hint == "draft" and change.status == "requested":
        change.status = "pr_ready"

