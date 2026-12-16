"""親子上場のレポート: 一覧・TOB発表済み・TOB候補の目安スコア.

スコアは「親が残りを買い取りやすいか」を数えただけの目安で、過去のデータで検証したものではない。
  親の比率   50%以上 +2 / 40〜50% +1（40%以上は東証が少数株主保護の開示を義務化した水準）
  子のPBR    1倍未満 +2 / 1〜1.5倍 +1（安く買える・PBR1倍割れの是正圧力）
  買取負担   少数株主分の時価総額が親の時価総額の5%未満 +2 / 15%未満 +1
  親PBR>子PBR  +1（親の株の方が割高＝買う側に回りやすい）

売却スコア（親が子会社ごと他社に売る型。スバル興業→前田道路、インテリジェント ウェイブ→TIS）も
目安として出す。各 +1、0〜5点。
  業種33が親と違う / 特色の文章が親と重ならない（2文字の重なり 5%未満）= 親の本業から遠い
  子のPBR 2倍以上 = 親に売却益が出る
  子の時価総額が親の10%未満 = 親から見て小さい
  親のPBR 1倍未満 か ROE 8%未満 = 資本効率の改善を迫られている
上の2件で当てはめると インテリジェント ウェイブ 5点、スバル興業 3点（東宝は ROE・PBR が高い）。
件数が2件しかないので検証ではない。
"""
from __future__ import annotations

from pathlib import Path

import re

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "research" / "oyako"
OUT = ROOT / "output" / "oyako"


def load() -> pd.DataFrame:
    d = pd.read_csv(DATA / "pairs.csv", dtype={"コード": str, "親コード": str})
    p = pd.read_csv(DATA / "prices.csv", dtype={"コード": str})
    d = d.merge(p, on="コード", how="left")
    d = d[d["親の比率"] < 99.9]  # 上場前の株主構成のまま（クラサスケミカル等）は除く
    d["TOB発表済み?"] = d["TOB発表済み?"].fillna(False).astype(bool)
    d["急騰要確認"] = ~d["TOB発表済み?"] & ((d["騰落1か月%"] >= 25) | (d["最大日次上昇60日%"] >= 20))
    s = np.where(d["親の比率"] >= 50, 2, np.where(d["親の比率"] >= 40, 1, 0))
    s = s + np.where(d["PBR"] < 1, 2, np.where(d["PBR"] < 1.5, 1, 0))
    s = s + np.where(d["買取負担%"] < 5, 2, np.where(d["買取負担%"] < 15, 1, 0))
    s = s + (d["親PBR"] > d["PBR"]).astype(int)
    d["スコア"] = s
    return add_sell_score(d)


