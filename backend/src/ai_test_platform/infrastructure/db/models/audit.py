from __future__ import annotations

from typing import Any

from sqlalchemy import Boolean, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ai_test_platform.infrastructure.db.base import Base, TimestampMixin


class AuditEvent(Base, TimestampMixin):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("event_id"),
        Index("ix_audit_events_trace_id_created_at", "trace_id", "created_at"),
        Index("ix_audit_events_actor_created_at", "actor", "created_at"),
        Index("ix_audit_events_resource_type_resource_id", "resource_type", "resource_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    redacted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

