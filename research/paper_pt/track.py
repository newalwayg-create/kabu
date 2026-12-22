"""仮想PT（PDFの高配当10銘柄）・本物のPT・TOPIX を、同じ日（start）から並べて追いかける。

python research/paper_pt/track.py           # 開始日からの成績
python research/paper_pt/track.py --risk    # ＋過去データで見た分散・シャープ（今の比率のまま持っていた場合）

- 起点は start の終値。本物のPTも取得単価ではなく start の評価額を100とする（同じ土俵で比べるため）。
- 株価は配当込み（Yahoo の調整後終値）。権利落ちで下がった分を配当で取り戻した扱い。税金は考えない。
- --risk の過去成績は「今選んだ銘柄で過去を見る」ので甘く出る（後知恵）。分散・相関の比較に使う。
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "research")); sys.path.insert(0, str(ROOT / "research/frontier"))
from data import clean  # noqa: E402

TOPIX = "1306.T"
AN, RF = 245, 0.0075


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def nav(pt, P, start):
    """start の終値を100とした評価額の推移（現金込み）."""
    q = pd.Series({h["code"] + ".T": h["qty"] for h in pt["holdings"]})
    px = P[q.index].loc[start:].ffill()
    held = (px * q).copy()
    for h in pt["holdings"]:  # 途中で買った銘柄は、買う前は「買う予定の現金」として数える
        if h.get("buy_date"):
            t = h["code"] + ".T"
            before = held.index < pd.Timestamp(h["buy_date"])
            held.loc[before, t] = h["qty"] * h["buy_price"]
            px.loc[before, t] = h["buy_price"]
    v = held.sum(axis=1) + pt.get("cash", 0)
    return v / v.iloc[0] * 100, (px.iloc[-1] / px.iloc[0] - 1)


def risk(pt, R):
    q = {h["code"] + ".T": h["qty"] for h in pt["holdings"]}
    X = R[list(q)].dropna()
    last = X.index[-1]
    w = pd.Series({t: q[t] for t in q})  # 比率は start 時点の金額で
    px0 = {h["code"] + ".T": h.get("price") for h in pt["holdings"]}
    if all(v is not None for v in px0.values()):
        w = w * pd.Series(px0)
    else:
        w = w * PX_LAST[list(q)]
    w = w / w.sum()
    S = X.cov() * AN
    var = float(w @ S @ w); vol = var ** 0.5
    p = (X * w).sum(axis=1); t = R[TOPIX].reindex(p.index)
    mu = (1 + p).prod() ** (AN / len(p)) - 1
    n = (1 + p).cumprod()
    dr = float((w * np.sqrt(np.diag(S))).sum() / vol)
    return {"期間": f"{X.index[0].date()}〜{last.date()}", "年率": mu, "分散": var, "ボラ": vol, "シャープ": (mu - RF) / vol,
            "最大下落": float((n / n.cummax() - 1).min()), "β": float(np.cov(p, t)[0, 1] / t.var()), "分散効果": dr}


def main():
    pdf, real = load("pdf_pt.json"), load("real_pt.json")
    start = pdf["start"]
    codes = sorted({h["code"] + ".T" for pt in (pdf, real) for h in pt["holdings"]} | {TOPIX})
    raw = yf.download(codes, start="2019-06-01", auto_adjust=True, progress=False, group_by="ticker")
    P = pd.DataFrame({t: clean(raw[t]["Close"].dropna()) for t in codes}).sort_index()
    P = P[P.notna().mean(axis=1) >= 0.5].ffill(limit=3)  # 半分以上の銘柄に値がある日を営業日とし、抜けは前日の値で埋める
    global PX_LAST
    PX_LAST = P.iloc[-1]

    a, ra = nav(pdf, P, start)
    b, rb = nav(real, P, start)
    tp = P[TOPIX].loc[start:].ffill()
    c = tp / tp.iloc[0] * 100
    df = pd.DataFrame({"仮想PT(PDF)": a, "本物のPT": b, "TOPIX": c}).round(2)
    print(f"開始 {start} 終値＝100　最新 {df.index[-1].date()}\n")
    print(df.tail(15).to_string())
    last = df.iloc[-1] - 100
    print("\n開始からの騰落: " + "  ".join(f"{k} {v:+.2f}%" for k, v in last.items()))
    lead = last.drop("TOPIX").idxmax()
    print(f"今リードしているのは {lead}（差 {abs(last['仮想PT(PDF)'] - last['本物のPT']):.2f}ポイント）")
    print("\n仮想PTの銘柄別: " + "  ".join(f"{h['name']} {ra[h['code'] + '.T'] * 100:+.1f}%" for h in pdf["holdings"]))
    print("本物のPTの銘柄別: " + "  ".join(f"{h['name']} {rb[h['code'] + '.T'] * 100:+.1f}%" for h in real["holdings"]))

    if "--risk" in sys.argv:
        R = P.pct_change(fill_method=None)
        rows = {}
        for lab, since in [("過去5年", "2021-12-27"), ("直近2年", str((pd.Timestamp(start) - pd.DateOffset(years=2)).date()))]:
            Rx = R.loc[since:]
            rows[f"仮想PT {lab}"] = risk(pdf, Rx)
            rows[f"本物のPT {lab}"] = risk(real, Rx)
            t = Rx[TOPIX].dropna(); mu = (1 + t).prod() ** (AN / len(t)) - 1; n = (1 + t).cumprod()
            rows[f"TOPIX {lab}"] = {"期間": "", "年率": mu, "分散": t.var() * AN, "ボラ": t.std() * AN ** .5,
                                    "シャープ": (mu - RF) / (t.std() * AN ** .5), "最大下落": (n / n.cummax() - 1).min(), "β": 1.0, "分散効果": np.nan}
        out = pd.DataFrame(rows).T
        fmt = {"年率": "{:.1%}", "分散": "{:.4f}", "ボラ": "{:.1%}", "シャープ": "{:.2f}", "最大下落": "{:.1%}", "β": "{:.2f}", "分散効果": "{:.2f}"}
        for k, f in fmt.items():
            out[k] = out[k].map(lambda x, f=f: "—" if pd.isna(x) else f.format(x))
        print("\n過去データで見たリスク（今の比率のまま持っていたと仮定・後知恵あり）")
        print(out.to_string())


if __name__ == "__main__":
    main()
