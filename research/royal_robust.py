"""②（見込み成長≦過去5年の成長）の頑健性と、検証（練習）用リストの作成。"""
import contextlib
import io
from pathlib import Path

import numpy as np
import pandas as pd

with contextlib.redirect_stdout(io.StringIO()):
    from royal_check import F, N, S, base, g5, imp, nw_t, pe, q2

gap = g5 - imp
R = F[12]
x = R.where(base)
def diff(c, y=x):
    m = (y.where(c).mean(axis=1) - y.where(base & ~c).mean(axis=1)).dropna()
    return f"{m.mean():+.1%}(t={nw_t(m, 12):.1f})"
print("3年後の差  ②", diff(q2), "| 中央値どうし", end=" ")
m = (x.where(q2).median(axis=1) - x.where(~q2).median(axis=1)).dropna()
print(f"{m.mean():+.1%}(t={nw_t(m, 12):.1f})", "| 上下5%を丸めると", diff(q2, x.clip(x.stack().quantile(.05), x.stack().quantile(.95))))
print("過去5年成長だけ(年8%以上)", diff(g5 >= .08), "| PERだけ(15倍以下)", diff(pe <= 15))
sx = x.sub(x.T.groupby(S).transform("mean").T)
print("同じ業種の中で比べると", diff(q2, sx))
for nm in ("電気機器", "情報・通信"):
    cols = S[S != nm].index
    print(f"{nm}を除く", diff(q2[cols], x[cols]) if False else (lambda a, b: f"{(a - b).dropna().mean():+.1%}")(x[cols].where(q2[cols]).mean(axis=1), x[cols].where(~q2[cols]).mean(axis=1)))
ids = {t: (x[t].notna() & q2[t]).sum() for t in x}
print("②の該当が多い銘柄", sorted(ids.items(), key=lambda z: -z[1])[:8])

Z = N[N["高値圏"] & N["見込み成長"].notna() & N["過去5年成長"].notna() & (N["利益の時点"] >= "2026Q2")].copy()
Z["組"] = np.where(Z["②"], "本命(②○)", "比較用(②×)")
Z["成長の余裕"] = Z["過去5年成長"] - Z["見込み成長"]
out = Z.sort_values(["組", "成長の余裕"], ascending=[False, False])[["銘柄", "業種", "組", "株価", "PER", "見込み成長", "過去5年成長", "成長の余裕", "平年PERに戻ると"]].round(3)
out.insert(0, "記録日", "2026-12-30")
out.to_csv(Path(__file__).resolve().parents[1] / "journal" / "王道株_検証.csv", encoding="utf-8-sig", index_label="コード")
print(out["組"].value_counts().to_dict())
print(out.to_string())
