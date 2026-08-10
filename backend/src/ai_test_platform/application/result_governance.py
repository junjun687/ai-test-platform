from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    AssertionReviewAssertion,
    AssertionReviewCreate,
    AssertionReviewRead,
    FailureClassificationCreate,
    FailureClassificationRead,
)
from ai_test_platform.application import result_analysis
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import bind_session_tenant, make_id
from ai_test_platform.application.execution_run import load_execution_run_record as _load_execution_run_record
from ai_test_platform.application.serializers import serialize_assertion_review, serialize_failure_classification
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import AssertionReview, ExecutionRun, ExecutionRunArtifact, FailureClassification
from ai_test_platform.infrastructure.db.models.test_case import TestCaseAssertion, TestCaseVersion
from ai_test_platform.settings import Settings


ALLOWED_FAILURE_CATEGORIES = {
    "product_bug",
    "test_case_issue",
    "assertion_issue",
    "locator_issue",
    "test_data_issue",
    "environment_issue",
    "permission_issue",
    "model_tool_issue",
    "flaky_timing_issue",
    "executor_issue",
    "unknown",
}


def _validate_result_governance_payload(run: ExecutionRun, *, run_id: str, case_id: str) -> None:
    """在写库、执行或发布前检查结果治理约束，失败时用明确错误阻断后续流程。"""
    if run.run_id != run_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="path run_id does not match payload run_id")
    if run.case_id != case_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="payload case_id does not match execution run case_id")


def list_assertion_reviews(session: Session, run_id: str) -> list[AssertionReviewRead]:
    """按筛选条件和分页参数查询断言复核列表，返回给 API 层或前端列表页使用。"""
    _load_execution_run_record(session, run_id)
    query = (
        select(AssertionReview)
        .where(AssertionReview.run_id == run_id)
        .order_by(AssertionReview.created_at.desc(), AssertionReview.review_id.desc())
    )
    return [serialize_assertion_review(review) for review in session.scalars(query)]


