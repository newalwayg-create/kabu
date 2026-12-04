"""シミュレーション一式を実行してレポートを出力する.

    python -m kabu_sys simulate      # バックテスト + 新卒シナリオ + 将来のモンテカルロ
    python -m kabu_sys screen        # 今月の候補（コアの割安銘柄・スイングのシグナル）
"""
from __future__ import annotations

import dataclasses

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import backtest as B  # noqa: E402
from .config import OUT, Rules  # noqa: E402
from .data import get_all, load_cached, universe  # noqa: E402
from .fundamentals import fetch_all, screen  # noqa: E402
from .portfolio import expected_returns, ledoit_wolf, metrics  # noqa: E402

plt.rcParams.update({"font.family": "IPAGothic", "axes.titleweight": "normal", "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb",
                     "axes.edgecolor": "#e4e3df", "axes.grid": True, "grid.color": "#e4e3df",
                     "axes.spines.top": False, "axes.spines.right": False})
COL = {"戦略": "#2a78d6", "コアのみ": "#1baf7a", "TOPIX ETF": "#9a9893", "高配当ETF": "#eda100", "入金累計": "#52514e"}

START = "2017-07-01"  # 高配当ETF(1489)の上場後から比較
FIXED = 5_000_000


def _flows(d):
    return d["入金累計"].diff().fillna(0) - d["引出累計"].diff().fillna(0)


def _fmt(x, d=1):
    return f"{x:,.{d}f}"


def load(rules: Rules):
    u, prices, earn = get_all()
    fund = screen(fetch_all([c for c in u if c in prices]), rules)
    return u, prices, earn, fund


# ------------------------------------------------------------------ モンテカルロ
def monte_carlo(monthly_r: np.ndarray, contrib: float, bonus: float, need: float, months: int = 180,
                n: int = 5000, block: int = 12, seed: int = 0, shift: float = 0.0) -> dict:
    """過去の月次リターン（税引後）を12か月ブロックで並べ替えて将来を作る.

    到達判定: 元本が need（= 年36万円 ÷ 想定年率）に届いた月。
    12か月の利益だけで判定すると、ボラが大きいぶん「たまたま良かった1年」で到達扱いになるため。
    """
    rng = np.random.default_rng(seed)
    r = monthly_r + shift
    L = len(r)
    reach = np.full(n, np.nan)
    caps = np.zeros((n, months))
    for k in range(n):
        path = []
        while len(path) < months:
            s = rng.integers(0, L - block)
            path.extend(r[s:s + block])
        path = np.array(path[:months])
        cap = 0.0
        for m in range(months):
            c = contrib + (bonus if m % 12 in (2, 8) else 0)  # 4月入社 → 6月・12月がボーナス
            cap = cap * (1 + path[m]) + c
            caps[k, m] = cap
            if np.isnan(reach[k]) and cap >= need:
                reach[k] = m + 1
    return {"reach": reach, "caps": caps}


