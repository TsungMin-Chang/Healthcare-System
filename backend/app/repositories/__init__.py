"""Data access only, one repository per aggregate.

* `postgres/`: the system of record (SQLAlchemy 2 Core + psycopg 3). Repositories never commit.
* `graph/`: Neo4j. API-side repositories are read-only; `graph/projection_repository.py`
  is the only writer and is used only by the outbox sync worker.
"""
