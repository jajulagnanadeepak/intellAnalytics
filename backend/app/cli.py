"""Administration commands.

    python -m app.cli create-user --email a@b.co --name "Ada" --role data_analyst   # asks for the password
    python -m app.cli seed-demo                                                     # one account per role
    python -m app.cli seed-admin                                                    # first admin from DEV_ADMIN_* (development)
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
from app.services.schedule_service import run_due

DEMO = {"cfo": "cfo@zippto.example", "growth_manager": "growth@zippto.example", "operations_manager": "operations@zippto.example",
        "data_analyst": "analyst@zippto.example", "admin": "admin@zippto.example"}


def _password() -> str:
    """From ZIPPTO_PASSWORD (automation) or a hidden prompt; never from the command line, where others could see it."""
    value = os.environ.get("ZIPPTO_PASSWORD") or getpass.getpass("Password: ")
    if len(value) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"The password needs at least {MIN_PASSWORD_LENGTH} characters.")
    return value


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
    sub.add_parser("run-schedules")
    args = parser.parse_args()
    settings = get_settings()
    if args.command == "seed-admin":
        print(ensure_dev_admin(settings))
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
            for path in run_due(session, settings):
                print(path)


if __name__ == "__main__":
    main()
