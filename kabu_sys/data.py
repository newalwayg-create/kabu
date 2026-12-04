"""株価・配当・決算日の取得（data/ にキャッシュ）."""
from __future__ import annotations

import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from .config import BENCHMARKS, DATA, EXTRA_UNIVERSE

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def universe() -> dict[str, str]:
    from dividend_screen import UNIVERSE  # noqa: E402
    u = dict(UNIVERSE)
    u.update(EXTRA_UNIVERSE)
    return u


def _cache(name: str):
    return DATA / f"kabu_sys_{name}.pkl"


def load_cached(name: str):
    p = _cache(name)
    return pickle.loads(p.read_bytes()) if p.exists() else None


def save_cached(name: str, obj) -> None:
    DATA.mkdir(exist_ok=True)
    _cache(name).write_bytes(pickle.dumps(obj))


def download_prices(codes: list[str], start: str = "2010-01-01") -> dict[str, pd.DataFrame]:
    """OHLCV（分割調整済み・配当未調整）+ Dividends。銘柄コード → DataFrame."""
    import yfinance as yf

    tickers = [f"{c}.T" for c in codes] + list(BENCHMARKS)
    raw = yf.download(tickers, start=start, auto_adjust=False, actions=True,
                      group_by="ticker", progress=False, threads=True)
    out = {}
    for tk in tickers:
        if tk not in raw.columns.get_level_values(0):
            continue
        d = raw[tk].dropna(subset=["Close"]).copy()
        if len(d) < 300:
            continue
        d.index = pd.to_datetime(d.index).tz_localize(None)
        key = tk if tk in BENCHMARKS else tk[:-2]
        out[key] = d[["Open", "High", "Low", "Close", "Volume", "Dividends"]].astype(float)
    return out


def download_earnings_dates(codes: list[str]) -> dict[str, list[pd.Timestamp]]:
    import yfinance as yf

    def one(c):
        for _ in range(3):
            try:
                ed = yf.Ticker(f"{c}.T").get_earnings_dates(limit=60)
                if ed is None or ed.empty:
                    return c, []
                # 米国時間表示なので日本時間に直して日付だけ使う
                idx = ed.index.tz_convert("Asia/Tokyo").tz_localize(None).normalize()
                return c, sorted(set(idx))
            except Exception:
                time.sleep(2)
        return c, []

    with ThreadPoolExecutor(4) as ex:
        return dict(ex.map(one, codes))


def clean(d: pd.DataFrame) -> pd.DataFrame:
    """Yahoo のデータ誤りを補正する.

    - 1日だけ桁がずれて数日で元に戻る値 → 欠損扱い（例: 1306 2026-03-30, 1489 2024-01-17）
    - 戻らない大きな段差（分割未調整・再上場）→ 段差より前の履歴を捨てる（例: 7564 2018-10, 9201 2012-09）
    """
    d = d.copy()
    px = ["Open", "High", "Low", "Close"]
    c = d["Close"]
    for _ in range(5):
        r = c / c.shift() - 1
        hits = r[(r > 0.6) | (r < -0.45)]
        if hits.empty:
            break
        dt = hits.index[0]
        i = d.index.get_loc(dt)
        prev = c.iloc[i - 1]
        back = [j for j in range(i + 1, min(i + 6, len(c))) if abs(c.iloc[j] / prev - 1) < 0.2]
        if back:
            d.loc[d.index[i:back[0]], px] = float("nan")
        else:
            d = d.iloc[i:]
        d = d.dropna(subset=["Close"])
        c = d["Close"]
    return d


def get_all(refresh: bool = False):
    u = universe()
    prices = None if refresh else load_cached("prices")
    if prices is None:
        prices = download_prices(list(u))
        save_cached("prices", prices)
    ed = None if refresh else load_cached("earnings")
    if ed is None:
        ed = download_earnings_dates([c for c in u if c in prices])
        save_cached("earnings", ed)
    prices = {k: clean(v) for k, v in prices.items()}
    return u, prices, ed
