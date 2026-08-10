"""SQLAlchemy base classes and timestamp helpers.

The models use a shared naming convention for stable migration diffs and a
project-scoped clock override for repeatable demos/tests.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import MetaData, String
from sqlalchemy.orm import DeclarativeBase, Mapped, declarative_mixin, mapped_column


NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

PROJECT_FIXED_NOW_ENV = "PROJECT_FIXED_NOW"


class Base(DeclarativeBase):
    """Declarative base with deterministic constraint/index names."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _parse_project_fixed_now(value: str) -> datetime:
    """解析项目固定当前时间输入并转换为平台内部可验证的结构化数据。"""
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        fixed_now = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise RuntimeError(
            f"{PROJECT_FIXED_NOW_ENV} must be an ISO-8601 datetime, for example 2026-07-08T07:00:00+08:00"
        ) from exc
    if fixed_now.tzinfo is None:
        fixed_now = fixed_now.replace(tzinfo=timezone.utc)
    return fixed_now.astimezone(timezone.utc)


def utcnow() -> datetime:
    """封装平台模块中的utcnow辅助计算，统一空值、类型和返回结构。"""
    fixed_now = os.environ.get(PROJECT_FIXED_NOW_ENV)
    if fixed_now:
        return _parse_project_fixed_now(fixed_now)
    return datetime.now(timezone.utc)


@declarative_mixin
class TenantScopedMixin:
    """Common tenant column used by automatic query scoping."""

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, default="default", index=True)


@declarative_mixin
class TimestampMixin(TenantScopedMixin):
    """Common audit columns for soft-delete and optimistic version tracking."""

    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(default=None, nullable=True)
    row_version: Mapped[int] = mapped_column(default=1, nullable=False)
