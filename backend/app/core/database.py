"""PostgreSQL connection (SQLAlchemy 2 + psycopg 3).

PostgreSQL is the system of record. The engine is created once in the app lifespan
(`app.main`) and stored on `app.state`; request handlers get it through these dependencies.
Services own transactions: repositories never commit.

RD-009 wants the API to connect as the application role (db/init/30_app_role.sql), which cannot
read clinical content directly; the tests do, and POSTGRES_URI should name that role once the
online database has it. Services call `set_audit_context` before touching clinical records; the
context is then written into every transaction of the session (RD-009).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from fastapi import Request
from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.core.config import Settings

if TYPE_CHECKING:  # app.core.audit imports app.core.security, which imports this module
    from app.core.audit import AuditContext

_AUDIT_KEY = "audit_context"
_SET_CONTEXT = text(
    "SELECT set_config('app.user_id', :user_id, true), set_config('app.ip_address', :ip_address, true),"
    " set_config('app.purpose_code', :purpose_code, true), set_config('app.status_note', '', true)"
)


def create_db_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.postgres_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={
            "connect_timeout": settings.db_connect_timeout_seconds,
            "application_name": "adb-backend",
        },
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    install_audit_context(factory)
    return factory


def get_engine(request: Request) -> Engine:
    return request.app.state.db_engine


def get_session_factory(request: Request) -> sessionmaker[Session]:
    """For work that runs after the response (BackgroundTasks) and needs its own session."""
    return request.app.state.db_session_factory


def get_db_session(request: Request) -> Iterator[Session]:
    """One session per request. The service layer decides when to commit."""
    session_factory: sessionmaker[Session] = request.app.state.db_session_factory
    with session_factory() as session:
        yield session


# ---------------------------------------------------------------- access log context (RD-009)
def install_audit_context(target: sessionmaker[Session] | Session) -> None:
    """Write the session's audit context into each transaction it begins."""
    event.listen(target, "after_begin", _apply_audit_context)


def set_audit_context(session: Session, context: AuditContext) -> None:
    """Attach the context; it applies to the current transaction and every later one."""
    session.info[_AUDIT_KEY] = context
    if session.in_transaction():
        _write_context(session.connection(), context)


def set_transaction_setting(session: Session, name: str, value: str | None) -> None:
    """Set one `app.<name>` setting for the current transaction only (e.g. `status_note`)."""
    session.execute(text("SELECT set_config(:name, :value, true)"), {"name": f"app.{name}", "value": value or ""})


def _apply_audit_context(session: Session, _transaction: SessionTransaction, connection: Connection) -> None:
    context = session.info.get(_AUDIT_KEY)
    if context is not None:
        _write_context(connection, context)


def _write_context(connection: Connection, context: AuditContext) -> None:
    connection.execute(
        _SET_CONTEXT,
        {"user_id": str(context.user_id), "ip_address": context.ip_address or "", "purpose_code": context.purpose_code},
    )
