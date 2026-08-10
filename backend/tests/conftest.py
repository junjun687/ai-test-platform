from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from ai_test_platform.api.schemas import AssertionCreate, TestCaseCreate
from ai_test_platform.domain.enums import (
    AutomationLevel,
    ExecutorHint,
    ReviewStatus,
    TestCaseMethod,
    TestCasePriority,
    TestCaseType,
)
from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.infrastructure.db.models.ci import CiCdIntegration
from ai_test_platform.infrastructure.db.models.governance import Executor, ExecutorSupportedType
from ai_test_platform.infrastructure.db.models.test_case import DataBundle, EnvProfile
from ai_test_platform.main import create_app
from ai_test_platform.settings import Settings


@pytest.fixture()
def app(tmp_path):
    """装配绑定测试数据库和依赖覆盖的 FastAPI 测试客户端。"""
    database_path = tmp_path / "ai_test_platform.db"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{database_path}",
        artifact_root=str(tmp_path / "artifacts"),
    )
    application = create_app(settings)
    engine = application.state.engine
    assert engine is not None
    Base.metadata.create_all(bind=engine)

    session_factory = application.state.session_factory
    assert session_factory is not None
    with session_factory() as session:
        seed_reference_data(session)

    return application


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    """装配绑定测试数据库和依赖覆盖的 FastAPI 测试客户端。"""
    with TestClient(app) as test_client:
        yield test_client


def seed_reference_data(session: Session) -> None:
    """准备seedreference数据测试数据，供后续 API 调用、worker 流程或断言复用。"""
    session.add(
        EnvProfile(
            env_id="web_test_env",
            name="Web Test Environment",
            base_url="https://test.example.com",
            app_type="web",
            executor="hercules",
            browser_json={"type": "chromium", "headless": True},
            evidence_json={"screenshots": True, "video": True, "network": True},
            secrets_json={"test_account_pool": "secret_ref:accounts/web/normal"},
            health_checks_json=[],
            risk_policy_json={"allow_write": True, "allow_delete": False, "allow_payment": False, "allow_production": False},
            allow_write=True,
            allow_delete=False,
            allow_payment=False,
            allow_production=False,
            payload_json={"env_id": "web_test_env"},
        )
    )
    session.add(
        EnvProfile(
            env_id="mobile_test_env",
            name="Mobile Test Environment",
            base_url="app://mobile-test",
            app_type="mobile_native",
            executor="appium",
            browser_json={"type": "chromium", "headless": True},
            evidence_json={"screenshots": True, "video": True, "network": False},
            secrets_json={},
            health_checks_json=[],
            risk_policy_json={"allow_write": False, "allow_delete": False, "allow_payment": False, "allow_production": False},
            allow_write=False,
            allow_delete=False,
            allow_payment=False,
            allow_production=False,
            payload_json={"env_id": "mobile_test_env"},
        )
    )
    session.add(
        DataBundle(
            data_bundle_id="normal_user_account",
            scope="case",
            data_type="account_pool",
            values_json={"username": "secret_ref:accounts/normal_user/username"},
            files_json=[],
            setup_json={"strategy": "reuse"},
            teardown_json={"strategy": "none"},
            isolation_json={"namespace": "run_id", "unique_suffix": True},
            status="ready",
            payload_json={"data_bundle_id": "normal_user_account"},
        )
    )
    for executor_name, status, supported_types in [
        ("playwright_agent", "enabled", ["ui", "mobile_web"]),
        ("hercules", "enabled", ["ui", "api", "mobile_web", "security", "sql", "performance"]),
        ("appium", "enabled", ["mobile_native"]),
        ("unit_runner", "enabled", ["unit", "integration", "whitebox"]),
        ("api_direct", "pilot", ["api", "integration"]),
    ]:
        executor = Executor(
            executor_name=executor_name,
            status=status,
            owner="qa-platform",
            config_ref=f"executor-config/{executor_name}",
            metadata_json={},
        )
        executor.supported_types = [ExecutorSupportedType(case_type=case_type) for case_type in supported_types]
        session.add(executor)

    session.add(
        CiCdIntegration(
            integration_id="CI-SMOKE-001",
            provider="github_actions",
            trigger="pull_request",
            suite_id="SUITE-SMOKE-WEB-MOBILE-001",
            gates_json={"block_on_failure": True, "require_approval_for_high_risk": True},
            reporting_json={"status_check": True, "junit_artifact": True, "html_report": True, "evidence_manifest": True},
        )
    )
    session.commit()


@pytest.fixture()
def test_case_payload() -> TestCaseCreate:
    """覆盖用例payload场景，断言状态码、持久化结果和副作用符合预期。"""
    return TestCaseCreate(
        case_id="TC-LOGIN-001",
        version=1,
        requirement_id="REQ-LOGIN-001",
        test_point_id="TP-LOGIN-001",
        title="已注册用户使用正确账号密码登录成功",
        description="验证普通用户可以通过手机号和密码登录 Web 测试环境。",
        type=TestCaseType.UI,
        method=TestCaseMethod.BLACKBOX,
        priority=TestCasePriority.P1,
        automation_level=AutomationLevel.E2E,
        automation_candidate=True,
        executor_hint=ExecutorHint.HERCULES,
        preconditions=["Web 测试环境可访问", "普通测试账号存在且未锁定"],
        steps=["打开登录页", "输入普通测试账号的手机号", "输入普通测试账号的密码", "点击登录按钮"],
        expected_results=["页面跳转到首页", "首页显示当前用户姓名"],
        data_requirements=["normal_user_account"],
        environment_requirements=["web_test_env"],
        assertions=[
            AssertionCreate(
                assertion_id="AS-LOGIN-001",
                assertion_type="url_contains",
                target="ui",
                expected={"contains": "/home"},
                required_evidence=["screenshot", "junit_xml"],
            )
        ],
        risk_level="low",
        risk_flags=["read_only"],
        review_status=ReviewStatus.REVIEWED,
        tags=["smoke", "login", "web"],
    )
