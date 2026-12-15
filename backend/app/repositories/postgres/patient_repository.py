"""PostgreSQL repository for `patient`, `patient_location`, `notice_ack`.

Requirements: PAT-001, SD-001, DM-008

The national ID is stored only as `national_id_hash`; never select it into responses
(only `has_national_id`).
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Row, text

from app.repositories.postgres.base import PostgresRepository
from app.repositories.postgres.sql import fetch_page, update_row

PATIENT_COLUMNS = (
    "p.patient_id, p.full_name, p.birth_date, p.phone, p.email, p.emergency_contact_name, "
    "p.emergency_contact_phone, p.guardian_name, p.guardian_phone, "
    "(p.national_id_hash IS NOT NULL) AS has_national_id, p.identity_verified_at, p.updated_at"
)
# One patient_location row joined with its location (flat; the service nests it).
PATIENT_LOCATION_COLUMNS = (
    "pl.patient_location_id, pl.patient_id, pl.label, pl.is_primary, pl.valid_from, pl.valid_to, "
    "l.location_id, l.address, l.location_type, ST_AsGeoJSON(l.geom)::json AS geometry, "
    "l.updated_at AS location_updated_at"
)
PATIENT_LOCATION_FROM = "patient_location pl JOIN location l ON l.location_id = pl.location_id"
# A location is current when it has started and not ended yet.
CURRENT = "pl.valid_from <= now() AND (pl.valid_to IS NULL OR pl.valid_to > now())"


class PatientRepository(PostgresRepository):
    """Data access only: no business rules, no commits (the service owns the transaction)."""

    # ------------------------------------------------------------ patient
    def get(self, patient_id: int) -> Row | None:
        return self.session.execute(
            text(f"SELECT {PATIENT_COLUMNS} FROM patient p WHERE p.patient_id = :id"), {"id": patient_id}
        ).one_or_none()

    def mark_identity_verified(self, patient_id: int) -> None:
        """RD-004: the doctor confirmed the patient's identity before saving a diagnosis."""
        self.session.execute(
            text("UPDATE patient SET identity_verified_at = now(), updated_at = now() WHERE patient_id = :id"),
            {"id": patient_id},
        )

    def search(
        self, q: str | None, limit: int, offset: int, doctor_id: int | None = None
    ) -> tuple[list[Row], int]:
        """`doctor_id`: only patients who have an appointment with this doctor (SY-002)."""
        where, params = [], {}
        if q:
            where.append("p.full_name ILIKE :q")
            params["q"] = f"%{q}%"
        if doctor_id is not None:
            where.append(
                "EXISTS (SELECT 1 FROM appointment a WHERE a.patient_id = p.patient_id AND a.doctor_id = :doctor_id)"
            )
            params["doctor_id"] = doctor_id
        return fetch_page(
            self.session, f"SELECT {PATIENT_COLUMNS} FROM patient p", where, params, "p.patient_id", limit, offset
        )

    def display_names(self, patient_ids: set[int]) -> dict[int, str]:
        if not patient_ids:
            return {}
        rows = self.session.execute(
            text("SELECT patient_id, full_name FROM patient WHERE patient_id = ANY(:ids)"),
            {"ids": sorted(patient_ids)},
        )
        return {patient_id: name for patient_id, name in rows}

    def doctor_has_patient(self, doctor_id: int, patient_id: int) -> bool:
        return self.session.execute(
            text("SELECT EXISTS (SELECT 1 FROM appointment WHERE doctor_id = :d AND patient_id = :p)"),
            {"d": doctor_id, "p": patient_id},
        ).scalar_one()

    def create(self, values: Mapping[str, Any]) -> Row:
        columns = list(values)
        return self.session.execute(
            text(
                f"INSERT INTO patient AS p ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)}) "
                f"RETURNING {PATIENT_COLUMNS}"
            ),
            values,
        ).one()

    def update(self, patient_id: int, values: Mapping[str, Any]) -> Row | None:
        row = update_row(self.session, "patient", "patient_id", patient_id, values, "patient_id")
        return self.get(patient_id) if row else None

    # ------------------------------------------------------------ privacy notice (DM-008) and login
    def acknowledge_notice(self, patient_id: int, notice_version: int) -> None:
        self.session.execute(
            text(
                "INSERT INTO notice_ack (patient_id, notice_version) VALUES (:p, :v) "
                "ON CONFLICT (patient_id, notice_version) DO NOTHING"
            ),
            {"p": patient_id, "v": notice_version},
        )

    def create_login(self, patient_id: int, username: str, password_hash: str) -> None:
        self.session.execute(
            text(
                "INSERT INTO app_user (username, password_hash, role, patient_id) "
                "VALUES (:username, :password_hash, 'patient', :patient_id)"
            ),
            {"username": username, "password_hash": password_hash, "patient_id": patient_id},
        )

    # ------------------------------------------------------------ patient locations
    def get_location(self, patient_id: int, patient_location_id: int) -> Row | None:
        return self.session.execute(
            text(
                f"SELECT {PATIENT_LOCATION_COLUMNS} FROM {PATIENT_LOCATION_FROM} "
                "WHERE pl.patient_id = :p AND pl.patient_location_id = :id"
            ),
            {"p": patient_id, "id": patient_location_id},
        ).one_or_none()

    def list_locations(self, patient_id: int) -> list[Row]:
        return list(
            self.session.execute(
                text(
                    f"SELECT {PATIENT_LOCATION_COLUMNS} FROM {PATIENT_LOCATION_FROM} "
                    "WHERE pl.patient_id = :p ORDER BY pl.valid_from DESC, pl.patient_location_id DESC"
                ),
                {"p": patient_id},
            ).all()
        )

    def primary_location(self, patient_id: int) -> Row | None:
        """The patient's current primary location (the newest one if several overlap)."""
        return self.session.execute(
            text(
                f"SELECT {PATIENT_LOCATION_COLUMNS} FROM {PATIENT_LOCATION_FROM} "
                f"WHERE pl.patient_id = :p AND pl.is_primary AND {CURRENT} "
                "ORDER BY pl.valid_from DESC LIMIT 1"
            ),
            {"p": patient_id},
        ).one_or_none()

    def end_primary_locations(self, patient_id: int, at: datetime | None, except_id: int | None = None) -> None:
        """End every current primary location of the patient at `at` (default: now)."""
        self.session.execute(
            text(
                "UPDATE patient_location pl SET valid_to = coalesce(CAST(:at AS timestamptz), now()), updated_at = now() "
                f"WHERE pl.patient_id = :p AND pl.is_primary AND {CURRENT} "
                "AND pl.patient_location_id IS DISTINCT FROM :except_id"
            ),
            {"p": patient_id, "at": at, "except_id": except_id},
        )

    def add_location(
        self,
        patient_id: int,
        location_id: int,
        label: str | None,
        is_primary: bool,
        valid_from: datetime | None = None,
    ) -> Row:
        new_id = self.session.execute(
            text(
                "INSERT INTO patient_location (patient_id, location_id, label, is_primary, valid_from) "
                "VALUES (:p, :l, :label, :is_primary, coalesce(CAST(:valid_from AS timestamptz), now())) "
                "RETURNING patient_location_id"
            ),
            {"p": patient_id, "l": location_id, "label": label, "is_primary": is_primary, "valid_from": valid_from},
        ).scalar_one()
        return self.get_location(patient_id, new_id)  # type: ignore[return-value]

    def update_location(self, patient_id: int, patient_location_id: int, values: Mapping[str, Any]) -> Row | None:
        row = update_row(
            self.session, "patient_location", "patient_location_id", patient_location_id, values, "patient_location_id"
        )
        return self.get_location(patient_id, patient_location_id) if row else None
