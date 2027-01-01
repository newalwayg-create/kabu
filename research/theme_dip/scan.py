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
    "メガバンク（金利上昇）": "8306 8316 8411 8308 8309",
    "地方銀行（金利上昇・再編）": "8331 8354 7186 8714 8358 8385 5844 8359",
    "証券": "8604 8601 8473 8628 8698 8706",
    "損保・生保": "8766 8725 8630 8750 7181 7157",
    "リース": "8591 8593 8424 8425 8439",
    "総合商社": "8058 8031 8001 8002 8053 2768 8015",
    "自動車（円安・輸出）": "7203 7267 7201 7269 6902 7272",
    "ゲーム・エンタメ": "7974 9697 9766 9684 7832 9468",
    "生成AI・ソフト": "9984 3993 4180 4382 5574 2158",
    "サイバーセキュリティ": "4704 3042 4493 3857 2326 3692",
    "量子コンピュータ": "6702 6701 3687 9432",
    "パワー半導体": "6963 6723 6504 6503 6707",
    "電子部品": "6981 6762 6971 6976 6807 6988",
    "ロボット・FA": "6954 6506 6273 6861 6268 6324",
    "建機・農機": "6301 6305 6395 6432 6326",
    "不動産（再開発）": "8801 8802 8830 3289 8804 3003",
    "海運": "9101 9104 9107 9110 9119",
    "鉄鋼": "5401 5411 5406 5444 5463",
    "原油・資源": "1605 5020 5019 5021 1662",
    "非鉄・金（貴金属）": "5713 5711 5706 5714",
    "電力・ガス": "9501 9502 9503 9506 9508 9531",
    "鉄道": "9020 9022 9021 9005 9007 9001",
    "通信大手": "9432 9433 9434",
    "医薬（大手）": "4502 4568 4519 4503 4523 4578",
    "食品・日用品（値上げ・ディフェンシブ）": "2914 2502 2503 2802 2801 4452",
    "農業・飼料・肥料": "2053 2060 4031 4979 1377 1379",
    "ドラッグストア": "3088 3391 7649 3349 2664 9989",
    "外食": "7550 3197 9861 2702 7581 3563",
    "人材": "6098 2181 2168 4848 2124",
    "円高メリット（輸入小売）": "9843 7453 2670",
    "半導体・電子部品商社": "7537 3156 2760 8154 7567 3132",
    "化粧品": "4911 4927 4922 4919",
    "住宅・ハウスメーカー": "1928 1925 1911 3291 1808",
    "ゼネコン": "1801 1802 1803 1812 1820",
    "電設・通信工事": "1942 1944 1959 1721 1417",
    "物流": "9064 9143 9147 9076 9069",
    "ネット・EC": "4755 4689 3092 2413 4385",
    "アニメ・IP（コンテンツ）": "9468 4816 9605 7832 4751 9602",
    "医療機器": "7741 4543 7733 6869 7747",
    "介護・医療サービス": "2374 6062 4544 3341",
    "再生可能エネルギー": "9519 1407 9517",
    "水素・産業ガス": "4091 4088 6013",
    "水処理": "6370 6368 6013",
    "スポーツ用品": "7936 7309 8022",
    "アパレル": "9983 7606 8227 3591 2685",
    "ホームセンター": "7516 9842 8218 3050",
    "食品スーパー": "8267 3382 3222 9948 8279",
    "紙・パルプ": "3861 3863 3880 3865",
    "化学（総合）": "4005 4188 4183 3407 4042",
    "タイヤ・ゴム": "5108 5101 5110 5105",
    "精密・カメラ・プリンタ": "7751 7731 4902 6724",
    "家電・AV": "6758 6752 6753",
    "郵政グループ": "6178 7182 7181",
    "ITサービス・DX": "4307 9719 3626 2327 4768",
    "レアアース（南鳥島・リサイクル）": "6330 4082 5724 7456 2768 6269 5715",
    "ヨウ素": "4107 1663",
    "ペロブスカイト太陽電池": "4204 4107 1663 4118 6810 1407 7259",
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
        if len(m) < 2:
            continue
        w = mcap.reindex(m).fillna(mcap.reindex(m).median())
        r = (R[m].fillna(0) * w).sum(axis=1) / w.sum()
        ix = (1 + r).cumprod(); y1 = ix.iloc[-245:]; p200 = ix.rolling(200).mean()
        quiet = sorted([c for c in m if yld[c] >= 3 and pos[c] <= 50 and vol[c] < 60], key=lambda c: vol[c])[:3]  # 60%超はデータの飛びの疑い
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
