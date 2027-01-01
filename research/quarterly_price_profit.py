"""四半期EPSと株価の関係を大型株で検証する（quarterly_fetch.py の後に実行）。

q = 決算対象の四半期（3,6,9,12月末にそろえる）。TTM = 直近4四半期のEPS合計。
P[q] = 四半期末の株価。利益の増減は ΔTTM / 期首株価 で測る（赤字をまたいでも計算できる）。
"""
from pathlib import Path

import numpy as np
import pandas as pd

from fetch_universe import UNIVERSE

D = Path(__file__).resolve().parents[1] / "data" / "research" / "q"
OUT = Path(__file__).resolve().parents[1] / "output"


def daily():
    """日次終値。1日で3倍超・3割未満の段差（分割の未調整、JALの再上場）より前は使わない。"""
    px = pd.read_pickle(D / "close.pkl").ffill(limit=5)
    r = px / px.shift(1)
    for t in px:
        b = r.index[(r[t] > 3) | (r[t] < .3)]
        if len(b):
            px.loc[px.index < b[-1], t] = np.nan
    return px


def load():
    e = pd.read_pickle(D / "eps.pkl").dropna(subset=["eps"]).copy()
    e = e[e.ts < pd.Timestamp.now(tz="Asia/Tokyo")]
    # 発表日の直前の四半期末（2月決算などは1か月ほど後ろにそろう）
    e["q"] = e.ts.dt.tz_localize(None).dt.to_period("Q") - 1
    e = e.sort_values("ts").drop_duplicates(["ticker", "q"], keep="first")
    E = e.pivot(index="q", columns="ticker", values="eps")
    E = E.reindex(pd.period_range(E.index.min(), E.index.max(), freq="Q"))
    px = daily()
    P = px.groupby(px.index.to_period("Q")).last().reindex(E.index)
    return E, P


def quality(T):
    """年次決算のEPSと4四半期合計を照合。直近の年度で大きくずれる銘柄（分割の未調整など）を除く。"""
    A = pd.read_pickle(D / "annual_eps.pkl")
    bad, rows = {}, []
    for t in T.columns:
        r = []
        if t in A.index:
            for c, v in A.loc[t].dropna().items():
                q = pd.Timestamp(c).to_period("Q")
                # 2月・5月決算などは発表がずれるので前後の四半期も許す
                xs = [T[t].get(q + k, np.nan) for k in ((0,) if pd.Timestamp(c).month % 3 == 0 else (0, -1))]
                xs = [x / v for x in xs if np.isfinite(x) and v]
                if xs:
                    r.append(min(xs, key=lambda x: abs(x - 1)))
        med = np.median(r) if r else np.nan
        rows.append((t, med, len(r)))
        if not (0.67 <= med <= 1.5):
            bad[t] = med
    return bad, pd.DataFrame(rows, columns=["t", "ratio", "n"])


def nw_t(x, lag):
    x = np.asarray(x) - 0.0
    n, m = len(x), np.mean(x)
    u = x - m
    v = u @ u / n + 2 * sum((1 - k / (lag + 1)) * (u[k:] @ u[:-k]) / n for k in range(1, lag + 1))
    return m / np.sqrt(v / n)


def xs_corr(X, Y, lag, min_n=20):
    """四半期ごとに銘柄間の順位相関 → 平均（相場全体の上げ下げの影響を除く）"""
    out = []
    for q in X.index:
        z = pd.concat([X.loc[q], Y.loc[q]], axis=1).dropna()
        if len(z) >= min_n:
            out.append(z.iloc[:, 0].rank().corr(z.iloc[:, 1].rank()))
    return np.mean(out), nw_t(out, lag), len(out)


