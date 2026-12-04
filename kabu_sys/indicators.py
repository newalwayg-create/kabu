"""テクニカル・資金フロー指標（すべて当日終値までの情報だけで計算）."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100.0).where(up.notna())


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, min_periods=n, adjust=False).mean()


def obv(df: pd.DataFrame) -> pd.Series:
    return (np.sign(df["Close"].diff()).fillna(0) * df["Volume"]).cumsum()


def cmf(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """チャイキン・マネーフロー: +なら引けにかけて買われている（資金流入）."""
    rng = (df["High"] - df["Low"]).replace(0, np.nan)
    mfm = ((df["Close"] - df["Low"]) - (df["High"] - df["Close"])) / rng
    mfv = mfm.fillna(0) * df["Volume"]
    return mfv.rolling(n).sum() / df["Volume"].rolling(n).sum().replace(0, np.nan)


def mfi(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    mf = tp * df["Volume"]
    pos = mf.where(tp > tp.shift(), 0.0).rolling(n).sum()
    neg = mf.where(tp < tp.shift(), 0.0).rolling(n).sum()
    return 100 - 100 / (1 + pos / neg.replace(0, np.nan))


def slope(s: pd.Series, n: int) -> pd.Series:
    """n日線形回帰の傾き（符号を見る用）."""
    x = np.arange(n) - (n - 1) / 2
    return s.rolling(n).apply(lambda y: float(np.dot(x, y)), raw=True)


def regular_dividends(dv: pd.Series, cap: float = 1.5) -> pd.Series:
    """特別配当・記念配当を除いた「普通配当」. 直前4回の最大値×1.5を超える分は一時的とみなして削る."""
    ev = dv[dv > 0].astype(float).copy()
    vals = ev.to_numpy(copy=True)
    for j in range(len(vals)):
        prev = vals[max(0, j - 4):j]
        if len(prev) >= 2 and vals[j] > cap * prev.max():
            vals[j] = cap * prev.max()
    ev[:] = vals
    out = dv.astype(float).copy() * 0.0
    out.loc[ev.index] = ev
    return out


def ttm_dividend(df: pd.DataFrame) -> pd.Series:
    """各日時点の直近12か月の普通配当（権利落ち日ベース、特別配当は除く）."""
    dv = regular_dividends(df["Dividends"].fillna(0.0))
    return dv.rolling("365D").sum()


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    c = d["Close"]
    d["sma25"], d["sma75"], d["sma200"] = sma(c, 25), sma(c, 75), sma(c, 200)
    d["rsi"] = rsi(c)
    d["atr"] = atr(d)
    d["obv"] = obv(d)
    d["obv_slope"] = slope(d["obv"], 20)
    d["cmf"] = cmf(d)
    d["mfi"] = mfi(d)
    d["ret63"] = c / c.shift(63) - 1
    d["ttm_div"] = ttm_dividend(d)
    d["yield"] = d["ttm_div"] / c * 100
    # その銘柄の過去5年平均利回り（配当のない期間は除く）
    y = d["yield"].where(d["ttm_div"] > 0)
    d["yield_avg5"] = y.rolling(250 * 5, min_periods=250 * 2).mean()
    d["turnover"] = (c * d["Volume"]).rolling(20).mean()
    d["turn_ratio"] = d["turnover"] / (c * d["Volume"]).rolling(120).mean()
    return d
