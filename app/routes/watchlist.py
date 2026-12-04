import re

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.models.watchlist import WatchlistItem


router = APIRouter(
    prefix="/watchlist",
    tags=["Watchlist"],
)


def normalize_symbol(symbol: str) -> str:
    symbol = (
        symbol
        .upper()
        .strip()
        .replace(".JK", "")
    )

    if not re.fullmatch(
        r"[A-Z0-9]{1,16}",
        symbol,
    ):
        raise HTTPException(
            status_code=400,
            detail="Kode saham tidak valid.",
        )

    return symbol


@router.get("")
def get_watchlist(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = db.scalars(
        select(WatchlistItem)
        .where(
            WatchlistItem.user_id == user.id
        )
        .order_by(
            WatchlistItem.created_at.desc()
        )
    ).all()

    return {
        "count": len(items),
        "items": [
            {
                "id": item.id,
                "symbol": item.symbol,
                "created_at": item.created_at,
            }
            for item in items
        ],
    }


@router.post(
    "/{symbol}",
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist(
    symbol: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    symbol = normalize_symbol(symbol)

    existing = db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user.id,
            WatchlistItem.symbol == symbol,
        )
    )

    if existing:
        return {
            "symbol": symbol,
            "watchlisted": True,
        }

    item = WatchlistItem(
        user_id=user.id,
        symbol=symbol,
    )

    db.add(item)

    try:
        db.commit()

    except IntegrityError:
        db.rollback()

    return {
        "symbol": symbol,
        "watchlisted": True,
    }


@router.delete("/{symbol}")
def remove_watchlist(
    symbol: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    symbol = normalize_symbol(symbol)

    item = db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user.id,
            WatchlistItem.symbol == symbol,
        )
    )

    if item:
        db.delete(item)
        db.commit()

    return {
        "symbol": symbol,
        "watchlisted": False,
    }