def run_all():
    OUT.mkdir(parents=True, exist_ok=True)
    base = Rules(start=START)
    u, prices, earn, fund = load(base)
    P = B.build_panel(prices, earn, fund, base)
    names = universe()
    md = []

    # ---- 1. 固定資金500万円でのバックテスト（配分の比較）
    variants = {"戦略(コア60/スイング40)": 0.6, "戦略(コア80/スイング20)": 0.8, "コアのみ": 1.0}
    fixed = {}
    for k, cs in variants.items():
        r = dataclasses.replace(base, initial_cash=FIXED, monthly_contribution=0, core_share=cs,
                                max_swing_positions=4 if cs < 1 else 0)
        fixed[k] = B.run(P, r)
    rows = []
    for k, res in fixed.items():
        st = B.stats(res["daily"]["総資産"], _flows(res["daily"]), base.rf)
        mi = res["months"]["税引後所得"]
        rows.append({"案": k, **{kk: v for kk, v in st.items() if kk != "月次リターン"},
                     "最終資産(万円)": res["daily"]["総資産"].iloc[-1] / 1e4,
                     "税引後所得 月平均(万円)": mi.mean() / 1e4})
    bm = {}
    for tk, lab in [("1306.T", "TOPIX ETF"), ("1489.T", "高配当ETF")]:
        r = dataclasses.replace(base, initial_cash=FIXED, monthly_contribution=0)
        eq = B.benchmark(prices, tk, r, P.cal)
        bm[lab] = eq
        st = B.stats(eq, pd.Series(0.0, eq.index), base.rf)
        rows.append({"案": lab + "（買って持つだけ）", **{kk: v for kk, v in st.items() if kk != "月次リターン"},
                     "最終資産(万円)": eq.iloc[-1] / 1e4, "税引後所得 月平均(万円)": np.nan})
    tab = pd.DataFrame(rows).set_index("案")
    tab.round(2).to_csv(OUT / "backtest_fixed.csv", encoding="utf-8-sig")

    # スイングの成績（前半・後半）
    main = fixed["戦略(コア60/スイング40)"]
    tr = main["trades"]
    sw = tr[tr["区分"].str.startswith("スイング売")].copy()
    sw_rows = []
    for lab, m in [("2017-2021", sw["日付"] < "2022-01-01"), ("2022-2026", sw["日付"] >= "2022-01-01"), ("全期間", sw["日付"].notna())]:
        s = sw[m]
        sw_rows.append({"期間": lab, "回数": len(s), "勝率%": (s["損益"] > 0).mean() * 100,
                        "平均損益%": s["損益%"].mean(), "損益合計(万円)": s["損益"].sum() / 1e4,
                        "平均保有日数": s["保有日数"].mean()})
    swt = pd.DataFrame(sw_rows).set_index("期間")
    exits = sw.groupby("区分")["損益"].agg(["count", "sum"]).rename(columns={"count": "回数", "sum": "損益(円)"})
    # ウォークフォワード: 前半(2017-2021)と後半(2022-)でルール違いを比べる
    wf_variants = {"基本": {}, "損切り広め(2.5ATR/7%)": dict(stop_atr=2.5, stop_max_pct=0.07),
                   "RSI35-50": dict(rsi_low=35, rsi_high=50), "資金流出exitなし": dict(extra={"no_flow_exit": 1}),
                   "利確広め(10-15%/40日)": dict(target_min_pct=0.10, target_max_pct=0.15, time_stop_days=40),
                   "損切り広め+RSI35-50": dict(stop_atr=2.5, stop_max_pct=0.07, rsi_low=35, rsi_high=50),
                   "RSI40-55": dict(rsi_low=40, rsi_high=55)}
    wf_rows = []
    for k, v in wf_variants.items():
        r = dataclasses.replace(base, initial_cash=FIXED, monthly_contribution=0, **v)
        t_ = B.run(P, r)["trades"]
        s_ = t_[t_["区分"].str.startswith("スイング売")]
        row = {"案": k}
        for lab, m in [("前半", s_["日付"] < "2022-01-01"), ("後半", s_["日付"] >= "2022-01-01")]:
            row[f"{lab} 回数"] = int(m.sum())
            row[f"{lab} 平均%"] = s_.loc[m, "損益%"].mean()
            row[f"{lab} 損益(万円)"] = s_.loc[m, "損益"].sum() / 1e4
        wf_rows.append(row)
    wf = pd.DataFrame(wf_rows).set_index("案")
    both = wf[(wf["前半 損益(万円)"] > 0) & (wf["後半 損益(万円)"] > 0)]
    wf_note = ("前半・後半の両方でプラスだった案: " + "、".join(both.index) + "（ただし後付けで選ぶと過剰適合になる）"
               if len(both) else "**前半・後半の両方でプラスになった案はなかった。**")
    tr.to_csv(OUT / "trades.csv", index=False, encoding="utf-8-sig")
    rb = main["rebal"]
    rb.to_csv(OUT / "rebalance_metrics.csv", index=False, encoding="utf-8-sig")

    # ---- 2. 新卒シナリオ（過去に当てはめる）: 2017年7月から毎月入金
    best_key = max(["戦略(コア60/スイング40)", "戦略(コア80/スイング20)", "コアのみ"], key=lambda k: tab.loc[k, "シャープ"])
    best_cs = variants[best_key]
    replay = {}
    for c in (30_000, 50_000, 80_000):
        r = dataclasses.replace(base, monthly_contribution=c, core_share=best_cs,
                                max_swing_positions=4 if best_cs < 1 else 0)
        res = B.run(P, r)
        d = res["daily"]
        mon = d.resample("ME").last()
        prof = (mon["総資産"].diff() - mon["入金累計"].diff()).rolling(12).mean()
        hit = prof[prof >= 30_000]
        inc12 = res["months"]["税引後所得"].rolling(12).mean()
        hit_inc = inc12[inc12 >= 30_000]
        etf = B.benchmark(prices, "1306.T", r, P.cal)
        replay[c] = {"res": res, "etf": etf}
        replay[c]["row"] = {
            "毎月入金(万円)": c / 1e4, "入金累計(万円)": d["入金累計"].iloc[-1] / 1e4,
            "最終資産(万円)": d["総資産"].iloc[-1] / 1e4, "TOPIX ETFなら(万円)": etf.iloc[-1] / 1e4,
            "月3万到達(資産増ベース)": hit.index[0].strftime("%Y-%m") if len(hit) else "未到達",
            "月3万到達(配当+確定益ベース)": str(hit_inc.index[0]) if len(hit_inc) else "未到達",
            "直近12か月の月平均 資産増(万円)": prof.iloc[-1] / 1e4,
            "直近12か月の月平均 配当+確定益(万円)": inc12.iloc[-1] / 1e4,
        }
    rp = pd.DataFrame([v["row"] for v in replay.values()]).set_index("毎月入金(万円)")

    # ---- 3. 将来のモンテカルロ（4月入社・元手0円から）
    st_best = B.stats(fixed[best_key]["daily"]["総資産"], _flows(fixed[best_key]["daily"]), base.rf)
    mr = st_best["月次リターン"].values
    mu_hist = (1 + mr).prod() ** (12 / len(mr)) - 1
    # 控えめ: 年率5%に下方修正（2023-26年の日本株・高配当株の強い上昇は繰り返さない前提）
    shift = (1.05 ** (1 / 12) - 1) - ((1 + mu_hist) ** (1 / 12) - 1)
    mc_rows, mc_paths, mc_need = [], {}, {}
    for lab, sh, ann in [("過去並み(年%.1f%%)" % (mu_hist * 100), 0.0, mu_hist), ("控えめ(年5%)", shift, 0.05)]:
        need = 360_000 / ann
        mc_need[lab] = need
        for c, bonus in [(30_000, 0), (50_000, 0), (50_000, 150_000), (80_000, 0), (80_000, 200_000)]:
            mc = monte_carlo(mr, c, bonus, need, shift=sh)
            reach = mc["reach"]
            yrs = reach / 12
            key = f"{c // 10000}万" + (f"+賞与{bonus // 10000}万×2" if bonus else "")
            mc_paths[(lab, key)] = mc["caps"]
            mc_rows.append({"前提": lab, "必要元本(万円)": need / 1e4, "毎月入金": key,
                            "到達年数(中央値)": np.nanmedian(yrs) if np.isfinite(yrs).any() else np.nan,
                            "5年以内%": np.mean(reach <= 60) * 100, "10年以内%": np.mean(reach <= 120) * 100,
                            "15年以内%": np.mean(reach <= 180) * 100,
                            "5年後の資産(中央値・万円)": np.median(mc["caps"][:, 59]) / 1e4,
                            "10年後の資産(中央値・万円)": np.median(mc["caps"][:, 119]) / 1e4})
    mct = pd.DataFrame(mc_rows)
    mct.round(1).to_csv(OUT / "montecarlo.csv", index=False, encoding="utf-8-sig")

    # ---- 4. グラフ
    _charts(fixed, bm, replay, mc_paths, mc_need, rb, best_key)

    # ---- 5. 今月の候補
    live = screen_now(P, fund, names, base)

    # ---- レポート
    need = 360_000 / np.array([0.04, 0.05, 0.08, 0.10])
    md += [
        "# 月3万円（税引後）運用シミュレーション",
        "",
        f"作成: {pd.Timestamp.today():%Y-%m-%d}　データ: Yahoo Finance（日足 {P.cal[0]:%Y-%m}〜{P.cal[-1]:%Y-%m-%d}）　"
        f"対象: 東証{len(P.codes) - 1}銘柄（うちファンダ合格 {int(fund['ファンダ合格'].sum())}）",
        "",
        "## 結論",
        "",
        *_conclusion(tab, swt, rp, mct, best_key, mu_hist),
        "",
        "## 1. 戦略の実力（2017年7月〜・元手500万円・入金なし）",
        "",
        tab.round(2).to_markdown(),
        "",
        "- 年率リターン・シャープは入出金の影響を除いた時間加重。税金（特定口座分）は年末に差し引き済み。",
        "- 税引後所得 = 配当 + 確定した売買損益（含み益は入らない）。",
        "",
        "![資産推移](equity_fixed.png)",
        "",
        "### スイングの成績（コア60/スイング40の場合）",
        "",
        swt.round(2).to_markdown(),
        "",
        exits.to_markdown(),
        "",
        "### ルールを変えた場合の比較（ウォークフォワード: 前半=2017-2021 / 後半=2022-）",
        "",
        wf.round(2).to_markdown(),
        "",
        wf_note + " 損切り幅やRSIの範囲を変えても安定しないので、スイングで勝てる根拠は今のところ見つかっていない。",
        "",
        "### 毎回のシャープレシオと分散（給料日ごとの買い増し時点）",
        "",
        rb.assign(日付=rb["日付"].dt.strftime("%Y-%m-%d")).tail(6)[["日付", "銘柄数", "期待リターン%", "ボラ%", "シャープ", "分散比率", "リスク実効銘柄数",
                    "平均相関", "最大相関", "最大銘柄比率%", "最大業種比率%"]].round(2).to_markdown(index=False),
        "",
        "![シャープと分散](rebalance_metrics.png)",
        "",
        "## 2. 新卒シナリオを過去に当てはめると（2017年7月から毎月入金、元手0円）",
        "",
        f"配分: {best_key}",
        "",
        rp.round(1).to_markdown(),
        "",
        "![積立推移](replay.png)",
        "",
        "## 3. これから（元手0円・4月入社から）月3万円に届くまで",
        "",
        "過去の月次リターン（税引後）を12か月単位でランダムに並べ替え、5,000通りの将来を作成。"
        "到達 = 元本が「年36万円 ÷ 想定年率」に届いた時点（その後は平均的な年なら月3万円を出せる）。",
        "",
        mct.round(1).to_markdown(index=False),
        "",
        "![モンテカルロ](montecarlo.png)",
        "",
        "### 必要な元本の目安（年36万円 ÷ 税引後リターン）",
        "",
        "| 税引後リターン | 4% | 5% | 8% | 10% |",
        "|---|---|---|---|---|",
        "| 必要元本 | " + " | ".join(f"{x / 1e4:,.0f}万円" for x in need) + " |",
        "",
        "## 4. 今月の候補（参考・売買推奨ではない）",
        "",
        live,
        "",
        "## 5. ルール一覧（すべて kabu_sys/config.py で変更可）",
        "",
        RULES_MD,
        "",
        "## 6. このシミュレーションの限界",
        "",
        LIMITS_MD,
    ]
    (OUT / "report.md").write_text("\n".join(md), encoding="utf-8")
    return tab, swt, rp, mct


