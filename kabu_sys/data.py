"""株価・配当・決算日の取得（data/ にキャッシュ）."""
from __future__ import annotations

import pickle
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from .config import BENCHMARKS, DATA


MIN_MCAP_OKU = 50  # 時価総額50億円以上（東洋シヤッター・TYK のような小型の高配当株も含む。S株なら少額で買える）
MARKETS = ("東証PRM", "東証STD", "東証GRT")  # 2026-12-21 グロースも対象に追加（本人の判断）


def universe() -> dict[str, str]:
    """東証プライム・スタンダード・グロースの時価総額 MIN_MCAP_OKU 億円以上（33業種つき一覧から）."""
    from .listing import fetch_listing
    li = fetch_listing()
    li = li[li["市場"].isin(MARKETS) & (li["時価総額億"] >= MIN_MCAP_OKU) & li["コード"].str.match(r"^\d{3}[0-9A-Z]$")]  # 642A のような英字入りの新コードも含める
    return dict(zip(li["コード"], li["銘柄"]))


def sectors33() -> dict[str, str]:
    from .listing import fetch_listing
    li = fetch_listing()
    return dict(zip(li["コード"], li["業種33"]))


def _cache(name: str):
    return DATA / f"kabu_sys_{name}.pkl"


def load_cached(name: str):
    p = _cache(name)
    return pickle.loads(p.read_bytes()) if p.exists() else None


def save_cached(name: str, obj) -> None:
    DATA.mkdir(exist_ok=True)
    _cache(name).write_bytes(pickle.dumps(obj))


def download_prices(codes: list[str], start: str = "2013-01-01") -> dict[str, pd.DataFrame]:
    """OHLCV（分割調整済み・配当未調整）+ Dividends。銘柄コード → DataFrame."""
    import yfinance as yf

    tickers = [f"{c}.T" for c in codes] + list(BENCHMARKS)
    parts = []
    for k in range(0, len(tickers), 100):
        chunk = tickers[k:k + 100]
        for _ in range(3):
            try:
                parts.append(yf.download(chunk, start=start, auto_adjust=False, actions=True,
                                         group_by="ticker", progress=False, threads=True))
                break
            except Exception:
                time.sleep(10)
        time.sleep(2)
    raw = pd.concat(parts, axis=1)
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


def get_all(refresh: bool = False, earnings_for: list | None = None):
    u = universe()
    prices = None if refresh else load_cached("prices_v2")
    if prices is None:
        prices = download_prices(list(u))
        save_cached("prices_v2", prices)
    else:
        miss = [c for c in u if c not in prices and c not in prices.get("_none", set())]
        if miss:  # 対象を広げた時は足りない銘柄だけ取りに行く
            new = download_prices(miss)
            prices.update(new)
            prices["_none"] = set(prices.get("_none", set())) | {c for c in miss if c not in new}
            save_cached("prices_v2", prices)
    prices = {k: v for k, v in prices.items() if k != "_none"}
    ed = load_cached("earnings") or {}
    if earnings_for:
        miss = [c for c in earnings_for if c not in ed and c in prices]
        if miss:  # 決算日はファンダ合格銘柄だけ取りに行く（リクエスト数を抑える）
            ed.update(download_earnings_dates(miss))
            save_cached("earnings", ed)
    prices = {k: clean(v) for k, v in prices.items()}
    return u, prices, ed


def update_recent(period: str = "1mo") -> str:
    """毎日の自動実行用: 全銘柄の直近1か月分を取り直し、キャッシュの株価に上書きで足す（全期間は取り直さない）."""
    import yfinance as yf

    prices = load_cached("prices_v2")
    if prices is None:  # 初回は全期間
        get_all()
        return "全期間を取得"
    codes = [k for k in prices if k != "_none"]
    tickers = [k if k in BENCHMARKS else f"{k}.T" for k in codes]
    n = 0
    for k in range(0, len(tickers), 100):
        chunk = tickers[k:k + 100]
        raw = None
        for _ in range(3):
            try:
                raw = yf.download(chunk, period=period, auto_adjust=False, actions=True, group_by="ticker",
                                  progress=False, threads=True)
                break
            except Exception:
                time.sleep(10)
        if raw is None or raw.empty:
            continue
        for tk in chunk:
            if tk not in raw.columns.get_level_values(0):
                continue
            d = raw[tk].dropna(subset=["Close"])
            if d.empty:
                continue
            d.index = pd.to_datetime(d.index).tz_localize(None)
            key = tk if tk in BENCHMARKS else tk[:-2]
            new = d[["Open", "High", "Low", "Close", "Volume", "Dividends"]].astype(float)
            old = prices[key]
            # 取り直した期間に株式分割があると、新しい値は分割後の基準・古い値は分割前の基準のままになり、
            # つなぎ目で株価が飛ぶ。重なる最初の日の比で古い値をそろえる（そろえた後は比が1なので二重にはならない）
            if "Stock Splits" in d and d["Stock Splits"].fillna(0).gt(0).any():
                d0 = new.index[0]
                if d0 in old.index and new.at[d0, "Close"] > 0:
                    r = old.at[d0, "Close"] / new.at[d0, "Close"]
                    if abs(r - 1) > 0.2:
                        old = old.copy()
                        old[["Open", "High", "Low", "Close", "Dividends"]] /= r
                        old["Volume"] *= r
            prices[key] = pd.concat([old[old.index < new.index[0]], new])
            n += 1
        time.sleep(2)
    save_cached("prices_v2", prices)
    last = max(v.index[-1] for k, v in prices.items() if k != "_none")
    return f"{n}銘柄を更新（最新 {last.date()}）"


def world_index(fee: float = 0.0006) -> pd.Series:
    """全世界株式（オルカン相当）の円建て指数: ACWI（配当込み）× ドル円 − 信託報酬."""
    import numpy as np
    import yfinance as yf

    cached = load_cached("world_index")
    if cached is not None:
        return cached
    d = yf.download(["ACWI", "JPY=X"], start="2013-01-01", auto_adjust=True, progress=False)["Close"]
    d.index = pd.to_datetime(d.index).tz_localize(None)
    d = d.ffill().dropna()
    idx = d["ACWI"] * d["JPY=X"]
    days = (idx.index - idx.index[0]).days.values
    idx = idx * np.exp(-fee * days / 365)
    save_cached("world_index", idx)
    return idx
