"""ファンダメンタルズ選別（Yahoo Finance の年次決算・現在値）.

全部通過しないと不可:
  ROE ≥ 8% / 営業利益が3年前以上 / 自己資本比率 ≥ 40% / 営業CFが全期プラス /
  配当性向 ≤ 60% / Piotroski Fスコア ≥ 6 / テーマ株でない
金融（銀行・保険・証券・リース）は自己資本比率・営業CF・Fスコアの代わりに ROE と増益で判定。
割安度（PER・PBR）は表示し、業種中央値との比較は live スクリーンで使う。
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .config import FINANCIAL_CODES, THEME_BLACKLIST, Rules
from .data import load_cached, save_cached


def _get(fn, tries=3):
    for _ in range(tries):
        try:
            df = fn()
            return df if df is not None and len(df) else None
        except Exception:
            time.sleep(2)
    return None


def _row(df, *names) -> pd.Series:
    if df is None:
        return pd.Series(dtype=float)
    for n in names:
        if n in df.index:
            return df.loc[n].dropna().sort_index().astype(float)
    return pd.Series(dtype=float)


def piotroski(inc, bs, cf) -> float:
    """年次2期で計算する Fスコア（0〜9）. データ不足は nan."""
    ni = _row(inc, "Net Income Common Stockholders", "Net Income")
    ta = _row(bs, "Total Assets")
    ocf = _row(cf, "Operating Cash Flow")
    ltd = _row(bs, "Long Term Debt")
    ca, cl = _row(bs, "Current Assets"), _row(bs, "Current Liabilities")
    sh = _row(bs, "Ordinary Shares Number", "Share Issued")
    gp, rev = _row(inc, "Gross Profit"), _row(inc, "Total Revenue")
    if len(ni) < 2 or len(ta) < 2 or len(ocf) < 1:
        return np.nan

    def last2(s):
        return (s.iloc[-1], s.iloc[-2]) if len(s) >= 2 else (np.nan, np.nan)

    (ni1, ni0), (ta1, ta0) = last2(ni), last2(ta)
    roa1, roa0 = ni1 / ta1, ni0 / ta0
    score = 0
    score += roa1 > 0
    score += ocf.iloc[-1] > 0
    score += roa1 > roa0
    score += ocf.iloc[-1] / ta1 > roa1
    l1, l0 = last2(ltd)
    score += bool(np.isnan(l1) or (l1 / ta1 <= l0 / ta0))
    c1, c0 = last2(ca)
    d1, d0 = last2(cl)
    score += bool(not np.isnan(c0) and c1 / d1 > c0 / d0)
    s1, s0 = last2(sh)
    score += bool(np.isnan(s0) or s1 <= s0 * 1.001)
    g1, g0 = last2(gp)
    r1, r0 = last2(rev)
    score += bool(not np.isnan(g0) and g1 / r1 > g0 / r0)
    score += bool(not np.isnan(r0) and r1 / ta1 > r0 / ta0)
    return float(score)


def fetch_one(code: str) -> dict:
    import yfinance as yf

    t = yf.Ticker(f"{code}.T")
    inc, bs, cf = _get(lambda: t.income_stmt), _get(lambda: t.balance_sheet), _get(lambda: t.cashflow)
    info = _get(lambda: t.info) or {}
    ni = _row(inc, "Net Income Common Stockholders", "Net Income")
    op = _row(inc, "Operating Income", "Pretax Income")
    eq = _row(bs, "Stockholders Equity")
    ta = _row(bs, "Total Assets")
    ocf = _row(cf, "Operating Cash Flow")
    divpaid = _row(cf, "Cash Dividends Paid", "Common Stock Dividend Paid")
    r = {"コード": code, "業種": info.get("sector") or "", "業種詳細": info.get("industry") or "",
         "PER": info.get("trailingPE"), "PBR": info.get("priceToBook"),
         "時価総額億": (info.get("marketCap") or np.nan) / 1e8}
    if len(ni) and len(eq):
        base = eq.iloc[-1] if len(eq) < 2 else (eq.iloc[-1] + eq.iloc[-2]) / 2
        r["ROE%"] = ni.iloc[-1] / base * 100 if base > 0 else np.nan
    r["営業増益"] = bool(len(op) >= 2 and op.iloc[-1] >= op.iloc[0])
    r["自己資本比率%"] = (eq.iloc[-1] / ta.iloc[-1] * 100) if len(eq) and len(ta) else np.nan
    r["営業CF全期プラス"] = bool(len(ocf) and (ocf > 0).all())
    r["配当性向%"] = (abs(divpaid.iloc[-1]) / ni.iloc[-1] * 100) if len(divpaid) and len(ni) and ni.iloc[-1] > 0 else np.nan
    r["Fスコア"] = piotroski(inc, bs, cf)
    return r


def fetch_all(codes, refresh=False) -> pd.DataFrame:
    df = None if refresh else load_cached("fundamentals")
    if df is None:
        with ThreadPoolExecutor(4) as ex:
            df = pd.DataFrame(list(ex.map(fetch_one, codes)))
        save_cached("fundamentals", df)
    return df


def screen(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    d = df.copy()
    fin = d["コード"].isin(FINANCIAL_CODES)
    d["金融"] = fin
    d["テーマ除外"] = d["コード"].isin(THEME_BLACKLIST) | (d["PER"].astype(float) > rules.per_max_theme)
    ok = (d["ROE%"] >= rules.roe_min) & d["営業増益"] & ~d["テーマ除外"]
    ok &= d["配当性向%"].isna() | (d["配当性向%"] <= rules.payout_max)
    nonfin = (d["自己資本比率%"] >= rules.equity_ratio_min) & d["営業CF全期プラス"] & (d["Fスコア"] >= rules.piotroski_min)
    d["ファンダ合格"] = ok & (fin | nonfin)
    # 割安度（参考・live用）: 業種中央値以下の PER、PBR 1.5 以下
    med = d.groupby("業種")["PER"].transform("median")
    d["割安(PER≦業種中央値&PBR≦1.5)"] = (d["PER"] <= med) & (d["PBR"] <= 1.5)
    return d
