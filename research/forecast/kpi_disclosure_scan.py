"""決算説明資料を読み、業績を部品から積み上げられる会社（KPIの開示が多い会社）を探す。

使い方: python research/forecast/kpi_disclosure_scan.py PDF保存先 [コード...]
点数は資料に言葉と数字が並んで出てくるかだけを見たもの。中身は必ず資料で確認する。
"""
import csv, html, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

CYBER = "4475 4493 4258 4398 3692 2326 3040 5599 3968 153A 4498 338A 436A 3788".split()
SUBS = "4443 3994 4478 4776 3923 4431 4449 4485 4448 5032 4071 4194 4180 4434 3984 3983 3993 4384 4392 3985 4165 4176 5033 3854 4390 4413 9416 3834 4262 6194 2413 3182 4053".split()
N = r"[^。]{0,40}?[0-9０-９][0-9０-９,，.．]*"
KPI = {
    "数量": rf"(契約(企業|社|件|ユーザ|アカウント)?数|顧客(企業)?数|導入(企業|社)数|課金\S{{0,6}}数|会員数|利用(企業|社)数|技術者数|エンジニア数|在籍\S{{0,5}}数|店舗数){N}",
    "単価": rf"(ARPU|ARPA|ACV|顧客単価|平均単価|契約単価|客単価|技術者単価|1社(当|あ)たり|１社(当|あ)たり){N}",
    "継続売上": rf"(ARR|MRR|ストック(型)?(収益|売上)|リカーリング|サブスクリプション売上){N}",
    "解約・稼働": rf"(解約率|チャーン|[Cc]hurn|継続率|NRR|稼働率|離職率|退職率){N}",
    "費用内訳": rf"(人件費|採用費|広告宣伝費|外注費|通信費|労務費|減価償却費){N}",
}
s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0"


def scan(code, out):
    try:
        h = s.get(f"https://finance.yahoo.co.jp/quote/{code}.T/disclosure", timeout=15).text
        m = re.search(r"<title>(.*?)【", h); name = m.group(1).replace("(株)", "") if m else code
        L = [(html.unescape(re.sub(r"<[^>]+>", "", t)), u) for u, t in re.findall(r'<a[^>]+href="(https://finance-frontend[^"]+?\.pdf)"[^>]*>(.*?)</a>', h, re.S)]
        L = [x for x in L if re.search(r"決算.{0,12}(説明|補足|概要|ハイライト|プレゼン)", x[0]) and not re.search(r"書き起こし|開催|動画|質疑|Q&A|訂正|お知らせ|[A-Za-z]{5,} [A-Za-z]{3,}", x[0])]
        if not L:
            return dict(コード=code, 銘柄=name, 点=None, 資料="説明資料が見つからない")
        t, u = L[0]; f = out / f"{code}.pdf"; f.write_bytes(s.get(u, timeout=40).content)
        subprocess.run(["pdftotext", "-layout", f, f.with_suffix(".txt")], capture_output=True, timeout=40)
        x = re.sub(r"\s+", " ", f.with_suffix(".txt").read_text(errors="ignore"))
        c = {k: len(re.findall(p, x)) for k, p in KPI.items()}
        return dict(コード=code, 銘柄=name, 点=sum(v >= 2 for v in c.values()), **c, 資料=t[:38])
    except Exception as e:  # noqa: BLE001
        return dict(コード=code, 銘柄="", 点=None, 資料=f"失敗 {type(e).__name__}")


def main():
    out = Path(sys.argv[1]); out.mkdir(exist_ok=True, parents=True)
    wl = [r["コード"] for r in csv.DictReader(open("journal/watchlist.csv", encoding="utf-8-sig")) if r["外部判定"] in ("PASS", "条件付き")]
    codes = sys.argv[2:] or list(dict.fromkeys(CYBER + SUBS + wl))
    with ThreadPoolExecutor(8) as ex:
        R = list(ex.map(lambda c: scan(c, out), codes))
    R.sort(key=lambda r: (-(r["点"] if r["点"] is not None else -1), -min(sum(r.get(k, 0) for k in KPI), 999)))
    for r in R:
        print(r["コード"], r["銘柄"][:16], "点", r["点"], *[f"{k}{r.get(k, '-')}" for k in KPI], "*配当" if r["コード"] in wl else "", r["資料"], sep=" | ")


if __name__ == "__main__":
    main()
