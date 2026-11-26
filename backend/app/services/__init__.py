"""Business logic. The only layer that coordinates PostgreSQL and Neo4j.

Rules:
* Services own transactions (`session.begin()` / commit / rollback); repositories never commit.
* Writes go to PostgreSQL only. Neo4j changes arrive through the outbox worker (GFR-004).
* Row-level access rules (SY-002) are enforced here, using the `Principal` from the token.
* Raise `app.core.errors.ApiError` subclasses (NotFound, Conflict, ...) for expected failures.
"""
