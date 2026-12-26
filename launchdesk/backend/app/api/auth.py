"""Auth routes: register, login, me. First registered user becomes admin."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser
from app.core.security import create_token, hash_password, verify_password
from app.db import get_db
from app.models import User, UserRole
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from app.services.events import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email.lower()).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    is_first = db.query(User).count() == 0
    user = User(
        email=body.email.lower(), name=body.name.strip(),
        password_hash=hash_password(body.password),
        role=UserRole.admin if is_first else UserRole.member,
    )
    db.add(user)
    db.flush()
    audit(db, user, "auth.register", "user", user.id, f"role={user.role.value}")
    db.commit()
    return TokenOut(access_token=create_token(user.id, user.role.value), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled")
    audit(db, user, "auth.login", "user", user.id)
    db.commit()
    return TokenOut(access_token=create_token(user.id, user.role.value), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return UserOut.model_validate(user)