def main():
    E, P = load()
    T = E.rolling(4, min_periods=4).sum()
    bad, qual = quality(T)
    names = {c + ".T": n for c, n in UNIVERSE.items()}
    print("照合できた銘柄", (qual.n > 0).sum(), "除外", {names[k]: round(float(v), 2) for k, v in bad.items()})
    good = [t for t in T.columns if t not in bad and t in P and (T[t].notna() & P[t].notna()).sum() >= 24]
    N = P["^N225"]
    T, P, E = T[good], P[good], E[good]
    print("分析対象", len(good), "社 観測", int((T.notna() & P.notna()).sum().sum()))

    print("\n[1] 期間の長さ別: 株価の騰落率 と 同じ期間の利益の増減（銘柄間の順位相関の平均）")
    for h in (1, 2, 4, 8, 12, 20):
        R, dE = P / P.shift(h) - 1, (T - T.shift(h)) / P.shift(h)
        c, t, n = xs_corr(R, dE, h + 3)
        own = pd.Series({s: R[s].rank().corr(dE[s].where(R[s].notna()).rank()) for s in good})
        so = f" ソニー {own.get('6758.T', np.nan):.2f}"
        print(f"  {h / 4:>4}年: r={c:.2f} t={t:.1f} 四半期数={n} | 銘柄ごとの時系列 中央値 {own.median():.2f} プラスの割合 {(own > 0).mean():.0%}{so}")

    print("\n[2] 先行・遅行: 1年騰落率(q-4→q) と k四半期ずらした1年間の利益増減")
    R = P / P.shift(4) - 1
    Rx = R.sub(N / N.shift(4) - 1, axis=0)
    prof = {}
    for k in range(-6, 9):
        dE = (T.shift(-k) - T.shift(4 - k)) / P.shift(4)
        c, t, n = xs_corr(R, dE, 7)
        z = pd.concat([Rx["6758.T"], dE["6758.T"]], axis=1).dropna() if "6758.T" in good else None
        prof[k] = c, t, z.iloc[:, 0].rank().corr(z.iloc[:, 1].rank())
        print(f"  k={k:+d}: 全体 r={c:.2f} t={t:.1f} | ソニー(日経平均との差) r={prof[k][2]:.2f} n={len(z)}")
    pd.DataFrame(prof, index=["全体_r", "全体_t", "ソニー_r"]).T.to_csv(OUT / "quarterly_lead_lag.csv", encoding="utf-8-sig")

    print("\n[3] 方向の一致: 1年騰落率の向き と 翌1年の利益増減の向き")
    rows = []
    fut = T.shift(-4) - T
    for s in good:
        z = pd.concat([R[s], Rx[s], fut[s]], axis=1).dropna()
        if len(z) < 16:
            continue
        up, xup, inc = z.iloc[:, 0] > 0, z.iloc[:, 1] > 0, z.iloc[:, 2] > 0
        m = pd.concat([P[s], T[s]], axis=1).dropna()
        rows.append(dict(コード=s[:-2], 銘柄=names[s], 四半期数=len(z), 方向一致=(up == inc).mean(),
                         偶然の一致=up.mean() * inc.mean() + (1 - up.mean()) * (1 - inc.mean()),
                         上昇後に増益=inc[up].mean(), 下落後に増益=inc[~up].mean(),
                         水準の順位相関=m.iloc[:, 0].rank().corr(m.iloc[:, 1].rank())))
    F = pd.DataFrame(rows)
    F["上乗せ"] = F["方向一致"] - F["偶然の一致"]
    print(F.drop(columns=["コード", "銘柄"]).describe().loc[["mean", "50%", "min", "max"]].round(2).T)
    print("上乗せがプラスの銘柄", (F["上乗せ"] > 0).mean().round(2), len(F))
    print("水準の相関 0.7以上", (F["水準の順位相関"] >= .7).sum(), "マイナス", (F["水準の順位相関"] < 0).sum())
    print(F[F.コード == "6758"].round(2).to_string())
    F.sort_values("水準の順位相関", ascending=False).round(3).to_csv(OUT / "quarterly_by_stock.csv", index=False, encoding="utf-8-sig")

    print("\n[4] 売買に使えるか: 増益率(発表済み=1四半期前まで)→ 次の1年の騰落率")
    dE = ((T - T.shift(4)) / P.shift(4)).shift(1)
    c, t, n = xs_corr(dE, P.shift(-4) / P - 1, 7)
    print(f"  r={c:.2f} t={t:.1f} n={n}")
    print("\n[参考] 前半・後半の k=0,+2,+4")
    for a, b in (("2005Q1", "2015Q4"), ("2016Q1", "2026Q4")):
        print(" ", a, b, [round(xs_corr(R.loc[a:b], ((T.shift(-k) - T.shift(4 - k)) / P.shift(4)).loc[a:b], 7)[0], 2) for k in (0, 2, 4)])


if __name__ == "__main__":
    main()
