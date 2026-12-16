"""子会社の日足（1年）を Yahoo の chart API から取り、騰落率と「TOB発表済みらしさ」を出す.

TOB発表済みの判定: 直近60営業日のどこかで1日 +12%以上上げ、その後の終値の振れ幅が
小さい（直近3営業日の高値/安値が 1% 以内）。TOB価格に張り付いた値動きの特徴。
当てはまらなくても、急騰した銘柄は「要確認」として残す（発表直後・対抗TOB・噂など）。
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "research" / "oyako"
URL = "https://query2.finance.yahoo.com/v8/finance/chart/{code}.T?range=1y&interval=1d"


def closes(code: str, ses: requests.Session) -> pd.Series:
    for _ in range(3):
        try:
            r = ses.get(URL.format(code=code), timeout=20)
            if r.status_code == 200:
                d = r.json()["chart"]["result"][0]
                c = pd.Series(d["indicators"]["quote"][0]["close"], index=pd.to_datetime(d["timestamp"], unit="s"))
                return c.dropna()
        except (requests.RequestException, KeyError, TypeError, ValueError):
            pass
        time.sleep(2)
    return pd.Series(dtype=float)


def stats(c: pd.Series) -> dict:
    if len(c) < 30:
        return {}
    r = c.pct_change()
    last60 = r.iloc[-60:]
    jump = last60.max()
    after = c.iloc[-3:]
    flat = after.max() / after.min() - 1
    return {
        "騰落1か月%": (c.iloc[-1] / c.iloc[-21] - 1) * 100,
        "騰落6か月%": (c.iloc[-1] / c.iloc[-min(126, len(c))] - 1) * 100,
        "騰落1年%": (c.iloc[-1] / c.iloc[0] - 1) * 100,
        "最大日次上昇60日%": jump * 100,
        "TOB発表済み?": bool(jump >= 0.12 and flat <= 0.01 and last60.idxmax() <= after.index[0]),
    }


def main() -> None:
    pairs = pd.read_csv(DATA / "pairs.csv", dtype={"コード": str})
    ses = requests.Session()
    ses.headers["User-Agent"] = "Mozilla/5.0"
    rows = []
    for i, code in enumerate(pairs["コード"]):
        rows.append({"コード": code, **stats(closes(code, ses))})
        time.sleep(0.2)
    pd.DataFrame(rows).to_csv(DATA / "prices.csv", index=False)
    print(pd.DataFrame(rows)["TOB発表済み?"].value_counts())


if __name__ == "__main__":
    main()
