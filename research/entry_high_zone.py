"""高値圏(過去5年高値から10%以内)の大型株への入り方: 一括 / 3か月おき3分割 / 押し目待ち。

四半期末に判定し、3年後の資産倍率(配当なし、待っている現金は0%)で比べる。押し目待ちは1年以内に届かなければ1年後に買う版と、買わない版。
"""
import numpy as np
import pandas as pd

from quarterly_price_profit import daily, load, nw_t, quality

E, P = load()
T = E.rolling(4, min_periods=4).sum()
bad, _ = quality(T)
g = [t for t in T if t not in bad and t in P and (T[t].notna() & P[t].notna()).sum() >= 24]
d = daily()[g]
K = T[g].shift(1)
H3, Y = 732, 244
hi = d.rolling(1220, min_periods=700).max()
ends = d.groupby(d.index.to_period("Q")).apply(lambda x: x.index[-1])
A = {t: d[t].to_numpy() for t in g}
rows = []
for q, day in ends.items():
    i = d.index.get_loc(day)
    if i + H3 >= len(d) or q not in K.index:
        continue
    for t in g:
        a, p = A[t], A[t][i]
        k1, k0 = K[t].get(q, np.nan), K[t].get(q - 4, np.nan)
        if not (np.isfinite(p) and np.isfinite(hi[t].iloc[i]) and np.isfinite(k1) and k1 > 0) or not np.isfinite(a[i:i + H3 + 1]).all():
            continue
        if p / hi[t].iloc[i] < .9:
            continue
        w, end = a[i + 1:i + Y + 1], a[i + H3]
        r = dict(q=q, t=t, grow=k1 > k0, 一括=end / p, 分割3回=np.mean([end / a[i + j] for j in (0, 61, 122)]),
                 最大含み損=a[i:i + H3 + 1].min() / p - 1, 一年内の下げ=w.min() / p - 1)
        for dip in (.05, .1, .2):
            j = np.flatnonzero(w <= p * (1 - dip))
            n = f"{dip:.0%}"
            r[f"待ち{n}/買えなければ1年後"] = end / (w[j[0]] if len(j) else w[-1])
            r[f"待ち{n}/買わない"] = end / w[j[0]] if len(j) else 1.0
            r[f"届いた{n}"] = len(j) > 0
        rows.append(r)
R = pd.DataFrame(rows)
for lab, Z in (("高値圏すべて", R), ("高値圏+増益中", R[R.grow]), ("ソニー", R[R.t == "6758.T"])):
    print(f"\n== {lab} n={len(Z)} 社={Z.t.nunique()} 四半期={Z.q.nunique()}")
    print("  1年内に届いた:", {c: f"{Z[c].mean():.0%}" for c in Z if c.startswith("届いた")},
          f"3年間の最大含み損 中央{Z['最大含み損'].median():.0%} 悪い方1割{Z['最大含み損'].quantile(.1):.0%}")
    for c in [c for c in Z if c in ("一括", "分割3回") or c.startswith("待ち")]:
        x = Z[c] - 1
        m = (Z[c] - Z["一括"]).groupby(Z.q).mean()
        print(f"  {c:<20} 平均{x.mean():+.0%} 中央{x.median():+.0%} 下位1割{x.quantile(.1):+.0%} 勝率{(x > 0).mean():.0%} 一括との差{m.mean():+.1%}(t={nw_t(m, 11) if c != '一括' else 0:.1f})")
