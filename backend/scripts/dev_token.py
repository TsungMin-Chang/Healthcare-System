"""Print a development JWT so the stub endpoints can be called before login exists.

    docker compose exec backend python scripts/dev_token.py --role admin
    docker compose exec backend python scripts/dev_token.py --role patient --patient-id 1

Paste the token into Swagger UI's "Authorize" button (/docs). Run it inside the backend
container so it signs with the same JWT_SECRET. Refuses to run when APP_ENV=production.
The user id is not checked against `app_user`. The remote diagnosis endpoints need a real
one, with the matching --doctor-id / --patient-id, because access_log references the user.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.security import Principal, create_access_token  # noqa: E402
from app.schemas.enums import Role  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--role", required=True, choices=[r.value for r in Role])
    parser.add_argument("--user-id", type=int, default=1)
    parser.add_argument("--username", default=None)
    parser.add_argument("--patient-id", type=int)
    parser.add_argument("--doctor-id", type=int)
    parser.add_argument("--crew-member-id", type=int)
    args = parser.parse_args()

    settings = get_settings()
    if settings.app_env == "production":
        sys.exit("dev_token.py is disabled when APP_ENV=production")
    principal = Principal(
        user_id=args.user_id,
        username=args.username or f"dev-{args.role}",
        role=Role(args.role),
        patient_id=args.patient_id,
        doctor_id=args.doctor_id,
        crew_member_id=args.crew_member_id,
    )
    token, expires = create_access_token(principal, settings)
    print(token)
    print(f"# role={args.role} expires={expires.isoformat()}", file=sys.stderr)


if __name__ == "__main__":
    main()
