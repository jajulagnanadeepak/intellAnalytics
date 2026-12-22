"""Administration commands.

    python -m app.cli create-user --email a@b.co --name "Ada" --role data_analyst   # asks for the password
    python -m app.cli seed-demo                                                     # one account per role
    python -m app.cli seed-admin                                                    # first admin from DEV_ADMIN_* (development)
    python -m app.cli prebuild                                                      # image build: pipeline + saved analyses
    python -m app.cli reset-password --email a@b.co
    python -m app.cli run-schedules
"""
from __future__ import annotations

import argparse
import getpass
import os
import secrets

from app.core.config import get_settings
from app.core.database import session_scope
from app.core.security import MIN_PASSWORD_LENGTH, ROLES
from app.services.auth_service import AuthService, ensure_dev_admin

# Account commands must stay small: on a 512 MB server they run next to the API, in the same memory. Anything that loads
# the analytics stack (pandas, scipy, DuckDB) is imported only by the command that needs it.

DEMO = {"cfo": "cfo@zippto.example", "growth_manager": "growth@zippto.example", "operations_manager": "operations@zippto.example",
        "data_analyst": "analyst@zippto.example", "admin": "admin@zippto.example"}


def _password() -> str:
    """From ZIPPTO_PASSWORD (automation) or a hidden prompt; never from the command line, where others could see it."""
    value = os.environ.get("ZIPPTO_PASSWORD") or getpass.getpass("Password: ")
    if len(value) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"The password needs at least {MIN_PASSWORD_LENGTH} characters.")
    return value


def prebuild(settings) -> None:
    """Run at image build time, where memory is plentiful (Render builds: 8 GB), for servers that have little (512 MB).

    1. The full pipeline, unchanged, into DATA_DIR, with its metadata in DATABASE_URL (a throwaway SQLite file).
    2. Every parameter-free GET endpoint, through the real application, so the slow analyses are computed once and
       their results saved next to the warehouse (app/core/cache.py). A small server reads them instead of computing.
    The account used for step 2 exists only for these requests and is deleted afterwards.
    """
    import time

    from fastapi.testclient import TestClient
    from sqlalchemy import delete

    from app.core.security import create_token
    from app.main import create_app
    from app.models import AuditEvent, User
    from app.pipelines.run import run_pipeline

    if not settings.database_url.startswith("sqlite"):
        raise SystemExit("prebuild writes a throwaway metadata database; point DATABASE_URL at a SQLite file, never at production.")
    summary = run_pipeline(settings, trigger="build")
    print(f"pipeline: {summary['status']} in {summary['seconds']} s")
    with session_scope() as session:
        user = AuthService(session, settings).create(f"prebuild-{secrets.token_hex(4)}@build.invalid", "Image build", "admin", secrets.token_urlsafe(24))
        token, user_id = create_token(settings, user.id, user.token_version), user.id
    try:
        app = create_app()
        client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
        done, failed, started = 0, [], time.perf_counter()
        for path, ops in app.openapi()["paths"].items():
            if "get" not in ops or "{" in path or not path.startswith("/api/v1/"):
                continue
            status = client.get(path).status_code
            done += 1
            if status >= 500:
                failed.append(f"{status} {path}")
        print(f"saved analyses: {done} endpoints in {time.perf_counter() - started:.0f} s")
        if failed:
            raise SystemExit("prebuild: endpoints failed: " + ", ".join(failed))
    finally:
        with session_scope() as session:
            session.execute(delete(AuditEvent).where(AuditEvent.user_id == user_id))
            session.execute(delete(User).where(User.id == user_id))


def main() -> None:
    parser = argparse.ArgumentParser(description="Zippto Intelligence administration")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", required=True, choices=sorted(ROLES))
    reset = sub.add_parser("reset-password")
    reset.add_argument("--email", required=True)
    sub.add_parser("seed-demo")
    sub.add_parser("seed-admin")
    sub.add_parser("prebuild")
    sub.add_parser("run-schedules")
    args = parser.parse_args()
    settings = get_settings()
    if args.command == "seed-admin":
        print(ensure_dev_admin(settings))
        return
    if args.command == "prebuild":
        prebuild(settings)
        return
    with session_scope() as session:
        accounts = AuthService(session, settings)
        if args.command == "create-user":
            print("created", accounts.create(args.email, args.name, args.role, _password()).email)
        elif args.command == "reset-password":
            user = accounts.by_email(args.email)
            if user is None:
                raise SystemExit("No such account.")
            accounts.set_password(user, _password())
            print("password changed; all sessions ended")
        elif args.command == "seed-demo":
            if settings.is_production:
                raise SystemExit("Demo accounts are not created in production.")
            password = os.environ.get("ZIPPTO_PASSWORD") or secrets.token_urlsafe(12)
            for role, email in DEMO.items():
                user = accounts.by_email(email)
                if user:
                    accounts.set_password(user, password)
                else:
                    accounts.create(email, f"Demo {ROLES[role]['label']}", role, password)
                print(f"{ROLES[role]['label']:20} {email}")
            # A password you chose yourself (ZIPPTO_PASSWORD) is not echoed; a generated one has to be.
            print("Password for all demo accounts: " + ("the value of ZIPPTO_PASSWORD" if os.environ.get("ZIPPTO_PASSWORD") else password))
        else:
            from app.services.schedule_service import run_due

            for path in run_due(session, settings):
                print(path)


if __name__ == "__main__":
    main()
