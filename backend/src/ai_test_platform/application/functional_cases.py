"""Functional test case application services."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    FunctionalCaseReviewRequest,
    FunctionalTestCaseCreate,
    FunctionalTestCaseRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import _apply_pagination, make_id
from ai_test_platform.application.serializers import serialize_functional_test_case
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.models.test_case import FunctionalTestCase, RequirementSource


def list_functional_test_cases(
    session: Session,
    *,
    source_id: str | None = None,
    requirement_id: str | None = None,
    review_status: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[FunctionalTestCaseRead]:
    """按筛选条件和分页参数查询功能测试用例列表，返回给 API 层或前端列表页使用。"""
    query = select(FunctionalTestCase).where(FunctionalTestCase.deleted_at.is_(None))
    if source_id is not None:
        query = query.where(FunctionalTestCase.source_id == source_id)
    if requirement_id is not None:
        query = query.where(FunctionalTestCase.requirement_id == requirement_id)
    if review_status is not None:
        query = query.where(FunctionalTestCase.review_status == review_status)
    query = _apply_pagination(query.order_by(FunctionalTestCase.created_at.desc(), FunctionalTestCase.functional_case_id.desc()), offset=offset, limit=limit)
    return [serialize_functional_test_case(functional_case) for functional_case in session.scalars(query)]


def create_functional_test_case(
    session: Session,
    payload: FunctionalTestCaseCreate,
    actor: ActorContext,
) -> FunctionalTestCaseRead:
    """校验输入和依赖关系后创建功能测试用例记录，并准备审计、后台命令或返回值。"""
    functional_case_id = payload.functional_case_id or make_id("FC")
    existing = session.scalar(
        select(FunctionalTestCase.id).where(
            FunctionalTestCase.functional_case_id == functional_case_id,
            FunctionalTestCase.version == payload.version,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"functional test case {functional_case_id!r} version {payload.version} already exists",
        )
    if payload.source_id is not None:
        source_exists = session.scalar(
            select(RequirementSource.id).where(
                RequirementSource.source_id == payload.source_id,
                RequirementSource.deleted_at.is_(None),
            )
        )
        if source_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"requirement source {payload.source_id!r} not found",
            )
    functional_case = FunctionalTestCase(
        functional_case_id=functional_case_id,
        version=payload.version,
        source_id=payload.source_id,
        requirement_id=payload.requirement_id,
        test_point_id=payload.test_point_id,
        title=payload.title,
        scenario=payload.scenario,
        priority=payload.priority.value,
        risk_level=payload.risk_level.value,
        review_status=payload.review_status.value,
        preconditions_json=payload.preconditions,
        business_steps_json=payload.business_steps,
        expected_results_json=payload.expected_results,
        assertions_json=[assertion.model_dump(mode="json") for assertion in payload.assertions],
        data_requirements_json=payload.data_requirements,
        environment_requirements_json=payload.environment_requirements,
        tags_json=payload.tags,
        payload_json={**payload.model_dump(mode="json"), "functional_case_id": functional_case_id},
    )
    session.add(functional_case)
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="functional_test_case_created",
        resource_type="functional_test_case",
        resource_id=functional_case.functional_case_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "version": functional_case.version,
            "source_id": functional_case.source_id,
            "requirement_id": functional_case.requirement_id,
        },
    )
    return serialize_functional_test_case(functional_case)


def get_functional_test_case(session: Session, functional_case_id: str, version: int | None = None) -> FunctionalTestCaseRead:
    """按标识读取功能测试用例记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_functional_test_case(load_functional_test_case_for_review(session, functional_case_id, version))


def review_functional_test_case(
    session: Session,
    functional_case_id: str,
    payload: FunctionalCaseReviewRequest,
    actor: ActorContext,
) -> FunctionalTestCaseRead:
    """更新功能用例复核状态、评论和复核人信息，并写入审计事件。"""
    functional_case = load_functional_test_case_for_review(session, functional_case_id, payload.version)
    previous_status = functional_case.review_status
    functional_case.review_status = payload.review_status
    functional_case.payload_json = {
        **(functional_case.payload_json or {}),
        "latest_review": {
            "review_status": payload.review_status,
            "reviewer": actor.actor,
            "reviewer_notes": payload.reviewer_notes,
        },
    }
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="functional_test_case_reviewed",
        resource_type="functional_test_case",
        resource_id=functional_case.functional_case_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "version": functional_case.version,
            "previous_status": previous_status,
            "review_status": functional_case.review_status,
            "reviewer_notes": payload.reviewer_notes,
        },
    )
    return serialize_functional_test_case(functional_case)


def load_functional_test_case_for_review(
    session: Session,
    functional_case_id: str,
    version: int | None,
) -> FunctionalTestCase:
    """从数据库加载功能测试用例复核，并把缺失情况转换成调用方可处理的结果。"""
    query = select(FunctionalTestCase).where(FunctionalTestCase.functional_case_id == functional_case_id, FunctionalTestCase.deleted_at.is_(None))
    if version is not None:
        query = query.where(FunctionalTestCase.version == version)
    else:
        query = query.order_by(FunctionalTestCase.version.desc())
    functional_case = session.scalar(query)
    if functional_case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"functional test case {functional_case_id!r} not found",
        )
    return functional_case
