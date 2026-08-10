"""Executor routing selection helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.infrastructure.db.models.governance import Executor


DEFAULT_ROUTE_ORDER: dict[str, tuple[str, ...]] = {
    "mobile_native": ("appium",),
    "unit": ("unit_runner",),
    "integration": ("unit_runner", "api_direct"),
    "api": ("api_direct", "hercules"),
    "mobile_web": ("playwright_agent", "hercules"),
    "ui": ("playwright_agent", "hercules"),
    "security": ("hercules",),
    "sql": ("hercules",),
    "performance": ("hercules",),
}

UI_AUTOMATION_LINEAGE_REQUIRED_TYPES = {"ui", "mobile_web", "mobile_native"}


def _available_executors(session: Session) -> dict[str, Executor]:
    """读取当前可用执行器列表，包含内置适配器和配置注册项。"""
    executors = session.scalars(select(Executor)).all()
    return {
        executor.executor_name: executor
        for executor in executors
        if executor.status in {"enabled", "pilot"}
    }


def _supports_case_type(executor: Executor, case_type: str) -> bool:
    """判断用例类型条件是否成立，供分支选择、门禁或输入校验使用。"""
    supported_types = {supported.case_type for supported in executor.supported_types}
    return case_type in supported_types


def _requires_functional_case_lineage(case_type: str) -> bool:
    """判断功能用例血缘条件是否成立，供分支选择、门禁或输入校验使用。"""
    return case_type in UI_AUTOMATION_LINEAGE_REQUIRED_TYPES


def select_executor(session: Session, case_type: str, executor_hint: str | None) -> tuple[str, str, list[str], bool]:
    """根据优先级、状态和能力约束选择执行器，供后续调度流程使用。"""
    available = _available_executors(session)
    reasons: list[str] = []
    candidate_order: list[str] = []

    if executor_hint and executor_hint != "auto_route":
        candidate_order.append(executor_hint)
    candidate_order.extend(DEFAULT_ROUTE_ORDER.get(case_type, ("manual",)))

    for candidate in candidate_order:
        if candidate == "manual":
            return "manual", "manual_only", ["manual execution selected"], False
        executor = available.get(candidate)
        if executor and _supports_case_type(executor, case_type):
            reasons.append(f"{candidate} supports {case_type}")
            return candidate, "routed", reasons, False
        if executor:
            reasons.append(f"{candidate} is available but does not support {case_type}")
        else:
            reasons.append(f"{candidate} is not enabled")

    return "none", "blocked", reasons or [f"no executor available for {case_type}"], True


