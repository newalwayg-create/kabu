"""テクニカルシグナルの勝率検証（MACDゴールデンクロス / RSI30以下）。

使い方:
    python scripts/signal_backtest.py            # トヨタ(7203.T)
    python scripts/signal_backtest.py 6758.T     # 他銘柄

ルール
- データ: Yahoo Finance 日足（配当・分割調整済み）。週足・月足は日足から作成し、
  未確定の最終足（今週・今月）は除外する。
- MACD: EMA(12) - EMA(26)、シグナル = MACD の EMA(9)。
  ゴールデンクロス = MACD がシグナルを下から上に抜けた足。
- RSI: Wilder 方式の14期間。「RSI30以下」= RSI が 30 超から 30 以下に入った最初の足
  （30以下が続く間に毎足買い増しはしない）。
- 約定: シグナル足の「翌足の始値」で買い（シグナル確定前に買うことを避けるため）。
- 勝ち: 売値 > 買値（手数料・税は考慮しない）。
- 売り方は2通り
    1) 固定期間保有: N 本後の終値で売る
    2) シグナル決済: MACD はデッドクロス翌足始値、RSI は RSI が 50 以上に戻った翌足始値
- 比較用ベースライン: 「いつ買っても同じ期間持った場合」の勝率（全足平均）。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "output"
WARMUP = 35  # 指標が安定するまでの足数

HOLDS = {"日足": [5, 20, 60], "週足": [4, 13, 26], "月足": [3, 6, 12]}
UNIT = {"日足": "日", "週足": "週", "月足": "か月"}


def fetch(ticker: str) -> pd.DataFrame:
    import yfinance as yf

    d = yf.download(ticker, period="max", interval="1d", auto_adjust=True, progress=False)
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    d.index = pd.to_datetime(d.index).tz_localize(None)
    return d[d["volume"] > 0]


def resample(d: pd.DataFrame, rule: str) -> pd.DataFrame:
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    r = d.resample(rule).agg(agg).dropna()
    last_day = d.index[-1]
    # 最終足が未確定なら落とす
    if rule.startswith("W") and last_day.weekday() < 4:
        r = r.iloc[:-1]
    if rule == "ME" and (last_day + pd.offsets.BDay(1)).month == last_day.month:
        r = r.iloc[:-1]
    return r


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    diff = close.diff()
    up = diff.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-diff.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def signals(b: pd.DataFrame) -> pd.DataFrame:
    b = b.copy()
    b["macd"] = ema(b["close"], 12) - ema(b["close"], 26)
    b["sig"] = ema(b["macd"], 9)
    above = b["macd"] > b["sig"]
    b["gc"] = above & ~above.shift(1, fill_value=True)
    b["dc"] = ~above & above.shift(1, fill_value=False)
    b["rsi"] = rsi(b["close"])
    b["rsi_in"] = (b["rsi"] <= 30) & (b["rsi"].shift(1) > 30)
    b["rsi_exit"] = b["rsi"] >= 50
    b.iloc[:WARMUP, b.columns.get_indexer(["gc", "dc", "rsi_in"])] = False
    return b


def fixed_hold(b: pd.DataFrame, entry_col: str | None, n: int) -> pd.Series:
    """entry_col の足の翌足始値で買い、そこから n 本目の終値で売ったリターン。"""
    o = b["open"].to_numpy()
    c = b["close"].to_numpy()
    idx = np.flatnonzero(b[entry_col].to_numpy()) if entry_col else np.arange(WARMUP, len(b))
    rets = []
    for i in idx:
        j, k = i + 1, i + n
        if k < len(b):
            rets.append(c[k] / o[j] - 1)
    return pd.Series(rets, dtype=float)


def signal_exit(b: pd.DataFrame, entry_col: str, exit_col: str) -> pd.DataFrame:
    """翌足始値で買い、exit_col が立った足の翌足始値で売る（重複保有なし）。"""
    o = b["open"].to_numpy()
    ent = b[entry_col].to_numpy()
    ex = b[exit_col].to_numpy()
    trades, i = [], 0
    while i < len(b) - 1:
        if ent[i]:
            buy_i = i + 1
            j = buy_i
            while j < len(b) - 1 and not ex[j]:
                j += 1
            if j >= len(b) - 1:  # 未決済で終わったものは除外
                break
            trades.append(
                {"buy": b.index[buy_i], "sell": b.index[j + 1],
                 "ret": o[j + 1] / o[buy_i] - 1, "bars": j + 1 - buy_i}
            )
            i = j + 1
        else:
            i += 1
    return pd.DataFrame(trades)


def stats(r: pd.Series) -> dict:
    if len(r) == 0:
        return {"回数": 0, "勝率": np.nan, "平均": np.nan, "中央値": np.nan}
    return {"回数": len(r), "勝率": (r > 0).mean(), "平均": r.mean(), "中央値": r.median()}


def run(ticker: str, since: str | None = None) -> pd.DataFrame:
    d = fetch(ticker)
    rows = []
    for tf, rule in [("日足", None), ("週足", "W-FRI"), ("月足", "ME")]:
        b = d if rule is None else resample(d, rule)
        b = signals(b)
        if since:
            # 指標は全期間で計算し、シグナルだけ期間で絞る
            mask = b.index < since
            b.loc[mask, ["gc", "rsi_in"]] = False
        for name, col, exit_col, exit_name in [
            ("MACDゴールデンクロス", "gc", "dc", "デッドクロスで売り"),
            ("RSI30以下", "rsi_in", "rsi_exit", "RSI50回復で売り"),
        ]:
            for n in HOLDS[tf]:
                s = stats(fixed_hold(b, col, n))
                base = stats(fixed_hold(b[b.index >= since] if since else b, None, n))
                rows.append({"シグナル": name, "足": tf, "売り方": f"{n}{UNIT[tf]}後",
                             **s, "ベース勝率": base["勝率"], "ベース平均": base["平均"]})
            t = signal_exit(b, col, exit_col)
            s = stats(t["ret"] if len(t) else pd.Series(dtype=float))
            s["平均保有"] = f"{t['bars'].mean():.0f}{UNIT[tf].replace('か月', '月')}" if len(t) else "-"
            rows.append({"シグナル": name, "足": tf, "売り方": exit_name, **s})
    return pd.DataFrame(rows)


def to_md(df: pd.DataFrame) -> str:
    f = df.copy()
    for c in ["勝率", "ベース勝率"]:
        f[c] = f[c].map(lambda x: "-" if pd.isna(x) else f"{x:.0%}")
    for c in ["平均", "中央値", "ベース平均"]:
        f[c] = f[c].map(lambda x: "-" if pd.isna(x) else f"{x:+.1%}")
    f["平均保有"] = f["平均保有"].fillna("")
    return f.to_markdown(index=False)


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "7203.T"
    OUT.mkdir(exist_ok=True)
    parts = []
    for label, since in [("全期間（1999年〜）", None), ("直近10年（2016年〜）", "2016-12-01")]:
        df = run(ticker, since)
        df.to_csv(OUT / f"signal_backtest_{ticker}_{'all' if since is None else '10y'}.csv", index=False)
        parts.append(f"## {label}\n\n{to_md(df)}\n")
    md = f"# {ticker} シグナル勝率\n\n" + "\n".join(parts)
    (OUT / f"signal_backtest_{ticker}.md").write_text(md, encoding="utf-8")
    print(md)