def _bigrams(text: str, names: list[str]) -> set[str]:
    t = str(text).replace("【特色】", "")
    for n in names:
        t = t.replace(n, "")
    t = re.sub(r"[、。・（）()\s]|傘下|系|子会社|親会社|主力|首位|大手|国内|事業|展開|手がけ|強み|も|が|の|を|に|で|と|は", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def add_sell_score(d: pd.DataFrame) -> pd.DataFrame:
    lst = pd.read_csv(DATA / "listing.csv", dtype={"コード": str}).set_index("コード")
    met = pd.read_csv(DATA / "metrics.csv", dtype={"コード": str}).set_index("コード")
    sim = []
    for r in d.itertuples():
        names = [r.子, r.親, getattr(r, "_8")]  # 親(株主名)
        a = _bigrams(lst["特色"].get(r.コード, ""), names)
        b = _bigrams(lst["特色"].get(r.親コード, ""), names)
        sim.append(len(a & b) / max(1, len(a | b)))
    d["特色の重なり"] = sim
    d["親業種"] = d["親コード"].map(lst["業種33"])
    d["親ROE"] = d["親コード"].map(met["ROE"])
    d["子/親規模%"] = d["時価総額億"] / d["親の時価総額億"] * 100
    d["売却スコア"] = (
        (d["業種33"] != d["親業種"]).astype(int)
        + (d["特色の重なり"] < 0.05).astype(int)
        + (d["PBR"] >= 2).astype(int)
        + (d["子/親規模%"] < 10).astype(int)
        + ((d["親PBR"] < 1) | (d["親ROE"] < 8)).astype(int)
    )
    return d


def md(df: pd.DataFrame, cols: list[str]) -> str:
    x = df[cols].copy()
    for c in x.columns:
        if x[c].dtype.kind == "f":
            x[c] = x[c].map(lambda v: "" if pd.isna(v) else f"{v:,.1f}")
    return x.to_markdown(index=False)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    d = load()
    d.to_csv(OUT / "pairs.csv", index=False, encoding="utf-8-sig")
    sub = d[d["親の比率"] >= 50]
    tob = d[d["TOB発表済み?"]].sort_values("親の比率", ascending=False)
    hot = d[d["急騰要確認"]].sort_values("騰落1か月%", ascending=False)
    cand = d[(d["親の比率"] >= 40) & ~d["TOB発表済み?"] & ~d["急騰要確認"]]
    cand = cand.sort_values(["スコア", "PBR"], ascending=[False, True])
    byparent = d[d["親の比率"] >= 40].groupby("親").agg(子の数=("子", "size"), 子=("子", lambda s: "、".join(s)))
    byparent = byparent.sort_values("子の数", ascending=False).head(15).reset_index()

    base = ["コード", "子", "市場", "親", "親の比率", "PBR", "PER", "配当利回り", "時価総額億", "買取負担%"]
    lines = [
        "# 親子上場の一覧と TOB 候補（2026-12-16 時点）",
        "",
        "Yahoo!ファイナンスの大株主（上位3社）から、上場会社が20%以上を持つ銘柄を抜き出したもの。",
        "中間持株会社（JFEスチール→JFE HD、NTTドコモ→NTT など）は `alias.json` で親につないだ。",
        f"大株主が取れた 3,691 社（全3,815社）のうち、親が50%以上: **{len(sub)} 社**、40〜50%: {((d['親の比率'] >= 40) & (d['親の比率'] < 50)).sum()} 社、"
        f"20〜40%: {(d['親の比率'] < 40).sum()} 社。",
        "",
        "注意: 大株主は直近の有報・四半期時点のもの。海外の親（ロシュ→中外製薬、オラクル→日本オラクル、"
        "グレンジャー→MonotaRO など）は含めていない。",
        "",
        "## 1. 値動きがTOB型の銘柄（急騰→横ばい）",
        "TOB価格に張り付いた形。報道で確認できたのは スバル興業（前田道路が1株7,824円でTOB、12/10発表）、"
        "森組（旭化成ホームズ）、リソー教育グループ（ヒューリック）、データホライゾン（監理銘柄）。"
        "残りは決算での急騰後に落ち着いただけの可能性もあるので適時開示で確認。発表済みなら上値はTOB価格まで。",
        "",
        md(tob, ["コード", "子", "親", "親の比率", "騰落1か月%", "最大日次上昇60日%"]),
        "",
        "## 2. 直近で急騰（TOB・売却・提携の発表がないか要確認）",
        "",
        md(hot, ["コード", "子", "親", "親の比率", "騰落1か月%", "最大日次上昇60日%", "PBR"]),
        "",
        "## 3. TOB候補の目安スコア（親40%以上、発表済み・急騰を除く）",
        "スコアの付け方は `report.py` の先頭。過去データでの検証はしていない目安。",
        "",
        md(cand.head(40), base + ["親PBR", "スコア", "騰落6か月%"]),
        "",
        "## 3b. 売られる側の目安スコア（親40%以上、発表済み・急騰を除く）",
        "親が子会社ごと他社に売る型（スバル興業→前田道路、インテリジェント ウェイブ→TIS）。"
        "スコアの付け方は `report.py` の先頭。インテリジェント ウェイブは発表前の数字で5点、スバル興業は3点。",
        "",
        md(cand.sort_values(["売却スコア", "PBR"], ascending=[False, False]).head(40),
           ["コード", "子", "業種33", "親", "親業種", "親の比率", "PBR", "親PBR", "親ROE", "子/親規模%", "時価総額億", "売却スコア", "スコア"]),
        "",
        "## 4. 上場子会社（40%以上）の多い親",
        "",
        byparent.to_markdown(index=False),
        "",
        "## 5. 親が50%以上の上場子会社 全件",
        "",
        md(sub.sort_values("親の比率", ascending=False), base),
        "",
    ]
    (OUT / "report.md").write_text("\n".join(lines))
    print(f"50%以上 {len(sub)} / 発表済み {len(tob)} / 急騰 {len(hot)} / 候補 {len(cand)}")
    print(md(cand.head(25), ["コード", "子", "親", "親の比率", "PBR", "買取負担%", "親PBR", "スコア", "配当利回り", "騰落6か月%"]))


if __name__ == "__main__":
    main()
