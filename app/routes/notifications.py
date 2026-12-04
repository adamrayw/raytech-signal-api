from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)
from sqlalchemy import (
    func,
    select,
    update,
)
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.notification import Notification
from app.models.user import User


router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
)


def serialize_notification(
    item: Notification,
) -> dict:
    return {
        "id": item.id,
        "alert_id": item.alert_id,
        "symbol": item.symbol,
        "title": item.title,
        "message": item.message,
        "is_read": item.is_read,
        "created_at": item.created_at,
    }


@router.get("")
def get_notifications(
    unread_only: bool = False,
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        select(Notification)
        .where(
            Notification.user_id == user.id
        )
    )

    if unread_only:
        query = query.where(
            Notification.is_read.is_(False)
        )

    query = (
        query
        .order_by(
            Notification.created_at.desc()
        )
        .limit(limit)
    )

    items = db.scalars(
        query
    ).all()

    unread_count = db.scalar(
        select(
            func.count(Notification.id)
        ).where(
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
    )

    return {
        "unread_count": unread_count or 0,
        "count": len(items),
        "items": [
            serialize_notification(item)
            for item in items
        ],
    }


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user.id,
        )
    )

    if not item:
        raise HTTPException(
            status_code=404,
            detail="Notifikasi tidak ditemukan.",
        )

    item.is_read = True

    db.commit()
    db.refresh(item)

    return serialize_notification(item)


@router.post("/read-all")
def mark_all_notifications_read(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
        .values(
            is_read=True
        )
    )

    db.commit()

    return {
        "updated": result.rowcount or 0,
    }
