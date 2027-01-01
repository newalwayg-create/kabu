"""株価=EPS×PER の分解（保有年数別）と、買う時期の影響（その年の高値/平均/安値で買った場合）。"""
import numpy as np
import pandas as pd

from quarterly_price_profit import daily, load, quality

E, P = load()
T = E.rolling(4, min_periods=4).sum()
bad, _ = quality(T)
g = [t for t in T if t not in bad and t in P and (T[t].notna() & P[t].notna()).sum() >= 24]
p, e = np.log(P[g]), np.log(T[g].where(T[g] > 0))
print("[1] 会社間の騰落率の差のうち EPS / PER で説明される割合（黒字どうし、四半期ごとに平均を引く）")
for h in (1, 4, 12, 20, 40):
    dp, de = p - p.shift(h), e - e.shift(h)
    m = dp.notna() & de.notna()
    dp, de = dp.where(m), de.where(m)
    dp, de = dp.sub(dp.mean(axis=1), axis=0).stack().dropna(), de.sub(de.mean(axis=1), axis=0).stack().dropna()
    s = (dp * de).mean() / (dp ** 2).mean()
    print(f"  {h / 4:>5}年 EPS {s:.0%} PER {1 - s:.0%} n={len(dp)}")
d = daily()
print("\n[2] 買った年の高値・平均・安値で買い、N年後の年平均で評価（中央値。配当なし）")
y = d.index.year
hi, av, lo = (d.groupby(y).agg(f) for f in ("max", "mean", "min"))
ok = d.groupby(y).count() > 200
hi, av, lo = hi.where(ok), av.where(ok), lo.where(ok)
for n in (1, 3, 5, 10):
    o = []
    for cols in (g, ["6758.T"]):
        r = [((av.shift(-n) / b)[cols]).stack().dropna() for b in (hi, av, lo)]
        o.append("  ".join(f"{k} 累計{x.median() - 1:+.0%} 年率{x.median() ** (1 / n) - 1:+.1%} 勝率{(x > 1).mean():.0%}" for k, x in zip(("高値", "平均", "安値"), r)) + f" n={len(r[0])}")
    print(f" {n}年後 全体 {o[0]}\n       ソニー {o[1]}")
