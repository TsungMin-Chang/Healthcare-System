"""Building blocks shared by every module: base models, pagination, errors, GeoJSON.

API conventions (see README "API conventions"):
* JSON field names are snake_case and match the PostgreSQL column names.
* Timestamps are ISO 8601 with an offset (`AwareDatetime`); naive values are rejected.
* Geometries are GeoJSON (RFC 7946), WGS 84 longitude/latitude (SRID 4326).
* Errors use one format, `ProblemDetail` (RFC 9457, `application/problem+json`).
"""

from datetime import time
from typing import Annotated, Generic, TypeVar

from fastapi import Path
from geojson_pydantic import LineString, MultiPolygon, Point, Polygon
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")


class ApiModel(BaseModel):
    """Base for response models (can be built from ORM rows / dicts)."""

    model_config = ConfigDict(from_attributes=True)


class ApiRequest(BaseModel):
    """Base for request bodies: unknown fields are rejected with 422."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class QueryModel(BaseModel):
    """Base for query-parameter models (`Annotated[Model, Query()]`)."""


class PageQuery(QueryModel):
    limit: int = Field(default=50, ge=1, le=500, description="Page size.")
    offset: int = Field(default=0, ge=0, description="Number of items to skip.")


class Page(ApiModel, Generic[T]):
    """One page of a collection."""

    items: list[T]
    total: int = Field(description="Total number of items matching the filters.")
    limit: int
    offset: int


# ---------------------------------------------------------------- errors (one shared format)
class FieldError(ApiModel):
    loc: list[str | int] = Field(description="Where the error is, e.g. ['body', 'geometry', 'coordinates'].")
    msg: str
    type: str


class ProblemDetail(ApiModel):
    """RFC 9457 Problem Details. Every 4xx/5xx response uses this body."""

    type: str = Field(default="about:blank", description="URI identifying the problem type.")
    title: str = Field(description="Short summary, the HTTP reason phrase by default.")
    status: int = Field(description="HTTP status code.")
    detail: str | None = Field(default=None, description="Human-readable explanation of this occurrence.")
    instance: str | None = Field(default=None, description="Request path that caused the problem.")
    code: str = Field(description="Stable machine-readable error code, e.g. `not_found`, `booking_conflict`.")
    errors: list[FieldError] | None = Field(default=None, description="Field-level validation errors (422).")
    requirements: list[str] | None = Field(
        default=None, description="Requirement IDs served by the endpoint (set on 501 Not Implemented)."
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "type": "about:blank",
                "title": "Conflict",
                "status": 409,
                "detail": "Doctor 12 already has an appointment between 09:00 and 09:30.",
                "instance": "/api/appointments",
                "code": "booking_conflict",
            }
        }
    )


# ---------------------------------------------------------------- ids and small value objects
PathId = Annotated[int, Path(ge=1)]
Id = Annotated[int, Field(ge=1)]
DayOfWeek = Annotated[int, Field(ge=0, le=6, description="0 = Sunday ... 6 = Saturday (PostgreSQL DOW).")]
Icd10Code = Annotated[str, Field(pattern=r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$", examples=["J06.9"])]
Sha256Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class TimePeriod(ApiModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class TimeWindowRequest(ApiRequest):
    """Mixin-style base for request bodies carrying [starts_at, ends_at)."""

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _check_order(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class DailyTimeRange(ApiModel):
    """A TIME range interpreted in the application time zone (e.g. 08:00-17:00)."""

    start_time: time
    end_time: time


# ---------------------------------------------------------------- GeoJSON
# Re-exported so modules import geometry types from one place.
AreaGeometry = Annotated[
    Polygon | MultiPolygon,
    Field(discriminator="type", description="GeoJSON Polygon or MultiPolygon; stored as MultiPolygon."),
]
TrafficGeometry = Annotated[
    Point | LineString | Polygon,
    Field(discriminator="type", description="Point (snapped to the nearest road segment), LineString or Polygon."),
]

__all__ = [
    "ApiModel",
    "ApiRequest",
    "AreaGeometry",
    "DailyTimeRange",
    "DayOfWeek",
    "FieldError",
    "Icd10Code",
    "Id",
    "LineString",
    "MultiPolygon",
    "Page",
    "PageQuery",
    "PathId",
    "Point",
    "Polygon",
    "ProblemDetail",
    "QueryModel",
    "Sha256Hex",
    "TimePeriod",
    "TimeWindowRequest",
    "TrafficGeometry",
]
