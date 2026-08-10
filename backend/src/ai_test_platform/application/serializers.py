"""Read-model serializers for application service responses."""

from __future__ import annotations

from ai_test_platform.api.schemas import (
    AssertionRead,
    AssertionReviewRead,
    ApprovalDecisionRead,
    ApprovalRequestRead,
    DryRunRead,
    ExecutableSpecRead,
    ExecutorRouteDecisionRead,
    FailureClassificationRead,
    FunctionalCaseGenerationRunRead,
    FunctionalTestCaseRead,
    JobQueueRead,
    RepairApplicationRead,
    RepairSuggestionRead,
    RequirementSourceRead,
    RiskEvaluationRead,
    TestCaseRead,
    TestSuiteRead,
    WorkerCommandRead,
)
from ai_test_platform.infrastructure.db.models.execution import (
    AssertionReview,
    DryRun,
    FailureClassification,
    JobQueue,
    RepairApplication,
    RepairSuggestion,
    WorkerCommand,
)
from ai_test_platform.infrastructure.db.models.governance import (
    ApprovalDecision as ApprovalDecisionORM,
    ApprovalRequest,
    ExecutorRouteDecision,
    RiskEvaluation,
)
from ai_test_platform.infrastructure.db.models.test_case import (
    ExecutableSpec,
    FunctionalCaseGenerationRun,
    FunctionalTestCase,
    RequirementSource,
    TestCaseAssertion,
    TestCaseVersion,
    TestSuite,
)


def serialize_assertion(assertion: TestCaseAssertion) -> AssertionRead:
    """把数据库中的断言记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return AssertionRead(
        id=assertion.id,
        assertion_id=assertion.assertion_id,
        assertion_type=assertion.assertion_type,
        target=assertion.target,
        expected=assertion.expected_json,
        required_evidence=assertion.required_evidence_json,
    )


def serialize_test_case(test_case: TestCaseVersion) -> TestCaseRead:
    """把数据库中的测试用例记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return TestCaseRead(
        id=test_case.id,
        case_id=test_case.case_id,
        version=test_case.version,
        requirement_id=test_case.requirement_id,
        test_point_id=test_case.test_point_id,
        title=test_case.title,
        description=test_case.description,
        type=test_case.type,
        method=test_case.method,
        priority=test_case.priority,
        automation_level=test_case.automation_level,
        automation_candidate=test_case.automation_candidate,
        executor_hint=test_case.executor_hint,
        preconditions=test_case.preconditions_json,
        steps=test_case.steps_json,
        expected_results=test_case.expected_results_json,
        data_requirements=test_case.data_requirements_json,
        environment_requirements=test_case.environment_requirements_json,
        assertions=[serialize_assertion(assertion) for assertion in test_case.assertions],
        risk_level=test_case.risk_level,
        risk_flags=test_case.risk_flags_json,
        review_status=test_case.review_status,
        tags=test_case.tags_json,
    )


def serialize_requirement_source(source: RequirementSource) -> RequirementSourceRead:
    """把数据库中的需求源记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return RequirementSourceRead(
        source_id=source.source_id,
        source_type=source.source_type,
        title=source.title,
        content_text=source.content_text,
        file_refs=source.file_refs_json,
        metadata=source.metadata_json,
        created_at=source.created_at,
        updated_at=source.updated_at,
        deleted_at=source.deleted_at,
    )


def serialize_functional_case_generation_run(run: FunctionalCaseGenerationRun) -> FunctionalCaseGenerationRunRead:
    """把功能用例生成记录转换为 API 响应，保留生成模式、模型、覆盖矩阵和质量门。"""
    return FunctionalCaseGenerationRunRead(
        generation_id=run.generation_id,
        source_id=run.source_id,
        status=run.status,
        generation_mode=run.generation_mode,
        llm_model=run.llm_model,
        requested_by=run.requested_by,
        case_count=run.case_count,
        request=run.request_json,
        raw_output=run.raw_output_json,
        coverage_matrix=run.coverage_matrix_json,
        open_questions=run.open_questions_json,
        result=run.result_json,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def serialize_functional_test_case(functional_case: FunctionalTestCase) -> FunctionalTestCaseRead:
    """把数据库中的功能测试用例记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return FunctionalTestCaseRead(
        functional_case_id=functional_case.functional_case_id,
        version=functional_case.version,
        source_id=functional_case.source_id,
        requirement_id=functional_case.requirement_id,
        test_point_id=functional_case.test_point_id,
        title=functional_case.title,
        scenario=functional_case.scenario,
        priority=functional_case.priority,
        risk_level=functional_case.risk_level,
        review_status=functional_case.review_status,
        preconditions=functional_case.preconditions_json,
        business_steps=functional_case.business_steps_json,
        expected_results=functional_case.expected_results_json,
        assertions=functional_case.assertions_json,
        data_requirements=functional_case.data_requirements_json,
        environment_requirements=functional_case.environment_requirements_json,
        tags=functional_case.tags_json,
        created_at=functional_case.created_at,
        updated_at=functional_case.updated_at,
    )


