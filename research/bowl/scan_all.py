"""全銘柄からお椀型（①〜⑤が全部そろう）を探す: python research/bowl/scan_all.py

キャッシュの株価（data.load_cached("prices_v2")）を使う。条件:
①〜⑤が全部そろう、⑥25日線から+5%以内、利回り3%以上、売買代金（20日平均）2,000万円以上。
残った銘柄について、⑦決算まで20営業日以上・⑧営業増益を yfinance で調べる。
値動き（60日・年率）の小さい順に出す。
"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from check import checks  # noqa: E402
from kabu_sys.data import load_cached, universe, sectors33  # noqa: E402


def main():
    prices = load_cached("prices_v2"); u = universe(); sec = sectors33()
    rows = []
    for c, d in prices.items():
        if c == "_none" or c not in u:
            continue
        d = d.iloc[-260:].dropna(subset=["Close"])
        if len(d) < 200:
            continue
        s = d["Close"]
        if s.pct_change().abs().iloc[-120:].max() > 0.4:  # データの飛び
            continue
        k = checks(s)
        if sum(k) < 5:
            continue
        x = s.iloc[-1]; m25 = s.rolling(25).mean().iloc[-1]; dev = (x / m25 - 1) * 100
        dv = d["Dividends"][d.index > s.index[-1] - pd.Timedelta(days=355)].sum(); y = dv / x * 100
        tv = (d["Close"] * d["Volume"]).iloc[-20:].mean() / 1e4
        if dev > 5 or y < 3 or tv < 2000:
            continue
        s1 = s.iloc[-245:]
        rows.append({"code": c, "銘柄": u[c], "業種": sec.get(c, ""), "終値": x, "25日線": m25, "25日線から": dev,
                     "1年の位置": (x - s1.min()) / (s1.max() - s1.min()) * 100, "利回り": y,
                     "値動き": s.pct_change().iloc[-60:].std() * 245 ** 0.5 * 100, "売買代金万": tv})
    df = pd.DataFrame(rows).sort_values("値動き")
    today = pd.Timestamp(max(v.index[-1] for k, v in prices.items() if k != "_none"))
    e7, e8, ed_s = [], [], []
    for c in df.code:
        t = yf.Ticker(c + ".T")
        try:
            ed = pd.Timestamp(t.calendar.get("Earnings Date")[0]); bd = len(pd.bdate_range(today + pd.Timedelta(days=1), ed)) - 1
            e7.append(bd >= 20); ed_s.append(f"{ed:%m/%d}")
        except Exception:
            e7.append(None); ed_s.append("不明")
        try:
            oi = t.income_stmt.loc["Operating Income"].dropna(); e8.append(bool(oi.iloc[0] >= oi.iloc[1]))
        except Exception:
            e8.append(None)
    df["⑦時間"] = e7; df["⑧増益"] = e8; df["決算"] = ed_s
    df.to_csv(ROOT / "output/kabu_sys/bowl_all.csv", index=False, encoding="utf-8-sig")
    print(f"基準日 {today.date()}  該当 {len(df)} 銘柄")
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
    print(df.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
