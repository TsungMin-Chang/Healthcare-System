"""Patients (PAT-001) and their locations (SD-001)."""

from datetime import date

from pydantic import AwareDatetime, EmailStr, Field, SecretStr, field_validator

from app.schemas.common import ApiModel, ApiRequest, Id, PageQuery
from app.schemas.spatial import LocationCreate, LocationRead


class NewAccount(ApiRequest):
    """Optional login created together with the patient (role = patient)."""

    username: str = Field(min_length=3, max_length=100)
    password: SecretStr = Field(min_length=8)


class PatientBase(ApiRequest):
    full_name: str = Field(min_length=1, max_length=200)
    birth_date: date
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=200)
    emergency_contact_phone: str | None = Field(default=None, max_length=30)
    guardian_name: str | None = Field(default=None, max_length=200, description="RD-006: guardian stored as attributes.")
    guardian_phone: str | None = Field(default=None, max_length=30)


class PatientCreate(PatientBase):
    national_id: str | None = Field(
        default=None,
        pattern=r"^[A-Z][0-9A-Z][0-9]{8}$",
        description="Write-only. Stored only as a salted hash (`patient.national_id_hash`). Synthetic data only.",
    )
    privacy_notice_version: int = Field(
        ge=1, description="DM-008: the privacy notice version the patient acknowledged before data collection."
    )
    home_location: LocationCreate | None = Field(default=None, description="Creates the primary home location.")
    account: NewAccount | None = None


class PatientSignUp(NewAccount, PatientBase):
    """The "Create an account" form (PAT-001): a patient's own login and registration details.

    No national ID: the identity is checked in person or on the video call (RD-004), and asking for
    it here would let anyone test whether a given person is a patient.
    """

    privacy_notice_version: int = Field(
        ge=1,
        description="DM-008: the newest privacy notice (`GET /api/privacy-notices`), which the patient read and accepted.",
    )
    home_location: LocationCreate | None = Field(default=None, description="Creates the primary home location (SD-001).")

    @field_validator("birth_date")
    @classmethod
    def _born_already(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("the birth date is in the future")
        return value


class PatientUpdate(ApiRequest):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    birth_date: date | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=200)
    emergency_contact_phone: str | None = Field(default=None, max_length=30)
    guardian_name: str | None = Field(default=None, max_length=200)
    guardian_phone: str | None = Field(default=None, max_length=30)


class PatientLocationRead(ApiModel):
    patient_location_id: int
    patient_id: int
    location: LocationRead
    label: str | None = None
    is_primary: bool
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None = None


class PatientRead(ApiModel):
    patient_id: int
    full_name: str
    birth_date: date
    phone: str | None = None
    email: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    guardian_name: str | None = None
    guardian_phone: str | None = None
    has_national_id: bool = Field(description="True when a national ID hash is on file (the ID itself is never returned).")
    identity_verified_at: AwareDatetime | None = None
    primary_location: PatientLocationRead | None = None
    updated_at: AwareDatetime


class PatientFilter(PageQuery):
    q: str | None = Field(default=None, min_length=1, description="Case-insensitive name search.")


class PatientLocationCreate(ApiRequest):
    """Link an existing location (`location_id`) or create one (`location`)."""

    location_id: Id | None = None
    location: LocationCreate | None = None
    label: str | None = Field(default=None, max_length=100, examples=["home", "daughter's home"])
    is_primary: bool = False
    valid_from: AwareDatetime | None = Field(default=None, description="Defaults to the database time.")


class PatientLocationUpdate(ApiRequest):
    label: str | None = Field(default=None, max_length=100)
    is_primary: bool | None = None
    valid_to: AwareDatetime | None = Field(default=None, description="Ends this address's validity.")
