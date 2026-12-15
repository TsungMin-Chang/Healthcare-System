"""One shared error format for the whole API: RFC 9457 Problem Details.

Raise `ApiError` (or a subclass) anywhere in the request path; the handlers installed by
`install_error_handlers` turn it, and FastAPI/Starlette's own errors, into a
`ProblemDetail` body served as `application/problem+json`.
"""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.common import FieldError, ProblemDetail

log = logging.getLogger(__name__)

PROBLEM_MEDIA_TYPE = "application/problem+json"


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str | None = None,
        *,
        title: str | None = None,
        errors: list[FieldError] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail or code)
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.title = title
        self.errors = errors
        self.headers = headers


class NotImplementedYet(ApiError):
    """Raised by contract stubs. The 501 body lists the requirement IDs of the route."""

    def __init__(self) -> None:
        super().__init__(
            501,
            "not_implemented",
            "This endpoint is defined in the API contract but not implemented yet.",
        )


class NotFound(ApiError):
    def __init__(self, what: str, ident: object) -> None:
        super().__init__(404, "not_found", f"{what} {ident} does not exist.")


class Conflict(ApiError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(409, code, detail)


class Forbidden(ApiError):
    """Authenticated, but this user may not act on this record (row-level rule)."""

    def __init__(self, detail: str) -> None:
        super().__init__(403, "forbidden", detail)


def _status_code_name(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "error"


def _route_requirements(request: Request) -> list[str] | None:
    route = request.scope.get("route")
    extra = getattr(route, "openapi_extra", None) or {}
    return extra.get("x-requirements") or None


def problem_response(
    request: Request,
    status_code: int,
    code: str,
    detail: str | None = None,
    *,
    title: str | None = None,
    errors: list[FieldError] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ProblemDetail(
        title=title or HTTPStatus(status_code).phrase,
        status=status_code,
        detail=detail,
        instance=request.url.path,
        code=code,
        errors=errors,
        requirements=_route_requirements(request) if status_code == 501 else None,
    )
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True),
        status_code=status_code,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return problem_response(
            request, exc.status_code, exc.code, exc.detail, title=exc.title, errors=exc.errors, headers=exc.headers
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else None
        return problem_response(
            request, exc.status_code, _status_code_name(exc.status_code), detail, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            FieldError(loc=list(err.get("loc", ())), msg=str(err.get("msg", "")), type=str(err.get("type", "")))
            for err in exc.errors()
        ]
        return problem_response(request, 422, "validation_error", "The request is not valid.", errors=errors)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return problem_response(request, 500, "internal_error", "Unexpected server error.")


_DESCRIPTIONS: dict[int, str] = {
    400: "Bad request.",
    401: "Missing, invalid or expired bearer token.",
    403: "The user's role, or the row-level rules, do not allow this action.",
    404: "The resource does not exist (or is not visible to this user).",
    409: "Conflict with the current state (double booking, retention lock, signed record, ...).",
    413: "The uploaded file is larger than the allowed size.",
    422: "Request validation failed; see `errors`.",
    429: "Too many failed attempts; retry after the number of seconds in `Retry-After`.",
    500: "Unexpected server error.",
    501: "Defined in the API contract but not implemented yet.",
    503: "A database is unavailable.",
}


def problem_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """`responses=` entries documenting ProblemDetail bodies for the given status codes."""
    return {code: {"model": ProblemDetail, "description": _DESCRIPTIONS.get(code, "Error.")} for code in status_codes}
