"""① 株価と利益の連動に会社差が出る理由（業種か、会社の性質か） ② 高値圏にいる株のその後。

python research/high_zone.py （quarterly_fetch.py の後に実行）
"""
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from fetch_universe import UNIVERSE
from quarterly_price_profit import D, OUT, daily, load, nw_t, quality

NAMES = {c + ".T": n for c, n in UNIVERSE.items()}


def sectors():
    f = D / "sector.csv"
    if f.exists():
        return pd.read_csv(f, index_col=0).iloc[:, 0]

    def one(t):
        r = urllib.request.Request(f"https://finance.yahoo.co.jp/quote/{t}", headers={"User-Agent": "Mozilla/5.0"})
        m = re.search(r'industryName\\?":\\?"([^"\\]+)', urllib.request.urlopen(r, timeout=20).read().decode())
        return m[1] if m else None
    with ThreadPoolExecutor(4) as ex:
        s = pd.Series(list(ex.map(one, NAMES)), index=list(NAMES), name="業種")
    s.to_csv(f)
    return s


def r2(y, X):
    X = np.column_stack([np.ones(len(y)), X])
    e = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    k = np.linalg.matrix_rank(X)
    r = 1 - e @ e / ((y - y.mean()) @ (y - y.mean()))
    return r, 1 - (1 - r) * (len(y) - 1) / (len(y) - k)


def why(T, P, S):
    rk = lambda a, b: (lambda z: z.iloc[:, 0].rank().corr(z.iloc[:, 1].rank()))(pd.concat([a, b], axis=1).dropna())
    rows = {}
    for t in T:
        m = T[t].notna() & P[t].notna()
        if m.sum() < 30:
            continue
        tt, pp = T[t][m], P[t][m]
        ey = tt / pp
        rows[t] = dict(銘柄=NAMES[t], 業種=S.get(t), 水準=rk(pp, tt), 三年変化=rk(P[t] / P[t].shift(12) - 1, (T[t] - T[t].shift(12)) / P[t].shift(12)),
                       利益の右肩上がり度=rk(tt, pd.Series(range(len(tt)), tt.index)), 赤字の割合=(tt < 0).mean(),
                       利益のぶれ=((tt - tt.shift(4)) / pp.shift(4)).std(), 四半期数=m.sum())
    F = pd.DataFrame(rows).T.infer_objects()
    F.sort_values("水準", ascending=False).to_csv(OUT / "why_by_stock.csv", encoding="utf-8-sig", float_format="%.3f")
    rng = np.random.default_rng(0)
    G = F[F.groupby("業種")["水準"].transform("size") >= 3].dropna()
    chars = ["利益の右肩上がり度", "赤字の割合", "利益のぶれ"]
    Xs = pd.get_dummies(G["業種"], drop_first=True).to_numpy(float)
    Xc = G[chars].rank().to_numpy(float)
    print("対象", len(G), "社", G["業種"].nunique(), "業種")
    for c in ("水準", "三年変化"):
        y = G[c].rank().to_numpy(float)
        obs = r2(y, Xs)
        perm = np.array([r2(rng.permutation(y), Xs)[0] for _ in range(1000)])
        both = r2(y, np.hstack([Xs, Xc]))[1]
        print(f"\n[{c}] 調整済み説明力: 業種だけ {obs[1]:.0%} (p={(perm >= obs[0]).mean():.3f}) / 利益の性質だけ {r2(y, Xc)[1]:.0%} / 両方 {both:.0%}")
        for k in chars:
            print("   ", k, "順位相関", round(G[k].rank().corr(G[c].rank()), 2))
    print(G.groupby("業種").agg(社数=("水準", "size"), 水準中央=("水準", "median"), 最小=("水準", "min"), 最大=("水準", "max"), 三年=("三年変化", "median"),
                              右肩=("利益の右肩上がり度", "median"), 赤字=("赤字の割合", "mean")).sort_values("水準中央").round(2).to_string())


