"""Create the initial admin user from environment variables or arguments."""
import argparse
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import User


def create_admin(db: Session, email: str, display_name: str, password: str) -> User:
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        print(f"Admin user already exists: {email}")
        return existing
    user = User(
        display_name=display_name,
        email=email,
        password_hash=hash_password(password),
        role="admin",
        account_status="active",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    print(f"Created admin user: {email}")
    return user


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the initial EduTrack admin user.")
    parser.add_argument("--email", default=os.getenv("ADMIN_EMAIL", "admin@edutrack.com"))
    parser.add_argument("--name", default=os.getenv("ADMIN_NAME", "Administrador"))
    parser.add_argument("--password", default=os.getenv("ADMIN_PASSWORD"))
    args = parser.parse_args()

    if not args.password:
        raise SystemExit("Provide a password via --password or ADMIN_PASSWORD env var.")

    db = SessionLocal()
    try:
        create_admin(db, args.email, args.name, args.password)
    finally:
        db.close()


if __name__ == "__main__":
    main()
