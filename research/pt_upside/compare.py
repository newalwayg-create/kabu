"""上げにも強いPTの比較: 今のPT / 土台(TOPIX)を足す / 土台＋守り＋攻め(モメンタム)。

python research/pt_upside/compare.py

- 今のPT: 2026-12 時点の保有9銘柄（取得額の比率）。※今選んだ銘柄で過去を見るので成績は甘めに出る（後知恵）。
- 土台: TOPIX ETF（1306、配当込み）。
- 攻め: 東証33業種の代表銘柄（research/sector33/universe.py、約160銘柄）から、毎月末に
  「12か月前→1か月前の騰落率」上位10銘柄を均等に持つ。その時点で分かる情報だけで選ぶので後知恵なし。
  入れ替えた分に片道0.1%のコストを引く。
- 各案は毎月末に比率を戻す。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research")); sys.path.insert(0, str(ROOT / "research/frontier"))
sys.path.insert(0, str(ROOT / "research/sector33"))
from data import clean  # noqa: E402
from universe import SECTORS  # noqa: E402

PT = {"7466.T": 7 * 1354, "9433.T": 3 * 2740, "2053.T": 3 * 1982, "2282.T": 3 * 2049, "4886.T": 3 * 2188,
      "6454.T": 5 * 1785, "4471.T": 6 * 1435, "8766.T": 14 * 556, "1803.T": 3 * 2285}
TOPIX, N225 = "1306.T", "^N225"
UNIV = sorted({c + ".T" for s in SECTORS.values() for c in s})
MOM_N, COST, START = 10, 0.001, "2019-01-01"
PLANS = {  # 名前: {要素: 比率}
    "案1 今のPT": {"pt": 1.0},
    "案2 土台40%＋今のPT60%": {"topix": 0.4, "pt": 0.6},
    "案3 土台40%＋守り35%＋攻め25%": {"topix": 0.4, "pt": 0.35, "mom": 0.25},
}
AN = 245


def load():
    tick = sorted(set(PT) | set(UNIV) | {TOPIX, N225})
    raw = yf.download(tick, start="2017-06-01", auto_adjust=True, progress=False, group_by="ticker")
    P = {}
    for t in tick:
        try:
            s = raw[t]["Close"].dropna()
        except KeyError:
            continue
        if len(s) > 100:
            P[t] = clean(s)
    P = pd.DataFrame(P)
    P = P.reindex(P[TOPIX].dropna().index).ffill(limit=3)
    return P


def momentum(P):
    """毎月末に上位銘柄を決め、翌月の日次リターン（コスト込み）を返す。"""
    R = P[UNIV if set(UNIV) <= set(P) else [u for u in UNIV if u in P]].pct_change(fill_method=None)
    me = P.groupby(P.index.to_period("M")).tail(1).index
    out, prev, picks = [], set(), {}
    for i in range(12, len(me) - 1):
        d0, d12, d1 = me[i], me[i - 12], me[i - 1]
        score = (P.loc[d1, R.columns] / P.loc[d12, R.columns] - 1).dropna()
        sel = list(score.sort_values(ascending=False).head(MOM_N).index)
        picks[d0] = sel
        g = R.loc[(R.index > d0) & (R.index <= me[i + 1]), sel].fillna(0)
        v = np.cumprod(1 + g.to_numpy(), axis=0).mean(axis=1)
        r = pd.Series(np.diff(np.concatenate([[1], v])) / np.concatenate([[1], v[:-1]]), index=g.index)
        turn = len(set(sel) - prev) / MOM_N if prev else 1.0
        r.iloc[0] -= 2 * COST * turn
        out.append(r); prev = set(sel)
    # 最後の月（月中）
    d0 = me[-1] if me[-1] != P.index[-1] else me[-2]
    return pd.concat(out), picks


def mix(parts: dict, w: dict):
    X = pd.DataFrame({k: parts[k] for k in w}).dropna()
    ws = np.array(list(w.values()))
    out = []
    for _, g in X.groupby(X.index.to_period("M")):
        v = np.cumprod(1 + g.to_numpy(), axis=0) @ ws
        out.append(pd.Series(np.diff(np.concatenate([[1], v])) / np.concatenate([[1], v[:-1]]), index=g.index))
    return pd.concat(out)


def stats(r, tpx):
    r = r.dropna(); t = tpx.reindex(r.index)
    nav = (1 + r).cumprod()
    mo = (1 + r).groupby(r.index.to_period("M")).prod() - 1
    mt = (1 + t).groupby(t.index.to_period("M")).prod() - 1
    up, dn = mt > 0, mt < 0
    yr = (1 + r).groupby(r.index.year).prod() - 1
    return {"年率": nav.iloc[-1] ** (AN / len(r)) - 1, "ボラ": r.std() * np.sqrt(AN),
            "シャープ": r.mean() / r.std() * np.sqrt(AN), "最大下落": (nav / nav.cummax() - 1).min(),
            "β": np.cov(r, t)[0, 1] / t.var(),
            "上げ取込": mo[up].mean() / mt[up].mean(), "下げ取込": mo[dn].mean() / mt[dn].mean(),
            "TOPIXに勝った月": (mo > mt).mean(), "年別": yr}


def main():
    P = load()
    R = P.pct_change(fill_method=None)
    w = pd.Series(PT) / sum(PT.values())
    pt = mix({k: R[k] for k in PT}, dict(w))
    mom, picks = momentum(P)
    parts = {"pt": pt, "topix": R[TOPIX], "mom": mom}
    series = {k: mix(parts, v) for k, v in PLANS.items()}
    series["（参考）攻めだけ"] = mom
    series["（参考）TOPIX"] = R[TOPIX]
    series["（参考）日経平均"] = R[N225]
    start = max([pd.Timestamp(START)] + [v.dropna().index[0] for v in series.values()])
    first_m = (start + pd.offsets.MonthBegin(0)).normalize()  # 月の途中なら翌月初からにそろえる
    series = {k: v.loc[first_m:].dropna() for k, v in series.items()}
    idx = series["案1 今のPT"].index
    series = {k: v.reindex(idx).fillna(0) for k, v in series.items()}
    tpx = series["（参考）TOPIX"]
    S = {k: stats(v, tpx) for k, v in series.items()}

    print(f"期間 {idx[0].date()}〜{P.index[-1].date()}  月次で見た上げ・下げ取込率（TOPIXが上げた月/下げた月の平均比）\n")
    hdr = ["年率", "ボラ", "シャープ", "最大下落", "β", "上げ取込", "下げ取込", "TOPIXに勝った月"]
    df = pd.DataFrame({k: {h: v[h] for h in hdr} for k, v in S.items()}).T
    fmt = {h: "{:.1%}" for h in hdr}; fmt["シャープ"] = "{:.2f}"; fmt["β"] = "{:.2f}"
    df.loc["（参考）TOPIX", "TOPIXに勝った月"] = np.nan
    print(df.apply(lambda c: c.map(lambda x: "—" if pd.isna(x) else fmt[c.name].format(x))).to_string())
    print("\n年別リターン")
    print(pd.DataFrame({k: v["年別"] for k, v in S.items()}).T.map("{:+.1%}".format).to_string())

    # 局面別: TOPIXの強い上げ局面・急落局面
    phases = {"2023年の上げ(1/4〜6/30)": ("2023-01-04", "2023-06-30"), "2024年前半の上げ(1/4〜3/22)": ("2024-01-04", "2024-03-22"),
              "2024年8月の急落(7/31〜8/5)": ("2024-07-31", "2024-08-05"), "2025年4月の関税ショック(3/27〜4/7)": ("2025-03-27", "2025-04-07"),
              "2025年4月〜の戻り(4/8〜10/31)": ("2025-04-08", "2025-10-31"), "直近(2026/12/12〜)": ("2026-12-12", str(P.index[-1].date()))}
    print("\n局面別")
    print(pd.DataFrame({ph: {k: (1 + v.loc[a:b]).prod() - 1 for k, v in series.items()} for ph, (a, b) in phases.items()})
          .map("{:+.1%}".format).to_string())

    names = {c + ".T": n for s in SECTORS.values() for c, n in s.items()}
    last = max(picks)
    print(f"\n攻め枠の今の選定（{last.date()} 月末時点）:", "、".join(names.get(t, t) for t in picks[last]))


if __name__ == "__main__":
    main()
