"""親子上場の調査: 全上場銘柄の大株主（上位3社）を Yahoo!ファイナンスから取る.

出力: data/research/oyako/holders.csv（コード, 順位, 株主名, 比率%）
途中で止まっても、取得済みの銘柄は飛ばして続きから取る。
"""
from __future__ import annotations

import csv
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kabu_sys.listing import fetch_listing  # noqa: E402

OUT = ROOT / "data" / "research" / "oyako"
URL = "https://finance.yahoo.co.jp/quote/{code}.T/profile?styl=shareholders"
ROW = re.compile(r"\|(\d)\|([^|]+)\|([\d.]+)\|%\|([\d,]+)\|株")


def parse(html: str) -> list[tuple[int, str, float]]:
    i = html.rfind(">順位<")
    if i < 0:
        return []
    t = re.sub(r"<[^>]+>", "|", html[i:i + 8000])
    t = re.sub(r"\|+", "|", t)
    rows = []
    for rank, name, ratio, _ in ROW.findall(t):
        if "VIP倶楽部" in name:
            continue
        rows.append((int(rank), name.strip(), float(ratio)))
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lst = fetch_listing()
    lst.to_csv(OUT / "listing.csv", index=False)
    path = OUT / "holders.csv"
    done = set()
    if path.exists():
        with path.open() as f:
            done = {r["コード"] for r in csv.DictReader(f) if r["順位"] != "0"}  # 失敗した銘柄は取り直す
    new = not path.exists()
    codes = [c for c in lst["コード"].astype(str) if c not in done]
    print(f"全{len(lst)}銘柄、残り{len(codes)}", flush=True)

    def get(code: str) -> tuple[str, list]:
        ses = requests.Session()
        ses.headers["User-Agent"] = "Mozilla/5.0"
        for _ in range(3):
            try:
                r = ses.get(URL.format(code=code), timeout=20)
                if r.status_code == 200:
                    return code, parse(r.text)
                if r.status_code == 404:
                    break
            except requests.RequestException:
                pass
            time.sleep(3)
        return code, []

    with path.open("a", newline="") as f, ThreadPoolExecutor(2) as ex:
        w = csv.writer(f)
        if new:
            w.writerow(["コード", "順位", "株主名", "比率"])
        for n, (code, rows) in enumerate(ex.map(get, codes)):
            for rank, name, ratio in rows or [(0, "", float("nan"))]:
                w.writerow([code, rank, name, ratio])
            f.flush()
            if n % 200 == 0:
                print(n, code, rows[:1], flush=True)


if __name__ == "__main__":
    main()
