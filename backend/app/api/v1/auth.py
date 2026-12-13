from __future__ import annotations

from fastapi import APIRouter, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.middleware import limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User, Watchlist
from app.schemas.common import LoginIn, RegisterIn, RiskThresholds, TokenOut, UserOut, UserUpdateIn
from app.services.audit import audit

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.cookie_name,
        token,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        max_age=s.jwt_expiry_minutes * 60,
        path="/",
    )


def _client_key(request: Request, suffix: str) -> str:
    return f"auth:{suffix}:{request.client.host if request.client else 'unknown'}"


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: DB) -> TokenOut:
    limiter.check(_client_key(request, "register"), 10)
    user = User(
        email=body.email.lower(),
        display_name=body.display_name.strip(),
        password_hash=hash_password(body.password),
        default_market=body.default_market,
        preferences={"risk_thresholds": RiskThresholds().model_dump()},
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError("An account with this email already exists") from e
    db.add(Watchlist(user_id=user.id, name="My Watchlist"))
    audit(db, user.id, "auth.register", "user", user.id)
    db.commit()
    token = create_access_token(user.id)
    _set_cookie(response, token)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, response: Response, db: DB) -> TokenOut:
    limiter.check(_client_key(request, "login"), 20)
    user = db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise UnauthorizedError("Invalid email or password")
    audit(db, user.id, "auth.login", "user", user.id)
    db.commit()
    token = create_access_token(user.id)
    _set_cookie(response, token)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/logout", status_code=204)
def logout(response: Response) -> Response:
    response.delete_cookie(get_settings().cookie_name, path="/")
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: UserUpdateIn, user: CurrentUser, db: DB) -> User:
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.default_market is not None:
        user.default_market = body.default_market
    if body.risk_thresholds is not None:
        prefs = dict(user.preferences or {})
        prefs["risk_thresholds"] = body.risk_thresholds.model_dump()
        user.preferences = prefs
    audit(db, user.id, "user.update", "user", user.id)
    db.commit()
    return user
