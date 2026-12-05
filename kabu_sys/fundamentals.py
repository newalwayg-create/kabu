"""ファンダメンタルズ選別（Yahoo Finance の年次決算・現在値）.

全部通過しないと不可:
  ROE ≥ 8% / 営業利益が3年前以上 / 自己資本比率 ≥ 50% / 営業利益率 ≥ 5% / 営業CFが全期プラス /
  配当性向 ≤ 60% / Piotroski Fスコア ≥ 6 / テーマ株でない
金融（銀行・保険・証券・リース）は自己資本比率・営業CF・Fスコアの代わりに ROE と増益で判定。
割安度（PER・PBR）は表示し、業種中央値との比較は live スクリーンで使う。
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .config import FINANCIAL_CODES, THEME_BLACKLIST, THEME_WHITELIST, Rules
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


FUND_CACHE = "fundamentals_v3"  # v3: 営業利益率を追加


def fetch_one(code: str) -> dict:
    import yfinance as yf

    t = yf.Ticker(f"{code}.T")
    inc, bs, cf = _get(lambda: t.income_stmt), _get(lambda: t.balance_sheet), _get(lambda: t.cashflow)
    ni = _row(inc, "Net Income Common Stockholders", "Net Income")
    op = _row(inc, "Operating Income", "Pretax Income")
    eq = _row(bs, "Stockholders Equity")
    ta = _row(bs, "Total Assets")
    ocf = _row(cf, "Operating Cash Flow")
    divpaid = _row(cf, "Cash Dividends Paid", "Common Stock Dividend Paid")
    eps = _row(inc, "Diluted EPS", "Basic EPS")
    shares = _row(bs, "Ordinary Shares Number", "Share Issued")
    r = {"コード": code, "EPS": eps.iloc[-1] if len(eps) else np.nan,
         "BPS": (eq.iloc[-1] / shares.iloc[-1]) if len(eq) and len(shares) and shares.iloc[-1] > 0 else np.nan,
         "取得期数": len(ni)}
    if len(ni) and len(eq):
        base = eq.iloc[-1] if len(eq) < 2 else (eq.iloc[-1] + eq.iloc[-2]) / 2
        r["ROE%"] = ni.iloc[-1] / base * 100 if base > 0 else np.nan
    r["営業増益"] = bool(len(op) >= 2 and op.iloc[-1] >= op.iloc[0])
    r["自己資本比率%"] = (eq.iloc[-1] / ta.iloc[-1] * 100) if len(eq) and len(ta) else np.nan
    r["営業CF全期プラス"] = bool(len(ocf) and (ocf > 0).all())
    r["配当性向%"] = (abs(divpaid.iloc[-1]) / ni.iloc[-1] * 100) if len(divpaid) and len(ni) and ni.iloc[-1] > 0 else np.nan
    r["Fスコア"] = piotroski(inc, bs, cf)
    oi, rev = _row(inc, "Operating Income"), _row(inc, "Total Revenue", "Operating Revenue")
    r["売上高(億)"] = rev.iloc[-1] / 1e8 if len(rev) else np.nan
    r["営業利益率%"] = (oi.iloc[-1] / rev.iloc[-1] * 100) if len(oi) and len(rev) and rev.iloc[-1] > 0 else np.nan
    return r


def fetch_all(codes, refresh=False) -> pd.DataFrame:
    """未取得の銘柄だけ取りに行き、途中経過も保存する（件数が多いため）."""
    df = None if refresh else load_cached(FUND_CACHE)
    have = set() if df is None else set(df["コード"])
    miss = [c for c in codes if c not in have]
    rows = [] if df is None else df.to_dict("records")
    for k in range(0, len(miss), 80):
        with ThreadPoolExecutor(4) as ex:
            rows += list(ex.map(fetch_one, miss[k:k + 80]))
        save_cached(FUND_CACHE, pd.DataFrame(rows))
    df = pd.DataFrame(rows)
    return df[df["コード"].isin(codes)].reset_index(drop=True)


THEME_WORDS = ["半導体", "サイバー", "情報セキュリティ", "生成ＡＩ", "生成AI", "ＡＩ", "AI", "量子", "宇宙", "防衛",
               "データセンター", "暗号資産", "仮想通貨", "ブロックチェーン", "メタバース", "ドローン", "核融合"]


def screen(df: pd.DataFrame, rules: Rules, listing: pd.DataFrame | None = None,
           last_price: pd.Series | None = None) -> pd.DataFrame:
    """ファンダ選別。業種は東証33業種、PER・PBR は直近株価と年次決算から計算."""
    from .listing import FINANCIAL_SECTORS
    d = df.copy()
    if listing is not None:
        li = listing.set_index("コード")
        d["銘柄"] = d["コード"].map(li["銘柄"])
        d["業種"] = d["コード"].map(li["業種33"]).fillna("?")
        d["特色"] = d["コード"].map(li["特色"]).fillna("")
        d["時価総額億"] = d["コード"].map(li["時価総額億"])
    else:
        d["業種"] = d.get("業種", "?")
        d["特色"] = ""
    px = d["コード"].map(last_price) if last_price is not None else np.nan
    # Yahoo の EPS 行が取れない銘柄は ROE×1株純資産 で近似（純利益÷株数とほぼ同じ）
    d["EPS"] = d["EPS"].where(d["EPS"].notna(), d["ROE%"] / 100 * d["BPS"])
    d["PER"] = np.where(d["EPS"] > 0, px / d["EPS"], np.nan)
    d["PBR"] = np.where(d["BPS"] > 0, px / d["BPS"], np.nan)
    fin = d["業種"].isin(FINANCIAL_SECTORS) | d["コード"].isin(FINANCIAL_CODES)
    d["金融"] = fin
    # テーマ株: ①テーマ語を含む事業 ②手動リスト ③業績が伴わない（赤字・PER40倍超）
    #           （SNSで急に話題になる動きは、出来高急増＋急騰として売買時点で別途除外）
    # 特色（会社四季報の要約）の冒頭＝主力事業にテーマ語がある銘柄。本文の途中で触れているだけなら対象外
    head = d["特色"].str.replace("【特色】", "", regex=False).str[:22]
    kw = head.apply(lambda t: any(w in t for w in THEME_WORDS)) & ~d["コード"].isin(THEME_WHITELIST)
    d["テーマ語"] = kw
    d["テーマ除外"] = kw | d["コード"].isin(THEME_BLACKLIST) | (d["PER"] > rules.per_max_theme) | (d["EPS"] <= 0)
    ok = (d["ROE%"] >= rules.roe_min) & d["営業増益"] & ~d["テーマ除外"]
    ok &= d["配当性向%"].isna() | (d["配当性向%"] <= rules.payout_max)
    nonfin = (d["自己資本比率%"] >= rules.equity_ratio_min) & d["営業CF全期プラス"] & (d["Fスコア"] >= rules.piotroski_min)
    if "営業利益率%" in d:
        nonfin &= d["営業利益率%"] >= rules.op_margin_min
    d["ファンダ合格"] = ok & (fin | nonfin)
    med = d.groupby("業種")["PER"].transform("median")
    d["割安(PER≦業種中央値&PBR≦1.5)"] = (d["PER"] <= med) & (d["PBR"] <= 1.5)
    return d
