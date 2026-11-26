"""Write the OpenAPI spec to docs/openapi.json.

    docker compose exec backend python scripts/export_openapi.py
    python scripts/export_openapi.py --output ../docs/openapi.json      # local venv, from backend/

In the container the repository's docs/ folder is mounted at /docs, so the default output
path resolves to the same file either way. Commit the result whenever the contract changes.
"""

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = BACKEND_DIR.parent / "docs" / "openapi.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    # The spec does not depend on secrets; allow running without a configured environment.
    os.environ.setdefault("POSTGRES_PASSWORD", "unused")
    os.environ.setdefault("NEO4J_PASSWORD", "unused")
    os.environ.setdefault("JWT_SECRET", "unused-for-spec-export-0000000000000000")
    sys.path.insert(0, str(BACKEND_DIR))
    from app.main import app

    spec = app.openapi()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    operations = sum(len(item) for item in spec["paths"].values())
    print(f"wrote {args.output} ({operations} operations, {len(spec['components']['schemas'])} schemas)")


if __name__ == "__main__":
    main()