def serialize_executable_spec(spec: ExecutableSpec) -> ExecutableSpecRead:
    """把数据库中的可执行规格记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ExecutableSpecRead(
        spec_id=spec.spec_id,
        functional_case_id=spec.functional_case_id,
        functional_case_version=spec.functional_case_version,
        channel=spec.channel,
        executor=spec.executor,
        format=spec.format,
        status=spec.status,
        env_id=spec.env_id,
        data_bundle_ids=spec.data_bundle_ids_json,
        compiled_artifact=spec.compiled_artifact_json,
        created_at=spec.created_at,
        updated_at=spec.updated_at,
    )


def serialize_test_suite(suite: TestSuite) -> TestSuiteRead:
    """把数据库中的测试套件记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return TestSuiteRead(
        suite_id=suite.suite_id,
        name=suite.name,
        description=suite.description,
        status=suite.status,
        owner=suite.owner,
        spec_ids=suite.spec_ids_json,
        default_env_id=suite.default_env_id,
        default_data_bundle_ids=suite.default_data_bundle_ids_json,
        tags=suite.tags_json,
        payload=suite.payload_json,
        created_at=suite.created_at,
        updated_at=suite.updated_at,
    )


def serialize_risk_evaluation(risk: RiskEvaluation) -> RiskEvaluationRead:
    """把数据库中的风险评估记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return RiskEvaluationRead(
        evaluation_id=risk.evaluation_id,
        trace_id=risk.trace_id,
        requested_by=risk.requested_by,
        resource_type=risk.resource_type,
        resource_id=risk.resource_id,
        action=risk.action,
        decision=risk.decision,
        risk_flags=risk.risk_flags_json,
        reasons=risk.reasons_json,
        required_approval_roles=risk.required_approval_roles_json,
        payload=risk.payload_json,
    )


def serialize_approval_request(approval: ApprovalRequest) -> ApprovalRequestRead:
    """把数据库中的审批请求记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ApprovalRequestRead(
        approval_id=approval.approval_id,
        trace_id=approval.trace_id,
        requested_by=approval.requested_by,
        resource_type=approval.resource_type,
        resource_id=approval.resource_id,
        action=approval.action,
        risk_evaluation_id=approval.risk_evaluation_id,
        required_role=approval.required_role,
        status=approval.status,
        created_at=approval.created_at,
        updated_at=approval.updated_at,
        expires_at=approval.expires_at,
        payload=approval.payload_json,
        decision=serialize_decision(approval.decision) if approval.decision is not None else None,
    )


def serialize_decision(decision: ApprovalDecisionORM) -> ApprovalDecisionRead:
    """把数据库中的决策记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ApprovalDecisionRead(
        approval_id=decision.approval_id,
        decision_id=decision.decision_id,
        decision=decision.decision,
        decided_by=decision.decided_by,
        decided_at=decision.decided_at,
        reason=decision.reason,
        conditions=decision.conditions_json,
    )


def serialize_route_decision(route: ExecutorRouteDecision) -> ExecutorRouteDecisionRead:
    """把数据库中的路由决策记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return ExecutorRouteDecisionRead(
        route_id=route.route_id,
        case_id=route.case_id,
        case_type=route.case_type,
        selected_executor=route.selected_executor,
        decision=route.decision,
        reasons=route.reasons_json,
        requires_approval=route.requires_approval,
        registry_id=route.registry_id,
        payload=route.payload_json,
    )


