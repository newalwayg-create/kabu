"""お椀の右側チェック（5つの合図）: python research/bowl/check.py 5802 5805 8035 ...

① 週足で安値が切り上がる（直近4週の安値 > その前4週の安値）
② MACDがゼロより上
③ 25日線が上向き（5日前より上）で、株価がその上
④ 75日線が平ら以上（10日前比 −1%より上）
⑤ RSI(14)が50より上
4つ以上で「右側に入った」、3つで「右側に入りかけ」。株価は yfinance（配当込みでない値段）。
"""
import sys

from pathlib import Path

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def checks(s: pd.Series) -> list:
    w = s.resample("W").agg(["min"])["min"].dropna()
    c1 = len(w) >= 8 and w.iloc[-4:].min() > w.iloc[-8:-4].min()
    macd = s.ewm(span=12).mean() - s.ewm(span=26).mean()
    c2 = macd.iloc[-1] > 0
    m25 = s.rolling(25).mean(); c3 = m25.iloc[-1] > m25.iloc[-6] and s.iloc[-1] > m25.iloc[-1]
    m75 = s.rolling(75).mean(); c4 = m75.iloc[-1] / m75.iloc[-11] - 1 > -0.01
    d = s.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / 14).mean()
    c5 = (100 - 100 / (1 + up / dn)).iloc[-1] > 50
    return [bool(c1), bool(c2), bool(c3), bool(c4), bool(c5)]


def verdict(n: int) -> str:
    return "右側に入った" if n >= 4 else "右側に入りかけ" if n == 3 else "まだ底の途中" if n >= 1 else "まだ下げの途中"


def main(codes):
    raw = yf.download([c + ".T" for c in codes], period="1y", auto_adjust=False, progress=False, group_by="ticker")
    print("| 銘柄 | 終値 | ①週足の安値切り上げ | ②MACD>0 | ③25日線上向き・上 | ④75日線が平ら以上 | ⑤RSI>50 | 数 | 判定 |")
    print("|---|---|---|---|---|---|---|---|---|")
    for c in codes:
        try:
            s = raw[c + ".T"]["Close"].dropna()
        except KeyError:
            continue
        if len(s) < 100:
            continue
        k = checks(s)
        try:
            from kabu_sys.data import universe
            name = f"{universe().get(c, c)}({c})"
        except Exception:
            name = c
        print(f"| {name} | {s.iloc[-1]:,.0f} | " + " | ".join("✓" if x else "✗" for x in k) + f" | {sum(k)} | {verdict(sum(k))} |")


if __name__ == "__main__":
    main(sys.argv[1:] or ["5802", "5805", "5803", "5801", "8035", "6146", "8306", "8316"])
