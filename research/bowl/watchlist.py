"""お椀チェックのウォッチリスト: python research/bowl/watchlist.py [追加するコード:テーマ ...]

research/bowl/watchlist.csv の銘柄を、5つの合図（research/bowl/check.py）で調べ直して、
output/kabu_sys/bowl_watchlist.md に書く。引数でコードを渡すと、リストに足してから調べる（例: 7012:重工）。
押し目の目安として25日線の値段と、25日線からの離れ具合も出す。
チェックが5つそろった銘柄には、さらに3段階の絞り込みをかける（表は4つ以上だけ出す）:
⑥押し目: 25日線から+5%以内（上がりすぎていない）
⑦時間: 決算まで20営業日以上（1か月持てる。決算の5営業日前に売るルールのため）
⑧中身: 利回り3%以上で、直近の年度の営業利益が前の年度以上（営業増益。検証で、減益の銘柄は負けやすかった）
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
FUND = ROOT / "output/kabu_sys/fund_pass_roe8.csv"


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
    df = pd.DataFrame(rows)
    fund = set(pd.read_csv(FUND, dtype={"コード": str})["コード"]) if FUND.exists() else set()
    today = pd.Timestamp(raw.index[-1]).normalize()
    extra = []
    for _, x in df.iterrows():
        if x["数"] < 5:
            extra.append([None, None, None, ""]); continue
        code = x["銘柄"][-5:-1]
        try:
            ed = yf.Ticker(code + ".T").calendar.get("Earnings Date") or []
            ed = pd.Timestamp(ed[0])
            bd = len(pd.bdate_range(today + pd.Timedelta(days=1), ed)) - 1
        except Exception:
            ed, bd = None, None
        e6 = x["25日線から"] <= 5
        e7 = bd is not None and bd >= 20
        try:
            oi = yf.Ticker(code + ".T").income_stmt.loc["Operating Income"].dropna()
            up = oi.iloc[0] >= oi.iloc[1]
        except Exception:
            up = False
        e8 = bool(up) and x["利回り"] >= 3
        extra.append([e6, e7, e8, f"{ed.date()}（{bd}営業日後）" if bd is not None else "不明"])
    df[["⑥", "⑦", "⑧", "決算"]] = pd.DataFrame(extra, index=df.index)
    df["合計"] = df["数"] + df[["⑥", "⑦", "⑧"]].fillna(False).astype(int).sum(axis=1)
    df = df[df["数"] >= 4].sort_values(["合計", "25日線から"], ascending=[False, True])
    last = raw.index[-1].date()
    L = [f"# お椀チェックのウォッチリスト（{last} の終値）", "",
         "①週足の安値が切り上がる ②MACDがゼロより上 ③25日線が上向きでその上 ④75日線が平ら以上 ⑤RSIが50より上。4つ以上で右側に入った、3つで入りかけ。",
         "押し目の目安は25日線。銘柄は配当や財務で選び、この表は「いつ買うか」に使う。", "",
         "⑥押し目（25日線から+5%以内） ⑦決算まで20営業日以上 ⑧利回り3%以上・営業増益。⑥〜⑧は①〜⑤が全部そろった銘柄だけ調べる。3つ以下は出さない。", "",
         "| 銘柄 | テーマ | 終値 | ①〜⑤ | ⑥押し目 | ⑦時間 | ⑧中身 | 合計 | 25日線 | 25日線から | 1年の位置 | 利回り | 決算 | メモ |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    mk = lambda v: "—" if v is None else ("✓" if v else "✗")  # noqa: E731
    for _, x in df.iterrows():
        L.append(f"| {x['銘柄']} | {x['テーマ']} | {x['終値']:,.0f} | {x['数']} | {mk(x['⑥'])} | {mk(x['⑦'])} | {mk(x['⑧'])} | {x['合計']} | "
                 f"{x['25日線']:,.0f} | {x['25日線から']:+.1f}% | {x['1年の位置']:.0f}% | {x['利回り']:.1f}% | {x['決算']} | {x['メモ']} |")
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1:])
