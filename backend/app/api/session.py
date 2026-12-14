"""Dependencies that route functions take as parameters.

    def get_patient(patient_id: PathId, db: DbSession, user: CurrentUser) -> PatientRead:

* `DbSession`: the request's SQLAlchemy session (services commit it).
* `CurrentUser`: the logged-in user from the bearer token (the same object `allow(...)` checked).
* `AppSettings`: the application settings.
* `SessionFactory`: makes new sessions, for background tasks that run after the response.
"""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import get_db_session, get_session_factory
from app.core.security import Principal, get_current_principal

DbSession = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[Principal, Depends(get_current_principal)]
AppSettings = Annotated[Settings, Depends(get_settings)]
SessionFactory = Annotated[sessionmaker[Session], Depends(get_session_factory)]