def _conclusion(tab, swt, rp, mct, best_key, mu_hist):
    t = tab
    s = swt.loc["全期間"]

    def mc(key, past):
        q = mct[(mct["毎月入金"] == key) & (mct["前提"].str.startswith("過去") == past)].iloc[0]
        return q

    a, b, c8 = mc("5万", True), mc("5万", False), mc("8万+賞与20万×2", False)
    core, topix, hd = t.loc["コアのみ"], t.loc["TOPIX ETF（買って持つだけ）"], t.loc["高配当ETF（買って持つだけ）"]
    return [
        f"1. **最初から月3万円は出ない。何年で届くかは手法より入金額で決まる。**"
        f"必要な元本は、過去並みのリターン（税引後で年{mu_hist * 100:.1f}%）なら約{a['必要元本(万円)']:.0f}万円、"
        f"控えめ（年5%）なら約{b['必要元本(万円)']:.0f}万円。"
        f"毎月5万円の入金だと到達まで中央値 {a['到達年数(中央値)']:.1f}年（過去並み）〜{b['到達年数(中央値)']:.1f}年（控えめ）。"
        f"毎月8万円＋賞与20万円×2なら、控えめでも {c8['到達年数(中央値)']:.1f}年。",
        f"2. **利益の中心はコア（高配当・NISA）。ただし、高配当ETFに勝てるほどではない。**"
        f"コアのみ: 年率 {core['年率リターン%']:.1f}% / シャープ {core['シャープ']:.2f} / 最大下落 {core['最大下落%']:.0f}%。"
        f"高配当ETF: 年率 {hd['年率リターン%']:.1f}% / シャープ {hd['シャープ']:.2f} / 最大下落 {hd['最大下落%']:.0f}%。"
        f"TOPIX ETF: 年率 {topix['年率リターン%']:.1f}% / シャープ {topix['シャープ']:.2f}。"
        "個別株を選ぶ効果は、リターンを上げることより下落を浅くすることに出ている。"
        "しかも財務の選別に今の数値を使っている（後知恵）ので、実際の成績はこれより下がりやすい。",
        f"3. **スイングは今のルールでは稼げていない**（{int(s['回数'])}回・勝率 {s['勝率%']:.0f}%・1回平均 {s['平均損益%']:+.2f}%・"
        f"合計 {s['損益合計(万円)']:+.1f}万円）。ルールを変えても前半と後半で成績がそろわず、優位性があるとは言えない。"
        f"シャープが最も高かった配分は「{best_key}」で、これはスイング用の資金が現金のまま置かれ、値動きが小さくなったため。",
        "4. **おすすめの進め方**: ①最初の1〜2年は入金の8割をコアへ（割安な個別株、なければ高配当ETFで待機）。"
        "②スイングは、100株単位で買える残高（目安50万円）になってから少額で始め、30回分の実績がプラスなら比率を上げる。"
        "③月3万円は、過去12か月の税引後所得が月平均3万円を超えてから引き出す（お小遣い）。",
    ]


