"""お椀チェックのウォッチリスト: python research/bowl/watchlist.py [追加するコード:テーマ ...]

research/bowl/watchlist.csv の銘柄を、5つの合図（research/bowl/check.py）で調べ直して、
output/kabu_sys/bowl_watchlist.md に書く。引数でコードを渡すと、リストに足してから調べる（例: 7012:重工）。
押し目の目安として25日線の値段と、25日線からの離れ具合も出す。
"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from check import checks, verdict  # noqa: E402

LIST = Path(__file__).parent / "watchlist.csv"
OUT = ROOT / "output/kabu_sys/bowl_watchlist.md"


def main(add):
    wl = pd.read_csv(LIST, dtype=str).fillna("")
    for a in add:
        c, _, th = a.partition(":")
        if c not in set(wl.code):
            wl = pd.concat([wl, pd.DataFrame([{"code": c, "テーマ": th, "メモ": ""}])], ignore_index=True)
    wl.to_csv(LIST, index=False)
    try:
        from kabu_sys.data import universe
        names = universe()
    except Exception:
        names = {}
    raw = yf.download([c + ".T" for c in wl.code], period="1y", auto_adjust=False, actions=True, progress=False, group_by="ticker")
    rows = []
    for _, r in wl.iterrows():
        try:
            d = raw[r.code + ".T"].dropna(subset=["Close"])
        except KeyError:
            continue
        s = d["Close"]
        if len(s) < 100:
            continue
        k = checks(s); x = s.iloc[-1]; m25 = s.rolling(25).mean().iloc[-1]
        dv = d["Dividends"]; dv = dv[dv.index > s.index[-1] - pd.Timedelta(days=355)].sum()
        rows.append({"銘柄": f"{names.get(r.code, r.code)}({r.code})", "テーマ": r["テーマ"], "終値": x, "k": k, "数": sum(k),
                     "判定": verdict(sum(k)), "25日線": m25, "25日線から": (x / m25 - 1) * 100,
                     "1年の位置": (x - s.min()) / (s.max() - s.min()) * 100, "1か月": (x / s.iloc[-21] - 1) * 100,
                     "利回り": dv / x * 100, "メモ": r["メモ"]})
    df = pd.DataFrame(rows).sort_values(["数", "1年の位置"], ascending=[False, True])
    last = raw.index[-1].date()
    L = [f"# お椀チェックのウォッチリスト（{last} の終値）", "",
         "①週足の安値が切り上がる ②MACDがゼロより上 ③25日線が上向きでその上 ④75日線が平ら以上 ⑤RSIが50より上。4つ以上で右側に入った、3つで入りかけ。",
         "押し目の目安は25日線。銘柄は配当や財務で選び、この表は「いつ買うか」に使う。", "",
         "| 銘柄 | テーマ | 終値 | ① | ② | ③ | ④ | ⑤ | 数 | 判定 | 25日線（押し目の目安） | 25日線から | 1年の位置 | 1か月 | 利回り | メモ |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, x in df.iterrows():
        L.append(f"| {x['銘柄']} | {x['テーマ']} | {x['終値']:,.0f} | " + " | ".join("✓" if v else "✗" for v in x["k"]) +
                 f" | {x['数']} | {x['判定']} | {x['25日線']:,.0f} | {x['25日線から']:+.1f}% | {x['1年の位置']:.0f}% | {x['1か月']:+.0f}% | {x['利回り']:.1f}% | {x['メモ']} |")
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1:])
