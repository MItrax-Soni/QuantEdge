from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import UnauthorizedError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

DB = Annotated[Session, Depends(get_db)]


def _token_from(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(get_settings().cookie_name)


def get_current_user(request: Request, db: DB) -> User:
    token = _token_from(request)
    if not token:
        raise UnauthorizedError("Authentication required")
    uid = decode_access_token(token)
    user = db.get(User, uid) if uid is not None else None
    if user is None:
        raise UnauthorizedError("Session is invalid or expired")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


class Page:
    def __init__(self, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
        self.limit = limit
        self.offset = offset


Paging = Annotated[Page, Depends(Page)]
