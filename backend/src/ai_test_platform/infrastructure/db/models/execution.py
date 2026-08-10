from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, relationship, mapped_column

from ai_test_platform.infrastructure.db.base import Base, TimestampMixin


class ExecutionRun(Base, TimestampMixin):
    __tablename__ = "execution_runs"
    __table_args__ = (
        UniqueConstraint("run_id"),
        Index("ix_execution_runs_case_id_status_created_at", "case_id", "status", "created_at"),
        Index("ix_execution_runs_executable_spec_status_created_at", "executable_spec_id", "status", "created_at"),
        Index("ix_execution_runs_functional_case_status_created_at", "functional_case_id", "status", "created_at"),
        Index("ix_execution_runs_trace_id", "trace_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    suite_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    executable_spec_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    functional_case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    functional_case_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    case_version: Mapped[int] = mapped_column(Integer, nullable=False)
    feature_file_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    executor: Mapped[str] = mapped_column(String(32), nullable=False)
    env_id: Mapped[str] = mapped_column(String(64), nullable=False)
    data_bundle_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    harness_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    artifacts_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    artifacts: Mapped[list["ExecutionRunArtifact"]] = relationship(
        back_populates="execution_run",
        cascade="all, delete-orphan",
    )
    evidence_assets: Mapped[list["EvidenceAsset"]] = relationship(
        back_populates="execution_run",
        cascade="all, delete-orphan",
    )


class ExecutionBatch(Base, TimestampMixin):
    __tablename__ = "execution_batches"
    __table_args__ = (
        UniqueConstraint("batch_id"),
        Index("ix_execution_batches_status_created_at", "status", "created_at"),
        Index("ix_execution_batches_trace_id", "trace_id"),
        Index("ix_execution_batches_worker_command_id", "worker_command_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    suite_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    worker_command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requested_spec_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    run_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    skipped_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ExecutionRunArtifact(Base, TimestampMixin):
    __tablename__ = "execution_run_artifacts"
    __table_args__ = (
        Index("ix_execution_run_artifacts_run_id_artifact_type", "run_id", "artifact_type"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(32), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    execution_run: Mapped["ExecutionRun"] = relationship(back_populates="artifacts")


class EvidenceAsset(Base, TimestampMixin):
    __tablename__ = "evidence_assets"
    __table_args__ = (
        Index("ix_evidence_assets_run_id_case_id_evidence_type", "run_id", "case_id", "evidence_type"),
        Index("ix_evidence_assets_hash", "hash"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    step_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    retention_policy: Mapped[str] = mapped_column(String(32), nullable=False, default="90d")

    execution_run: Mapped["ExecutionRun"] = relationship(back_populates="evidence_assets")


class AssertionReview(Base, TimestampMixin):
    __tablename__ = "assertion_reviews"
    __table_args__ = (
        UniqueConstraint("review_id"),
        Index("ix_assertion_reviews_run_id_status_created_at", "run_id", "status", "created_at"),
        Index("ix_assertion_reviews_case_id_created_at", "case_id", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(64), nullable=False)
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    assertions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    evidence_gaps_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class FailureClassification(Base, TimestampMixin):
    __tablename__ = "failure_classifications"
    __table_args__ = (
        UniqueConstraint("classification_id"),
        Index("ix_failure_classifications_run_id_category_created_at", "run_id", "primary_category", "created_at"),
        Index("ix_failure_classifications_case_id_created_at", "case_id", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    classification_id: Mapped[str] = mapped_column(String(64), nullable=False)
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_category: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_refs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class RepairSuggestion(Base, TimestampMixin):
    __tablename__ = "repair_suggestions"
    __table_args__ = (
        UniqueConstraint("suggestion_id"),
        Index("ix_repair_suggestions_run_id_case_id_status", "run_id", "case_id", "status"),
        Index("ix_repair_suggestions_classification_id_created_at", "classification_id", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    suggestion_id: Mapped[str] = mapped_column(String(64), nullable=False)
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    classification_id: Mapped[str | None] = mapped_column(
        ForeignKey("failure_classifications.classification_id", ondelete="SET NULL"),
        nullable=True,
    )
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_changes_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    risk: Mapped[str] = mapped_column(String(16), nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dry_run_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="proposed")
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DryRun(Base, TimestampMixin):
    __tablename__ = "dry_runs"
    __table_args__ = (
        UniqueConstraint("dry_run_id"),
        Index("ix_dry_runs_run_id_case_id_status", "run_id", "case_id", "status"),
        Index("ix_dry_runs_suggestion_id_created_at", "suggestion_id", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    dry_run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    suggestion_id: Mapped[str] = mapped_column(
        ForeignKey("repair_suggestions.suggestion_id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    targets_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    requires_approval_before_execute: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_executed")
    checks_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    evidence_refs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    next_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class RepairApplication(Base, TimestampMixin):
    __tablename__ = "repair_applications"
    __table_args__ = (
        UniqueConstraint("application_id"),
        Index("ix_repair_applications_run_id_status_created_at", "run_id", "status", "created_at"),
        Index("ix_repair_applications_suggestion_id_created_at", "suggestion_id", "created_at"),
        Index("ix_repair_applications_worker_command_id", "worker_command_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(String(64), nullable=False)
    suggestion_id: Mapped[str] = mapped_column(
        ForeignKey("repair_suggestions.suggestion_id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    worker_command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approval_id: Mapped[str | None] = mapped_column(
        ForeignKey("approval_requests.approval_id", ondelete="SET NULL"),
        nullable=True,
    )
    dry_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("dry_runs.dry_run_id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    patch_preview_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    evidence_refs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class JobQueue(Base, TimestampMixin):
    __tablename__ = "job_queue"
    __table_args__ = (
        UniqueConstraint("job_id"),
        Index("ix_job_queue_status_run_at", "status", "run_at"),
        Index("ix_job_queue_job_type_priority", "job_type", "priority"),
        Index("ix_job_queue_lock_owner_locked_at", "lock_owner", "locked_at"),
        Index("ix_job_queue_worker_command_id", "worker_command_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    worker_command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lock_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class WorkerCommand(Base, TimestampMixin):
    __tablename__ = "worker_commands"
    __table_args__ = (
        UniqueConstraint("command_id"),
        Index("ix_worker_commands_status_created_at", "status", "created_at"),
        Index("ix_worker_commands_command_type_created_at", "command_type", "created_at"),
        Index("ix_worker_commands_requested_by_created_at", "requested_by", "created_at"),
        Index("ix_worker_commands_target_run_id_created_at", "target_run_id", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    command_id: Mapped[str] = mapped_column(String(64), nullable=False)
    command_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    worker_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    max_jobs: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
