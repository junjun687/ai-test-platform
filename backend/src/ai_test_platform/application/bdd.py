from __future__ import annotations

from hashlib import sha256
from typing import Any

from ai_test_platform.infrastructure.db.models.test_case import DataBundle, EnvProfile, ExecutableSpec, FunctionalTestCase, TestCaseVersion


def _keyword(index: int, first: str, rest: str = "And") -> str:
    """封装应用服务层中的keyword辅助计算，统一空值、类型和返回结构。"""
    return first if index == 0 else rest


def render_feature(
    test_case: TestCaseVersion,
    env_profile: EnvProfile,
    data_bundles: list[DataBundle],
    *,
    language: str = "en",
    include_traceability_tags: bool = True,
) -> tuple[str, str]:
    """把Feature渲染成文本格式，供导出文件、报告或执行器消费。"""
    lines: list[str] = []
    if include_traceability_tags:
        lines.extend(
            [
                f"@case_id={test_case.case_id}",
                f"@requirement_id={test_case.requirement_id}",
                f"@test_point_id={test_case.test_point_id}",
                f"@priority={test_case.priority}",
                f"@type={test_case.type}",
                f"@executor={test_case.executor_hint}",
                f"@env={env_profile.env_id}",
                f"@language={language}",
            ]
        )
        lines.append("")

    lines.append(f"Feature: {test_case.title}")
    if test_case.description:
        lines.append(f"  # {test_case.description}")
    lines.append("")
    lines.append(f"  Scenario: {test_case.title}")

    for index, precondition in enumerate(test_case.preconditions_json):
        lines.append(f"    {_keyword(index, 'Given')} {precondition}")

    for index, step in enumerate(test_case.steps_json):
        lines.append(f"    {_keyword(index, 'When')} {step}")

    for index, expected in enumerate(test_case.expected_results_json):
        lines.append(f"    {_keyword(index, 'Then')} {expected}")

    if data_bundles:
        lines.append("")
        lines.append("  # Data bundles")
        for bundle in data_bundles:
            lines.append(f"  # - {bundle.data_bundle_id} ({bundle.data_type})")

    feature_text = "\n".join(lines).rstrip() + "\n"
    feature_hash = sha256(feature_text.encode("utf-8")).hexdigest()
    return feature_text, f"sha256:{feature_hash}"


def build_blockers(test_case: TestCaseVersion, strict_assertions: bool) -> list[str]:
    """根据当前记录和输入参数生成阻断项，供后续校验、导出、回写或执行使用。"""
    blockers: list[str] = []
    if strict_assertions and not test_case.assertions:
        blockers.append("strict_assertions_enabled_but_no_assertions_defined")
    if not test_case.expected_results_json:
        blockers.append("test_case_has_no_expected_results")
    return blockers


def build_warnings(test_case: TestCaseVersion, env_profile: EnvProfile, data_bundles: list[DataBundle]) -> list[str]:
    """根据当前记录和输入参数生成警告，供后续校验、导出、回写或执行使用。"""
    warnings: list[str] = []
    if test_case.risk_level in {"high", "critical"}:
        warnings.append("high_risk_case_requires_manual_review")
    if env_profile.allow_production:
        warnings.append("environment_allows_production_access")
    if not data_bundles:
        warnings.append("no_data_bundles_bound_to_compilation")
    return warnings


def render_executable_spec_feature(
    functional_case: FunctionalTestCase,
    executable_spec: ExecutableSpec,
    env_profile: EnvProfile,
    data_bundles: list[DataBundle],
    *,
    language: str = "en",
    include_traceability_tags: bool = True,
) -> tuple[str, str]:
    """把可执行规格 Feature渲染成文本格式，供导出文件、报告或执行器消费。"""
    lines: list[str] = []
    if include_traceability_tags:
        lines.extend(
            [
                f"@executable_spec_id={executable_spec.spec_id}",
                f"@functional_case_id={functional_case.functional_case_id}",
                f"@functional_case_version={functional_case.version}",
                f"@requirement_id={functional_case.requirement_id}",
                f"@test_point_id={functional_case.test_point_id}",
                f"@priority={functional_case.priority}",
                f"@channel={executable_spec.channel}",
                f"@executor={executable_spec.executor}",
                f"@env={env_profile.env_id}",
                f"@language={language}",
            ]
        )
        lines.append("")

    lines.append(f"Feature: {functional_case.title}")
    if functional_case.scenario:
        lines.append(f"  # {functional_case.scenario}")
    lines.append("")
    lines.append(f"  Scenario: {functional_case.title}")

    for index, precondition in enumerate(functional_case.preconditions_json):
        lines.append(f"    {_keyword(index, 'Given')} {precondition}")

    for index, step in enumerate(functional_case.business_steps_json):
        lines.append(f"    {_keyword(index, 'When')} {step}")

    for index, expected in enumerate(functional_case.expected_results_json):
        lines.append(f"    {_keyword(index, 'Then')} {expected}")

    if data_bundles:
        lines.append("")
        lines.append("  # Data bundles")
        for bundle in data_bundles:
            lines.append(f"  # - {bundle.data_bundle_id} ({bundle.data_type})")

    feature_text = "\n".join(lines).rstrip() + "\n"
    feature_hash = sha256(feature_text.encode("utf-8")).hexdigest()
    return feature_text, f"sha256:{feature_hash}"


def build_executable_spec_blockers(functional_case: FunctionalTestCase, strict_assertions: bool) -> list[str]:
    """根据当前记录和输入参数生成可执行规格阻断项，供后续校验、导出、回写或执行使用。"""
    blockers: list[str] = []
    if strict_assertions and not functional_case.assertions_json:
        blockers.append("strict_assertions_enabled_but_no_functional_assertions_defined")
    if not functional_case.expected_results_json:
        blockers.append("functional_case_has_no_expected_results")
    return blockers


def build_executable_spec_warnings(
    functional_case: FunctionalTestCase,
    executable_spec: ExecutableSpec,
    env_profile: EnvProfile,
    data_bundles: list[DataBundle],
) -> list[str]:
    """根据当前记录和输入参数生成可执行规格警告，供后续校验、导出、回写或执行使用。"""
    warnings: list[str] = []
    if functional_case.risk_level in {"high", "critical"}:
        warnings.append("high_risk_functional_case_requires_manual_review")
    if env_profile.allow_production:
        warnings.append("environment_allows_production_access")
    if not data_bundles:
        warnings.append("no_data_bundles_bound_to_compilation")
    if executable_spec.channel != env_profile.app_type and not (
        executable_spec.channel == "ui" and env_profile.app_type == "web"
    ):
        warnings.append("executable_spec_channel_differs_from_environment_app_type")
    return warnings
