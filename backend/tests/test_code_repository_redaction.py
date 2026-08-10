from __future__ import annotations

from ai_test_platform.infrastructure.db.models.code import CodeRepository


def test_code_repository_remote_url_rejects_credentials(client):
    """覆盖code仓库远端url拒绝credentials场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": "REPO-REMOTE-REDACT-001",
            "name": "Credential URL repository",
            "provider": "github",
            "default_branch": "main",
            "remote_url": "https://octocat:ghp_secret_token@github.com/acme/widget.git",
            "status": "active",
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "remote_url must not include credentials; configure auth_secret_ref instead"


def test_code_repository_remote_url_display_keeps_safe_url(client):
    """覆盖code仓库远端urldisplay保持safeurl场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": "REPO-REMOTE-SAFE-001",
            "name": "Safe URL repository",
            "provider": "gitlab",
            "default_branch": "main",
            "remote_url": "https://gitlab.com/acme/widget.git",
            "status": "active",
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )

    assert response.status_code == 201, response.text
    created = response.json()
    assert created["remote_url"] == "https://gitlab.com/acme/widget.git"
    assert created["remote_url_display"] == "https://gitlab.com/acme/widget.git"
    assert created["remote_url_redacted"] is False


def test_code_repository_remote_url_update_rejects_credentials(client):
    """覆盖code仓库远端urlupdate拒绝credentials场景，断言状态码、持久化结果和副作用符合预期。"""
    create_response = client.post(
        "/api/v1/code-repositories",
        json={
            "repo_id": "REPO-REMOTE-UPDATE-001",
            "name": "Remote URL update target",
            "provider": "github",
            "default_branch": "main",
            "remote_url": "https://github.com/acme/widget.git",
            "status": "active",
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert create_response.status_code == 201, create_response.text

    update_response = client.patch(
        "/api/v1/code-repositories/REPO-REMOTE-UPDATE-001",
        json={"remote_url": "https://octocat:ghp_secret_token@github.com/acme/widget.git"},
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )

    assert update_response.status_code == 400
    assert update_response.json()["detail"] == "remote_url must not include credentials; configure auth_secret_ref instead"

    detail_response = client.get("/api/v1/code-repositories/REPO-REMOTE-UPDATE-001")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["remote_url"] == "https://github.com/acme/widget.git"
    assert detail["remote_url_display"] == "https://github.com/acme/widget.git"
    assert detail["remote_url_redacted"] is False


def test_code_repository_read_redacts_legacy_credential_remote_url(client, app):
    """覆盖code仓库readredactslegacycredential远端url场景，断言状态码、持久化结果和副作用符合预期。"""
    with app.state.session_factory() as session:
        session.add(
            CodeRepository(
                repo_id="REPO-REMOTE-LEGACY-001",
                name="Legacy credential URL repository",
                provider="github",
                default_branch="main",
                remote_url="https://octocat:ghp_secret_token@github.com/acme/widget.git",
                status="active",
                metadata_json={},
                payload_json={},
            )
        )
        session.commit()

    response = client.get("/api/v1/code-repositories/REPO-REMOTE-LEGACY-001")

    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["remote_url"] == "https://github.com/acme/widget.git"
    assert detail["remote_url_display"] == "https://github.com/acme/widget.git"
    assert detail["remote_url_redacted"] is True
    assert "ghp_secret_token" not in str(detail)
