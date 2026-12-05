"""Build a `Page[...]` response from repository rows."""

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from pydantic import BaseModel

from app.schemas.common import Page, PageQuery

M = TypeVar("M", bound=BaseModel)


def to_page(
    rows: Sequence[Any], total: int, query: PageQuery, model: type[M], convert: Callable[[Any], M] | None = None
) -> Page[M]:
    """`convert` turns one row into the model; default `model.model_validate(row)`."""
    items = [convert(row) if convert else model.model_validate(row) for row in rows]
    return Page[model](items=items, total=total, limit=query.limit, offset=query.offset)  # type: ignore[valid-type]
