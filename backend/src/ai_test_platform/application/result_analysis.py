from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from ai_test_platform.settings import Settings, is_configured_secret


@dataclass(frozen=True)
class OpenAICompatibleLLMConfig:
    base_url: str
    api_key: str
    model: str
    temperature: float | None
    timeout_seconds: int
    source: str


def resolve_analysis_llm_config(settings: Settings | None) -> OpenAICompatibleLLMConfig | None:
    """从请求、配置、密钥引用和默认值中解析analysisLLM 配置，没有可用值时返回降级结果或显式错误。"""
    if settings is None:
        return None

    api_key: str | None
    base_url: str | None
    model: str | None
    temperature: float | None
    source: str

    if is_configured_secret(settings.hercules_llm_model_api_key):
        api_key = settings.hercules_llm_model_api_key
        base_url = settings.hercules_llm_model_base_url or settings.testcase_llm_base_url
        model = settings.hercules_llm_model or settings.testcase_llm_model
        temperature = settings.hercules_llm_temperature if settings.hercules_llm_temperature is not None else settings.testcase_llm_temperature
        source = "hercules_llm"
    elif is_configured_secret(settings.testcase_llm_api_key):
        api_key = settings.testcase_llm_api_key
        base_url = settings.testcase_llm_base_url
        model = settings.testcase_llm_model
        temperature = settings.testcase_llm_temperature
        source = "testcase_llm"
    else:
        return None

    if not api_key or not base_url or not model:
        return None

    return OpenAICompatibleLLMConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=temperature,
        timeout_seconds=settings.testcase_llm_timeout_seconds,
        source=source,
    )


def call_openai_compatible_chat_completion_json(
    config: OpenAICompatibleLLMConfig,
    *,
    messages: list[dict[str, str]],
) -> dict[str, Any]:
    """调用 OpenAI 兼容 Chat Completions 接口，并把响应解析为 JSON 对象。"""
    request_body: dict[str, Any] = {
        "model": config.model,
        "messages": messages,
        "response_format": {"type": "json_object"},
    }
    if config.temperature is not None:
        request_body["temperature"] = config.temperature

    request = urllib_request.Request(
        f"{config.base_url.rstrip('/')}/chat/completions",
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib_request.urlopen(request, timeout=config.timeout_seconds) as response:
            response_body = json.loads(response.read().decode("utf-8"))
    except urllib_error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"analysis LLM failed with HTTP {exc.code}: {detail}") from exc
    except urllib_error.URLError as exc:
        raise RuntimeError(f"analysis LLM request failed: {exc.reason}") from exc

    content = (
        response_body.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )
    if not content:
        raise RuntimeError("analysis LLM returned empty content")
    return _parse_json_object(content)


def _parse_json_object(content: str) -> dict[str, Any]:
    """解析JSONobject输入并转换为平台内部可验证的结构化数据。"""
    stripped = content.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if not match:
            raise
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise RuntimeError("analysis LLM output must be a JSON object")
    return parsed
