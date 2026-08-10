from __future__ import annotations


def _create_functional_case(client, functional_case_id: str = "FC-DERIVE-001") -> dict:
    """准备创建功能用例测试数据，供后续 API 调用、worker 流程或断言复用。"""
    response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": functional_case_id,
            "version": 1,
            "source_id": None,
            "requirement_id": "REQ-DERIVE-001",
            "test_point_id": "TP-DERIVE-001",
            "title": "用户提交订单成功",
            "scenario": "验证订单主流程。",
            "priority": "P1",
            "risk_level": "medium",
            "review_status": "generated",
            "preconditions": ["用户已登录"],
            "business_steps": ["选择商品", "提交订单"],
            "expected_results": ["订单创建成功"],
            "assertions": [
                {
                    "assertion_id": "FA-DERIVE-001",
                    "assertion_type": "business_outcome",
                    "expected": {"order_status": "created"},
                    "required_evidence": ["junit_xml", "screenshot"],
                }
            ],
            "data_requirements": ["normal_user"],
            "environment_requirements": ["web_test"],
            "tags": ["generated"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 201
    return response.json()


def test_functional_case_review_then_batch_derive_executable_specs(client):
    """覆盖功能用例复核再batch派生可执行规格场景，断言状态码、持久化结果和副作用符合预期。"""
    functional_case = _create_functional_case(client)

    blocked = client.post(
        "/api/v1/functional-cases/derive-executable-specs",
        json={
            "functional_case_ids": [functional_case["functional_case_id"]],
            "channels": ["ui", "api"],
            "env_id": "ENV-WEB",
            "data_bundle_ids": ["DATA-USER"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert blocked.status_code == 200
    blocked_result = blocked.json()
    assert blocked_result["created_count"] == 0
    assert blocked_result["skipped"][0]["reason"] == "review_status_generated_not_allowed"

    review = client.post(
        f"/api/v1/functional-cases/{functional_case['functional_case_id']}/review",
        json={"review_status": "approved", "reviewer_notes": "主流程确认可自动化"},
        headers={"X-Actor": "user:reviewer", "X-Actor-Roles": "reviewer"},
    )
    assert review.status_code == 200
    reviewed_case = review.json()
    assert reviewed_case["review_status"] == "approved"

    derived = client.post(
        "/api/v1/functional-cases/derive-executable-specs",
        json={
            "functional_case_ids": [functional_case["functional_case_id"]],
            "channels": ["ui", "api", "mobile_native"],
            "env_id": "ENV-WEB",
            "data_bundle_ids": ["DATA-USER"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert derived.status_code == 200
    result = derived.json()
    assert result["created_count"] == 3
    assert result["skipped_count"] == 0
    by_channel = {item["channel"]: item for item in result["created_specs"]}
    assert by_channel["ui"]["executor"] == "playwright_agent"
    assert by_channel["ui"]["format"] == "playwright_agent_flow"
    assert by_channel["api"]["executor"] == "api_direct"
    assert by_channel["api"]["format"] == "openapi_flow"
    assert by_channel["mobile_native"]["executor"] == "appium"
    assert by_channel["mobile_native"]["format"] == "appium_flow"
    assert by_channel["ui"]["compiled_artifact"]["traceability"]["functional_case_id"] == functional_case["functional_case_id"]

    repeated = client.post(
        "/api/v1/functional-cases/derive-executable-specs",
        json={
            "functional_case_ids": [functional_case["functional_case_id"]],
            "channels": ["ui", "api", "mobile_native"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert repeated.status_code == 200
    repeated_result = repeated.json()
    assert repeated_result["created_count"] == 0
    assert repeated_result["skipped_count"] == 3
    assert {item["reason"] for item in repeated_result["skipped"]} == {"executable_spec_already_exists"}

    review_audit = client.get(
        f"/api/v1/audit-events?resource_type=functional_test_case&resource_id={functional_case['functional_case_id']}"
    )
    assert review_audit.status_code == 200
    assert "functional_test_case_reviewed" in {event["action"] for event in review_audit.json()}

    derivation_audit = client.get("/api/v1/audit-events?resource_type=executable_spec_derivation")
    assert derivation_audit.status_code == 200
    assert derivation_audit.json()[0]["action"] == "executable_specs_derived"


def test_functional_case_review_missing_case_returns_404(client):
    """覆盖功能用例复核缺失用例返回404场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/functional-cases/FC-MISSING/review",
        json={"review_status": "reviewed"},
        headers={"X-Actor": "user:reviewer", "X-Actor-Roles": "reviewer"},
    )
    assert response.status_code == 404
