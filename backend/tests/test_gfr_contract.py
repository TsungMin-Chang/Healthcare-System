"""API contracts that can run without PostgreSQL or Neo4j."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import create_app
from app.schemas.graph import GraphQueryRequest
from app.schemas.scheduling import AppointmentUpdate


@pytest.mark.parametrize("selection", [
    {"doctor_id": 3},
    {"status": "rescheduled"},
    {"slot_id": 42, "status": "cancelled"},
])
def test_gfr_011_rejects_invalid_reschedule_commands(selection):
    with pytest.raises(ValidationError):
        AppointmentUpdate.model_validate(selection)


def test_gfr_012_rejects_client_supplied_cypher():
    with pytest.raises(ValidationError):
        GraphQueryRequest.model_validate({
            "entity_type": "appointment", "entity_id": 112, "statement": "RETURN 1",
        })


def test_gfr_openapi_exposes_graph_paths_and_rescheduling():
    client = TestClient(create_app())
    spec = client.get("/openapi.json").json()
    assert "/api/graph/queries" in spec["paths"]
    properties = spec["components"]["schemas"]["AppointmentUpdate"]["properties"]
    assert {"slot_id", "doctor_id", "patrol_car_id"} <= properties.keys()
    assert "/api-test/" not in spec["paths"]
    assert client.get("/api-test/").status_code == 404


def test_rt_011_eta_change_threshold():
    from datetime import UTC, datetime, timedelta

    from app.services.realtime_service import eta_changes

    base = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    old = {1: base, 2: base, 3: base, 4: base}
    new = {1: base + timedelta(minutes=14), 2: base + timedelta(minutes=15), 3: base - timedelta(minutes=20), 5: base}
    # 1 moved too little, 2 and 3 moved enough (later or earlier), 4 left the route, 5 is new
    assert [appointment for appointment, _, _ in eta_changes(old, new, 15)] == [2, 3]


def test_rt_008_patient_email_wording():
    from app.services.email_text import patient_email

    assert patient_email("eta_change", {}) is None   # only doctor_unavailable is emailed
    subject, body = patient_email("doctor_unavailable", {
        "reason": "doctor_unavailable", "scheduled_start": "2026-12-11T01:00:00+00:00",
        "proposed_option": {"doctor_name": "Liao Meicheng", "starts_at": "2026-12-11T02:00:00+00:00"}})
    assert subject == "Your doctor is unavailable for your home visit"
    assert "Fri 11 Dec 2026, 09:00" in body and "Liao Meicheng on Fri 11 Dec 2026, 10:00" in body   # Taipei time
    assert body.rstrip().endswith("Mobile Healthcare") and "/notifications" in body
    moved = patient_email("doctor_unavailable", {"reason": "urgent_case", "old_start": "2026-12-11T01:00:00+00:00",
                                                 "new_start": None})
    assert moved[0] == "Your home visit was cancelled"
