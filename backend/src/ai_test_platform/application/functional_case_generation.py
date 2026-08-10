"""Functional test case generation orchestration.

Generation prefers a configured OpenAI-compatible LLM and falls back to a
deterministic stub. The fallback keeps the product usable in local/dev
environments without silently dropping generated data.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_test_platform.application import result_analysis
from ai_test_platform.settings import Settings, is_configured_secret


PROJECT_ROOT = Path(__file__).resolve().parents[4]


@dataclass(frozen=True)
class FunctionalCaseSkillOutput:
    """Normalized contract returned to the service layer."""

    raw_output: dict[str, Any]
    requirements: list[dict[str, Any]]
    test_points: list[dict[str, Any]]
    test_cases: list[dict[str, Any]]
    coverage_matrix: list[dict[str, Any]]
    open_questions: list[dict[str, Any]]
    automation_candidates: list[dict[str, Any]]
    generation_mode: str
    llm_model: str | None


def generate_functional_case_skill_output(
    settings: Settings,
    source: dict[str, Any],
    *,
    max_cases: int,
    language: str,
    llm_model: str | None = None,
) -> FunctionalCaseSkillOutput:
    """根据需求源内容选择 LLM 或确定性兜底生成功能用例 Skill 输出，并统一规范化为服务层契约。"""
    config = resolve_functional_case_generation_llm_config(settings, llm_model=llm_model)
    if config is not None:
        # LLM mode uses local Agent/Skill files as methodology input, while the
        # service contract still requires strict JSON for persistence.
        raw_output = _call_functional_case_llm(
            config,
            source,
            agent_path=settings.testcase_agent_path,
            skill_path=settings.testcase_skill_path,
            max_cases=max_cases,
            language=language,
        )
        generation_mode = config.source
        model = config.model
    else:
        # Deterministic mode is intentionally explicit so runtime status can
        # tell users when generated cases came from the local fallback.
        raw_output = _build_deterministic_output(source, max_cases=max_cases)
        generation_mode = "deterministic_stub"
        model = None

    normalized = _normalize_skill_output(raw_output, source)
    return FunctionalCaseSkillOutput(
        raw_output=normalized,
        requirements=_dict_list(normalized.get("requirements")),
        test_points=_dict_list(normalized.get("test_points")),
        test_cases=_dict_list(normalized.get("test_cases"))[:max_cases],
        coverage_matrix=_dict_list(normalized.get("coverage_matrix")),
        open_questions=_dict_list(normalized.get("open_questions")),
        automation_candidates=_dict_list(normalized.get("automation_candidates")),
        generation_mode=generation_mode,
        llm_model=model,
    )


def resolve_functional_case_generation_llm_config(
    settings: Settings | None,
    *,
    llm_model: str | None = None,
) -> result_analysis.OpenAICompatibleLLMConfig | None:
    """从用例专用配置和 Hercules 复用配置中选择可用 LLM；缺少密钥时返回 None 触发兜底生成。"""
    if settings is None:
        return None

    if is_configured_secret(settings.testcase_llm_api_key):
        model = llm_model or settings.testcase_llm_model
        if settings.testcase_llm_base_url and model:
            return result_analysis.OpenAICompatibleLLMConfig(
                base_url=settings.testcase_llm_base_url,
                api_key=settings.testcase_llm_api_key,
                model=model,
                temperature=settings.testcase_llm_temperature,
                timeout_seconds=settings.testcase_llm_timeout_seconds,
                source="deepseek",
            )

    if is_configured_secret(settings.hercules_llm_model_api_key):
        model = llm_model or settings.hercules_llm_model or settings.testcase_llm_model
        base_url = settings.hercules_llm_model_base_url or settings.testcase_llm_base_url
        if not base_url or not model:
            return None
        temperature = (
            settings.hercules_llm_temperature
            if settings.hercules_llm_temperature is not None
            else settings.testcase_llm_temperature
        )
        return result_analysis.OpenAICompatibleLLMConfig(
            base_url=base_url,
            api_key=settings.hercules_llm_model_api_key,
            model=model,
            temperature=temperature,
            timeout_seconds=settings.testcase_llm_timeout_seconds,
            source="hercules_llm",
        )

    return None


def _call_functional_case_llm(
    config: result_analysis.OpenAICompatibleLLMConfig,
    source: dict[str, Any],
    *,
    agent_path: str,
    skill_path: str,
    max_cases: int,
    language: str,
) -> dict[str, Any]:
    """按 OpenAI 兼容协议调用用例生成模型，携带本地 Agent/Skill 方法论并要求返回严格 JSON。"""
    messages = [
        {
            "role": "system",
            "content": _build_system_prompt(agent_path=agent_path, skill_path=skill_path),
        },
        {
            "role": "user",
            "content": _build_user_prompt(source, max_cases=max_cases, language=language),
        },
    ]
    return result_analysis.call_openai_compatible_chat_completion_json(config, messages=messages)


def _build_system_prompt(*, agent_path: str, skill_path: str) -> str:
    """把本地 Agent、Skill 和平台 JSON 契约合成系统提示词，约束模型输出结构和质量门槛。"""
    agent_text = _read_skill_text(agent_path)
    skill_text = _read_skill_text(skill_path)
    # Keep schema and quality constraints in the system prompt so generated
    # data can be normalized without a second model call.
    return "\n".join(
        [
            "You are the testcase generation adapter for an AI test platform.",
            "Follow the local Agent and Skill instructions below, but output machine-readable JSON only.",
            "The JSON must match schemas/function_case_skill_output.schema.json.",
            "Do not include markdown fences or explanations.",
            "",
            "Required top-level keys:",
            "source_id, source_type, requirements, test_points, test_cases, coverage_matrix, open_questions, automation_candidates, quality_gate.",
            "",
            "Each test_cases item must match schemas/test_case.schema.json and include case_id, requirement_id, test_point_id, title, type, priority, preconditions, steps, expected_results, automation_candidate, review_status.",
            "Each requirements item should preserve requirement_id, title, description, source_reference when available, and acceptance criteria or business rules when the source provides them.",
            "Each test_points item should preserve test_point_id, requirement_id, title, method or design_method, risk or risk_level, and source_reference when available.",
            "Each open_questions item should include question, impact, recommendation, evidence_type, evidence_location, related_requirement_id, related_test_point_id, and related_case_id when available.",
            "quality_gate must include verdict, reasons, blocking_items, and next_actions. Verdict must be PASS, NEEDS WORK, BLOCKED, or NOT READY.",
            "Aim to cover the happy path, negative path, and boundary or edge cases when the source supports them.",
            "Expected results must be concrete observable data, state, message, API response, or UI change. Do not use generic placeholders such as business result matches the requirement.",
            "Prefer one expected result per major step, and keep steps and expected_results aligned enough for review.",
            "Avoid duplicate flows; prefer distinct risks, states, and validation scenarios.",
            "Use the Agent as the role, workflow, and quality gate.",
            "Use the Skill as the detailed testing methodology and coverage rules.",
            "",
            "Local Agent.md:",
            agent_text,
            "",
            "Local Skill.md:",
            skill_text,
        ]
    )


def _build_user_prompt(source: dict[str, Any], *, max_cases: int, language: str) -> str:
    """把需求源压缩成模型输入，限定生成语言、数量、稳定 ID 和来源引用保留要求。"""
    compact_source = {
        "source_id": source.get("source_id"),
        "source_type": source.get("source_type"),
        "title": source.get("title"),
        "content_text": source.get("content_text") or "",
        "file_refs": source.get("file_refs") or [],
        "metadata": source.get("metadata") or {},
    }
    return "\n".join(
        [
            f"Generate functional test cases in {language}.",
            f"Generate at most {max_cases} test cases.",
            "Use stable IDs with prefixes REQ-, TP-, and TC-.",
            "Preserve open questions when the requirement is ambiguous.",
            "Preserve source/page/section references from file_refs or metadata when available.",
            "Prefer business-level functional cases; do not bind cases to a concrete executor.",
            "",
            "Requirement source JSON:",
            json.dumps(compact_source, ensure_ascii=False, indent=2),
        ]
    )


def _read_skill_text(skill_path: str) -> str:
    """读取本地 Agent/Skill 文件；缺失时返回可被提示词消费的降级说明。"""
    path = Path(skill_path).expanduser()
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    if not path.exists():
        return f"Skill file not found at {path}. Use the default function-case output contract."
    return path.read_text(encoding="utf-8", errors="ignore")


def _build_deterministic_output(source: dict[str, Any], *, max_cases: int) -> dict[str, Any]:
    """在未配置 LLM 时按需求类型生成主流程、异常、边界和通用检查用例的兜底输出。"""
    source_id = str(source.get("source_id") or "SRC-GENERATED")
    suffix = _safe_id_suffix(source_id)
    requirement_id = f"REQ-{suffix}-001"
    title = str(source.get("title") or "需求主流程")
    source_type = _skill_source_type(str(source.get("source_type") or "prd"))
    case_type = "api" if source_type == "api_doc" else "ui"
    content_text = str(source.get("content_text") or "")
    blueprints = _deterministic_case_blueprints(case_type=case_type, content_text=content_text)
    if len(blueprints) < max_cases:
        blueprints = [*blueprints, *_deterministic_cross_cutting_blueprints(case_type=case_type, content_text=content_text)]
    if len(blueprints) < max_cases:
        blueprints = _repeat_deterministic_blueprints(blueprints, max_cases)
    selected_blueprints = blueprints[:max_cases]
    test_cases: list[dict[str, Any]] = []
    test_points: list[dict[str, Any]] = []
    coverage_matrix: list[dict[str, Any]] = []
    open_questions: list[dict[str, Any]] = []
    automation_candidates: list[dict[str, Any]] = []

    for index, blueprint in enumerate(selected_blueprints, start=1):
        test_point_id = f"TP-{suffix}-{index:03d}"
        case_id = f"TC-{suffix}-{index:03d}"
        automation_level = "api" if case_type == "api" else "e2e"
        executor_hint = "api_direct" if case_type == "api" else "auto_route"
        test_points.append(
            {
                "test_point_id": test_point_id,
                "requirement_id": requirement_id,
                "title": blueprint["title_suffix"],
                "risk": blueprint["risk_level"],
            }
        )
        test_cases.append(
            {
                "case_id": case_id,
                "version": 1,
                "requirement_id": requirement_id,
                "test_point_id": test_point_id,
                "title": f"{title} - {blueprint['title_suffix']}",
                "description": blueprint["description"],
                "type": case_type,
                "method": "blackbox",
                "priority": blueprint["priority"],
                "automation_level": automation_level,
                "automation_candidate": True,
                "executor_hint": executor_hint,
                "preconditions": blueprint["preconditions"],
                "steps": blueprint["steps"],
                "expected_results": blueprint["expected_results"],
                "data_requirements": [],
                "environment_requirements": [],
                "assertions": [
                    {
                        "assertion_id": f"AS-{suffix}-{index:03d}",
                        "assertion_type": "llm_judge",
                        "target": "agent",
                        "expected": {"business_outcome": blueprint["assertion_outcome"]},
                        "required_evidence": ["junit_xml"],
                    }
                ],
                "risk_level": blueprint["risk_level"],
                "risk_flags": blueprint["risk_flags"],
                "review_status": "generated",
                "tags": ["generated", source_type, blueprint["subject"], blueprint["tag"]],
            }
        )
        coverage_matrix.append(
            {
                "requirement_id": requirement_id,
                "test_point_id": test_point_id,
                "case_id": case_id,
                "coverage_status": "covered",
            }
        )
        open_questions.append(
            {
                "question_id": f"Q-{suffix}-{index:03d}",
                "question": blueprint["question"],
                "impact": blueprint["impact"],
                "related_case_id": case_id,
            }
        )
        automation_candidates.append(
            {
                "case_id": case_id,
                "recommendation": blueprint["recommendation"],
                "automation_level": automation_level,
                "reason": blueprint["automation_reason"],
            }
        )
    return {
        "source_id": source_id,
        "source_type": source_type,
        "requirements": [
            {
                "requirement_id": requirement_id,
                "title": title,
                "description": str(source.get("content_text") or "")[:1000],
            }
        ],
        "test_points": test_points,
        "test_cases": test_cases,
        "coverage_matrix": coverage_matrix,
        "open_questions": open_questions,
        "automation_candidates": automation_candidates,
        "quality_gate": _build_quality_gate(
            requirements=[{"requirement_id": requirement_id}],
            test_points=test_points,
            test_cases=test_cases,
            open_questions=open_questions,
        ),
    }


def _deterministic_case_blueprints(*, case_type: str, content_text: str) -> list[dict[str, Any]]:
    """根据 UI/API 类型和需求文本挑选基础测试蓝图，覆盖主路径、失败路径和边界路径。"""
    subject = _deterministic_subject(content_text)

    def surface(ui_text: str, api_text: str) -> str:
        """判断需求文本是否命中特定业务表面，用于选择兜底测试蓝图。"""
        return api_text if case_type == "api" else ui_text

    if subject == "approval":
        return [
            _deterministic_blueprint(
                subject=subject,
                tag="happy_path",
                title_suffix=surface("有权限审核成功", "有权限审批成功"),
                description=_deterministic_stub_description("主流程"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在待审核记录", "存在待审批记录"),
                ],
                steps=[
                    surface("打开审核页面", "调用审核接口"),
                    surface("选择待审核记录并执行通过或拒绝", "传入待审核记录和审批结果"),
                    surface("提交审核并检查状态变化", "发送请求并检查状态变化"),
                ],
                expected_results=[
                    surface("记录状态按预期流转", "记录状态按预期流转"),
                    surface("结果被正确回写", "结果被正确回写"),
                ],
                priority="P1",
                risk_level="medium",
                risk_flags=["write_data"],
                recommendation="recommended",
                automation_reason="状态流转清晰，适合在受控环境中自动化。",
                question=surface("是否有标准的状态流转和审核结果回写规则？", "是否有标准的状态流转和审批结果回写规则？"),
                impact="影响状态机和结果回写一致性。",
                assertion_outcome=surface("有权限账号可以完成审核并回写状态", "有权限请求可以完成审批并回写状态"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="negative_path",
                title_suffix=surface("无权限操作被拒绝", "无权限请求被拒绝"),
                description=_deterministic_stub_description("异常"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在无权限账号或无效凭证", "存在无权限角色或无效凭证"),
                ],
                steps=[
                    surface("尝试使用无权限账号操作审核", "尝试使用无权限角色调用接口"),
                    surface("提交审核请求", "提交审批请求"),
                    surface("检查拒绝响应", "检查拒绝响应"),
                ],
                expected_results=[
                    surface("系统拒绝无权限操作", "系统拒绝无权限请求"),
                    surface("记录状态保持不变", "记录状态保持不变"),
                ],
                priority="P1",
                risk_level="high",
                risk_flags=["write_data"],
                recommendation="conditional",
                automation_reason="需要明确权限矩阵和拒绝响应，适合条件自动化。",
                question=surface("无权限角色应返回什么错误码或提示？", "无权限角色应返回什么错误码或提示？"),
                impact="影响权限校验和审计一致性。",
                assertion_outcome=surface("无权限操作被拒绝且状态不变", "无权限请求被拒绝且状态不变"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="boundary_path",
                title_suffix=surface("已处理状态不允许重复操作", "已处理状态不允许重复请求"),
                description=_deterministic_stub_description("边界"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在已审批或已驳回记录", "存在已处理状态记录"),
                ],
                steps=[
                    surface("再次打开已处理记录", "再次调用已处理记录接口"),
                    surface("重复提交审核操作", "重复提交审批请求"),
                    surface("检查状态机拦截", "检查状态机拦截"),
                ],
                expected_results=[
                    surface("重复操作被正确拦截", "重复请求被正确拦截"),
                    surface("记录状态不会被重复修改", "记录状态不会被重复修改"),
                ],
                priority="P2",
                risk_level="high",
                risk_flags=["write_data"],
                recommendation="conditional",
                automation_reason="重复操作依赖状态机约束，适合条件自动化。",
                question=surface("已审批/已驳回状态是否允许重复操作？", "已审批/已驳回状态是否允许重复请求？"),
                impact="影响状态机完整性和审计追踪。",
                assertion_outcome=surface("已处理状态的重复操作被拦截", "已处理状态的重复请求被拦截"),
            ),
        ]

    if subject == "auth":
        return [
            _deterministic_blueprint(
                subject=subject,
                tag="happy_path",
                title_suffix=surface("正确凭证登录成功", "正确凭证鉴权成功"),
                description=_deterministic_stub_description("主流程"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在有效测试账号", "存在有效请求参数"),
                ],
                steps=[
                    surface("打开登录页", "调用登录接口"),
                    surface("输入正确账号和密码", "提交正确账号和密码"),
                    surface("点击登录按钮", "发送请求并检查成功响应"),
                ],
                expected_results=[
                    surface("页面跳转到首页", "接口返回成功响应并包含会话标识"),
                    surface("系统建立有效登录态", "后续请求可识别登录态"),
                ],
                priority="P1",
                risk_level="medium",
                risk_flags=["read_only"],
                recommendation="recommended",
                automation_reason="主流程稳定，适合冒烟自动化。",
                question=surface("是否有明确的登录后落点、会话保持和首页验收标准？", "是否有明确的成功响应字段和会话保持规则？"),
                impact="影响主流程冒烟和回归断言。",
                assertion_outcome=surface("登录成功并建立有效会话", "登录接口返回成功并建立有效会话"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="negative_path",
                title_suffix=surface("错误凭证登录失败", "错误凭证鉴权失败"),
                description=_deterministic_stub_description("异常"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在错误凭证或无效请求参数", "存在错误凭证或无效请求参数"),
                ],
                steps=[
                    surface("打开登录页", "调用登录接口"),
                    surface("输入错误账号或密码", "提交错误账号或密码"),
                    surface("点击登录按钮", "发送请求并检查拒绝响应"),
                ],
                expected_results=[
                    surface("页面保留在登录页并提示错误", "接口返回拒绝响应"),
                    surface("系统不会创建有效会话", "响应不包含可用登录态"),
                ],
                priority="P1",
                risk_level="high",
                risk_flags=["read_only"],
                recommendation="conditional",
                automation_reason="错误凭证和锁定策略需要明确错误码与提示文案。",
                question=surface("是否有统一的错误码、错误提示和锁定策略？", "是否有统一的错误码、错误提示和会话拒绝策略？"),
                impact="影响异常提示和安全校验。",
                assertion_outcome=surface("无效凭证被拒绝且不创建会话", "无效凭证请求被拒绝且不创建会话"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="boundary_path",
                title_suffix=surface("空密码或锁定账户拦截", "空值或锁定请求拦截"),
                description=_deterministic_stub_description("边界"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在空值、锁定账号或超限测试数据", "存在空值、锁定账号或超限请求样本"),
                ],
                steps=[
                    surface("打开登录页", "调用登录接口"),
                    surface("输入空密码、锁定账号或超限参数", "提交空密码、锁定账号或超限参数"),
                    surface("点击登录按钮", "发送请求并检查边界响应"),
                ],
                expected_results=[
                    surface("空值、锁定或超限场景被拦截", "空值、锁定或超限场景被拒绝"),
                    surface("不会创建有效会话", "不会返回有效会话标识"),
                ],
                priority="P2",
                risk_level="high",
                risk_flags=["read_only"],
                recommendation="conditional",
                automation_reason="需要补充边界账号状态和异常提示规则。",
                question=surface("是否需要补充验证码、多因子或边界账号状态规则？", "是否需要补充验证码、多因子或边界请求状态规则？"),
                impact="影响边界行为和账号状态处理。",
                assertion_outcome=surface("空值或锁定账户请求被拦截且不会创建会话", "空值或锁定请求被拦截且不会创建会话"),
            ),
        ]

    if subject == "query":
        return [
            _deterministic_blueprint(
                subject=subject,
                tag="happy_path",
                title_suffix=surface("条件查询返回目标结果", "条件查询接口返回目标结果"),
                description=_deterministic_stub_description("主流程"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在可查询的测试数据", "存在可查询的测试数据"),
                ],
                steps=[
                    surface("打开查询页面", "调用查询接口"),
                    surface("输入有效筛选条件", "传入有效筛选条件"),
                    surface("提交查询并检查结果", "发送请求并检查结果"),
                ],
                expected_results=[
                    surface("返回目标结果", "返回目标结果"),
                    surface("结果与筛选条件匹配", "结果与筛选条件匹配"),
                ],
                priority="P2",
                risk_level="medium",
                risk_flags=["read_only"],
                recommendation="recommended",
                automation_reason="查询主流程稳定，适合回归自动化。",
                question=surface("是否有默认排序、分页和查询字段的固定规则？", "是否有默认排序、分页和查询字段的固定规则？"),
                impact="影响主流程回归和结果一致性。",
                assertion_outcome=surface("查询返回目标结果且结果集符合筛选条件", "查询接口返回目标结果且结果集符合筛选条件"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="negative_path",
                title_suffix=surface("无结果查询返回空态", "无结果查询接口返回空态"),
                description=_deterministic_stub_description("异常"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在无匹配条件或异常筛选数据", "存在无匹配条件或异常筛选参数"),
                ],
                steps=[
                    surface("打开查询页面", "调用查询接口"),
                    surface("输入无匹配条件", "传入无匹配条件"),
                    surface("提交查询并检查空态", "发送请求并检查空态响应"),
                ],
                expected_results=[
                    surface("页面显示空态且不报错", "接口返回空结果或空态响应"),
                    surface("用户能区分无结果与系统异常", "调用方能区分无结果与系统异常"),
                ],
                priority="P2",
                risk_level="medium",
                risk_flags=["read_only"],
                recommendation="conditional",
                automation_reason="无结果分支需要明确空态文案和响应结构。",
                question=surface("无匹配数据时的空态和提示文案是否固定？", "无匹配数据时的空态和响应结构是否固定？"),
                impact="影响空态、容错和用户理解。",
                assertion_outcome=surface("无匹配条件返回空态且不报错", "无匹配条件返回空态且不报错"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="boundary_path",
                title_suffix=surface("分页边界处理", "分页边界或非法参数处理"),
                description=_deterministic_stub_description("边界"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在足够多的数据或边界参数样本", "存在足够多的数据或边界参数样本"),
                ],
                steps=[
                    surface("打开查询页面", "调用查询接口"),
                    surface("输入分页边界或非法筛选条件", "传入分页边界或非法筛选条件"),
                    surface("提交查询并检查分页结果", "发送请求并检查分页结果"),
                ],
                expected_results=[
                    surface("分页边界被正确处理", "分页边界被正确处理"),
                    surface("非法参数被拒绝或修正", "非法参数被拒绝或修正"),
                ],
                priority="P2",
                risk_level="medium",
                risk_flags=["read_only"],
                recommendation="conditional",
                automation_reason="分页和非法参数处理依赖明确的数据边界。",
                question=surface("分页上限、过滤条件和权限边界是否需要补充？", "分页上限、过滤条件和权限边界是否需要补充？"),
                impact="影响分页稳定性和结果一致性。",
                assertion_outcome=surface("分页边界和非法参数得到正确处理", "分页边界和非法参数得到正确处理"),
            ),
        ]

    if subject == "transaction":
        return [
            _deterministic_blueprint(
                subject=subject,
                tag="happy_path",
                title_suffix=surface("有效数据提交成功", "有效参数提交成功"),
                description=_deterministic_stub_description("主流程"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在有效业务数据", "存在有效请求参数"),
                ],
                steps=[
                    surface("打开提交页面", "调用提交接口"),
                    surface("填写有效业务数据", "传入有效业务参数"),
                    surface("提交并检查结果", "发送请求并检查成功响应"),
                ],
                expected_results=[
                    surface("业务操作成功并生成结果", "业务操作成功并返回结果"),
                    surface("数据状态按需求更新", "数据状态按需求更新"),
                ],
                priority="P1",
                risk_level="medium",
                risk_flags=["write_data"],
                recommendation="recommended",
                automation_reason="主流程清晰，适合回归自动化。",
                question=surface("是否有默认数据模板和幂等约束？", "是否有默认数据模板和幂等约束？"),
                impact="影响主流程回归和结果一致性。",
                assertion_outcome=surface("有效业务操作成功并生成预期结果", "有效请求成功并生成预期结果"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="negative_path",
                title_suffix=surface("必填或格式校验拦截", "必填或格式校验拦截"),
                description=_deterministic_stub_description("异常"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在缺失必填字段或非法格式样本", "存在缺失必填字段或非法格式样本"),
                ],
                steps=[
                    surface("打开提交页面", "调用提交接口"),
                    surface("删除必填字段或输入非法格式", "传入缺失必填字段或非法格式"),
                    surface("提交并检查校验结果", "发送请求并检查校验结果"),
                ],
                expected_results=[
                    surface("系统拦截并提示校验错误", "系统拦截并返回校验错误"),
                    surface("不会产生脏数据", "不会产生脏数据"),
                ],
                priority="P1",
                risk_level="high",
                risk_flags=["write_data"],
                recommendation="conditional",
                automation_reason="校验分支需要明确字段规则和错误提示。",
                question=surface("是否有必填字段、长度和格式校验的具体规则？", "是否有必填字段、长度和格式校验的具体规则？"),
                impact="影响异常提示、数据质量和安全校验。",
                assertion_outcome=surface("无效请求被校验拦截且不产生数据", "无效请求被校验拦截且不产生数据"),
            ),
            _deterministic_blueprint(
                subject=subject,
                tag="boundary_path",
                title_suffix=surface("重复提交或边界数据处理", "重复请求或边界参数处理"),
                description=_deterministic_stub_description("边界"),
                preconditions=[
                    surface("测试环境可访问", "目标接口可访问"),
                    surface("存在重复提交或边界数据样本", "存在重复提交或边界参数样本"),
                ],
                steps=[
                    surface("打开提交页面", "调用提交接口"),
                    surface("提交重复请求或边界数据", "传入重复请求或边界数据"),
                    surface("检查幂等性或边界处理", "检查幂等性或边界处理"),
                ],
                expected_results=[
                    surface("重复提交被正确处理", "重复请求被正确处理"),
                    surface("边界数据不会破坏系统状态", "边界数据不会破坏系统状态"),
                ],
                priority="P2",
                risk_level="high",
                risk_flags=["write_data"],
                recommendation="conditional",
                automation_reason="幂等性和边界数据依赖明确的业务约束。",
                question=surface("是否存在重复提交、超大输入或回滚约束？", "是否存在重复提交、超大输入或回滚约束？"),
                impact="影响幂等性和数据一致性。",
                assertion_outcome=surface("重复提交或边界数据得到正确处理", "重复请求或边界参数得到正确处理"),
            ),
        ]

    return [
        _deterministic_blueprint(
            subject=subject,
            tag="happy_path",
            title_suffix=surface("主流程验证", "主流程验证"),
            description=_deterministic_stub_description("主流程"),
            preconditions=[
                surface("测试环境可访问", "目标接口可访问"),
                surface("存在可用测试数据", "存在可用请求参数"),
            ],
            steps=[
                surface("打开目标页面", "调用目标接口"),
                surface("执行核心业务操作", "传入有效业务参数"),
                surface("检查主结果", "检查成功响应"),
            ],
            expected_results=[
                surface("核心业务结果符合需求", "核心业务结果符合需求"),
                surface("系统状态按需求更新", "系统状态按需求更新"),
            ],
            priority="P1",
            risk_level="medium",
            risk_flags=["read_only"],
            recommendation="recommended",
            automation_reason="主流程稳定，适合冒烟自动化。",
            question=surface("是否有更具体的主流程验收标准？", "是否有更具体的主流程验收标准？"),
            impact="影响主流程冒烟和回归断言。",
            assertion_outcome=surface("核心业务结果符合需求", "核心业务结果符合需求"),
        ),
        _deterministic_blueprint(
            subject=subject,
            tag="negative_path",
            title_suffix=surface("异常输入校验", "异常输入校验"),
            description=_deterministic_stub_description("异常"),
            preconditions=[
                surface("测试环境可访问", "目标接口可访问"),
                surface("存在异常输入或缺失前置条件", "存在异常输入或缺失前置条件"),
            ],
            steps=[
                surface("输入异常数据或缺失条件", "传入异常数据或缺失条件"),
                surface("执行操作并检查拦截", "发送请求并检查拦截"),
                surface("确认错误提示或拒绝响应", "确认错误提示或拒绝响应"),
            ],
            expected_results=[
                surface("系统拦截异常输入并给出提示", "系统拦截异常输入并给出提示"),
                surface("不会产生未定义状态", "不会产生未定义状态"),
            ],
            priority="P2",
            risk_level="medium",
            risk_flags=["read_only"],
            recommendation="conditional",
            automation_reason="异常分支需要明确错误提示和边界输入。",
            question=surface("是否有明确的异常输入/错误提示约束？", "是否有明确的异常输入/错误提示约束？"),
            impact="影响异常提示和容错质量。",
            assertion_outcome=surface("异常输入被正确拦截且不产生副作用", "异常输入被正确拦截且不产生副作用"),
        ),
        _deterministic_blueprint(
            subject=subject,
            tag="boundary_path",
            title_suffix=surface("边界值和空态处理", "边界值和空态处理"),
            description=_deterministic_stub_description("边界"),
            preconditions=[
                surface("测试环境可访问", "目标接口可访问"),
                surface("存在空值、极值或空态样本", "存在空值、极值或空态样本"),
            ],
            steps=[
                surface("输入空值、极值或空态样本", "传入空值、极值或空态样本"),
                surface("执行操作并检查边界处理", "发送请求并检查边界处理"),
                surface("确认系统状态保持一致", "确认系统状态保持一致"),
            ],
            expected_results=[
                surface("边界值和空态被正确处理", "边界值和空态被正确处理"),
                surface("系统状态保持一致", "系统状态保持一致"),
            ],
            priority="P2",
            risk_level="medium",
            risk_flags=["read_only"],
            recommendation="conditional",
            automation_reason="边界值和空态依赖明确的数据边界。",
            question=surface("是否有边界值、空态或权限矩阵要求？", "是否有边界值、空态或权限矩阵要求？"),
            impact="影响边界行为和稳定性。",
            assertion_outcome=surface("边界值和空态处理符合需求", "边界值和空态处理符合需求"),
        ),
    ]


def _deterministic_blueprint(
    *,
    subject: str,
    tag: str,
    title_suffix: str,
    description: str,
    preconditions: list[str],
    steps: list[str],
    expected_results: list[str],
    priority: str,
    risk_level: str,
    risk_flags: list[str],
    recommendation: str,
    automation_reason: str,
    question: str,
    impact: str,
    assertion_outcome: str,
) -> dict[str, Any]:
    """把测试点标题、风险、步骤和预期结果收敛成兜底生成器可复用的蓝图字典。"""
    return {
        "subject": subject,
        "tag": tag,
        "title_suffix": title_suffix,
        "description": description,
        "preconditions": preconditions,
        "steps": steps,
        "expected_results": expected_results,
        "priority": priority,
        "risk_level": risk_level,
        "risk_flags": risk_flags,
        "recommendation": recommendation,
        "automation_reason": automation_reason,
        "question": question,
        "impact": impact,
        "assertion_outcome": assertion_outcome,
    }


def _deterministic_cross_cutting_blueprints(*, case_type: str, content_text: str) -> list[dict[str, Any]]:
    """补充权限、审计、安全和数据质量等横向测试蓝图，避免本地兜底只生成主流程。"""
    subject = _deterministic_subject(content_text)
    is_write_flow = subject in {"approval", "transaction"}

    def surface(ui_text: str, api_text: str) -> str:
        """判断需求文本是否命中特定业务表面，用于选择兜底测试蓝图。"""
        return api_text if case_type == "api" else ui_text

    side_effect_flags = ["write_data"] if is_write_flow else ["read_only"]
    return [
        _deterministic_blueprint(
            subject=subject,
            tag="permission_path",
            title_suffix=surface("权限边界验证", "权限边界接口验证"),
            description=_deterministic_stub_description("权限"),
            preconditions=[
                surface("测试环境可访问", "目标接口可访问"),
                surface("存在不同角色或权限级别账号", "存在不同角色或权限级别凭证"),
            ],
            steps=[
                surface("分别使用有权限和无权限账号进入目标功能", "分别使用有权限和无权限凭证调用目标接口"),
                surface("执行同一业务动作", "提交同一业务请求"),
                surface("对比成功、拒绝和状态变化", "对比成功响应、拒绝响应和状态变化"),
            ],
            expected_results=[
                surface("有权限账号可完成操作", "有权限请求可完成操作"),
                surface("无权限账号被拒绝且不产生越权结果", "无权限请求被拒绝且不产生越权结果"),
            ],
            priority="P1",
            risk_level="high",
            risk_flags=side_effect_flags,
            recommendation="conditional",
            automation_reason="权限矩阵明确后适合自动化验证。",
            question=surface("是否有完整的角色权限矩阵和越权提示？", "是否有完整的角色权限矩阵和错误码？"),
            impact="影响访问控制和越权风险。",
            assertion_outcome=surface("权限边界被正确执行", "权限边界被正确执行"),
        ),
        _deterministic_blueprint(
            subject=subject,
            tag="audit_path",
            title_suffix=surface("关键操作审计记录", "关键请求审计记录"),
            description=_deterministic_stub_description("审计"),
            preconditions=[
                surface("审计日志或操作记录可查询", "审计日志或请求记录可查询"),
                surface("存在可追踪的测试用户", "存在可追踪的测试凭证"),
            ],
            steps=[
                surface("执行一次目标业务操作", "调用一次目标业务接口"),
                surface("查询对应审计记录", "查询对应审计记录"),
                surface("核对操作者、时间、对象和结果", "核对调用方、时间、对象和结果"),
            ],
            expected_results=[
                surface("审计记录完整且与业务结果一致", "审计记录完整且与接口结果一致"),
                surface("敏感字段按规则脱敏", "敏感字段按规则脱敏"),
            ],
            priority="P2",
            risk_level="medium",
            risk_flags=["read_only"],
            recommendation="conditional",
            automation_reason="审计查询接口稳定后可自动化校验。",
            question=surface("审计记录字段、保留时间和脱敏规则是否明确？", "审计记录字段、保留时间和脱敏规则是否明确？"),
            impact="影响合规、追踪和问题定位。",
            assertion_outcome=surface("关键操作产生完整审计记录", "关键请求产生完整审计记录"),
        ),
        _deterministic_blueprint(
            subject=subject,
            tag="idempotency_path",
            title_suffix=surface("重复提交幂等处理", "重复请求幂等处理"),
            description=_deterministic_stub_description("幂等"),
            preconditions=[
                surface("测试环境可访问", "目标接口可访问"),
                surface("存在可重复触发的业务样本", "存在可重复触发的请求样本"),
            ],
            steps=[
                surface("连续两次提交同一业务操作", "连续两次发送同一请求"),
                surface("检查第二次处理结果", "检查第二次响应结果"),
                surface("核对最终数据状态", "核对最终数据状态"),
            ],
            expected_results=[
                surface("重复提交不会造成重复副作用", "重复请求不会造成重复副作用"),
                surface("最终状态保持一致且可解释", "最终状态保持一致且可解释"),
            ],
            priority="P2",
            risk_level="high" if is_write_flow else "medium",
            risk_flags=side_effect_flags,
            recommendation="conditional",
            automation_reason="需要稳定的幂等键、状态样本或去重规则。",
            question=surface("重复提交是否有幂等键或去重窗口？", "重复请求是否有幂等键或去重窗口？"),
            impact="影响数据一致性和重复处理风险。",
            assertion_outcome=surface("重复操作不会产生重复副作用", "重复请求不会产生重复副作用"),
        ),
        _deterministic_blueprint(
            subject=subject,
            tag="concurrency_path",
            title_suffix=surface("并发操作一致性", "并发请求一致性"),
            description=_deterministic_stub_description("并发"),
            preconditions=[
                surface("存在可并发处理的测试数据", "存在可并发处理的测试数据"),
                surface("测试环境允许受控并发验证", "测试环境允许受控并发验证"),
            ],
            steps=[
                surface("同时发起多个相同或相关操作", "同时发起多个相同或相关请求"),
                surface("等待所有操作完成", "等待所有请求完成"),
                surface("检查最终状态和错误处理", "检查最终状态和错误处理"),
            ],
            expected_results=[
                surface("系统保持一致状态", "系统保持一致状态"),
                surface("冲突请求有明确处理结果", "冲突请求有明确处理结果"),
            ],
            priority="P2",
            risk_level="high",
            risk_flags=side_effect_flags,
            recommendation="conditional",
            automation_reason="并发场景需要隔离数据和可重复执行环境。",
            question=surface("是否有并发冲突、锁定和重试策略？", "是否有并发冲突、锁定和重试策略？"),
            impact="影响一致性、锁竞争和重试行为。",
            assertion_outcome=surface("并发操作后系统状态一致", "并发请求后系统状态一致"),
        ),
        _deterministic_blueprint(
            subject=subject,
            tag="data_privacy_path",
            title_suffix=surface("敏感数据展示脱敏", "敏感数据响应脱敏"),
            description=_deterministic_stub_description("隐私"),
            preconditions=[
                surface("存在包含敏感字段的测试数据", "存在包含敏感字段的响应样本"),
                surface("脱敏规则已配置", "脱敏规则已配置"),
            ],
            steps=[
                surface("查看包含敏感字段的页面或结果", "请求包含敏感字段的接口"),
                surface("检查展示字段和导出字段", "检查响应字段和日志字段"),
                surface("核对脱敏格式", "核对脱敏格式"),
            ],
            expected_results=[
                surface("敏感字段按规则脱敏展示", "敏感字段按规则脱敏返回"),
                surface("日志和证据中不暴露原始敏感值", "日志和证据中不暴露原始敏感值"),
            ],
            priority="P1",
            risk_level="high",
            risk_flags=["read_only"],
            recommendation="conditional",
            automation_reason="脱敏规则明确后适合做回归断言。",
            question=surface("敏感字段清单和脱敏格式是否明确？", "敏感字段清单和脱敏格式是否明确？"),
            impact="影响隐私合规和证据安全。",
            assertion_outcome=surface("敏感数据按规则脱敏", "敏感数据按规则脱敏"),
        ),
    ]


def _repeat_deterministic_blueprints(blueprints: list[dict[str, Any]], max_cases: int) -> list[dict[str, Any]]:
    """当用户要求的用例数超过基础蓝图时，复制并标记扩展场景以保持数量稳定。"""
    if not blueprints:
        return blueprints
    expanded = list(blueprints)
    index = 1
    while len(expanded) < max_cases:
        source = blueprints[(index - 1) % len(blueprints)]
        clone = dict(source)
        clone["tag"] = f"{source['tag']}_variant_{index}"
        clone["title_suffix"] = f"{source['title_suffix']} - 变体{index}"
        clone["question"] = f"{source['question']}（变体{index}需要确认数据样本和验收口径）"
        expanded.append(clone)
        index += 1
    return expanded


def _deterministic_stub_description(purpose: str) -> str:
    """从需求正文提取兜底生成说明，让本地生成结果保留可读的需求摘要。"""
    return (
        f"本地 deterministic stub 自动生成的{purpose}基线用例。"
        "配置 TESTCASE_LLM_API_KEY 或 HERCULES_LLM_MODEL_API_KEY 后可使用 LLM 扩展更多场景。"
    )


def _deterministic_subject(content_text: str) -> str:
    """从需求标题或正文提炼测试主题，供兜底用例标题和步骤复用。"""
    text = content_text.lower()
    if any(term in text for term in ("审核", "审批", "approve", "approval", "reject", "驳回", "状态流转")):
        return "approval"
    if any(term in text for term in ("登录", "login", "账号", "账户", "密码", "认证", "鉴权", "auth", "token", "session")):
        return "auth"
    if any(term in text for term in ("查询", "查看", "搜索", "列表", "详情", "筛选", "分页", "query", "search", "list", "detail", "filter")):
        return "query"
    if any(term in text for term in ("创建", "新增", "提交", "保存", "修改", "更新", "注册", "下单", "支付", "上传", "导入", "发布", "create", "save", "submit", "update", "upload", "import", "order", "pay")):
        return "transaction"
    return "generic"


def _normalize_skill_output(raw: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    """规范化 LLM 或兜底输出的顶层字段，保证后续落库和导出读取统一结构。"""
    normalized = dict(raw)
    normalized["source_id"] = str(normalized.get("source_id") or source.get("source_id"))
    normalized["source_type"] = _skill_source_type(str(normalized.get("source_type") or source.get("source_type") or "prd"))
    normalized["requirements"] = _dict_list(normalized.get("requirements"))
    normalized["test_points"] = _dict_list(normalized.get("test_points"))
    normalized["test_cases"] = _dict_list(normalized.get("test_cases"))
    normalized["coverage_matrix"] = _dict_list(normalized.get("coverage_matrix"))
    normalized["open_questions"] = _dict_list(normalized.get("open_questions"))
    normalized["automation_candidates"] = _dict_list(normalized.get("automation_candidates"))
    document_normalization = _document_normalization_from_source(source)
    normalized["image_index"] = _dict_list(normalized.get("image_index")) or _dict_list(document_normalization.get("image_index"))
    normalized["metric_definitions"] = _dict_list(normalized.get("metric_definitions")) or _dict_list(document_normalization.get("metric_definitions"))
    normalized["source_references"] = _dict_list(normalized.get("source_references")) or _dict_list(document_normalization.get("source_references"))
    normalized["quality_gate"] = _normalize_quality_gate(normalized)
    return normalized


def _document_normalization_from_source(source: dict[str, Any]) -> dict[str, Any]:
    """从需求源 metadata 中提取文档归一化结果，供生成输出保留图片、OCR 和指标证据。"""
    metadata = source.get("metadata")
    if not isinstance(metadata, dict):
        return {}
    document_normalization = metadata.get("document_normalization")
    return document_normalization if isinstance(document_normalization, dict) else {}


def _normalize_quality_gate(output: dict[str, Any]) -> dict[str, Any]:
    """整理模型返回的质量门，缺失字段时补齐结论、原因、阻断项和下一步。"""
    quality_gate = output.get("quality_gate")
    if isinstance(quality_gate, dict):
        verdict = _quality_gate_verdict(quality_gate.get("verdict"))
        return {
            "verdict": verdict,
            "reasons": _string_list(quality_gate.get("reasons")),
            "blocking_items": _string_list(quality_gate.get("blocking_items")),
            "next_actions": _string_list(quality_gate.get("next_actions")),
        }
    return _build_quality_gate(
        requirements=_dict_list(output.get("requirements")),
        test_points=_dict_list(output.get("test_points")),
        test_cases=_dict_list(output.get("test_cases")),
        open_questions=_dict_list(output.get("open_questions")),
    )


def _build_quality_gate(
    *,
    requirements: list[dict[str, Any]],
    test_points: list[dict[str, Any]],
    test_cases: list[dict[str, Any]],
    open_questions: list[dict[str, Any]],
) -> dict[str, Any]:
    """根据需求源清晰度、覆盖数量和开放问题生成用例生成质量门。"""
    reasons: list[str] = []
    blocking_items: list[str] = []
    next_actions: list[str] = []
    if not requirements:
        blocking_items.append("未抽取到结构化需求")
    if not test_points:
        blocking_items.append("未生成测试点")
    if not test_cases:
        blocking_items.append("未生成可执行测试用例")
    if blocking_items:
        verdict = "BLOCKED"
        next_actions.append("补充需求材料后重新生成")
    elif open_questions:
        verdict = "NEEDS WORK"
        reasons.append("存在待确认项，需评审后再进入执行闭环")
        next_actions.append("确认待确认项并按需重新生成")
    else:
        verdict = "PASS"
        reasons.append("需求、测试点、用例和覆盖矩阵已生成")
        next_actions.append("进入用例评审或自动化候选筛选")
    return {
        "verdict": verdict,
        "reasons": reasons,
        "blocking_items": blocking_items,
        "next_actions": next_actions,
    }


def _quality_gate_verdict(value: Any) -> str:
    """把模型或兜底输出中的质量门结论限制在平台允许的枚举范围内。"""
    verdict = str(value or "").strip().upper().replace("-", " ")
    if verdict in {"PASS", "NEEDS WORK", "BLOCKED", "NOT READY"}:
        return verdict
    return "NEEDS WORK"


def _string_list(value: Any) -> list[str]:
    """把 None、字符串或列表统一转换为字符串列表，并过滤空值。"""
    if isinstance(value, list):
        return [str(item) for item in value if item is not None and str(item).strip()]
    if value is None:
        return []
    text = str(value).strip()
    return [text] if text else []


def _dict_list(value: Any) -> list[dict[str, Any]]:
    """从模型或 metadata 输入中筛出字典列表，过滤非法项。"""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _safe_id_suffix(value: str) -> str:
    """把外部来源 ID 转成稳定、安全的业务 ID 后缀，避免生成非法用例编号。"""
    upper = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").upper()
    if upper.startswith("SRC-"):
        upper = upper[4:]
    return upper or "GENERATED"


def _skill_source_type(value: str) -> str:
    """把平台需求源类型映射为 Skill 契约中的来源类型枚举。"""
    if value in {"prd", "api_doc", "prototype", "code", "mobile_requirement", "mixed"}:
        return value
    if value in {"requirement_doc", "user_story"}:
        return "prd"
    return "mixed"