def create_assertion_review(
    session: Session,
    run_id: str,
    payload: AssertionReviewCreate,
    actor: ActorContext,
) -> AssertionReviewRead:
    """校验输入和依赖关系后创建断言复核记录，并准备审计、后台命令或返回值。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    _validate_result_governance_payload(run, run_id=payload.run_id, case_id=payload.case_id)
    review_id = payload.review_id or make_id("AREV")
    existing = session.scalar(select(AssertionReview.id).where(AssertionReview.review_id == review_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"assertion review {review_id!r} already exists")

    payload_json = payload.model_dump(mode="json")
    review = AssertionReview(
        review_id=review_id,
        run_id=payload.run_id,
        case_id=payload.case_id,
        status=payload.status,
        assertions_json=[assertion.model_dump(mode="json") for assertion in payload.assertions],
        evidence_gaps_json=payload.evidence_gaps,
        payload_json={**payload_json, "review_id": review_id},
    )
    session.add(review)
    session.flush()

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="assertion_review_created",
        resource_type="assertion_review",
        resource_id=review_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run_id,
            "case_id": payload.case_id,
            "status": payload.status,
            "assertion_count": len(payload.assertions),
            "evidence_gap_count": len(payload.evidence_gaps),
        },
    )
    return serialize_assertion_review(review)


def list_failure_classifications(session: Session, run_id: str) -> list[FailureClassificationRead]:
    """按筛选条件和分页参数查询失败分类列表，返回给 API 层或前端列表页使用。"""
    _load_execution_run_record(session, run_id)
    query = (
        select(FailureClassification)
        .where(FailureClassification.run_id == run_id)
        .order_by(FailureClassification.created_at.desc(), FailureClassification.classification_id.desc())
    )
    return [serialize_failure_classification(classification) for classification in session.scalars(query)]


def create_failure_classification(
    session: Session,
    run_id: str,
    payload: FailureClassificationCreate,
    actor: ActorContext,
) -> FailureClassificationRead:
    """校验输入和依赖关系后创建失败分类记录，并准备审计、后台命令或返回值。"""
    run = _load_execution_run_record(session, run_id)
    bind_session_tenant(session, run.tenant_id)
    _validate_result_governance_payload(run, run_id=payload.run_id, case_id=payload.case_id)
    classification_id = payload.classification_id or make_id("FCLS")
    existing = session.scalar(select(FailureClassification.id).where(FailureClassification.classification_id == classification_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"failure classification {classification_id!r} already exists",
        )

    payload_json = payload.model_dump(mode="json")
    classification = FailureClassification(
        classification_id=classification_id,
        run_id=payload.run_id,
        case_id=payload.case_id,
        primary_category=payload.primary_category,
        confidence=payload.confidence,
        evidence_refs_json=payload.evidence_refs,
        rationale=payload.rationale,
        requires_human_review=payload.requires_human_review,
        payload_json={**payload_json, "classification_id": classification_id},
    )
    session.add(classification)
    session.flush()

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="failure_classification_created",
        resource_type="failure_classification",
        resource_id=classification_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "run_id": run_id,
            "case_id": payload.case_id,
            "primary_category": payload.primary_category,
            "confidence": payload.confidence,
            "evidence_ref_count": len(payload.evidence_refs),
            "requires_human_review": payload.requires_human_review,
        },
    )
    return serialize_failure_classification(classification)


@dataclass(frozen=True)
class JunitCaseResult:
    name: str
    classname: str | None
    status: str
    message: str | None = None
    system_out: str | None = None
    properties: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class JunitParseSummary:
    artifact_id: int | None
    path: str | None
    parsed: bool
    parse_error: str | None
    tests: int
    failures: int
    errors: int
    skipped: int
    cases: list[JunitCaseResult] = field(default_factory=list)

    @property
    def has_failures_or_errors(self) -> bool:
        """判断 JUnit 汇总中是否存在失败或错误，用于触发结果治理分支。"""
        return self.failures > 0 or self.errors > 0

    def to_dict(self) -> dict[str, Any]:
        """把 JUnit 解析汇总转换为可写入 metadata 和 API 响应的字典。"""
        return {
            "artifact_id": self.artifact_id,
            "path": self.path,
            "parsed": self.parsed,
            "parse_error": self.parse_error,
            "tests": self.tests,
            "failures": self.failures,
            "errors": self.errors,
            "skipped": self.skipped,
            "cases": [
                {
                    "name": case.name,
                    "classname": case.classname,
                    "status": case.status,
                    "message": case.message,
                    "system_out": case.system_out,
                    "properties": case.properties,
                }
                for case in self.cases
            ],
        }


@dataclass(frozen=True)
class GeneratedResultGovernance:
    assertion_review: AssertionReviewRead
    failure_classification: FailureClassificationRead | None
    junit: dict[str, Any]
    evidence_refs: list[str]
    evidence_gaps: list[str]

    def command_result(self) -> dict[str, Any]:
        """把治理生成过程封装成后台命令结果载荷，供 worker 持久化执行摘要。"""
        return {
            "processed_runs": 1,
            "assertion_review_id": self.assertion_review.review_id,
            "assertion_review_status": self.assertion_review.status,
            "failure_classification_id": (
                self.failure_classification.classification_id if self.failure_classification is not None else None
            ),
            "failure_classification_category": (
                self.failure_classification.primary_category if self.failure_classification is not None else None
            ),
            "failure_classification_analysis_source": (
                (self.failure_classification.analysis or {}).get("source") if self.failure_classification is not None else None
            ),
            "failure_classification_analysis_model": (
                (self.failure_classification.analysis or {}).get("model") if self.failure_classification is not None else None
            ),
            "evidence_gap_count": len(self.evidence_gaps),
            "junit_parsed": bool(self.junit.get("parsed")),
        }


def generate_result_governance_for_run(
    session: Session,
    run_id: str,
    actor: ActorContext,
    settings: Settings | None = None,
) -> GeneratedResultGovernance:
    """根据执行结果生成断言复核、失败分类、失败记忆和质量指标。"""
    run = session.scalar(select(ExecutionRun).where(ExecutionRun.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"execution run {run_id!r} not found")
    bind_session_tenant(session, run.tenant_id)

    artifacts = list(
        session.scalars(
            select(ExecutionRunArtifact)
            .where(ExecutionRunArtifact.run_id == run_id)
            .order_by(ExecutionRunArtifact.created_at.desc(), ExecutionRunArtifact.id.desc())
        )
    )
    assertions = _load_case_assertions(session, run)
    junit = _parse_latest_junit(artifacts)
    evidence_refs = _artifact_evidence_refs(artifacts)
    evidence_by_type = _evidence_by_type(artifacts)

    assertion_rows, evidence_gaps = _generate_assertion_rows(
        run,
        assertions,
        junit,
        evidence_refs,
        evidence_by_type,
    )
    review_status = _overall_review_status(assertion_rows, evidence_gaps)
    assertion_review = create_assertion_review(
        session,
        run_id,
        AssertionReviewCreate(
            run_id=run.run_id,
            case_id=run.case_id,
            status=review_status,
            assertions=assertion_rows,
            evidence_gaps=evidence_gaps,
        ),
        actor,
    )

    classification = _generate_failure_classification(
        session,
        run,
        actor,
        assertion_review.status,
        junit,
        evidence_refs,
        evidence_gaps,
        settings,
        assertion_rows,
    )
    failure_memory = _build_failure_memory(run, assertion_review.status, junit, evidence_refs, evidence_gaps, classification)
    if failure_memory is not None:
        run.metrics_json = {
            **(run.metrics_json or {}),
            "result_governance": {
                "assertion_review_id": assertion_review.review_id,
                "assertion_review_status": assertion_review.status,
                "failure_classification_id": classification.classification_id if classification is not None else None,
                "failure_classification_category": classification.primary_category if classification is not None else None,
                "evidence_gap_count": len(evidence_gaps),
                "failure_memory": failure_memory,
            },
            "failure_memory": failure_memory,
            "failure_memory_updated_at": utcnow().isoformat(),
        }
        harness = dict(run.harness_json or {})
        memory = dict(harness.get("memory") or {})
        memory["failure_memory"] = failure_memory
        memory["failure_memory_updated_at"] = utcnow().isoformat()
        harness["memory"] = memory
        run.harness_json = harness

    record_audit_event(
        session,
        trace_id=run.trace_id,
        actor=actor.actor,
        action="result_governance_generated",
        resource_type="execution_run",
        resource_id=run.run_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "assertion_review_id": assertion_review.review_id,
            "assertion_review_status": assertion_review.status,
            "failure_classification_id": classification.classification_id if classification is not None else None,
            "failure_classification_analysis_source": (
                classification.analysis.get("source") if classification is not None else None
            ),
            "failure_classification_analysis_model": (
                classification.analysis.get("model") if classification is not None else None
            ),
            "junit_parsed": junit.parsed,
            "evidence_gap_count": len(evidence_gaps),
        },
    )

    return GeneratedResultGovernance(
        assertion_review=assertion_review,
        failure_classification=classification,
        junit=junit.to_dict(),
        evidence_refs=evidence_refs,
        evidence_gaps=evidence_gaps,
    )


def _build_failure_memory(
    run: ExecutionRun,
    review_status: str,
    junit: JunitParseSummary,
    evidence_refs: list[str],
    evidence_gaps: list[str],
    classification: FailureClassificationRead | None,
) -> dict[str, Any] | None:
    """根据当前记录和输入参数生成失败记忆，供后续校验、导出、回写或执行使用。"""
    if classification is None and review_status == "passed" and not junit.has_failures_or_errors and not evidence_gaps:
        return None

    verify_profile = dict(((run.harness_json or {}).get("verify") or {}).get("profile") or {})
    failure_messages = _junit_failure_messages(junit)
    return {
        "run_id": run.run_id,
        "case_id": run.case_id,
        "executor": run.executor,
        "status": str(run.status),
        "review_status": review_status,
        "verify_profile": {
            "name": verify_profile.get("name"),
            "selected_executor": verify_profile.get("selected_executor"),
            "matched_executor": verify_profile.get("matched_executor"),
            "is_fallback": verify_profile.get("is_fallback"),
        },
        "classification": {
            "classification_id": classification.classification_id if classification is not None else None,
            "primary_category": classification.primary_category if classification is not None else None,
            "confidence": classification.confidence if classification is not None else None,
            "requires_human_review": classification.requires_human_review if classification is not None else None,
        },
        "junit": {
            "parsed": junit.parsed,
            "parse_error": junit.parse_error,
            "tests": junit.tests,
            "failures": junit.failures,
            "errors": junit.errors,
            "skipped": junit.skipped,
            "failure_messages": failure_messages[:8],
        },
        "evidence_refs": evidence_refs[:8],
        "evidence_gaps": evidence_gaps[:8],
        "next_action": _failure_memory_next_action(classification),
        "updated_at": utcnow().isoformat(),
    }


def _failure_memory_next_action(classification: FailureClassificationRead | None) -> str:
    """根据失败记忆命中次数给出下一步治理动作。"""
    if classification is None:
        return "Review the evidence gaps and classify the failure before suggesting a fix."
    if classification.primary_category in {"locator_issue", "assertion_issue"}:
        return "Update selectors or assertions, then rerun the affected case."
    if classification.primary_category in {"test_data_issue", "environment_issue", "permission_issue"}:
        return "Fix the data, environment, or access setup before retrying."
    if classification.primary_category in {"executor_issue", "model_tool_issue"}:
        return "Inspect the runner or tool pipeline before retrying."
    if classification.primary_category in {"flaky_timing_issue"}:
        return "Stabilize waits or retry strategy before rerunning."
    return "Review the failure classification and draft the smallest corrective action."


def _load_case_assertions(session: Session, run: ExecutionRun) -> list[TestCaseAssertion]:
    """从数据库、配置或文件中加载用例断言，并把缺失情况转换成调用方可处理的结果。"""
    case = session.scalar(
        select(TestCaseVersion)
        .options(selectinload(TestCaseVersion.assertions))
        .where(TestCaseVersion.case_id == run.case_id, TestCaseVersion.version == run.case_version)
    )
    if case is None:
        return []
    return list(case.assertions)


def _parse_latest_junit(artifacts: list[ExecutionRunArtifact]) -> JunitParseSummary:
    """解析JUnit输入并转换为平台内部可验证的结构化数据。"""
    junit = next((artifact for artifact in artifacts if artifact.artifact_type == "junit_xml"), None)
    if junit is None:
        return JunitParseSummary(
            artifact_id=None,
            path=None,
            parsed=False,
            parse_error="junit_xml artifact is missing",
            tests=0,
            failures=0,
            errors=0,
            skipped=0,
        )

    path = Path(junit.path).expanduser()
    if not path.exists() or not path.is_file():
        return JunitParseSummary(
            artifact_id=junit.id,
            path=str(path),
            parsed=False,
            parse_error="junit_xml artifact file is not available",
            tests=0,
            failures=0,
            errors=0,
            skipped=0,
        )

    try:
        root = ElementTree.parse(path).getroot()
    except (ElementTree.ParseError, OSError) as exc:
        return JunitParseSummary(
            artifact_id=junit.id,
            path=str(path),
            parsed=False,
            parse_error=str(exc),
            tests=0,
            failures=0,
            errors=0,
            skipped=0,
        )

    cases = [_parse_junit_case(element) for element in root.iter() if _local_name(element.tag) == "testcase"]
    computed_failures = sum(1 for case in cases if case.status == "failed")
    computed_errors = sum(1 for case in cases if case.status == "error")
    computed_skipped = sum(1 for case in cases if case.status == "skipped")
    return JunitParseSummary(
        artifact_id=junit.id,
        path=str(path),
        parsed=True,
        parse_error=None,
        tests=_int_attr(root, "tests", len(cases)),
        failures=_int_attr(root, "failures", computed_failures),
        errors=_int_attr(root, "errors", computed_errors),
        skipped=_int_attr(root, "skipped", computed_skipped),
        cases=cases,
    )


def _parse_junit_case(element: ElementTree.Element) -> JunitCaseResult:
    """解析JUnit 用例输入并转换为平台内部可验证的结构化数据。"""
    failure = _first_child(element, "failure")
    error = _first_child(element, "error")
    skipped = _first_child(element, "skipped")
    status_value = "passed"
    message = None
    if error is not None:
        status_value = "error"
        message = _junit_message(error)
    elif failure is not None:
        status_value = "failed"
        message = _junit_message(failure)
    elif skipped is not None:
        status_value = "skipped"
        message = _junit_message(skipped)

    return JunitCaseResult(
        name=str(element.attrib.get("name") or ""),
        classname=element.attrib.get("classname"),
        status=status_value,
        message=message,
        system_out=_child_text(element, "system-out"),
        properties=_junit_properties(element),
    )


def _generate_assertion_rows(
    run: ExecutionRun,
    assertions: list[TestCaseAssertion],
    junit: JunitParseSummary,
    evidence_refs: list[str],
    evidence_by_type: dict[str, list[str]],
) -> tuple[list[AssertionReviewAssertion], list[str]]:
    """把 JUnit 和用例断言转换为断言复核行。"""
    if not assertions:
        assertions = [_synthetic_run_assertion(run)]

    rows: list[AssertionReviewAssertion] = []
    gaps: list[str] = []
    failure_messages = _junit_failure_messages(junit)
    junit_actual = {
        "run_status": str(run.status),
        "failure_count": run.failure_count,
        "junit": junit.to_dict(),
        "failure_messages": failure_messages,
    }
    for assertion in assertions:
        assertion_id = assertion.assertion_id or f"ASSERTION-{assertion.id}"
        required_evidence = list(assertion.required_evidence_json or [])
        assertion_refs = _refs_for_required_evidence(required_evidence, evidence_by_type)
        if junit.artifact_id is not None:
            junit_ref = f"artifact:{junit.artifact_id}:junit_xml"
            if junit_ref not in assertion_refs:
                assertion_refs.insert(0, junit_ref)
        if not assertion_refs:
            assertion_refs = evidence_refs[:4]

        assertion_gaps = [
            f"{assertion_id} missing evidence: {item}"
            for item in required_evidence
            if not _has_evidence_type(item, evidence_by_type)
        ]
        gaps.extend(assertion_gaps)
        status_value, message = _assertion_status_and_message(run, junit, assertion_gaps, failure_messages)
        rows.append(
            AssertionReviewAssertion(
                assertion_id=assertion_id,
                status=status_value,
                expected=assertion.expected_json,
                actual=junit_actual,
                evidence_refs=assertion_refs,
                llm_judged=False,
                message=message,
            )
        )

    return rows, _dedupe(gaps)


def _generate_failure_classification(
    session: Session,
    run: ExecutionRun,
    actor: ActorContext,
    review_status: str,
    junit: JunitParseSummary,
    evidence_refs: list[str],
    evidence_gaps: list[str],
    settings: Settings | None,
    assertion_rows: list[AssertionReviewAssertion],
) -> FailureClassificationRead | None:
    """根据 JUnit、断言复核和可选 LLM 分析生成失败分类。"""
    if review_status == "passed" and str(run.status) == "passed" and junit.parsed and not junit.has_failures_or_errors:
        return None

    analysis = _llm_failure_classification_analysis(
        settings,
        run,
        junit,
        evidence_refs,
        evidence_gaps,
        assertion_rows,
    )
    if analysis is None:
        category, confidence, rationale = _classify_failure(run, junit, evidence_gaps)
        refs = evidence_refs[:8] or [f"run:{run.run_id}"]
        analysis_metadata = {
            "mode": "rule",
            "source": "rule_engine",
            "prompt_version": "rule-taxonomy-v1",
            "model": None,
        }
        requires_human_review = confidence < 0.8 or category in {"unknown", "product_bug"}
    else:
        category = analysis["primary_category"]
        confidence = analysis["confidence"]
        rationale = analysis["rationale"]
        refs = analysis["evidence_refs"] or evidence_refs[:8] or [f"run:{run.run_id}"]
        analysis_metadata = analysis["analysis"]
        requires_human_review = bool(analysis["requires_human_review"]) or confidence < 0.8 or category in {"unknown", "product_bug"}

    return create_failure_classification(
        session,
        run.run_id,
        FailureClassificationCreate(
            run_id=run.run_id,
            case_id=run.case_id,
            primary_category=category,
            confidence=confidence,
            evidence_refs=refs,
            rationale=rationale,
            requires_human_review=requires_human_review,
            analysis=analysis_metadata,
        ),
        actor,
    )


def _llm_failure_classification_analysis(
    settings: Settings | None,
    run: ExecutionRun,
    junit: JunitParseSummary,
    evidence_refs: list[str],
    evidence_gaps: list[str],
    assertion_rows: list[AssertionReviewAssertion],
) -> dict[str, Any] | None:
    """调用 LLM 分析失败原因，并返回结构化分类建议。"""
    config = result_analysis.resolve_analysis_llm_config(settings)
    if config is None:
        return None

    failure_messages = _junit_failure_messages(junit)
    messages = [
        {
            "role": "system",
            "content": "\n".join(
                [
                    "You classify execution failures for a test platform.",
                    "Return JSON only.",
                    "Choose exactly one primary_category from:",
                    "product_bug, test_case_issue, assertion_issue, locator_issue, test_data_issue, environment_issue, permission_issue, model_tool_issue, flaky_timing_issue, executor_issue, unknown.",
                    "Use unknown only when the evidence is insufficient.",
                    "Confidence must be a number between 0 and 1.",
                    "Set requires_human_review to true for low-confidence or product_bug/unknown cases.",
                ]
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "run": {
                        "run_id": run.run_id,
                        "trace_id": run.trace_id,
                        "case_id": run.case_id,
                        "case_version": run.case_version,
                        "executor": run.executor,
                        "status": run.status,
                        "failure_count": run.failure_count,
                        "metrics": run.metrics_json,
                    },
                    "junit": {
                        **junit.to_dict(),
                        "failure_messages": failure_messages[:10],
                    },
                    "assertions": [
                        {
                            "assertion_id": row.assertion_id,
                            "status": row.status,
                            "message": row.message,
                            "evidence_refs": row.evidence_refs,
                            "expected": row.expected,
                        }
                        for row in assertion_rows[:10]
                    ],
                    "evidence_refs": evidence_refs[:10],
                    "evidence_gaps": evidence_gaps[:10],
                },
                ensure_ascii=False,
                indent=2,
            ),
        },
    ]

    try:
        raw = result_analysis.call_openai_compatible_chat_completion_json(config, messages=messages)
    except Exception:
        return None

    category = _normalize_failure_category(raw.get("primary_category"))
    confidence = _coerce_confidence(raw.get("confidence"))
    rationale = str(raw.get("rationale") or "").strip()
    if category is None or confidence is None or not rationale:
        return None
    if confidence < 0.55:
        return None

    refs = _validated_evidence_refs(raw.get("evidence_refs"), evidence_refs)
    requires_human_review = raw.get("requires_human_review")
    if not isinstance(requires_human_review, bool):
        requires_human_review = confidence < 0.8 or category in {"unknown", "product_bug"}

    return {
        "primary_category": category,
        "confidence": confidence,
        "rationale": rationale,
        "requires_human_review": requires_human_review,
        "evidence_refs": refs,
        "analysis": {
            "mode": "llm",
            "source": config.source,
            "model": config.model,
            "prompt_version": "failure-classification-v1",
            "confidence": confidence,
        },
    }


def _normalize_failure_category(value: Any) -> str | None:
    """把失败 category统一到平台契约允许的字段、枚举和默认值范围内。"""
    if not isinstance(value, str):
        return None
    category = value.strip()
    return category if category in ALLOWED_FAILURE_CATEGORIES else None


def _coerce_confidence(value: Any) -> float | None:
    """把confidence转换为平台期望的类型和默认值，避免下游处理分支反复兼容。"""
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= confidence <= 1.0:
        return confidence
    return None


def _validated_evidence_refs(value: Any, fallback: list[str]) -> list[str]:
    """校验证据引用是否存在于当前执行产物中。"""
    if not isinstance(value, list):
        return fallback[:8] or []
    refs: list[str] = []
    allowed = set(fallback)
    for item in value:
        if isinstance(item, str) and item in allowed and item not in refs:
            refs.append(item)
    return refs or fallback[:8] or []


def _classify_failure(
    run: ExecutionRun,
    junit: JunitParseSummary,
    evidence_gaps: list[str],
) -> tuple[str, float, str]:
    """用规则将失败消息归类为测试用例、执行器、环境或产品问题。"""
    if not junit.parsed:
        return (
            "executor_issue",
            0.72,
            f"JUnit artifact is missing or not parseable: {junit.parse_error}. Treating the run as an executor/evidence pipeline issue.",
        )

    executor_name = str(run.executor or "").lower()
    text = " ".join(_junit_failure_messages(junit) + [str(run.metrics_json.get("adapter_error_message") or "")]).lower()
    if not text and str(run.status) in {"error", "failed"}:
        text = str(run.metrics_json.get("error") or "").lower()

    if any(keyword in text for keyword in ["401", "403", "unauthorized", "forbidden", "permission", "policy"]):
        return "permission_issue", 0.78, "Failure message indicates an authorization or policy restriction."
    if any(keyword in text for keyword in ["fixture", "seed", "account", "credential", "invalid password", "user not found"]):
        return "test_data_issue", 0.74, "Failure message points to missing or invalid test data."
    if executor_name == "api_direct" and any(
        keyword in text
        for keyword in [
            "404",
            "bad request",
            "validation error",
            "unprocessable entity",
            "missing required field",
            "request payload",
        ]
    ):
        return "test_case_issue", 0.79, "API direct failure indicates the request contract or expected inputs do not match the service contract."
    if executor_name == "unit_runner" and any(
        keyword in text
        for keyword in [
            "importerror",
            "modulenotfounderror",
            "syntaxerror",
            "cannot import name",
            "dependency",
            "package not found",
        ]
    ):
        return "executor_issue", 0.82, "Unit runner failure points to import-time or dependency setup problems."
    if any(keyword in text for keyword in ["selector", "locator", "element not found", "element", "not found", "strict mode", "xpath", "css"]):
        return "locator_issue", 0.76, "Failure message points to element lookup or page structure drift."
    if any(keyword in text for keyword in ["timeout", "timed out", "waiting", "race", "async"]):
        return "flaky_timing_issue", 0.68, "Failure message points to waiting, timing, or asynchronous loading."
    if any(keyword in text for keyword in ["llm", "model", "tool call", "json", "schema", "parse"]):
        return "model_tool_issue", 0.70, "Failure message points to model/tool output or parsing problems."
    if any(keyword in text for keyword in ["playwright", "browser", "launch", "hercules", "executor", "contract stub error"]):
        return "executor_issue", 0.75, "Failure message points to executor, browser, or runner infrastructure."
    if any(keyword in text for keyword in ["assert", "expect", "expected", "actual", "contract stub failure"]):
        return "assertion_issue", 0.66, "JUnit reports an assertion-level mismatch that still needs reviewer confirmation."
    if evidence_gaps:
        return "unknown", 0.48, "Evidence gaps prevent a confident failure category."
    if junit.has_failures_or_errors:
        return "unknown", 0.50, "JUnit reports a failure/error, but available messages are insufficient for a stronger category."
    return "unknown", 0.45, "Run is not confidently passed and available artifacts are insufficient for classification."


def _assertion_status_and_message(
    run: ExecutionRun,
    junit: JunitParseSummary,
    assertion_gaps: list[str],
    failure_messages: list[str],
) -> tuple[str, str]:
    """根据 JUnit case 结果生成断言状态和复核消息。"""
    if not junit.parsed:
        return "inconclusive", f"JUnit was not available for deterministic review: {junit.parse_error}."
    if junit.errors > 0:
        joined = "; ".join(failure_messages[:2]) or "JUnit reported errors."
        return "failed", joined
    if junit.failures > 0:
        joined = "; ".join(failure_messages[:2]) or "JUnit reported failures."
        return "failed", joined
    if junit.tests > 0 and junit.skipped == junit.tests:
        return "inconclusive", "All JUnit testcases were skipped."
    if assertion_gaps:
        return "inconclusive", "Required evidence is missing, so the passed run cannot be fully reviewed."
    if str(run.status) == "passed":
        return "passed", "JUnit passed and required evidence references are available."
    return "inconclusive", f"Run status is {run.status}, but JUnit did not report failures."


def _overall_review_status(rows: list[AssertionReviewAssertion], evidence_gaps: list[str]) -> str:
    """汇总断言行状态，计算整体复核结论。"""
    statuses = {row.status for row in rows}
    if "failed" in statuses:
        return "failed"
    if "inconclusive" in statuses or evidence_gaps:
        return "inconclusive"
    return "passed"


def _synthetic_run_assertion(run: ExecutionRun) -> TestCaseAssertion:
    """在没有用例断言时生成运行级合成断言，避免复核结果为空。"""
    assertion = TestCaseAssertion(
        case_id=run.case_id,
        version=run.case_version,
        assertion_id="RUN-OUTCOME",
        assertion_type="execution_status",
        target="run",
        expected_json={"status": "passed"},
        required_evidence_json=["junit_xml"],
    )
    assertion.id = 0
    return assertion


def _artifact_evidence_refs(artifacts: list[ExecutionRunArtifact]) -> list[str]:
    """从执行产物列表生成可引用的证据 ID 集合。"""
    return [f"artifact:{artifact.id}:{artifact.artifact_type}" for artifact in artifacts]


def _evidence_by_type(artifacts: list[ExecutionRunArtifact]) -> dict[str, list[str]]:
    """按证据类型建立产物引用索引。"""
    grouped: dict[str, list[str]] = {}
    for artifact in artifacts:
        grouped.setdefault(artifact.artifact_type, []).append(f"artifact:{artifact.id}:{artifact.artifact_type}")
    return grouped


def _refs_for_required_evidence(required: list[str], evidence_by_type: dict[str, list[str]]) -> list[str]:
    """按必需证据类型挑选匹配的证据引用。"""
    refs: list[str] = []
    for item in required:
        refs.extend(evidence_by_type.get(_normalize_evidence_type(item), []))
    return _dedupe(refs)


def _has_evidence_type(item: str, evidence_by_type: dict[str, list[str]]) -> bool:
    """判断证据类型条件是否成立，供分支选择、门禁或输入校验使用。"""
    return bool(evidence_by_type.get(_normalize_evidence_type(item)))


def _normalize_evidence_type(value: str) -> str:
    """把证据类型统一到平台契约允许的字段、枚举和默认值范围内。"""
    normalized = value.strip().lower().replace("-", "_")
    aliases = {
        "junit": "junit_xml",
        "xml": "junit_xml",
        "html": "html_report",
        "report": "html_report",
        "screenshots": "screenshot",
        "videos": "video",
        "network": "network_log",
        "network_logs": "network_log",
        "agent_logs": "agent_log",
        "logs": "agent_log",
    }
    return aliases.get(normalized, normalized)


def _junit_failure_messages(junit: JunitParseSummary) -> list[str]:
    """从 JUnit case 中提取 failure 和 error 消息列表。"""
    messages = []
    for case in junit.cases:
        if case.status in {"failed", "error"}:
            name = ".".join(part for part in [case.classname, case.name] if part)
            prefix = f"{name}: " if name else ""
            messages.append(f"{prefix}{case.message or case.status}")
    return messages


def _junit_properties(element: ElementTree.Element) -> dict[str, str]:
    """读取 JUnit properties 节点并转换为字典。"""
    properties = _first_child(element, "properties")
    if properties is None:
        return {}
    result: dict[str, str] = {}
    for child in properties:
        if _local_name(child.tag) == "property":
            name = child.attrib.get("name")
            if name:
                result[name] = child.attrib.get("value") or (child.text or "")
    return result


def _junit_message(element: ElementTree.Element) -> str | None:
    """提取 JUnit failure/error 节点的 message 属性或文本内容。"""
    message = element.attrib.get("message")
    text = (element.text or "").strip()
    if message and text:
        return f"{message}: {text}"
    return message or text or None


def _child_text(element: ElementTree.Element, name: str) -> str | None:
    """读取 XML 子节点文本并去除空白。"""
    child = _first_child(element, name)
    if child is None or child.text is None:
        return None
    text = child.text.strip()
    return text or None


def _first_child(element: ElementTree.Element, name: str) -> ElementTree.Element | None:
    """返回指定名称的第一个 XML 子节点。"""
    for child in element:
        if _local_name(child.tag) == name:
            return child
    return None


def _local_name(tag: str) -> str:
    """去除 XML 命名空间后返回本地标签名。"""
    return tag.rsplit("}", 1)[-1]


def _int_attr(element: ElementTree.Element, name: str, default: int) -> int:
    """读取 XML 整数属性，缺失或非法时返回 0。"""
    raw = element.attrib.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _dedupe(values: list[str]) -> list[str]:
    """按原始顺序去重字符串列表。"""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result
