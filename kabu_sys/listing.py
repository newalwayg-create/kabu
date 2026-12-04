"""東証の全銘柄一覧（33業種・市場区分・時価総額・特色）を Yahoo!ファイナンス(日本)の業種別一覧から作る.

JPX の一覧(data_j.xls)と同じ33業種区分。特色の文章はテーマ株の判定にも使う。
"""
from __future__ import annotations

import json
import re
import time

import pandas as pd
import requests

from .data import load_cached, save_cached

BASE = "https://finance.yahoo.co.jp/search/qi/?ids={ids}&page={page}"
SECTOR33 = {
    "0050": "水産・農林業", "1050": "鉱業", "2050": "建設業", "3050": "食料品", "3100": "繊維製品",
    "3150": "パルプ・紙", "3200": "化学", "3250": "医薬品", "3300": "石油・石炭製品", "3350": "ゴム製品",
    "3400": "ガラス・土石製品", "3450": "鉄鋼", "3500": "非鉄金属", "3550": "金属製品", "3600": "機械",
    "3650": "電気機器", "3700": "輸送用機器", "3750": "精密機器", "3800": "その他製品", "4050": "電気・ガス業",
    "5050": "陸運業", "5100": "海運業", "5150": "空運業", "5200": "倉庫・運輸関連業", "5250": "情報・通信",
    "6050": "卸売業", "6100": "小売業", "7050": "銀行業", "7100": "証券業", "7150": "保険業",
    "7200": "その他金融業", "8050": "不動産業", "9050": "サービス業",
}
FINANCIAL_SECTORS = {"銀行業", "証券業", "保険業", "その他金融業"}


def _state(html: str) -> dict:
    m = re.search(r"window.__PRELOADED_STATE__\s*=\s*(\{.*?\})\s*</script>", html, re.S)
    return json.loads(m.group(1)) if m else {}


def _num(s) -> float:
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return float("nan")


def fetch_listing(refresh: bool = False) -> pd.DataFrame:
    df = None if refresh else load_cached("listing")
    if df is not None:
        return df
    rows = []
    ses = requests.Session()
    ses.headers["User-Agent"] = "Mozilla/5.0"
    for ids, sec in SECTOR33.items():
        page = 1
        while True:
            for _ in range(3):
                try:
                    r = ses.get(BASE.format(ids=ids, page=page), timeout=20)
                    if r.status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(3)
            items = _state(r.text).get("mainSearchList", {}).get("results", [])
            if not items:
                break
            for it in items:
                rows.append({"コード": it["code"], "銘柄": it["name"].replace("(株)", ""), "市場": it["marketName"],
                             "業種33": sec, "時価総額億": _num((it.get("totalPrice") or {}).get("value")) / 100,
                             "特色": it.get("comment") or ""})
            page += 1
            time.sleep(0.4)
    df = pd.DataFrame(rows).drop_duplicates("コード")
    save_cached("listing", df)
    return df
