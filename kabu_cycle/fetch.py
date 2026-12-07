"""Yahoo Finance から日足（1年強）と今日の5分足を取る。"""
from __future__ import annotations

import pandas as pd
import yfinance as yf

from .phases import BENCH, tickers


def _close(raw: pd.DataFrame) -> pd.DataFrame:
    c = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]]
    return c.dropna(how="all")


def all_tickers() -> list[str]:
    return sorted({t for ts in tickers().values() for t in ts} | {BENCH})


def daily(period: str = "15mo") -> pd.DataFrame:
    c = _close(yf.download(all_tickers(), period=period, interval="1d", auto_adjust=True, progress=False, threads=True))
    c.index = pd.to_datetime(c.index).tz_localize(None)
    return c


def intraday() -> pd.DataFrame:
    """直近の取引日の5分足（場が開いていなければ最後の取引日）。"""
    c = _close(yf.download(all_tickers(), period="1d", interval="5m", auto_adjust=True, progress=False, threads=True))
    if c.empty:
        return c
    c.index = pd.to_datetime(c.index)
    if c.index.tz is None:
        c.index = c.index.tz_localize("UTC")
    c.index = c.index.tz_convert("Asia/Tokyo").tz_localize(None)
    last = c.index[-1].date()
    return c[c.index.date == last]
