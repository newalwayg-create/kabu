"""8銘柄の3年後: 3年で利益がどれだけ伸びPERがどう動くかを過去から学び、幅つきで見積もる（当たり具合も検証）。"""
import contextlib
import io

import numpy as np
import pandas as pd

with contextlib.redirect_stdout(io.StringIO()):
    from royal_check import K, N, OUT, P, T, base, d, g, g5, imp, med, nw_t, pe

PICK = ["6758", "4901", "7203", "4452", "7269", "9697", "8001", "9433"]
H = 12
vol = (np.log(d / d.shift(1)).rolling(500, min_periods=250).std() * 250 ** .5).groupby(d.index.to_period("Q")).last().reindex(P.index)
ok = pe.notna() & med.notna() & g5.notna() & vol.notna()
cl = lambda x, a, b: x.clip(a, b)
XE = {"g5": cl(g5, -.2, .3), "per": np.log(cl(pe, 5, 60)), "dev": np.log(cl(pe / med, .33, 3)), "r1": cl(K / K.shift(4) - 1, -.5, 1)}
Xs = pd.concat({k: v.where(ok).stack() for k, v in XE.items()}, axis=1).dropna()
q = Xs.index.get_level_values(0)
al = lambda m: m.stack().reindex(Xs.index)
ye = al(np.log((K.shift(-H) / K).where((K > 0) & (K.shift(-H) > 0))).clip(-1.5, 1.5))   # 利益の伸び
yp = al(np.log(P.shift(-H) / P))                                                           # 株価
ym = yp - ye                                                                                # PERの変化
V, B, G2 = al(vol), al(base.astype(float)) > 0, al((g5 >= imp).astype(float)) > 0


def ridge(A, b, lam=20.0):
    mu, sd = A.mean(0), A.std(0)
    Z = np.column_stack([np.ones(len(A)), (A - mu) / sd])
    R = lam * np.eye(Z.shape[1]); R[0, 0] = 0
    w = np.linalg.solve(Z.T @ Z + R, Z.T @ b)
    return lambda a: np.column_stack([np.ones(len(a)), (a - mu) / sd]) @ w


rows = []
A = Xs.to_numpy()
for yr in range(2013, 2024):
    a, b = pd.Period(f"{yr}Q1"), pd.Period(f"{yr}Q4")
    te = np.asarray((q >= a) & (q <= b) & yp.notna())
    tr = np.asarray(q <= a - H - 1) & yp.notna().to_numpy() & ye.notna().to_numpy()
    if not te.sum() or tr.sum() < 300:
        continue
    fe, fm = ridge(A[tr], ye[tr].to_numpy()), ridge(A[tr], ym[tr].to_numpy())
    z = (yp[tr].to_numpy() - fe(A[tr]) - fm(A[tr])) / V[tr].to_numpy()
    lo, hi = np.quantile(z, [.2, .8])
    f = fe(A[te]) + fm(A[te])
    c = np.median(yp[tr])
    rows.append(pd.DataFrame(dict(f=f, lo=f + lo * V[te], hi=f + hi * V[te], y=yp[te], c=c, ye=ye[te], fe=fe(A[te]), B=B[te], G=G2[te]), index=Xs.index[te]))
R = pd.concat(rows)
xs = lambda a, b: pd.Series({k: a[i].corr(b[i], method="spearman") for k, i in R.groupby(level=0).groups.items()}).dropna()
for lab, r in (("全部", R), ("高値圏", R[R.B])):
    print(lab, len(r), f"幅に入った割合{((r.y >= r.lo) & (r.y <= r.hi)).mean():.0%} 上{(r.y > r.hi).mean():.0%} 下{(r.y < r.lo).mean():.0%} | 誤差の中央値 モデル{(r.y - r.f).abs().median():.3f} 一律{(r.y - r.c).abs().median():.3f} | 実際の中央{np.expm1(r.y.median()):+.0%} 予想{np.expm1(r.f.median()):+.0%}")