def serialize_assertion_review(review: AssertionReview) -> AssertionReviewRead:
    """把数据库中的断言复核记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return AssertionReviewRead(
        review_id=review.review_id,
        run_id=review.run_id,
        case_id=review.case_id,
        status=review.status,
        assertions=review.assertions_json,
        evidence_gaps=review.evidence_gaps_json,
        created_at=review.created_at,
        updated_at=review.updated_at,
    )


def serialize_failure_classification(classification: FailureClassification) -> FailureClassificationRead:
    """把数据库中的失败分类记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return FailureClassificationRead(
        classification_id=classification.classification_id,
        run_id=classification.run_id,
        case_id=classification.case_id,
        primary_category=classification.primary_category,
        confidence=classification.confidence,
        evidence_refs=classification.evidence_refs_json,
        rationale=classification.rationale,
        requires_human_review=classification.requires_human_review,
        analysis=dict((classification.payload_json or {}).get("analysis") or {}),
        created_at=classification.created_at,
        updated_at=classification.updated_at,
    )


def serialize_repair_suggestion(suggestion: RepairSuggestion) -> RepairSuggestionRead:
    """把数据库中的修复建议记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return RepairSuggestionRead(
        suggestion_id=suggestion.suggestion_id,
        run_id=suggestion.run_id,
        case_id=suggestion.case_id,
        classification_id=suggestion.classification_id,
        type=suggestion.type,
        summary=suggestion.summary,
        proposed_changes=suggestion.proposed_changes_json,
        risk=suggestion.risk,
        requires_review=suggestion.requires_review,
        dry_run_allowed=suggestion.dry_run_allowed,
        status=suggestion.status,
        analysis=dict((suggestion.payload_json or {}).get("analysis") or {}),
        created_at=suggestion.created_at,
        updated_at=suggestion.updated_at,
    )


def serialize_dry_run(dry_run: DryRun) -> DryRunRead:
    """把数据库中的dry-run 运行记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return DryRunRead(
        dry_run_id=dry_run.dry_run_id,
        suggestion_id=dry_run.suggestion_id,
        run_id=dry_run.run_id,
        case_id=dry_run.case_id,
        mode=dry_run.mode,
        targets=dry_run.targets_json,
        requires_approval_before_execute=dry_run.requires_approval_before_execute,
        status=dry_run.status,
        checks=dry_run.checks_json,
        evidence_refs=dry_run.evidence_refs_json,
        next_action=dry_run.next_action,
        created_at=dry_run.created_at,
        updated_at=dry_run.updated_at,
    )


def serialize_repair_application(application: RepairApplication) -> RepairApplicationRead:
    """把数据库中的修复申请记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return RepairApplicationRead(
        application_id=application.application_id,
        suggestion_id=application.suggestion_id,
        run_id=application.run_id,
        case_id=application.case_id,
        worker_command_id=application.worker_command_id,
        approval_id=application.approval_id,
        dry_run_id=application.dry_run_id,
        status=application.status,
        applied=application.applied,
        patch_preview=application.patch_preview_json,
        evidence_refs=application.evidence_refs_json,
        result=application.result_json,
        created_at=application.created_at,
        updated_at=application.updated_at,
    )


def serialize_job_queue(job: JobQueue) -> JobQueueRead:
    """把数据库中的作业队列记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    payload = dict(job.payload_json or {})
    return JobQueueRead(
        job_id=job.job_id,
        job_type=job.job_type,
        status=job.status,
        priority=job.priority,
        run_id=payload.get("run_id"),
        trace_id=payload.get("trace_id"),
        route_id=payload.get("route_id"),
        executable_spec_id=payload.get("executable_spec_id"),
        executor=payload.get("executor"),
        env_id=payload.get("env_id"),
        worker_command_id=job.worker_command_id,
        attempts=job.attempts,
        last_error=job.last_error,
        run_at=job.run_at,
        locked_at=job.locked_at,
        lock_owner=job.lock_owner,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def serialize_worker_command(command: WorkerCommand) -> WorkerCommandRead:
    """把数据库中的后台命令记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return WorkerCommandRead(
        command_id=command.command_id,
        command_type=command.command_type,
        status=command.status,
        requested_by=command.requested_by,
        trace_id=command.trace_id,
        worker_id=command.worker_id,
        target_run_id=command.target_run_id,
        target_job_id=command.target_job_id,
        max_jobs=command.max_jobs,
        payload=command.payload_json,
        result=command.result_json,
        error=command.error,
        started_at=command.started_at,
        finished_at=command.finished_at,
        created_at=command.created_at,
        updated_at=command.updated_at,
    )
