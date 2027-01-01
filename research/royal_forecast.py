"""高値圏の大型株: 2026年10〜12月期の1株利益が前年同期より増えるかの確率予想。

モデル: ロジスティック回帰。四半期末時点で分かる情報だけを使い、各年はそれ以前のデータだけで学習（ウォークフォワード）。
"""
import contextlib
import io
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

with contextlib.redirect_stdout(io.StringIO()):
    from royal_check import N, g
from quarterly_price_profit import D, daily, load

ROOT = Path(__file__).resolve().parents[1]
Q = pd.Period("2026Q4")
E, P = load()
E = E[g].reindex(pd.period_range("2004Q1", Q, freq="Q"))
_d = daily()[g]
P = _d.groupby(_d.index.to_period("Q")).last().reindex(E.index)
e = pd.read_pickle(D / "eps.pkl").dropna(subset=["eps", "est"])
e["q"] = e.ts.dt.tz_localize(None).dt.to_period("Q") - 1
SUR = e.drop_duplicates(["ticker", "q"]).pivot(index="q", columns="ticker", values="est").reindex(index=E.index, columns=g)
SUR = (E - SUR) / P
y4 = (E - E.shift(4)) / P.shift(4)          # 前年同期差（株価比）
T = E.rolling(4, min_periods=4).sum()
clip = lambda x, a: x.clip(-a, a) / a
mk = (P / P.shift(4) - 1).median(axis=1)
X = {
    "直近四半期の前年差": clip(y4.shift(1), .03), "その前の前年差": clip(y4.shift(2), .03),
    "直近の増益(符号)": np.sign(y4.shift(1)), "直近の予想比": clip(SUR.shift(1), .02),
    "前年同期のハードル": clip((E.shift(4) - T.shift(4) / 4) / P.shift(4), .03), "前年同期が増益だったか": clip(y4.shift(4), .03),
    "株価半年": clip(P / P.shift(2) - 1, .5), "株価1年": clip(P / P.shift(4) - 1, .8),
}
L = pd.concat({k: v.stack() for k, v in X.items()}, axis=1)
for c in ("直近の予想比", "その前の前年差", "前年同期のハードル", "前年同期が増益だったか"):
    L[c] = L[c].fillna(0)
L["全体の増益率"] = (y4 > 0).astype(float).where(y4.notna()).mean(axis=1).shift(1).reindex(L.index.get_level_values(0)).to_numpy() * 2 - 1
L = L.dropna()
Y = (y4 > 0).astype(float).where(y4.notna()).stack().dropna().astype(float).reindex(L.index)


def fit(A, b, lam=3.0):
    A = np.column_stack([np.ones(len(A)), A])
    w = np.zeros(A.shape[1])
    R = lam * np.eye(len(w)); R[0, 0] = 0
    for _ in range(30):
        p = 1 / (1 + np.exp(-A @ w))
        w += np.linalg.solve(A.T * (p * (1 - p)) @ A + R, A.T @ (b - p) - R @ w)
    return w


pred = lambda w, A: 1 / (1 + np.exp(-np.column_stack([np.ones(len(A)), A]) @ w))
q = L.index.get_level_values(0)
res = []
for yr in range(2012, 2027):
    a, b = pd.Period(f"{yr}Q1"), pd.Period(f"{yr}Q4")
    tr, te = (q < a) & Y.notna().to_numpy(), (q >= a) & (q <= b) & Y.notna().to_numpy()
    if te.sum():
        # 直前四半期の結果は発表済みとは限らないため学習は前々四半期まで
        tr &= q < a - 1
        res.append(pd.DataFrame(dict(p=pred(fit(L[tr].to_numpy(), Y[tr].to_numpy()), L[te].to_numpy()), y=Y[te].to_numpy(), base=Y[tr].mean(), last=(L["直近の増益(符号)"][te] > 0).to_numpy(float), yr=yr), index=L[te].index))
