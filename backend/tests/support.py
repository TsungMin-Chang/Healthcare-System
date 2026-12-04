"""Helpers shared by the database tests."""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Principal
from app.services.auth_service import start_session


def bearer(db: Session, principal: Principal, settings: Settings) -> dict[str, str]:
    """An Authorization header with a token whose session is stored (committed to the test's savepoint)."""
    issued = start_session(db, principal, settings, None)
    db.commit()
    return {"Authorization": f"Bearer {issued.token}"}
