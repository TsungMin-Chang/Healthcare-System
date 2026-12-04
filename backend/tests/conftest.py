"""Test configuration and the shared database fixtures.

Settings need these variables; inside the backend container the real ones are already set,
so `setdefault` leaves them alone.

Database tests run inside the backend container, which connects as the application role:

    docker compose exec backend pytest

Each test runs in one database transaction that is rolled back at the end (the services' commits
become savepoints), so nothing is left behind. They are skipped when PostgreSQL is unreachable.
"""

import os

os.environ.setdefault("POSTGRES_PASSWORD", "test-only")
os.environ.setdefault("NEO4J_PASSWORD", "test-only")
os.environ.setdefault("JWT_SECRET", "test-only-secret-0123456789abcdef0123")

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402
from sqlalchemy import Engine, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import create_db_engine, get_db_session, install_audit_context  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    engine = create_db_engine(get_settings())
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("PostgreSQL is not reachable (run inside the backend container)")
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    install_audit_context(session)
    yield session
    session.close()
    outer.rollback()
    connection.close()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return get_settings().model_copy(
        update={"evidence_dir": tmp_path, "evidence_encryption_key": SecretStr("ab" * 32), "evidence_key_id": "test"}
    )


@pytest.fixture
def client(db: Session, settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)

    def request_session() -> Iterator[Session]:
        try:
            yield db
        finally:
            db.rollback()  # like the end of a real request: uncommitted work is dropped

    app.dependency_overrides[get_db_session] = request_session
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as test_client:
        yield test_client
