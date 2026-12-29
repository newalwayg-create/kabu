"""下げているテーマを探す（33業種に入らない「テーマ」版）: python research/theme_dip/scan.py [--update]

テーマは業種をまたいで「同じ材料で一緒に動く銘柄」の集まり。銘柄の一覧は下の THEMES に手で決めた
（正式な分類ではない。足したい・減らしたい時はここを直す）。

テーマごとに、時価総額で重みをつけた株価指数を作り、research/sector_dip/scan.py と同じ物差しで並べる。
- 1年の値幅の中の位置、200日線との位置と向き、1か月・3か月・1年の騰落、RSI、200日線より上の銘柄の割合
- テーマの中の「地味な脇役」: 利回り3%以上・1年の位置50%以下の銘柄を、値動きの小さい順に3つ
- テーマの中で、高配当の基準（output/kabu_sys/your_criteria_candidates.csv）を満たす銘柄
--update で全銘柄の直近1か月の株価を取り直してから計算する。結果は output/kabu_sys/theme_dip.md にも書く。
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kabu_sys.data import load_cached, universe, update_recent  # noqa: E402
from kabu_sys.listing import fetch_listing  # noqa: E402

OUT = ROOT / "output/kabu_sys/theme_dip.md"
CAND = ROOT / "output/kabu_sys/your_criteria_candidates.csv"

THEMES = {
    "電線・光ファイバー": "5803 5801 5802 5805 5821 5816 5817 5809",
    "半導体（製造装置・材料）": "8035 6857 6146 6920 7735 6323 6525 6315 7729 6266 3436 4063",
    "防衛": "7011 7012 7013 5631 6203 7721 6946 6208 7980",
    "原発・電力設備": "6501 6503 6504 6508 6617 7711 6378 1963 6496",
    "造船・舶用": "7003 7014 7018 7022 6018 6016 7011",
    "データセンター（空調・電力）": "1969 1979 1980 6367 3778 6504 1942 1959",
    "宇宙": "7013 6503 9412 186A 5595 290A 6946",
    "インバウンド": "3099 8233 3086 7532 9603 4681 9706 4661 9201 9202",
    "国土強靭化・インフラ": "1414 9621 9755 1914 1871 1882 1884 1801 5233",
    "金利上昇（銀行）": "8306 8316 8411 8308 8309 8331 8354 7186 8714",
    "総合商社": "8058 8031 8001 8002 8053 2768 8015",
    "自動車（円安・輸出）": "7203 7267 7201 7269 6902 7272",
    "ゲーム・エンタメ": "7974 9697 9766 9684 7832 9468",
}


def rsi(s, n=14):
    d = s.diff(); up = d.clip(lower=0).ewm(alpha=1 / n).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / n).mean()
    return 100 - 100 / (1 + up / dn)


def main():
    if "--update" in sys.argv:
        print(update_recent())
    prices = load_cached("prices_v2")
    u = universe()
    mcap = fetch_listing().set_index("コード")["時価総額億"]
    allc = sorted({c for v in THEMES.values() for c in v.split()})
    codes = [c for c in allc if c in prices]
    missing = [c for c in allc if c not in prices]
    C = pd.DataFrame({c: prices[c]["Close"] for c in codes}).sort_index()
    D = pd.DataFrame({c: prices[c]["Dividends"] for c in codes}).reindex(C.index).fillna(0)
    C = C.loc[C.index[-1] - pd.Timedelta(days=3 * 365):]; D = D.loc[C.index]
    C = C[C.notna().mean(axis=1) >= 0.5]; D = D.loc[C.index]
    last = C.index[-1]
    R = C.pct_change(fill_method=None).clip(-0.5, 1.0)
    yld = (D.loc[D.index > last - pd.Timedelta(days=355)].sum() / C.iloc[-1] * 100)  # 1年分（同じ月の配当を2回数えない）
    s = C.iloc[-245:]
    pos = (C.iloc[-1] - s.min()) / (s.max() - s.min()) * 100
    vol = R.iloc[-60:].std() * 245 ** 0.5 * 100
    above = C.iloc[-1] > C.rolling(200).mean().iloc[-1]
    cand = pd.read_csv(CAND, dtype={"コード": str}).set_index("コード") if CAND.exists() else pd.DataFrame()
    nm = lambda c: u.get(c, c) if isinstance(u, dict) else c  # noqa: E731

    rows = []
    for name, v in THEMES.items():
        m = [c for c in v.split() if c in C and C[c].iloc[-245:].notna().sum() > 120]
        if len(m) < 3:
            continue
        w = mcap.reindex(m).fillna(mcap.reindex(m).median())
        r = (R[m].fillna(0) * w).sum(axis=1) / w.sum()
        ix = (1 + r).cumprod(); y1 = ix.iloc[-245:]; p200 = ix.rolling(200).mean()
        quiet = sorted([c for c in m if yld[c] >= 3 and pos[c] <= 50], key=lambda c: vol[c])[:3]
        good = [c for c in m if c in cand.index]
        rows.append({"テーマ": name, "銘柄数": len(m),
                     "1年の位置%": (ix.iloc[-1] - y1.min()) / (y1.max() - y1.min()) * 100,
                     "200日線%": (ix.iloc[-1] / p200.iloc[-1] - 1) * 100,
                     "200日線の向き%": (p200.iloc[-1] / p200.iloc[-120] - 1) * 100,
                     "1か月%": (ix.iloc[-1] / ix.iloc[-21] - 1) * 100, "3か月%": (ix.iloc[-1] / ix.iloc[-63] - 1) * 100,
                     "1年%": (ix.iloc[-1] / ix.iloc[-245] - 1) * 100, "RSI": rsi(ix).iloc[-1],
                     "200日線より上%": above[m].mean() * 100,
                     "地味な脇役": "、".join(f"{nm(c)}({c}) 利回り{yld[c]:.1f}% 位置{pos[c]:.0f}% ボラ{vol[c]:.0f}%" for c in quiet),
                     "高配当の基準を満たす": "、".join(f"{nm(c)}({c}) 位置{pos[c]:.0f}%" for c in good)})
    df = pd.DataFrame(rows).sort_values("1年の位置%")

    def kind(x):
        if x["1年の位置%"] <= 30 and x["200日線の向き%"] > 0:
            return "上昇トレンドの中の押し目"
        if x["1年の位置%"] <= 30:
            return "下げ続けている"
        if x["3か月%"] < -3:
            return "下げ始め"
        if x["1年の位置%"] >= 80:
            return "高値圏"
        return ""
    df["形"] = df.apply(kind, axis=1)
    show = ["テーマ", "形", "1年の位置%", "200日線%", "200日線の向き%", "1か月%", "3か月%", "1年%", "RSI", "200日線より上%"]
    pd.set_option("display.width", 250)
    print(f"基準日 {last.date()}  （1年の位置が低い順）  株価なし: {missing}")
    print(df[show].round(1).to_string(index=False))
    for _, x in df.iterrows():
        print(f"- {x['テーマ']}: 脇役 {x['地味な脇役'] or 'なし'} ／ 基準 {x['高配当の基準を満たす'] or 'なし'}")
    L = [f"# 下げているテーマ（{last.date()} 時点）", "", "テーマごとの時価総額加重の株価指数で計算（銘柄は research/theme_dip/scan.py の THEMES）。1年の位置が低い順。地味な脇役＝利回り3%以上・1年の位置50%以下を値動きの小さい順。", "",
         "| テーマ | 形 | 1年の位置 | 200日線 | 200日線の向き | 1か月 | 3か月 | 1年 | 200日線より上 | 地味な脇役 | 高配当の基準を満たす |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, x in df.iterrows():
        L.append(f"| {x['テーマ']} | {x['形']} | {x['1年の位置%']:.0f}% | {x['200日線%']:+.1f}% | {x['200日線の向き%']:+.1f}% | {x['1か月%']:+.1f}% | {x['3か月%']:+.1f}% | {x['1年%']:+.1f}% | {x['200日線より上%']:.0f}% | {x['地味な脇役']} | {x['高配当の基準を満たす']} |")
    OUT.write_text("\n".join(L), encoding="utf-8")
    print(f"\n書き出し: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
