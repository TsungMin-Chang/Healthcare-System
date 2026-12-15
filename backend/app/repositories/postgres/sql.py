"""Small SQL helpers shared by the PostgreSQL repositories.

Table and column names here always come from our own code (repository constants or the
field names of a Pydantic request model), never from user text, so building them into the
SQL string is safe. Every value is still passed as a bound parameter (`:name`).
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Row, text
from sqlalchemy.orm import Session


def fetch_page(
    session: Session,
    select_sql: str,
    where: list[str],
    params: Mapping[str, Any],
    order_by: str,
    limit: int,
    offset: int,
) -> tuple[list[Row], int]:
    """Run `select_sql WHERE ... ORDER BY ... LIMIT ... OFFSET ...` and count all matches.

    `select_sql` is a full `SELECT ... FROM ...` without WHERE; `where` is a list of
    conditions joined with AND.
    """
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    total = session.execute(text(f"SELECT count(*) FROM ({select_sql}{where_sql}) AS t"), params).scalar_one()
    rows = session.execute(
        text(f"{select_sql}{where_sql} ORDER BY {order_by} LIMIT :_limit OFFSET :_offset"),
        {**params, "_limit": limit, "_offset": offset},
    ).all()
    return list(rows), total


def insert_row(session: Session, table: str, values: Mapping[str, Any], returning: str) -> Row:
    """INSERT one row from {column: value} and return the RETURNING columns."""
    columns = list(values)
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)}) "
        f"RETURNING {returning}"
    )
    return session.execute(text(sql), values).one()


def get_row(session: Session, select_sql: str, id_column: str, id_value: Any) -> Row | None:
    """`select_sql WHERE id_column = :id`, one row or None."""
    return session.execute(text(f"{select_sql} WHERE {id_column} = :_id"), {"_id": id_value}).one_or_none()


def delete_row(session: Session, table: str, id_column: str, id_value: Any, extra_where: str = "", **params: Any) -> bool:
    """DELETE one row by its primary key; True when a row was deleted."""
    sql = f"DELETE FROM {table} WHERE {id_column} = :_id" + (f" AND {extra_where}" if extra_where else "")
    return session.execute(text(sql), {**params, "_id": id_value}).rowcount > 0


def update_row(
    session: Session,
    table: str,
    id_column: str,
    id_value: Any,
    values: Mapping[str, Any],
    returning: str,
    extra_set: Mapping[str, str] | None = None,
    extra_params: Mapping[str, Any] | None = None,
) -> Row | None:
    """UPDATE one row by its primary key and return it (None when the id does not exist).

    `values` are plain columns (column = :column). `extra_set` holds SQL expressions such as
    {"geom": "ST_Multi(ST_GeomFromGeoJSON(:geojson))"} with their parameters in `extra_params`.
    `updated_at` is always set to the database time.
    """
    sets = [f"{column} = :{column}" for column in values]
    sets += [f"{column} = {expr}" for column, expr in (extra_set or {}).items()]
    sets.append("updated_at = now()")
    sql = f"UPDATE {table} SET {', '.join(sets)} WHERE {id_column} = :_id RETURNING {returning}"
    return session.execute(text(sql), {**values, **(extra_params or {}), "_id": id_value}).one_or_none()