def _charts(fixed, bm, replay, mc_paths, mc_need, rb, best_key):
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for k, res in fixed.items():
        ax.plot(res["daily"]["総資産"] / 1e4, lw=1.6 if "コアのみ" in k else 1.2, label=k,
                color=COL["コアのみ"] if "コアのみ" in k else (COL["戦略"] if "60" in k else "#7fb0e8"))
    for k, eq in bm.items():
        ax.plot(eq / 1e4, lw=1.1, label=k, color=COL[k])
    ax.set_title("元手500万円の推移（入金なし・税引後）")
    ax.set_ylabel("万円")
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "equity_fixed.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4))
    d = rb.set_index("日付")
    for ax, col, ttl in zip(axes, ["シャープ", "分散比率", "リスク実効銘柄数"],
                            ["シャープレシオ（事前推定）", "分散比率", "リスクで見た実効銘柄数"]):
        ax.plot(d[col], color=COL["戦略"], lw=1.2)
        ax.set_title(ttl, fontsize=10)
        ax.tick_params(labelsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "rebalance_metrics.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.2))
    c = 50_000
    d = replay[c]["res"]["daily"]
    ax.plot(d["総資産"] / 1e4, color=COL["戦略"], lw=1.6, label=f"戦略（{best_key}）")
    ax.plot(replay[c]["etf"] / 1e4, color=COL["TOPIX ETF"], lw=1.1, label="TOPIX ETFを毎月買う")
    ax.plot(d["入金累計"] / 1e4, color=COL["入金累計"], lw=1, ls="--", label="入金累計")
    ax.set_title("毎月5万円を2017年7月から入金した場合")
    ax.set_ylabel("万円")
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "replay.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for ax, lab in zip(axes, sorted({k[0] for k in mc_paths}, key=lambda x: not x.startswith("過去"))):
        for key, colr in [("3万", "#9a9893"), ("5万", COL["戦略"]), ("8万+賞与20万×2", COL["コアのみ"])]:
            caps = mc_paths[(lab, key)] / 1e4
            x = np.arange(1, caps.shape[1] + 1) / 12
            ax.plot(x, np.median(caps, 0), color=colr, lw=1.6, label=f"毎月{key}")
            ax.fill_between(x, np.percentile(caps, 10, 0), np.percentile(caps, 90, 0), color=colr, alpha=0.12)
        need = mc_need[lab] / 1e4
        ax.axhline(need, color="#e34948", lw=0.9, ls=":")
        ax.text(0.3, need, f" 月3万に必要な元本 {need:,.0f}万", fontsize=8, color="#e34948", va="bottom")
        ax.set_title(f"資産の中央値と10〜90%の幅：{lab}", fontsize=10)
        ax.set_xlabel("入社からの年数")
        ax.legend(fontsize=8, frameon=False, loc="upper left")
    axes[0].set_ylabel("万円")
    fig.tight_layout()
    fig.savefig(OUT / "montecarlo.png", dpi=130)
    plt.close(fig)


def screen_now(P, fund, names, rules) -> str:
    f = P.f
    i = len(P.cal) - 1
    y, ya, r63 = f["yield"].iloc[i], f["yield_avg5"].iloc[i], f["ret63"].iloc[i]
    fd = fund.set_index("コード")
    rows = []
    for c in P.codes:
        if c == B.PARK or not P.fund_ok.get(c, False):
            continue
        dd = P.div_dates[c]
        cuts = P.cut_dates[c]
        d = P.cal[i]
        nocut = len(dd) and dd[0] <= d - pd.Timedelta(days=365 * 5) and not (cuts > d - pd.Timedelta(days=365 * 5)).any()
        if y[c] >= rules.yield_min and nocut:
            rows.append({"コード": c, "銘柄": names.get(c, ""), "株価": f["Close"][c].iat[i], "利回り%": y[c],
                         "5年平均利回り%": ya[c], "割安度(利回り/平均)": y[c] / ya[c], "3か月騰落%": r63[c] * 100,
                         "PER": fd.loc[c, "PER"], "PBR": fd.loc[c, "PBR"], "ROE%": fd.loc[c, "ROE%"],
                         "自己資本比率%": fd.loc[c, "自己資本比率%"], "Fスコア": fd.loc[c, "Fスコア"],
                         "業種": P.sector[c],
                         "買い条件": "○" if y[c] >= ya[c] * rules.buy_yield_ratio and r63[c] <= rules.theme_3m_return else "待ち"})
    core = pd.DataFrame(rows).sort_values("割安度(利回り/平均)", ascending=False)
    core.round(2).to_csv(OUT / "core_candidates_now.csv", index=False, encoding="utf-8-sig")
    buy = core[core["買い条件"] == "○"].head(8)
    txt = [f"### コア: ファンダ合格・利回り3%以上・5年無減配 → {len(core)}銘柄（うち今が割安 {int((core['買い条件'] == '○').sum())}）", "",
           core.head(15).round(2).to_markdown(index=False), ""]
    if len(buy) >= 2:
        rets = f["Close_ff"].pct_change(fill_method=None).iloc[-250:][buy["コード"]].fillna(0)
        cov = ledoit_wolf(rets)
        mu = expected_returns(rets, y[buy["コード"]])
        from .portfolio import optimize
        w = optimize(mu, cov, P.sector[buy["コード"]], rules.rf, 0.25, 0.42, rules.min_div_ratio)
        m = metrics(w, mu, cov, rules.rf)
        txt += ["割安な候補だけで最適化した配分（コア内の比率）:", "",
                pd.DataFrame({"銘柄": [names.get(c, c) for c in w.index], "比率%": (w * 100).round(1).values})
                .query("`比率%` > 0").to_markdown(index=False), "",
                "評価: " + " / ".join(f"{k} {v:.2f}" for k, v in m.items()), ""]
    sig = B.swing_signals(P, rules).iloc[i]
    s_c = [c for c in sig[sig].index if P.next_earn[c].iat[i] >= rules.earnings_entry_gap and P.days_to_exdiv[c].iat[i] > rules.exdiv_block_days]
    weak = bool(P.regime_weak.iat[i])
    txt += [f"### スイング: 今日のシグナル {len(s_c)}件（地合い: {'悪化 → 枠半分' if weak else '通常'}）", ""]
    if s_c:
        txt.append(pd.DataFrame([{"コード": c, "銘柄": names.get(c, ""), "終値": f["Close"][c].iat[i], "RSI": f["rsi"][c].iat[i],
                                  "CMF": f["cmf"][c].iat[i], "次の決算まで(営業日)": int(P.next_earn[c].iat[i])} for c in s_c])
                   .round(2).to_markdown(index=False))
    return "\n".join(txt)


RULES_MD = """| 区分 | ルール |
|---|---|
| 資金 | 給料日に入金 → コアとスイングに配分。生活防衛資金（生活費3か月分・約50万円）は投資とは別に普通預金で確保 |
| 口座 | コア=NISA成長投資枠を優先（年240万・生涯1200万）／スイング=特定口座（損益通算のため） |
| 対象 | 東証の大型〜中型株。20日平均売買代金5,000万円以上（流動性基準は緩め） |
| テーマ株除外 | 半導体・AI電線・サイバー・防衛・ソフトバンクGを除外。PER40倍超、3か月で+50%超の急騰も除外 |
| ファンダ（全部必須） | ROE≥8%／営業利益が3年前以上／自己資本比率≥40%／営業CFが全期プラス／配当性向≤60%／Piotroski Fスコア≥6（金融はROE・増益・配当性向のみ） |
| コア買い | 利回り≥3% かつ 5年以上配当・5年間減配なし かつ 利回り≥その銘柄の過去5年平均（＝その銘柄としては安い） |
| コア配分 | 給料日ごとにシャープレシオ最大化（Ledoit-Wolf共分散・期待リターンは縮小推定）。1銘柄≤総資産15%、1業種≤25%、相関0.7超の銘柄は追加しない、分散比率≥1.25 |
| コア売り | 減配したら売る／利回りが過去平均の65%未満（＝大きく割高）なら利確／上限超過分は削る。割安株がない間は高配当ETF(1489)で待機 |
| スイング買い | 200日線より上で25日・75日線まで押した、RSI30〜45、陽線、CMF>0 かつ OBV上昇（資金流入）、次の決算まで15営業日以上、権利落ち日前5営業日は買わない |
| スイング売り | 逆指値: −2ATR（最大−5%）／利確: +3ATR（8〜12%）／30営業日で手仕舞い／決算の5営業日前に必ず手仕舞い／資金流出（OBV下降かつCMF<−0.05）で利確 |
| サイズ | 1回の損失は総資産の1%まで。単元株（100株）単位。同時保有4銘柄まで |
| 地合い | 日経平均が200日線割れ、または20日ボラ>30%で、スイングの同時保有を半分に |
| 損失制限 | 月初比−2%でその月の新規スイング停止。高値から−10%で20営業日停止 |
| 評価 | 給料日ごとにシャープレシオ・分散比率・実効銘柄数・平均/最大相関・最大銘柄/業種比率を記録 |
| 3万円の扱い | 過去12か月の税引後所得が月平均3万円を超えたら、毎月3万円を引き出してよい（お小遣い）。超えるまでは全額再投資 |"""

LIMITS_MD = """- **後知恵バイアス**: 財務指標（ROE・自己資本比率など）は「今の値」で全期間を選別している。過去の時点では基準を満たしていなかった銘柄も含むため、成績は実際より良く出やすい。配当・株価・テクニカル・資金フローは当時のデータだけで判定している。
- **生存バイアス**: 今も上場している銘柄だけが対象（上場廃止・買収された銘柄は含まない）。
- **期間の偏り**: 2023〜2026年は日本株、特に高配当・バリュー株が大きく上がった。「控えめ（年5%）」の想定も併記したのはこのため。
- **決算日**: Yahoo Finance から取れた日付を1年ずつ過去に延ばして推定。取れない銘柄は標準的な時期（2/7・5/10・8/7・11/7）で代用。
- **資金フロー**: 信用残・投資部門別売買・空売り比率は無料で過去分を取れないため、バックテストは OBV・CMF だけ。実運用では JPX の週次データで補う。
- **約定・コスト**: 手数料0円、片道0.1%のスリッページ。単元未満株（コア）は売買できる時間帯と価格に制約がある。
- **税金**: 特定口座の配当・売買損益を年ごとに通算して20.315%。配当は権利落ち日に受け取ったものとして計算（実際は約3か月後）。
- 将来の成績を保証するものではない。"""


def main_screen():
    base = Rules()
    u, prices, earn, fund = load(base)
    P = B.build_panel(prices, earn, fund, base)
    OUT.mkdir(parents=True, exist_ok=True)
    txt = screen_now(P, fund, universe(), base)
    (OUT / "screen_now.md").write_text(txt, encoding="utf-8")
    print(txt)
