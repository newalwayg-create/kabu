"""外部の配当株スクリーニング（人の目で決算短信まで確認したリスト）を取り込む.

    python -m kabu_sys watch import 配当株スクリーニング改訂版_Excel.xlsx

PASS / Conditional のシートを journal/watchlist.csv に保存する。screen の候補表に「外部判定」として表示し、
コア（長期保有）は「外部PASS かつ このシステムのファンダ合格」を最優先にする。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .config import ROOT

WATCH = ROOT / "journal" / "watchlist.csv"
SHEETS = {"PASS": "PASS", "Conditional": "条件付き"}


def import_xlsx(path: str | Path) -> pd.DataFrame:
    rows = []
    for sheet, label in SHEETS.items():
        raw = pd.read_excel(path, sheet_name=sheet, header=None)
        hdr = raw.index[raw.iloc[:, 0].astype(str).str.strip() == "順位"][0]
        df = raw.iloc[hdr + 1:].copy()
        df.columns = [str(c).split("\n")[0].strip() for c in raw.iloc[hdr]]
        df = df[df["コード"].notna()]
        for _, r in df.iterrows():
            rows.append({"コード": str(r["コード"]).strip(), "銘柄": r.get("銘柄名", ""), "外部判定": label,
                         "外部利回り%": r.get("配当利回り（%）"), "配当履歴": r.get("配当履歴（調整後）", ""),
                         "理由": r.get("不合格理由／条件付き理由", "") if label != "PASS" else ""})
    out = pd.DataFrame(rows).drop_duplicates("コード")
    head = str(pd.read_excel(path, sheet_name="PASS", header=None).iat[1, 0])
    out["基準"] = head[:40]
    WATCH.parent.mkdir(exist_ok=True)
    out.to_csv(WATCH, index=False, encoding="utf-8-sig")
    return out


def load_watch() -> dict:
    """コード → 外部判定（PASS / 条件付き）. リストがなければ空."""
    if not WATCH.exists():
        return {}
    df = pd.read_csv(WATCH, dtype={"コード": str})
    return dict(zip(df["コード"], df["外部判定"]))