def summarize(name, mask, F, X):
    out = [f"{name:<26}"]
    for h in (4, 12, 20):
        f, x = F[h].where(mask).stack().dropna(), X[h].where(mask)
        q = x.mean(axis=1).dropna()
        out.append(f"{h // 4}年: 中央{f.median():+.0%} 上昇{(f > 0).mean():.0%} 下位1割{f.quantile(.1):+.0%} 上位1割{f.quantile(.9):+.0%} 平均比{q.mean():+.1%}(t={nw_t(q, h):.1f}) n={len(f)}")
    print("\n    ".join(out))


def high(T, P, day):
    hi = day.rolling(1220, min_periods=700).max()
    last = day.groupby(day.index.to_period("Q")).last()
    near = (last / hi.groupby(hi.index.to_period("Q")).last()).reindex(P.index)[P.columns]
    K = T.shift(1)  # その時点で発表済みの利益
    pe = (P / K).where(K > 0)
    pct = pe.rolling(20, min_periods=12).rank(pct=True)
    grow = (K - K.shift(4)) / P.shift(4)
    F = {h: P.shift(-h) / P - 1 for h in (4, 12, 20)}
    X = {h: F[h].sub(F[h].mean(axis=1), axis=0) for h in F}
    base = near.notna() & pct.notna()
    H = base & (near >= .9)
    like = H & (pct >= .7) & (grow > 0)
    print("\n\n== 高値圏（過去5年高値から10%以内）のその後 ==")
    for n, m in (("全体", base), ("高値圏", H), ("高値から30%以上下", base & (near < .7)), ("高値圏+PER高い(自社5年の上位3割)", H & (pct >= .7)),
                 ("高値圏+PER低い(下位3割)", H & (pct <= .3)), ("今のソニー型(高値圏+PER高+増益中)", like)):
        summarize(n, m, F, X)
    print("\n== 高値圏+PER高い株の3年後を、その後の利益で分けると ==")
    for lab, M in (("高値圏+PER高", H & (pct >= .7)), ("ソニー型", like)):
        g = ((K.shift(-12) / K) - 1).where(M & (K > 0)).stack()
        f = F[12].where(M).stack().reindex(g.index)
        pc = (pe.shift(-12) / pe - 1).where(M).stack().reindex(g.index)
        z = pd.DataFrame(dict(g=g, f=f, pe=pc)).dropna(subset=["g", "f"])
        b = pd.cut(z.g, [-np.inf, -.2, 0, .3, .6, np.inf], labels=["減益20%超", "減益0〜20%", "増益0〜30%", "増益30〜60%", "増益60%超"])
        print(lab, len(z), "\n", z.groupby(b, observed=True).agg(件数=("f", "size"), 株価中央=("f", "median"), 上昇確率=("f", lambda s: (s > 0).mean()), PER変化中央=("pe", "median")).round(2).to_string())
    s = "6758.T"
    px, k = day[s].dropna().iloc[-1], T[s].dropna().iloc[-1]
    h = pe[s].dropna().iloc[-20:]
    print(f"\n== 今のソニー == 株価{px:.0f} 5年高値比{px / hi[s].dropna().iloc[-1]:.0%} 実績PER{px / k:.1f} 過去5年PER {h.min():.1f}〜{h.max():.1f} 中央{h.median():.1f} 位置{(h < px / k).mean():.0%} 増益率{k / T[s].dropna().iloc[-5] - 1:.0%}")
    w = pd.DataFrame({"高値比": near[s], "PER位置": pct[s], "1年後": F[4][s], "3年後": F[12][s]})[H[s]]
    print(w.round(2).to_string())
    print("採用銘柄数(四半期あたり)", like.sum(axis=1).replace(0, np.nan).describe().round(1).to_dict(), "社", like.any().sum())


def main():
    E, P = load()
    T = E.rolling(4, min_periods=4).sum()
    bad, _ = quality(T)
    g = [t for t in T if t not in bad and t in P and (T[t].notna() & P[t].notna()).sum() >= 24]
    T, P = T[g], P[g]
    P = P.reindex(T.index)
    why(T, P, sectors())
    high(T, P, daily()[g])


if __name__ == "__main__":
    main()
