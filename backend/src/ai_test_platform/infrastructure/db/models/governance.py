from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, relationship, mapped_column

from ai_test_platform.infrastructure.db.base import Base, TimestampMixin


class RiskEvaluation(Base, TimestampMixin):
    __tablename__ = "risk_evaluations"
    __table_args__ = (
        UniqueConstraint("evaluation_id"),
        Index("ix_risk_evaluations_resource_type_resource_id", "resource_type", "resource_id"),
        Index("ix_risk_evaluations_decision_created_at", "decision", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    evaluation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    risk_flags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    reasons_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    required_approval_roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    approval_requests: Mapped[list["ApprovalRequest"]] = relationship(back_populates="risk_evaluation")


class ApprovalRequest(Base, TimestampMixin):
    __tablename__ = "approval_requests"
    __table_args__ = (
        UniqueConstraint("approval_id"),
        Index("ix_approval_requests_trace_id", "trace_id"),
        Index("ix_approval_requests_resource_type_resource_id", "resource_type", "resource_id"),
        Index("ix_approval_requests_status_created_at", "status", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    approval_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    risk_evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("risk_evaluations.evaluation_id", ondelete="RESTRICT"),
        nullable=False,
    )
    required_role: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    risk_evaluation: Mapped["RiskEvaluation"] = relationship(back_populates="approval_requests")
    decision: Mapped["ApprovalDecision | None"] = relationship(
        back_populates="approval_request",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ApprovalDecision(Base, TimestampMixin):
    __tablename__ = "approval_decisions"
    __table_args__ = (
        UniqueConstraint("approval_id"),
        UniqueConstraint("decision_id"),
        Index("ix_approval_decisions_decided_at", "decided_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    approval_id: Mapped[str] = mapped_column(ForeignKey("approval_requests.approval_id", ondelete="CASCADE"), nullable=False)
    decision_id: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    decided_by: Mapped[str] = mapped_column(String(128), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    conditions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    approval_request: Mapped["ApprovalRequest"] = relationship(back_populates="decision")


class Executor(Base, TimestampMixin):
    __tablename__ = "executors"
    __table_args__ = (
        UniqueConstraint("executor_name"),
        Index("ix_executors_status", "status"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    executor_name: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    config_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    supported_types: Mapped[list["ExecutorSupportedType"]] = relationship(
        back_populates="executor",
        cascade="all, delete-orphan",
    )


class ExecutorSupportedType(Base, TimestampMixin):
    __tablename__ = "executor_supported_types"
    __table_args__ = (
        UniqueConstraint("executor_id", "case_type"),
        Index("ix_executor_supported_types_executor_id_case_type", "executor_id", "case_type"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    executor_id: Mapped[int] = mapped_column(ForeignKey("executors.id", ondelete="CASCADE"), nullable=False)
    case_type: Mapped[str] = mapped_column(String(64), nullable=False)

    executor: Mapped["Executor"] = relationship(back_populates="supported_types")


class ExecutorRouteDecision(Base, TimestampMixin):
    __tablename__ = "executor_route_decisions"
    __table_args__ = (
        UniqueConstraint("route_id"),
        Index("ix_executor_route_decisions_case_id_case_type", "case_id", "case_type"),
        Index("ix_executor_route_decisions_selected_executor_decision", "selected_executor", "decision"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    route_id: Mapped[str] = mapped_column(String(64), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    case_type: Mapped[str] = mapped_column(String(64), nullable=False)
    selected_executor: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    reasons_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    registry_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
