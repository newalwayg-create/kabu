"""売買記録（トレード日誌）.

実際の売買を1行ずつ journal/trades.csv に残す。買った時点の状況（RSI・資金フロー・業種の資金流入/流出・
決算までの日数・地合いなど）は自動で記録されるので、あとで「どんな条件の時に勝てているか」を分析できる。

    python -m kabu_sys log buy  7606 2533 4 --strategy swing --stop 2420 --target 2780 --note "業種流入・25日線タッチ"
    python -m kabu_sys log sell 7606 2690 --reason 利確 --rule-ok yes --note "目標手前で寄り天"
    python -m kabu_sys review            # 実際の売買を分析
    python -m kabu_sys review --backtest # バックテストの売買を同じ方法で分析（比較の基準）
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT
from .data import load_cached
from .indicators import enrich

JOURNAL = ROOT / "journal" / "trades.csv"
COLUMNS = ["id", "戦略", "型", "練習", "コード", "銘柄", "買日", "買値", "株数", "損切り", "目標", "売日", "売値", "売却理由",
           "ルール通り", "メモ(買)", "メモ(売)"]
FEATURES = ["RSI", "CMF", "OBV傾き", "25日線乖離%", "75日線乖離%", "200日線乖離%", "ATR%", "3か月騰落%",
            "売買代金倍率", "業種", "業種スコア", "業種判定", "地合い", "決算まで営業日"]


def load_journal(path: Path = JOURNAL) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS + FEATURES)
    df = pd.read_csv(path, dtype={"コード": str})
    for c in ("買日", "売日"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    return df


def save_journal(df: pd.DataFrame, path: Path = JOURNAL) -> None:
    path.parent.mkdir(exist_ok=True)
    out = df.copy()
    for c in ("買日", "売日"):
        out[c] = pd.to_datetime(out[c]).dt.strftime("%Y-%m-%d")
    out.to_csv(path, index=False, encoding="utf-8-sig")


def price_history(code: str, until: pd.Timestamp | None = None) -> pd.DataFrame:
    """キャッシュの株価。記録日がキャッシュより新しければ、その銘柄だけ取り直す."""
    prices = load_cached("prices_v2") or {}
    d = prices.get(code)
    if d is None or (until is not None and d.index[-1] < until):
        import yfinance as yf
        raw = yf.download(f"{code}.T", period="3y", auto_adjust=False, actions=True, progress=False)
        if raw.empty:
            return d if d is not None else pd.DataFrame()
        raw.columns = raw.columns.get_level_values(0)
        raw.index = pd.to_datetime(raw.index).tz_localize(None)
        d = raw[["Open", "High", "Low", "Close", "Volume", "Dividends"]].astype(float)
    return d


def snapshot(code: str, day: pd.Timestamp, earnings: dict | None = None) -> dict:
    """day の前営業日の引け時点（＝シグナルを見た時点）の状況."""
    d = price_history(code, day)
    if d is None or d.empty:
        return {}
    e = enrich(d)
    e = e[e.index < day]
    if e.empty:
        return {}
    r = e.iloc[-1]
    c = r["Close"]
    out = {"RSI": r["rsi"], "CMF": r["cmf"], "OBV傾き": np.sign(r["obv_slope"]),
           "25日線乖離%": (c / r["sma25"] - 1) * 100, "75日線乖離%": (c / r["sma75"] - 1) * 100,
           "200日線乖離%": (c / r["sma200"] - 1) * 100, "ATR%": r["atr"] / c * 100,
           "3か月騰落%": r["ret63"] * 100, "売買代金倍率": r["turn_ratio"]}
    flow = load_cached("sector_flow")
    if flow is not None and code in flow["sector"].index:
        sec = flow["sector"][code]
        sc = flow["score"][sec]
        sc = sc[sc.index < day]
        if len(sc):
            t = sc.index[-1]
            out.update({"業種": sec, "業種スコア": sc.iloc[-1],
                        "業種判定": "流入" if flow["inflow"].at[t, sec] else ("流出" if flow["outflow"].at[t, sec] else "中立")})
    n225 = (load_cached("prices_v2") or {}).get("^N225")
    if n225 is not None:
        x = n225["Close"]
        x = x[x.index < day]
        vol = np.log(x).diff().rolling(20).std().iloc[-1] * np.sqrt(250)
        out["地合い"] = "悪化" if (x.iloc[-1] < x.rolling(200).mean().iloc[-1] or vol > 0.30) else "通常"
    ed = (earnings or load_cached("earnings") or {}).get(code, [])
    fut = [pd.Timestamp(t) for t in ed if pd.Timestamp(t) >= day]
    if fut:
        out["決算まで営業日"] = int(np.busday_count(day.date(), min(fut).date()))
    return out


def log_buy(code, price, qty, strategy="swing", stop=None, target=None, note="", day=None, name="",
            pattern="", paper=False):
    df = load_journal()
    day = pd.Timestamp(day or pd.Timestamp.today().normalize())
    if not name:
        li = load_cached("listing")
        if li is not None and (li["コード"] == code).any():
            name = li.loc[li["コード"] == code, "銘柄"].iloc[0]
    row = {"id": int(df["id"].max()) + 1 if len(df) else 1, "戦略": strategy, "型": pattern,
           "練習": "yes" if paper else "no", "コード": code, "銘柄": name,
           "買日": day, "買値": float(price), "株数": float(qty), "損切り": stop, "目標": target, "メモ(買)": note}
    row.update(snapshot(code, day))
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    save_journal(df)
    return row


def log_sell(code, price, reason="", rule_ok="yes", note="", day=None, trade_id=None):
    df = load_journal()
    open_ = df[(df["コード"] == code) & df["売日"].isna()]
    if trade_id is not None:
        open_ = df[df["id"] == int(trade_id)]
    if open_.empty:
        raise SystemExit(f"{code} の未決済の買いが journal にない")
    i = open_.index[0]
    df.loc[i, ["売日", "売値", "売却理由", "ルール通り", "メモ(売)"]] = [
        pd.Timestamp(day or pd.Timestamp.today().normalize()), float(price), reason, rule_ok, note]
    save_journal(df)
    return df.loc[i].to_dict()


def from_backtest(trades: pd.DataFrame, P=None) -> pd.DataFrame:
    """バックテストの売買記録を日誌の形に変換し、買った時点の状況を付ける."""
    t = trades.copy()
    t["日付"] = pd.to_datetime(t["日付"])
    t["コード"] = t["コード"].astype(str)
    buys = t[t["区分"] == "スイング買"].sort_values("日付")
    sells = t[t["区分"].str.startswith("スイング売")].sort_values("日付")
    rows = []
    for code, b in buys.groupby("コード"):
        s = sells[sells["コード"] == code]
        for k, (_, br) in enumerate(b.iterrows()):
            sr = s[s["日付"] >= br["日付"]]
            if sr.empty:
                continue
            sr = sr.iloc[0]
            s = s[s.index != sr.name]
            rows.append({"戦略": "swing", "コード": code, "買日": br["日付"], "買値": br["価格"], "株数": br["株数"],
                         "損切り": br.get("損切り"), "目標": br.get("目標"), "売日": sr["日付"], "売値": sr["価格"],
                         "売却理由": sr["区分"].replace("スイング売(", "").rstrip(")"), "ルール通り": "yes"})
    df = pd.DataFrame(rows).sort_values("買日").reset_index(drop=True)
    df["id"] = range(1, len(df) + 1)
    if P is not None:
        df = df.join(pd.DataFrame([_snap_panel(P, r["コード"], r["買日"]) for _, r in df.iterrows()]))
    return df


def _snap_panel(P, code, day) -> dict:
    """パネルから高速に状況を取り出す（バックテスト用）."""
    i = int(P.cal.searchsorted(day)) - 1
    f = P.f
    g = lambda k: f[k][code].iat[i]  # noqa: E731
    c = g("Close")
    sec = P.sector[code]
    return {"RSI": g("rsi"), "CMF": g("cmf"), "OBV傾き": np.sign(g("obv_slope")),
            "25日線乖離%": (c / g("sma25") - 1) * 100, "75日線乖離%": (c / g("sma75") - 1) * 100,
            "200日線乖離%": (c / g("sma200") - 1) * 100, "ATR%": g("atr") / c * 100, "3か月騰落%": g("ret63") * 100,
            "売買代金倍率": g("turn_ratio"), "業種": sec, "業種スコア": P.sec_score[sec].iat[i],
            "業種判定": "流入" if P.sec_inflow[sec].iat[i] else ("流出" if P.sec_outflow[sec].iat[i] else "中立"),
            "地合い": "悪化" if P.regime_weak.iat[i] else "通常", "決算まで営業日": int(P.next_earn[code].iat[i])}
