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
