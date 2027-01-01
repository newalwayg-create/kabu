"""ソニーグループ(6758) 株価と利益の関係・期間別推移.

python research/sony_price_profit.py  → output/sony_price_profit.{png,csv}
株価: Yahoo Finance 月末終値（2024年10月の5分割を調整済み、配当は未調整）
"""
import datetime as dt
import json
import urllib.request
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

OUT = Path(__file__).resolve().parents[1] / "output"
# 決算期(3月末の年): (営業利益, 純利益) 億円
#  2008-12: Form 20-F(2012年3月期) / 2013: 翌期決算での組み替え後 / 2014-18: 有報S100D83E
#  2019-20: 2020年3月期有報 / 2021-23: 有報S100W19Q(ここからIFRS) / 2024-26: 有報S100YE2C
#  営業利益の2024年以降は金融事業を除く継続事業。純利益の2026年は継続事業
#  （金融事業の分離に伴う損失を含む公表値は -3269）。2027年は会社予想(2026/11/5)
PROFIT = {
    2008: (4753, 3694), 2009: (-2278, -989), 2010: (318, -408), 2011: (1998, -2596),
    2012: (-673, -4567), 2013: (2265, 415), 2014: (265, -1284), 2015: (685, -1260),
    2016: (2942, 1478), 2017: (2887, 733), 2018: (7349, 4908), 2019: (8942, 9163),
    2020: (8455, 5822), 2021: (9553, 10296), 2022: (12023, 8822), 2023: (13024, 10053),
    2024: (10353, 9706), 2025: (12766, 11416), 2026: (14475, 10309), 2027: (18700, 13300),
}
FORECAST = 2027
SAME_BASIS = {"営業利益_億円": (2024, 12088 - 13024), "純利益_億円": (2026, 10309 - 10674)}
ERAS = [(2008, 2012, "赤字の時代"), (2012, 2017, "立て直し"), (2017, 2021, "利益急拡大"), (2021, 2026, "1兆円で安定")]


def prices() -> pd.Series:
    url = "https://query1.finance.yahoo.com/v8/finance/chart/6758.T?range=max&interval=1mo"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    r = json.load(urllib.request.urlopen(req, timeout=30))["chart"]["result"][0]
    jst = dt.timezone(dt.timedelta(hours=9))
    idx = pd.PeriodIndex([dt.datetime.fromtimestamp(t, jst).strftime("%Y-%m") for t in r["timestamp"]], freq="M")
    s = pd.Series(r["indicators"]["quote"][0]["close"], index=idx).dropna()
    return s[~s.index.duplicated(keep="last")]


