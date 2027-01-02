"""eight_outlook.py の図: ①株価5年と3年後の幅 ②利益の伸び見込みとPER。"""
import contextlib
import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

with contextlib.redirect_stdout(io.StringIO()):
    from eight_outlook import O, OUT, d

INK, SUB, GRID, BLUE, ORG, BG = "#191919", "#666666", "#e4e4e4", "#257de0", "#f47230", "#ffffff"
plt.rcParams.update({"font.family": ["IPAGothic"], "axes.unicode_minus": False})


def clean(a):
    for s in a.spines.values():
        s.set_visible(False)
    a.tick_params(length=0, labelsize=11, colors=SUB)


fig, ax = plt.subplots(4, 2, figsize=(9, 14), dpi=170, facecolor=BG)
for a, (c, r) in zip(ax.flat, O.iterrows()):
    s = d[c + ".T"].dropna()["2022":]
    x0, x1 = s.index[-1], s.index[-1] + pd.DateOffset(years=3)
    n = np.linspace(0, 1, 30)
    xs = [x0 + (x1 - x0) * k for k in n]
    f = lambda e, p: r.株価 * np.exp(np.log1p(r.中央) * n + (np.log1p(e) - np.log1p(r.中央)) * n ** p)
    a.fill_between(xs, f(r.弱め, .5), f(r.強め, .5), color=BLUE, alpha=.16, lw=0)
    a.plot(xs, f(r.中央, 1), color=BLUE, lw=2, ls=(0, (4, 2)))
    a.plot(s.index, s, color=INK, lw=1.5)
    a.plot(x0, r.株価, "o", ms=7, color=INK, mec=BG)
    a.set_title(f"{r.銘柄}  今 {r.株価:,.0f}円", loc="left", fontsize=14, color=INK, pad=6)
    for k in ("強め", "中央", "弱め"):
        a.annotate(f"{round(r[k + '円'], -2):,.0f}円\n({r[k]:+.0%})", (x1, r[k + "円"]), xytext=(5, 0), textcoords="offset points", va="center", fontsize=10.5, color=INK if k == "中央" else SUB, linespacing=1.05)
    a.set_ylim(0, max(r.強め円, s.max()) * 1.1)
    a.set_xlim(s.index[0], x1 + pd.DateOffset(months=22))
    a.set_xticks([pd.Timestamp(f"{y}-01-01") for y in (2023, 2025, 2027, 2029)], ["'23", "'25", "'27", "'29"])
    a.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}"); a.yaxis.set_major_locator(plt.MaxNLocator(4))
    a.grid(axis="y", color=GRID, lw=.8); a.set_axisbelow(True)
    clean(a)
fig.suptitle("過去の似た株なら、3年後はこのくらい", x=.03, y=.985, ha="left", fontsize=19, color=INK)
fig.text(.03, .952, "黒＝実際の株価　青い点線＝過去の真ん中　青い帯＝10回中6回が入る幅（配当は含まず）", fontsize=11.5, color=SUB)
fig.tight_layout(rect=(.01, .01, 1, .985), h_pad=2, w_pad=1.5)
fig.savefig(OUT / "eight_fan.png"); plt.close(fig)

fig, (a, b) = plt.subplots(1, 2, figsize=(9, 6.4), dpi=170, facecolor=BG, sharey=True)
Z = O.sort_values("利益3年")
y = np.arange(len(Z))
a.barh(y, Z.利益3年 * 100, height=.5, color=BLUE)
for i, v in zip(y, Z.利益3年):
    a.text(v * 100 + 1.5, i, f"{v:+.0%}", va="center", fontsize=12, color=INK)
a.set_yticks(y, Z.銘柄); a.set_xlim(0, 78); a.set_xticks([])
a.set_title("3年間の利益の伸び（計算上の見込み）", loc="left", fontsize=13, color=INK, pad=12)
for i, (p, m) in zip(y, zip(Z.PER, Z.PER中央)):
    b.plot([m, p], [i, i], color=GRID, lw=4, zorder=1, solid_capstyle="round")
    e = 1 if p >= m else -1
    b.text(p + e * .9, i, f"{p:.0f}", va="center", ha="left" if e > 0 else "right", fontsize=12, color=INK)
b.scatter(Z.PER中央, y, s=85, color=BG, edgecolor=SUB, lw=2, zorder=2, label="ふだん（過去5年の中央値）")
b.scatter(Z.PER, y, s=85, color=ORG, edgecolor=BG, lw=1, zorder=3, label="今")
b.set_xlim(4, 32); b.grid(axis="x", color=GRID, lw=.8); b.set_axisbelow(True)
b.set_title("PER（倍）今とふだん", loc="left", fontsize=13, color=INK, pad=12)
b.legend(loc="upper center", bbox_to_anchor=(.5, -.07), ncol=2, frameon=False, fontsize=11, labelcolor=INK)
for z in (a, b):
    clean(z)
a.tick_params(axis="y", labelsize=13, labelcolor=INK)
fig.tight_layout(w_pad=2)
fig.savefig(OUT / "eight_profit_per.png")
