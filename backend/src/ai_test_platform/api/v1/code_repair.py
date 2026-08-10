from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_actor_context, get_session
from ai_test_platform.api.schemas import CodeRepairWebhookRead
from ai_test_platform.application.code_repair import resolve_provider_webhook_secret
from ai_test_platform.application.services import record_code_repair_webhook_event
from ai_test_platform.settings import Settings


router = APIRouter()


@router.post("/webhooks/{provider}", response_model=CodeRepairWebhookRead)
async def record_code_repair_webhook_endpoint(
    provider: Literal["github", "gitlab"],
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(get_actor_context),
) -> CodeRepairWebhookRead:
    """接收 GitHub/GitLab 代码修复回调，验签后把 PR/MR 状态提示同步进平台。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )

    body = await request.body()
    payload = _parse_webhook_payload(body)
    _verify_code_repair_webhook_signature(provider, request.headers, body, settings)
    event_name = _code_repair_webhook_event_name(provider, request.headers, payload)
    return record_code_repair_webhook_event(
        session,
        settings,
        provider,
        event_name,
        payload,
        request.headers,
        actor,
    )


def _parse_webhook_payload(body: bytes) -> dict[str, object]:
    """解析Webhook输入并转换为平台内部可验证的结构化数据。"""
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="webhook payload must be valid JSON",
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="webhook payload must be a JSON object",
        )
    return payload


def _verify_code_repair_webhook_signature(
    provider: str,
    headers: object,
    body: bytes,
    settings: Settings,
) -> None:
    """按 provider 选择 GitHub HMAC 或 GitLab token 规则校验 Webhook 签名。"""
    secret = _code_repair_webhook_secret(provider, settings)
    if not secret:
        return

    if provider == "github":
        signature = _header_value(headers, "X-Hub-Signature-256")
        if not signature or not signature.startswith("sha256="):
            raise _invalid_webhook_signature(provider)
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise _invalid_webhook_signature(provider)
        return

    if provider == "gitlab":
        token = _header_value(headers, "X-Gitlab-Token")
        if not token or not hmac.compare_digest(token, secret):
            raise _invalid_webhook_signature(provider)
        return

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"unsupported webhook provider: {provider}",
    )


def _code_repair_webhook_secret(provider: str, settings: Settings) -> str | None:
    """从请求、仓库配置或环境变量中解析当前 Webhook 的验签密钥。"""
    return resolve_provider_webhook_secret(settings, provider)


def _code_repair_webhook_event_name(provider: str, headers: object, payload: dict[str, object]) -> str | None:
    """从提供方请求头中提取事件名称，供后续状态提示识别使用。"""
    header_name = "X-GitHub-Event" if provider == "github" else "X-Gitlab-Event"
    raw_event = _header_value(headers, header_name)
    if not raw_event:
        raw_event = payload.get("event_type") or payload.get("object_kind") or payload.get("action")
    return _normalize_webhook_event_name(raw_event)


def _normalize_webhook_event_name(value: object) -> str | None:
    """把Webhook 事件 name统一到平台契约允许的字段、枚举和默认值范围内。"""
    if value is None:
        return None
    normalized = re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")
    if normalized.endswith("_hook"):
        normalized = normalized.removesuffix("_hook")
    return normalized or None


def _header_value(headers: object, name: str) -> str | None:
    """读取请求头值并转换为平台期望类型，非法输入按默认值处理。"""
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if callable(getter):
        value = getter(name)
        if value:
            return str(value)
    return None


def _invalid_webhook_signature(provider: str) -> HTTPException:
    """封装API 层中的invalidwebhooksignature辅助计算，统一空值、类型和返回结构。"""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=f"{provider} webhook signature verification failed",
    )
