"""high_zone.py の結果のグラフ: 業種ごとの会社差と、高値圏の株の3年後。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from quarterly_price_profit import OUT, daily, load, quality

INK, SUB, GRID, BLUE, RED, BG = "#0b0b0b", "#52514e", "#e1e0d9", "#2a78d6", "#e34948", "#fcfcfb"
plt.rcParams.update({"font.family": ["IPAGothic"], "axes.unicode_minus": False})
F = pd.read_csv(OUT / "why_by_stock.csv", index_col=0)
F = F[F.groupby("業種")["水準"].transform("size") >= 3]
order = F.groupby("業種")["水準"].median().sort_values().index
fig, (a, b) = plt.subplots(2, 1, figsize=(9, 11), dpi=200, facecolor=BG, gridspec_kw=dict(height_ratios=[1.25, 1], hspace=.28))
LAB = {"6758.T": (0, 9), "7267.T": (0, 9), "7203.T": (-4, 9), "4502.T": (0, 9), "4689.T": (0, 9), "6178.T": (0, 9), "4519.T": (0, 9), "6723.T": (0, 9)}
for i, s in enumerate(order):
    g = F[F["業種"] == s]
    a.plot([g["水準"].min(), g["水準"].max()], [i, i], color=GRID, lw=2, zorder=1)
    a.scatter(g["水準"], [i] * len(g), s=50, color=BLUE, edgecolor=BG, lw=1, zorder=2)
    a.plot([g["水準"].median()] * 2, [i - .3, i + .3], color=INK, lw=2, zorder=3)
    for t in g.index.intersection(list(LAB)):
        a.annotate(g["銘柄"][t], (g["水準"][t], i), xytext=LAB[t], textcoords="offset points", ha="center", fontsize=8.5, color=INK)
a.set_yticks(range(len(order)), order)
a.set_ylim(-.6, len(order) - .1)
a.set_title("株価と利益の連動の強さ（1点＝1社、縦線は業種の中央値）", loc="left", fontsize=12, color=INK, pad=8)

E, P = load()
T = E.rolling(4, min_periods=4).sum()
bad, _ = quality(T)
g = [t for t in T if t not in bad and t in P and (T[t].notna() & P[t].notna()).sum() >= 24]
T, P, d = T[g], P[g], daily()[g]
K = T.shift(1)
near = (d / d.rolling(1220, min_periods=700).max())
near = near.groupby(near.index.to_period("Q")).last().reindex(P.index)
pct = (P / K).where(K > 0).rolling(20, min_periods=12).rank(pct=True)
M = (near >= .9) & (pct >= .7) & (K > 0)
z = pd.DataFrame(dict(g=(K.shift(-12) / K - 1).where(M).stack(), f=(P.shift(-12) / P - 1).where(M).stack())).dropna()
L = ["20%超の減益", "0〜20%減益", "0〜30%増益", "30〜60%増益", "60%超の増益"]
k = z.groupby(pd.cut(z.g, [-np.inf, -.2, 0, .3, .6, np.inf], labels=L), observed=True).f
m, up, n = k.median() * 100, k.apply(lambda s: (s > 0).mean() * 100), k.size()
b.bar(range(5), m, width=.5, color=[BLUE if v > 0 else RED for v in m])
for i, v in enumerate(m):
    b.annotate(f"{v:+.0f}%", (i, v), xytext=(0, 4 if v > 0 else -4), textcoords="offset points", ha="center", va="bottom" if v > 0 else "top", color=INK)
b.axhline(0, color=SUB, lw=.8)
b.set_ylim(-20, 65)
b.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
b.set_xticks(range(5), [f"{l}\n上昇した割合{u:.0f}%\n({c}件)" for l, u, c in zip(L, up, n)])
b.set_title("高値圏でPERも高い株の3年後の株価（中央値）。その3年間の利益の増減で分けた", loc="left", fontsize=12, color=INK, pad=8)
for ax, x in ((a, "x"), (b, "y")):
    ax.set_facecolor(BG)
    ax.grid(axis=x, color=GRID, lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SUB, length=0, labelsize=9)
    for s in ax.spines.values():
        s.set_visible(False)
fig.suptitle("連動の差の理由と、高値圏の株のその後", x=.04, y=.975, ha="left", fontsize=15, color=INK)
fig.text(.04, .018, "高値圏＝過去5年高値から10%以内、PERが高い＝自社の過去5年で上位3割。件数は四半期ごとの重複あり。\n現在の大型株のみのため成績は良い方に偏る。出典: Yahoo Finance", fontsize=8, color=SUB)
fig.subplots_adjust(left=.14, right=.97, top=.92, bottom=.11)
fig.savefig(OUT / "high_zone.png")
