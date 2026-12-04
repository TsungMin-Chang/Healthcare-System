"""Who is acting, from where and why: the context of the clinical access log (RD-009).

Every transaction that touches clinical records carries this context. `app.core.database`
copies it into PostgreSQL settings (`app.user_id`, `app.ip_address`, `app.purpose_code`) at the
start of each transaction; the logged read functions and the logging triggers read them
(see `design/model.py`, section "clinical access log").
"""

from dataclasses import dataclass, replace
from ipaddress import ip_address
from typing import Annotated

from fastapi import Depends, Request

from app.core.security import Principal, get_current_principal
from app.schemas.enums import Role

# DM-006 processing purpose recorded with each access, by role (codes from db/init/20_reference_data.sql).
DEFAULT_PURPOSE: dict[Role, str] = {
    Role.doctor: "clinical_record",
    Role.crew: "clinical_record",
    Role.patient: "patient_access",
    Role.custodian: "records_management",
    Role.admin: "records_management",
}


@dataclass(frozen=True)
class AuditContext:
    principal: Principal
    ip_address: str | None
    purpose_code: str

    @property
    def user_id(self) -> int:
        return self.principal.user_id

    def with_purpose(self, purpose_code: str) -> "AuditContext":
        return replace(self, purpose_code=purpose_code)


def client_ip(request: Request) -> str | None:
    """The caller's address, or None when it is not an IP address (e.g. the test client)."""
    host = request.client.host if request.client else None
    try:
        return str(ip_address(host)) if host else None
    except ValueError:
        return None


def get_audit_context(
    request: Request, principal: Annotated[Principal, Depends(get_current_principal)]
) -> AuditContext:
    return AuditContext(principal, client_ip(request), DEFAULT_PURPOSE[principal.role])
