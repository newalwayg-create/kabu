"""本物のPT・仮想PT（PDFの高配当10銘柄）・ゲームPT・TOPIX を並べて追いかける。

python research/paper_pt/track.py           # 成績
python research/paper_pt/track.py --risk    # ＋過去データで見た分散・シャープ（今の比率のまま持っていた場合）

- 4つ並べた表は、全部のPTがそろっている日（いちばん遅い start）の終値を100にする。
- 「それぞれの開始日から」は、各PTの start からの成績と、同じ日から持った TOPIX を比べる。
  holdings に price（買値）がある銘柄は、開始日の値を買値にする。
- sell_date がある銘柄は、その日から sell_price×株数を現金として数える（売った分）。
- buy_date がある銘柄は、その日の前は buy_price×株数を現金として数える（途中で買った分）。
- 株価は配当込み（Yahoo の調整後終値）。税金は考えない。データが抜けた日は前日の値で埋める。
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

FILES = {"本物のPT": "real_pt.json", "仮想PT(PDF)": "pdf_pt.json", "ゲームPT": "game_pt.json"}
TOPIX = "1306.T"
AN, RF = 245, 0.0075


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def value(pt, P):
    """start からの評価額（現金込み）と、銘柄ごとの開始時の値段.

    途中の売買は現金の出入りとして数える: 買った日に買値×株数の現金が減り、売った日に売値×株数の現金が増える。
    開始時の現金は「途中で現金が足りなくならない最小の額」＋ pt["cash"]（売ったお金で次を買った場合、二重に数えない）。
    """
    start = pt["start"]
    q = pd.Series({h["code"] + ".T": h["qty"] for h in pt["holdings"]})
    px = P[q.index].loc[start:].ffill().copy()
    flow = pd.Series(0.0, index=px.index)  # その日の現金の出入り
    for h in pt["holdings"]:
        t = h["code"] + ".T"
        if h.get("buy_date"):
            d = px.index[px.index >= pd.Timestamp(h["buy_date"])][0]
            px.loc[px.index < d, t] = 0.0
            flow[d] -= h["qty"] * h["buy_price"]
        if h.get("sell_date"):
            d = px.index[px.index >= pd.Timestamp(h["sell_date"])][0]
            px.loc[px.index >= d, t] = 0.0
            flow[d] += h["qty"] * h["sell_price"]
    cum = flow.cumsum()
    cash = cum - min(0.0, cum.min()) + pt.get("cash", 0)
    v = (px * q).sum(axis=1) + cash
    held = [h for h in pt["holdings"] if not h.get("sell_date")]
    entry = pd.Series({h["code"] + ".T": h.get("price") or h.get("buy_price") or P[h["code"] + ".T"].loc[start:].iloc[0] for h in pt["holdings"]})
    base = float(v.iloc[0]) if not pt["holdings"][0].get("price") else float((entry * q).sum() + pt.get("cash", 0))
    last = P[q.index].ffill().iloc[-1]
    return v, base, entry[[h["code"] + ".T" for h in held]], last


def risk(pt, R, last_px):
    q = pd.Series({h["code"] + ".T": h["qty"] for h in pt["holdings"] if not h.get("sell_date")})  # 今持っている銘柄だけ
    w = q * last_px[q.index]; w = w / w.sum()
    X = R[list(q.index)].dropna()
    S = X.cov() * AN
    var = float(w @ S @ w); vol = var ** 0.5
    p = (X * w).sum(axis=1); t = R[TOPIX].reindex(p.index).fillna(0)
    mu = (1 + p).prod() ** (AN / len(p)) - 1
    n = (1 + p).cumprod()
    return {"期間": f"{X.index[0].date()}〜{X.index[-1].date()}", "年率": mu, "分散": var, "ボラ": vol, "シャープ": (mu - RF) / vol,
            "最大下落": float((n / n.cummax() - 1).min()), "β": float(np.cov(p, t)[0, 1] / t.var()),
            "分散効果": float((w * np.sqrt(np.diag(S))).sum() / vol)}


def main():
    pts = {k: load(f) for k, f in FILES.items() if (HERE / f).exists()}
    codes = sorted({h["code"] + ".T" for pt in pts.values() for h in pt["holdings"]} | {TOPIX})
    raw = yf.download(codes, start="2019-06-01", auto_adjust=True, progress=False, group_by="ticker")
    P = pd.DataFrame({t: clean(raw[t]["Close"].dropna()) for t in codes}).sort_index()
    P = P[P.notna().mean(axis=1) >= 0.5].ffill(limit=3)  # 半分以上の銘柄に値がある日を営業日とし、抜けは前日の値で埋める
    common = max(pt["start"] for pt in pts.values())

    vals = {k: value(pt, P) for k, pt in pts.items()}
    tp = P[TOPIX].ffill()
    df = pd.DataFrame({k: v[0].loc[common:] / v[0].loc[common:].iloc[0] * 100 for k, v in vals.items()})
    df["TOPIX"] = tp.loc[common:] / tp.loc[common:].iloc[0] * 100
    df = df.round(2)
    print(f"■ 4つ並べた勝負（{common} 終値＝100）　最新 {df.index[-1].date()}")
    print(df.tail(15).to_string())
    last = df.iloc[-1] - 100
    print("騰落: " + "  ".join(f"{k} {v:+.2f}%" for k, v in last.items()))
    print(f"今の1位: {last.idxmax()}")

    print("\n■ それぞれの開始日から（同じ日から持った TOPIX と比べる）")
    for k, (v, base, entry, lastpx) in vals.items():
        s = pts[k]["start"]
        t0 = tp.loc[s:].iloc[0] if pts[k]["holdings"][0].get("price") is None else tp.loc[:s].iloc[-1]
        r = v.iloc[-1] / base - 1; rt = tp.iloc[-1] / t0 - 1
        print(f"{k}: {s}から {r:+.2%}（評価額 {v.iloc[-1]:,.0f}円、損益 {v.iloc[-1] - base:+,.0f}円）"
              f" ／ TOPIX {rt:+.2%} ／ 差 {(r - rt) * 100:+.2f}ポイント")
        q = {h["code"] + ".T": h for h in pts[k]["holdings"] if not h.get("sell_date")}
        print("   " + "  ".join(f"{h['name']} {lastpx[t] / entry[t] - 1:+.1%}" for t, h in q.items()))

    if "--risk" in sys.argv:
        R = P.pct_change(fill_method=None)
        rows = {}
        for lab, since in [("過去5年", "2021-12-27"), ("直近2年", str((pd.Timestamp(common) - pd.DateOffset(years=2)).date()))]:
            Rx = R.loc[since:]
            for k, pt in pts.items():
                rows[f"{k} {lab}"] = risk(pt, Rx, P.iloc[-1])
            t = Rx[TOPIX].dropna(); mu = (1 + t).prod() ** (AN / len(t)) - 1; n = (1 + t).cumprod()
            rows[f"TOPIX {lab}"] = {"期間": "", "年率": mu, "分散": t.var() * AN, "ボラ": t.std() * AN ** .5,
                                    "シャープ": (mu - RF) / (t.std() * AN ** .5), "最大下落": (n / n.cummax() - 1).min(), "β": 1.0, "分散効果": np.nan}
        out = pd.DataFrame(rows).T
        fmt = {"年率": "{:.1%}", "分散": "{:.4f}", "ボラ": "{:.1%}", "シャープ": "{:.2f}", "最大下落": "{:.1%}", "β": "{:.2f}", "分散効果": "{:.2f}"}
        for c, f in fmt.items():
            out[c] = out[c].map(lambda x, f=f: "—" if pd.isna(x) else f.format(x))
        print("\n■ 過去データで見たリスク（今の比率のまま持っていたと仮定・後知恵あり）")
        print(out.to_string())


if __name__ == "__main__":
    main()
