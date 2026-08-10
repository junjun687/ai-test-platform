from __future__ import annotations

from typing import Any

from sqlalchemy import ForeignKey, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ai_test_platform.infrastructure.db.base import Base, TimestampMixin


class CodeRepository(Base, TimestampMixin):
    __tablename__ = "code_repositories"
    __table_args__ = (
        UniqueConstraint("repo_id"),
        Index("ix_code_repositories_provider_status", "provider", "status"),
        Index("ix_code_repositories_name", "name"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    repo_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    default_branch: Mapped[str] = mapped_column(String(128), nullable=False, default="main")
    local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    remote_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    auth_secret_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CodeRepairChange(Base, TimestampMixin):
    __tablename__ = "code_repair_changes"
    __table_args__ = (
        UniqueConstraint("change_id"),
        Index("ix_code_repair_changes_application_status", "application_id", "status"),
        Index("ix_code_repair_changes_run_id_created_at", "run_id", "created_at"),
        Index("ix_code_repair_changes_repo_status", "repo_id", "status"),
        Index("ix_code_repair_changes_worker_command_id", "worker_command_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    change_id: Mapped[str] = mapped_column(String(64), nullable=False)
    application_id: Mapped[str] = mapped_column(
        ForeignKey("repair_applications.application_id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("execution_runs.run_id", ondelete="CASCADE"), nullable=False)
    suggestion_id: Mapped[str] = mapped_column(
        ForeignKey("repair_suggestions.suggestion_id", ondelete="CASCADE"),
        nullable=False,
    )
    repo_id: Mapped[str] = mapped_column(
        ForeignKey("code_repositories.repo_id", ondelete="RESTRICT"),
        nullable=False,
    )
    branch_name: Mapped[str] = mapped_column(String(255), nullable=False)
    base_branch: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="requested")
    patch_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    changed_files_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    diff_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    validation_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    pr_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    merge_result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    worker_command_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approval_id: Mapped[str | None] = mapped_column(
        ForeignKey("approval_requests.approval_id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    evidence_refs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
