"""Copies requirement IDs and roles from each endpoint into the OpenAPI spec.

Docstring convention for every endpoint: the first line is the summary and ends with the
requirement IDs it serves in parentheses, e.g. ``"Get one area. (SD-001, SD-004)"``.
The rest of the docstring is the description; IDs mentioned there are only cross-references.

Annotate a router's routes *before* it is included anywhere: FastAPI copies the summary,
description and `openapi_extra` of each route when the router is included.
"""

import re
from collections.abc import Iterable

from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

REQUIREMENT_PREFIXES = ("SD", "GFR", "RD", "DM", "RT", "PAT", "ADM", "SY")
REQUIREMENT_ID = re.compile(rf"\b(?:{'|'.join(REQUIREMENT_PREFIXES)})-\d{{3}}\b")
_TRAILING_IDS = re.compile(rf"\s*\((?:{REQUIREMENT_ID.pattern}(?:,\s*)?)+\)\s*$")


def requirement_sort_key(req_id: str) -> tuple[int, int]:
    prefix, number = req_id.split("-")
    return REQUIREMENT_PREFIXES.index(prefix), int(number)


def _route_roles(route: APIRoute) -> tuple[str, ...] | None:
    """Roles from `allow(...)`; None when the route has no auth dependency (public)."""
    roles = None
    for dependency in route.dependencies:
        found = getattr(dependency.dependency, "roles", None)
        if found is not None:
            roles = found
    return roles


def annotate_routes(routes: Iterable[BaseRoute]) -> None:
    names: set[str] = set()
    for route in routes:
        if not isinstance(route, APIRoute):
            continue
        if route.name in names:
            raise RuntimeError(f"Duplicate operation name '{route.name}'; endpoint function names must be unique.")
        names.add(route.name)

        doc = route.description or ""
        first_line, _, rest = doc.partition("\n")
        # Only the summary line's trailing "(...)" counts; IDs in the body are cross-references.
        trailing = _TRAILING_IDS.search(first_line)
        requirements = sorted(set(REQUIREMENT_ID.findall(trailing.group(0) if trailing else "")), key=requirement_sort_key)
        roles = _route_roles(route)

        parts = [rest.strip()] if rest.strip() else []
        if requirements:
            parts.append("**Requirements:** " + ", ".join(requirements))
        if roles is None:
            parts.append("**Access:** public")
        else:
            parts.append("**Roles:** " + (", ".join(roles) if roles else "any authenticated user"))

        route.summary = route.summary or _TRAILING_IDS.sub("", first_line).strip().rstrip(".")
        route.description = "\n\n".join(parts)
        extra = dict(route.openapi_extra or {})
        extra["x-requirements"] = requirements
        if roles is not None:
            extra["x-roles"] = list(roles)
        route.openapi_extra = extra
