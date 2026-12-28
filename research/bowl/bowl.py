"""お椀型の底（下げたあと丸く底を打って、移動平均の下向きが上向きに変わり、株価が線の上に戻った形）は本当に強いか。

python research/bowl/bowl.py          # 過去の検証（2016年〜）と、今その形の銘柄の一覧

形の定義（ある日 t に、すべて満たす）:
  1. 下げ: 過去100営業日の高値から、底（直近20〜100営業日前の安値）まで 15% 以上下げた
  2. 戻り: 今の株価が底から 8% 以上戻った
  3. 線の上: 今の株価が25日線と75日線の上
  4. 線の向きが変わった: 75日線が10営業日前より上（上向き）で、50営業日前は下向きだった（40日前に下がっていた）
  5. 過熱していない: RSI(14) が 45〜70
同じ銘柄で一度出たら、60営業日は数えない。
その後20・40・60営業日の株価の騰落を、同じ期間の全銘柄の平均（等金額）と比べる。配当は含まない。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kabu_sys.data import load_cached, universe  # noqa: E402

SPLIT = pd.Timestamp("2022-01-01")


def panel():
    prices = load_cached("prices_v2"); u = universe()
    C = pd.DataFrame({c: prices[c]["Close"] for c in u if c in prices}).sort_index()
    C = C.loc["2014-06-01":]
    C = C[C.notna().mean(axis=1) >= 0.5]
    V = pd.DataFrame({c: prices[c]["Close"] * prices[c]["Volume"] for c in C.columns}).reindex(C.index)
    return C, V, u


def signal(C):
    m25, m75 = C.rolling(25).mean(), C.rolling(75).mean()
    hi = C.rolling(100).max()
    low = C.shift(20).rolling(80).min()
    d = C.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / 14).mean()
    rsi = 100 - 100 / (1 + up / dn)
    s = (low <= hi * 0.85) & (C >= low * 1.08) & (C > m25) & (C > m75) \
        & (m75 > m75.shift(10)) & (m75.shift(40) < m75.shift(80)) & (rsi >= 45) & (rsi <= 70)
    return s.fillna(False), rsi


def thin(s, gap=60):
    A = s.to_numpy(dtype=bool); O = np.zeros_like(A)
    for j in range(A.shape[1]):
        last = -10**9
        for i in np.flatnonzero(A[:, j]):
            if i - last >= gap:
                O[i, j] = True; last = i
    return pd.DataFrame(O, index=s.index, columns=s.columns)


def main():
    C, V, u = panel()
    liquid = V.rolling(20).mean() >= 2e7  # 売買代金20日平均2,000万円以上（S株で困らない程度）
    s, rsi = signal(C)
    ev = thin(s & liquid)
    R = C.pct_change(fill_method=None)
    R = R.where(R.abs() < 0.4)  # 1日で±40%以上は分割などの飛びとみなして除く
    F = (1 + R.fillna(0)).cumprod().where(C.notna())  # 飛びを除いた累積の値段
    mkt = R.mean(axis=1)
    rows = []
    for h in (20, 40, 60):
        f = F.shift(-h) / F - 1
        fm = (1 + mkt).rolling(h).apply(np.prod, raw=True).shift(-h) - 1
        x = f[ev].stack(); xm = fm.reindex(x.index.get_level_values(0)).to_numpy()
        ex = x.to_numpy() - xm
        dates = x.index.get_level_values(0)
        for lab, m in [("前半 2016-21", dates < SPLIT), ("後半 2022-", dates >= SPLIT), ("全期間", np.ones(len(x), bool))]:
            e = ex[m & ~np.isnan(ex)]
            rows.append({"期間": lab, "日数": h, "回数": len(e), "平均の上乗せ%": e.mean() * 100, "上乗せの中央値%": np.median(e) * 100,
                         "勝率(市場超え)%": (e > 0).mean() * 100, "t値": e.mean() / (e.std() / np.sqrt(len(e)))})
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print("■ お椀型の底が出たあと、全銘柄の平均をどれだけ上回ったか")
    print(out.round(2).to_string(index=False))

    print("\n■ 比べる相手: 形の条件なしで、25日線・75日線の上にいる銘柄すべて（同じ流動性）")
    base = ((C > C.rolling(25).mean()) & (C > C.rolling(75).mean()) & liquid)
    f = F.shift(-40) / F - 1; fm = (1 + mkt).rolling(40).apply(np.prod, raw=True).shift(-40) - 1
    b = (f.sub(fm, axis=0))[base].stack().to_numpy(); b = b[~np.isnan(b)]
    print(f"40日後の平均の上乗せ {b.mean() * 100:+.2f}%  勝率 {(b > 0).mean() * 100:.1f}%  （{len(b):,}件）")

    last = C.index[-1]
    now = s.iloc[-15:].any() & liquid.iloc[-1]
    names = [c for c in now[now].index]
    cand = ROOT / "output/kabu_sys/your_criteria_candidates.csv"
    good = set(pd.read_csv(cand, dtype={"コード": str})["コード"]) if cand.exists() else set()
    y = C.iloc[-245:]
    tab = pd.DataFrame({"銘柄": [u[c] for c in names],
                        "株価": C[names].iloc[-1].values,
                        "底から%": ((C[names].iloc[-1] / C[names].shift(20).rolling(80).min().iloc[-1] - 1) * 100).values,
                        "1年の位置%": ((C[names].iloc[-1] - y[names].min()) / (y[names].max() - y[names].min()) * 100).values,
                        "RSI": rsi[names].iloc[-1].values,
                        "高配当の基準": ["◯" if c in good else "" for c in names]}, index=names)
    print(f"\n■ ここ15営業日にお椀型の底が出た銘柄（{last.date()}、{len(tab)}銘柄。高配当の基準を満たすものを先に）")
    print(tab.sort_values(["高配当の基準", "1年の位置%"], ascending=[False, True]).round(1).to_string())
    tab.to_csv(ROOT / "output/kabu_sys/bowl_now.csv", encoding="utf-8-sig")
    for c in ["4886", "2449", "4262", "7733"]:
        if c in s:
            hit = s[c][s[c]].index
            print(c, u.get(c), "直近でお椀型が出た日:", hit[-1].date() if len(hit) else "なし")


if __name__ == "__main__":
    main()
