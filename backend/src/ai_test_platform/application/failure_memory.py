"""Failure memory index and related-run lookup helpers."""

from __future__ import annotations

from hashlib import sha256
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.schemas import FailureMemoryIndexRead, FailureMemoryOccurrenceRead, FailureMemoryPatternRead
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun


def related_failure_memory_context(
    session: Session,
    *,
    case_id: str,
    executor: str,
    limit: int = 5,
) -> dict[str, Any] | None:
    """为新执行查找同用例/同执行器的历史失败记忆，并返回小摘要。"""
    grouped: dict[tuple[str, str | None, str | None], dict[str, Any]] = {}
    runs = session.scalars(
        select(ExecutionRun)
        .where(ExecutionRun.case_id == case_id, ExecutionRun.executor == executor)
        .order_by(ExecutionRun.updated_at.desc(), ExecutionRun.id.desc())
        .limit(50)
    )
    for run in runs:
        metrics = run.metrics_json if isinstance(run.metrics_json, dict) else {}
        memory = metrics.get("failure_memory")
        if not isinstance(memory, dict):
            continue
        classification = memory.get("classification") if isinstance(memory.get("classification"), dict) else {}
        verify_profile = memory.get("verify_profile") if isinstance(memory.get("verify_profile"), dict) else {}
        junit = memory.get("junit") if isinstance(memory.get("junit"), dict) else {}
        primary_category = str(classification.get("primary_category") or "unknown")
        profile_name = _optional_string(verify_profile.get("name"))
        memory_executor = _optional_string(memory.get("executor") or run.executor)
        key = (primary_category, profile_name, memory_executor)
        bucket = grouped.setdefault(
            key,
            {
                "primary_category": primary_category,
                "verify_profile_name": profile_name,
                "executor": memory_executor,
                "occurrence_count": 0,
                "latest_updated_at": None,
                "affected_run_ids": [],
                "sample_failure_messages": [],
                "sample_evidence_gaps": [],
                "next_actions": [],
            },
        )
        bucket["occurrence_count"] += 1
        bucket["affected_run_ids"].append(str(memory.get("run_id") or run.run_id))
        bucket["sample_failure_messages"].extend(_memory_string_list(junit.get("failure_messages")))
        bucket["sample_evidence_gaps"].extend(_memory_string_list(memory.get("evidence_gaps")))
        next_action = _optional_string(memory.get("next_action"))
        if next_action:
            bucket["next_actions"].append(next_action)
        updated_at = _optional_string(memory.get("updated_at") or run.updated_at)
        if updated_at and (bucket["latest_updated_at"] is None or updated_at > bucket["latest_updated_at"]):
            bucket["latest_updated_at"] = updated_at

    patterns = [
        {
            "pattern_id": _failure_memory_pattern_id(
                bucket["primary_category"],
                bucket["verify_profile_name"],
                bucket["executor"],
            ),
            "primary_category": bucket["primary_category"],
            "verify_profile_name": bucket["verify_profile_name"],
            "executor": bucket["executor"],
            "occurrence_count": bucket["occurrence_count"],
            "latest_updated_at": bucket["latest_updated_at"],
            "affected_run_ids": _unique_limited(bucket["affected_run_ids"], 8),
            "sample_failure_messages": _unique_limited(bucket["sample_failure_messages"], 3),
            "sample_evidence_gaps": _unique_limited(bucket["sample_evidence_gaps"], 3),
            "next_actions": _unique_limited(bucket["next_actions"], 3),
        }
        for bucket in grouped.values()
    ]
    patterns.sort(key=lambda item: (item["occurrence_count"], item.get("latest_updated_at") or ""), reverse=True)
    if not patterns:
        return None
    return {
        "case_id": case_id,
        "executor": executor,
        "source": "failure_memory",
        "occurrence_count": sum(int(pattern["occurrence_count"]) for pattern in patterns),
        "pattern_count": len(patterns),
        "patterns": patterns[:limit],
        "generated_at": utcnow().isoformat(),
    }


