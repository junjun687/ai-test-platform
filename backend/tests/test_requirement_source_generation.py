from __future__ import annotations

import json
from io import BytesIO
from zipfile import ZipFile

from sqlalchemy import select

from ai_test_platform.application import result_analysis
from ai_test_platform.application.functional_case_generation import generate_functional_case_skill_output
from ai_test_platform.infrastructure.db.models.test_case import FunctionalCaseGenerationRun
from ai_test_platform.settings import Settings


def test_requirement_source_generate_functional_cases_worker(client, app):
    """覆盖需求源生成功能用例后台场景，断言状态码、持久化结果和副作用符合预期。"""
    source_response = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-GEN-LOGIN-001",
            "source_type": "prd",
            "title": "登录能力 PRD",
            "content_text": "用户可以使用正确账号密码登录系统，登录后进入首页。",
            "file_refs": [],
            "metadata": {"owner": "product"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert source_response.status_code == 201

    command_response = client.post(
        "/api/v1/requirement-sources/SRC-GEN-LOGIN-001/generate-functional-cases",
        json={"max_cases": 3, "language": "zh-CN"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert command_response.status_code == 202
    command = command_response.json()
    assert command["command_type"] == "generate_functional_cases"
    assert command["payload"]["source_id"] == "SRC-GEN-LOGIN-001"

    functional_response = client.get("/api/v1/functional-cases?source_id=SRC-GEN-LOGIN-001")
    assert functional_response.status_code == 200
    cases = functional_response.json()
    assert len(cases) == 3
    assert cases[0]["source_id"] == "SRC-GEN-LOGIN-001"
    assert all(case["review_status"] == "generated" for case in cases)
    assert all(case["business_steps"] for case in cases)
    titles = {case["title"] for case in cases}
    assert any("错误" in title or "异常" in title for title in titles)
    assert any("边界" in title or "空" in title or "锁定" in title for title in titles)

    commands_response = client.get("/api/v1/jobs/worker-commands?command_type=generate_functional_cases")
    assert commands_response.status_code == 200
    completed_command = commands_response.json()[0]
    assert completed_command["status"] == "completed"
    assert completed_command["result"]["created_count"] == 3
    generation_id = completed_command["result"]["generation_id"]

    generation_runs_response = client.get("/api/v1/requirement-sources/SRC-GEN-LOGIN-001/generation-runs")
    assert generation_runs_response.status_code == 200
    generation_runs = generation_runs_response.json()
    assert len(generation_runs) == 1
    assert generation_runs[0]["generation_id"] == generation_id
    assert generation_runs[0]["source_id"] == "SRC-GEN-LOGIN-001"
    assert generation_runs[0]["status"] == "completed"
    assert len(generation_runs[0]["raw_output"]["test_cases"]) == 3
    assert generation_runs[0]["raw_output"]["quality_gate"]["verdict"] == "NEEDS WORK"
    assert len(generation_runs[0]["coverage_matrix"]) == 3
    assert len(generation_runs[0]["open_questions"]) == 3
    assert generation_runs[0]["result"]["created_count"] == 3
    assert generation_runs[0]["result"]["warnings"]
    assert "TESTCASE_LLM_API_KEY" in generation_runs[0]["result"]["warnings"][0]
    assert {item["coverage_status"] for item in generation_runs[0]["coverage_matrix"]} == {"covered"}

    xlsx_export_response = client.get(
        f"/api/v1/requirement-sources/SRC-GEN-LOGIN-001/generation-runs/{generation_id}/export?format=xlsx"
    )
    assert xlsx_export_response.status_code == 200
    assert (
        xlsx_export_response.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert f"{generation_id}-test-cases.xlsx" in xlsx_export_response.headers["content-disposition"]
    with ZipFile(BytesIO(xlsx_export_response.content)) as archive:
        assert "xl/workbook.xml" in archive.namelist()
        assert "xl/worksheets/sheet1.xml" in archive.namelist()
        workbook_xml = archive.read("xl/workbook.xml").decode("utf-8")
        requirements_sheet_xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        test_points_sheet_xml = archive.read("xl/worksheets/sheet2.xml").decode("utf-8")
        cases_sheet_xml = archive.read("xl/worksheets/sheet3.xml").decode("utf-8")
        coverage_sheet_xml = archive.read("xl/worksheets/sheet4.xml").decode("utf-8")
        questions_sheet_xml = archive.read("xl/worksheets/sheet5.xml").decode("utf-8")
    assert "需求分析" in workbook_xml
    assert "测试点" in workbook_xml
    assert "测试用例" in workbook_xml
    assert "需求覆盖矩阵" in workbook_xml
    assert "待确认项" in workbook_xml
    assert "需求标题" in requirements_sheet_xml
    assert "测试点ID" in test_points_sheet_xml
    assert "用例编号" in cases_sheet_xml
    assert "TC-" in cases_sheet_xml
    assert "covered" in coverage_sheet_xml
    assert "证据类型" in questions_sheet_xml

    xmind_export_response = client.get(
        f"/api/v1/requirement-sources/SRC-GEN-LOGIN-001/generation-runs/{generation_id}/export?format=xmind"
    )
    assert xmind_export_response.status_code == 200
    assert xmind_export_response.headers["content-type"] == "application/vnd.xmind.workbook"
    assert f"{generation_id}-test-points.xmind" in xmind_export_response.headers["content-disposition"]
    with ZipFile(BytesIO(xmind_export_response.content)) as archive:
        assert {"content.json", "metadata.json", "manifest.json"}.issubset(set(archive.namelist()))
        content = json.loads(archive.read("content.json").decode("utf-8"))
        metadata = json.loads(archive.read("metadata.json").decode("utf-8"))
    assert metadata["source_id"] == "SRC-GEN-LOGIN-001"
    assert metadata["generation_id"] == generation_id
    content_text = json.dumps(content, ensure_ascii=False)
    assert "SRC-GEN-LOGIN-001 测试点" in content_text
    assert "测试点" in content_text
    assert "TC-" in content_text

    session_factory = app.state.session_factory
    with session_factory() as session:
        generation = session.scalar(
            select(FunctionalCaseGenerationRun).where(FunctionalCaseGenerationRun.generation_id == generation_id)
        )
        assert generation is not None
        assert generation.generation_mode == "deterministic_stub"
        assert len(generation.raw_output_json["test_cases"]) == 3
        assert generation.raw_output_json["quality_gate"]["verdict"] == "NEEDS WORK"
        assert len(generation.coverage_matrix_json) == 3
        assert len(generation.open_questions_json) == 3

    audit_response = client.get(
        "/api/v1/audit-events?resource_type=requirement_source&resource_id=SRC-GEN-LOGIN-001"
    )
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert "functional_case_generation_requested" in actions
    assert "functional_cases_generated" in actions

    metrics_response = client.get(
        "/api/v1/observability/metrics",
        headers={"X-Actor": "user:qa_lead", "X-Actor-Roles": "executor,qa_lead"},
    )
    assert metrics_response.status_code == 200
    counts = metrics_response.json()["counts"]
    assert counts["quality_functional_case_generation_runs_with_stub_fallback"] >= 1


def test_deterministic_functional_case_generation_expands_beyond_happy_path(tmp_path):
    """覆盖deterministic功能用例generationexpandsbeyondhappy路径场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(artifact_root=str(tmp_path / "artifacts"), testcase_llm_api_key=None)
    source = {
        "source_id": "SRC-DEMO-LOGIN-001",
        "source_type": "prd",
        "title": "登录能力 PRD",
        "content_text": "用户可以使用正确账号密码登录系统，登录后进入首页。",
        "file_refs": [],
        "metadata": {},
    }

    generated = generate_functional_case_skill_output(
        settings,
        source,
        max_cases=3,
        language="zh-CN",
    )

    assert generated.generation_mode == "deterministic_stub"
    assert generated.llm_model is None
    assert len(generated.test_cases) == 3
    assert len(generated.coverage_matrix) == 3
    assert len(generated.open_questions) == 3
    assert {item["coverage_status"] for item in generated.coverage_matrix} == {"covered"}

    titles = {case["title"] for case in generated.test_cases}
    assert any("成功" in title for title in titles)
    assert any("错误" in title or "异常" in title for title in titles)
    assert any("边界" in title or "空" in title or "锁定" in title for title in titles)


def test_deterministic_functional_case_generation_fills_requested_cross_cutting_cases(tmp_path):
    """覆盖deterministic功能用例generationfillsrequestedcrosscutting用例场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(artifact_root=str(tmp_path / "artifacts"), testcase_llm_api_key=None)
    source = {
        "source_id": "SRC-DEMO-APPROVAL-001",
        "source_type": "prd",
        "title": "审批流 PRD",
        "content_text": "主管可以审批或驳回申请，系统需要记录状态流转和审计日志。",
        "file_refs": [],
        "metadata": {},
    }

    generated = generate_functional_case_skill_output(
        settings,
        source,
        max_cases=6,
        language="zh-CN",
    )

    assert generated.generation_mode == "deterministic_stub"
    assert len(generated.test_cases) == 6
    assert len(generated.coverage_matrix) == 6
    assert len(generated.open_questions) == 6
    tags = {tag for case in generated.test_cases for tag in case["tags"]}
    assert {"permission_path", "audit_path", "idempotency_path"}.issubset(tags)
    assert len({case["case_id"] for case in generated.test_cases}) == 6


def test_functional_case_generation_ignores_placeholder_llm_keys(tmp_path, monkeypatch):
    """覆盖功能用例generationignoresplaceholderLLMkeys场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        testcase_llm_api_key="REPLACE_WITH_ROTATED_KEY",
        hercules_llm_model_api_key="REPLACE_WITH_ROTATED_KEY",
        hercules_llm_model="hercules-model",
        hercules_llm_model_base_url="https://hercules.example.com/v1",
    )
    source = {
        "source_id": "SRC-PLACEHOLDER-KEY-001",
        "source_type": "prd",
        "title": "登录能力 PRD",
        "content_text": "用户可以使用正确账号密码登录系统，登录后进入首页。",
        "file_refs": [],
        "metadata": {},
    }

    def fail_llm(*args, **kwargs):
        """替换真实调用并返回可控的failLLM结果，用于覆盖成功或异常分支。"""
        raise AssertionError("placeholder key should not invoke LLM")

    monkeypatch.setattr(result_analysis, "call_openai_compatible_chat_completion_json", fail_llm)

    generated = generate_functional_case_skill_output(
        settings,
        source,
        max_cases=2,
        language="zh-CN",
    )

    assert generated.generation_mode == "deterministic_stub"
    assert generated.llm_model is None
    assert len(generated.test_cases) == 2


def test_functional_case_generation_prefers_testcase_llm_over_hercules_llm(tmp_path, monkeypatch):
    """覆盖功能用例generationpreferstestcaseLLMoverHerculesLLM场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        testcase_llm_api_key="testcase-secret",
        testcase_llm_model="testcase-model",
        testcase_llm_base_url="https://testcase.example.com/v1",
        hercules_llm_model_api_key="hercules-secret",
        hercules_llm_model="hercules-model",
        hercules_llm_model_base_url="https://hercules.example.com/v1",
    )
    source = {
        "source_id": "SRC-LLM-PRECEDENCE-001",
        "source_type": "prd",
        "title": "登录能力 PRD",
        "content_text": "用户可以使用正确账号密码登录系统，登录后进入首页。",
        "file_refs": [],
        "metadata": {},
    }
    seen: dict[str, object] = {}

    def fake_llm(config, *, messages):
        """替换真实调用并返回可控的fakeLLM结果，用于覆盖成功或异常分支。"""
        seen["source"] = config.source
        seen["base_url"] = config.base_url
        seen["model"] = config.model
        seen["messages"] = messages
        return {
            "source_id": source["source_id"],
            "source_type": source["source_type"],
            "requirements": [
                {
                    "requirement_id": "REQ-LLM-001",
                    "title": "登录能力",
                    "description": "LLM generated requirement",
                }
            ],
            "test_points": [
                {
                    "test_point_id": "TP-LLM-001",
                    "requirement_id": "REQ-LLM-001",
                    "title": "主流程",
                    "risk": "medium",
                }
            ],
            "test_cases": [
                {
                    "case_id": "TC-LLM-001",
                    "requirement_id": "REQ-LLM-001",
                    "test_point_id": "TP-LLM-001",
                    "title": "正确凭证登录成功",
                    "description": "主流程",
                    "type": "ui",
                    "method": "blackbox",
                    "priority": "P1",
                    "automation_level": "e2e",
                    "automation_candidate": True,
                    "executor_hint": "hercules",
                    "preconditions": ["测试环境可访问"],
                    "steps": ["打开登录页", "输入正确账号密码", "提交登录"],
                    "expected_results": ["登录成功", "进入首页"],
                    "data_requirements": [],
                    "environment_requirements": [],
                    "assertions": [
                        {
                            "assertion_id": "AS-LLM-001",
                            "assertion_type": "llm_judge",
                            "target": "agent",
                            "expected": {"business_outcome": "logged_in"},
                            "required_evidence": ["junit_xml"],
                        }
                    ],
                    "risk_level": "low",
                    "risk_flags": ["read_only"],
                    "review_status": "generated",
                    "tags": ["generated", "auth"],
                }
            ],
            "coverage_matrix": [
                {
                    "requirement_id": "REQ-LLM-001",
                    "test_point_id": "TP-LLM-001",
                    "case_id": "TC-LLM-001",
                    "coverage_status": "covered",
                }
            ],
            "open_questions": [
                {
                    "question_id": "Q-LLM-001",
                    "question": "是否有统一会话保持策略？",
                    "impact": "影响登录覆盖范围",
                    "related_case_id": "TC-LLM-001",
                }
            ],
            "automation_candidates": [
                {
                    "case_id": "TC-LLM-001",
                    "recommendation": "recommended",
                    "automation_level": "e2e",
                    "reason": "主流程稳定",
                }
            ],
        }

    monkeypatch.setattr(result_analysis, "call_openai_compatible_chat_completion_json", fake_llm)

    generated = generate_functional_case_skill_output(
        settings,
        source,
        max_cases=3,
        language="zh-CN",
    )

    assert generated.generation_mode == "deepseek"
    assert generated.llm_model == "testcase-model"
    assert generated.raw_output["quality_gate"]["verdict"] == "NEEDS WORK"
    assert seen["source"] == "deepseek"
    assert seen["base_url"] == "https://testcase.example.com/v1"
    assert seen["model"] == "testcase-model"
    assert len(generated.test_cases) == 1
    assert generated.test_cases[0]["case_id"] == "TC-LLM-001"


def test_functional_case_generation_uses_hercules_llm_when_testcase_key_missing(tmp_path, monkeypatch):
    """覆盖功能用例generation使用HerculesLLM当testcasekey缺失场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(
        artifact_root=str(tmp_path / "artifacts"),
        testcase_llm_api_key=None,
        hercules_llm_model_api_key="hercules-secret",
        hercules_llm_model="hercules-model",
        hercules_llm_model_base_url="https://hercules.example.com/v1",
    )
    source = {
        "source_id": "SRC-HERCULES-LLM-001",
        "source_type": "prd",
        "title": "登录能力 PRD",
        "content_text": "用户可以使用正确账号密码登录系统，登录后进入首页。",
        "file_refs": [],
        "metadata": {},
    }
    seen: dict[str, object] = {}

    def fake_llm(config, *, messages):
        """替换真实调用并返回可控的fakeLLM结果，用于覆盖成功或异常分支。"""
        seen["source"] = config.source
        seen["base_url"] = config.base_url
        seen["model"] = config.model
        seen["messages"] = messages
        return {
            "source_id": source["source_id"],
            "source_type": source["source_type"],
            "requirements": [
                {
                    "requirement_id": "REQ-HERCULES-001",
                    "title": "登录能力",
                    "description": "Hercules LLM generated requirement",
                }
            ],
            "test_points": [
                {
                    "test_point_id": "TP-HERCULES-001",
                    "requirement_id": "REQ-HERCULES-001",
                    "title": "主流程",
                    "risk": "medium",
                }
            ],
            "test_cases": [
                {
                    "case_id": "TC-HERCULES-001",
                    "requirement_id": "REQ-HERCULES-001",
                    "test_point_id": "TP-HERCULES-001",
                    "title": "正确凭证登录成功",
                    "description": "主流程",
                    "type": "ui",
                    "method": "blackbox",
                    "priority": "P1",
                    "automation_level": "e2e",
                    "automation_candidate": True,
                    "executor_hint": "hercules",
                    "preconditions": ["测试环境可访问"],
                    "steps": ["打开登录页", "输入正确账号密码", "提交登录"],
                    "expected_results": ["登录成功", "进入首页"],
                    "data_requirements": [],
                    "environment_requirements": [],
                    "assertions": [
                        {
                            "assertion_id": "AS-HERCULES-001",
                            "assertion_type": "llm_judge",
                            "target": "agent",
                            "expected": {"business_outcome": "logged_in"},
                            "required_evidence": ["junit_xml"],
                        }
                    ],
                    "risk_level": "low",
                    "risk_flags": ["read_only"],
                    "review_status": "generated",
                    "tags": ["generated", "auth"],
                }
            ],
            "coverage_matrix": [
                {
                    "requirement_id": "REQ-HERCULES-001",
                    "test_point_id": "TP-HERCULES-001",
                    "case_id": "TC-HERCULES-001",
                    "coverage_status": "covered",
                }
            ],
            "open_questions": [],
            "quality_gate": {
                "verdict": "PASS",
                "reasons": ["Hercules LLM 已生成主流程用例"],
                "blocking_items": [],
                "next_actions": ["进入评审"],
            },
            "automation_candidates": [
                {
                    "case_id": "TC-HERCULES-001",
                    "recommendation": "recommended",
                    "automation_level": "e2e",
                    "reason": "主流程稳定",
                }
            ],
        }

    monkeypatch.setattr(result_analysis, "call_openai_compatible_chat_completion_json", fake_llm)

    generated = generate_functional_case_skill_output(
        settings,
        source,
        max_cases=3,
        language="zh-CN",
    )

    assert generated.generation_mode == "hercules_llm"
    assert generated.llm_model == "hercules-model"
    assert generated.raw_output["quality_gate"]["verdict"] == "PASS"
    assert seen["source"] == "hercules_llm"
    assert seen["base_url"] == "https://hercules.example.com/v1"
    assert seen["model"] == "hercules-model"
    assert len(generated.test_cases) == 1
    assert generated.test_cases[0]["case_id"] == "TC-HERCULES-001"


def test_requirement_source_generation_skips_existing_cases(client):
    """覆盖需求源generationskipsexisting用例场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-GEN-SKIP-001",
            "source_type": "prd",
            "title": "重复生成 PRD",
            "content_text": "用户可以查看个人资料。",
            "file_refs": [],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 201

    first = client.post(
        "/api/v1/requirement-sources/SRC-GEN-SKIP-001/generate-functional-cases",
        json={"max_cases": 1, "language": "zh-CN"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert first.status_code == 202

    second = client.post(
        "/api/v1/requirement-sources/SRC-GEN-SKIP-001/generate-functional-cases",
        json={"max_cases": 1, "language": "zh-CN"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert second.status_code == 202

    commands = client.get("/api/v1/jobs/worker-commands?command_type=generate_functional_cases").json()
    assert commands[0]["result"]["created_count"] == 0
    assert commands[0]["result"]["skipped_count"] == 1

    cases = client.get("/api/v1/functional-cases?source_id=SRC-GEN-SKIP-001").json()
    assert len(cases) == 1


def test_requirement_source_generation_runs_returns_404_for_missing_source(client):
    """覆盖需求源generation运行返回404用于缺失源场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.get("/api/v1/requirement-sources/SRC-GEN-MISSING/generation-runs")
    assert response.status_code == 404


def test_delete_requirement_source_hides_generated_cases_and_runs(client):
    """覆盖delete需求源hidesgenerated用例和运行场景，断言状态码、持久化结果和副作用符合预期。"""
    source_id = "SRC-GEN-DELETE-001"
    source_response = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": source_id,
            "source_type": "prd",
            "title": "删除验证 PRD",
            "content_text": "用户可以提交审批申请，系统生成对应功能用例。",
            "file_refs": [],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert source_response.status_code == 201

    command_response = client.post(
        f"/api/v1/requirement-sources/{source_id}/generate-functional-cases",
        json={"max_cases": 2, "language": "zh-CN"},
        headers={"X-Actor": "user:qa_lead"},
    )
    assert command_response.status_code == 202
    command_id = command_response.json()["command_id"]
    commands_response = client.get("/api/v1/jobs/worker-commands?command_type=generate_functional_cases")
    assert commands_response.status_code == 200
    completed_command = next(item for item in commands_response.json() if item["command_id"] == command_id)
    generation_id = completed_command["result"]["generation_id"]
    assert client.get(f"/api/v1/functional-cases?source_id={source_id}").json()
    assert client.get(f"/api/v1/requirement-sources/{source_id}/generation-runs").json()

    delete_response = client.delete(
        f"/api/v1/requirement-sources/{source_id}",
        headers={"X-Actor": "user:qa_lead"},
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["deleted_at"] is not None

    assert client.get(f"/api/v1/requirement-sources/{source_id}").status_code == 404
    sources = client.get("/api/v1/requirement-sources").json()
    assert source_id not in {source["source_id"] for source in sources}
    assert client.get(f"/api/v1/functional-cases?source_id={source_id}").json() == []
    assert client.get(f"/api/v1/requirement-sources/{source_id}/generation-runs").status_code == 404
    assert (
        client.get(
            f"/api/v1/requirement-sources/{source_id}/generation-runs/{generation_id}/export?format=xlsx"
        ).status_code
        == 404
    )

    audit_response = client.get(f"/api/v1/audit-events?resource_type=requirement_source&resource_id={source_id}")
    assert audit_response.status_code == 200
    assert "requirement_source_deleted" in {item["action"] for item in audit_response.json()}
