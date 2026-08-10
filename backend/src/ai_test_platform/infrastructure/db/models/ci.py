from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ai_test_platform.infrastructure.db.base import Base, TimestampMixin


class CiCdIntegration(Base, TimestampMixin):
    __tablename__ = "ci_cd_integrations"
    __table_args__ = (
        UniqueConstraint("integration_id"),
        Index("ix_ci_cd_integrations_provider_trigger", "provider", "trigger"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    integration_id: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False)
    suite_id: Mapped[str] = mapped_column(String(128), nullable=False)
    repository_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("code_repositories.repo_id", ondelete="SET NULL"),
        nullable=True,
    )
    status_context: Mapped[str] = mapped_column(String(128), nullable=False, default="ai-test-platform/gate")
    gates_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    reporting_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CiGateEvaluation(Base, TimestampMixin):
    __tablename__ = "ci_gate_evaluations"
    __table_args__ = (
        UniqueConstraint("evaluation_id"),
        Index("ix_ci_gate_evaluations_integration_batch_created_at", "integration_id", "batch_id", "created_at"),
        Index("ix_ci_gate_evaluations_batch_status_created_at", "batch_id", "status", "created_at"),
        Index("ix_ci_gate_evaluations_trace_id", "trace_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    evaluation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    integration_id: Mapped[str] = mapped_column(String(64), nullable=False)
    batch_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    evaluated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    checks_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    gates_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    reporting_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    writeback_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
