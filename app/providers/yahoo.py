import time

import yfinance as yf

from yfinance.exceptions import YFRateLimitError

from .base import MarketDataProvider


class YahooFinanceProvider(MarketDataProvider):

    @staticmethod
    def normalize_symbol(symbol: str) -> str:
        symbol = symbol.upper().strip()

        if not symbol.endswith(".JK"):
            symbol = f"{symbol}.JK"

        return symbol

    def get_stock(self, symbol: str):
        yahoo_symbol = self.normalize_symbol(symbol)

        try:
            data = yf.download(
                yahoo_symbol,
                period="5d",
                interval="1d",
                auto_adjust=False,
                progress=False,
                threads=False,
            )

        except YFRateLimitError:
            raise RuntimeError(
                "Yahoo Finance sedang membatasi request."
            )

        if data is None or data.empty:
            return None

        # yfinance kadang menghasilkan MultiIndex
        if getattr(data.columns, "nlevels", 1) > 1:
            data.columns = data.columns.get_level_values(0)

        latest = data.iloc[-1]

        previous = (
            data.iloc[-2]
            if len(data) >= 2
            else latest
        )

        close = float(latest["Close"])
        previous_close = float(previous["Close"])

        change = close - previous_close

        change_percent = (
            change / previous_close * 100
            if previous_close
            else 0
        )

        return {
            "symbol": symbol.upper(),
            "yahoo_symbol": yahoo_symbol,
            "name": symbol.upper(),
            "market": "IDX",
            "currency": "IDR",

            "price": round(close, 2),
            "previous_close": round(previous_close, 2),

            "change": round(change, 2),
            "change_percent": round(change_percent, 2),

            "open": round(float(latest["Open"]), 2),
            "high": round(float(latest["High"]), 2),
            "low": round(float(latest["Low"]), 2),

            "volume": int(latest["Volume"]),
        }

    def get_history(
        self,
        symbol: str,
        period: str = "6mo",
        interval: str = "1d",
    ):
        yahoo_symbol = self.normalize_symbol(symbol)

        try:
            data = yf.download(
                yahoo_symbol,
                period=period,
                interval=interval,
                auto_adjust=False,
                progress=False,
                threads=False,
            )

        except YFRateLimitError:
            raise RuntimeError(
                "Yahoo Finance sedang membatasi request."
            )

        if data is None or data.empty:
            return None

        if getattr(data.columns, "nlevels", 1) > 1:
            data.columns = data.columns.get_level_values(0)

        return data
