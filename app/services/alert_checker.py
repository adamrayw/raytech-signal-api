from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.notification import Notification
from app.providers.idx_edge import IDXEdgeProvider
from app.services.analysis import analyze_stock


PRICE_TYPES = {
    "price_above",
    "price_below",
    "break_support",
    "break_resistance",
}

TECHNICAL_TYPES = {
    "rsi_above",
    "rsi_below",
}

CLOSED_MARKET_STATES = {
    "weekend",
    "closed",
    "holiday",
    "preopen",
    "pre_open",
    "after_hours",
}


class AlertChecker:
    def __init__(
        self,
        provider: IDXEdgeProvider,
    ):
        self.provider = provider

    @staticmethod
    def _chunks(
        items: list[str],
        size: int = 20,
    ):
        for i in range(0, len(items), size):
            yield items[i:i + size]

    def _load_quotes(
        self,
        symbols: list[str],
    ) -> tuple[dict, dict]:
        quotes = {}
        market = {}

        for batch in self._chunks(
            symbols,
            20,
        ):
            payload = self.provider.get_price_list(
                batch
            )

            if not isinstance(payload, dict):
                continue

            batch_stocks = (
                payload.get("stocks") or {}
            )

            quotes.update(batch_stocks)

            if not market:
                market = (
                    payload.get("market")
                    or {}
                )

        return quotes, market

    def _load_technical(
        self,
        symbols: set[str],
    ) -> dict[str, dict]:
        result = {}

        for symbol in symbols:
            try:
                history = self.provider.get_history(
                    symbol,
                    period="1y",
                    interval="1d",
                )

                if history is None:
                    continue

                analysis = analyze_stock(
                    history
                )

                if analysis:
                    result[symbol] = analysis

            except Exception as exc:
                print(
                    f"[alerts] technical "
                    f"{symbol} gagal: {exc}"
                )

        return result

    @staticmethod
    def _evaluate(
        alert: Alert,
        quote: dict | None,
        technical: dict | None,
    ) -> tuple[bool | None, float | None]:
        if alert.alert_type in PRICE_TYPES:
            if not quote:
                return None, None

            raw_price = quote.get(
                "last_price"
            )

            if raw_price is None:
                return None, None

            value = float(raw_price)

        elif alert.alert_type in TECHNICAL_TYPES:
            if not technical:
                return None, None

            raw_rsi = technical.get(
                "rsi_14"
            )

            if raw_rsi is None:
                return None, None

            value = float(raw_rsi)

        else:
            return None, None

        target = float(
            alert.target_value
        )

        if alert.alert_type in {
            "price_above",
            "break_resistance",
        }:
            condition = value > target

        elif alert.alert_type in {
            "price_below",
            "break_support",
        }:
            condition = value < target

        elif alert.alert_type == "rsi_above":
            condition = value > target

        elif alert.alert_type == "rsi_below":
            condition = value < target

        else:
            return None, None

        return condition, value

    @staticmethod
    def _notification_content(
        alert: Alert,
        current_value: float,
    ) -> tuple[str, str]:
        symbol = alert.symbol
        target = float(
            alert.target_value
        )

        if alert.alert_type == "price_above":
            return (
                f"{symbol} menembus target harga",
                (
                    f"Harga {symbol} berada di "
                    f"Rp{current_value:,.0f}, "
                    f"di atas target "
                    f"Rp{target:,.0f}."
                ),
            )

        if alert.alert_type == "price_below":
            return (
                f"{symbol} turun melewati target",
                (
                    f"Harga {symbol} berada di "
                    f"Rp{current_value:,.0f}, "
                    f"di bawah target "
                    f"Rp{target:,.0f}."
                ),
            )

        if alert.alert_type == "break_resistance":
            return (
                f"{symbol} break resistance",
                (
                    f"Harga {symbol} berada di "
                    f"Rp{current_value:,.0f}, "
                    f"melewati resistance "
                    f"Rp{target:,.0f}."
                ),
            )

        if alert.alert_type == "break_support":
            return (
                f"{symbol} break support",
                (
                    f"Harga {symbol} berada di "
                    f"Rp{current_value:,.0f}, "
                    f"turun melewati support "
                    f"Rp{target:,.0f}."
                ),
            )

        if alert.alert_type == "rsi_above":
            return (
                f"RSI {symbol} melewati target",
                (
                    f"RSI {symbol} saat ini "
                    f"{current_value:.2f}, "
                    f"di atas target "
                    f"{target:.2f}."
                ),
            )

        if alert.alert_type == "rsi_below":
            return (
                f"RSI {symbol} turun melewati target",
                (
                    f"RSI {symbol} saat ini "
                    f"{current_value:.2f}, "
                    f"di bawah target "
                    f"{target:.2f}."
                ),
            )

        return (
            f"Alert {symbol}",
            f"Kondisi alert {symbol} terpenuhi.",
        )

    def run(
        self,
        db: Session,
    ) -> dict:
        alerts = db.scalars(
            select(Alert).where(
                Alert.is_active.is_(True)
            )
        ).all()

        if not alerts:
            return {
                "alerts": 0,
                "symbols": 0,
                "triggered": 0,
                "baseline": 0,
                "rearmed": 0,
                "skipped": 0,
                "market_status": None,
            }

        alerts_by_symbol = defaultdict(list)

        for alert in alerts:
            alerts_by_symbol[
                alert.symbol
            ].append(alert)

        symbols = sorted(
            alerts_by_symbol.keys()
        )

        quotes, market = (
            self._load_quotes(symbols)
        )

        market_status = str(
            market.get("status") or ""
        ).lower()

        can_trigger = (
            market_status
            and market_status
            not in CLOSED_MARKET_STATES
        )

        technical_symbols = {
            alert.symbol
            for alert in alerts
            if alert.alert_type
            in TECHNICAL_TYPES
        }

        technical_data = (
            self._load_technical(
                technical_symbols
            )
            if technical_symbols
            else {}
        )

        triggered = 0
        baseline = 0
        rearmed = 0
        skipped = 0

        for alert in alerts:
            quote = quotes.get(
                alert.symbol
            )

            technical = technical_data.get(
                alert.symbol
            )

            condition, current_value = (
                self._evaluate(
                    alert,
                    quote,
                    technical,
                )
            )

            if condition is None:
                skipped += 1
                continue

            # ---------------------------------
            # BASELINE
            # ---------------------------------

            if alert.last_condition is None:
                alert.last_condition = (
                    condition
                )

                baseline += 1
                continue

            previous = bool(
                alert.last_condition
            )

            # ---------------------------------
            # FALSE -> TRUE
            # ---------------------------------

            if (
                previous is False
                and condition is True
            ):
                # Kondisi memang crossing,
                # tetapi notification hanya
                # dibuat saat market aktif.
                if can_trigger:
                    title, message = (
                        self._notification_content(
                            alert,
                            current_value,
                        )
                    )

                    notification = Notification(
                        user_id=alert.user_id,
                        alert_id=alert.id,
                        symbol=alert.symbol,
                        title=title,
                        message=message,
                        is_read=False,
                    )

                    db.add(notification)

                    alert.last_triggered_at = (
                        datetime.now(
                            timezone.utc
                        )
                    )

                    triggered += 1

                alert.last_condition = True

                continue

            # ---------------------------------
            # TRUE -> FALSE = RE-ARM
            # ---------------------------------

            if (
                previous is True
                and condition is False
            ):
                alert.last_condition = False
                rearmed += 1
                continue

            # ---------------------------------
            # Tidak berubah
            # ---------------------------------

            alert.last_condition = condition

        db.commit()

        return {
            "alerts": len(alerts),
            "symbols": len(symbols),
            "triggered": triggered,
            "baseline": baseline,
            "rearmed": rearmed,
            "skipped": skipped,
            "market_status": (
                market_status or None
            ),
            "market_label": market.get(
                "label"
            ),
            "can_trigger": bool(
                can_trigger
            ),
        }
