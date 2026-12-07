"""相場サイクルの考え方を日本の33業種データで確かめる（2015〜2026年、代表161銘柄）。

1. 業種ごとの「景気感応度（TOPIXへのβ）」と「金利感応度（国内債券ETF 2510 の逆向き＝金利上昇への感応度）」
2. 4局面への業種の割り当てが、その感応度と合っているか
3. 業種の相対リターンで作った時計が「時計回り」に回るか
4. 業種の資金流入シグナル（相対リターン・売買代金の急増）が翌週・翌月の相対リターンを予測するか
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kabu_cycle.phases import SECTORS  # noqa: E402
from kabu_cycle.clean import clean_close, returns  # noqa: E402

# 最初の版（手で割り当てた4局面）。検証のために残す
R = 0.7071
PHASES = {
    "kinyu": {"label": "金融", "vec": (-R, R), "sectors": ["情報・通信業", "サービス業", "不動産業", "精密機器", "電気機器", "証券、商品先物取引業"]},
    "gyoseki": {"label": "業績", "vec": (R, R), "sectors": ["機械", "鉄鋼", "非鉄金属", "化学", "輸送用機器", "卸売業", "海運業", "ガラス・土石製品", "ゴム製品", "繊維製品", "パルプ・紙"]},
    "gyaku_kinyu": {"label": "逆金融", "vec": (R, -R), "sectors": ["銀行業", "保険業", "その他金融業", "鉱業", "石油・石炭製品"]},
    "gyaku_gyoseki": {"label": "逆業績", "vec": (-R, -R), "sectors": ["食料品", "医薬品", "電気・ガス業", "陸運業", "小売業"]},
}

raw = pd.read_pickle(ROOT / "data/research/cycle/raw.pkl")
C, V = raw["Close"], raw["Volume"]
C = C[C.index >= "2015-01-01"]
r = returns(C, etfs=["1306.T", "1321.T", "2510.T"])
TO = (clean_close(C) * V).fillna(0)  # 売買代金

sec_r = pd.DataFrame({s: r[[c + ".T" for c in cs]].mean(axis=1) for s, cs in SECTORS.items()})
sec_to = pd.DataFrame({s: TO[[c + ".T" for c in cs]].sum(axis=1) for s, cs in SECTORS.items()}).replace(0, np.nan)
mkt = r["1306.T"]
ex = sec_r.sub(mkt, axis=0)

def wk(x):  # 週次の複利
    return (1 + x).resample("W-FRI").prod() - 1

out = []
P = lambda *a: out.append(" ".join(str(x) for x in a))

# ---------- 1. 感応度 ----------
W = pd.DataFrame({s: wk(sec_r[s]) for s in SECTORS}).dropna(how="all")
wm, wb = wk(mkt), wk(r["2510.T"])
dtnx = C["^TNX"].resample("W-FRI").last().diff()
rows = []
for s in SECTORS:
    d = pd.concat([W[s] - wm, wm, -wb, dtnx], axis=1, keys=["y", "m", "rate", "us"]).dropna()
    d = d[d.index >= "2018-01-01"]
    X = np.column_stack([np.ones(len(d)), d.m, d.rate])
    b, *_ = np.linalg.lstsq(X, d.y, rcond=None)
    res = d.y - X @ b
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * res.var(ddof=3))
    rows.append({"業種": s, "市場β": round(1 + b[1], 2), "金利β": round(b[2], 2), "金利t": round(b[2] / se[2], 1),
                 "米金利相関": round(d.y.corr(d.us), 2)})
sens = pd.DataFrame(rows).set_index("業種")
phase_of = {s: p["label"] for k, p in PHASES.items() for s in p["sectors"]}
sens["今の局面"] = [phase_of.get(s, "—") for s in sens.index]
P("## 1. 業種の感応度（週次、2018-2026。金利β=国内債券ETFが1%下げた週の超過リターン%）")
P(sens.sort_values("金利β").to_markdown())
P()
P("局面ごとの平均:")
P(sens.groupby("今の局面")[["市場β", "金利β"]].mean().round(2).to_markdown())

# ---------- 2. 感応度は時期で変わるか（前半 2018-2022 / 後半 2023-2026） ----------
def betas(lo, hi):
    out_ = {}
    for s in SECTORS:
        d = pd.concat([W[s] - wm, wm, -wb], axis=1, keys=["y", "m", "rate"]).dropna()
        d = d[(d.index >= lo) & (d.index < hi)]
        X = np.column_stack([np.ones(len(d)), d.m, d.rate])
        b, *_ = np.linalg.lstsq(X, d.y, rcond=None)
        out_[s] = (1 + b[1], b[2])
    return pd.DataFrame(out_, index=["市場β", "金利β"]).T
b1, b2 = betas("2018-01-01", "2023-01-01"), betas("2023-01-01", "2027-01-01")
cmp_ = pd.concat([b1, b2], axis=1, keys=["2018-22", "2023-26"]).round(2)
P("\n## 2. 感応度の時期による変化")
P(f"業種の並びの一致（順位相関）: 市場β {stats.spearmanr(b1['市場β'], b2['市場β'])[0]:.2f}、金利β {stats.spearmanr(b1['金利β'], b2['金利β'])[0]:.2f}")
P(cmp_.sort_values(("2023-26", "金利β")).to_markdown())
# 金利と円: 債券ETFが下がる（金利上昇）週に、輸出株（輸送用機器・機械）は?
P()

# ---------- 3. 回転の向き ----------
def clock_vec(exr, vecs, n=20, smooth=5):
    lv = (1 + exr.fillna(0)).cumprod()
    e = lv / lv.shift(n) - 1
    x = sum(e[k] * vecs[k][0] for k in vecs); y = sum(e[k] * vecs[k][1] for k in vecs)
    v = pd.DataFrame({"x": x, "y": y}).dropna().ewm(span=smooth).mean()
    return v
phase_ex = pd.DataFrame({k: ex[p["sectors"]].mean(axis=1) for k, p in PHASES.items()})
v = clock_vec(phase_ex, {k: p["vec"] for k, p in PHASES.items()})
ang = np.unwrap(np.arctan2(v.y, v.x))
for step in (5, 20):
    da = pd.Series(ang, index=v.index).diff(step).dropna().iloc[::step]
    cw = (da < 0).mean()  # 時計回り = 角度が減る
    P(f"\n## 3. 回転の向き（{step}日ごと、n={len(da)}）: 時計回り {cw:.0%}、二項検定 p={stats.binomtest(int((da<0).sum()), len(da)).pvalue:.2f}")
tot = (ang[-1] - ang[0]) / (2 * np.pi)
P(f"2015〜2026の累計回転: {tot:+.1f}周（マイナス=時計回り）")

# ---------- 4. シグナルの予測力（33業種の横断） ----------
lv = (1 + ex.fillna(0)).cumprod()
def ic_test(sig, fwd, step, label):
    ics = []
    for t in range(0, len(sig) - 1, step):
        a, b = sig.iloc[t], fwd.iloc[t]
        m = a.notna() & b.notna()
        if m.sum() > 20:
            ics.append((sig.index[t], stats.spearmanr(a[m], b[m])[0]))
    s = pd.Series(dict(ics))
    h1, h2 = s[s.index < "2021-01-01"], s[s.index >= "2021-01-01"]
    t = lambda z: z.mean() / z.std() * np.sqrt(len(z))
    return {"シグナル": label, "IC平均": round(s.mean(), 3), "t": round(t(s), 1),
            "前半(〜2020)": round(h1.mean(), 3), "t1": round(t(h1), 1), "後半(2021〜)": round(h2.mean(), 3), "t2": round(t(h2), 1), "回数": len(s)}

f5 = lv.shift(-5) / lv - 1
f21 = lv.shift(-21) / lv - 1
def past(n, skip=0): return lv.shift(skip) / lv.shift(n) - 1
tor = lambda a, b: sec_to.rolling(a, min_periods=a // 2).mean() / sec_to.rolling(b, min_periods=b // 2).mean().shift(a)
res = []
for lab, sig in [("1日 相対", past(1)), ("1週 相対", past(5)), ("1ヶ月 相対", past(21)), ("3ヶ月 相対", past(63)),
                 ("6ヶ月(直近1ヶ月除く)", past(126, 21)), ("12ヶ月(直近1ヶ月除く)", past(252, 21))]:
    res.append(ic_test(sig, f5, 5, lab + " → 翌週"))
    res.append(ic_test(sig, f21, 21, lab + " → 翌月"))
# 売買代金の急増（資金の集まり方）
for lab, sig, fw, st in [("売買代金 1週/過去3ヶ月", tor(5, 63), f5, 5), ("売買代金 1ヶ月/過去6ヶ月", tor(21, 126), f21, 21)]:
    res.append(ic_test(sig, fw, st, lab + (" → 翌週" if st == 5 else " → 翌月")))
# 価格×売買代金: 上げ+代金増=流入
for lab, n, b, fw, st in [("流入スコア 週", 5, 63, f5, 5), ("流入スコア 月", 21, 126, f21, 21)]:
    pr = past(n).rank(axis=1, pct=True) - 0.5
    vr = np.log(tor(n, b)).rank(axis=1, pct=True)
    res.append(ic_test(pr * vr, fw, st, lab + (" → 翌週" if st == 5 else " → 翌月")))
    # Lee-Swaminathan型: 代金が増えずに上がった業種
    res.append(ic_test(pr * (1 - vr), fw, st, lab.replace("流入スコア", "静かな上昇") + (" → 翌週" if st == 5 else " → 翌月")))
P("\n## 4. 33業種の横断で、シグナルが次の相対リターンを当てるか（順位相関IC、重ならない期間）")
P(pd.DataFrame(res).to_markdown(index=False))

# ---------- 5. 上位5業種の成績（月次リバランス、対TOPIX） ----------
def top5(sig, label, k=5):
    rets = []
    idx = list(range(252, len(lv) - 21, 21))
    for t in idx:
        s = sig.iloc[t].dropna()
        if len(s) < 25: continue
        top, bot = s.nlargest(k).index, s.nsmallest(k).index
        rets.append((lv.index[t], f21.iloc[t][top].mean(), f21.iloc[t][bot].mean()))
    d = pd.DataFrame(rets, columns=["d", "top", "bot"]).set_index("d")
    ann = lambda z: z.mean() * 12 * 100
    tt = lambda z: z.mean() / z.std() * np.sqrt(len(z))
    return {"シグナル": label, "上位5 年率(対TOPIX)": round(ann(d.top), 1), "t": round(tt(d.top), 1),
            "下位5 年率": round(ann(d.bot), 1), "上位-下位": round(ann(d.top - d.bot), 1), "t(差)": round(tt(d.top - d.bot), 1), "月数": len(d)}
P("\n## 5. 毎月、上位5業種を持った場合（等ウェイト、手数料なし）")
P(pd.DataFrame([top5(past(21), "1ヶ月 相対"), top5(past(63), "3ヶ月 相対"), top5(past(126, 21), "6-1ヶ月"),
                top5(past(252, 21), "12-1ヶ月"), top5(tor(21, 126), "売買代金急増(月)")]).to_markdown(index=False))

txt = "\n".join(out)
(Path(__file__).parent / "results.md").write_text(txt, encoding="utf-8")
print(txt)
sens.to_csv(Path(__file__).parent / "sensitivity.csv")

# ---------- 6. 新しい時計（業種の位置を直近3年の感応度で測る、先読みなし）の回り方 ----------
from kabu_cycle.compute import sensitivities, _vec  # noqa: E402
lvx = (1 + ex.fillna(0)).cumprod()
e20 = (lvx / lvx.shift(20) - 1) * 100
pts = []
months = pd.date_range("2021-01-01", r.index[-1], freq="MS")
for i, m0 in enumerate(months):
    m1 = months[i + 1] if i + 1 < len(months) else r.index[-1] + pd.Timedelta(days=1)
    hist = r.index < m0
    co = sensitivities(sec_r[hist], mkt[hist], r["2510.T"][hist])
    seg = e20[(e20.index >= m0) & (e20.index < m1)]
    pts.append(_vec(seg, co))
vn = pd.concat(pts).dropna().ewm(alpha=2 / 6, adjust=False).mean()
angn = np.unwrap(np.arctan2(vn.y, vn.x))
outs = ["\n## 6. 新しい時計（2021〜、業種の位置は毎月その時点の過去3年で測る）"]
for step in (5, 20):
    da = pd.Series(angn, index=vn.index).diff(step).dropna().iloc[::step]
    outs.append(f"{step}日ごと n={len(da)}: 時計回り {(da < 0).mean():.0%}、p={stats.binomtest(int((da < 0).sum()), len(da)).pvalue:.2f}")
outs.append(f"累計回転: {(angn[-1] - angn[0]) / (2 * np.pi):+.1f}周")
q = pd.Series([("金融" if x < 0 else "業績") if y >= 0 else ("逆業績" if x < 0 else "逆金融") for x, y in zip(vn.x, vn.y)], index=vn.index)
runs = (q != q.shift()).cumsum()
outs.append(f"1つの型にとどまる日数: 中央値 {q.groupby(runs).size().median():.0f}日、平均 {q.groupby(runs).size().mean():.1f}日（型の変わり目 {runs.max()}回）")
trans = pd.crosstab(q.groupby(runs).first().shift(), q.groupby(runs).first())
outs.append("型の移り変わり（行=前、列=次）:\n" + trans.to_markdown())
print("\n".join(outs))
with open(Path(__file__).parent / "results.md", "a", encoding="utf-8") as f:
    f.write("\n".join(outs) + "\n")
