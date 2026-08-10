from __future__ import annotations

from ai_test_platform.application.services import record_audit_event
from ai_test_platform.domain.enums import AuditOutcome


def test_audit_events_endpoint_filters_by_actor_action_and_outcome(client, app):
    """覆盖审计eventsendpointfiltersbyactoraction和outcome场景，断言状态码、持久化结果和副作用符合预期。"""
    assert app.state.session_factory is not None
    with app.state.session_factory() as session:
        record_audit_event(
            session,
            trace_id="TRACE-AUDIT-001",
            actor="user:qa_lead",
            action="audit_event_created",
            resource_type="test_case",
            resource_id="TC-AUDIT-001",
            outcome=AuditOutcome.SUCCESS,
            details={"note": "alpha"},
        )
        record_audit_event(
            session,
            trace_id="TRACE-AUDIT-002",
            actor="user:qa_lead",
            action="audit_event_reviewed",
            resource_type="test_case",
            resource_id="TC-AUDIT-002",
            outcome=AuditOutcome.DENIED,
            details={"note": "beta"},
        )
        record_audit_event(
            session,
            trace_id="TRACE-AUDIT-003",
            actor="user:reviewer",
            action="audit_event_reviewed",
            resource_type="test_case",
            resource_id="TC-AUDIT-003",
            outcome=AuditOutcome.FAILED,
            details={"note": "gamma"},
        )
        session.commit()

    actor_response = client.get("/api/v1/audit-events?actor=user:qa_lead")
    assert actor_response.status_code == 200
    actor_rows = actor_response.json()
    assert len(actor_rows) == 2
    assert {item["actor"] for item in actor_rows} == {"user:qa_lead"}

    action_response = client.get("/api/v1/audit-events?action=audit_event_reviewed")
    assert action_response.status_code == 200
    action_rows = action_response.json()
    assert len(action_rows) == 2
    assert {item["action"] for item in action_rows} == {"audit_event_reviewed"}

    outcome_response = client.get("/api/v1/audit-events?outcome=failed")
    assert outcome_response.status_code == 200
    outcome_rows = outcome_response.json()
    assert len(outcome_rows) == 1
    assert outcome_rows[0]["outcome"] == "failed"
    assert outcome_rows[0]["trace_id"] == "TRACE-AUDIT-003"

    combined_response = client.get(
        "/api/v1/audit-events?actor=user:qa_lead&action=audit_event_reviewed&outcome=denied"
    )
    assert combined_response.status_code == 200
    combined_rows = combined_response.json()
    assert len(combined_rows) == 1
    assert combined_rows[0]["trace_id"] == "TRACE-AUDIT-002"
