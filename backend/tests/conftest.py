"""Test configuration and the shared database fixtures.

The database tests run against a throwaway PostgreSQL with this branch's schema, connected as the
application role (RD-009):

    docker compose --profile test run --rm tests

Compose starts the `test-db` service for them; it keeps nothing on disk. Each test runs in one
database transaction that is rolled back at the end (the services' commits become savepoints),
so nothing is left behind. Without TEST_POSTGRES_URI the database tests are skipped.

The GFR suite (test_gfr_integration.py) also needs the synthetic seed and a graph; its runner,
backend/tests/run_gfr_integration.ps1, starts its own copies of `test-db` and `test-neo4j`.
"""

import os

# Tests write rows, so they use only TEST_POSTGRES_URI and TEST_NEO4J_URI, never the online
# databases named in the environment or in .env (variables set here win over .env). Without
# TEST_NEO4J_URI (only the GFR runner sets it) Neo4j is never contacted.
TEST_POSTGRES_URI = os.environ.get("TEST_POSTGRES_URI", "")
TEST_NEO4J_URI = os.environ.get("TEST_NEO4J_URI", "")
os.environ["POSTGRES_URI"] = TEST_POSTGRES_URI or "postgresql://nobody@test-db.invalid/none"
os.environ["NEO4J_URI"] = TEST_NEO4J_URI or "neo4j+s://neo4j.invalid:7687"
os.environ["NEO4J_USER"] = "neo4j"
os.environ["NEO4J_PASSWORD"] = os.environ.get("TEST_NEO4J_PASSWORD", "test-only")
os.environ["NEO4J_DATABASE"] = "neo4j" if TEST_NEO4J_URI else ""
os.environ["NEO4J_QUERY_API_URL"] = ""   # derived from NEO4J_URI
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
    if not TEST_POSTGRES_URI:
        pytest.skip("no test database; run `docker compose --profile test run --rm tests`")
    engine = create_db_engine(get_settings())
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("the test database (TEST_POSTGRES_URI) is not reachable")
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
