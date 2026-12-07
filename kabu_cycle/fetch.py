"""Yahoo Finance から日足（4年）と今日の5分足を取る。終値と出来高。"""
from __future__ import annotations

import pandas as pd
import yfinance as yf

from .phases import ETFS, tickers


def all_tickers() -> list[str]:
    return sorted({t for ts in tickers().values() for t in ts} | set(ETFS))


def _split(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return raw["Close"].dropna(how="all"), raw["Volume"].reindex(raw["Close"].dropna(how="all").index)


def daily(period: str = "4y") -> tuple[pd.DataFrame, pd.DataFrame]:
    c, v = _split(yf.download(all_tickers(), period=period, interval="1d", auto_adjust=True, progress=False, threads=True))
    c.index = v.index = pd.to_datetime(c.index).tz_localize(None)
    return c, v


def intraday() -> tuple[pd.DataFrame, pd.DataFrame]:
    """直近の取引日の5分足（場が開いていなければ最後の取引日）。"""
    c, v = _split(yf.download(all_tickers(), period="1d", interval="5m", auto_adjust=True, progress=False, threads=True))
    if c.empty:
        return c, v
    idx = pd.to_datetime(c.index)
    idx = (idx.tz_localize("UTC") if idx.tz is None else idx).tz_convert("Asia/Tokyo").tz_localize(None)
    c.index = v.index = idx
    m = idx.date == idx[-1].date()
    return c[m], v[m]
