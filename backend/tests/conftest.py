"""Test configuration.

Settings need these variables; inside the backend container the real ones are already set,
so `setdefault` leaves them alone.
"""

import os

os.environ.setdefault("POSTGRES_PASSWORD", "test-only")
os.environ.setdefault("NEO4J_PASSWORD", "test-only")
os.environ.setdefault("JWT_SECRET", "test-only-secret-0123456789abcdef0123")
