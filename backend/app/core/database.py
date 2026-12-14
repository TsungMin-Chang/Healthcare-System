"""PostgreSQL connection (SQLAlchemy 2 + psycopg 3).

PostgreSQL is the system of record. The engine is created once in the app lifespan
(`app.main`) and stored on `app.state`; request handlers get it through these dependencies.
Services own transactions: repositories never commit.
"""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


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
    return sessionmaker(bind=engine, expire_on_commit=False)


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