def get_failure_memory_index(session: Session, *, limit: int = 20) -> FailureMemoryIndexRead:
    """按标识读取失败记忆索引记录；缺失时保持调用方约定的错误或空值语义。"""
    tenant_id = str(session.info.get("tenant_id") or session.info.get("default_tenant_id") or "default")
    grouped: dict[tuple[str, str | None, str | None], dict[str, Any]] = {}
    runs = session.scalars(select(ExecutionRun).order_by(ExecutionRun.updated_at.desc(), ExecutionRun.id.desc()))
    for run in runs:
        metrics = run.metrics_json if isinstance(run.metrics_json, dict) else {}
        memory = metrics.get("failure_memory")
        if not isinstance(memory, dict):
            continue
        classification = memory.get("classification") if isinstance(memory.get("classification"), dict) else {}
        verify_profile = memory.get("verify_profile") if isinstance(memory.get("verify_profile"), dict) else {}
        junit = memory.get("junit") if isinstance(memory.get("junit"), dict) else {}
        primary_category = str(classification.get("primary_category") or "unknown")
        profile_name = _optional_string(verify_profile.get("name"))
        executor = _optional_string(memory.get("executor") or run.executor)
        key = (primary_category, profile_name, executor)
        occurrence = FailureMemoryOccurrenceRead(
            run_id=str(memory.get("run_id") or run.run_id),
            case_id=str(memory.get("case_id") or run.case_id),
            status=_optional_string(memory.get("status") or run.status),
            review_status=_optional_string(memory.get("review_status")),
            executor=executor,
            verify_profile=dict(verify_profile),
            junit=dict(junit),
            evidence_refs=_memory_string_list(memory.get("evidence_refs")),
            evidence_gaps=_memory_string_list(memory.get("evidence_gaps")),
            next_action=_optional_string(memory.get("next_action")),
            updated_at=_optional_string(memory.get("updated_at")),
        )
        bucket = grouped.setdefault(
            key,
            {
                "primary_category": primary_category,
                "verify_profile_name": profile_name,
                "executor": executor,
                "occurrences": [],
                "failure_messages": [],
                "evidence_gaps": [],
                "next_actions": [],
                "latest_updated_at": None,
            },
        )
        bucket["occurrences"].append(occurrence)
        bucket["failure_messages"].extend(_memory_string_list(junit.get("failure_messages")))
        bucket["evidence_gaps"].extend(occurrence.evidence_gaps)
        if occurrence.next_action:
            bucket["next_actions"].append(occurrence.next_action)
        if occurrence.updated_at and (bucket["latest_updated_at"] is None or occurrence.updated_at > bucket["latest_updated_at"]):
            bucket["latest_updated_at"] = occurrence.updated_at

    patterns = [
        FailureMemoryPatternRead(
            pattern_id=_failure_memory_pattern_id(
                bucket["primary_category"],
                bucket["verify_profile_name"],
                bucket["executor"],
            ),
            primary_category=bucket["primary_category"],
            verify_profile_name=bucket["verify_profile_name"],
            executor=bucket["executor"],
            occurrence_count=len(bucket["occurrences"]),
            latest_updated_at=bucket["latest_updated_at"],
            affected_run_ids=_unique_limited([item.run_id for item in bucket["occurrences"]], 12),
            affected_case_ids=_unique_limited([item.case_id for item in bucket["occurrences"]], 12),
            sample_failure_messages=_unique_limited(bucket["failure_messages"], 5),
            sample_evidence_gaps=_unique_limited(bucket["evidence_gaps"], 5),
            next_actions=_unique_limited(bucket["next_actions"], 5),
            occurrences=bucket["occurrences"][:5],
        )
        for bucket in grouped.values()
    ]
    patterns.sort(key=lambda item: (item.occurrence_count, item.latest_updated_at or ""), reverse=True)
    return FailureMemoryIndexRead(
        generated_at=utcnow(),
        tenant_id=tenant_id,
        total_runs_with_memory=sum(pattern.occurrence_count for pattern in patterns),
        pattern_count=len(patterns),
        patterns=patterns[:limit],
    )


def _failure_memory_pattern_id(primary_category: str, verify_profile_name: str | None, executor: str | None) -> str:
    """根据失败类别、根因和指纹生成稳定的失败记忆模式 ID。"""
    raw = "|".join([primary_category, verify_profile_name or "-", executor or "-"])
    return f"FM-{sha256(raw.encode('utf-8')).hexdigest()[:12].upper()}"


def _optional_string(value: Any) -> str | None:
    """把输入转换为可选字符串，空白值返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _memory_string_list(value: Any) -> list[str]:
    """把 None、字符串或列表统一转换为字符串列表，并过滤空值。"""
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if item is not None and str(item)]


def _unique_limited(values: list[str], limit: int) -> list[str]:
    """按顺序去重并限制列表长度，保留最早出现的值。"""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
        if len(result) >= limit:
            break
    return result
