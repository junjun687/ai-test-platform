#!/usr/bin/env python3
"""Validate AI test platform docs, schemas, contracts, and examples."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from jsonschema.validators import validator_for


ROOT = Path(__file__).resolve().parents[1]


SCHEMA_FILES = [
    "schemas/test_case.schema.json",
    "schemas/agent_role.schema.json",
    "schemas/requirement_source_upload_request.schema.json",
    "schemas/functional_case_generation_request.schema.json",
    "schemas/function_case_skill_output.schema.json",
    "schemas/testcase_repository_record.schema.json",
    "schemas/automation_candidate_decision.schema.json",
    "schemas/bdd_compile_request.schema.json",
    "schemas/test_case_bdd_compile_request.schema.json",
    "schemas/executable_spec_bdd_compile_request.schema.json",
    "schemas/bdd_compile_result.schema.json",
    "schemas/gherkin_lint_result.schema.json",
    "schemas/hercules_project_manifest.schema.json",
    "schemas/env_injection_plan.schema.json",
    "schemas/test_data_manifest.schema.json",
    "schemas/junit_parser_request.schema.json",
    "schemas/evidence_collection_request.schema.json",
    "schemas/run_summary.schema.json",
    "schemas/assertion_review_result.schema.json",
    "schemas/failure_classification_result.schema.json",
    "schemas/expected_actual_evidence.schema.json",
    "schemas/failure_report.schema.json",
    "schemas/repair_suggestion.schema.json",
    "schemas/dry_run_request.schema.json",
    "schemas/dry_run_result.schema.json",
    "schemas/env_profile.schema.json",
    "schemas/data_bundle.schema.json",
    "schemas/hercules_run_request.schema.json",
    "schemas/hercules_run_result.schema.json",
    "schemas/junit_parse_result.schema.json",
    "schemas/execution_run.schema.json",
    "schemas/evidence_manifest.schema.json",
    "schemas/approval_policy.schema.json",
    "schemas/approval_request.schema.json",
    "schemas/approval_decision.schema.json",
    "schemas/rbac_policy.schema.json",
    "schemas/risk_policy_evaluation.schema.json",
    "schemas/audit_log_event.schema.json",
    "schemas/executor_registry.schema.json",
    "schemas/executor_route_decision.schema.json",
    "schemas/appium_run_request.schema.json",
    "schemas/appium_run_result.schema.json",
    "schemas/unit_runner_request.schema.json",
    "schemas/unit_runner_result.schema.json",
    "schemas/ci_cd_integration.schema.json",
]


EXAMPLE_SCHEMA_MAP = {
    "examples/login.case.json": "schemas/test_case.schema.json",
    "examples/agent_roles.json": "schemas/agent_role.schema.json",
    "examples/requirement_source_upload_request.json": "schemas/requirement_source_upload_request.schema.json",
    "examples/functional_case_generation_request.json": "schemas/functional_case_generation_request.schema.json",
    "examples/function_case_skill_output.json": "schemas/function_case_skill_output.schema.json",
    "examples/testcase_repository_record.json": "schemas/testcase_repository_record.schema.json",
    "examples/automation_candidate_decision.json": "schemas/automation_candidate_decision.schema.json",
    "examples/bdd_compile_request.json": "schemas/bdd_compile_request.schema.json",
    "examples/test_case_bdd_compile_request.json": "schemas/test_case_bdd_compile_request.schema.json",
    "examples/executable_spec_bdd_compile_request.json": "schemas/executable_spec_bdd_compile_request.schema.json",
    "examples/bdd_compile_result.json": "schemas/bdd_compile_result.schema.json",
    "examples/gherkin_lint_result.json": "schemas/gherkin_lint_result.schema.json",
    "examples/hercules_project_manifest.json": "schemas/hercules_project_manifest.schema.json",
    "examples/env_injection_plan.json": "schemas/env_injection_plan.schema.json",
    "examples/test_data_manifest.json": "schemas/test_data_manifest.schema.json",
    "examples/junit_parser_request.json": "schemas/junit_parser_request.schema.json",
    "examples/evidence_collection_request.json": "schemas/evidence_collection_request.schema.json",
    "examples/run_summary.json": "schemas/run_summary.schema.json",
    "examples/failed_run_summary.json": "schemas/run_summary.schema.json",
    "examples/failed_junit_parse_result.json": "schemas/junit_parse_result.schema.json",
    "examples/assertion_review_result.json": "schemas/assertion_review_result.schema.json",
    "examples/failure_classification_result.json": "schemas/failure_classification_result.schema.json",
    "examples/expected_actual_evidence.json": "schemas/expected_actual_evidence.schema.json",
    "examples/failure_report.json": "schemas/failure_report.schema.json",
    "examples/repair_suggestion.json": "schemas/repair_suggestion.schema.json",
    "examples/dry_run_request.json": "schemas/dry_run_request.schema.json",
    "examples/dry_run_result.json": "schemas/dry_run_result.schema.json",
    "examples/web_test_env.env_profile.json": "schemas/env_profile.schema.json",
    "examples/normal_user_account.data_bundle.json": "schemas/data_bundle.schema.json",
    "examples/hercules_run_request.json": "schemas/hercules_run_request.schema.json",
    "examples/hercules_run_result.json": "schemas/hercules_run_result.schema.json",
    "examples/junit_parse_result.json": "schemas/junit_parse_result.schema.json",
    "examples/execution_run.json": "schemas/execution_run.schema.json",
    "examples/evidence_manifest.json": "schemas/evidence_manifest.schema.json",
    "examples/default.approval_policy.json": "schemas/approval_policy.schema.json",
    "examples/approval_request.json": "schemas/approval_request.schema.json",
    "examples/approval_decision.json": "schemas/approval_decision.schema.json",
    "examples/rbac_policy.json": "schemas/rbac_policy.schema.json",
    "examples/risk_policy_evaluation.json": "schemas/risk_policy_evaluation.schema.json",
    "examples/audit_log_event.json": "schemas/audit_log_event.schema.json",
    "examples/executor_registry.json": "schemas/executor_registry.schema.json",
    "examples/executor_route_decision.json": "schemas/executor_route_decision.schema.json",
    "examples/appium_run_request.json": "schemas/appium_run_request.schema.json",
    "examples/appium_run_result.json": "schemas/appium_run_result.schema.json",
    "examples/unit_runner_request.json": "schemas/unit_runner_request.schema.json",
    "examples/unit_runner_result.json": "schemas/unit_runner_result.schema.json",
    "examples/ci_cd_integration.json": "schemas/ci_cd_integration.schema.json",
}


REQUIRED_DOCS = [
    "README.md",
    "docs/adr/adr-0001-tech-stack-and-mysql.md",
    "docs/checklists/phase-1-checklist.md",
    "docs/checklists/phase-2-checklist.md",
    "docs/checklists/phase-3-checklist.md",
    "docs/checklists/phase-4-checklist.md",
    "docs/checklists/phase-5-checklist.md",
    "docs/contracts/agent-role-contracts.md",
    "docs/contracts/appium-adapter.md",
    "docs/contracts/bdd-generation-spec.md",
    "docs/contracts/ci-cd-integration.md",
    "docs/contracts/code-repair-git-provider.md",
    "docs/contracts/hercules-project-base.md",
    "docs/contracts/phase-1-contracts.md",
    "docs/contracts/testcase-skill-adapter.md",
    "docs/contracts/unit-whitebox-adapter.md",
    "docs/design/approval-workflow.md",
    "docs/design/audit-log.md",
    "docs/design/database-design.md",
    "docs/design/engineering-implementation-plan.md",
    "docs/design/env-injection-plan.md",
    "docs/design/failure-report.md",
    "docs/design/hercules-adapter-design.md",
    "docs/design/multi-executor-expansion.md",
    "docs/design/phase-2-design.md",
    "docs/design/phase-3-design.md",
    "docs/design/phase-4-design.md",
    "docs/design/phase-5-design.md",
    "docs/design/run-summary.md",
    "docs/design/testcase-repository.md",
    "docs/rules/assertion-review.md",
    "docs/rules/expected-actual-evidence.md",
    "docs/rules/failure-classifier.md",
    "docs/rules/gherkin-lint-rules.md",
    "docs/rules/junit-evidence-parse-rules.md",
    "docs/rules/rbac-policy.md",
    "docs/rules/repair-suggestion-dry-run.md",
    "docs/rules/risk-approval-policy.md",
    "docs/rules/risk-policy-engine.md",
    "docs/rules/test-data-generation.md",
    "docs/runbooks/PROJECT_DEVELOPMENT_STANDARD.zh-CN.md",
    "docs/runbooks/real-environment-validation.md",
    "docs/runbooks/requirement-upload-evidence.md",
    "examples/login.feature",
]


def read_json(relative_path: str) -> dict[str, Any]:
    """读取仓库内契约示例或 Schema JSON，并返回后续校验器可直接消费的字典。"""
    path = ROOT / relative_path
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def require_files(paths: list[str]) -> None:
    """在契约校验开始前确认必需文档、Schema、示例和 Feature 文件没有遗漏。"""
    missing = [relative_path for relative_path in paths if not (ROOT / relative_path).exists()]
    if missing:
        raise FileNotFoundError("Missing required files: " + ", ".join(missing))


def validate_schema_json() -> None:
    """用 Draft 2020-12 规则检查每个 JSON Schema 自身是否合法。"""
    for schema_file in SCHEMA_FILES:
        schema = read_json(schema_file)
        jsonschema.Draft202012Validator.check_schema(schema)


def build_schema_registry() -> Registry:
    """把带有 $id 的 Schema 注册到引用表，让跨文件 $ref 在示例校验时可解析。"""
    resources = []
    for schema_file in SCHEMA_FILES:
        schema = read_json(schema_file)
        schema_id = schema.get("$id")
        if schema_id:
            resources.append((schema_id, Resource.from_contents(schema, default_specification=DRAFT202012)))
    return Registry().with_resources(resources)


def validate_examples() -> None:
    """逐个把 examples JSON 送入对应 Schema 验证器，确保示例仍可作为契约样例。"""
    registry = build_schema_registry()
    for example_file, schema_file in EXAMPLE_SCHEMA_MAP.items():
        example = read_json(example_file)
        schema = read_json(schema_file)
        validator_cls = validator_for(schema)
        validator_cls.check_schema(schema)
        validator = validator_cls(schema, registry=registry)
        validator.validate(example)


def validate_trace_ids() -> None:
    """串起登录用例、执行记录、执行结果、JUnit 和证据清单，确认 trace ID 没有断链。"""
    case = read_json("examples/login.case.json")
    run = read_json("examples/execution_run.json")
    result = read_json("examples/hercules_run_result.json")
    junit = read_json("examples/junit_parse_result.json")
    evidence = read_json("examples/evidence_manifest.json")

    if run["case_id"] != case["case_id"]:
        raise ValueError("execution_run.case_id does not match login.case.json")

    run_id = run["run_id"]
    for name, payload in [
        ("hercules_run_result", result),
        ("junit_parse_result", junit),
        ("evidence_manifest", evidence),
    ]:
        if payload["run_id"] != run_id:
            raise ValueError(f"{name}.run_id does not match execution_run.run_id")


def validate_phase2_chain() -> None:
    """检查阶段二从 Skill 输出、用例仓库记录到 BDD 编译结果的示例字段一致性。"""
    skill_output = read_json("examples/function_case_skill_output.json")
    repository_record = read_json("examples/testcase_repository_record.json")
    automation_decision = read_json("examples/automation_candidate_decision.json")
    compile_request = read_json("examples/bdd_compile_request.json")
    compile_result = read_json("examples/bdd_compile_result.json")
    lint_result = read_json("examples/gherkin_lint_result.json")

    case_id = "TC-LOGIN-001"
    if skill_output["test_cases"][0]["case_id"] != case_id:
        raise ValueError("function_case_skill_output case_id mismatch")
    if repository_record["case_id"] != case_id:
        raise ValueError("testcase_repository_record case_id mismatch")
    if automation_decision["case_id"] != case_id:
        raise ValueError("automation_candidate_decision case_id mismatch")
    if compile_request["record"]["case_id"] != case_id:
        raise ValueError("bdd_compile_request record.case_id mismatch")
    if compile_result["case_id"] != case_id:
        raise ValueError("bdd_compile_result case_id mismatch")
    if lint_result["case_id"] != case_id:
        raise ValueError("gherkin_lint_result case_id mismatch")

    feature_text = compile_result["feature_text"]
    required_tokens = [
        "@case_id=TC-LOGIN-001",
        "@executor=hercules",
        "@env=web_test_env",
        "Feature:",
        "Scenario:",
        "Then ",
    ]
    missing = [token for token in required_tokens if token not in feature_text]
    if missing:
        raise ValueError("bdd_compile_result feature_text missing: " + ", ".join(missing))

    if not lint_result["passed"]:
        raise ValueError("gherkin_lint_result should pass for the happy path example")


def validate_phase3_chain() -> None:
    """检查阶段三 Hercules 请求、执行结果、JUnit 解析和 run summary 的示例链路。"""
    project_manifest = read_json("examples/hercules_project_manifest.json")
    env_plan = read_json("examples/env_injection_plan.json")
    test_data_manifest = read_json("examples/test_data_manifest.json")
    run_request = read_json("examples/hercules_run_request.json")
    run_result = read_json("examples/hercules_run_result.json")
    junit_request = read_json("examples/junit_parser_request.json")
    evidence_request = read_json("examples/evidence_collection_request.json")
    run_summary = read_json("examples/run_summary.json")

    run_id = "RUN-20260609-0001"
    case_id = "TC-LOGIN-001"
    for name, payload in [
        ("hercules_project_manifest", project_manifest),
        ("env_injection_plan", env_plan),
        ("test_data_manifest", test_data_manifest),
        ("hercules_run_request", run_request),
        ("hercules_run_result", run_result),
        ("junit_parser_request", junit_request),
        ("evidence_collection_request", evidence_request),
        ("run_summary", run_summary),
    ]:
        if payload["run_id"] != run_id:
            raise ValueError(f"{name}.run_id mismatch")

    for name, payload in [
        ("junit_parser_request", junit_request),
        ("evidence_collection_request", evidence_request),
        ("run_summary", run_summary),
    ]:
        if payload["case_id"] != case_id:
            raise ValueError(f"{name}.case_id mismatch")

    if run_request["project_base"] != project_manifest["project_base"]:
        raise ValueError("hercules_run_request.project_base does not match project manifest")
    if run_request["test_data_path"] != project_manifest["test_data_path"]:
        raise ValueError("hercules_run_request.test_data_path does not match project manifest")
    if not env_plan["ready"]:
        raise ValueError("env_injection_plan should be ready")
    if not test_data_manifest["ready"]:
        raise ValueError("test_data_manifest should be ready")
    if run_result["junit_xml"] != junit_request["junit_xml"]:
        raise ValueError("junit_parser_request.junit_xml does not match Hercules result")
    if run_result["proofs_root"] != evidence_request["proofs_root"]:
        raise ValueError("evidence_collection_request.proofs_root does not match Hercules result")
    if run_result["html_report"] != run_summary["artifacts"]["html_report"]:
        raise ValueError("run_summary html_report does not match Hercules result")


def validate_phase4_chain() -> None:
    """检查阶段四断言复核、失败分类、修复建议和 dry-run 示例之间的引用关系。"""
    failed_summary = read_json("examples/failed_run_summary.json")
    failed_junit = read_json("examples/failed_junit_parse_result.json")
    assertion_review = read_json("examples/assertion_review_result.json")
    classification = read_json("examples/failure_classification_result.json")
    expected_actual = read_json("examples/expected_actual_evidence.json")
    failure_report = read_json("examples/failure_report.json")
    repair_suggestion = read_json("examples/repair_suggestion.json")
    dry_run_request = read_json("examples/dry_run_request.json")
    dry_run_result = read_json("examples/dry_run_result.json")

    run_id = "RUN-20260609-0002"
    case_id = "TC-LOGIN-001"
    for name, payload in [
        ("failed_run_summary", failed_summary),
        ("assertion_review_result", assertion_review),
        ("failure_classification_result", classification),
        ("expected_actual_evidence", expected_actual),
        ("failure_report", failure_report),
        ("repair_suggestion", repair_suggestion),
        ("dry_run_request", dry_run_request),
        ("dry_run_result", dry_run_result),
    ]:
        if payload["run_id"] != run_id:
            raise ValueError(f"{name}.run_id mismatch")
        if payload["case_id"] != case_id:
            raise ValueError(f"{name}.case_id mismatch")

    if failed_junit["run_id"] != run_id:
        raise ValueError("failed_junit_parse_result.run_id mismatch")
    if failed_junit["testcases"][0]["case_id"] != case_id:
        raise ValueError("failed_junit_parse_result testcase.case_id mismatch")

    if failed_summary["status"] != "failed":
        raise ValueError("failed_run_summary.status should be failed")
    if failed_junit["status"] != "failed":
        raise ValueError("failed_junit_parse_result.status should be failed")
    if assertion_review["status"] != "failed":
        raise ValueError("assertion_review_result.status should be failed")
    if classification["primary_category"] == "unknown" and classification["confidence"] >= 0.5:
        raise ValueError("unknown classification should not have high confidence")
    if failure_report["classification"]["primary_category"] != classification["primary_category"]:
        raise ValueError("failure_report classification does not match classification result")
    if repair_suggestion["suggestion_id"] != dry_run_request["suggestion_id"]:
        raise ValueError("dry_run_request suggestion_id mismatch")
    if dry_run_request["dry_run_id"] != dry_run_result["dry_run_id"]:
        raise ValueError("dry_run_result dry_run_id mismatch")
    if repair_suggestion["requires_review"] is not True:
        raise ValueError("repair_suggestion should require review")


def validate_phase5_chain() -> None:
    """检查阶段五审批、风险、审计、多执行器和 CI/CD 示例是否仍遵循平台契约。"""
    repair_suggestion = read_json("examples/repair_suggestion.json")
    risk = read_json("examples/risk_policy_evaluation.json")
    approval_request = read_json("examples/approval_request.json")
    approval_decision = read_json("examples/approval_decision.json")
    rbac = read_json("examples/rbac_policy.json")
    audit = read_json("examples/audit_log_event.json")
    registry = read_json("examples/executor_registry.json")
    route = read_json("examples/executor_route_decision.json")
    appium_request = read_json("examples/appium_run_request.json")
    appium_result = read_json("examples/appium_run_result.json")
    unit_request = read_json("examples/unit_runner_request.json")
    unit_result = read_json("examples/unit_runner_result.json")
    ci_cd = read_json("examples/ci_cd_integration.json")

    suggestion_id = repair_suggestion["suggestion_id"]
    if risk["resource_id"] != suggestion_id:
        raise ValueError("risk_policy_evaluation.resource_id does not match repair_suggestion")
    if risk["resource_type"] != "repair_suggestion":
        raise ValueError("risk_policy_evaluation.resource_type should be repair_suggestion")
    if repair_suggestion["requires_review"] and risk["decision"] != "require_approval":
        raise ValueError("repair_suggestion requiring review should require approval")

    if approval_request["resource_id"] != suggestion_id:
        raise ValueError("approval_request.resource_id does not match repair_suggestion")
    if approval_request["risk_evaluation_id"] != risk["evaluation_id"]:
        raise ValueError("approval_request.risk_evaluation_id does not match risk evaluation")
    if approval_request["required_role"] not in risk["required_approval_roles"]:
        raise ValueError("approval_request.required_role is not required by risk evaluation")
    if approval_decision["approval_id"] != approval_request["approval_id"]:
        raise ValueError("approval_decision.approval_id does not match approval request")

    role_permissions = {
        role["role"]: {(permission["action"], permission["resource"]) for permission in role["permissions"]}
        for role in rbac["roles"]
    }
    actor_roles = {
        binding["actor"]: set(binding["roles"])
        for binding in rbac["bindings"]
    }
    approver_roles = actor_roles.get(approval_decision["decided_by"], set())
    if approval_request["required_role"] not in approver_roles:
        raise ValueError("approval_decision.decided_by does not have the required role")
    if (
        approval_request["action"],
        approval_request["resource_type"],
    ) not in role_permissions[approval_request["required_role"]]:
        raise ValueError("required role does not permit the approval action")

    if audit["trace_id"] != approval_request["trace_id"]:
        raise ValueError("audit_log_event.trace_id does not match approval request")
    if audit["actor"] != approval_decision["decided_by"]:
        raise ValueError("audit_log_event.actor does not match approval decision")
    if audit["resource_id"] != approval_request["resource_id"]:
        raise ValueError("audit_log_event.resource_id does not match approval resource")
    if audit["details"]["approval_id"] != approval_request["approval_id"]:
        raise ValueError("audit_log_event details approval_id mismatch")
    if audit["details"]["decision_id"] != approval_decision["decision_id"]:
        raise ValueError("audit_log_event details decision_id mismatch")

    executors = {executor["executor"]: executor for executor in registry["executors"]}
    selected_executor = executors.get(route["selected_executor"])
    if selected_executor is None:
        raise ValueError("executor_route_decision selected executor is not registered")
    if selected_executor["status"] == "disabled":
        raise ValueError("executor_route_decision selected executor is disabled")
    if route["case_type"] not in selected_executor["supported_types"]:
        raise ValueError("selected executor does not support route case_type")
    if route["case_type"] == "mobile_native" and route["selected_executor"] != "appium":
        raise ValueError("mobile_native cases should route to appium")
    if route["decision"] != "routed":
        raise ValueError("executor_route_decision should be routed in the happy path example")

    if appium_request["case_id"] != route["case_id"]:
        raise ValueError("appium_run_request.case_id does not match route decision")
    if appium_result["run_id"] != appium_request["run_id"]:
        raise ValueError("appium_run_result.run_id does not match request")
    if appium_result["case_id"] != appium_request["case_id"]:
        raise ValueError("appium_run_result.case_id does not match request")

    if unit_result["run_id"] != unit_request["run_id"]:
        raise ValueError("unit_runner_result.run_id does not match request")
    if unit_result["case_id"] != unit_request["case_id"]:
        raise ValueError("unit_runner_result.case_id does not match request")
    if unit_request["coverage_required"] and "coverage_report" not in unit_result:
        raise ValueError("unit_runner_result should include coverage_report when coverage is required")

    if ci_cd["trigger"] == "pull_request" and not ci_cd["gates"]["block_on_failure"]:
        raise ValueError("pull_request CI gate should block on failure")
    if not ci_cd["gates"]["require_approval_for_high_risk"]:
        raise ValueError("CI/CD integration should require approval for high-risk cases")
    if not ci_cd["reporting"]["status_check"]:
        raise ValueError("CI/CD integration should publish a status check")
    if not ci_cd.get("repository_id"):
        raise ValueError("CI/CD integration should declare a repository_id for status writeback")
    if not ci_cd.get("status_context"):
        raise ValueError("CI/CD integration should declare a status context for status writeback")


def main() -> None:
    """解析命令行参数并串联脚本主流程，异常时以非零退出码暴露给调用方。"""
    require_files(SCHEMA_FILES + list(EXAMPLE_SCHEMA_MAP.keys()) + REQUIRED_DOCS)
    validate_schema_json()
    validate_examples()
    validate_trace_ids()
    validate_phase2_chain()
    validate_phase3_chain()
    validate_phase4_chain()
    validate_phase5_chain()
    print("AI test platform docs, schemas, contracts, and examples validation passed")


if __name__ == "__main__":
    main()
