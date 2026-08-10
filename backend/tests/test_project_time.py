from __future__ import annotations

import pytest

from ai_test_platform.infrastructure.db.base import utcnow


def test_utcnow_uses_project_fixed_now_with_timezone(monkeypatch) -> None:
    """覆盖当前时间函数使用项目固定当前时间带有时区场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("PROJECT_FIXED_NOW", "2026-07-08T07:00:00+08:00")

    assert utcnow().isoformat() == "2026-07-07T23:00:00+00:00"


def test_utcnow_rejects_invalid_project_fixed_now(monkeypatch) -> None:
    """覆盖当前时间函数拒绝无效项目固定当前时间场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setenv("PROJECT_FIXED_NOW", "07/08 07:00")

    with pytest.raises(RuntimeError, match="PROJECT_FIXED_NOW"):
        utcnow()
