"""Walk through every database feature on a freshly seeded database and print what happens.

    powershell -File backend/tests/run_gfr_integration.ps1 -Demo     # isolated stack, removed afterwards

Each step prints the API call, the important part of the answer, and what PostgreSQL or Neo4j
now holds. It changes data, so run it only on a throwaway database (the runner creates one).
Road routing (SD-003, SD-005) needs the OpenStreetMap road network, which the test seed does not
load; those steps show the 503 answer instead.
"""

import json
import logging
from urllib.request import urlopen
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine  # noqa: E402
from app.core.graph import create_graph_driver  # noqa: E402
from app.main import create_app  # noqa: E402
from app.workers.email_sender import EmailSender  # noqa: E402
from app.workers.outbox_sync import OutboxSyncWorker  # noqa: E402

settings = get_settings()
engine = create_db_engine(settings)
step_no = 0


def step(title: str) -> None:
    global step_no
    step_no += 1
    print(f"\n{'=' * 100}\n{step_no}. {title}\n{'=' * 100}")


def show(label: str, value, limit: int = 1200) -> None:
    body = value if isinstance(value, str) else json.dumps(value, indent=2, default=str, ensure_ascii=False)
    if len(body) > limit:
        body = body[:limit] + f"\n... ({len(body) - limit} more characters)"
    print(f"--- {label}\n{body}")


def call(api, method: str, path: str, token: str | None = None, **kwargs):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = api.request(method, path, headers=headers, **kwargs)
    print(f"\n>>> {method} {path}" + (f"  params={kwargs['params']}" if "params" in kwargs else "")
          + (f"\n    body={json.dumps(kwargs['json'], default=str)}" if "json" in kwargs else ""))
    print(f"<<< {response.status_code}")
    return response


def sql(label: str, statement: str, **params) -> list[dict]:
    with engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(text(statement), params)]
    show(f"SQL: {label}", rows)
    return rows


def cypher(graph, label: str, statement: str, **params) -> None:
    records, _, _ = graph.execute_query(statement, params, database_=settings.neo4j_database)
    show(f"Cypher: {label}", [r.data() for r in records])


def drain(worker) -> int:
    done = 0
    while (n := worker.process_batch()):
        done += n if isinstance(n, int) else 1
    return done


def login(api, username: str) -> str:
    response = call(api, "POST", "/api/auth/login", json={"username": username, "password": "demo1234"})
    assert response.status_code == 200, response.text
    show("token holder", response.json()["user"])
    return response.json()["access_token"]


