import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    create_session_token,
    get_current_user,
)
from app.models.user import User
from app.services.oauth import oauth


router = APIRouter(
    tags=["Authentication"]
)


FRONTEND_URL = os.getenv(
    "FRONTEND_URL",
    "https://stock.raytech.cloud",
)

API_URL = os.getenv(
    "API_URL",
    "https://api.stock.raytech.cloud",
)


@router.get("/auth/google/login")
async def google_login(request: Request):
    redirect_uri = (
        f"{API_URL}/auth/google/callback"
    )

    return await oauth.google.authorize_redirect(
        request,
        redirect_uri,
    )


@router.get("/auth/google/callback")
async def google_callback(
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        token = await oauth.google.authorize_access_token(
            request
        )

    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Google authentication gagal.",
        )

    userinfo = token.get("userinfo")

    if not userinfo:
        raise HTTPException(
            status_code=400,
            detail="Google tidak mengembalikan informasi user.",
        )

    google_id = userinfo.get("sub")
    email = userinfo.get("email")

    if not google_id or not email:
        raise HTTPException(
            status_code=400,
            detail="Informasi akun Google tidak lengkap.",
        )

    user = db.scalar(
        select(User).where(
            User.google_id == google_id
        )
    )

    # Jika email sudah pernah terdaftar,
    # link ke Google ID tersebut.
    if not user:
        user = db.scalar(
            select(User).where(
                User.email == email
            )
        )

    if user:
        user.google_id = google_id
        user.email = email
        user.name = userinfo.get("name")
        user.avatar_url = userinfo.get("picture")

    else:
        user = User(
            google_id=google_id,
            email=email,
            name=userinfo.get("name"),
            avatar_url=userinfo.get("picture"),
        )

        db.add(user)

    db.commit()
    db.refresh(user)

    session_token = create_session_token(
        user.id
    )

    response = RedirectResponse(
        url=f"{FRONTEND_URL}/app",
        status_code=302,
    )

    response.set_cookie(
        key=SESSION_COOKIE,
        value=session_token,

        httponly=True,
        secure=True,
        samesite="lax",

        domain=".raytech.cloud",
        path="/",

        max_age=SESSION_MAX_AGE,
    )

    return response


@router.post("/auth/logout")
def logout():
    response = {
        "logged_out": True,
    }

    from fastapi.responses import JSONResponse

    result = JSONResponse(response)

    result.delete_cookie(
        key=SESSION_COOKIE,
        domain=".raytech.cloud",
        path="/",
    )

    return result


@router.get("/me")
def me(
    user: User = Depends(get_current_user),
):
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "avatar_url": user.avatar_url,
    }
