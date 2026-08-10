"""Functional case generation builders."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.infrastructure.db.models.test_case import FunctionalTestCase


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def _positive_int(value: Any, *, default: int, maximum: int) -> int:
    """把输入转换为正整数，非法或缺失时返回默认值。"""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(1, min(parsed, maximum))


def _latest_functional_case_version(session: Session, functional_case_id: str) -> int | None:
    """查询功能用例当前最高版本号，用于生成下一版本。"""
    return session.scalar(
        select(FunctionalTestCase.version)
        .where(FunctionalTestCase.functional_case_id == functional_case_id)
        .order_by(FunctionalTestCase.version.desc())
        .limit(1)
    )


def _functional_case_id_for_generated_case(generated_case: dict[str, Any]) -> str:
    """根据生成用例 ID 和版本生成平台功能用例 ID。"""
    raw_case_id = str(generated_case.get("case_id") or "").strip()
    if raw_case_id.startswith("TC-"):
        return f"FC-{raw_case_id[3:]}"
    if raw_case_id:
        return f"FC-{_safe_business_id(raw_case_id)}"
    return _make_id("FC")


def _build_functional_case_from_generated(
    generated_case: dict[str, Any],
    *,
    source_id: str,
    functional_case_id: str,
    version: int,
    generation_id: str,
) -> FunctionalTestCase:
    """根据当前记录和输入参数生成功能用例生成结果，供后续校验、导出、回写或执行使用。"""
    case_id_suffix = _safe_business_id(functional_case_id)
    requirement_id = str(generated_case.get("requirement_id") or f"REQ-{case_id_suffix}")
    test_point_id = str(generated_case.get("test_point_id") or f"TP-{case_id_suffix}")
    title = str(generated_case.get("title") or functional_case_id)
    steps = _string_list(generated_case.get("steps")) or ["执行核心业务流程"]
    expected_results = _string_list(generated_case.get("expected_results")) or ["按用例预期数据校验通过"]
    payload = {
        **generated_case,
        "functional_case_id": functional_case_id,
        "functional_case_version": version,
        "source_id": source_id,
        "generation_id": generation_id,
    }
    return FunctionalTestCase(
        functional_case_id=functional_case_id,
        version=version,
        source_id=source_id,
        requirement_id=requirement_id,
        test_point_id=test_point_id,
        title=title,
        scenario=str(generated_case.get("description") or generated_case.get("scenario") or "") or None,
        priority=_priority_value(generated_case.get("priority")),
        risk_level=_risk_level_value(generated_case.get("risk_level")),
        review_status="generated",
        preconditions_json=_string_list(generated_case.get("preconditions")),
        business_steps_json=steps,
        expected_results_json=expected_results,
        assertions_json=_functional_assertions(generated_case, expected_results),
        data_requirements_json=_string_list(generated_case.get("data_requirements")),
        environment_requirements_json=_string_list(generated_case.get("environment_requirements")),
        tags_json=list(dict.fromkeys([*_string_list(generated_case.get("tags")), "generated"])),
        payload_json=payload,
    )


def _functional_assertions(generated_case: dict[str, Any], expected_results: list[str]) -> list[dict[str, Any]]:
    """从功能用例预期结果生成可执行断言列表。"""
    assertions = []
    for assertion in generated_case.get("assertions") or []:
        if not isinstance(assertion, dict):
            continue
        assertions.append(
            {
                "assertion_id": assertion.get("assertion_id"),
                "assertion_type": str(assertion.get("assertion_type") or "business_outcome"),
                "expected": assertion.get("expected") if isinstance(assertion.get("expected"), dict) else {"text": str(assertion.get("expected") or "")},
                "required_evidence": _string_list(assertion.get("required_evidence")) or ["junit_xml"],
            }
        )
    if assertions:
        return assertions
    return [
        {
            "assertion_id": None,
            "assertion_type": "business_outcome",
            "expected": {"expected_results": expected_results},
            "required_evidence": ["junit_xml"],
        }
    ]


def _string_list(value: Any) -> list[str]:
    """把 None、字符串或列表统一转换为字符串列表，并过滤空值。"""
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _priority_value(value: Any) -> str:
    """规范化优先级枚举，缺失时回退为 medium。"""
    text = str(value or "P2").upper()
    return text if text in {"P0", "P1", "P2", "P3"} else "P2"


def _risk_level_value(value: Any) -> str:
    """规范化风险等级枚举，缺失时按优先级推断。"""
    text = str(value or "medium").lower()
    return text if text in {"low", "medium", "high", "critical"} else "medium"


def _safe_business_id(value: str) -> str:
    """把业务 ID 清洗为可用于数据库主键和文件路径的安全字符串。"""
    cleaned = "".join(char if char.isalnum() else "-" for char in value.upper()).strip("-")
    return cleaned or uuid4().hex[:8].upper()
