import os

import httpx
import pandas as pd

from .base import MarketDataProvider


class IDXEdgeProvider(MarketDataProvider):
    BASE_URL = "https://stock.arjum.com/api"

    def __init__(self):
        self.api_key = os.getenv("IDX_EDGE_API_KEY")

        if not self.api_key:
            raise RuntimeError("IDX_EDGE_API_KEY belum dikonfigurasi.")

        self.headers = {
            "X-API-Key": self.api_key,
            "Accept": "application/json",
            "User-Agent": "Raytech-Signal/0.1",
        }

    @staticmethod
    def normalize_symbol(symbol: str) -> str:
        return symbol.upper().strip().replace(".JK", "")

    def _get(self, path: str, params: dict | None = None):
        url = f"{self.BASE_URL}{path}"

        try:
            response = httpx.get(
                url,
                headers=self.headers,
                params=params,
                timeout=15.0,
            )
        except httpx.RequestError as exc:
            raise RuntimeError(
                f"Gagal terhubung ke market data provider: {exc}"
            )

        if response.status_code == 401:
            raise RuntimeError("API key IDX Edge tidak valid.")

        if response.status_code == 403:
            raise RuntimeError("Akses ke endpoint IDX Edge tidak diizinkan.")

        if response.status_code == 429:
            raise RuntimeError("Kuota request IDX Edge sudah tercapai.")

        if response.status_code != 200:
            raise RuntimeError(
                f"IDX Edge mengembalikan HTTP {response.status_code}."
            )

        return response.json()

    def get_stock(self, symbol: str):
        code = self.normalize_symbol(symbol)

        price = self._get(f"/price/{code}")

        search_results = self._get(
            "/search",
            params={"q": code},
        )

        name = code

        for item in search_results:
            if item.get("stock_code") == code:
                name = item.get("stock_name") or code
                break

        history_payload = self._get(f"/history/{code}")
        rows = history_payload.get("rows", [])

        if not rows:
            return None

        latest = rows[0]

        close = float(
            price.get("last_price")
            or latest.get("close")
            or 0
        )

        # Previous close dihitung dari quote live:
        # current price - change hari ini
        if (
            price.get("last_price") is not None
            and price.get("change") is not None
        ):
            previous_close = (
                float(price["last_price"])
                - float(price["change"])
            )

        elif len(rows) >= 2:
            previous_close = rows[1].get("close")

        else:
            previous_close = latest.get("close")

        previous_close = float(
            previous_close or close
        )

        change = float(
            price.get("change")
            if price.get("change") is not None
            else (close - previous_close)
        )

        change_percent = float(
            price.get("change_pct")
            if price.get("change_pct") is not None
            else (
                ((close - previous_close) / previous_close * 100)
                if previous_close
                else 0
            )
        )
  

        return {
            "symbol": code,
            "name": name,
            "market": "IDX",
            "currency": "IDR",

            "price": close,
            "previous_close": previous_close,

            "change": change,
            "change_percent": change_percent,

            "open": float(latest.get("open") or close),
            "high": float(latest.get("high") or close),
            "low": float(latest.get("low") or close),

            "volume": int(latest.get("volume") or 0),

            "frequency": int(price.get("freq") or latest.get("freq") or 0),
            "value": float(price.get("value") or latest.get("value") or 0),
            "lot": float(price.get("lot") or 0),

            "foreign_buy": float(latest.get("f_buy") or 0),
            "foreign_sell": float(latest.get("f_sell") or 0),
            "net_foreign": float(latest.get("n_foreign") or 0),

            "average_price": float(latest.get("avg") or close),

            "market_state": price.get("market_state"),
            "market_label": price.get("market_label"),
            "source_date": price.get("source_date"),
            "served_ts": price.get("served_ts"),
            "no_trade_today": price.get("no_trade_today", False),
        }

    def get_history(
        self,
        symbol: str,
        period: str = "6mo",
        interval: str = "1d",
    ):
        code = self.normalize_symbol(symbol)

        payload = self._get(f"/history/{code}")

        rows = payload.get("rows", [])

        if not rows:
            return None

        df = pd.DataFrame(rows)

        df["Date"] = pd.to_datetime(df["date"])

        df = df.rename(
            columns={
                "open": "Open",
                "high": "High",
                "low": "Low",
                "close": "Close",
                "volume": "Volume",
            }
        )

        df = df.sort_values("Date")
        df = df.set_index("Date")

        # Period filtering untuk kompatibilitas dengan API Raytech
        period_days = {
            "1mo": 31,
            "3mo": 93,
            "6mo": 186,
            "1y": 366,
            "2y": 732,
        }

        if period in period_days:
            cutoff = df.index.max() - pd.Timedelta(
                days=period_days[period]
            )

            df = df[df.index >= cutoff]

        return df

    def search(self, query: str):
        query = query.strip()

        if not query:
            return []

        results = self._get(
            "/search",
            params={"q": query},
        )

        return [
            {
                "symbol": item.get("stock_code"),
                "name": item.get("stock_name"),
                "market": "IDX",
                "last_date": item.get("last_date"),
            }
            for item in results
        ]

    def get_movers(self):
        payload = self._get("/movers")

        return {
            "by": payload.get("by"),
            "gainers": payload.get("gainers", []),
            "losers": payload.get("losers", []),
        }

    def get_price_list(self, codes: list[str]):
        cleaned = []

        for code in codes:
            symbol = self.normalize_symbol(code)

            if symbol and symbol not in cleaned:
                cleaned.append(symbol)

        if not cleaned:
            return []

        # batasi agar frontend tidak menghabiskan kuota
        if len(cleaned) > 20:
            cleaned = cleaned[:20]

        payload = self._get(
            "/price/list",
            params={
                "codes": ",".join(cleaned),
            },
        )

        return payload

    def get_screener(self):
        payload = self._get("/screener/latest")

        rows = payload.get("rows", [])

        signals = []

        for item in rows:
            signals.append({
                "symbol": item.get("stock_code"),
                "name": item.get("stock_name"),
                "category": item.get("bucket"),
                "wr_event": item.get("wr_event"),
                "potential": item.get("potential"),
                "drawdown": item.get("drawdown"),
                "note": item.get("note"),
            })

        return {
            "date": payload.get("date"),
            "source": payload.get("source"),
            "signals": signals,
            "cached_for_seconds": payload.get("cached_for_seconds"),
        }

    def get_broker_accumulation(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        top: int = 5,
        brokers: str | None = None,
    ):
        code = self.normalize_symbol(symbol)

        top = max(1, min(int(top), 5))

        params = {
            "top": top,
        }

        if start_date:
            params["start_date"] = start_date

        if end_date:
            params["end_date"] = end_date

        if brokers:
            params["brokers"] = brokers

        payload = self._get(
            f"/broker-accumulation/{code}",
            params=params,
        )

        series = []

        for broker in payload.get("series", []):
            points = []

            for point in broker.get("points", []):
                points.append({
                    "date": point.get("date"),
                    "net_value": float(
                        point.get("nval") or 0
                    ),
                    "net_volume": float(
                        point.get("nvol") or 0
                    ),
                    "cumulative_net_value": float(
                        point.get("cum_nval") or 0
                    ),
                    "buy_average": (
                        float(point["bavg"])
                        if point.get("bavg") is not None
                        else None
                    ),
                    "sell_average": (
                        float(point["savg"])
                        if point.get("savg") is not None
                        else None
                    ),
                })

            points.sort(
                key=lambda item: item["date"] or ""
            )

            latest = (
                points[-1]
                if points
                else None
            )

            series.append({
                "broker_code":
                    broker.get("broker_code"),

                "broker_name":
                    broker.get("broker_name"),

                "points":
                    points,

                "cumulative_net_value": (
                    latest["cumulative_net_value"]
                    if latest
                    else 0
                ),

                "latest_net_value": (
                    latest["net_value"]
                    if latest
                    else 0
                ),

                "latest_net_volume": (
                    latest["net_volume"]
                    if latest
                    else 0
                ),
            })

        return {
            "symbol": code,
            "start_date": payload.get("start_date"),
            "end_date": payload.get("end_date"),
            "series": series,
        }

    def get_broker_summary(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ):
        code = self.normalize_symbol(symbol)

        params = {}

        if start_date:
            params["start_date"] = start_date

        if end_date:
            params["end_date"] = end_date

        payload = self._get(
            f"/broker-summary/{code}",
            params=params,
        )

        brokers = []

        for item in payload.get("brokers", []):
            bval = float(item.get("bval") or 0)
            bvol = float(item.get("bvol") or 0)

            sval = float(item.get("sval") or 0)
            svol = float(item.get("svol") or 0)

            nval = float(item.get("nval") or 0)
            nvol = float(item.get("nvol") or 0)

            brokers.append({
                "broker_code": item.get("broker_code"),
                "broker_name": item.get("broker_name"),

                "buy_value": bval,
                "buy_volume": bvol,
                "buy_frequency": int(
                    item.get("bfrq") or 0
                ),

                "sell_value": sval,
                "sell_volume": svol,
                "sell_frequency": int(
                    item.get("sfrq") or 0
                ),

                "net_value": nval,
                "net_volume": nvol,

                "buy_average": (
                    bval / bvol
                    if bvol > 0
                    else None
                ),

                "sell_average": (
                    sval / svol
                    if svol > 0
                    else None
                ),
            })

        top_accumulation = sorted(
            [
                item
                for item in brokers
                if item["net_value"] > 0
            ],
            key=lambda item: item["net_value"],
            reverse=True,
        )[:5]

        top_distribution = sorted(
            [
                item
                for item in brokers
                if item["net_value"] < 0
            ],
            key=lambda item: item["net_value"],
        )[:5]

        return {
            "symbol": code,
            "start_date": start_date,
            "end_date": end_date,
            "brokers": brokers,
            "top_accumulation": top_accumulation,
            "top_distribution": top_distribution,
        }
