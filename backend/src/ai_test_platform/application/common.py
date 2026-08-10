"""Shared application service helpers."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from ai_test_platform.infrastructure.db.session import set_session_tenant


def make_id(prefix: str) -> str:
    """按指定前缀生成平台业务 ID，供新记录在落库前获得稳定主键。"""

    return f"{prefix}-{uuid4().hex[:12].upper()}"


def normalize_trace_id(trace_id: str | None) -> str:
    """把传入 trace ID 规范化为可存储字符串；缺失时生成新的链路 ID。"""

    return trace_id or make_id("TRACE")


def bind_session_tenant(session: Session, tenant_id: str | None) -> None:
    """把当前租户绑定到数据库会话，确保后续查询和写入都带租户上下文。"""

    set_session_tenant(session, tenant_id)


def _apply_pagination(query: Any, *, offset: int = 0, limit: int = 100) -> Any:
    """把 pagination 应用到目标查询，并返回更新后的查询对象。"""

    if offset:
        query = query.offset(max(offset, 0))
    return query.limit(limit)
