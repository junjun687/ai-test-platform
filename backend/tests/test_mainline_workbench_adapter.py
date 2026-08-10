from __future__ import annotations


class _RunningSupervisor:
    running = True

    def __init__(self) -> None:
        self.wake_count = 0

    def wake(self) -> None:
        self.wake_count += 1


def test_generation_wakes_persistent_worker_without_inline_duplicate(client, app):
    source = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-DESKTOP-SUPERVISOR-001",
            "source_type": "prd",
            "title": "持久 Worker 调度需求",
            "content_text": "用户可以登录系统。",
            "file_refs": [],
            "metadata": {"origin": "desktop_mainline"},
        },
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "qa_lead"},
    )
    assert source.status_code == 201, source.text

    supervisor = _RunningSupervisor()
    app.state.worker_supervisor = supervisor
    command = client.post(
        "/api/v1/requirement-sources/SRC-DESKTOP-SUPERVISOR-001/generate-functional-cases",
        json={"max_cases": 2, "language": "zh-CN"},
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "qa_lead"},
    )
    assert command.status_code == 202, command.text
    assert command.json()["status"] == "queued"
    assert supervisor.wake_count == 1
    assert client.get("/api/v1/functional-cases?source_id=SRC-DESKTOP-SUPERVISOR-001").json() == []


def test_executable_spec_run_is_visible_and_controllable_from_workbench(client, app):
    source = client.post(
        "/api/v1/requirement-sources",
        json={
            "source_id": "SRC-DESKTOP-MAINLINE-001",
            "source_type": "prd",
            "title": "桌面主流程登录需求",
            "content_text": "普通用户可以使用正确账号密码登录。",
            "file_refs": [],
            "metadata": {"origin": "desktop_mainline"},
        },
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "qa_lead"},
    )
    assert source.status_code == 201, source.text

    functional_case = client.post(
        "/api/v1/functional-cases",
        json={
            "functional_case_id": "FC-DESKTOP-MAINLINE-001",
            "version": 1,
            "source_id": source.json()["source_id"],
            "requirement_id": "REQ-DESKTOP-MAINLINE-001",
            "test_point_id": "TP-DESKTOP-MAINLINE-001",
            "title": "普通用户登录成功",
            "scenario": "验证登录主流程。",
            "priority": "P1",
            "risk_level": "medium",
            "review_status": "generated",
            "preconditions": ["Web 测试环境可访问"],
            "business_steps": ["打开登录页", "输入正确账号密码", "提交登录"],
            "expected_results": ["进入首页"],
            "assertions": [
                {
                    "assertion_id": "FA-DESKTOP-MAINLINE-001",
                    "assertion_type": "business_outcome",
                    "expected": {"logged_in": True},
                    "required_evidence": ["junit_xml"],
                }
            ],
            "data_requirements": [],
            "environment_requirements": ["web_test_env"],
            "tags": ["desktop_mainline", "login"],
        },
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "qa_lead"},
    )
    assert functional_case.status_code == 201, functional_case.text

    review = client.post(
        "/api/v1/functional-cases/FC-DESKTOP-MAINLINE-001/review",
        json={"review_status": "approved", "reviewer_notes": "桌面工作台审核通过"},
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "reviewer"},
    )
    assert review.status_code == 200, review.text

    spec = client.post(
        "/api/v1/executable-specs",
        json={
            "spec_id": "XSPEC-DESKTOP-MAINLINE-001",
            "functional_case_id": "FC-DESKTOP-MAINLINE-001",
            "functional_case_version": 1,
            "channel": "ui",
            "executor": "hercules",
            "format": "bdd",
            "status": "generated",
            "env_id": "web_test_env",
            "data_bundle_ids": [],
            "compiled_artifact": {},
        },
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "qa_lead"},
    )
    assert spec.status_code == 201, spec.text

    compiled = client.post(
        "/api/v1/executable-specs/XSPEC-DESKTOP-MAINLINE-001/compile",
        json={"language": "zh-CN", "include_traceability_tags": True, "strict_assertions": True},
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "qa_lead"},
    )
    assert compiled.status_code == 200, compiled.text
    assert compiled.json()["status"] == "compiled"

    supervisor = _RunningSupervisor()
    app.state.worker_supervisor = supervisor
    batch = client.post(
        "/api/v1/execution-runs/from-executable-specs",
        json={
            "spec_ids": ["XSPEC-DESKTOP-MAINLINE-001"],
            "dispatch_worker": True,
            "worker_id": "desktop-mainline-test",
            "max_jobs": 1,
            "service_origin": "desktop_managed",
        },
        headers={
            "X-Actor": "desktop:test-asset-workbench",
            "X-Actor-Roles": "qa_lead,executor",
        },
    )
    assert batch.status_code == 201, batch.text
    assert supervisor.wake_count == 1
    assert batch.json()["worker_command"]["status"] == "queued"
    run_id = batch.json()["runs"][0]["run_id"]

    workbench_runs = client.get("/api/v1/workbench/executions?limit=20")
    assert workbench_runs.status_code == 200, workbench_runs.text
    summary = next(item for item in workbench_runs.json() if item["runId"] == run_id)
    assert summary["serviceOrigin"] == "desktop_managed"
    assert summary["schemaPath"] == "functional-case:FC-DESKTOP-MAINLINE-001"
    assert summary["examplePath"] == "executable-spec:XSPEC-DESKTOP-MAINLINE-001"

    snapshot = client.get(f"/api/v1/workbench/executions/{run_id}")
    assert snapshot.status_code == 200, snapshot.text
    assert snapshot.json()["summary"]["status"] == "queued"

    cancelled = client.post(
        f"/api/v1/workbench/executions/{run_id}/cancel",
        json={},
        headers={"X-Actor": "desktop:test-asset-workbench", "X-Actor-Roles": "executor"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["summary"]["status"] == "cancelled"
