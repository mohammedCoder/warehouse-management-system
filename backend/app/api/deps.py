import hashlib
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.db.session import get_db
from app.models import (
    CustomerAccount,
    CustomerFacility,
    CustomerMembership,
    User,
    UserSession,
    WarehouseMember,
)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Cookie"},
    )


def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise _unauthorized()

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session = (
        db.query(UserSession)
        .options(joinedload(UserSession.user))
        .filter(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(timezone.utc),
        )
        .one_or_none()
    )
    if session is None or not session.user.is_active:
        raise _unauthorized()
    if (
        session.user.role == "customer"
        and (
            session.user.customer is None
            or not session.user.customer.is_active
        )
    ):
        raise _unauthorized()
    return session.user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_staff(user: CurrentUser) -> User:
    if user.role not in ("admin", "operator"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff access required",
        )
    return user


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required",
        )
    return user


def require_customer(user: CurrentUser) -> User:
    if user.role != "customer" or user.customer_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer portal access required",
        )
    return user


StaffUser = Annotated[User, Depends(require_staff)]
AdminUser = Annotated[User, Depends(require_admin)]
CustomerUser = Annotated[User, Depends(require_customer)]


def accessible_customer_ids(db: Session, user: User) -> set[UUID] | None:
    if user.role == "admin":
        return None
    return {
        customer_id
        for (customer_id,) in db.query(CustomerMembership.customer_id)
        .join(CustomerAccount, CustomerAccount.id == CustomerMembership.customer_id)
        .filter(
            CustomerMembership.user_id == user.id,
            CustomerAccount.is_active.is_(True),
        )
        .all()
    }


def accessible_warehouse_ids(db: Session, user: User) -> set[UUID] | None:
    if user.role == "admin":
        return None
    return {
        warehouse_id
        for (warehouse_id,) in db.query(WarehouseMember.warehouse_id)
        .filter(WarehouseMember.user_id == user.id)
        .all()
    }


def require_customer_access(db: Session, user: User, customer_id: UUID) -> None:
    if user.role == "admin":
        return
    if user.role == "customer" and user.customer_id == customer_id:
        if db.query(CustomerAccount.id).filter(
            CustomerAccount.id == customer_id,
            CustomerAccount.is_active.is_(True),
        ).first():
            return
    if customer_id not in (accessible_customer_ids(db, user) or set()):
        raise HTTPException(status_code=404, detail="Customer not found")


def require_warehouse_access(db: Session, user: User, warehouse_id: UUID) -> None:
    if user.role == "admin":
        return
    if user.role == "customer" and user.customer_id is not None:
        if db.query(CustomerFacility.customer_id).filter(
            CustomerFacility.customer_id == user.customer_id,
            CustomerFacility.warehouse_id == warehouse_id,
        ).first():
            return
    if warehouse_id not in (accessible_warehouse_ids(db, user) or set()):
        raise HTTPException(status_code=404, detail="Warehouse not found")


def require_customer_facility(
    db: Session, user: User, customer_id: UUID, warehouse_id: UUID
) -> None:
    customer_is_active = db.query(CustomerAccount.id).filter(
        CustomerAccount.id == customer_id,
        CustomerAccount.is_active.is_(True),
    ).first()
    if customer_is_active is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    require_customer_access(db, user, customer_id)
    require_warehouse_access(db, user, warehouse_id)
    if not db.query(CustomerFacility.customer_id).filter(
        CustomerFacility.customer_id == customer_id,
        CustomerFacility.warehouse_id == warehouse_id,
    ).first():
        raise HTTPException(
            status_code=404,
            detail="Customer is not enabled for this warehouse",
        )
