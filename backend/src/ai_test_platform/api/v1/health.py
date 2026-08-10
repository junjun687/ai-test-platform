from __future__ import annotations

import os
import shutil

from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ai_test_platform.application.functional_case_generation import (
    resolve_functional_case_generation_llm_config,
)
from ai_test_platform.infrastructure.db.base import PROJECT_FIXED_NOW_ENV, utcnow
from ai_test_platform.settings import is_configured_secret

router = APIRouter()


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """响应 GET /healthz，把请求参数交给服务层并返回健康检查结果。"""
    return {"status": "ok"}


@router.get("/readyz")
def readyz(request: Request) -> dict[str, str]:
    """响应 GET /readyz，把请求参数交给服务层并返回就绪检查结果。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory is None:
        return {"status": "degraded", "database": "unconfigured"}

    session = session_factory()
    try:
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "reachable"}
    except SQLAlchemyError:
        return {"status": "degraded", "database": "unreachable"}
    finally:
        session.close()


@router.get("/runtimez")
@router.get("/api/v1/runtimez")
def runtimez(request: Request) -> dict[str, object]:
    """响应 GET /runtimez，把请求参数交给服务层并返回运行态探针结果。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        return {"status": "degraded", "settings": "unconfigured"}

    testcase_generation_config = resolve_functional_case_generation_llm_config(settings)
    testcase_generation_mode = testcase_generation_config.source if testcase_generation_config is not None else "deterministic_stub"
    hercules_adapter_mode = "cli" if settings.hercules_enabled else "stub"
    hercules_adapter_name = "hercules_cli" if settings.hercules_enabled else "hercules_contract_stub"
    playwright_adapter_mode = (
        "bundled_runner"
        if settings.playwright_agent_enabled and settings.playwright_runner_path
        else "cli"
        if settings.playwright_agent_enabled
        else "stub"
    )
    playwright_adapter_name = "playwright_agent_cli" if settings.playwright_agent_enabled else "playwright_agent_contract_stub"
    execution_adapters = {
        "hercules": {
            "enabled": settings.hercules_enabled,
            "adapter_mode": hercules_adapter_mode,
            "adapter_name": hercules_adapter_name,
            "real_mode": settings.hercules_enabled,
            "request_required_for_real_mode": False,
        },
        "playwright_agent": {
            "enabled": settings.playwright_agent_enabled,
            "adapter_mode": playwright_adapter_mode,
            "adapter_name": playwright_adapter_name,
            "real_mode": settings.playwright_agent_enabled,
            "request_required_for_real_mode": False,
            "command_configured": bool(settings.playwright_agent_command),
            "runner_configured": bool(settings.playwright_node_path and settings.playwright_runner_path),
            "browsers_configured": bool(settings.playwright_browsers_path),
            "cli_cwd": settings.playwright_agent_cli_cwd,
            "timeout_seconds": settings.playwright_agent_timeout_seconds,
            "mcp_config_enabled": settings.playwright_mcp_config_enabled,
            "mcp_command": settings.playwright_mcp_command,
            "mcp_args": settings.playwright_mcp_args,
            "mcp_port": settings.playwright_mcp_port,
        },
        "api_direct": {
            "enabled": True,
            "adapter_mode": "http",
            "adapter_name": "api_direct_http",
            "real_mode": True,
            "request_required_for_real_mode": True,
            "fallback_adapter_name": "api_direct_contract_stub",
            "fallback_when": "compiled artifact has no api_request",
        },
        "unit_runner": {
            "enabled": True,
            "adapter_mode": "subprocess",
            "adapter_name": "unit_runner_subprocess",
            "real_mode": True,
            "request_required_for_real_mode": True,
            "fallback_adapter_name": "unit_runner_contract_stub",
            "fallback_when": "compiled artifact has no unit_request.command",
        },
        "manual": {
            "enabled": True,
            "adapter_mode": "stub",
            "adapter_name": "manual_contract_stub",
            "real_mode": False,
            "request_required_for_real_mode": False,
        },
        "appium": {
            "enabled": True,
            "adapter_mode": "simulated",
            "adapter_name": "appium_simulated",
            "real_mode": False,
            "request_required_for_real_mode": False,
            "simulation_mode": True,
            "simulation_reason": "No physical device or emulator is required; the adapter produces Appium-shaped evidence for control-plane validation.",
        },
    }

    return {
        "status": "ok",
        "embedded_worker": _runtime_worker_status(request, settings),
        "testcase_generation": {
            "generation_mode": testcase_generation_mode,
            "base_url": (
                testcase_generation_config.base_url
                if testcase_generation_config is not None
                else settings.testcase_llm_base_url
            ),
            "model": (
                testcase_generation_config.model
                if testcase_generation_config is not None
                else settings.testcase_llm_model
            ),
            "api_key_configured": testcase_generation_config is not None,
            "agent_path": settings.testcase_agent_path,
            "skill_path": settings.testcase_skill_path,
        },
        "hercules": {
            "enabled": settings.hercules_enabled,
            "adapter_mode": hercules_adapter_mode,
            "adapter_name": hercules_adapter_name,
            "command_configured": bool(settings.hercules_command),
            "cli_cwd": settings.hercules_cli_cwd,
            "timeout_seconds": settings.hercules_timeout_seconds,
            "llm_model": settings.hercules_llm_model,
            "llm_base_url": settings.hercules_llm_model_base_url,
            "llm_api_type": settings.hercules_llm_model_api_type,
            "llm_api_key_configured": is_configured_secret(settings.hercules_llm_model_api_key),
        },
        "playwright_agent": {
            "enabled": settings.playwright_agent_enabled,
            "adapter_mode": playwright_adapter_mode,
            "adapter_name": playwright_adapter_name,
            "command_configured": bool(settings.playwright_agent_command),
            "runner_configured": bool(settings.playwright_node_path and settings.playwright_runner_path),
            "browsers_configured": bool(settings.playwright_browsers_path),
            "cli_cwd": settings.playwright_agent_cli_cwd,
            "timeout_seconds": settings.playwright_agent_timeout_seconds,
            "mcp_config_enabled": settings.playwright_mcp_config_enabled,
            "mcp_command": settings.playwright_mcp_command,
            "mcp_args": settings.playwright_mcp_args,
            "mcp_port": settings.playwright_mcp_port,
        },
        "execution_adapters": execution_adapters,
        "security": _runtime_security_status(settings),
        "ocr": _runtime_ocr_status(),
        "project_time": _runtime_project_time_status(settings),
    }