def main():
    px = prices()
    df = pd.DataFrame(PROFIT, index=["営業利益_億円", "純利益_億円"]).T
    df.index.name = "決算期_3月末"
    df["期末株価_円"] = [px.get(pd.Period(f"{y}-03", "M"), np.nan) for y in df.index]
    df.to_csv(OUT / "sony_price_profit.csv", encoding="utf-8-sig")
    print(df, "\n直近", px.index[-1], px.iloc[-1])

    a = df.drop(index=FORECAST)
    ret = a["期末株価_円"].pct_change() * 100
    for c in ("営業利益_億円", "純利益_億円"):
        d = df[c].diff()
        if c in SAME_BASIS:  # 集計範囲が変わった年は同じ範囲どうしの増減に直す
            y, v = SAME_BASIS[c]
            d[y] = v
        print(f"\n{c}: 水準の相関 {a['期末株価_円'].corr(a[c]):.2f}")
        for lag, n in ((-1, "前期の増減"), (0, "同じ期の増減"), (1, "翌期の増減")):
            z = pd.concat([ret, d.drop(FORECAST).shift(-lag)], axis=1).dropna()
            print(f"  年間騰落率 と {n}: r={z.iloc[:, 0].corr(z.iloc[:, 1]):.2f}"
                  f" 順位r={z.iloc[:, 0].rank().corr(z.iloc[:, 1].rank()):.2f} n={len(z)}"
                  f" 方向一致 {(np.sign(z.iloc[:, 0]) == np.sign(z.iloc[:, 1])).sum()}")
    for s, e, n in ERAS:
        print(n, s, e, f"株価 {a['期末株価_円'][s]:.0f}→{a['期末株価_円'][e]:.0f}",
              f"純利益 {a['純利益_億円'][s]}→{a['純利益_億円'][e]}")

    for f in font_manager.findSystemFonts():
        if any(k in f for k in ("NotoSansCJK", "ipag", "IPA", "WenQuanYi", "TakaoGothic")):
            font_manager.fontManager.addfont(f)
    plt.rcParams["font.family"] = [n for n in ("Noto Sans CJK JP", "IPAGothic", "DejaVu Sans")
                                   if n in font_manager.get_font_names()]
    plt.rcParams["axes.unicode_minus"] = False
    ink, sub, grid, blue, red = "#0b0b0b", "#52514e", "#e1e0d9", "#2a78d6", "#e34948"
    fig, (u, l) = plt.subplots(2, 1, figsize=(9, 9), dpi=200, sharex=True, facecolor="#fcfcfb",
                               gridspec_kw={"hspace": .16})
    px = px[px.index >= "2007-04"]
    x = [p.year + p.month / 12 for p in px.index]
    u.plot(x, px, color=blue, lw=2)
    u.plot(x[-1], px.iloc[-1], "o", color=blue, ms=7, mec="#fcfcfb", mew=1.5)
    u.annotate(f"{px.iloc[-1]:,.0f}円", (x[-1], px.iloc[-1]), xytext=(8, -4), textcoords="offset points",
               ha="left", color=ink, fontweight="bold")
    u.set_title("株価（円、月末終値・分割調整済み）", loc="left", color=ink, fontsize=12)
    u.set_ylim(0, 5500)
    u.set_xlim(2007, 2028.5)
    # 棒は決算期（前年4月〜当年3月）の位置に置き、上の株価と時間をそろえる
    for y, v in df["純利益_億円"].items():
        fc = y == FORECAST
        col = blue if v > 0 else red
        l.bar(y - .25, v, width=.82, color="#fcfcfb" if fc else col, edgecolor=col if fc else "none",
              hatch="///" if fc else None, lw=1)
    for y in (2008, 2012, 2018, 2021, 2026, 2027):
        v = df["純利益_億円"][y]
        l.annotate(f"{v:,}" + ("\n(予想)" if y == FORECAST else ""), (y - .25, v), xytext=(0, 4 if v > 0 else -4),
                   textcoords="offset points", ha="center", va="bottom" if v > 0 else "top", fontsize=9, color=ink)
    l.axhline(0, color=sub, lw=.8)
    l.set_ylim(-6000, 16000)
    l.set_title("純利益（億円、3月決算）", loc="left", color=ink, fontsize=12)
    l.set_xticks([y - .25 for y in range(2008, 2028)], [f"{y % 100:02d}/3" for y in range(2008, 2028)])
    for ax in (u, l):
        ax.set_facecolor("#fcfcfb")
        ax.grid(axis="y", color=grid, lw=.8)
        ax.set_axisbelow(True)
        ax.tick_params(colors=sub, length=0, labelsize=9)
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
        for s in ax.spines.values():
            s.set_visible(False)
        for s, _, _ in ERAS[1:]:
            ax.axvline(s + .25, color="#a5a39b", lw=.8, ls=(0, (3, 3)))
    for s, e, n in ERAS:
        u.text((s + e) / 2 + (.25 if s > 2008 else -.25), 5180, n, ha="center", color=sub, fontsize=10)
    fig.suptitle("ソニーグループ（6758） 株価と純利益", x=.07, y=.965, ha="left", fontsize=16, fontweight="bold", color=ink)
    fig.text(.07, .035, "26/3期は金融事業を除く継続事業の利益。金融事業の分離に伴う会計上の損失を含む公表値は −3,269億円。\n"
             "27/3期は会社予想（2026年11月5日）。21/3期からIFRS、それ以前は米国基準。出典: 有価証券報告書ほか、Yahoo Finance",
             fontsize=8, color=sub)
    fig.subplots_adjust(left=.07, right=.98, top=.9, bottom=.11)
    fig.savefig(OUT / "sony_price_profit.png")


if __name__ == "__main__":
    main()
