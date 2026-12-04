import re
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.alert import Alert
from app.models.user import User


router = APIRouter(
    prefix="/alerts",
    tags=["Alerts"],
)


AlertType = Literal[
    "price_above",
    "price_below",
    "rsi_above",
    "rsi_below",
    "break_support",
    "break_resistance",
]


class AlertCreate(BaseModel):
    symbol: str
    alert_type: AlertType

    target_value: float

    reference_value: float | None = None


class AlertUpdate(BaseModel):
    target_value: float | None = None
    reference_value: float | None = None
    is_active: bool | None = None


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


def serialize_alert(alert: Alert) -> dict:
    return {
        "id": alert.id,
        "symbol": alert.symbol,
        "alert_type": alert.alert_type,
        "target_value": alert.target_value,
        "reference_value": alert.reference_value,
        "is_active": alert.is_active,
        "last_condition": alert.last_condition,
        "last_triggered_at":
            alert.last_triggered_at,
        "created_at": alert.created_at,
        "updated_at": alert.updated_at,
    }


@router.get("")
def get_alerts(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alerts = db.scalars(
        select(Alert)
        .where(
            Alert.user_id == user.id
        )
        .order_by(
            Alert.created_at.desc()
        )
    ).all()

    return {
        "count": len(alerts),
        "items": [
            serialize_alert(alert)
            for alert in alerts
        ],
    }


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
)
def create_alert(
    payload: AlertCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    symbol = normalize_symbol(
        payload.symbol
    )

    if payload.alert_type in {
        "rsi_above",
        "rsi_below",
    }:
        if not (
            0 <= payload.target_value <= 100
        ):
            raise HTTPException(
                status_code=400,
                detail="Target RSI harus antara 0 dan 100.",
            )

    if payload.alert_type in {
        "price_above",
        "price_below",
        "break_support",
        "break_resistance",
    }:
        if payload.target_value <= 0:
            raise HTTPException(
                status_code=400,
                detail="Target harga harus lebih dari 0.",
            )

    alert = Alert(
        user_id=user.id,
        symbol=symbol,
        alert_type=payload.alert_type,
        target_value=payload.target_value,
        reference_value=payload.reference_value,
        is_active=True,
        last_condition=None,
    )

    db.add(alert)
    db.commit()
    db.refresh(alert)

    return serialize_alert(alert)


@router.patch("/{alert_id}")
def update_alert(
    alert_id: int,
    payload: AlertUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = db.scalar(
        select(Alert).where(
            Alert.id == alert_id,
            Alert.user_id == user.id,
        )
    )

    if not alert:
        raise HTTPException(
            status_code=404,
            detail="Alert tidak ditemukan.",
        )

    if payload.target_value is not None:
        if alert.alert_type in {
            "rsi_above",
            "rsi_below",
        }:
            if not (
                0 <= payload.target_value <= 100
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Target RSI harus antara 0 dan 100.",
                )

        else:
            if payload.target_value <= 0:
                raise HTTPException(
                    status_code=400,
                    detail="Target harga harus lebih dari 0.",
                )

        alert.target_value = (
            payload.target_value
        )

        # Threshold berubah:
        # evaluation state harus di-reset.
        alert.last_condition = None

    if payload.reference_value is not None:
        alert.reference_value = (
            payload.reference_value
        )

    if payload.is_active is not None:
        alert.is_active = (
            payload.is_active
        )

        if payload.is_active:
            # Re-arm setelah alert diaktifkan lagi.
            alert.last_condition = None

    db.commit()
    db.refresh(alert)

    return serialize_alert(alert)


@router.delete("/{alert_id}")
def delete_alert(
    alert_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = db.scalar(
        select(Alert).where(
            Alert.id == alert_id,
            Alert.user_id == user.id,
        )
    )

    if not alert:
        return {
            "deleted": False,
        }

    db.delete(alert)
    db.commit()

    return {
        "id": alert_id,
        "deleted": True,
    }