def _runtime_worker_status(request: Request, settings: object) -> dict[str, object]:
    supervisor = getattr(request.app.state, "worker_supervisor", None)
    if supervisor is None:
        return {
            "enabled": bool(getattr(settings, "embedded_worker_enabled", False)),
            "running": False,
        }
    return supervisor.status()


def _runtime_security_status(settings: object) -> dict[str, object]:
    """根据输入记录计算runtimesecurity 状态，供落库、门禁或前端展示使用。"""
    auth_required = bool(getattr(settings, "auth_required", False))
    dev_headers_enabled = bool(getattr(settings, "auth_dev_headers_enabled", False))
    warnings: list[str] = []
    if not auth_required:
        warnings.append("AUTH_REQUIRED=false; API accepts unauthenticated requests.")
    if not auth_required and dev_headers_enabled:
        warnings.append("AUTH_DEV_HEADERS_ENABLED=true while auth is disabled; dev actor headers are trusted.")

    return {
        "status": "warning" if warnings else "ok",
        "mode": "authenticated" if auth_required else "dev_open",
        "auth_required": auth_required,
        "dev_headers_enabled": dev_headers_enabled,
        "warnings": warnings,
    }


def _runtime_ocr_status() -> dict[str, object]:
    """根据输入记录计算runtimeOCR 状态，供落库、门禁或前端展示使用。"""
    tesseract_path = shutil.which("tesseract")
    language = os.getenv("TESTCASE_OCR_LANG", "chi_sim+eng").strip() or "chi_sim+eng"
    warnings: list[str] = []
    if not tesseract_path:
        warnings.append("tesseract CLI not found; uploaded images will keep image evidence but OCR text extraction is skipped.")

    return {
        "status": "ok" if tesseract_path else "warning",
        "enabled": bool(tesseract_path),
        "engine": "tesseract",
        "language": language,
        "binary_path": tesseract_path,
        "warnings": warnings,
    }


def _runtime_project_time_status(settings: object) -> dict[str, object]:
    """根据输入记录计算runtimeprojecttime 状态，供落库、门禁或前端展示使用。"""
    fixed_now = getattr(settings, "project_fixed_now", None) or os.environ.get(PROJECT_FIXED_NOW_ENV)
    return {
        "mode": "fixed" if fixed_now else "system",
        "fixed_now": fixed_now,
        "effective_now": utcnow().isoformat(),
        "timezone": "UTC",
    }
