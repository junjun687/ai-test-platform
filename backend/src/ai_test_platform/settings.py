"""Runtime configuration for the backend service.

Settings are read from environment variables and ``.env``. Keep defaults safe
for local development; deployment-specific secrets should be provided through
environment variables or the managed secrets env file.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PLACEHOLDER_SECRET_VALUES = {
    "REPLACE_WITH_ROTATED_KEY",
    "REPLACE_WITH_ROTATED_SECRET",
    "REPLACE_WITH_ROTATED_TOKEN",
    "YOUR_API_KEY",
    "YOUR_TOKEN",
    "YOUR_SECRET",
    "CHANGEME",
    "CHANGE_ME",
}


def is_configured_secret(value: str | None) -> bool:
    """判断密钥配置是否为真实值，过滤空值和占位符以决定能否启用外部能力。"""
    if value is None:
        return False
    normalized = value.strip()
    if not normalized:
        return False
    upper = normalized.upper()
    return upper not in PLACEHOLDER_SECRET_VALUES and not upper.startswith("REPLACE_WITH_")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Application / API.
    app_name: str = "ai-test-platform"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"
    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # PROJECT_FIXED_NOW is intentionally project-scoped, not system clock
    # mutation. It lets demos/tests display a deterministic current time.
    project_fixed_now: str | None = Field(default=None, validation_alias="PROJECT_FIXED_NOW")

    # Artifact storage can be local for development or S3-compatible for shared
    # environments. Paths are validated against artifact_root before serving.
    artifact_root: str = "./artifacts"
    artifact_storage_backend: Literal["filesystem", "s3"] = Field(
        default="filesystem",
        validation_alias="ARTIFACT_STORAGE_BACKEND",
    )
    artifact_storage_bucket: str | None = Field(default=None, validation_alias="ARTIFACT_STORAGE_BUCKET")
    artifact_storage_prefix: str = Field(default="artifacts", validation_alias="ARTIFACT_STORAGE_PREFIX")
    artifact_storage_endpoint_url: str | None = Field(
        default=None,
        validation_alias="ARTIFACT_STORAGE_ENDPOINT_URL",
    )
    artifact_storage_region: str | None = Field(default=None, validation_alias="ARTIFACT_STORAGE_REGION")
    artifact_storage_access_key_id: str | None = Field(
        default=None,
        validation_alias="ARTIFACT_STORAGE_ACCESS_KEY_ID",
    )
    artifact_storage_secret_access_key: str | None = Field(
        default=None,
        validation_alias="ARTIFACT_STORAGE_SECRET_ACCESS_KEY",
    )
    artifact_storage_session_token: str | None = Field(
        default=None,
        validation_alias="ARTIFACT_STORAGE_SESSION_TOKEN",
    )

    # The desktop workbench reads immutable schema/example contracts from this
    # root while execution output remains under artifact_root.
    workbench_asset_root: str = Field(default=".", validation_alias="WORKBENCH_ASSET_ROOT")

    # Authentication / authorization. In local mode dev headers can identify an
    # actor; when AUTH_REQUIRED=true callers must send a valid bearer token.
    auth_default_tenant_id: str = Field(default="default", validation_alias="AUTH_DEFAULT_TENANT_ID")
    default_trace_actor: str = "system:bootstrap"
    auth_required: bool = Field(default=False, validation_alias="AUTH_REQUIRED")
    auth_dev_headers_enabled: bool = Field(default=True, validation_alias="AUTH_DEV_HEADERS_ENABLED")
    auth_token_map_json: str | None = Field(default=None, validation_alias="AUTH_TOKEN_MAP_JSON")
    auth_oidc_issuer: str | None = Field(default=None, validation_alias="AUTH_OIDC_ISSUER")
    auth_oidc_audience: str | None = Field(default=None, validation_alias="AUTH_OIDC_AUDIENCE")
    auth_oidc_jwks_url: str | None = Field(default=None, validation_alias="AUTH_OIDC_JWKS_URL")
    auth_oidc_discovery_url: str | None = Field(default=None, validation_alias="AUTH_OIDC_DISCOVERY_URL")
    auth_oidc_subject_claim: str = Field(default="sub", validation_alias="AUTH_OIDC_SUBJECT_CLAIM")
    auth_oidc_email_claim: str = Field(default="email", validation_alias="AUTH_OIDC_EMAIL_CLAIM")
    auth_oidc_roles_claim: str = Field(default="roles", validation_alias="AUTH_OIDC_ROLES_CLAIM")
    auth_oidc_tenant_claim: str = Field(default="tenant_id", validation_alias="AUTH_OIDC_TENANT_CLAIM")
    auth_oidc_algorithms: str = Field(default="RS256", validation_alias="AUTH_OIDC_ALGORITHMS")
    auth_jwt_hs256_secret: str | None = Field(default=None, validation_alias="AUTH_JWT_HS256_SECRET")

    # Execution adapters and LLM-backed generation.
    hercules_enabled: bool = Field(default=False, validation_alias="HERCULES_ENABLED")
    hercules_command: str = Field(default="testzeus-hercules", validation_alias="HERCULES_COMMAND")
    hercules_cli_cwd: str | None = Field(default=None, validation_alias="HERCULES_CLI_CWD")
    hercules_timeout_seconds: int = Field(default=1800, validation_alias="HERCULES_TIMEOUT_SECONDS")
    hercules_llm_model: str | None = Field(default=None, validation_alias="HERCULES_LLM_MODEL")
    hercules_llm_model_api_key: str | None = Field(default=None, validation_alias="HERCULES_LLM_MODEL_API_KEY")
    hercules_llm_model_api_type: str | None = Field(default=None, validation_alias="HERCULES_LLM_MODEL_API_TYPE")
    hercules_llm_model_base_url: str | None = Field(default=None, validation_alias="HERCULES_LLM_MODEL_BASE_URL")
    hercules_llm_temperature: float | None = Field(default=None, validation_alias="HERCULES_LLM_TEMPERATURE")
    playwright_agent_enabled: bool = Field(default=False, validation_alias="PLAYWRIGHT_AGENT_ENABLED")
    playwright_agent_command: str = Field(default="npx -y @playwright/cli", validation_alias="PLAYWRIGHT_AGENT_COMMAND")
    playwright_agent_cli_cwd: str | None = Field(default=None, validation_alias="PLAYWRIGHT_AGENT_CLI_CWD")
    playwright_agent_timeout_seconds: int = Field(default=300, validation_alias="PLAYWRIGHT_AGENT_TIMEOUT_SECONDS")
    playwright_node_path: str | None = Field(default=None, validation_alias="PLAYWRIGHT_NODE_PATH")
    playwright_runner_path: str | None = Field(default=None, validation_alias="PLAYWRIGHT_RUNNER_PATH")
    playwright_browsers_path: str | None = Field(default=None, validation_alias="PLAYWRIGHT_BROWSERS_PATH")
    playwright_mcp_config_enabled: bool = Field(default=True, validation_alias="PLAYWRIGHT_MCP_CONFIG_ENABLED")
    playwright_mcp_command: str = Field(default="npx", validation_alias="PLAYWRIGHT_MCP_COMMAND")
    playwright_mcp_args: str = Field(default="-y @playwright/mcp@latest", validation_alias="PLAYWRIGHT_MCP_ARGS")
    playwright_mcp_port: int | None = Field(default=None, validation_alias="PLAYWRIGHT_MCP_PORT")
    embedded_worker_enabled: bool = Field(default=False, validation_alias="EMBEDDED_WORKER_ENABLED")
    embedded_worker_id: str = Field(default="desktop-sidecar", validation_alias="EMBEDDED_WORKER_ID")
    embedded_worker_poll_interval_seconds: float = Field(
        default=0.2,
        validation_alias="EMBEDDED_WORKER_POLL_INTERVAL_SECONDS",
    )
    embedded_worker_recover_interrupted: bool = Field(
        default=True,
        validation_alias="EMBEDDED_WORKER_RECOVER_INTERRUPTED",
    )
    testcase_skill_path: str = Field(
        default="~/.claude/agents/function-case.md",
        validation_alias="TESTCASE_SKILL_PATH",
    )
    testcase_agent_path: str = Field(
        default="~/.claude/agents/testcase-agent.md",
        validation_alias="TESTCASE_AGENT_PATH",
    )
    testcase_llm_base_url: str = Field(default="https://api.deepseek.com", validation_alias="TESTCASE_LLM_BASE_URL")
    testcase_llm_api_key: str | None = Field(default=None, validation_alias="TESTCASE_LLM_API_KEY")
    testcase_llm_model: str = Field(default="deepseek-v4-flash", validation_alias="TESTCASE_LLM_MODEL")
    testcase_llm_temperature: float = Field(default=0.1, validation_alias="TESTCASE_LLM_TEMPERATURE")
    testcase_llm_timeout_seconds: int = Field(default=120, validation_alias="TESTCASE_LLM_TIMEOUT_SECONDS")
    testcase_generation_max_cases: int = Field(default=20, validation_alias="TESTCASE_GENERATION_MAX_CASES")

    # Code repair integrations and webhook status synchronization.
    code_repair_secret_map_json: str | None = Field(default=None, validation_alias="CODE_REPAIR_SECRET_MAP_JSON")
    code_repair_git_author_name: str = Field(default="AI Test Platform", validation_alias="CODE_REPAIR_GIT_AUTHOR_NAME")
    code_repair_git_author_email: str = Field(
        default="ai-test-platform@example.local",
        validation_alias="CODE_REPAIR_GIT_AUTHOR_EMAIL",
    )
    code_repair_git_timeout_seconds: int = Field(default=120, validation_alias="CODE_REPAIR_GIT_TIMEOUT_SECONDS")
    code_repair_api_timeout_seconds: int = Field(default=30, validation_alias="CODE_REPAIR_API_TIMEOUT_SECONDS")
    code_repair_status_sync_interval_seconds: int = Field(
        default=0,
        validation_alias="CODE_REPAIR_STATUS_SYNC_INTERVAL_SECONDS",
    )
    code_repair_status_sync_limit: int = Field(default=50, validation_alias="CODE_REPAIR_STATUS_SYNC_LIMIT")
    code_repair_status_sync_statuses: str | None = Field(
        default=None,
        validation_alias="CODE_REPAIR_STATUS_SYNC_STATUSES",
    )
    code_repair_github_webhook_secret: str | None = Field(
        default=None,
        validation_alias="CODE_REPAIR_GITHUB_WEBHOOK_SECRET",
    )
    code_repair_gitlab_webhook_secret: str | None = Field(
        default=None,
        validation_alias="CODE_REPAIR_GITLAB_WEBHOOK_SECRET",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """从环境和配置文件加载应用配置，并缓存给服务启动和依赖注入使用。"""
    return Settings()
