"""Create the first administrator interactively for a non-demo deployment."""

import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from .database import SessionLocal
from .models import User
from .security import hash_password


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("full_name")
    args = parser.parse_args()

    try:
        email = TypeAdapter(EmailStr).validate_python(args.email)
    except ValidationError as exc:
        parser.error(f"invalid email address: {exc.errors()[0]['msg']}")

    password = getpass("Initial admin password (12+ characters): ")
    confirmation = getpass("Confirm password: ")
    if len(password) < 12 or len(password.encode("utf-8")) > 72:
        parser.error(
            "password must be at least 12 characters and at most 72 UTF-8 bytes"
        )
    if password != confirmation:
        parser.error("passwords do not match")

    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.role == "admin")):
            parser.error(
                "an administrator already exists; refusing to add another bootstrap account"
            )
        if db.scalar(select(User.id).where(User.email == str(email))):
            parser.error("that email already belongs to an account")
        db.add(
            User(
                email=str(email),
                full_name=args.full_name,
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    print(f"Created initial administrator {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
