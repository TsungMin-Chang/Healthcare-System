"""Send application-owned Cypher statements to Neo4j's HTTP Query API."""

from base64 import b64encode
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from json import dumps, loads
from typing import Any
from urllib.parse import quote, urlsplit

from app.core.config import Settings
from app.core.errors import ApiError


def run_query_api(settings: Settings, statement: str, parameters: dict[str, Any]) -> list[dict[str, Any]]:
    bolt = urlsplit(settings.neo4j_uri)
    origin = urlsplit(settings.neo4j_query_api_url) if settings.neo4j_query_api_url else None
    if origin is not None and (
        origin.scheme not in {"http", "https"} or origin.path not in {"", "/"}
        or origin.username or origin.password or origin.query or origin.fragment
    ):
        raise ApiError(502, "graph_query_api_unavailable", "The Neo4j Query API origin is invalid.")

    host = origin.hostname if origin is not None else bolt.hostname
    if not host:
        raise ApiError(502, "graph_query_api_unavailable", "The Neo4j Query API host is missing.")
    tls = origin.scheme == "https" if origin is not None else bolt.scheme.endswith(("+s", "+ssc"))
    connection_type = HTTPSConnection if tls else HTTPConnection
    port = origin.port if origin is not None else (443 if tls else 7474)
    credentials = f"{settings.neo4j_user}:{settings.neo4j_password.get_secret_value()}"
    authorization = b64encode(credentials.encode()).decode("ascii")
    if not settings.neo4j_database:   # the HTTP path names the database; Bolt can use the home database
        raise ApiError(502, "graph_query_api_unavailable", "Set NEO4J_DATABASE to use the Neo4j Query API.")
    path = f"/db/{quote(settings.neo4j_database, safe='')}/query/v2"
    connection = connection_type(host, port, timeout=settings.db_connect_timeout_seconds)
    try:
        connection.request(
            "POST", path, body=dumps({"statement": statement, "parameters": parameters, "accessMode": "Read"}),
            headers={"Authorization": f"Basic {authorization}", "Content-Type": "application/json",
                     "Accept": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 202:
            raise ApiError(502, "graph_query_api_unavailable", f"The Neo4j Query API returned HTTP {response.status}.")
        result = loads(response.read())
        if result.get("errors"):
            raise ApiError(502, "graph_query_api_failed", "Neo4j could not run the graph query.")
        data = result["data"]
        return [dict(zip(data["fields"], row, strict=True)) for row in data["values"]]
    except (OSError, HTTPException, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ApiError(502, "graph_query_api_unavailable", "Could not read a response from the Neo4j Query API.") from exc
    finally:
        connection.close()
