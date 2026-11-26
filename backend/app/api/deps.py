"""Shared FastAPI dependencies and response declarations for the controllers."""

from fastapi import Depends
from fastapi.params import Depends as DependsParam

from app.core.errors import problem_responses
from app.core.security import require_roles
from app.schemas.enums import Role

P, D, C, A, R = Role.patient, Role.doctor, Role.crew, Role.admin, Role.custodian

# Every protected router documents these; routes add 404/409 where they apply.
PROTECTED_RESPONSES = problem_responses(401, 403, 422, 501)
NOT_FOUND = problem_responses(404)
NOT_FOUND_OR_CONFLICT = problem_responses(404, 409)
CONFLICT = problem_responses(409)


def allow(*roles: Role) -> DependsParam:
    """`dependencies=[allow(A, D)]`: require a bearer token with one of these roles.

    `allow()` with no roles admits any authenticated user. The role list is copied into
    the OpenAPI spec (`x-roles`). Row-level checks live in the services.
    """
    return Depends(require_roles(*roles))