def main() -> None:
    with create_graph_driver(settings) as graph, TestClient(create_app(settings)) as api:
        for name in ("neo4j", "httpx", "httpx2", "app"):   # keep the transcript readable
            logging.getLogger(name).setLevel(logging.ERROR)
        worker = OutboxSyncWorker(engine, graph, settings)
        step("GFR-004 first sync: every seeded row reaches Neo4j through the outbox")
        print(f"outbox events applied: {drain(worker)}")
        cypher(graph, "nodes per label", "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY label")

        step("SY-004 health: server time vs database time")
        show("health", call(api, "GET", "/health").json())

        step("SY-002 login (Argon2 password check, JWT, auth_log)")
        call(api, "POST", "/api/auth/login", json={"username": "admin", "password": "wrong"})
        admin = login(api, "admin")
        patient_user = sql("a patient login with a home visit history", """
            SELECT u.username, u.patient_id FROM app_user u
             WHERE u.role = 'patient' AND EXISTS (SELECT 1 FROM care_request c WHERE c.patient_id = u.patient_id
                                                  AND c.modality = 'Offline')
             ORDER BY u.user_id LIMIT 1""")[0]
        patient = login(api, patient_user["username"])
        patient_id = patient_user["patient_id"]
        show("GET /api/auth/me", call(api, "GET", "/api/auth/me", patient).json())

        step("SD-001 / PAT-001 patient location and areas")
        locations = call(api, "GET", f"/api/patients/{patient_id}/locations", patient).json()
        show("patient locations", locations, 600)
        location_id = (locations[0] if isinstance(locations, list) else locations["items"][0])["location"]["location_id"]
        sql("which area covers the location (ST_Covers)", """
            SELECT a.area_id, a.area_name, a.area_type FROM area a JOIN location l ON l.location_id = :loc
             WHERE ST_Covers(a.geom, l.geom)""", loc=location_id)

        step("SD-002 which patrol cars cover the patient's home on Monday 10:00")
        monday = (datetime.now(settings.tz) + timedelta(days=(7 - datetime.now(settings.tz).weekday()) % 7 or 7)).replace(
            hour=10, minute=0, second=0, microsecond=0)
        show("coverage", call(api, "GET", "/api/coverages", admin,
                              params={"patient_id": patient_id, "at": monday.isoformat()}).json(), 900)

        step("SD-006 coverage gaps for that day")
        show("gaps", call(api, "GET", "/api/coverage-gaps", admin, params={"date": monday.date().isoformat()}).json(), 900)

        step("SD-003 / SD-005 road routing (needs the road network)")
        show("route plan", call(api, "POST", "/api/routes", admin, json={
            "route_date": monday.date().isoformat(), "area_id": 1, "patrol_car_id": 1}).json(), 400)

        step("PAT-002 care request: home visit, window inside the 14-day horizon")
        start = (datetime.now(settings.tz) + timedelta(days=2)).replace(hour=8, minute=0, second=0, microsecond=0)
        too_far = call(api, "POST", "/api/care-requests", patient, json={
            "patient_id": patient_id, "location_id": location_id, "modality": "Offline",
            "window_start": (start + timedelta(days=20)).isoformat(), "window_end": (start + timedelta(days=21)).isoformat()})
        show("outside the horizon", too_far.json())
        request = call(api, "POST", "/api/care-requests", patient, json={
            "patient_id": patient_id, "location_id": location_id, "modality": "Offline",
            "window_start": start.isoformat(), "window_end": (start + timedelta(hours=10)).isoformat()}).json()
        show("care request", request, 700)
        request_id = request["request_id"]
        drain(worker)

        step("GFR-007 doctors from the graph (specialty, area, free slot, previous doctor)")
        show("doctor candidates", call(api, "GET", f"/api/care-requests/{request_id}/doctor-candidates", admin).json(), 1000)

        step("GFR-008 / GFR-009 / GFR-010 options: patient view (no car) and admin view (with car)")
        mine = call(api, "GET", f"/api/care-requests/{request_id}/options", patient).json()
        show("patient options", mine["options"][:2], 1200)
        show("admin options", call(api, "GET", f"/api/care-requests/{request_id}/options", admin).json()["options"][:2], 1200)
        choice = mine["options"][0]

        step("GFR-011 the patient books; the system picks the car; EXCLUDE constraints prevent double booking")
        refused = call(api, "POST", "/api/appointments", patient, json={
            "care_request_id": request_id, "doctor_id": choice["doctor"]["doctor_id"],
            "slot_id": choice["slot"]["slot_id"], "patrol_car_id": 1})
        show("patient names a car", refused.json())
        booked = call(api, "POST", "/api/appointments", patient, json={
            "care_request_id": request_id, "doctor_id": choice["doctor"]["doctor_id"], "slot_id": choice["slot"]["slot_id"]}).json()
        show("appointment", {k: booked[k] for k in ("appointment_id", "status", "scheduled_start", "patrol_car", "doctor")})
        appointment_id = booked["appointment_id"]
        sql("the row and its outbox event (same transaction)", """
            SELECT a.appointment_id, a.doctor_id, a.patrol_car_id, a.slot_id, a.status,
                   (SELECT json_agg(json_build_object('event', o.event_id, 'op', o.op, 'status', o.status))
                      FROM graph_sync_outbox o WHERE o.entity = 'appointment' AND o.entity_id = a.appointment_id::text) AS outbox
              FROM appointment a WHERE a.appointment_id = :id""", id=appointment_id)
        print(f"outbox events applied: {drain(worker)}")
        cypher(graph, "the booking in Neo4j", """
            MATCH (a:Appointment {appointment_id: $id})-[r]->(n)
            RETURN type(r) AS rel, labels(n)[0] AS to, coalesce(n.patient_id, n.doctor_id, n.patrol_car_id,
                   n.slot_id, n.location_id) AS id""", id=appointment_id)
        double = call(api, "POST", "/api/appointments", admin, json={
            "care_request_id": request_id, "doctor_id": choice["doctor"]["doctor_id"], "slot_id": choice["slot"]["slot_id"]})
        show("same slot again", double.json())

        step("GFR-012 graph view around the appointment (2 hops, max 50 nodes)")
        view = call(api, "GET", "/api/graph/neighborhoods", patient,
                    params={"entity_type": "appointment", "entity_id": appointment_id, "depth": 1}).json()
        show("nodes", [n["id"] for n in view["nodes"]])
        show("edges", [f"{e['source']} -{e['type']}-> {e['target']}" for e in view["edges"]][:15])

        step("GFR-004 / GFR-005 / GFR-006 sync status and reconciliation")
        show("sync status", call(api, "GET", "/api/graph/sync-status", admin).json())
        sql("failed events (GFR-005: kept with their error for a retry)", """
            SELECT event_id, entity, entity_id, op, attempts, left(last_error, 160) AS last_error
              FROM graph_sync_outbox WHERE status = 'failed' ORDER BY event_id""")
        show("reconciliation preview", call(api, "POST", "/api/graph/reconciliations", admin, json={}).json(), 900)

        step("ADM-002 doctor hours with a setting; a car carries one doctor")
        doctor_id = choice["doctor"]["doctor_id"]
        show("home-visit hours without a car", call(api, "POST", f"/api/doctors/{doctor_id}/availabilities", admin, json={
            "day_of_week": 0, "start_time": "02:00", "end_time": "03:00", "setting": "home_visit"}).json())

        step("ADM-001 the day's visits with car, crew and doctor")
        day = datetime.fromisoformat(booked["scheduled_start"]).astimezone(settings.tz).date()
        visits = call(api, "GET", "/api/appointments", admin, params={"date": day.isoformat(), "limit": 3}).json()
        show("visits", [{k: v[k] for k in ("appointment_id", "scheduled_start", "patrol_car", "crew", "doctor")}
                        for v in visits["items"]], 1500)

        step("RT-008 the doctor becomes unavailable; the patient gets the best alternative")
        doctor_user = sql("the doctor's login", "SELECT username FROM app_user WHERE doctor_id = :d", d=doctor_id)[0]
        doctor = login(api, doctor_user["username"])
        when = datetime.fromisoformat(booked["scheduled_start"])
        made = call(api, "POST", "/api/resource-unavailabilities", doctor, json={
            "resource_type": "doctor", "resource_id": doctor_id, "reason": "sick leave",
            "starts_at": (when - timedelta(minutes=5)).isoformat(), "ends_at": (when + timedelta(minutes=40)).isoformat()}).json()
        show("window and affected appointments", made, 900)
        notes = call(api, "GET", "/api/notifications", patient).json()["items"]
        note = next(n for n in notes if n["appointment_id"] == appointment_id)
        show("patient notification", note)

        step("RT-008 email: queued with the notification, sent by the email worker to the Mailpit inbox")
        sql("the queued email (same transaction as the notification)", """
            SELECT email_id, notification_id, to_address, subject, status, attempts FROM email_outbox
             WHERE notification_id = :n""", n=note["notification_id"])
        print(f"emails sent by the worker: {EmailSender(engine, settings).process_batch()}")
        sql("after sending", """
            SELECT email_id, status, attempts, sent_at, last_error FROM email_outbox WHERE notification_id = :n""",
            n=note["notification_id"])
        mailpit = f"http://{settings.smtp_host}:8025/api/v1"
        inbox = json.load(urlopen(f"{mailpit}/messages", timeout=10))["messages"]
        mail = json.load(urlopen(f"{mailpit}/message/{inbox[0]['ID']}", timeout=10))
        show("what the patient receives", {"From": mail["From"]["Address"], "To": [t["Address"] for t in mail["To"]],
                                          "Subject": mail["Subject"], "Text": mail["Text"]})

        step("RT-012 the patient accepts the proposed time")
        answered = call(api, "PATCH", f"/api/notifications/{note['notification_id']}", patient,
                        json={"response": "accepted"}).json()
        show("answer", answered)
        new_id = answered["payload"].get("new_appointment_id")
        sql("old and new appointment", """
            SELECT appointment_id, doctor_id, slot_id, patrol_car_id, scheduled_start, status FROM appointment
             WHERE appointment_id IN (:a, :b) ORDER BY appointment_id""", a=appointment_id, b=new_id or appointment_id)

        step("RT-009 / RT-010 the car breaks down; its visit is proposed to other cars")
        visit = call(api, "GET", f"/api/appointments/{new_id}", admin).json()
        car_id = visit["patrol_car"]["patrol_car_id"]
        when = datetime.fromisoformat(visit["scheduled_start"])
        call(api, "POST", "/api/resource-unavailabilities", admin, json={
            "resource_type": "patrol_car", "resource_id": car_id, "reason": "breakdown",
            "starts_at": (when - timedelta(minutes=5)).isoformat(), "ends_at": (when + timedelta(minutes=40)).isoformat()})
        proposals = call(api, "GET", "/api/reassignment-proposals", admin, params={"patrol_car_id": car_id}).json()
        proposal = next(p for p in proposals if p["appointment"]["appointment_id"] == new_id)
        show("proposal", proposal, 900)
        if proposal["candidates"]:
            target = proposal["candidates"][0]["patrol_car"]["patrol_car_id"]
            show("reassignment", call(api, "POST", "/api/reassignments", admin,
                                      json={"appointment_id": new_id, "to_patrol_car_id": target}).json(), 900)

        step("RT-005 an emergency phoned in; GFR-013 the doctor and the car")
        alert = call(api, "POST", "/api/emergency-alerts", admin, json={
            "patient_id": patient_id, "location_id": location_id, "urgency_level": 1,
            "description": "Collapsed at home", "caller_name": "Chen Wei", "caller_relationship": "family"}).json()
        show("alert", alert, 700)
        car = sql("a car that is free now", """
            SELECT c.patrol_car_id FROM patrol_car c WHERE c.status <> 'unavailable' AND NOT EXISTS (
              SELECT 1 FROM appointment a WHERE a.patrol_car_id = c.patrol_car_id AND a.status IN ('requested','confirmed')
                AND tstzrange(a.scheduled_start, a.scheduled_end) && tstzrange(now(), now() + interval '30 minutes'))
             ORDER BY c.patrol_car_id LIMIT 1""")[0]["patrol_car_id"]
        candidates = call(api, "GET", f"/api/emergency-alerts/{alert['alert_id']}/doctor-candidates", admin,
                          params={"patrol_car_id": car}).json()
        show("doctor candidates", candidates, 900)
        if candidates["candidates"]:
            pick = candidates["candidates"][0]["doctor"]["doctor_id"]
            assigned = call(api, "POST", f"/api/emergency-alerts/{alert['alert_id']}/doctor-assignment", admin,
                            json={"doctor_id": pick, "patrol_car_id": car}).json()
            show("assignment", {k: assigned.get(k) for k in ("doctor", "patrol_car_id", "moved", "notifications_sent")})
            show("urgent appointment", {k: assigned["urgent_appointment"][k] for k in
                                        ("appointment_id", "modality", "triage_level", "status", "scheduled_start")})
            drain(worker)
            cypher(graph, "EmergencyAlert-ASSIGNED_TO->Doctor", """
                MATCH (e:EmergencyAlert {alert_id: $id})-[:ASSIGNED_TO]->(d:Doctor) RETURN e.alert_id AS alert, d.doctor_id AS doctor""",
                   id=alert["alert_id"])

        step("SY-001 plan change log (newest first)")
        changes = call(api, "GET", "/api/plan-changes", admin, params={"limit": 6}).json()
        show("changes", [{k: c[k] for k in ("change_id", "trigger_type", "trigger_ref", "approved_by", "changed_at")}
                         for c in changes["items"]])

        step("SY-002 auth log")
        logs = call(api, "GET", "/api/auth-logs", admin, params={"limit": 6}).json()
        show("auth log", [{k: e[k] for k in ("username", "event", "at")} for e in logs["items"]])
        print(f"\noutbox events applied at the end: {drain(worker)}")
        show("sync status", call(api, "GET", "/api/graph/sync-status", admin).json())


if __name__ == "__main__":
    main()
    print(f"\nDone at {datetime.now(UTC).isoformat()}")
