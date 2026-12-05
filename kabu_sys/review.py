"""1トレードごとの分析（振り返り）.

各トレードについて
  R倍数        : 損益 ÷ 最初に決めた損切り幅（1R）。+2R = 損切り幅の2倍勝った
  MAE / MFE    : 保有中に一番含み損が大きかった時 / 一番含み益が大きかった時（R単位）
  利益の取りこぼし: 売った後10営業日の高値・安値（売るのが早すぎた / 損切り後に戻った）
を出し、全体の期待値（信頼区間つき）・条件別の成績・改善の仮説を出す。
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .config import OUT  # noqa: E402

plt.rcParams.update({"font.family": "IPAGothic", "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb",
                     "axes.edgecolor": "#e4e3df", "axes.grid": True, "grid.color": "#e4e3df",
                     "axes.spines.top": False, "axes.spines.right": False})
BLUE, RED, GRAY, GREEN = "#2a78d6", "#e34948", "#9a9893", "#1baf7a"
NUM_FEATURES = ["RSI", "CMF", "25日線乖離%", "75日線乖離%", "200日線乖離%", "ATR%", "3か月騰落%", "売買代金倍率",
                "業種スコア", "決算まで営業日", "保有日数"]
CAT_FEATURES = ["業種判定", "地合い", "OBV傾き", "売却理由", "ルール通り", "曜日", "業種"]


def enrich_trades(df: pd.DataFrame, ohlc) -> pd.DataFrame:
    """ohlc(code) -> DataFrame(Open/High/Low/Close)。R倍数・MAE・MFE・売却後の動きを付ける."""
    t = df[df["売日"].notna()].copy()
    out = []
    for _, r in t.iterrows():
        d = ohlc(r["コード"])
        buy, sell = float(r["買値"]), float(r["売値"])
        stop = r.get("損切り")
        atr_pct = r.get("ATR%")
        risk = buy - float(stop) if pd.notna(stop) and float(stop) < buy else \
            (2 * float(atr_pct) / 100 * buy if pd.notna(atr_pct) else 0.05 * buy)
        x = {"リスク(1R)%": risk / buy * 100, "損益%": (sell / buy - 1) * 100, "R": (sell - buy) / risk}
        if d is not None and not d.empty:
            h = d.loc[r["買日"]:r["売日"]]
            after = d.loc[r["売日"]:].iloc[1:11]
            if len(h):
                x["MAE_R"] = (h["Low"].min() - buy) / risk
                x["MFE_R"] = (h["High"].max() - buy) / risk
            if len(after):
                x["売却後10日 高値%"] = (after["High"].max() / sell - 1) * 100
                x["売却後10日 終値%"] = (after["Close"].iloc[-1] / sell - 1) * 100
                x["損切り後に買値まで戻った"] = bool(after["High"].max() >= buy) if sell < buy else np.nan
            x["保有日数"] = int(np.busday_count(pd.Timestamp(r["買日"]).date(), pd.Timestamp(r["売日"]).date()))
        out.append(x)
    t = t.reset_index(drop=True).join(pd.DataFrame(out))
    t["勝ち"] = t["R"] > 0
    t["曜日"] = pd.to_datetime(t["買日"]).dt.day_name(locale=None).str[:3]
    t["取りこぼし率"] = np.where(t["MFE_R"] > 0, 1 - t["R"].clip(lower=0) / t["MFE_R"], np.nan)
    return t


def summary(t: pd.DataFrame, n_boot: int = 5000, seed: int = 0) -> dict:
    r = t["R"].dropna().values
    n = len(r)
    if n == 0:
        return {"回数": 0}
    rng = np.random.default_rng(seed)
    boots = rng.choice(r, (n_boot, n)).mean(axis=1) if n >= 2 else np.array([r.mean()])
    win, loss = t.loc[t["勝ち"], "損益%"], t.loc[~t["勝ち"], "損益%"]
    sd = r.std(ddof=1) if n > 1 else np.nan
    need = (1.645 * sd / r.mean()) ** 2 if n > 1 and r.mean() > 0 else np.nan
    return {"回数": n, "勝率%": t["勝ち"].mean() * 100, "勝ち平均%": win.mean(), "負け平均%": loss.mean(),
            "PF": t.loc[t["R"] > 0, "R"].sum() / -t.loc[t["R"] < 0, "R"].sum() if (t["R"] < 0).any() else np.inf,
            "期待値(R)": r.mean(), "期待値90%下限(R)": np.percentile(boots, 5), "期待値90%上限(R)": np.percentile(boots, 95),
            "プラスである確率%": (boots > 0).mean() * 100,
            "判定に必要な回数(目安)": need, "平均保有日数": t["保有日数"].mean() if "保有日数" in t else np.nan}


def segments(t: pd.DataFrame, min_n: int = 10) -> pd.DataFrame:
    base = t["R"].mean()
    rows = []
    for col in NUM_FEATURES + CAT_FEATURES:
        if col not in t or t[col].notna().sum() < min_n:
            continue
        if col in NUM_FEATURES:
            try:
                b = pd.qcut(t[col], 3, duplicates="drop")
            except ValueError:
                continue
            groups = t.groupby(b, observed=True)
            labels = {g: f"{g.left:.1f}〜{g.right:.1f}" for g in b.cat.categories}
        else:
            groups = t.groupby(t[col].astype(str))
            labels = {}
        for g, x in groups:
            if len(x) < min_n:
                continue
            rows.append({"条件": col, "区分": labels.get(g, g), "回数": len(x), "勝率%": x["勝ち"].mean() * 100,
                         "期待値(R)": x["R"].mean(), "合計R": x["R"].sum(), "全体との差(R)": x["R"].mean() - base})
    s = pd.DataFrame(rows)
    if len(s):
        s["目立つ"] = np.where(s["全体との差(R)"].abs() >= 0.3, "★", "")
    return s


def diagnostics(t: pd.DataFrame) -> list[tuple[str, str, dict]]:
    """MAE/MFE から改善の仮説を出す: (所見, 仮説, lab で試す設定)."""
    out = []
    los = t[~t["勝ち"]]
    win = t[t["勝ち"]]
    if len(los) >= 5 and "MFE_R" in t:
        k = (los["MFE_R"] >= 1).mean()
        if k >= 0.25:
            out.append((f"負けトレードの{k * 100:.0f}%が、一度は+1R以上の含み益になっていた",
                        "+1Rに届いたら損切りを買値に上げる（トレーリング）", {"trail": True}))
    if len(los) >= 5 and "損切り後に買値まで戻った" in t:
        k = los["損切り後に買値まで戻った"].mean()
        if k >= 0.35:
            out.append((f"損切りした後、10営業日以内に買値まで戻ったのが{k * 100:.0f}%",
                        "損切り幅を広げる（2.5ATR・最大7%）", {"stop_atr": 2.5, "stop_max_pct": 0.07}))
    if len(win) >= 5 and "売却後10日 高値%" in t:
        k = (win["売却後10日 高値%"] >= 5).mean()
        if k >= 0.35:
            out.append((f"利確した後、10営業日以内にさらに+5%以上上がったのが{k * 100:.0f}%",
                        "利確目標を上げる（10〜15%、期限40日）",
                        {"target_min_pct": 0.10, "target_max_pct": 0.15, "time_stop_days": 40}))
    if "取りこぼし率" in t and t["取りこぼし率"].notna().sum() >= 10:
        k = t["取りこぼし率"].median()
        if k >= 0.6:
            out.append((f"含み益の最大値のうち、実際に取れたのは中央値で{(1 - k) * 100:.0f}%だけ",
                        "資金流出での早めの利確をやめる", {"extra": {"no_flow_exit": 1}}))
    seg = segments(t)
    if len(seg):
        for _, s in seg[(seg["目立つ"] == "★") & (seg["全体との差(R)"] < 0) & (seg["回数"] >= 15)].iterrows():
            if s["条件"] == "地合い" and s["区分"] == "悪化":
                out.append(("地合い悪化の時のエントリーが全体より大きく悪い", "地合い悪化の時はスイングの新規を止める",
                            {"extra": {"block_weak": 1}}))
            if s["条件"] == "業種判定" and s["区分"] == "中立":
                out.append(("業種が中立の時のエントリーが全体より悪い", "業種が資金流入中の時だけ買う",
                            {"sector_flow_swing": "inflow"}))
    return out


def report(t: pd.DataFrame, title: str, name: str, baseline: pd.DataFrame | None = None) -> str:
    OUT.mkdir(parents=True, exist_ok=True)
    s = summary(t)
    seg = segments(t)
    diag = diagnostics(t)
    md = [f"# {title}", "", f"作成: {pd.Timestamp.today():%Y-%m-%d}", ""]
    if s["回数"] == 0:
        return "\n".join(md + ["決済済みのトレードがまだない。"])
    md += ["## 全体", "", pd.Series(s).round(2).to_frame("値").to_markdown(), "",
           "- **期待値(R)**: 1回あたり、損切り幅の何倍を稼いでいるか。プラスなら続ける価値がある。",
           "- **90%の範囲**: 偶然のブレを考えた期待値の範囲。下限がプラスになるまでは「勝てると確定」ではない。",
           f"- **判定に必要な回数**: 今の勝ち方が本物か見分けるのに必要なトレード数の目安"
           f"（今 {s['回数']}回）。", ""]
    if baseline is not None and len(baseline) >= 20 and s["回数"] >= 5:
        rng = np.random.default_rng(0)
        bm = rng.choice(baseline["R"].dropna().values, (5000, s["回数"])).mean(axis=1)
        pct = (bm < s["期待値(R)"]).mean() * 100
        md += ["## バックテストとの比較", "",
               f"バックテストの期待値 {baseline['R'].mean():+.2f}R に対し、実際は {s['期待値(R)']:+.2f}R。"
               f"同じ回数をバックテストから選んだ場合の {pct:.0f}パーセンタイルの位置"
               "（10未満なら、ルールの守り方か相場環境がバックテストとずれている疑い）。", ""]
    md += ["## 売却理由別", "",
           t.groupby("売却理由").agg(回数=("R", "size"), 期待値R=("R", "mean"), 合計R=("R", "sum"),
                                  平均MFE_R=("MFE_R", "mean"), 平均MAE_R=("MAE_R", "mean")).round(2).to_markdown(), ""]
    if "ルール通り" in t and t["ルール通り"].nunique() > 1:
        md += ["## ルールを守ったトレード vs 破ったトレード", "",
               t.groupby("ルール通り")["R"].agg(["size", "mean", "sum"]).round(2).to_markdown(), ""]
    md += ["## 条件別の成績（★ = 全体より0.3R以上違う）", "",
           "多くの条件を同時に見ると、偶然いい区分が必ず出てくる。★はそのまま採用せず、下の仮説として lab で前半・後半の両方を確かめる。", "",
           seg.round(2).to_markdown(index=False) if len(seg) else "（回数が足りない）", "",
           "## 改善の仮説（lab で検証する候補）", ""]
    if diag:
        md += [f"{k + 1}. {a} → **{b}**　`{c}`" for k, (a, b, c) in enumerate(diag)]
    else:
        md.append("今の記録からは、はっきりした改善点は見つからない（回数が足りない可能性もある）。")
    _chart(t, name)
    md += ["", f"![MAE/MFE]({name}_mae_mfe.png)", "", f"![R推移]({name}_r_curve.png)", ""]
    cols = ["id", "コード", "銘柄", "買日", "売日", "買値", "売値", "売却理由", "R", "MAE_R", "MFE_R",
            "売却後10日 高値%", "業種判定", "地合い", "RSI", "CMF"]
    md += ["## 直近20トレード", "", t[[c for c in cols if c in t]].tail(20).round(2).to_markdown(index=False)]
    text = "\n".join(md)
    (OUT / f"{name}.md").write_text(text, encoding="utf-8")
    t.to_csv(OUT / f"{name}_trades.csv", index=False, encoding="utf-8-sig")
    return text


def _chart(t, name):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    c = np.where(t["勝ち"], BLUE, RED)
    axes[0].scatter(t["MAE_R"], t["R"], c=c, s=14, alpha=0.7)
    axes[0].set_xlabel("MAE（保有中の最大含み損, R）")
    axes[0].set_ylabel("結果（R）")
    axes[0].set_title("どこまで逆行して、どう終わったか", fontsize=10)
    axes[1].scatter(t["MFE_R"], t["R"], c=c, s=14, alpha=0.7)
    lim = np.nanmax([t["MFE_R"].max(), 1])
    axes[1].plot([0, lim], [0, lim], color=GRAY, lw=0.8, ls="--")
    axes[1].set_xlabel("MFE（保有中の最大含み益, R）")
    axes[1].set_title("取れたはずの利益（点線）と実際", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}_mae_mfe.png", dpi=130)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 3.4))
    ax.plot(range(1, len(t) + 1), t["R"].cumsum().values, color=BLUE, lw=1.4)
    ax.axhline(0, color=GRAY, lw=0.8)
    ax.set_xlabel("トレード回数")
    ax.set_ylabel("累計R")
    ax.set_title("累計R（右肩上がりなら優位性あり）", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}_r_curve.png", dpi=130)
    plt.close(fig)
