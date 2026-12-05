"""Turn PostgreSQL constraint errors into clear API errors.

    with database_errors(session):
        repo.create(...)
        session.commit()

| PostgreSQL error            | SQLSTATE | API answer |
|-----------------------------|----------|------------|
| unique_violation            | 23505    | 409 `duplicate` |
| exclusion_violation         | 23P01    | 409 `overlap` (e.g. `shift_overlap` when given) |
| foreign_key_violation       | 23503    | 404 when a referenced id is missing (insert/update), 409 `in_use` when a delete is blocked |
| check_violation             | 23514    | 422 `invalid_value` |
| raise_exception (triggers)  | P0001    | 409 `rule_violation` with the trigger's message |

The session is rolled back before the error is raised.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import ApiError


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)


def _message(exc: DBAPIError) -> str:
    diag = getattr(exc.orig, "diag", None)
    primary = getattr(diag, "message_primary", None)
    detail = getattr(diag, "message_detail", None)
    text = primary or str(exc.orig).splitlines()[0]
    return f"{text} ({detail})" if detail else text


@contextmanager
def database_errors(session: Session, overlap_code: str = "overlap") -> Iterator[None]:
    try:
        yield
    except DBAPIError as exc:
        session.rollback()
        state = _sqlstate(exc)
        message = _message(exc)
        if state == "23505":
            raise ApiError(409, "duplicate", message) from exc
        if state == "23P01":
            raise ApiError(409, overlap_code, message) from exc
        if state == "23503":
            if "still referenced" in message:
                raise ApiError(409, "in_use", message) from exc
            raise ApiError(404, "not_found", message) from exc
        if state == "23514":
            raise ApiError(422, "invalid_value", message) from exc
        if state == "P0001":
            raise ApiError(409, "rule_violation", message) from exc
        raise
