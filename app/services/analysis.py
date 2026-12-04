import numpy as np
import pandas as pd


def calculate_rsi(series: pd.Series, period: int = 14):
    delta = series.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1 / period,
        adjust=False,
        min_periods=period,
    ).mean()

    avg_loss = loss.ewm(
        alpha=1 / period,
        adjust=False,
        min_periods=period,
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    rsi = 100 - (100 / (1 + rs))

    return rsi


def analyze_stock(df: pd.DataFrame):

    if df is None or len(df) < 50:
        return None

    data = df.copy()

    data["EMA20"] = data["Close"].ewm(
        span=20,
        adjust=False,
    ).mean()

    data["EMA50"] = data["Close"].ewm(
        span=50,
        adjust=False,
    ).mean()

    data["RSI14"] = calculate_rsi(
        data["Close"],
        14,
    )

    data["VolumeAvg20"] = (
        data["Volume"]
        .rolling(20)
        .mean()
    )

    latest = data.iloc[-1]

    price = float(latest["Close"])
    ema20 = float(latest["EMA20"])
    ema50 = float(latest["EMA50"])

    rsi = float(latest["RSI14"])

    volume_avg = float(latest["VolumeAvg20"])
    volume = float(latest["Volume"])

    volume_ratio = (
        volume / volume_avg
        if volume_avg > 0
        else 0
    )

    # simple structural support / resistance
    recent = data.tail(20)

    support = float(
        recent["Low"].min()
    )

    resistance = float(
        recent["High"].max()
    )

    if price > ema20 > ema50:
        trend = "bullish"

    elif price < ema20 < ema50:
        trend = "bearish"

    else:
        trend = "neutral"

    if rsi >= 70:
        momentum = "overbought"

    elif rsi >= 55:
        momentum = "positive"

    elif rsi <= 30:
        momentum = "oversold"

    elif rsi <= 45:
        momentum = "negative"

    else:
        momentum = "neutral"

    support_distance = (
        ((price - support) / price) * 100
        if price
        else 0
    )

    resistance_distance = (
        ((resistance - price) / price) * 100
        if price
        else 0
    )

    return {
        "price": round(price, 2),

        "trend": trend,
        "momentum": momentum,

        "rsi_14": round(rsi, 2),

        "ema_20": round(ema20, 2),
        "ema_50": round(ema50, 2),

        "volume_ratio": round(
            volume_ratio,
            2,
        ),

        "support": round(
            support,
            2,
        ),

        "resistance": round(
            resistance,
            2,
        ),

        "support_distance_percent": round(
            support_distance,
            2,
        ),

        "resistance_distance_percent": round(
            resistance_distance,
            2,
        ),
    }
