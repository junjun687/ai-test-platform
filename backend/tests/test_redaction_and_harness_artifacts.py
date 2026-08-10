from __future__ import annotations

import json

from sqlalchemy import select

from ai_test_platform.application.execution_control import append_jsonl_artifact, write_json_artifact
from ai_test_platform.application.services import record_audit_event, record_system_alert
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.models.audit import AuditEvent
from ai_test_platform.infrastructure.db.models.observability import SystemAlert
from ai_test_platform.settings import Settings


def test_harness_json_artifacts_redact_sensitive_values(tmp_path):
    """覆盖harnessjson产物redactsensitivevalues场景，断言状态码、持久化结果和副作用符合预期。"""
    artifact_root = tmp_path / "artifacts"
    settings = Settings(artifact_root=str(artifact_root))
    trace_path = artifact_root / "execution-runs" / "RUN-REDACT-001" / "harness" / "logs" / "trace.jsonl"
    state_path = artifact_root / "execution-runs" / "RUN-REDACT-001" / "harness" / "state.json"

    payload = {
        "event_type": "tool_call",
        "message": "Authorization: Bearer trace-secret",
        "payload": {
            "token": "payload-secret",
            "nested": {
                "password": "nested-secret",
            },
        },
    }

    append_jsonl_artifact(trace_path, payload, settings=settings)
    write_json_artifact(state_path, payload, settings=settings)

    trace_record = json.loads(trace_path.read_text(encoding="utf-8").strip())
    state_record = json.loads(state_path.read_text(encoding="utf-8"))

    assert trace_record["message"] == "Authorization: Bearer <redacted>"
    assert trace_record["payload"]["token"] == "<redacted>"
    assert trace_record["payload"]["nested"]["password"] == "<redacted>"
    assert "trace-secret" not in trace_path.read_text(encoding="utf-8")
    assert "payload-secret" not in trace_path.read_text(encoding="utf-8")

    assert state_record["message"] == "Authorization: Bearer <redacted>"
    assert state_record["payload"]["token"] == "<redacted>"
    assert state_record["payload"]["nested"]["password"] == "<redacted>"
    assert "nested-secret" not in state_path.read_text(encoding="utf-8")


def test_audit_and_alert_records_are_redacted(app):
    """覆盖审计和alert记录areredacted场景，断言状态码、持久化结果和副作用符合预期。"""
    assert app.state.session_factory is not None
    with app.state.session_factory() as session:
        audit_event = record_audit_event(
            session,
            trace_id="TRACE-REDACT-001",
            actor="user:qa_lead",
            action="audit_redaction_check",
            resource_type="execution_run",
            resource_id="RUN-REDACT-001",
            outcome=AuditOutcome.SUCCESS,
            details={
                "authorization": "Bearer audit-secret",
                "token": "audit-token",
                "nested": {
                    "password": "audit-password",
                    "note": "keep this",
                },
            },
        )
        alert = record_system_alert(
            session,
            trace_id="TRACE-REDACT-002",
            severity="error",
            category="redaction_check",
            resource_type="execution_run",
            resource_id="RUN-REDACT-002",
            message="Authorization: Bearer alert-secret",
            details={
                "cookie": "alert-cookie",
                "nested": {
                    "secret": "alert-secret",
                },
            },
            source="pytest",
            created_by="tester",
        )
        session.commit()

        stored_audit = session.scalar(select(AuditEvent).where(AuditEvent.event_id == audit_event.event_id))
        stored_alert = session.scalar(select(SystemAlert).where(SystemAlert.alert_id == alert.alert_id))

    assert stored_audit is not None
    assert stored_audit.redacted is True
    assert stored_audit.details_json["authorization"] == "<redacted>"
    assert stored_audit.details_json["token"] == "<redacted>"
    assert stored_audit.details_json["nested"]["password"] == "<redacted>"
    assert stored_audit.details_json["nested"]["note"] == "keep this"
    assert "audit-secret" not in json.dumps(stored_audit.details_json, ensure_ascii=False)

    assert stored_alert is not None
    assert stored_alert.message == "Authorization: Bearer <redacted>"
    assert stored_alert.details_json["cookie"] == "<redacted>"
    assert stored_alert.details_json["nested"]["secret"] == "<redacted>"
    assert "alert-secret" not in json.dumps(stored_alert.details_json, ensure_ascii=False)
