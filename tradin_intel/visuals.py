from __future__ import annotations

import math
from typing import Iterable

import pandas as pd


def build_3d_market_frame(
    ticks: Iterable[dict],
    symbol: str,
    limit: int = 180,
) -> pd.DataFrame:
    """Prepare honest, derived 3D price/momentum/volatility coordinates.

    The input contains received market ticks only. No missing prices or future
    samples are synthesized. Volatility is a rolling standard deviation of
    observed log returns, not a forecast or an annualized measure.
    """
    rows = []
    for tick in ticks:
        if str(tick.get("symbol", "")).upper() != str(symbol).upper():
            continue
        try:
            received_ts = float(tick.get("received_ts"))
            price = float(tick.get("price"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(received_ts) or not math.isfinite(price) or price <= 0:
            continue
        rows.append({"received_ts": received_ts, "price": price, "source": tick.get("source", "—")})

    if len(rows) < 3:
        return pd.DataFrame()

    frame = pd.DataFrame(rows).sort_values("received_ts").drop_duplicates(
        subset=["received_ts"], keep="last"
    ).tail(max(3, int(limit))).reset_index(drop=True)
    if len(frame) < 3:
        return pd.DataFrame()

    first_price = float(frame["price"].iloc[0])
    frame["elapsed_seconds"] = frame["received_ts"] - float(frame["received_ts"].iloc[0])
    frame["relative_price_bps"] = (frame["price"] / first_price - 1.0) * 10_000.0
    frame["momentum_bps"] = (
        (frame["price"] / frame["price"].shift(1)).apply(
            lambda ratio: math.log(ratio) * 10_000.0
            if pd.notna(ratio) and ratio > 0 else 0.0
        )
    )
    frame["rolling_volatility_bps"] = frame["momentum_bps"].rolling(
        window=8, min_periods=3
    ).std(ddof=0)
    frame["rolling_volatility_bps"] = frame["rolling_volatility_bps"].fillna(0.0)
    frame["time_utc"] = pd.to_datetime(frame["received_ts"], unit="s", utc=True)
    return frame
