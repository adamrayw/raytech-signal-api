import os

from fastapi import Cookie, Depends, HTTPException
from itsdangerous import (
    BadSignature,
    SignatureExpired,
    URLSafeTimedSerializer,
)
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User


SESSION_SECRET = os.getenv("SESSION_SECRET")

if not SESSION_SECRET:
    raise RuntimeError(
        "SESSION_SECRET belum dikonfigurasi."
    )


SESSION_COOKIE = "raytech_session"

SESSION_MAX_AGE = 60 * 60 * 24 * 30


serializer = URLSafeTimedSerializer(
    SESSION_SECRET,
    salt="raytech-signal-session",
)


def create_session_token(user_id: int) -> str:
    return serializer.dumps(
        {
            "uid": user_id,
        }
    )


def get_current_user(
    raytech_session: str | None = Cookie(
        default=None,
        alias=SESSION_COOKIE,
    ),
    db: Session = Depends(get_db),
) -> User:

    if not raytech_session:
        raise HTTPException(
            status_code=401,
            detail="Belum login.",
        )

    try:
        payload = serializer.loads(
            raytech_session,
            max_age=SESSION_MAX_AGE,
        )

        user_id = int(payload["uid"])

    except (
        BadSignature,
        SignatureExpired,
        KeyError,
        TypeError,
        ValueError,
    ):
        raise HTTPException(
            status_code=401,
            detail="Sesi tidak valid atau sudah berakhir.",
        )

    user = db.get(User, user_id)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="User tidak ditemukan.",
        )

    return user
