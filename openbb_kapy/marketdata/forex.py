"""Forex snapshot fetcher (provider-style helper).

Provides:
- DXY index (the close field of the latest DX-Y.NYB daily bar)
- EUR/USD spot proxy (from EURUSD=X latest close)
- USD/JPY spot proxy (from USDJPY=X latest close)
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import yfinance as yf

_NEW_YORK = ZoneInfo("America/New_York")
_DXY_RULES_START = date(2021, 4, 2)


def _dxy_close_ready(source_day: date, capture_started_at: datetime) -> bool:
    # ICE FX Indexes Methodology §4.1 and March 2021 update for the cash index.
    weekday = source_day.weekday()
    if weekday >= 5:
        return False
    updated_rules = source_day >= _DXY_RULES_START
    month_day = (source_day.month, source_day.day)
    # A Saturday New Year does not move to the preceding year on the Yahoo
    # series. For example, DX-Y.NYB has a separate December 31, 2021 bar.
    if updated_rules and (month_day in {(1, 1), (12, 25)}
                          or (weekday == 0 and month_day in {(1, 2), (12, 26)})
                          or (weekday == 4 and month_day == (12, 24))):
        return False
    close = datetime.combine(source_day, time(17) if updated_rules and weekday == 4 else time(19, 15), _NEW_YORK)
    return capture_started_at >= close + timedelta(minutes=5)


class ForexFetchError(RuntimeError):
    """Raised when forex snapshot fetch fails."""


def _yfinance_last_close(ticker: str, *, capture_started_at: datetime | None = None) -> tuple[float | None, date | None]:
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
    if capture_started_at is not None:
        close = close.loc[[hasattr(index, "date") and _dxy_close_ready(index.date(), capture_started_at)
                           for index in close.index]]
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
    dxy_capture_started_at = datetime.now(timezone.utc)
    dxy, dxy_date = _yfinance_last_close("DX-Y.NYB", capture_started_at=dxy_capture_started_at)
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
    if dxy_date is not None:
        observations["dxy_estimate"]["capture_started_at"] = dxy_capture_started_at.isoformat()

    return {
        "timestamp": latest_date.isoformat(),
        "dxy_estimate": dxy,
        "eur_usd": eurusd,
        "usd_jpy": usdjpy,
        "observations": observations,
        "_source": "kapy-provider:yfinance",
    }
