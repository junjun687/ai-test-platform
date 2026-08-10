"""Authentication and role helpers for FastAPI endpoints.

The backend supports three modes:
- anonymous/dev-header actors for local development,
- static bearer-token principals from AUTH_TOKEN_MAP_JSON,
- JWT/OIDC validation when issuer/JWKS settings are configured.
"""

from __future__ import annotations

import json
import base64
import hashlib
import hmac
from collections.abc import Awaitable, Callable
from functools import lru_cache
from dataclasses import dataclass
from typing import Any
from urllib import error as urllib_error
from urllib import request as urllib_request

from fastapi import Depends, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from ai_test_platform.settings import Settings

try:  # pragma: no cover - exercised when PyJWT + cryptography are available
    import jwt
    from jwt import PyJWKClient
except Exception:  # pragma: no cover - fallback path is used in this environment
    jwt = None
    PyJWKClient = None


ROLE_ALIASES = {
    "platform_admin": "admin",
}
KNOWN_ACTOR_ROLES = {
    "admin",
    "executor",
    "platform_admin",
    "qa_lead",
    "repair_advisor",
    "reviewer",
    "security_approver",
}
PUBLIC_PATH_PREFIXES = (
    "/healthz",
    "/readyz",
    "/runtimez",
    "/api/v1/runtimez",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/code-repair/webhooks",
)


@dataclass(frozen=True)
class ActorContext:
    """Identity attached to every request and propagated to service writes."""

    actor: str
    roles: tuple[str, ...]
    tenant_id: str = "default"
    auth_type: str = "anonymous"
    authenticated: bool = False


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        """保存AuthError运行所需的依赖和配置，供后续方法复用。"""
        self.status_code = status_code
        self.detail = detail


class AuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: Any, settings: Settings) -> None:
        """保存AuthMiddleware运行所需的依赖和配置，供后续方法复用。"""
        super().__init__(app)
        self.settings = settings
        self.token_principals = _load_token_principals(settings.auth_token_map_json)

    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        # Authenticate first so downstream dependencies always see a single
        # ActorContext shape, regardless of auth backend.
        """把认证后的请求继续交给下游应用，并在响应头中补充安全提示。"""
        try:
            actor = authenticate_request(
                request,
                settings=self.settings,
                token_principals=self.token_principals,
            )
        except AuthError as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

        if actor is None:
            actor = ActorContext(actor="system:anonymous", roles=(), tenant_id=self.settings.auth_default_tenant_id)
            if self.settings.auth_required and not _is_public_path(request.url.path):
                return JSONResponse({"detail": "authentication required"}, status_code=status.HTTP_401_UNAUTHORIZED)

        request.state.actor_context = actor
        return await call_next(request)


def authenticate_request(
    request: Request,
    *,
    settings: Settings,
    token_principals: dict[str, ActorContext],
) -> ActorContext | None:
    """从请求中解析认证主体，支持关闭认证、Bearer token 和测试头三种模式。"""
    authorization = request.headers.get("Authorization")
    if authorization:
        # Bearer tokens take precedence over dev headers.
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise AuthError(status.HTTP_401_UNAUTHORIZED, "invalid authorization header")
        actor = _authenticate_bearer_token(token, settings=settings, token_principals=token_principals)
        if actor is None:
            raise AuthError(status.HTTP_401_UNAUTHORIZED, "invalid bearer token")
        return actor

    if settings.auth_dev_headers_enabled and not settings.auth_required:
        # Dev headers are deliberately disabled when AUTH_REQUIRED is true.
        x_actor = request.headers.get("X-Actor")
        x_roles = request.headers.get("X-Actor-Roles")
        x_tenant_id = request.headers.get("X-Tenant-ID")
        if x_actor or x_roles:
            roles = _normalize_roles(_split_roles(x_roles) or _infer_roles_from_actor(x_actor or ""))
            return ActorContext(
                actor=x_actor or "system:dev-header",
                roles=roles,
                tenant_id=x_tenant_id or settings.auth_default_tenant_id,
                auth_type="dev_header",
                authenticated=True,
            )

    return None


def get_actor_context_from_request(request: Request) -> ActorContext:
    """按标识读取操作者上下文请求记录；缺失时保持调用方约定的错误或空值语义。"""
    actor = getattr(request.state, "actor_context", None)
    if actor is None:
        return ActorContext(actor="system:anonymous", roles=(), tenant_id="default")
    return actor


def require_roles(*allowed_roles: str) -> Callable[[ActorContext], ActorContext]:
    """生成 FastAPI 依赖，校验当前操作者是否拥有指定角色。"""
    allowed = _normalize_roles(allowed_roles)

    def dependency(actor: ActorContext = Depends(get_actor_context_from_request)) -> ActorContext:
        """读取当前请求的操作者并执行角色校验。"""
        actor_roles = set(actor.roles)
        if "admin" in actor_roles or actor_roles.intersection(allowed):
            return actor
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"actor lacks required role: {', '.join(allowed)}",
        )

    return dependency


