"""Print a bearer token for an existing account without its password (development only).

    docker compose exec backend python scripts/dev_token.py admin
    docker compose exec backend python scripts/dev_token.py --user-id 5

Normally you log in with POST /api/auth/login (Swagger UI: "Try it out", then paste the
`access_token` into "Authorize"). This script is for when you do not know the password. It opens
a real session for the user (SY-002), so the token works like a login token, can be revoked with
POST /api/auth/logout, and stops working when the account is deactivated. The session is logged
in `auth_log` as a login from this script. Refuses to run when APP_ENV=production.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine  # noqa: E402
from app.repositories.postgres.user_repository import UserRepository  # noqa: E402
from app.schemas.enums import AuthEvent  # noqa: E402
from app.services.auth_service import principal_for, start_session  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("username", nargs="?", help="the app_user.username")
    who.add_argument("--user-id", type=int)
    args = parser.parse_args()

    settings = get_settings()
    if settings.app_env == "production":
        sys.exit("dev_token.py is disabled when APP_ENV=production")
    engine = create_db_engine(settings)
    try:
        with Session(engine) as session:
            users = UserRepository(session)
            if args.user_id is not None:
                user = users.get(args.user_id)
            else:
                user_id = session.execute(
                    text("SELECT user_id FROM app_user WHERE username = :u"), {"u": args.username}
                ).scalar_one_or_none()
                user = users.get(user_id) if user_id else None
            if user is None:
                sys.exit(f"no such user: {args.user_id or args.username}")
            if not user.is_active:
                sys.exit(f"user {user.username} is deactivated")
            issued = start_session(session, principal_for(user), settings, None)
            users.log_auth_event(user.username, user.user_id, AuthEvent.login.value, None)
            session.commit()
    finally:
        engine.dispose()
    print(issued.token)
    expires = issued.expires_at.astimezone(settings.tz).isoformat(timespec="seconds")
    print(f"# {user.username} (role={user.role}) expires={expires}", file=sys.stderr)


if __name__ == "__main__":
    main()
