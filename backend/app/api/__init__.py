"""Controllers: FastAPI routers only (validation and HTTP mapping, no business logic).

Every endpoint's docstring starts with a one-line summary ending in the requirement IDs it
serves, e.g. "Get one area. (SD-001, SD-004)". `app.api.annotations` turns these into the
OpenAPI `x-requirements` field and `scripts/requirements_map.py` builds the README table.
"""
