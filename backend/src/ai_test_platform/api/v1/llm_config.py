from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ai_test_platform.api.auth import ActorContext, require_roles
from ai_test_platform.api.schemas import (
    LlmConfigRead,
    LlmConfigUpdate,
    LlmProviderConfigRead,
    ProjectTimeConfigRead,
)
from ai_test_platform.application.functional_case_generation import resolve_functional_case_generation_llm_config
from ai_test_platform.infrastructure.db.base import PROJECT_FIXED_NOW_ENV, _parse_project_fixed_now, utcnow
from ai_test_platform.infrastructure.runtime_env import default_secrets_env_path, write_secrets_env
from ai_test_platform.settings import Settings, is_configured_secret

router = APIRouter()


@router.get("", response_model=LlmConfigRead)
def get_llm_config(
    request: Request,
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead")),
) -> LlmConfigRead:
    """响应 GET /，读取指定LLM 配置并保持不存在时的 404 语义。"""
    return _read_config(_settings(request))


@router.put("", response_model=LlmConfigRead)
def update_llm_config(
    payload: LlmConfigUpdate,
    request: Request,
    _actor: ActorContext = Depends(require_roles("admin")),
) -> LlmConfigRead:
    """响应 PUT /，应用请求体中的变更并返回更新后的LLM 配置。"""
    settings = _settings(request)
    updates: dict[str, str | None] = {}

    if payload.testcase_llm is not None:
        testcase = payload.testcase_llm
        if testcase.base_url is not None:
            settings.testcase_llm_base_url = testcase.base_url
            updates["TESTCASE_LLM_BASE_URL"] = testcase.base_url
        if testcase.model is not None:
            settings.testcase_llm_model = testcase.model
            updates["TESTCASE_LLM_MODEL"] = testcase.model
        if testcase.temperature is not None:
            settings.testcase_llm_temperature = testcase.temperature
            updates["TESTCASE_LLM_TEMPERATURE"] = str(testcase.temperature)
        if testcase.timeout_seconds is not None:
            settings.testcase_llm_timeout_seconds = testcase.timeout_seconds
            updates["TESTCASE_LLM_TIMEOUT_SECONDS"] = str(testcase.timeout_seconds)
        if testcase.clear_api_key:
            settings.testcase_llm_api_key = None
            updates["TESTCASE_LLM_API_KEY"] = None
        elif testcase.api_key is not None:
            settings.testcase_llm_api_key = testcase.api_key
            updates["TESTCASE_LLM_API_KEY"] = testcase.api_key

    if payload.hercules_llm is not None:
        hercules = payload.hercules_llm
        if hercules.base_url is not None:
            settings.hercules_llm_model_base_url = hercules.base_url
            updates["HERCULES_LLM_MODEL_BASE_URL"] = hercules.base_url
        if hercules.model is not None:
            settings.hercules_llm_model = hercules.model
            updates["HERCULES_LLM_MODEL"] = hercules.model
        if hercules.api_type is not None:
            settings.hercules_llm_model_api_type = hercules.api_type
            updates["HERCULES_LLM_MODEL_API_TYPE"] = hercules.api_type
        if hercules.temperature is not None:
            settings.hercules_llm_temperature = hercules.temperature
            updates["HERCULES_LLM_TEMPERATURE"] = str(hercules.temperature)
        if hercules.clear_api_key:
            settings.hercules_llm_model_api_key = None
            updates["HERCULES_LLM_MODEL_API_KEY"] = None
        elif hercules.api_key is not None:
            settings.hercules_llm_model_api_key = hercules.api_key
            updates["HERCULES_LLM_MODEL_API_KEY"] = hercules.api_key

    if payload.testcase_agent_path is not None:
        settings.testcase_agent_path = payload.testcase_agent_path
        updates["TESTCASE_AGENT_PATH"] = payload.testcase_agent_path
    if payload.testcase_skill_path is not None:
        settings.testcase_skill_path = payload.testcase_skill_path
        updates["TESTCASE_SKILL_PATH"] = payload.testcase_skill_path

    if payload.clear_project_fixed_now:
        _apply_project_fixed_now(settings, None)
        updates[PROJECT_FIXED_NOW_ENV] = None
    elif payload.project_fixed_now is not None:
        fixed_now = payload.project_fixed_now.strip()
        _apply_project_fixed_now(settings, fixed_now or None)
        updates[PROJECT_FIXED_NOW_ENV] = fixed_now or None

    try:
        write_secrets_env(updates)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    return _read_config(settings)


def _settings(request: Request) -> Settings:
    """封装API 层中的settings辅助计算，统一空值、类型和返回结构。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="settings are not configured",
        )
    return settings


def _read_config(settings: Settings) -> LlmConfigRead:
    """读取配置内容并做空值、编码或格式兼容处理，供后续解析步骤使用。"""
    generation_config = resolve_functional_case_generation_llm_config(settings)
    generation_mode = generation_config.source if generation_config is not None else "deterministic_stub"
    return LlmConfigRead(
        secrets_env_path=str(default_secrets_env_path()),
        project_time=_read_project_time(settings),
        testcase_generation={
            "generation_mode": generation_mode,
            "base_url": generation_config.base_url if generation_config is not None else settings.testcase_llm_base_url,
            "model": generation_config.model if generation_config is not None else settings.testcase_llm_model,
            "api_key_configured": generation_config is not None,
            "agent_path": settings.testcase_agent_path,
            "skill_path": settings.testcase_skill_path,
        },
        testcase_llm=LlmProviderConfigRead(
            base_url=settings.testcase_llm_base_url,
            model=settings.testcase_llm_model,
            api_type="openai",
            temperature=settings.testcase_llm_temperature,
            timeout_seconds=settings.testcase_llm_timeout_seconds,
            api_key_configured=is_configured_secret(settings.testcase_llm_api_key),
        ),
        hercules_llm=LlmProviderConfigRead(
            base_url=settings.hercules_llm_model_base_url,
            model=settings.hercules_llm_model,
            api_type=settings.hercules_llm_model_api_type,
            temperature=settings.hercules_llm_temperature,
            timeout_seconds=None,
            api_key_configured=is_configured_secret(settings.hercules_llm_model_api_key),
        ),
    )


def _apply_project_fixed_now(settings: Settings, value: str | None) -> None:
    """把项目固定当前时间应用到目标记录、工作树或配置文件，并返回执行结果。"""
    if value is None:
        settings.project_fixed_now = None
        os.environ.pop(PROJECT_FIXED_NOW_ENV, None)
        return

    try:
        _parse_project_fixed_now(value)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    settings.project_fixed_now = value
    os.environ[PROJECT_FIXED_NOW_ENV] = value


def _read_project_time(settings: Settings) -> ProjectTimeConfigRead:
    """读取项目时间内容并做空值、编码或格式兼容处理，供后续解析步骤使用。"""
    fixed_now = settings.project_fixed_now or os.environ.get(PROJECT_FIXED_NOW_ENV)
    return ProjectTimeConfigRead(
        mode="fixed" if fixed_now else "system",
        fixed_now=fixed_now,
        effective_now=utcnow(),
        timezone="UTC",
    )
