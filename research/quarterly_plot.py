"""quarterly_price_profit.py の結果のグラフ（ソニーの四半期推移 / 大型株100社の傾向）。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from quarterly_price_profit import OUT, load, quality, xs_corr

INK, SUB, GRID, BLUE, RED, BG = "#0b0b0b", "#52514e", "#e1e0d9", "#2a78d6", "#e34948", "#fcfcfb"
plt.rcParams.update({"font.family": ["IPAGothic"], "axes.unicode_minus": False})


def style(ax, title):
    ax.set_title(title, loc="left", fontsize=12, color=INK, pad=10)
    ax.set_facecolor(BG)
    ax.grid(axis="y", color=GRID, lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SUB, length=0, labelsize=9)
    for s in ax.spines.values():
        s.set_visible(False)


def finish(fig, title, note, name):
    fig.suptitle(title, x=.08, y=.97, ha="left", fontsize=15, color=INK)
    fig.text(.08, .025, note, fontsize=8, color=SUB)
    fig.subplots_adjust(left=.08, right=.97, top=.89, bottom=.11, hspace=.3)
    fig.savefig(OUT / name)
    plt.close(fig)


E, P = load()
T = E.rolling(4, min_periods=4).sum()

s, t = P["6758.T"], T["6758.T"]
s, t = s["2005Q1":], t["2005Q1":]
x = [q.year + q.quarter / 4 for q in s.index]
fig, (a, b) = plt.subplots(2, 1, figsize=(9, 9), dpi=200, sharex=True, facecolor=BG)
a.plot(x, s, color=BLUE, lw=2)
a.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
a.set_ylim(0)
style(a, "株価（円、四半期末・分割調整済み）")
b.bar(x, t, width=.2, color=[BLUE if v > 0 else RED for v in t.fillna(0)])
b.axhline(0, color=SUB, lw=.8)
last = t.last_valid_index()
b.annotate(f"{t[last]:.0f}円", (last.year + last.quarter / 4, t[last]), xytext=(0, 4), textcoords="offset points", ha="center", color=INK, fontsize=10)
b.set_xticks(range(2005, 2028, 2))
style(b, "1株利益（円、直近4四半期の合計）")
finish(fig, "ソニーグループ（6758） 四半期ごとの株価と利益",
       f"最新は{last.year}年{last.quarter * 3}月末まで。金融事業の分離に伴う会計上の損失は含まない。出典: Yahoo Finance", "sony_quarterly.png")

bad, _ = quality(T)
g = [c for c in T if c not in bad and c in P and (T[c].notna() & P[c].notna()).sum() >= 24]
T, P = T[g], P[g]
fig, (a, b) = plt.subplots(2, 1, figsize=(9, 9), dpi=200, facecolor=BG)
H = [(1, "3か月"), (2, "半年"), (4, "1年"), (8, "2年"), (12, "3年"), (20, "5年")]
v = [xs_corr(P / P.shift(h) - 1, (T - T.shift(h)) / P.shift(h), h + 3)[0] for h, _ in H]
a.bar(range(len(H)), v, width=.5, color=BLUE)
for i, y in enumerate(v):
    a.annotate(f"{y:.2f}", (i, y), xytext=(0, 4), textcoords="offset points", ha="center", color=INK)
a.set_xticks(range(len(H)), [n for _, n in H])
a.set_ylim(0, .65)
style(a, "期間が長いほど、株価と利益の増減は一致する（相関）")
R = P / P.shift(4) - 1
K = range(-6, 9)
y = [xs_corr(R, (T.shift(-k) - T.shift(4 - k)) / P.shift(4), 7)[0] for k in K]
b.plot([k * 3 for k in K], y, color=BLUE, lw=2, marker="o", ms=6, mec=BG)
b.axhline(0, color=SUB, lw=.8)
b.axvline(0, color="#a5a39b", lw=.8, ls=(0, (3, 3)))
b.set_ylim(-.12, .4)
b.set_xticks(range(-18, 25, 3))
b.set_xlabel("利益の時期のずれ（か月） ←過去の利益　　未来の利益→", color=SUB)
style(b, "1年間の株価の動きは、同時〜約6か月先の利益といちばん合う（相関）")
finish(fig, f"日本の大型株{len(g)}社 株価と利益の関係",
       "四半期ごとに銘柄間の順位相関をとった平均（2005〜2026年）。利益＝1株利益の直近4四半期合計の増減÷期首株価。\n"
       "現在の大型株だけを対象にしているため、生き残った会社に偏る。出典: Yahoo Finance", "quarterly_universe.png")
print(len(g), [round(i, 2) for i in v], last, t[last])