m = xs(R.f, R.y); n = xs(R.fe, R.ye)
print(f"順位の相関 株価{m.mean():.2f}(t={nw_t(m, H):.1f}) 利益{n.mean():.2f}(t={nw_t(n, H):.1f})")
r = R[R.B].copy(); r["組"] = r.groupby(level=0).f.rank(pct=True).gt(.5)
print("高値圏で予想の上半分/下半分 3年後中央", r.groupby("組").y.median().apply(np.expm1).round(2).to_dict())
# 高値圏の実績分布（条件別）
for lab, k in (("②○", True), ("②×", False)):
    s = np.expm1(yp[B & (G2 == k)].dropna()); print("実績", lab, len(s), s.quantile([.1, .25, .5, .75, .9]).round(2).to_dict())

print("利益の伸び 予想の中央", np.expm1(R.fe.median()).round(2), "実際の中央", np.expm1(R.ye.median()).round(2))
r = R[R.ye.notna()]; c = pd.qcut(r.fe, 4, labels=False)
print("利益予想の4分位ごと 予想/実際の中央", [(round(float(np.expm1(r.fe[c == j].median())), 2), round(float(np.expm1(r.ye[c == j].median())), 2)) for j in range(4)])


def band(y, v, g, m):
    """似た株（高値圏・②の○×別）の中央値と、値動きの大きさでそろえた2〜8割の幅"""
    ce = {k: np.median(y[m & (g == k)]) for k in (True, False)}
    z = (y[m] - np.where(g[m], ce[True], ce[False])) / v[m]
    return ce, *np.quantile(z, [.2, .8])


y, v, G = yp.to_numpy(), V.to_numpy(), G2.to_numpy()
mm = B.to_numpy() & yp.notna().to_numpy()
t = []
for yr in range(2014, 2024):
    a, b = pd.Period(f"{yr}Q1"), pd.Period(f"{yr}Q4")
    tr, te = mm & np.asarray(q <= a - H - 1), mm & np.asarray((q >= a) & (q <= b))
    if tr.sum() >= 60 and min((tr & G).sum(), (tr & ~G).sum()) >= 10 and te.sum():
        ce, lo, hi = band(y, v, G, tr)
        m0 = np.where(G[te], ce[True], ce[False])
        t += list(zip(y[te], m0 + lo * v[te], m0 + hi * v[te]))
t = np.array(t)
if len(t):
    print(f"似た株の幅の検証 {len(t)}件 幅の中{((t[:, 0] >= t[:, 1]) & (t[:, 0] <= t[:, 2])).mean():.0%} 上{(t[:, 0] > t[:, 2]).mean():.0%} 下{(t[:, 0] < t[:, 1]).mean():.0%}")

ce, lo, hi = band(y, v, G, mm)
print("中央", {k: round(float(np.expm1(x)), 3) for k, x in ce.items()})
tr = yp.notna().to_numpy() & ye.notna().to_numpy()
fe = ridge(A[tr], ye[tr].to_numpy())
Z = N.loc[PICK]
k = pd.Series({c: T[c + ".T"].dropna().iloc[-1] for c in PICK})
k4 = pd.Series({c: T[c + ".T"].dropna().iloc[-5] for c in PICK})
now = np.column_stack([cl(Z["過去5年成長"], -.2, .3), np.log(cl(Z.PER, 5, 60)), np.log(cl(Z.PER / Z.PER中央, .33, 3)), cl(k / k4 - 1, -.5, 1)])
w = pd.Series({c: vol[c + ".T"].dropna().iloc[-1] for c in PICK})
m0 = Z["②"].map(ce).astype(float)
O = Z[["銘柄", "業種", "株価", "PER", "PER中央", "見込み成長", "過去5年成長", "②"]].assign(EPS=k, 値動き=w, 利益3年=np.expm1(fe(now)), 弱め=np.expm1(m0 + lo * w), 中央=np.expm1(m0), 強め=np.expm1(m0 + hi * w))
O["利益年率"] = (1 + O.利益3年) ** (1 / 3) - 1
for c in ("弱め", "中央", "強め"):
    O[c + "円"] = (O.株価 * (1 + O[c])).round(0)
O["PERが平年なら必要な利益"] = (1 + O.中央) * O.PER / O.PER中央 - 1
if __name__ == "__main__":
    print(O.round(3).T.to_string())
    O.round(4).to_csv(OUT / "eight_outlook.csv", encoding="utf-8-sig", index_label="コード")
