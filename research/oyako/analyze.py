"""親子上場の一覧を作る.

1. fetch.py で取った大株主上位3社のうち、上場会社（自社以外）で比率が最大のものを「親」とみなす
2. 子と親の指標（PBR・PER・配当利回り・ROE・自己資本比率）を Yahoo!ファイナンスから取る
3. TOB（完全子会社化）の起きやすさの目安を並べる

出力: data/research/oyako/pairs.csv, output/oyako/report.md
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "research" / "oyako"
OUT = ROOT / "output" / "oyako"
QUOTE = "https://finance.yahoo.co.jp/quote/{code}.T"

# 大株主名が上場会社名と違う表記・中間持株会社のもの（株主名 → 親のコード）。null は同名の別会社（上場会社ではない）
ALIAS: dict[str, str] = json.loads((Path(__file__).parent / "alias.json").read_text())


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s))
    for w in ["株式会社", "(株)", "(株)", "㈱", " ", "　", "・", "･"]:
        s = s.replace(w, "")
    s = s.replace("ホールディングス", "HD").replace("グループ本社", "")
    return s.upper()


def find_parents(lst: pd.DataFrame, hold: pd.DataFrame) -> pd.DataFrame:
    name2code = {}
    for c, n in zip(lst["コード"].astype(str), lst["銘柄"]):
        name2code.setdefault(norm(n), c)
    hold = hold[hold["順位"] > 0].copy()
    hold["コード"] = hold["コード"].astype(str)
    hold["親コード"] = hold["株主名"].map(lambda n: ALIAS[n] if n in ALIAS else name2code.get(norm(n)))
    hold = hold[hold["親コード"].notna() & (hold["親コード"] != hold["コード"])]
    best = hold.sort_values("比率", ascending=False).drop_duplicates("コード")
    return best.rename(columns={"株主名": "親(株主名)", "比率": "親の比率"})


def metrics(code: str, ses: requests.Session) -> dict:
    for _ in range(3):
        try:
            r = ses.get(QUOTE.format(code=code), timeout=20)
            if r.status_code == 200:
                break
        except requests.RequestException:
            pass
        time.sleep(3)
    else:
        return {}
    h = r.text.replace('\\"', '"')
    out = {}
    for name, sub, val in re.findall(r'"(?:name|title|label)":"([^"]{1,12})","subText":"([^"]*)","value":"([^"]*)"', h):
        if "過去" in sub or name in out:
            continue
        try:
            out[name] = float(val.replace(",", ""))
        except ValueError:
            pass
    return out


def fetch_metrics(codes: list[str]) -> pd.DataFrame:
    path = DATA / "metrics.csv"
    old = pd.read_csv(path, dtype={"コード": str}) if path.exists() else pd.DataFrame(columns=["コード"])
    todo = [c for c in codes if c not in set(old["コード"])]
    ses = requests.Session()
    ses.headers["User-Agent"] = "Mozilla/5.0"
    rows = []
    for i, c in enumerate(todo):
        rows.append({"コード": c, **metrics(c, ses)})
        time.sleep(0.3)
        if i % 100 == 0:
            print("指標", i, len(todo), flush=True)
    df = pd.concat([old, pd.DataFrame(rows)], ignore_index=True)
    df.to_csv(path, index=False)
    return df


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lst = pd.read_csv(DATA / "listing.csv", dtype={"コード": str})
    hold = pd.read_csv(DATA / "holders.csv", dtype={"コード": str})
    par = find_parents(lst, hold)
    par = par[par["親の比率"] >= 20]
    info = lst.set_index("コード")
    df = par.merge(lst.rename(columns={"銘柄": "子"}), on="コード")
    df["親"] = df["親コード"].map(info["銘柄"])
    df["親の時価総額億"] = df["親コード"].map(info["時価総額億"])
    m = fetch_metrics(sorted(set(df["コード"]) | set(df["親コード"]))).set_index("コード")
    for col in ["PBR", "PER", "配当利回り", "ROE", "自己資本比率"]:
        df[col] = df["コード"].map(m[col]) if col in m else np.nan
    df["親PBR"] = df["親コード"].map(m["PBR"])
    # 親が残りを買い取るのに要る金額（プレミアム0%）と、親の時価総額に対する割合
    df["少数株主分億"] = df["時価総額億"] * (1 - df["親の比率"] / 100)
    df["買取負担%"] = df["少数株主分億"] / df["親の時価総額億"] * 100
    df["区分"] = np.where(df["親の比率"] >= 50, "子会社(50%以上)", "持分法級(20〜50%)")
    cols = ["コード", "子", "市場", "業種33", "時価総額億", "親コード", "親", "親(株主名)", "親の比率", "区分",
            "PBR", "PER", "配当利回り", "ROE", "自己資本比率", "親PBR", "親の時価総額億", "少数株主分億", "買取負担%"]
    df = df[cols].sort_values(["区分", "親の比率"], ascending=[False, False])
    df.to_csv(DATA / "pairs.csv", index=False)
    df.to_csv(OUT / "pairs.csv", index=False, encoding="utf-8-sig")
    # 確認用: 50%以上を持つのに上場会社と判定できなかった株主
    unk = hold[(hold["順位"] == 1) & (hold["比率"] >= 40)]
    unk = unk[~unk["コード"].astype(str).isin(df["コード"])]
    unk.merge(lst[["コード", "銘柄"]], on="コード").to_csv(DATA / "unmatched_big.csv", index=False)
    print(df["区分"].value_counts())


if __name__ == "__main__":
    main()
