import argparse
from getpass import getpass

from sqlalchemy import func

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.demo_seed import seed_demo_data
from app.models import User


def bootstrap_admin() -> None:
    email = input("Admin email: ").strip().lower()
    full_name = input("Admin name: ").strip()
    password = getpass("Admin password (12+ characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")

    with SessionLocal() as db:
        if db.query(User.id).filter(func.lower(User.email) == email).first():
            raise SystemExit("That email already has an account.")
        admin = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()
    print(f"Administrator account created for {email}.")


def seed_demo() -> None:
    if settings.environment.lower() != "development":
        raise SystemExit(
            "Demo data can only be loaded when ENVIRONMENT=development."
        )

    with SessionLocal() as db:
        admin = (
            db.query(User.id)
            .filter(User.role == "admin", User.is_active.is_(True))
            .first()
        )
        if admin is None:
            raise SystemExit("Create an administrator before seeding demo data.")

        summary = seed_demo_data(db)
        db.commit()

    print("Development demo data is ready; existing records were preserved.")
    for table, count in summary.items():
        print(f"  {table}: {count}")
    print("Create operator and customer portal logins from the admin UI as needed.")


def main() -> None:
    parser = argparse.ArgumentParser(description="WMS administrative commands")
    parser.add_argument("command", choices=["bootstrap-admin", "seed-demo"])
    parser.add_argument(
        "--confirm-demo-data",
        action="store_true",
        help="allow seed-demo to add sample records",
    )
    args = parser.parse_args()
    if args.command == "bootstrap-admin":
        bootstrap_admin()
    else:
        if not args.confirm_demo_data:
            raise SystemExit(
                "Pass --confirm-demo-data to explicitly load development sample data."
            )
        seed_demo()


if __name__ == "__main__":
    main()
