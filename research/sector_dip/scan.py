"""下げている業種を探す（東証33業種）: python research/sector_dip/scan.py [--update]

業種ごとに、時価総額で重みをつけた株価指数を作り、次を並べる。
- 1年の値幅の中の位置（0%=1年の安値、100%=高値）、200日線との位置、1か月・3か月・1年の騰落、RSI
- 200日線より上にいる銘柄の割合（業種の中の広がり）
- 利回りの中央値と、その5年平均（今の利回りが5年平均より高い＝利回りで見て割安になってきた）
- 業種の中で、高配当の基準（output/kabu_sys/your_criteria_candidates.csv）を満たして、1年の位置が低い銘柄

--update で全銘柄の直近1か月の株価を取り直してから計算する。結果は output/kabu_sys/sector_dip.md にも書く。
株価は配当を含まない値段の動き。業種の代表は、システムの対象（時価総額50億円以上）の全銘柄。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kabu_sys.data import load_cached, sectors33, universe, update_recent  # noqa: E402
from kabu_sys.listing import fetch_listing  # noqa: E402

OUT = ROOT / "output/kabu_sys/sector_dip.md"
CAND = ROOT / "output/kabu_sys/your_criteria_candidates.csv"


def rsi(s, n=14):
    d = s.diff(); up = d.clip(lower=0).ewm(alpha=1 / n).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / n).mean()
    return 100 - 100 / (1 + up / dn)


def main():
    if "--update" in sys.argv:
        print(update_recent())
    prices = load_cached("prices_v2")
    u = universe(); sec = sectors33()
    mcap = fetch_listing().set_index("コード")["時価総額億"]
    codes = [c for c in u if c in prices and c in sec]
    C = pd.DataFrame({c: prices[c]["Close"] for c in codes}).sort_index()
    D = pd.DataFrame({c: prices[c]["Dividends"] for c in codes}).reindex(C.index).fillna(0)
    C = C.loc[C.index[-1] - pd.Timedelta(days=6 * 365):]; D = D.loc[C.index]
    C = C[C.notna().mean(axis=1) >= 0.5]; D = D.loc[C.index]
    last = C.index[-1]
    R = C.pct_change(fill_method=None).clip(-0.5, 1.0)  # 分割などの飛びを抑える
    ttm = D.rolling(245, min_periods=200).sum()
    Y = (ttm / C * 100).where(ttm > 0)
    s = C.iloc[-245:]
    pos = (C.iloc[-1] - s.min()) / (s.max() - s.min()) * 100
    above = C.iloc[-1] > C.rolling(200).mean().iloc[-1]
    cand = pd.read_csv(CAND, dtype={"コード": str}).set_index("コード") if CAND.exists() else pd.DataFrame()

    rows = []
    for name in sorted(set(sec[c] for c in codes)):
        m = [c for c in codes if sec[c] == name and C[c].iloc[-245:].notna().sum() > 200]
        if len(m) < 3:
            continue
        w = mcap.reindex(m).fillna(0)
        r = (R[m].fillna(0) * w).sum(axis=1) / w.sum()
        ix = (1 + r).cumprod()
        y1 = ix.iloc[-245:]
        p200 = ix.rolling(200).mean()
        yy = Y[m].iloc[-1].median(); y5 = Y[m].iloc[-1225:].median(axis=1).mean()
        good = [c for c in m if c in cand.index]
        picks = sorted(good, key=lambda c: pos.get(c, 999))[:3]
        rows.append({"業種": name, "銘柄数": len(m),
                     "1年の位置%": (ix.iloc[-1] - y1.min()) / (y1.max() - y1.min()) * 100,
                     "200日線%": (ix.iloc[-1] / p200.iloc[-1] - 1) * 100,
                     "200日線の向き%": (p200.iloc[-1] / p200.iloc[-120] - 1) * 100,
                     "1か月%": (ix.iloc[-1] / ix.iloc[-21] - 1) * 100, "3か月%": (ix.iloc[-1] / ix.iloc[-63] - 1) * 100,
                     "1年%": (ix.iloc[-1] / ix.iloc[-245] - 1) * 100, "RSI": rsi(ix).iloc[-1],
                     "200日線より上の銘柄%": above[m].mean() * 100,
                     "利回り中央値%": yy, "利回り5年平均%": y5, "利回り差": yy - y5,
                     "候補": "、".join(f"{u[c]}({c}) 位置{pos[c]:.0f}%" for c in picks)})
    df = pd.DataFrame(rows).sort_values("1年の位置%")
    show = ["業種", "1年の位置%", "200日線%", "200日線の向き%", "1か月%", "3か月%", "1年%", "RSI", "200日線より上の銘柄%", "利回り中央値%", "利回り5年平均%"]
    pd.set_option("display.width", 250)
    print(f"基準日 {last.date()}  （1年の位置が低い順）")
    print(df[show].round(1).to_string(index=False))

    def kind(x):
        if x["1年の位置%"] <= 30 and x["200日線の向き%"] > 0:
            return "上昇トレンドの中の押し目"
        if x["1年の位置%"] <= 30:
            return "下げ続けている"
        if x["3か月%"] < -3:
            return "下げ始め"
        return ""
    df["形"] = df.apply(kind, axis=1)
    L = [f"# 下げている業種（{last.date()} 時点）", "", "業種ごとの時価総額加重の株価指数で計算。1年の位置が低い順。利回り差＝今の利回りの中央値−5年平均（プラスなら利回りで見て割安になってきた）。", "",
         "| 業種 | 形 | 1年の位置 | 200日線 | 1か月 | 3か月 | 1年 | 200日線より上の銘柄 | 利回り（今／5年平均） | 高配当の基準を満たす候補（1年の位置が低い順） |", "|---|---|---|---|---|---|---|---|---|---|"]
    for _, x in df.iterrows():
        L.append(f"| {x['業種']} | {x['形']} | {x['1年の位置%']:.0f}% | {x['200日線%']:+.1f}% | {x['1か月%']:+.1f}% | {x['3か月%']:+.1f}% | {x['1年%']:+.1f}% | {x['200日線より上の銘柄%']:.0f}% | {x['利回り中央値%']:.1f}%／{x['利回り5年平均%']:.1f}% | {x['候補']} |")
    OUT.write_text("\n".join(L), encoding="utf-8")
    print(f"\n書き出し: {OUT.relative_to(ROOT)}")
    print(df[["業種", "形", "利回り差", "候補"]].head(12).to_string(index=False))


if __name__ == "__main__":
    main()
