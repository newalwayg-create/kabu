"""王道株の選び方の検証: ①業種か個別か ②3つの質問は過去に効いたか ③今の100社の判定。"""
import numpy as np
import pandas as pd

from high_zone import NAMES, sectors
from quarterly_price_profit import OUT, daily, load, nw_t, quality

E, P = load()
T = E.rolling(4, min_periods=4).sum()
bad, _ = quality(T)
g = [t for t in T if t not in bad and t in P and (T[t].notna() & P[t].notna()).sum() >= 24]
d = daily()[g]
P, K = P[g], T[g].shift(1)           # K: 判定時点で発表済みの利益
S = sectors().reindex(g)
F = {h: P.shift(-h) / P - 1 for h in (4, 12)}

print("[1] 1年・3年リターンの会社差のうち、業種で説明できる割合（3社以上の業種、偶然分を補正）")
big = S[S.map(S.value_counts()) >= 3].index
for h in F:
    v = []
    for q in F[h].index:
        x = F[h].loc[q, big].dropna().rank()
        if len(x) < 40:
            continue
        s = S[x.index]
        r2 = ((x.groupby(s).transform("mean") - x.mean()) ** 2).sum() / ((x - x.mean()) ** 2).sum()
        n, k = len(x), s.nunique()
        v.append(1 - (1 - r2) * (n - 1) / (n - k))
    print(f"  {h // 4}年 業種{np.mean(v):.0%} 個別{1 - np.mean(v):.0%} 四半期数{len(v)}")


def implied(pe):
    """PERが見込む10年成長率。DCF（割引7%、その後1.5%、利益=自由な現金とみなす）を逆算"""
    gs = np.linspace(-.3, .6, 901)
    val = [sum((1 + a) ** i / 1.07 ** i for i in range(1, 11)) + (1 + a) ** 10 * 1.015 / .055 / 1.07 ** 10 for a in gs]
    return pd.DataFrame(np.interp(pe, val, gs), pe.index, pe.columns).where(pe.notna())


pe = (P / K).where(K > 0)
med = pe.rolling(20, min_periods=12).median()
q1 = (K / K.shift(4) - 1).where(K.shift(4) > 0) >= (P / P.shift(4) - 1)
q1 &= K > K.shift(4)
g5 = ((K / K.shift(20)).where((K > 0) & (K.shift(20) > 0))) ** .2 - 1
imp = implied(pe)
q2, q3 = g5 >= imp, med / pe - 1 >= -.1
hi = d.rolling(1220, min_periods=700).max()
near = (d / hi).groupby(d.index.to_period("Q")).last().reindex(P.index)
base = (near >= .9) & pe.notna() & med.notna() & g5.notna() & K.shift(4).gt(0)
n3 = q1.astype(int) + q2.astype(int) + q3.astype(int)
print("\n[2] 高値圏の株の中で: 条件に合う株 − 合わない株（同じ四半期どうしの差）")
for lab, c in (("①利益で上がった", q1), ("②見込み成長≦過去5年の成長", q2), ("③PERが平年並み", q3), ("3つとも○", n3 == 3), ("2つ以上○", n3 >= 2)):
    o = []
    for h in F:
        a, b = F[h].where(base & c), F[h].where(base & ~c)
        m = (a.mean(axis=1) - b.mean(axis=1)).dropna()
        half = [m[:"2015Q4"].mean(), m["2016Q1":].mean()]
        A, B = a.stack().dropna(), b.stack().dropna()
        o.append(f"{h // 4}年 中央 {A.median():+.0%}/{B.median():+.0%} 勝率 {(A > 0).mean():.0%}/{(B > 0).mean():.0%} 差{m.mean():+.1%}(t={nw_t(m, h):.1f}) 前半{half[0]:+.0%}後半{half[1]:+.0%} n={len(A)}/{len(B)}")
    print(f"  {lab}\n     " + "\n     ".join(o))

print("\n[3] 今の判定")
px, k = d.ffill().iloc[-1], T[g].apply(lambda s: s.dropna().iloc[-1])
kq = T[g].apply(lambda s: s.last_valid_index())
pos = {t: T.index.get_loc(kq[t]) for t in g}
k4 = pd.Series({t: T[t].iloc[pos[t] - 4] for t in g})
k20 = pd.Series({t: T[t].iloc[pos[t] - 20] if pos[t] >= 20 else np.nan for t in g})
pen = (px / k).where(k > 0)
pm = pd.Series({t: pe[t].dropna().iloc[-20:].median() if pe[t].notna().sum() > 11 else np.nan for t in g})
N = pd.DataFrame(dict(銘柄=pd.Series(NAMES), 業種=S)).loc[g].assign(
    株価=px, 五年高値比=px / hi.iloc[-1], 株価1年=px / d.ffill().iloc[-245] - 1, 利益1年=(k / k4 - 1).where(k4 > 0), PER=pen, PER中央=pm,
    見込み成長=implied(pen.to_frame().T).iloc[0], 過去5年成長=((k / k20).where((k > 0) & (k20 > 0))) ** .2 - 1, 利益の時点=kq.astype(str))
N["平年PERに戻ると"] = N.PER中央 / N.PER - 1
N["①"] = (N.利益1年 > 0) & (N.利益1年 >= N.株価1年)
N["②"] = N.過去5年成長 >= N.見込み成長
N["③"] = N["平年PERに戻ると"] >= -.1
N["○の数"] = N[["①", "②", "③"]].sum(axis=1)
N["高値圏"] = N.五年高値比 >= .9
N.index = [i[:-2] for i in N.index]
N.sort_values(["高値圏", "○の数", "平年PERに戻ると"], ascending=False).round(3).to_csv(OUT / "royal_now.csv", encoding="utf-8-sig", index_label="コード")
Z = N[N.高値圏].sort_values(["○の数", "平年PERに戻ると"], ascending=False)
print("高値圏", len(Z), "社 / ", len(N), Z["○の数"].value_counts().to_dict())
print(Z.drop(columns=["PER中央", "高値圏"]).round(2).to_string())
print(N.loc[["6758"]].round(3).T.to_string())
