from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.infrastructure.db.models.test_case import EnvProfile
from ai_test_platform.infrastructure.db.session import set_session_tenant
from ai_test_platform.main import create_app
from ai_test_platform.settings import Settings
from conftest import seed_reference_data


def test_auth_required_blocks_api_without_principal(tmp_path):
    """覆盖认证必需阻断API无主体场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        auth_dev_headers_enabled=False,
        auth_token_map_json=json.dumps({
            "qa-token": {"actor": "user:qa_lead", "roles": ["qa_lead"]},
        }),
    )

    health = client.get("/healthz")
    assert health.status_code == 200

    blocked = client.get("/api/v1/test-cases")
    assert blocked.status_code == 401
    assert blocked.json()["detail"] == "authentication required"


def test_auth_required_allows_versioned_runtime_probe_without_principal(tmp_path):
    """覆盖认证必需allowsversioned运行态probe无主体场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        auth_dev_headers_enabled=False,
        auth_token_map_json=json.dumps({
            "qa-token": {"actor": "user:qa_lead", "roles": ["qa_lead"]},
        }),
    )

    response = client.get("/api/v1/runtimez")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "sk-" not in response.text


def test_bearer_token_roles_authorize_protected_write(tmp_path):
    """覆盖bearer令牌rolesauthorizeprotectedwrite场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        auth_dev_headers_enabled=False,
        auth_token_map_json=json.dumps({
            "qa-token": {"actor": "user:qa_lead", "roles": ["qa_lead"]},
            "admin-token": {"actor": "user:platform_admin", "roles": ["admin"]},
        }),
    )
    payload = _env_payload()

    invalid = client.post(
        "/api/v1/env-profiles",
        json=payload,
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["detail"] == "invalid bearer token"

    forbidden = client.post(
        "/api/v1/env-profiles",
        json=payload,
        headers={"Authorization": "Bearer qa-token"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"] == "actor lacks required role: admin"

    created = client.post(
        "/api/v1/env-profiles",
        json=payload,
        headers={"Authorization": "Bearer admin-token"},
    )
    assert created.status_code == 201
    assert created.json()["env_id"] == "bearer_admin_env"


def test_dev_headers_can_be_disabled(tmp_path):
    """覆盖devheaders可以bedisabled场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        auth_dev_headers_enabled=False,
        auth_token_map_json=json.dumps({
            "admin-token": {"actor": "user:platform_admin", "roles": ["admin"]},
        }),
    )

    response = client.post(
        "/api/v1/env-profiles",
        json=_env_payload(),
        headers={"X-Actor": "user:platform_admin", "X-Actor-Roles": "admin"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "authentication required"


def test_dev_headers_do_not_bypass_required_auth(tmp_path):
    """覆盖devheadersdonotbypass必需认证场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        auth_dev_headers_enabled=True,
        auth_token_map_json=json.dumps({
            "admin-token": {"actor": "user:platform_admin", "roles": ["admin"]},
        }),
    )

    response = client.post(
        "/api/v1/env-profiles",
        json=_env_payload(),
        headers={"X-Actor": "user:platform_admin", "X-Actor-Roles": "admin"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "authentication required"


def test_oidc_jwt_bearer_token_authorizes_and_stamps_tenant(tmp_path):
    """覆盖oidcjwtbearer令牌authorizes和stamps租户场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(
        tmp_path,
        auth_required=True,
        auth_dev_headers_enabled=False,
        auth_token_map_json=json.dumps({}),
        auth_oidc_issuer="https://issuer.example.com",
        auth_oidc_audience="ai-test-platform",
        auth_oidc_algorithms="RS256",
        auth_jwt_hs256_secret="jwt-secret",
    )
    app = client.app

    token = _encode_hs256_jwt(
        {
            "iss": "https://issuer.example.com",
            "aud": "ai-test-platform",
            "sub": "user-jwt-123",
            "email": "user-jwt@example.com",
            "roles": ["platform_admin"],
            "tenant_id": "tenant-jwt",
            "exp": int(time.time()) + 300,
        },
        secret="jwt-secret",
    )

    response = client.post(
        "/api/v1/env-profiles",
        json={**_env_payload(), "env_id": "jwt_admin_env"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert response.json()["env_id"] == "jwt_admin_env"

    with app.state.session_factory() as session:
        set_session_tenant(session, "tenant-jwt")
        env = session.scalar(select(EnvProfile).where(EnvProfile.env_id == "jwt_admin_env"))
        assert env is not None
        assert env.tenant_id == "tenant-jwt"


def _client(
    tmp_path,
    *,
    auth_required: bool,
    auth_dev_headers_enabled: bool,
    auth_token_map_json: str,
    auth_oidc_issuer: str | None = None,
    auth_oidc_audience: str | None = None,
    auth_oidc_algorithms: str = "RS256",
    auth_jwt_hs256_secret: str | None = None,
) -> TestClient:
    """装配绑定测试数据库和依赖覆盖的 FastAPI 测试客户端。"""
    database_path = tmp_path / "auth_rbac.db"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{database_path}",
        artifact_root=str(tmp_path / "artifacts"),
        auth_required=auth_required,
        auth_dev_headers_enabled=auth_dev_headers_enabled,
        auth_token_map_json=auth_token_map_json,
        auth_oidc_issuer=auth_oidc_issuer,
        auth_oidc_audience=auth_oidc_audience,
        auth_oidc_algorithms=auth_oidc_algorithms,
        auth_jwt_hs256_secret=auth_jwt_hs256_secret,
    )
    app = create_app(settings)
    assert app.state.engine is not None
    Base.metadata.create_all(bind=app.state.engine)
    assert app.state.session_factory is not None
    with app.state.session_factory() as session:
        seed_reference_data(session)
    return TestClient(app)


def _env_payload() -> dict:
    """封装测试中的环境变量payload辅助步骤，让用例只关注被验证行为。"""
    return {
        "env_id": "bearer_admin_env",
        "name": "Bearer Admin Env",
        "base_url": "https://bearer-admin.example.com",
        "app_type": "web",
        "executor": "hercules",
        "browser": {
            "type": "chromium",
            "headless": True,
            "resolution": "1280,720",
            "device": "desktop",
        },
        "evidence": {
            "screenshots": True,
            "video": False,
            "network": True,
            "playwright_trace": False,
        },
        "secrets": {},
        "health_checks": [],
        "risk_policy": {
            "allow_write": False,
            "allow_delete": False,
            "allow_payment": False,
            "allow_production": False,
            "requires_approval_for_security_scan": True,
            "sandbox_tenant_id": "restricted_agent",
        },
    }


def _encode_hs256_jwt(payload: dict[str, object], *, secret: str) -> str:
    """封装测试中的encodehs256jwt辅助步骤，让用例只关注被验证行为。"""
    header = {"alg": "HS256", "typ": "JWT"}
    header_segment = _base64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_segment = _base64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_segment}.{payload_segment}"
    signature = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_base64url_encode(signature)}"


def _base64url_encode(value: bytes) -> str:
    """封装测试中的base64urlencode辅助步骤，让用例只关注被验证行为。"""
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")
