from __future__ import annotations

from io import BytesIO
from zipfile import ZipFile


def test_requirement_functional_case_and_executable_spec_chain(client):
    """覆盖需求功能用例和可执行规格chain场景，断言状态码、持久化结果和副作用符合预期。"""
    source_response = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-PRD-LOGIN-001",
            "source_type": "prd",
            "title": "登录能力 PRD",
            "content_text": "用户可以使用正确账号密码登录系统。",
            "file_refs": ["prd/login.md"],
            "metadata": {"owner": "product"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert source_response.status_code == 201
    source = source_response.json()
    assert source["source_id"] == "SRC-PRD-LOGIN-001"

    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-LOGIN-001",
            "version": 1,
            "source_id": source["source_id"],
            "requirement_id": "REQ-LOGIN-001",
            "test_point_id": "TP-LOGIN-SUCCESS",
            "title": "普通用户使用正确账号密码登录成功",
            "scenario": "验证登录主路径。",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "generated",
            "preconditions": ["测试账号存在且未锁定"],
            "business_steps": ["打开登录入口", "输入正确账号密码", "提交登录"],
            "expected_results": ["登录成功", "进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-LOGIN-001",
                    "assertion_type": "business_outcome",
                    "expected": {"state": "logged_in"},
                    "required_evidence": ["junit_xml", "screenshot"],
                }
            ],
            "data_requirements": ["normal_user_account"],
            "environment_requirements": ["web_test_env"],
            "tags": ["login", "smoke"],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201
    functional_case = functional_response.json()
    assert functional_case["functional_case_id"] == "FC-LOGIN-001"
    assert "executor" not in functional_case

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-LOGIN-UI-001",
            "functional_case_id": functional_case["functional_case_id"],
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "compiled_artifact": {"feature_file_name": "login.feature"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201
    spec = spec_response.json()
    assert spec["spec_id"] == "XSPEC-LOGIN-UI-001"
    assert spec["functional_case_id"] == "FC-LOGIN-001"
    assert spec["channel"] == "ui"
    assert spec["executor"] == "hercules"

    source_list = client.get("/api/v1/requirement-sources?source_type=prd")
    assert source_list.status_code == 200
    assert source_list.json()[0]["source_id"] == source["source_id"]

    functional_list = client.get("/api/v1/functional-cases?source_id=SRC-PRD-LOGIN-001")
    assert functional_list.status_code == 200
    assert functional_list.json()[0]["functional_case_id"] == functional_case["functional_case_id"]

    export_response = client.get("/api/v1/functional-cases/export?source_id=SRC-PRD-LOGIN-001")
    assert export_response.status_code == 200
    assert export_response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "SRC-PRD-LOGIN-001-test-cases.xlsx" in export_response.headers["content-disposition"]
    with ZipFile(BytesIO(export_response.content)) as archive:
        workbook_xml = archive.read("xl/workbook.xml").decode("utf-8")
        sheet_xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "测试用例导入模板" in workbook_xml
    assert "用例目录" in sheet_xml
    assert "普通用户使用正确账号密码登录成功" in sheet_xml
    assert "测试账号存在且未锁定" in sheet_xml

    spec_list = client.get("/api/v1/executable-specs?functional_case_id=FC-LOGIN-001")
    assert spec_list.status_code == 200
    assert spec_list.json()[0]["spec_id"] == spec["spec_id"]

    run_response = client.post(
        "/api/v1/execution-runs",
        json={
            "executable_spec_id": spec["spec_id"],
            "require_functional_case_lineage": True,
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert run_response.status_code == 201
    run = run_response.json()
    assert run["executable_spec_id"] == spec["spec_id"]
    assert run["functional_case_id"] == functional_case["functional_case_id"]
    assert run["case_id"] == functional_case["functional_case_id"]
    assert run["metrics"]["lineage_required"] is True
    assert run["metrics"]["functional_case_traceability"]["requirement_id"] == "REQ-LOGIN-001"
    assert run["metrics"]["functional_case_traceability"]["test_point_id"] == "TP-LOGIN-SUCCESS"
    assert run["metrics"]["functional_case_traceability"]["business_steps"] == [
        "打开登录入口",
        "输入正确账号密码",
        "提交登录",
    ]

    audit_response = client.get("/api/v1/audit-events?resource_type=executable_spec&resource_id=XSPEC-LOGIN-UI-001")
    assert audit_response.status_code == 200
    assert audit_response.json()[0]["action"] == "executable_spec_created"


def test_ui_automation_requires_functional_case_lineage_when_requested(client, test_case_payload):
    """覆盖uiautomation要求功能用例血缘当requested场景，断言状态码、持久化结果和副作用符合预期。"""
    create_case = client.post(
        "/api/v1/test-cases",
        json=test_case_payload.model_dump(mode="json"),
        headers={"X-Actor": "user:qa_lead"},
    )
    assert create_case.status_code == 201

    response = client.post(
        "/api/v1/execution-runs",
        json={
            "case_id": "TC-LOGIN-001",
            "case_version": 1,
            "env_id": "web_test_env",
            "data_bundle_ids": ["normal_user_account"],
            "require_functional_case_lineage": True,
            "status": "queued",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 400
    assert "must start from executable_spec_id derived from a functional test case" in response.json()["detail"]


def test_executable_spec_requires_existing_functional_case(client):
    """覆盖可执行规格要求existing功能用例场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/executable-specs",
        json={
            "functional_case_id": "FC-MISSING",
            "functional_case_version": 1,
            "channel": "api",
            "executor": "api_direct",
            "format": "openapi_flow",
            "status": "generated",
            "data_bundle_ids": [],
            "compiled_artifact": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 404


def test_executable_spec_delete_removes_from_list_and_get(client):
    """覆盖可执行规格deleteremoves从列表和get场景，断言状态码、持久化结果和副作用符合预期。"""
    source_response = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-SPEC-DELETE-001",
            "source_type": "prd",
            "title": "删除执行规格 PRD",
            "content_text": "用于验证执行规格删除。",
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert source_response.status_code == 201

    functional_response = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-SPEC-DELETE-001",
            "version": 1,
            "source_id": "SRC-SPEC-DELETE-001",
            "requirement_id": "REQ-SPEC-DELETE-001",
            "test_point_id": "TP-SPEC-DELETE-001",
            "title": "可删除执行规格用例",
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": [],
            "business_steps": ["进入执行规格列表"],
            "expected_results": ["可删除指定执行规格"],
            "assertions": [],
            "data_requirements": [],
            "environment_requirements": [],
            "tags": [],
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert functional_response.status_code == 201

    spec_response = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-DELETE-001",
            "functional_case_id": "FC-SPEC-DELETE-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "compiled_artifact": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert spec_response.status_code == 201

    delete_response = client.delete("/api/v1/executable-specs/XSPEC-DELETE-001", headers={"X-Actor": "user:qa_lead"})
    assert delete_response.status_code == 200
    assert delete_response.json()["spec_id"] == "XSPEC-DELETE-001"

    assert client.get("/api/v1/executable-specs/XSPEC-DELETE-001").status_code == 404
    list_response = client.get("/api/v1/executable-specs?functional_case_id=FC-SPEC-DELETE-001")
    assert list_response.status_code == 200
    assert list_response.json() == []

    audit_response = client.get("/api/v1/audit-events?resource_type=executable_spec&resource_id=XSPEC-DELETE-001")
    assert audit_response.status_code == 200
    assert "executable_spec_deleted" in {event["action"] for event in audit_response.json()}