def _load_token_principals(raw: str | None) -> dict[str, ActorContext]:
    """从数据库、配置或文件中加载令牌主体，并把缺失情况转换成调用方可处理的结果。"""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AUTH_TOKEN_MAP_JSON must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("AUTH_TOKEN_MAP_JSON must be a JSON object")

    principals: dict[str, ActorContext] = {}
    for token, value in parsed.items():
        if not isinstance(token, str) or not token:
            raise RuntimeError("AUTH_TOKEN_MAP_JSON token keys must be non-empty strings")
        actor, roles = _token_principal_fields(token, value)
        principals[token] = ActorContext(
            actor=actor,
            roles=_normalize_roles(roles),
            tenant_id=_token_principal_tenant_id(value),
            auth_type="bearer",
            authenticated=True,
        )
    return principals


def _token_principal_fields(token: str, value: Any) -> tuple[str, tuple[str, ...]]:
    """从配置中的 token 映射提取主体字段，兼容字符串和对象形式。"""
    if isinstance(value, list):
        return f"token:{token[:8]}", tuple(str(role) for role in value)
    if isinstance(value, dict):
        actor = str(value.get("actor") or f"token:{token[:8]}")
        roles = value.get("roles") or []
        if not isinstance(roles, list):
            raise RuntimeError("AUTH_TOKEN_MAP_JSON roles must be arrays")
        return actor, tuple(str(role) for role in roles)
    raise RuntimeError("AUTH_TOKEN_MAP_JSON values must be objects or role arrays")


def _token_principal_tenant_id(value: Any) -> str:
    """解析 token 主体所属租户，缺失时回退到默认租户。"""
    if isinstance(value, dict):
        tenant_id = value.get("tenant_id")
        if tenant_id:
            return str(tenant_id)
    return "default"


def _split_roles(value: str | None) -> tuple[str, ...]:
    """把逗号分隔或列表形式的角色声明规范化为角色列表。"""
    if not value:
        return ()
    return tuple(role.strip() for role in value.split(",") if role.strip())


def _normalize_roles(roles: tuple[str, ...]) -> tuple[str, ...]:
    """把角色统一到平台契约允许的字段、枚举和默认值范围内。"""
    normalized: list[str] = []
    for role in roles:
        mapped = ROLE_ALIASES.get(role, role)
        if mapped and mapped not in normalized:
            normalized.append(mapped)
    return tuple(normalized)


def _infer_roles_from_actor(actor: str) -> tuple[str, ...]:
    """根据操作者 ID 和配置推断角色，保证本地开发仍有可用权限。"""
    actor_name = actor.rsplit(":", maxsplit=1)[-1]
    if actor_name in KNOWN_ACTOR_ROLES:
        return (ROLE_ALIASES.get(actor_name, actor_name),)
    return ()


def _authenticate_bearer_token(
    token: str,
    *,
    settings: Settings,
    token_principals: dict[str, ActorContext],
) -> ActorContext | None:
    # Static tokens are checked first because they do not require crypto/JWKS.
    """校验 Bearer token 并转换为 ActorContext。"""
    principal = token_principals.get(token)
    if principal is not None:
        return principal

    decoded = _decode_jwt_token(token, settings)
    if decoded is None:
        return None
    return _actor_from_jwt_claims(decoded, settings)


def _decode_jwt_token(token: str, settings: Settings) -> dict[str, Any] | None:
    """优先使用 JWT 库和 JWKS 解码 token，失败时进入本地兜底解析。"""
    algorithms = _jwt_algorithms(settings)
    if not algorithms:
        return None

    audience = settings.auth_oidc_audience
    issuer = settings.auth_oidc_issuer
    options = {"verify_signature": True, "verify_exp": True}

    if jwt is not None and PyJWKClient is not None and (settings.auth_oidc_discovery_url or settings.auth_oidc_jwks_url):
        jwks_url = _resolve_jwks_url(settings)
        if not jwks_url:
            return None
        client = _jwks_client(jwks_url)
        signing_key = client.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=algorithms,
            audience=audience,
            issuer=issuer,
            options=options,
        )

    if jwt is None:
        return _decode_jwt_token_fallback(token, settings, audience=audience, issuer=issuer, algorithms=algorithms)

    if settings.auth_jwt_hs256_secret:
        return jwt.decode(
            token,
            settings.auth_jwt_hs256_secret,
            algorithms=algorithms,
            audience=audience,
            issuer=issuer,
            options=options,
        )

    return None


