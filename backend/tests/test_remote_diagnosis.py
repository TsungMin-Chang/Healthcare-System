"""Diagnosis records end to end against PostgreSQL (RD-001 ... RD-009, DM-007, DM-010, DM-011).

Hospital, home visit and remote diagnoses (FR v4); the telemedicine rules apply to remote ones only.

Runs inside the backend container against PostgreSQL; see conftest.py. Because each test is one
transaction, now() does not move: the log keeps one row per user, record and action within a test.
"""

import hashlib
import os
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.schemas.enums import Role
from tests.support import bearer

PNG = b"\x89PNG\r\n\x1a\n" + os.urandom(2000)
JPEG = b"\xff\xd8\xff\xe0" + os.urandom(500)
CAPTURED = "2026-12-01T10:00:00+08:00"
VIDEO_LINK = "https://meet.hospital.example.org/abc-defg-hij"


def days_ago(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


# ---------------------------------------------------------------- fixtures (engine, db, settings, client: conftest.py)
@dataclass
class World:
    settings: Settings
    ids: dict[str, int] = field(default_factory=dict)
    users: dict[str, Principal] = field(default_factory=dict)

    db: Session | None = None

    def auth(self, name: str) -> dict[str, str]:
        return bearer(self.db, self.users[name], self.settings)


@pytest.fixture
def world(db: Session, settings: Settings) -> World:
    """Synthetic hospital: doctor1 has a remote, a home visit and a hospital appointment with patient1; doctor2 has none."""
    tag = uuid.uuid4().hex[:8]
    run = lambda sql, **params: db.execute(text(sql), params).scalar_one()  # noqa: E731
    w = World(settings, db=db)
    specialty = f"T{tag}"
    run("INSERT INTO specialty (specialty_code, name) VALUES (:c, 'Test specialty') RETURNING specialty_code", c=specialty)
    location = run(
        "INSERT INTO location (location_type, geom) VALUES ('clinic', ST_SetSRID(ST_MakePoint(120.99, 24.79), 4326))"
        " RETURNING location_id"
    )
    clinic = run("INSERT INTO clinic (name, location_id) VALUES ('Test clinic', :l) RETURNING clinic_id", l=location)
    for n in (1, 2):
        w.ids[f"doctor{n}"] = run(
            "INSERT INTO doctor (full_name, license_no, specialty_code, clinic_id)"
            " VALUES (:name, :lic, :s, :c) RETURNING doctor_id",
            name=f"Dr Test {n}", lic=f"LIC-{tag}-{n}", s=specialty, c=clinic,
        )
    w.ids["patient1"] = run("INSERT INTO patient (full_name, birth_date) VALUES ('Patient One', DATE '1980-05-01') RETURNING patient_id")
    w.ids["patient2"] = run("INSERT INTO patient (full_name, birth_date) VALUES ('Patient Two', DATE '1990-01-01') RETURNING patient_id")
    w.ids["appointment"] = run(
        "INSERT INTO appointment (patient_id, doctor_id, location_id, modality, scheduled_start, scheduled_end, status)"
        " VALUES (:p, :d, :l, 'Remote', now() + interval '1 hour', now() + interval '2 hours', 'confirmed')"
        " RETURNING appointment_id",
        p=w.ids["patient1"], d=w.ids["doctor1"], l=location,
    )
    db.execute(text("UPDATE appointment SET video_link = :v WHERE appointment_id = :a"), {"v": VIDEO_LINK, "a": w.ids["appointment"]})
    for name, modality, days in (("home_visit_appointment", "Offline", 3), ("hospital_appointment", "Hospital", 2)):
        w.ids[name] = run(
            "INSERT INTO appointment (patient_id, doctor_id, location_id, modality, scheduled_start, scheduled_end, status)"
            " VALUES (:p, :d, :l, :m, now() - make_interval(days => :days), now() - make_interval(days => :days)"
            " + interval '1 hour', 'done') RETURNING appointment_id",
            p=w.ids["patient1"], d=w.ids["doctor1"], l=location, m=modality, days=days,
        )
    accounts = {
        "doctor1": (Role.doctor, {"doctor_id": w.ids["doctor1"]}),
        "doctor2": (Role.doctor, {"doctor_id": w.ids["doctor2"]}),
        "patient1": (Role.patient, {"patient_id": w.ids["patient1"]}),
        "patient2": (Role.patient, {"patient_id": w.ids["patient2"]}),
        "custodian": (Role.custodian, {}),
        "admin": (Role.admin, {}),
    }
    for name, (role, links) in accounts.items():
        username = f"{name}-{tag}"
        user_id = run(
            "INSERT INTO app_user (username, password_hash, role, doctor_id, patient_id)"
            " VALUES (:u, 'not-a-real-hash', :r, :d, :p) RETURNING user_id",
            u=username, r=role.value, d=links.get("doctor_id"), p=links.get("patient_id"),
        )
        w.users[name] = Principal(user_id=user_id, username=username, role=role, **links)
    db.commit()
    return w


# ---------------------------------------------------------------- helpers
def give_consent(client: TestClient, w: World, consent_type: str, appointment: str | None = "appointment") -> dict:
    response = client.post(
        f"/api/patients/{w.ids['patient1']}/consents",
        headers=w.auth("patient1"),
        json={
            "consent_type": consent_type,
            "purpose_code": "telemedicine" if consent_type == "diagnosis" else consent_type,
            "appointment_id": w.ids[appointment] if appointment else None,
            "given_by_name": "Patient One",
            "relationship": "self",
            "method": "checkbox",
            "proof": f"I agree to {consent_type}.",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def diagnosis_body(w: World, appointment: str = "appointment", **extra) -> dict:
    return {
        "patient_id": w.ids["patient1"],
        "appointment_id": w.ids[appointment],
        "identity_check_method": "NHI card shown on video",
        "symptoms": "Sore throat and fever for two days",
        "icd10_code": "J06.9",
        "disease_name": "Acute upper respiratory infection",
        "treatment": "Rest and fluids",
        "medications": [{"drug_name": "Acetaminophen", "dose": "500 mg", "frequency": "every 6 hours", "duration_days": 3}],
        **extra,
    }


def create_diagnosis(client: TestClient, w: World, appointment: str = "appointment", **extra) -> dict:
    response = client.post("/api/diagnoses", headers=w.auth("doctor1"), json=diagnosis_body(w, appointment, **extra))
    assert response.status_code == 201, response.text
    return response.json()


def upload(client: TestClient, w: World, url: str, user: str, data: bytes = PNG, mime: str = "image/png", file_type: str = "image"):
    return client.post(
        url,
        headers=w.auth(user),
        files={"file": ("evidence.bin", data, mime)},
        data={"file_type": file_type, "captured_at": CAPTURED},
    )


def log_rows(db: Session, **where) -> list[tuple]:
    clauses = " AND ".join(f"{column} = :{column}" for column in where)
    rows = db.execute(
        text(f"SELECT user_id, diagnosis_id, evidence_id, action, outcome FROM access_log WHERE {clauses}"), where
    )
    return [tuple(row) for row in rows]


# ---------------------------------------------------------------- RD-002, RD-004, DM-001, DM-007
def test_create_diagnosis_needs_consent_and_stores_the_record(client: TestClient, world: World, db: Session) -> None:
    response = client.post("/api/diagnoses", headers=world.auth("doctor1"), json=diagnosis_body(world))
    assert response.status_code == 409
    assert response.json()["code"] == "consent_required"

    give_consent(client, world, "diagnosis")
    created = create_diagnosis(client, world)

    assert created["doctor"]["doctor_id"] == world.ids["doctor1"]
    assert created["modality"] == "Remote" and created["status"] == "current" and not created["is_signed"]
    assert created["video_link"] == VIDEO_LINK  # RD-002: the call used the appointment's link
    assert [m["drug_name"] for m in created["medications"]] == ["Acetaminophen"]
    diagnosed = datetime.fromisoformat(created["diagnosed_at"]).astimezone(ZoneInfo("Asia/Taipei")).date()
    assert date.fromisoformat(created["retention_until"]) == diagnosed.replace(year=diagnosed.year + 7)  # DM-001

    verified = db.execute(text("SELECT identity_verified_at FROM patient WHERE patient_id = :p"), {"p": world.ids["patient1"]})
    assert verified.scalar_one() is not None  # RD-004
    actions = {row[3] for row in log_rows(db, diagnosis_id=created["diagnosis_id"])}
    assert {"edit", "view"} <= actions  # insert logged by trigger, read-back by read_diagnoses

    again = client.post("/api/diagnoses", headers=world.auth("doctor1"), json=diagnosis_body(world))
    assert again.status_code == 409 and again.json()["code"] == "diagnosis_exists"
    other_doctor = client.post("/api/diagnoses", headers=world.auth("doctor2"), json=diagnosis_body(world, "home_visit_appointment"))
    assert other_doctor.status_code == 403


def test_in_person_diagnoses_need_no_telemedicine_consent(client: TestClient, world: World) -> None:
    """FR v4: hospital and home visits rely on the hospital's normal consent; the service comes from the appointment."""
    for appointment, modality in (("hospital_appointment", "Hospital"), ("home_visit_appointment", "Offline")):
        created = create_diagnosis(client, world, appointment, identity_check_method="NHI card checked in person")
        assert created["modality"] == modality and created["video_link"] is None
        assert created["identity_check_method"] == "NHI card checked in person"

    mismatch = client.post(
        "/api/diagnoses", headers=world.auth("doctor1"), json=diagnosis_body(world, "appointment", modality="Hospital")
    )
    assert mismatch.status_code == 409 and mismatch.json()["code"] == "modality_mismatch"


def test_remote_consent_must_come_before_the_call(client: TestClient, world: World) -> None:
    give_consent(client, world, "diagnosis")  # given now
    before = client.post(
        "/api/diagnoses", headers=world.auth("doctor1"), json=diagnosis_body(world, diagnosed_at=days_ago(1))
    )
    assert before.status_code == 409 and before.json()["code"] == "consent_required"
    assert create_diagnosis(client, world, modality="Remote")["modality"] == "Remote"


# ---------------------------------------------------------------- RD-001, RD-007, RD-009
def test_timeline_is_in_time_order_and_shows_who_viewed_each_file(client: TestClient, world: World, db: Session) -> None:
    give_consent(client, world, "diagnosis", appointment=None)
    give_consent(client, world, "recording", appointment=None)
    remote = create_diagnosis(client, world)
    home_visit = create_diagnosis(client, world, "home_visit_appointment", diagnosed_at=days_ago(3), icd10_code="R51")
    hospital = create_diagnosis(client, world, "hospital_appointment", diagnosed_at=days_ago(2), icd10_code="I10")
    uploaded = upload(client, world, f"/api/diagnoses/{remote['diagnosis_id']}/evidence-files", "doctor1")
    assert uploaded.status_code == 201, uploaded.text

    response = client.get(f"/api/patients/{world.ids['patient1']}/diagnoses", headers=world.auth("patient1"))
    assert response.status_code == 200, response.text
    diagnoses = response.json()["diagnoses"]
    assert [d["diagnosis_id"] for d in diagnoses] == [home_visit["diagnosis_id"], hospital["diagnosis_id"], remote["diagnosis_id"]]
    assert [d["video_link"] for d in diagnoses] == [None, None, VIDEO_LINK]
    files = diagnoses[-1]["evidence_files"]
    assert [f["evidence_id"] for f in files] == [uploaded.json()["evidence_id"]]
    viewers = {(v["user"]["user_id"], v["action"]) for v in files[0]["viewers"]}
    assert (world.users["doctor1"].user_id, "view") in viewers
    assert (world.users["patient1"].user_id, "view") in viewers

    for diagnosis in (remote, home_visit, hospital):
        assert (world.users["patient1"].user_id, diagnosis["diagnosis_id"], None, "view", "allowed") in log_rows(
            db, diagnosis_id=diagnosis["diagnosis_id"]
        )

    for service, expected in (("Remote", remote), ("Offline", home_visit), ("Hospital", hospital)):
        only = client.get(
            f"/api/patients/{world.ids['patient1']}/diagnoses", params={"modality": service}, headers=world.auth("doctor1")
        )
        assert [d["diagnosis_id"] for d in only.json()["diagnoses"]] == [expected["diagnosis_id"]], service
    retired = client.get(
        f"/api/patients/{world.ids['patient1']}/diagnoses", params={"modality": "HomeVisit"}, headers=world.auth("doctor1")
    )
    assert retired.status_code == 422  # FR v3's name for a home visit; FR v4 keeps `Offline`


def test_denied_reads_are_refused_and_logged(client: TestClient, world: World, db: Session) -> None:
    give_consent(client, world, "diagnosis")
    diagnosis_id = create_diagnosis(client, world)["diagnosis_id"]

    for user, url in (
        ("patient2", f"/api/patients/{world.ids['patient1']}/diagnoses"),
        ("doctor2", f"/api/patients/{world.ids['patient1']}/diagnoses"),
        ("doctor2", f"/api/diagnoses/{diagnosis_id}"),
    ):
        response = client.get(url, headers=world.auth(user))
        assert response.status_code == 403, (user, url, response.text)
        assert (world.users[user].user_id, diagnosis_id, None, "view", "denied") in log_rows(db, diagnosis_id=diagnosis_id)

    assert client.get(f"/api/patients/{world.ids['patient2']}/diagnoses", headers=world.auth("patient2")).json()["diagnoses"] == []


# ---------------------------------------------------------------- RD-002 edits, RD-005 status history, DM-005
def test_edits_status_history_and_signed_records(client: TestClient, world: World, db: Session) -> None:
    give_consent(client, world, "diagnosis")
    diagnosis_id = create_diagnosis(client, world)["diagnosis_id"]
    url = f"/api/diagnoses/{diagnosis_id}"

    edited = client.patch(url, headers=world.auth("doctor1"), json={"summary": "Viral", "medications": []})
    assert edited.status_code == 200, edited.text
    assert edited.json()["summary"] == "Viral" and edited.json()["medications"] == []
    assert client.patch(url, headers=world.auth("doctor2"), json={"summary": "x"}).status_code == 403

    changed = client.post(f"{url}/status-changes", headers=world.auth("doctor1"), json={"new_status": "past", "notes": "Recovered"})
    assert changed.status_code == 201, changed.text
    assert (changed.json()["previous_status"], changed.json()["new_status"], changed.json()["notes"]) == ("current", "past", "Recovered")
    assert changed.json()["updated_by"] == world.users["doctor1"].user_id
    unchanged = client.post(f"{url}/status-changes", headers=world.auth("doctor1"), json={"new_status": "past"})
    assert unchanged.status_code == 409 and unchanged.json()["code"] == "status_unchanged"
    history = client.get(f"{url}/status-changes", headers=world.auth("patient1"))
    assert [(h["previous_status"], h["new_status"]) for h in history.json()] == [("current", "past")]

    db.execute(text("UPDATE diagnosis SET signed_at = now(), signature_type = 'doctor' WHERE diagnosis_id = :id"), {"id": diagnosis_id})
    db.commit()
    signed = client.patch(url, headers=world.auth("doctor1"), json={"summary": "changed after signing"})
    assert signed.status_code == 409 and signed.json()["code"] == "record_signed"


# ---------------------------------------------------------------- RD-003, DM-010, DM-011
def test_evidence_is_encrypted_hashed_and_checked_on_download(
    client: TestClient, world: World, db: Session, settings: Settings
) -> None:
    give_consent(client, world, "diagnosis")
    diagnosis_id = create_diagnosis(client, world)["diagnosis_id"]
    url = f"/api/diagnoses/{diagnosis_id}/evidence-files"

    no_consent = upload(client, world, url, "doctor1")
    assert no_consent.status_code == 409 and no_consent.json()["code"] == "consent_required"
    give_consent(client, world, "recording")
    assert upload(client, world, url, "doctor1", mime="text/plain").json()["code"] == "unsupported_file_type"
    assert upload(client, world, url, "doctor1", data=JPEG).json()["code"] == "file_type_mismatch"

    created = upload(client, world, url, "doctor1")
    assert created.status_code == 201, created.text
    evidence = created.json()
    assert evidence["sha256"] == hashlib.sha256(PNG).hexdigest() and evidence["size_bytes"] == len(PNG)
    assert evidence["retention_until"] is not None and evidence["integrity_status"] == "ok"
    stored = [p for p in settings.evidence_dir.rglob("*.enc")]
    assert len(stored) == 1 and PNG[8:200] not in stored[0].read_bytes()

    content_url = f"/api/evidence-files/{evidence['evidence_id']}/content"
    downloaded = client.get(content_url, headers=world.auth("patient1"))
    assert downloaded.status_code == 200 and downloaded.content == PNG
    assert downloaded.headers["x-evidence-sha256"] == evidence["sha256"]
    assert client.get(content_url, headers=world.auth("patient2")).status_code == 403

    raw = bytearray(stored[0].read_bytes())
    raw[-1] ^= 0x01
    stored[0].write_bytes(bytes(raw))
    tampered = client.get(content_url, headers=world.auth("doctor1"))
    assert tampered.status_code == 409 and tampered.json()["code"] == "integrity_mismatch"
    metadata = client.get(f"/api/evidence-files/{evidence['evidence_id']}", headers=world.auth("custodian"))
    assert metadata.json()["integrity_status"] == "mismatch"

    actions = {(row[0], row[3], row[4]) for row in log_rows(db, evidence_id=evidence["evidence_id"])}
    assert (world.users["doctor1"].user_id, "upload", "allowed") in actions
    assert (world.users["patient1"].user_id, "download", "allowed") in actions
    assert (world.users["patient2"].user_id, "download", "denied") in actions


# ---------------------------------------------------------------- RD-008
def test_patient_upload_is_attached_by_the_doctor(client: TestClient, world: World) -> None:
    give_consent(client, world, "recording", appointment=None)
    url = f"/api/appointments/{world.ids['appointment']}/evidence-files"
    assert upload(client, world, url, "patient2").status_code == 403

    uploaded = upload(client, world, url, "patient1")
    assert uploaded.status_code == 201, uploaded.text
    evidence = uploaded.json()
    assert evidence["appointment_id"] == world.ids["appointment"] and evidence["diagnosis_id"] is None
    assert evidence["retention_until"] is not None  # DM-012 rule for images

    listed = client.get(url, headers=world.auth("doctor1"))
    assert [f["evidence_id"] for f in listed.json()] == [evidence["evidence_id"]]

    give_consent(client, world, "diagnosis")
    diagnosis_id = create_diagnosis(client, world)["diagnosis_id"]
    attach_url = f"/api/evidence-files/{evidence['evidence_id']}"
    assert client.patch(attach_url, headers=world.auth("doctor2"), json={"diagnosis_id": diagnosis_id}).status_code == 403
    attached = client.patch(attach_url, headers=world.auth("doctor1"), json={"diagnosis_id": diagnosis_id})
    assert attached.status_code == 200, attached.text
    assert attached.json()["diagnosis_id"] == diagnosis_id

    closed = upload(client, world, f"/api/appointments/{world.ids['home_visit_appointment']}/evidence-files", "patient1")
    assert closed.status_code == 409 and closed.json()["code"] == "not_remote"


# ---------------------------------------------------------------- RD-006, DM-007
def test_consent_withdrawal_stops_recording(client: TestClient, world: World) -> None:
    consent = give_consent(client, world, "recording")
    status_url = f"/api/patients/{world.ids['patient1']}/consent-status"
    params = {"consent_type": "recording", "appointment_id": world.ids["appointment"]}
    status = client.get(status_url, params=params, headers=world.auth("doctor1")).json()
    assert status["active"] and status["consent_id"] == consent["consent_id"]

    withdraw_url = f"/api/patients/{world.ids['patient1']}/consents/{consent['consent_id']}/withdrawal"
    withdrawn = client.post(withdraw_url, headers=world.auth("patient1"))
    assert withdrawn.status_code == 200 and not withdrawn.json()["is_active"]
    assert client.post(withdraw_url, headers=world.auth("patient1")).json()["code"] == "already_withdrawn"
    assert not client.get(status_url, params=params, headers=world.auth("patient1")).json()["active"]

    blocked = upload(client, world, f"/api/appointments/{world.ids['appointment']}/evidence-files", "patient1")
    assert blocked.status_code == 409 and blocked.json()["code"] == "consent_required"
    listed = client.get(f"/api/patients/{world.ids['patient1']}/consents", headers=world.auth("admin")).json()
    assert [(c["consent_id"], c["is_active"]) for c in listed] == [(consent["consent_id"], False)]
    assert "proof" not in listed[0]

    other = client.post(
        f"/api/patients/{world.ids['patient1']}/consents",
        headers=world.auth("patient2"),
        json={"consent_type": "sharing", "purpose_code": "sharing", "given_by_name": "X", "relationship": "self",
              "method": "checkbox", "proof": "yes"},
    )
    assert other.status_code == 403


# ---------------------------------------------------------------- RD-009 query
def test_access_log_query_is_scoped(client: TestClient, world: World) -> None:
    give_consent(client, world, "diagnosis")
    diagnosis_id = create_diagnosis(client, world)["diagnosis_id"]
    client.get(f"/api/diagnoses/{diagnosis_id}", headers=world.auth("doctor2"))  # denied, logged

    everything = client.get("/api/access-logs", params={"diagnosis_id": diagnosis_id}, headers=world.auth("custodian"))
    assert everything.status_code == 200, everything.text
    entries = {((e["user"] or {}).get("username"), e["action"], e["outcome"]) for e in everything.json()["items"]}
    assert (world.users["doctor2"].username, "view", "denied") in entries
    assert (world.users["doctor1"].username, "edit", "allowed") in entries

    assert client.get("/api/access-logs", headers=world.auth("doctor1")).status_code == 403
    own = client.get("/api/access-logs", params={"diagnosis_id": diagnosis_id}, headers=world.auth("doctor1"))
    assert own.status_code == 200 and own.json()["total"] == everything.json()["total"]
    assert client.get("/api/access-logs", params={"diagnosis_id": diagnosis_id}, headers=world.auth("doctor2")).status_code == 403


# ---------------------------------------------------------------- RD-009 in the database itself
@pytest.mark.parametrize(
    "statement",
    [
        "SELECT symptoms FROM diagnosis",
        "SELECT * FROM diagnosis_medication",
        "SELECT * FROM diagnosis_update",
        "SELECT storage_uri FROM evidence_file",
        "INSERT INTO access_log (action, outcome) VALUES ('view', 'allowed')",
        "UPDATE access_log SET outcome = 'allowed'",
        "DELETE FROM access_log",
        "DELETE FROM consent",
        "SELECT append_access_log('view', 'allowed', NULL, NULL)",
    ],
)
def test_the_application_role_cannot_bypass_the_log(db: Session, statement: str) -> None:
    if db.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar_one():
        pytest.skip("connected as a superuser; TEST_POSTGRES_URI should use the application role")
    with pytest.raises(DBAPIError) as raised, db.begin_nested():
        db.execute(text(statement))
    assert raised.value.orig.sqlstate == "42501"  # insufficient_privilege


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE appointment SET video_link = 'https://meet.hospital.example.org/x' WHERE appointment_id = :hospital",
        "UPDATE appointment SET video_link = 'http://meet.hospital.example.org/x' WHERE appointment_id = :remote",
        "UPDATE appointment SET modality = 'HomeVisit', video_link = NULL WHERE appointment_id = :remote",
    ],
)
def test_services_and_video_links_are_checked_by_the_database(world: World, db: Session, statement: str) -> None:
    """FR v4: Hospital / Offline / Remote only; an https video link only on remote appointments."""
    with pytest.raises(DBAPIError) as raised, db.begin_nested():
        db.execute(text(statement), {"hospital": world.ids["hospital_appointment"], "remote": world.ids["appointment"]})
    assert raised.value.orig.sqlstate == "23514"  # check_violation


def test_clinical_reads_need_a_user(client: TestClient, world: World, db: Session) -> None:
    give_consent(client, world, "diagnosis")
    create_diagnosis(client, world)
    db.info.pop("audit_context", None)  # no request context: as if someone queried the database directly
    db.execute(text("SELECT set_config('app.user_id', '', false)"))
    with pytest.raises(DBAPIError) as raised, db.begin_nested():
        db.execute(text("SELECT * FROM read_diagnoses(:p)"), {"p": world.ids["patient1"]})
    assert raised.value.orig.sqlstate == "42501"