V = pd.concat(res)
print(f"検証 {len(V)}件 2012〜2026年  的中率 モデル{((V.p > .5) == V.y).mean():.1%} / 直近と同じ向きと答える{(V['last'] == V.y).mean():.1%} / 常に増益{V.y.mean():.1%}")
print(f"Brier モデル{((V.p - V.y) ** 2).mean():.3f} 基準{((V.base - V.y) ** 2).mean():.3f}")
V["帯"] = pd.cut(V.p, [0, .3, .4, .5, .6, .7, .8, 1])
print(V.groupby("帯", observed=True).agg(件数=("y", "size"), 予想=("p", "mean"), 実際=("y", "mean")).round(2).to_string())
print("年ごとの的中率", ((V.p > .5) == V.y).groupby(V.yr).mean().round(2).to_dict())
hz = [c + ".T" for c in N.index[N["高値圏"]]]
d = daily(); near = (d / d.rolling(1220, min_periods=700).max()).groupby(d.index.to_period("Q")).last()
vh = V[[bool(near.at[i[0], i[1]] >= .9) if i[0] in near.index else False for i in V.index]].copy()
vh["帯"] = pd.cut(vh.p, [0, .5, .6, .7, .8, .9, 1])
print(vh.groupby("帯", observed=True).agg(件数=("y", "size"), 予想=("p", "mean"), 実際=("y", "mean")).round(2).to_string(), f"Brier {((vh.p - vh.y) ** 2).mean():.3f} 基準 {(vh.y.var()):.3f}")
print(f"高値圏だけ {len(vh)}件 的中率{((vh.p > .5) == vh.y).mean():.1%} 増益の割合{vh.y.mean():.1%}")

w = fit(L[Y.notna()].to_numpy(), Y.dropna().to_numpy())
print("係数", dict(zip(L.columns, w[1:].round(2))))


def guide(t):
    """Yahoo!ファイナンスの今期会社予想（純利益）と決算期"""
    r = urllib.request.Request(f"https://finance.yahoo.co.jp/quote/{t}/performance", headers={"User-Agent": "Mozilla/5.0"})
    s = urllib.request.urlopen(r, timeout=20).read().decode().replace('\\"', '"')
    m = re.search(r'"yearEndDate":"([\d-]+)","forecastRevision":\[(.*?)\]', s)
    f = re.findall(r'"quarterEndDate":"([\d-]+)".*?"netProfit":(-?\d+)', m[2]) if m else []
    r = urllib.request.Request(f"https://finance.yahoo.co.jp/quote/{t}", headers={"User-Agent": "Mozilla/5.0"})
    s = urllib.request.urlopen(r, timeout=20).read().decode().replace('\\"', '"')
    x = re.search(r'"eps":\{"name":"EPS","subText":"（予想）","value":"(-?[\d,.]+)","updateDate":"(\d+)/(\d+)"', s)
    return t, (pd.Period(f"{x[2]}-{x[3]}", "M") if x else None), (float(x[1].replace(",", "")) if x else None), f


with ThreadPoolExecutor(4) as ex:
    G = {t: z for t, *z in ex.map(guide, hz)}
rows = []
for t in hz:
    r = dict(コード=t[:-2], 銘柄=N.銘柄[t[:-2]], 業種=N.業種[t[:-2]])
    if (Q, t) in L.index:
        r["増益確率"] = pred(w, L.loc[[(Q, t)]].to_numpy())[0]
    r["前年同期EPS"], r["直近前年比"] = E[t][Q - 4], E[t][Q - 1] / E[t][Q - 5] - 1 if E[t][Q - 5] > 0 else np.nan
    end, feps, f = G[t]
    if end is not None and feps:
        fy = end.asfreq("Q")
        ytd = E[t][fy - 3:Q - 1]; ly = E[t][Q - 4:fy - 4]
        r.update(決算期=str(end), 予想EPS=feps, 累計EPS=ytd.sum(min_count=len(ytd)), 残り計画=feps - ytd.sum(min_count=len(ytd)), 前年の残り=ly.sum(min_count=len(ly)), 修正="→".join(f"{int(z[1]) / 1e8:,.0f}" for z in f[::-1]))
        r["残り計画の前年比"] = r["残り計画"] / r["前年の残り"] - 1 if r["前年の残り"] > 0 else np.nan
    rows.append(r)
O = pd.DataFrame(rows).set_index("コード").sort_values("増益確率", ascending=False)
O.round(3).to_csv(ROOT / "output" / "royal_forecast_2026Q4.csv", encoding="utf-8-sig")
print(O.round(2).to_string())