def _decode_jwt_token_fallback(
    token: str,
    settings: Settings,
    *,
    audience: str | None,
    issuer: str | None,
    algorithms: list[str],
) -> dict[str, Any] | None:
    """在缺少 JWT 依赖时解码未验证声明，用于本地开发和测试场景。"""
    try:
        header, claims, signing_input, signature = _split_jwt(token)
    except ValueError:
        return None

    algorithm = str(header.get("alg") or "")
    if algorithm not in algorithms:
        return None
    if algorithm != "HS256" or not settings.auth_jwt_hs256_secret:
        return None

    expected_signature = hmac.new(
        settings.auth_jwt_hs256_secret.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(signature, expected_signature):
        return None

    if not _jwt_claims_valid(claims, audience=audience, issuer=issuer):
        return None
    return claims


def _split_jwt(token: str) -> tuple[dict[str, Any], dict[str, Any], str, bytes]:
    """把 JWT 拆成 header、payload 和 signature 三段。"""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("invalid JWT compact serialization")
    header = _decode_jwt_segment(parts[0])
    claims = _decode_jwt_segment(parts[1])
    signature = _base64url_decode(parts[2])
    signing_input = ".".join(parts[:2])
    return header, claims, signing_input, signature


def _decode_jwt_segment(segment: str) -> dict[str, Any]:
    """对 JWT 片段做 Base64URL 解码并解析 JSON。"""
    payload = json.loads(_base64url_decode(segment).decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("JWT segment must decode to an object")
    return payload


def _base64url_decode(value: str) -> bytes:
    """补齐 Base64URL padding 后解码字节内容。"""
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _jwt_claims_valid(claims: dict[str, Any], *, audience: str | None, issuer: str | None) -> bool:
    """校验 JWT 过期时间、nbf、issuer 和 audience 声明。"""
    if issuer is not None and _jwt_claim_string(claims, "iss") != issuer:
        return False
    if audience is not None:
        aud = claims.get("aud")
        if isinstance(aud, str):
            if aud != audience:
                return False
        elif isinstance(aud, list):
            if audience not in {str(value) for value in aud}:
                return False
        else:
            return False

    exp = claims.get("exp")
    if exp is not None:
        try:
            expires_at = float(exp)
        except (TypeError, ValueError):
            return False
        from time import time as _time

        if expires_at <= _time():
            return False

    nbf = claims.get("nbf")
    if nbf is not None:
        try:
            not_before = float(nbf)
        except (TypeError, ValueError):
            return False
        from time import time as _time

        if not_before > _time():
            return False

    return True


def _jwt_algorithms(settings: Settings) -> list[str]:
    """解析允许的 JWT 签名算法列表。"""
    algorithms = [algorithm.strip() for algorithm in settings.auth_oidc_algorithms.split(",") if algorithm.strip()]
    if settings.auth_jwt_hs256_secret and "HS256" not in algorithms:
        algorithms.append("HS256")
    return algorithms


def _resolve_jwks_url(settings: Settings) -> str | None:
    """从请求、配置、密钥引用和默认值中解析JWKSURL，没有可用值时返回降级结果或显式错误。"""
    if settings.auth_oidc_jwks_url:
        return settings.auth_oidc_jwks_url
    if not settings.auth_oidc_discovery_url:
        return None
    discovery = _load_oidc_discovery(settings.auth_oidc_discovery_url)
    jwks_uri = discovery.get("jwks_uri")
    return str(jwks_uri) if jwks_uri else None


@lru_cache(maxsize=8)
def _load_oidc_discovery(discovery_url: str) -> dict[str, Any]:
    """从 OIDC discovery URL 读取 issuer、jwks_uri 和支持算法配置。"""
    with urllib_request.urlopen(discovery_url, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("OIDC discovery response must be a JSON object")
    return payload


@lru_cache(maxsize=8)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    """按配置创建 JWKS 客户端，未配置时返回 None。"""
    return PyJWKClient(jwks_url)


def _actor_from_jwt_claims(claims: dict[str, Any], settings: Settings) -> ActorContext:
    """把 JWT claims 转换为平台 ActorContext。"""
    subject = _jwt_claim_string(claims, settings.auth_oidc_subject_claim) or _jwt_claim_string(claims, "sub")
    email = _jwt_claim_string(claims, settings.auth_oidc_email_claim)
    roles = _jwt_claim_roles(claims, settings.auth_oidc_roles_claim)
    tenant_id = _jwt_claim_string(claims, settings.auth_oidc_tenant_claim) or settings.auth_default_tenant_id
    actor = email or subject or "jwt:anonymous"
    return ActorContext(
        actor=actor,
        roles=_normalize_roles(roles),
        tenant_id=tenant_id,
        auth_type="oidc_jwt",
        authenticated=True,
    )


def _jwt_claim_string(claims: dict[str, Any], claim: str) -> str | None:
    """从 claims 中读取指定字符串字段，过滤空值和非字符串。"""
    value = claims.get(claim)
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list) and value:
        first = value[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
    return None


def _jwt_claim_roles(claims: dict[str, Any], claim: str) -> tuple[str, ...]:
    """从 claims 中解析角色字段，兼容字符串、列表和 scope。"""
    value = claims.get(claim)
    if isinstance(value, list):
        return tuple(str(item) for item in value if str(item).strip())
    if isinstance(value, str):
        return _split_roles(value)
    return ()


def _is_public_path(path: str) -> bool:
    """判断请求路径是否属于健康检查或运行态公开端点。"""
    return path in PUBLIC_PATH_PREFIXES or any(path.startswith(f"{prefix}/") for prefix in PUBLIC_PATH_PREFIXES)
