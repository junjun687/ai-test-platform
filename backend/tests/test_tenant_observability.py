from __future__ import annotations

import json

from fastapi.testclient import TestClient

from ai_test_platform.application.services import record_system_alert
from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.infrastructure.db.session import set_session_tenant
from ai_test_platform.main import create_app
from ai_test_platform.settings import Settings
from conftest import seed_reference_data


def test_tenant_isolation_keeps_env_profiles_partitioned(tmp_path):
    """覆盖租户隔离保持环境变量配置档分区场景，断言状态码、持久化结果和副作用符合预期。"""
    client = _client(tmp_path)

    tenant_a_headers = {"Authorization": "Bearer tenant-a-token"}
    tenant_b_headers = {"Authorization": "Bearer tenant-b-token"}

    created_a = client.post("/api/v1/env-profiles", json=_env_payload("tenant-a-env"), headers=tenant_a_headers)
    assert created_a.status_code == 201

    created_b = client.post("/api/v1/env-profiles", json=_env_payload("tenant-b-env"), headers=tenant_b_headers)
    assert created_b.status_code == 201

    list_a = client.get("/api/v1/env-profiles", headers=tenant_a_headers)
    assert list_a.status_code == 200
    env_ids = {item["env_id"] for item in list_a.json()}
    assert env_ids == {"tenant-a-env"}

    forbidden = client.get("/api/v1/env-profiles/tenant-b-env", headers=tenant_a_headers)
    assert forbidden.status_code == 404


def test_observability_alerts_and_metrics_track_tenant_data(tmp_path):
    """覆盖观测告警和指标追踪租户数据场景，断言状态码、持久化结果和副作用符合预期。"""
    client, app = _client(tmp_path, return_app=True)
    tenant_headers = {"Authorization": "Bearer tenant-a-token"}

    with app.state.session_factory() as session:
        set_session_tenant(session, "tenant-a")
        alert = record_system_alert(
            session,
            trace_id="TRACE-ALERT-001",
            severity="error",
            category="worker_command_failed",
            resource_type="worker_command",
            resource_id="WCMD-001",
            message="worker command failed",
            details={"command_type": "run_once"},
            source="test",
            created_by="tester",
        )
        session.commit()

    alerts_response = client.get("/api/v1/observability/alerts?status=open", headers=tenant_headers)
    assert alerts_response.status_code == 200
    alerts = alerts_response.json()
    assert any(item["alert_id"] == alert.alert_id for item in alerts)

    metrics_response = client.get("/api/v1/observability/metrics", headers=tenant_headers)
    assert metrics_response.status_code == 200
    metrics = metrics_response.json()
    assert metrics["tenant_id"] == "tenant-a"
    assert metrics["counts"]["alerts_open"] >= 1

    acknowledge_response = client.post(
        f"/api/v1/observability/alerts/{alert.alert_id}/acknowledge",
        headers=tenant_headers,
    )
    assert acknowledge_response.status_code == 200
    acknowledged = acknowledge_response.json()
    assert acknowledged["status"] == "acknowledged"
    assert acknowledged["acknowledged_by"] == "user:tenant_a_admin"
    assert acknowledged["acknowledged_at"] is not None

    acknowledged_metrics = client.get("/api/v1/observability/metrics", headers=tenant_headers)
    assert acknowledged_metrics.status_code == 200
    acknowledged_counts = acknowledged_metrics.json()["counts"]
    assert acknowledged_counts["alerts_acknowledged"] >= 1

    resolved_response = client.post(
        f"/api/v1/observability/alerts/{alert.alert_id}/resolve",
        headers=tenant_headers,
    )
    assert resolved_response.status_code == 200
    resolved = resolved_response.json()
    assert resolved["status"] == "resolved"
    assert resolved["resolved_by"] == "user:tenant_a_admin"
    assert resolved["resolved_at"] is not None

    resolved_list_response = client.get("/api/v1/observability/alerts?status=resolved", headers=tenant_headers)
    assert resolved_list_response.status_code == 200
    assert any(item["alert_id"] == alert.alert_id for item in resolved_list_response.json())

    refreshed_metrics = client.get("/api/v1/observability/metrics", headers=tenant_headers)
    assert refreshed_metrics.status_code == 200
    refreshed_counts = refreshed_metrics.json()["counts"]
    assert refreshed_counts["alerts_resolved"] >= 1


def _client(tmp_path, *, return_app: bool = False):
    """装配绑定测试数据库和依赖覆盖的 FastAPI 测试客户端。"""
    database_path = tmp_path / "tenant_observability.db"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{database_path}",
        artifact_root=str(tmp_path / "artifacts"),
        auth_required=True,
        auth_dev_headers_enabled=False,
        auth_token_map_json=json.dumps(
            {
                "tenant-a-token": {"actor": "user:tenant_a_admin", "roles": ["admin"], "tenant_id": "tenant-a"},
                "tenant-b-token": {"actor": "user:tenant_b_admin", "roles": ["admin"], "tenant_id": "tenant-b"},
            }
        ),
    )
    app = create_app(settings)
    assert app.state.engine is not None
    Base.metadata.create_all(bind=app.state.engine)
    assert app.state.session_factory is not None
    with app.state.session_factory() as session:
        seed_reference_data(session)
    client = TestClient(app)
    if return_app:
        return client, app
    return client


def _env_payload(env_id: str) -> dict:
    """封装测试中的环境变量payload辅助步骤，让用例只关注被验证行为。"""
    return {
        "env_id": env_id,
        "name": env_id,
        "base_url": "https://example.com",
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
