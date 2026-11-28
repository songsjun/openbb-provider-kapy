"""Forex snapshot fetcher (provider-style helper).

Provides:
- DXY index (the close field of the latest DX-Y.NYB daily bar)
- EUR/USD spot proxy (from EURUSD=X latest close)
- USD/JPY spot proxy (from USDJPY=X latest close)
"""

from __future__ import annotations

from datetime import date
from typing import Any

import yfinance as yf


class ForexFetchError(RuntimeError):
    """Raised when forex snapshot fetch fails."""


def _yfinance_last_close(ticker: str) -> tuple[float | None, date | None]:
    try:
        df = yf.download(
            ticker,
            period="5d",
            interval="1d",
            progress=False,
            auto_adjust=False,
            threads=False,
        )
    except Exception:
        return None, None
    if df.empty or "Close" not in df:
        return None, None

    close = df["Close"]
    if hasattr(close, "columns"):
        if ticker not in close.columns:
            return None, None
        close = close[ticker]
    close = close.dropna()
    if close.empty:
        return None, None

    last_index = close.index[-1]
    if not hasattr(last_index, "date"):
        return None, None
    obs_date = last_index.date()

    try:
        return float(close.iloc[-1]), obs_date
    except Exception:
        return None, None


def fetch_forex_snapshot() -> dict[str, Any]:
    dxy, dxy_date = _yfinance_last_close("DX-Y.NYB")
    eurusd, eurusd_date = _yfinance_last_close("EURUSD=X")
    usdjpy, usdjpy_date = _yfinance_last_close("USDJPY=X")
    if dxy is None and eurusd is None and usdjpy is None:
        raise ForexFetchError("DXY, EURUSD and USDJPY all unavailable")

    latest_date = max(d for d in (dxy_date, eurusd_date, usdjpy_date) if d is not None)
    observations = {
        field: {"source_day": source_day.isoformat(), "ticker": ticker, "kind": "yahoo_daily_bar_close"}
        for field, ticker, source_day in (
            ("dxy_estimate", "DX-Y.NYB", dxy_date),
            ("eur_usd", "EURUSD=X", eurusd_date),
            ("usd_jpy", "USDJPY=X", usdjpy_date),
        )
        if source_day is not None
    }

    return {
        "timestamp": latest_date.isoformat(),
        "dxy_estimate": dxy,
        "eur_usd": eurusd,
        "usd_jpy": usdjpy,
        "observations": observations,
        "_source": "kapy-provider:yfinance",
    }
