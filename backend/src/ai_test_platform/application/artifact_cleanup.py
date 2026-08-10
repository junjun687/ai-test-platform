"""Artifact retention cleanup service."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.observability import record_system_alert
from ai_test_platform.domain.enums import AuditOutcome, ExecutionStatus
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import EvidenceAsset, ExecutionRun, ExecutionRunArtifact
from ai_test_platform.infrastructure.storage.artifacts import ArtifactStorageError, delete_artifact_path
from ai_test_platform.settings import Settings


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def cleanup_artifacts(
    session: Session,
    settings: Settings,
    actor: ActorContext,
    *,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """清理产物对应的本地文件或数据库标记，保证保留期执行可追踪。"""
    now = utcnow()
    dry_run = bool(payload.get("dry_run") or False)
    limit = max(1, min(int(payload.get("limit") or 100), 500))
    raw_retention_days = payload.get("retention_days")
    retention_days = 90 if raw_retention_days is None else max(int(raw_retention_days), 0)
    cutoff = now - timedelta(days=retention_days)
    include_run_artifacts = payload.get("include_run_artifacts", True) is not False
    include_evidence_assets = payload.get("include_evidence_assets", True) is not False
    run_artifact_types = _string_set(payload.get("artifact_types"))
    evidence_types = _string_set(payload.get("evidence_types"))
    artifact_root = Path(settings.artifact_root).expanduser().resolve()
    terminal_statuses = {
        ExecutionStatus.PASSED.value,
        ExecutionStatus.FAILED.value,
        ExecutionStatus.ERROR.value,
        ExecutionStatus.SKIPPED.value,
        ExecutionStatus.BLOCKED.value,
        ExecutionStatus.CANCELLED.value,
    }

    deleted_run_artifacts: list[dict[str, Any]] = []
    deleted_evidence_assets: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    affected_runs: dict[str, dict[str, Any]] = {}
    processed_count = 0

    if include_run_artifacts:
        run_artifact_query = (
            select(ExecutionRunArtifact, ExecutionRun)
            .join(ExecutionRun, ExecutionRun.run_id == ExecutionRunArtifact.run_id)
            .where(
                ExecutionRunArtifact.deleted_at.is_(None),
                ExecutionRun.status.in_(terminal_statuses),
                ExecutionRunArtifact.created_at <= cutoff,
            )
            .order_by(ExecutionRunArtifact.created_at.asc(), ExecutionRunArtifact.id.asc())
            .limit(limit)
        )
        if run_artifact_types:
            run_artifact_query = run_artifact_query.where(ExecutionRunArtifact.artifact_type.in_(run_artifact_types))

        for artifact, run in session.execute(run_artifact_query):
            processed_count += 1
            item = _cleanup_artifact_record(
                session,
                settings,
                actor,
                now=now,
                dry_run=dry_run,
                artifact_root=artifact_root,
                run=run,
                artifact_type=artifact.artifact_type,
                path=artifact.path,
                resource_type="execution_run_artifact",
                resource_id=str(artifact.id),
                delete_row=lambda: _mark_run_artifact_deleted(session, artifact, now=now),
            )
            if item.get("status") == "deleted":
                deleted_run_artifacts.append(item)
                affected_runs[run.run_id] = _accumulate_retention_cleanup_summary(
                    affected_runs.get(run.run_id),
                    run_id=run.run_id,
                    now=now,
                    actor=actor.actor,
                    deleted_run_artifacts=1,
                    deleted_evidence_assets=0,
                )
            elif item.get("status") == "failed":
                failed.append(item)

    if include_evidence_assets:
        remaining_limit = max(limit - processed_count, 1)
        evidence_query = (
            select(EvidenceAsset, ExecutionRun)
            .join(ExecutionRun, ExecutionRun.run_id == EvidenceAsset.run_id)
            .where(
                EvidenceAsset.deleted_at.is_(None),
                ExecutionRun.status.in_(terminal_statuses),
                EvidenceAsset.created_at <= cutoff,
            )
            .order_by(EvidenceAsset.created_at.asc(), EvidenceAsset.id.asc())
            .limit(remaining_limit)
        )
        if evidence_types:
            evidence_query = evidence_query.where(EvidenceAsset.evidence_type.in_(evidence_types))

        for asset, run in session.execute(evidence_query):
            processed_count += 1
            item = _cleanup_artifact_record(
                session,
                settings,
                actor,
                now=now,
                dry_run=dry_run,
                artifact_root=artifact_root,
                run=run,
                artifact_type=asset.evidence_type,
                path=asset.path,
                resource_type="evidence_asset",
                resource_id=str(asset.id),
                delete_row=lambda: _mark_evidence_asset_deleted(session, asset, now=now),
            )
            if item.get("status") == "deleted":
                deleted_evidence_assets.append(item)
                affected_runs[run.run_id] = _accumulate_retention_cleanup_summary(
                    affected_runs.get(run.run_id),
                    run_id=run.run_id,
                    now=now,
                    actor=actor.actor,
                    deleted_run_artifacts=0,
                    deleted_evidence_assets=1,
                )
            elif item.get("status") == "failed":
                failed.append(item)

    if not dry_run:
        for run_id, summary in affected_runs.items():
            run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
            if run is None:
                continue
            run.metrics_json = {
                **(run.metrics_json or {}),
                "artifact_retention": summary,
            }

    trace_id = str(payload.get("trace_id") or _make_id("TRACE"))
    record_audit_event(
        session,
        trace_id=trace_id,
        actor=actor.actor,
        action="artifact_retention_cleanup" if not dry_run else "artifact_retention_cleanup_dry_run",
        resource_type="artifact_retention",
        resource_id=trace_id,
        outcome=AuditOutcome.FAILED if failed else AuditOutcome.SUCCESS,
        details={
            "dry_run": dry_run,
            "retention_days": retention_days,
            "cutoff": cutoff.isoformat(),
            "include_run_artifacts": include_run_artifacts,
            "include_evidence_assets": include_evidence_assets,
            "requested_artifact_types": sorted(run_artifact_types) if run_artifact_types else [],
            "requested_evidence_types": sorted(evidence_types) if evidence_types else [],
            "deleted_run_artifacts": len(deleted_run_artifacts),
            "deleted_evidence_assets": len(deleted_evidence_assets),
            "failed_count": len(failed),
            "sample_deleted_run_artifacts": deleted_run_artifacts[:5],
            "sample_deleted_evidence_assets": deleted_evidence_assets[:5],
            "failed": failed[:5],
        },
    )
    if failed and not dry_run:
        record_system_alert(
            session,
            trace_id=trace_id,
            severity="error",
            category="artifact_cleanup_failed",
            resource_type="artifact_retention",
            resource_id=trace_id,
            message=f"{len(failed)} artifact cleanup items failed",
            details={
                "failed_count": len(failed),
                "sample_failed": failed[:5],
                "deleted_run_artifacts": len(deleted_run_artifacts),
                "deleted_evidence_assets": len(deleted_evidence_assets),
            },
            source="artifact_cleanup",
            created_by=actor.actor,
        )
    return {
        "processed_jobs": processed_count,
        "processed_artifacts": processed_count,
        "deleted_run_artifacts": len(deleted_run_artifacts),
        "deleted_evidence_assets": len(deleted_evidence_assets),
        "failed_count": len(failed),
        "dry_run": dry_run,
        "retention_days": retention_days,
        "cutoff": cutoff.isoformat(),
        "deleted_run_artifacts_sample": deleted_run_artifacts[:10],
        "deleted_evidence_assets_sample": deleted_evidence_assets[:10],
        "failed": failed,
    }


def _string_set(value: Any) -> set[str]:
    """把任意输入转换为去重字符串集合。"""
    if not isinstance(value, list):
        return set()
    return {str(item).strip() for item in value if str(item).strip()}


def _cleanup_artifact_record(
    session: Session,
    settings: Settings,
    actor: ActorContext,
    *,
    now: Any,
    dry_run: bool,
    artifact_root: Path,
    run: ExecutionRun,
    artifact_type: str,
    path: str,
    resource_type: str,
    resource_id: str,
    delete_row: Callable[[], None],
) -> dict[str, Any]:
    """清理产物对应的本地文件或数据库标记，保证保留期执行可追踪。"""
    resolved_path = Path(path).expanduser()
    try:
        resolved_path = resolved_path.resolve()
    except OSError as exc:
        return {
            "resource_type": resource_type,
            "resource_id": resource_id,
            "run_id": run.run_id,
            "artifact_type": artifact_type,
            "path": path,
            "status": "failed",
            "error": str(exc),
    }

    if not _is_within_root(resolved_path, artifact_root):
        return {
            "resource_type": resource_type,
            "resource_id": resource_id,
            "run_id": run.run_id,
            "artifact_type": artifact_type,
            "path": str(resolved_path),
            "status": "skipped",
            "reason": "path outside artifact_root",
        }

    deleted_path = False
    if not dry_run:
        try:
            delete_artifact_path(settings, resolved_path)
            deleted_path = _remove_artifact_path(resolved_path)
            delete_row()
            session.flush()
        except (ArtifactStorageError, OSError) as exc:
            return {
                "resource_type": resource_type,
                "resource_id": resource_id,
                "run_id": run.run_id,
                "artifact_type": artifact_type,
                "path": str(resolved_path),
                "status": "failed",
                "error": str(exc),
            }

    return {
        "resource_type": resource_type,
        "resource_id": resource_id,
        "run_id": run.run_id,
        "artifact_type": artifact_type,
        "path": str(resolved_path),
        "status": "deleted" if not dry_run else "dry_run",
        "file_deleted": deleted_path,
    }


def _remove_artifact_path(path: Path) -> bool:
    """清理产物路径对应的本地文件或数据库标记，保证保留期执行可追踪。"""
    if not path.exists():
        return False
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return True


def _is_within_root(path: Path, root: Path) -> bool:
    """判断目标路径是否位于允许的根目录内，防止清理或下载越界。"""
    try:
        return path.is_relative_to(root)
    except ValueError:
        return False


def _mark_run_artifact_deleted(session: Session, artifact: ExecutionRunArtifact, *, now: Any) -> None:
    """把执行产物记录标记为已删除并写入清理时间。"""
    artifact.deleted_at = now
    artifact.metadata_json = {
        **(artifact.metadata_json or {}),
        "retention_cleanup": {
            "cleaned_at": now.isoformat(),
        },
    }


def _mark_evidence_asset_deleted(session: Session, asset: EvidenceAsset, *, now: Any) -> None:
    """把证据资产记录标记为已删除并写入清理时间。"""
    asset.deleted_at = now


def _accumulate_retention_cleanup_summary(
    current: dict[str, Any] | None,
    *,
    run_id: str,
    now: Any,
    actor: str,
    deleted_run_artifacts: int,
    deleted_evidence_assets: int,
) -> dict[str, Any]:
    """累加保留期清理的文件、记录和错误统计。"""
    summary = dict(current or {})
    summary["run_id"] = run_id
    summary["last_cleaned_at"] = now.isoformat()
    summary["last_cleaned_by"] = actor
    summary["deleted_run_artifacts"] = int(summary.get("deleted_run_artifacts") or 0) + deleted_run_artifacts
    summary["deleted_evidence_assets"] = int(summary.get("deleted_evidence_assets") or 0) + deleted_evidence_assets
    return summary
