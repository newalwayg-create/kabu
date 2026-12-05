"""シミュレーション一式を実行してレポートを出力する（第2版）.

    python -m kabu_sys simulate      # バックテスト + 新卒シナリオ + 将来のモンテカルロ
    python -m kabu_sys screen        # 今月の候補（コアの割安銘柄・スイングのシグナル・業種の資金フロー）
"""
from __future__ import annotations

import dataclasses

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import backtest as B  # noqa: E402
from .config import OUT, SWING_OFFICIAL, Rules  # noqa: E402
from .data import get_all, world_index  # noqa: E402
from .fundamentals import fetch_all, screen  # noqa: E402
from .listing import fetch_listing  # noqa: E402
from .portfolio import expected_returns, ledoit_wolf, metrics, optimize  # noqa: E402

plt.rcParams.update({"font.family": "IPAGothic", "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb",
                     "axes.edgecolor": "#e4e3df", "axes.grid": True, "grid.color": "#e4e3df",
                     "axes.spines.top": False, "axes.spines.right": False})
BLUE, GREEN, GRAY, ORANGE, RED, DARK = "#2a78d6", "#1baf7a", "#9a9893", "#eda100", "#e34948", "#52514e"

START = "2017-07-01"
SPLIT = "2022-01-01"
FIXED = 5_000_000


def _flows(d):
    return d["入金累計"].diff().fillna(0) - d["引出累計"].diff().fillna(0)


def load(rules: Rules):
    u, prices, _ = get_all()
    listing = fetch_listing()
    codes = [c for c in u if c in prices]
    last = pd.Series({c: prices[c]["Close"].iloc[-1] for c in codes})
    fund = screen(fetch_all(codes), rules, listing, last)
    _, prices, earn = get_all(earnings_for=list(fund.loc[fund["ファンダ合格"], "コード"]))
    return u, prices, earn, fund, listing


# ------------------------------------------------------------------ 集計
def swing_table(trades: pd.DataFrame) -> pd.DataFrame:
    s = trades[trades["区分"].str.startswith("スイング売")] if len(trades) else trades
    rows = []
    for lab, m in [("前半(2017-21)", s["日付"] < SPLIT), ("後半(2022-)", s["日付"] >= SPLIT), ("全期間", s["日付"].notna())]:
        x = s[m]
        win, loss = x[x["損益"] > 0], x[x["損益"] <= 0]
        rows.append({"期間": lab, "回数": len(x), "勝率%": (x["損益"] > 0).mean() * 100 if len(x) else np.nan,
                     "勝ち平均%": win["損益%"].mean(), "負け平均%": loss["損益%"].mean(),
                     "PF": win["損益"].sum() / -loss["損益"].sum() if len(loss) and loss["損益"].sum() < 0 else np.nan,
                     "1回平均%": x["損益%"].mean(), "損益(万円)": x["損益"].sum() / 1e4,
                     "保有日数": x["保有日数"].mean()})
    return pd.DataFrame(rows).set_index("期間")


def dd_table(series: dict) -> pd.DataFrame:
    """主な下落局面での下落率（局面内の高値→安値）."""
    episodes = {"2018年末": ("2018-09-01", "2019-01-31"), "コロナ 2020": ("2020-01-15", "2020-04-30"),
                "2022年": ("2022-01-01", "2022-06-30"), "2024年8月": ("2024-07-01", "2024-09-15"),
                "2025年4月": ("2025-03-15", "2025-05-15")}
    out = {}
    for k, eq in series.items():
        out[k] = {e: (eq.loc[a:b] / eq.loc[a:b].cummax() - 1).min() * 100 for e, (a, b) in episodes.items()}
    return pd.DataFrame(out).T


def monte_carlo(monthly_r, schedule, needs, months=180, n=4000, block=12, seed=0, shift=0.0) -> dict:
    """月次リターン(税引後)を12か月ブロックで並べ替え。schedule[m] = m か月目の入金額."""
    rng = np.random.default_rng(seed)
    r = monthly_r + shift
    L = len(r)
    reach = {k: np.full(n, np.nan) for k in needs}
    caps = np.zeros((n, months))
    for k in range(n):
        path = []
        while len(path) < months:
            s = rng.integers(0, L - block)
            path.extend(r[s:s + block])
        cap = 0.0
        for m in range(months):
            cap = cap * (1 + path[m]) + schedule[m]
            caps[k, m] = cap
            for key, need in needs.items():
                if np.isnan(reach[key][k]) and cap >= need:
                    reach[key][k] = m + 1
    return {"reach": reach, "caps": caps}


def schedule(first_n, first_amt, then_amt, bonus=0, months=180):
    """4月入社: 6月・12月がボーナス月（m=2, 8）."""
    return [(first_amt if m < first_n else then_amt) + (bonus if m % 12 in (2, 8) else 0) for m in range(months)]


# ------------------------------------------------------------------ 本体
def run_all():
    OUT.mkdir(parents=True, exist_ok=True)
    base = Rules(start=START)
    u, prices, earn, fund, listing = load(base)
    P = B.build_panel(prices, earn, fund, base)
    names = dict(zip(listing["コード"], listing["銘柄"]))
    fund.to_csv(OUT / "fundamentals.csv", index=False, encoding="utf-8-sig")

    def go(**kw):
        return B.run(P, dataclasses.replace(base, initial_cash=FIXED, monthly_contribution=0, **kw))

    # ---- 1. スイングの診断と改良（ウォークフォワード。案は先に決めて全部載せる）
    sw_variants = {
        "①旧ルール(100株・逆指値・業種条件なし)": dict(s_kabu=False, sector_flow_swing="off"),
        "②S株にしただけ": dict(sector_flow_swing="off"),
        "③S株＋業種が資金流入中のみ": dict(sector_flow_swing="inflow"),
        "④③＋トレーリングストップ": dict(sector_flow_swing="inflow", trail=True),
        "⑤④＋業種が流出に転じたら売る": dict(sector_flow_swing="inflow", trail=True, sector_flow_exit=True),
        "⑥S株＋業種流出中を避けるだけ": dict(sector_flow_swing="not_outflow"),
        "⑦正式: 押し目買い＋権利取り前＋ローテーション": dict(SWING_OFFICIAL),
    }
    sw_res, sw_rows = {}, []
    for k, v in sw_variants.items():
        res = go(core_share=0.6, **v)
        sw_res[k] = res
        t = swing_table(res["trades"])
        sw_rows.append({"案": k, **{f"{p} {c}": t.loc[p, c] for p in ["前半(2017-21)", "後半(2022-)"]
                                    for c in ["回数", "勝率%", "1回平均%", "PF", "損益(万円)"]}})
    swt = pd.DataFrame(sw_rows).set_index("案")
    old = swing_table(sw_res["①旧ルール(100株・逆指値・業種条件なし)"]["trades"])
    old_tr = sw_res["①旧ルール(100株・逆指値・業種条件なし)"]["trades"]
    old_exit = (old_tr[old_tr["区分"].str.startswith("スイング売")].groupby("区分")
                .agg(回数=("損益", "size"), 平均損益pct=("損益%", "mean"), 平均保有日数=("保有日数", "mean"))
                .rename(columns={"平均損益pct": "平均損益%"}))
    both = swt[(swt["前半(2017-21) 損益(万円)"] > 0) & (swt["後半(2022-) 損益(万円)"] > 0)]
    swing_ok = list(both.index)
    chosen_swing = swing_ok[0] if swing_ok else None

    # ---- 2. 配分とリスク（ETFは持たない。比較用にだけ表示）
    alloc = {"コアのみ": dict(core_share=1.0, max_swing_positions=0),
             "コアのみ(業種フロー判定なし)": dict(core_share=1.0, max_swing_positions=0, sector_flow_core=False),
             "コアのみ(ベータ上限0.7)": dict(core_share=1.0, max_swing_positions=0, max_beta=0.7)}
    if chosen_swing:
        alloc["コア80/スイング20（" + chosen_swing[:2] + "）"] = dict(core_share=0.8, **sw_variants[chosen_swing])
    fixed = {k: go(**v) for k, v in alloc.items()}
    rows, eqs = [], {}
    for k, res in fixed.items():
        st = B.stats(res["daily"]["総資産"], _flows(res["daily"]), base.rf)
        rb = res["rebal"]
        eqs[k] = res["daily"]["総資産"]
        rows.append({"案": k, **{kk: v for kk, v in st.items() if kk != "月次リターン"},
                     "平均ベータ": rb["ベータ"].mean() if len(rb) else np.nan,
                     "平均現金比率%": rb["現金比率%"].mean() if len(rb) else np.nan,
                     "税引後所得 月平均(万円)": res["months"]["税引後所得"].mean() / 1e4})
    bm = {}
    for tk, lab in [("1306.T", "TOPIX ETF（比較用）"), ("1489.T", "高配当ETF（比較用）")]:
        eq = B.benchmark(prices, tk, dataclasses.replace(base, initial_cash=FIXED, monthly_contribution=0), P.cal)
        bm[lab] = eq
        eqs[lab] = eq
        st = B.stats(eq, pd.Series(0.0, eq.index), base.rf)
        rows.append({"案": lab, **{kk: v for kk, v in st.items() if kk != "月次リターン"}})
    tab = pd.DataFrame(rows).set_index("案")
    tab.round(2).to_csv(OUT / "backtest_fixed.csv", encoding="utf-8-sig")
    dd = dd_table(eqs)
    main_key = max([k for k in fixed if "判定なし" not in k], key=lambda k: tab.loc[k, "シャープ"])
    main = fixed[main_key]
    main["trades"].to_csv(OUT / "trades.csv", index=False, encoding="utf-8-sig")
    main["rebal"].to_csv(OUT / "rebalance_metrics.csv", index=False, encoding="utf-8-sig")

    # ---- 計画（毎月5万円 = 個別4万＋つみたて1万）。スイングは正式ルール⑦で実施
    plan_swing = "⑦正式: 押し目買い＋権利取り前＋ローテーション"
    core_cfg = {k: v for k, v in alloc[main_key].items() if k not in ("core_share", "max_swing_positions")}
    plan_md, plan = plan_section(P, base, core_cfg, sw_variants[plan_swing], plan_swing)

    # ---- 3. 新卒シナリオ（過去に当てはめ）: 最初4か月10万円 → 以後5万円
    cfg = alloc[main_key]
    rp_rows, replay = [], {}
    for lab, (n1, a1, a2) in {"10万×4か月→5万": (4, 100_000, 50_000), "10万×4か月→3万": (4, 100_000, 30_000),
                              "10万×4か月→8万": (4, 100_000, 80_000)}.items():
        r = dataclasses.replace(base, monthly_contribution=a2, contrib_first_months=n1, contrib_first_amount=a1, **cfg)
        res = B.run(P, r)
        d = res["daily"]
        inc12 = res["months"]["税引後所得"].rolling(12).mean()
        mon = d.resample("ME").last()
        gain12 = (mon["総資産"].diff() - mon["入金累計"].diff()).rolling(12).mean()
        row = {"入金": lab, "入金累計(万円)": d["入金累計"].iloc[-1] / 1e4, "最終資産(万円)": d["総資産"].iloc[-1] / 1e4}
        for st_ in base.stages:
            h = inc12[inc12 >= st_]
            row[f"月{st_ // 10000}万 到達(配当+確定益)"] = str(h.index[0]) if len(h) else "未到達"
        row["直近12か月 月平均 配当+確定益(万円)"] = inc12.iloc[-1] / 1e4
        row["直近12か月 月平均 資産増(万円)"] = gain12.iloc[-1] / 1e4
        rp_rows.append(row)
        replay[lab] = res
    rp = pd.DataFrame(rp_rows).set_index("入金")

    # ---- 4. これから: 段階目標（月1万→2万→3万）に必要な元本と到達年数
    st_main = B.stats(main["daily"]["総資産"], _flows(main["daily"]), base.rf)
    mr = st_main["月次リターン"].values
    mu_hist = (1 + mr).prod() ** (12 / len(mr)) - 1
    shift = (1.05 ** (1 / 12) - 1) - ((1 + mu_hist) ** (1 / 12) - 1)
    scen = {"10万×4か月→3万": schedule(4, 100_000, 30_000), "10万×4か月→5万": schedule(4, 100_000, 50_000),
            "10万×4か月→5万＋賞与10万×2": schedule(4, 100_000, 50_000, 100_000),
            "10万×4か月→8万": schedule(4, 100_000, 80_000)}
    mc_rows, mc_paths, mc_need = [], {}, {}
    for lab, sh, ann in [(f"過去並み(年{mu_hist * 100:.1f}%)", 0.0, mu_hist), ("控えめ(年5%)", shift, 0.05)]:
        needs = {st_: st_ * 12 / ann for st_ in base.stages}
        mc_need[lab] = needs
        for sk, sched in scen.items():
            mc = monte_carlo(mr, sched, needs, shift=sh)
            mc_paths[(lab, sk)] = mc["caps"]
            row = {"前提": lab, "入金": sk}
            for st_, need in needs.items():
                row[f"月{st_ // 10000}万 必要元本(万円)"] = need / 1e4
                row[f"月{st_ // 10000}万 到達年数"] = np.nanmedian(mc["reach"][st_] / 12)
            row["5年後の資産(中央値・万円)"] = np.median(mc["caps"][:, 59]) / 1e4
            mc_rows.append(row)
    mct = pd.DataFrame(mc_rows)
    mct.round(1).to_csv(OUT / "montecarlo.csv", index=False, encoding="utf-8-sig")

    # ---- 5. グラフ・今の状況
    _charts(eqs, replay, mc_paths, mc_need, main["rebal"], main_key)
    flow_md = sector_flow_now(P)
    live = screen_now(P, fund, names, base)
    theme_md = theme_list(fund)

    md = [
        "# 月1万→3万円（税引後）運用シミュレーション（第2版）",
        "",
        f"作成: {pd.Timestamp.today():%Y-%m-%d}　データ: Yahoo!ファイナンス（日足〜{P.cal[-1]:%Y-%m-%d}）　"
        f"対象: 東証プライム・スタンダードの時価総額300億円以上 {len(P.codes)}銘柄（ファンダ合格 {int(fund['ファンダ合格'].sum())}）　業種: 東証33業種",
        "",
        *plan_md,
        "## 1. スイングはなぜ稼げなかったか（旧ルール）",
        "",
        old.round(2).to_markdown(),
        "",
        old_exit.round(2).to_markdown(),
        "",
        *_swing_diag(old, old_exit),
        "",
        "### 改良案のウォークフォワード（前半で作ったルールが後半でも通用するか。案はすべて事前に決めて全部載せる）",
        "",
        swt.round(2).to_markdown(),
        "",
        ("前半・後半の両方でプラスになった案: **" + "、".join(swing_ok) + "**。採用は最初の1つ。"
         if swing_ok else "**前半・後半の両方でプラスになった案はなかった。** スイングは続けるが、前半の損失が最も小さく後半も安定していた⑥を使い、1回の損失を総資産の1%に抑えて実績を記録する。30回分の実績で勝ち負けを確かめてから比率を変える。"),
        "",
        "## 2. 配分とリスク（元手500万円・2017年7月〜・入金なし・ETFは保有しない）",
        "",
        tab.round(2).to_markdown(),
        "",
        "### 主な下落局面での下落率（%）",
        "",
        dd.round(1).to_markdown(),
        "",
        "- **分散で消せるのは個別銘柄の下落だけ。** 市場全体が下がる局面では、ほとんどの株が同時に下がる（相関が1に近づく）ため、銘柄数を増やしても下落は浅くならない。",
        "- 下落を浅くする手段は、①値動きの小さい業種（食料品・医薬品・陸運・電気ガス・通信など）に寄せてベータを下げる、②現金を残す、③下落局面でポジションを減らす、のいずれか。"
        "上の表の「ベータ上限0.7」は①の試算。下落が浅くなる分、上昇局面のリターンも下がる。",
        "",
        f"![資産推移](equity_fixed.png)",
        "",
        "### 毎回のシャープレシオと分散（給料日ごとの買い増し時点・採用案）",
        "",
        main["rebal"].assign(日付=main["rebal"]["日付"].dt.strftime("%Y-%m-%d")).tail(6)[
            ["日付", "銘柄数", "シャープ", "分散比率", "リスク実効銘柄数", "平均相関", "最大相関", "ベータ",
             "現金比率%", "最大銘柄比率%", "最大業種比率%"]].round(2).to_markdown(index=False),
        "",
        "![シャープと分散](rebalance_metrics.png)",
        "",
        "## 3. 新卒シナリオを過去に当てはめると（2017年7月から・元手0円）",
        "",
        f"配分: {main_key}",
        "",
        rp.round(1).to_markdown(),
        "",
        "![積立推移](replay.png)",
        "",
        "## 4. これから（4月入社・元手0円）: 月1万→2万→3万円に届くまで",
        "",
        "必要な元本 = 目標×12 ÷ 想定年率（税引後）。過去の月次リターンを12か月単位で並べ替えた4,000通りの中央値。",
        "",
        mct.round(1).to_markdown(index=False),
        "",
        "![モンテカルロ](montecarlo.png)",
        "",
        "## 5. 33業種の資金フロー（今）",
        "",
        flow_md,
        "",
        "## 6. 今月の候補（参考・売買推奨ではない）",
        "",
        live,
        "",
        "## 7. テーマ株として除外した銘柄",
        "",
        theme_md,
        "",
        "## 8. ルール一覧（すべて kabu_sys/config.py で変更可）",
        "",
        RULES_MD,
        "",
        "## 9. このシミュレーションの限界",
        "",
        LIMITS_MD,
    ]
    (OUT / "report.md").write_text("\n".join(md), encoding="utf-8")
    return {"swt": swt, "old": old, "old_exit": old_exit, "tab": tab, "dd": dd, "rp": rp, "mct": mct,
            "main_key": main_key, "swing_ok": swing_ok, "plan": plan}


PLAN_IND, PLAN_IDX = 40_000, 10_000  # 1年目: 個別4万（スイング優先→残りコア）＋つみたて枠1万


def index_sleeve(cal: pd.DatetimeIndex, idx: pd.Series, monthly: float, start: str) -> pd.Series:
    """つみたて投資枠: 給料日（25日以降の最初の営業日）に全世界株式を買う。NISAなので非課税."""
    px = idx.reindex(cal.union(idx.index)).ffill().reindex(cal)
    units, out, flag = 0.0, {}, None
    for d in cal[cal >= pd.Timestamp(start)]:
        if d.day >= 25 and flag != (d.year, d.month):
            flag = (d.year, d.month)
            units += monthly / px[d]
        out[d] = units * px[d]
    return pd.Series(out)


def plan_section(P, base, core_cfg, swing_cfg, swing_name) -> tuple[list, dict]:
    """あなたの計画: 毎月5万円 = 個別4万（シグナルがあればスイング、残りは次の給料日にコアへ）＋つみたて1万."""
    r = dataclasses.replace(base, **{**core_cfg, **swing_cfg, "monthly_contribution": PLAN_IND, "flex_swing": True})
    res = B.run(P, r)
    d = res["daily"]
    idx = world_index()
    ix = index_sleeve(P.cal, idx, PLAN_IDX, base.start)
    tot = d["総資産"] + ix.reindex(d.index).ffill().fillna(0)
    contrib = d["入金累計"] + PLAN_IDX * (d["入金累計"] / PLAN_IND)
    mon = pd.DataFrame({"総資産": tot, "入金累計": contrib}).resample("ME").last()
    gain12 = (mon["総資産"].diff() - mon["入金累計"].diff()).rolling(12).mean()
    inc12 = res["months"]["税引後所得"].rolling(12).mean()
    tr = res["trades"]
    sw = swing_table(tr)
    n_sw_buy = int((tr["区分"] == "スイング買").sum()) if len(tr) else 0
    rows = []
    for st_ in base.stages:
        h1 = inc12[inc12 >= st_]
        h2 = gain12[gain12 >= st_]
        rows.append({"目標": f"月{st_ // 10000}万円", "配当+確定益で到達": str(h1.index[0]) if len(h1) else "未到達",
                     "資産の増加(つみたて含む)で到達": h2.index[0].strftime("%Y-%m") if len(h2) else "未到達"})
    reach = pd.DataFrame(rows).set_index("目標")
    yr = pd.DataFrame({"年末の総資産(万円)": tot.resample("YE").last() / 1e4,
                       "うち個別株": d["総資産"].resample("YE").last() / 1e4,
                       "うちつみたて": ix.resample("YE").last() / 1e4,
                       "入金累計(万円)": contrib.resample("YE").last() / 1e4,
                       "その年の配当+確定益(万円・税引後)": res["months"]["税引後所得"].groupby(
                           res["months"].index.year).sum().reindex(d.index.year.unique()).values / 1e4})
    yr.index = yr.index.year

    # 将来: 個別（固定資金での月次リターン）とつみたて（全世界株）を同じ月で並べ替え
    fx = B.run(P, dataclasses.replace(base, **{**core_cfg, **swing_cfg, "initial_cash": FIXED,
                                               "monthly_contribution": 0, "core_share": 0.8}))
    m_ind = B.stats(fx["daily"]["総資産"], _flows(fx["daily"]), base.rf)["月次リターン"]
    m_idx = idx.resample("ME").last().pct_change().reindex(m_ind.index).fillna(0)
    a_ind = (1 + m_ind).prod() ** (12 / len(m_ind)) - 1
    a_idx = (1 + m_idx).prod() ** (12 / len(m_idx)) - 1
    blend = 0.8 * a_ind + 0.2 * a_idx
    rng = np.random.default_rng(1)
    n, months, L = 4000, 180, len(m_ind)
    caps = np.zeros((n, months))
    ri, rx = m_ind.values, m_idx.values
    for k in range(n):
        ci = cx = 0.0
        m = 0
        while m < months:
            s0 = rng.integers(0, L - 12)
            for j in range(12):
                if m >= months:
                    break
                ci = ci * (1 + ri[s0 + j]) + PLAN_IND
                cx = cx * (1 + rx[s0 + j]) + PLAN_IDX
                caps[k, m] = ci + cx
                m += 1
    mc_rows = []
    for lab, ann, sh in [(f"過去並み(年{blend * 100:.1f}%)", blend, 0.0), ("控えめ(年5%)", 0.05, None)]:
        c = caps
        if sh is None:  # 控えめ: 年5%で増える前提の決定的な計算
            c = np.array([[sum(5e4 * (1.05 ** (1 / 12)) ** (m - t) for t in range(m + 1)) for m in range(months)]])
        row = {"前提": lab}
        for st_ in base.stages:
            need = st_ * 12 / ann
            hit = (c >= need).argmax(axis=1).astype(float)
            hit[~(c >= need).any(axis=1)] = np.nan
            row[f"月{st_ // 10000}万 必要元本(万円)"] = need / 1e4
            row[f"月{st_ // 10000}万 到達年数"] = np.nanmedian((hit + 1) / 12)
        row["3年後の資産(万円)"] = np.median(c[:, 35]) / 1e4
        row["5年後の資産(万円)"] = np.median(c[:, 59]) / 1e4
        mc_rows.append(row)
    mc = pd.DataFrame(mc_rows).set_index("前提")

    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.stackplot(d.index, d["総資産"] / 1e4, ix.reindex(d.index).ffill().fillna(0) / 1e4,
                 labels=["個別株（コア＋スイング）", "つみたて（全世界株）"], colors=[BLUE, "#9fc5f0"], alpha=0.9)
    ax.plot(contrib / 1e4, color=DARK, lw=1, ls="--", label="入金累計")
    ax.set_title("毎月5万円（個別4万＋つみたて1万）を2017年7月から続けた場合")
    ax.set_ylabel("万円")
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(OUT / "plan.png", dpi=130)
    plt.close(fig)

    md = [
        "## 0. あなたの計画: 毎月5万円 = 個別株4万＋つみたて投資枠1万",
        "",
        "- **個別4万円**: 給料日にスイング用に置く → 次の給料日までにスイングの買いシグナルが出れば使う → 使われなかった分は次の給料日にコア（高配当株）へ。",
        f"- **スイングのルール**: {swing_name}（S株、終値判定→翌寄付き売買）。コアはベータ上限0.7、33業種の資金流出中は買わない。",
        "- **つみたて1万円**: NISAつみたて投資枠で全世界株式（オルカン相当。ACWI×ドル円−信託報酬0.06%で代用）。",
        "",
        "### 2017年7月から続けていたら",
        "",
        yr.round(1).to_markdown(),
        "",
        reach.to_markdown(),
        "",
        f"この期間のスイング: 買い {n_sw_buy}回",
        "",
        sw.round(2).to_markdown(),
        "",
        "![計画の推移](plan.png)",
        "",
        "### これから（4月入社・元手0円・毎月5万円を続けた場合）",
        "",
        f"個別株 年{a_ind * 100:.1f}%・全世界株 年{a_idx * 100:.1f}%（いずれも過去の実績、税引後）を8:2で合わせた想定と、控えめ（年5%）の想定。",
        "",
        mc.round(1).to_markdown(),
        "",
    ]
    return md, {"yr": yr, "reach": reach, "sw": sw, "mc": mc, "n_sw_buy": n_sw_buy, "a_ind": a_ind, "a_idx": a_idx}


def _swing_diag(old, ex) -> list:
    a = old.loc["全期間"]

    def g(k, c="回数"):
        return ex.loc[k, c] if k in ex.index else 0

    stops = g("スイング売(損切り)") + g("スイング売(損切り(窓))")
    tgt = g("スイング売(利確)") + g("スイング売(利確(窓))")
    return [
        f"- **勝ち平均 {a['勝ち平均%']:+.1f}% と負け平均 {a['負け平均%']:+.1f}% がほぼ同じなのに、勝率は {a['勝率%']:.0f}%。**"
        f"この組み合わせでは、コストを引くと構造的にマイナスになる（PF {a['PF']:.2f}。1を下回ると負け）。",
        f"- {int(a['回数'])}回のうち、損切りが {int(stops)}回、目標まで届いた利確は {int(tgt)}回だけ。"
        f"損切りは平均 {g('スイング売(損切り)', '平均保有日数'):.0f}日で当たっていて、押し目を買ってもそのまま下に抜けることが多い。",
        f"- 「資金流出」での早めの利確が {int(g('スイング売(資金流出)'))}回（平均 {g('スイング売(資金流出)', '平均損益%'):+.1f}%）。"
        "利益を伸ばす前に降りている。",
        "- 銘柄単体の資金流入（OBV・CMF）しか見ておらず、業種全体からお金が抜けている最中の押し目も買っていた。"
        "→ 改良案では33業種の資金フローを条件にした。",
    ]


def _charts(eqs, replay, mc_paths, mc_need, rb, main_key):
    fig, ax = plt.subplots(figsize=(10, 4.6))
    pal = [BLUE, "#7fb0e8", GREEN, "#8a5cd6", GRAY, ORANGE]
    for (k, eq), c in zip(eqs.items(), pal):
        ax.plot(eq / 1e4, lw=1.6 if k == main_key else 1.0, label=k, color=c, ls="--" if "比較用" in k else "-")
    ax.set_title("元手500万円の推移（入金なし・税引後）")
    ax.set_ylabel("万円")
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "equity_fixed.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(1, 4, figsize=(13, 3.2))
    d = rb.set_index("日付")
    for ax, col in zip(axes, ["シャープ", "分散比率", "リスク実効銘柄数", "ベータ"]):
        ax.plot(d[col], color=BLUE, lw=1.2)
        ax.set_title(col, fontsize=10)
        ax.tick_params(labelsize=7)
    fig.tight_layout()
    fig.savefig(OUT / "rebalance_metrics.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.2))
    d = replay["10万×4か月→5万"]["daily"]
    ax.plot(d["総資産"] / 1e4, color=BLUE, lw=1.6, label="資産")
    ax.plot(d["入金累計"] / 1e4, color=DARK, lw=1, ls="--", label="入金累計")
    ax.set_title("最初4か月10万円→以後5万円を2017年7月から入金した場合")
    ax.set_ylabel("万円")
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "replay.png", dpi=130)
    plt.close(fig)

    labs = sorted({k[0] for k in mc_paths}, key=lambda x: not x.startswith("過去"))
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for ax, lab in zip(axes, labs):
        for key, colr in [("10万×4か月→3万", GRAY), ("10万×4か月→5万", BLUE), ("10万×4か月→8万", GREEN)]:
            caps = mc_paths[(lab, key)][:, :120] / 1e4
            x = np.arange(1, caps.shape[1] + 1) / 12
            ax.plot(x, np.median(caps, 0), color=colr, lw=1.6, label=key)
            ax.fill_between(x, np.percentile(caps, 10, 0), np.percentile(caps, 90, 0), color=colr, alpha=0.12)
        for st_, need in mc_need[lab].items():
            ax.axhline(need / 1e4, color=RED, lw=0.8, ls=":")
            ax.text(0.1, need / 1e4, f" 月{st_ // 10000}万に必要 {need / 1e4:,.0f}万", fontsize=7.5, color=RED, va="bottom")
        ax.set_title(f"資産の中央値と10〜90%の幅：{lab}", fontsize=10)
        ax.set_xlabel("入社からの年数")
        ax.legend(fontsize=8, frameon=False, loc="upper left", bbox_to_anchor=(0, 0.8))
    axes[0].set_ylabel("万円")
    fig.tight_layout()
    fig.savefig(OUT / "montecarlo.png", dpi=130)
    plt.close(fig)


def sector_flow_now(P) -> str:
    i = len(P.cal) - 1
    t = pd.DataFrame({"資金フロースコア": P.sec_score.iloc[i], "20日相対リターン%": P.sec_rs20.iloc[i] * 100,
                      "判定": np.where(P.sec_inflow.iloc[i], "流入", np.where(P.sec_outflow.iloc[i], "流出", "中立"))})
    t = t.drop(index=[x for x in t.index if x in ("?", "ETF")], errors="ignore").sort_values("資金フロースコア", ascending=False)
    t.round(2).to_csv(OUT / "sector_flow_now.csv", encoding="utf-8-sig")
    return ("スコア = 20日の相対リターン順位 と 売買代金シェアの増え方(20日÷120日)順位 の平均。上位1/3かつ相対リターン+なら「流入」、"
            "下位1/3かつ相対リターン−なら「流出」。\n\n" + t.round(2).to_markdown())


def screen_now(P, fund, names, rules) -> str:
    f = P.f
    i = len(P.cal) - 1
    d = P.cal[i]
    y, ya, r63 = f["yield"].iloc[i], f["yield_avg5"].iloc[i], f["ret63"].iloc[i]
    fd = fund.set_index("コード")
    out_sec = P.sec_outflow.iloc[i]
    rows = []
    for c in P.codes:
        if c == B.PARK or not P.fund_ok.get(c, False) or not y[c] >= rules.yield_min:
            continue
        dd = P.div_dates[c]
        past = dd[dd <= d]
        if not len(past):
            continue
        listed = (d - P.first_date[c]).days / 365
        need = 5 if listed >= 5.5 else listed - 1
        cuts = P.cut_dates[c]
        nocut = need >= rules.min_div_years_new and past[0] <= d - pd.Timedelta(days=365 * need) \
            and not ((cuts > d - pd.Timedelta(days=365 * max(need, 1)))).any()
        if not nocut:
            continue
        cheap = y[c] >= ya[c] * rules.buy_yield_ratio
        status = "○" if cheap and not out_sec.get(P.sector[c], False) and not P.buzz[c].iat[i] else \
            ("業種流出中" if cheap and out_sec.get(P.sector[c], False) else "待ち")
        rows.append({"コード": c, "銘柄": names.get(c, ""), "業種": P.sector[c], "株価": f["Close"][c].iat[i],
                     "利回り%": y[c], "5年平均利回り%": ya[c], "割安度": y[c] / ya[c], "3か月%": r63[c] * 100,
                     "PER": fd.loc[c, "PER"], "PBR": fd.loc[c, "PBR"], "ROE%": fd.loc[c, "ROE%"],
                     "自己資本比率%": fd.loc[c, "自己資本比率%"], "判定": status})
    core = pd.DataFrame(rows).sort_values("割安度", ascending=False)
    core.round(2).to_csv(OUT / "core_candidates_now.csv", index=False, encoding="utf-8-sig")
    buy = core[core["判定"] == "○"].head(10)
    txt = [f"### コア: ファンダ合格・利回り3%以上・無減配 → {len(core)}銘柄（今買える ○: {len(core[core['判定'] == '○'])}）", "",
           core.head(25).round(2).to_markdown(index=False), ""]
    if len(buy) >= 2:
        rets = f["Close_ff"].pct_change(fill_method=None).iloc[-250:][buy["コード"]].fillna(0)
        cov = ledoit_wolf(rets)
        mu = expected_returns(rets, y[buy["コード"]])
        w = optimize(mu, cov, P.sector[buy["コード"]], rules.rf, 0.15, 0.25, rules.min_div_ratio)
        m = metrics(w, mu, cov, rules.rf)
        txt += ["○の銘柄でシャープ最大・分散制約つきの配分（1銘柄15%・1業種25%まで）:", "",
                pd.DataFrame({"銘柄": [names.get(c, c) for c in w.index], "業種": P.sector[w.index].values,
                              "比率%": (w * 100).round(1).values}).query("`比率%` > 0").to_markdown(index=False), "",
                "評価: " + " / ".join(f"{k} {v:.2f}" for k, v in m.items()), ""]
    fav = core[core["コード"].isin(["5845", "6371"])]
    for c, nm in [("5845", "全保連"), ("6371", "椿本チエイン")]:
        r = fund[fund["コード"] == c]
        if c in set(fav["コード"]):
            txt.append(f"- {nm}: コア候補に入っている（判定 {fav.loc[fav['コード'] == c, '判定'].iloc[0]}）")
        elif len(r):
            r = r.iloc[0]
            why = []
            if not r["ファンダ合格"]:
                for col, ok in [("ROE%", r["ROE%"] >= rules.roe_min), ("営業増益", bool(r["営業増益"])),
                                ("自己資本比率%", r["金融"] or r["自己資本比率%"] >= rules.equity_ratio_min),
                                ("営業CF全期プラス", r["金融"] or bool(r["営業CF全期プラス"])),
                                ("Fスコア", r["金融"] or r["Fスコア"] >= rules.piotroski_min),
                                ("配当性向%", not (r["配当性向%"] > rules.payout_max))]:
                    if not ok:
                        why.append(f"{col}={r[col]}")
            yy = y.get(c, np.nan)
            txt.append(f"- {nm}: 候補外（利回り {yy:.2f}%" + ("" if not why else "、ファンダ不合格: " + "、".join(map(str, why))) + "）")
    sig = B.swing_signals(P, rules).iloc[i]
    s_c = [c for c in sig[sig].index if P.next_earn[c].iat[i] >= rules.earnings_entry_gap
           and P.days_to_exdiv[c].iat[i] > rules.exdiv_block_days]
    txt += ["", f"### スイング: 今日のシグナル {len(s_c)}件（地合い: {'悪化' if P.regime_weak.iat[i] else '通常'}）", ""]
    if s_c:
        txt.append(pd.DataFrame([{"コード": c, "銘柄": names.get(c, ""), "業種": P.sector[c], "終値": f["Close"][c].iat[i],
                                  "RSI": f["rsi"][c].iat[i], "CMF": f["cmf"][c].iat[i],
                                  "次の決算まで(営業日)": int(P.next_earn[c].iat[i])} for c in s_c]).round(2).to_markdown(index=False))
    return "\n".join(txt)


def theme_list(fund) -> str:
    t = fund[fund["テーマ除外"]].copy()
    t["理由"] = np.select([t["テーマ語"], t["EPS"] <= 0, t["PER"] > 40], ["主力事業がテーマ（特色の冒頭）", "赤字", "PER40倍超"],
                        "手動リスト")
    t.to_csv(OUT / "theme_excluded.csv", index=False, encoding="utf-8-sig")
    cnt = t["理由"].value_counts()
    ex = t[t["理由"] == "主力事業がテーマ（特色の冒頭）"]
    return ("理由別: " + " / ".join(f"{k} {v}銘柄" for k, v in cnt.items()) + "\n\n"
            "主力事業がテーマの銘柄（本業は別だと思うものは config.py の THEME_WHITELIST に入れれば対象に戻る）:\n\n"
            + "、".join(f"{r['銘柄']}({r['コード']})" for _, r in ex.iterrows())
            + "\n\nこのほか、売買の時点で「売買代金が平常の3倍＋3か月で+30%」になった銘柄は、急に話題になったとみなして120営業日除外する。")


RULES_MD = """| 区分 | ルール |
|---|---|
| 資金 | 毎月5万円 = 個別株4万＋つみたて投資枠1万（全世界株式の投信）。個別4万は給料日にスイング待機 → 使われなかった分は次の給料日にコアへ。生活防衛資金（約50万円）は別に確保 |
| 口座 | コア=NISA成長投資枠を優先／スイング=特定口座。どちらもS株（単元未満株）で可 |
| 対象 | 東証プライム・スタンダード、時価総額50億円以上（東洋シヤッター・TYKのような小型の高配当株も含む）。業種は東証33業種 |
| テーマ株除外 | ①主力事業が半導体・サイバー・AI・量子・宇宙・防衛・データセンター・暗号資産（四季報の特色の冒頭で判定）＋手動リスト ②業績が伴わない（赤字・PER40倍超） ③急に話題（売買代金が平常の3倍＋3か月で+30% → 120営業日除外） |
| ファンダ（全部必須） | ROE≥8%／営業利益が3年前以上／自己資本比率≥50%／営業利益率≥5%／営業CFが全期プラス／配当性向≤60%／Piotroski Fスコア≥6（金融4業種はROE・増益・配当性向のみ） |
| 資金フロー | 33業種ごとに「20日相対リターン」と「売買代金シェアの増え方」から流入/中立/流出を判定 |
| コア買い | 利回り3〜5% かつ 5年無減配（特別配当は除いて判定） かつ 利回り≥その銘柄の過去5年平均（安い） かつ その業種が資金流出中でない |
| コア配分 | 給料日ごとにシャープ最大化（Ledoit-Wolf共分散・縮小推定）。1銘柄≤総資産15%、1業種(33業種)≤25%、相関0.7超は追加しない、分散比率≥1.25 |
| コア売り | 減配で売る／利回りが過去平均の65%未満（大きく割高）で利確／上限超過分は削る。割安株がない月は現金で待つ（ETFは使わない） |
| スイング買い（共通） | ファンダ合格・テーマ外／利回り3〜5%・5年無減配／売買代金1千万円以上／急に話題でない／次の決算まで15営業日以上／権利落ち前5営業日は買わない |
| ①高配当の押し目買い（優先） | 200日線が半年前より上／60日高値から8%以上下げた／200日線の−8%以内／直近5日にRSI40以下／前日より高く引けたら翌寄付きで買う |
| ②権利取り前の先回り | 権利落ちの30〜50営業日前／75日線より上／前日より高く引けたら翌寄付きで買い、権利落ちの2営業日前に売る |
| ③セクターローテーション | 33業種のうち最近10日以内に資金流入へ転じた業種／その中で20日騰落が業種平均以上／25日線>75日線で25日線より上 → 翌寄付きで買い、業種が資金流出に転じたら売る |
| スイング売り | 終値で判定→翌寄付きで売る（S株は逆指値不可）: −2.5ATR（最大−8%）で損切り／+4ATR（10〜15%）で利確／40営業日で手仕舞い／決算5営業日前に手仕舞い |
| サイズ | 1回の損失は総資産の1%まで。同時保有4銘柄まで。地合い悪化（日経平均が200日線割れ or 20日ボラ>30%）で半分 |
| 損失制限 | 月初比−2%でその月の新規スイング停止。高値から−10%で20営業日停止 |
| 評価 | 給料日ごとにシャープ・分散比率・実効銘柄数・平均/最大相関・ベータ・現金比率・最大銘柄/業種比率を記録 |
| 目標 | 月1万→2万→3万円の段階目標。過去12か月の税引後所得（配当+確定益）が目標を超えたら、その額を毎月引き出してよい |"""

LIMITS_MD = """- **後知恵バイアス**: 財務指標（ROE・自己資本比率など）は今の値で全期間を選別している。成績は実際より良く出やすい。配当・株価・テクニカル・資金フローは当時のデータだけで判定。
- **生存バイアス**: 今も上場している銘柄だけ。時価総額50億円の基準も今の値で判定。
- **期間の偏り**: 2023〜2026年は日本の高配当・バリュー株が強かった。「控えめ（年5%）」も併記。
- **テーマ判定**: 四季報の特色（今の文章）とSNS代わりの出来高急増で判定。X（旧Twitter）の話題量そのものは取得していない。
- **資金フロー**: 33業種の相対リターンと売買代金シェアで判定。信用残・投資部門別売買は使っていない。
- **決算日**: Yahooから取れた日付を1年ずつ過去に延ばして推定（取れない銘柄は標準的な時期で代用）。
- **約定**: S株は終値で判定し翌日の寄付きで約定（窓開けの損失はそのまま受ける）。片道0.1%のコスト。
- **税金**: 特定口座の配当・売買損益を年ごとに通算して20.315%。配当は権利落ち日に受け取ったとして計算。
- 将来の成績を保証するものではない。"""


def project_live(P, prices: dict, earnings: dict) -> None:
    """最終日の「次の決算・次の権利落ちまで何営業日か」を、去年の日付+1年で見積もって埋める（画面表示用）."""
    last = P.cal[-1]
    one = pd.DateOffset(years=1)

    def nxt(dates):
        dates = [pd.Timestamp(d) for d in dates]
        fut = [d for d in dates if d > last] + [d + one for d in dates if d <= last < d + one]
        return int(np.busday_count(last.date(), min(fut).date())) if fut else 9999

    for c in P.codes:
        if P.days_to_exdiv[c].iat[-1] >= 999:
            dv = prices[c]["Dividends"]
            P.days_to_exdiv.loc[last, c] = nxt(dv[dv > 0].index)
        if P.next_earn[c].iat[-1] >= 999:
            P.next_earn.loc[last, c] = nxt(earnings.get(c, []))


PATTERN_NAMES = {"dip": "①高配当の押し目買い", "kenri": "②権利取り前の先回り（権利落ちの30〜50営業日前に買い、2日前に売る）",
                 "rotation": "③セクターローテーション（資金流入に転じた業種の強い高配当株。業種が流出に転じたら売る）"}


_WATCH: dict = {}


def pattern_table(P, names: dict, style: str):
    """スイングの型ごとに、直近の終値で条件をそろえた銘柄（買いシグナル／下げ止まり待ち）. (表, 必須条件, 合図) を返す."""
    import dataclasses as dc
    from .config import SWING_OFFICIAL
    r = B.pattern_rules(dc.replace(Rules(), **SWING_OFFICIAL), style)
    conds = B.swing_conditions(P, r)
    df = pd.DataFrame({k: v.fillna(False).iloc[-1] for k, v in conds.items()})
    trig = "前日より高く引けた" if "前日より高く引けた" in df.columns else None
    must = [k for k in df.columns if k != trig]
    near = df[df[must].all(axis=1)]
    f = P.f
    rows = []
    for c in near.index:
        cl, a = f["Close"][c].ffill().iat[-1], f["atr"][c].ffill().iat[-1]
        stop = min(r.stop_atr * a, r.stop_max_pct * cl)
        tgt = float(np.clip(r.target_atr * a / cl, r.target_min_pct, r.target_max_pct))
        ne, nx = int(P.next_earn[c].iat[-1]), int(P.days_to_exdiv[c].iat[-1])
        warn = []
        if ne < r.earnings_entry_gap:
            warn.append("決算が近いので見送り")
        if nx <= r.exdiv_block_days:
            warn.append("権利落ち直前なので見送り")
        rows.append({"コード": c, "銘柄": names.get(c, ""), "外部判定": _WATCH.get(c, ""),
                     "判定": ("見送り" if warn else "買いシグナル") if (trig is None or near.at[c, trig]) else "下げ止まり待ち",
                     "終値": cl, "利回り%": round(f["yield"][c].ffill().iat[-1], 2), "RSI": round(f["rsi"][c].ffill().iat[-1], 1),
                     "損切り目安": round(cl - stop), "目標目安": round(cl * (1 + tgt)),
                     "決算まで(見込み)": ne if ne < 999 else "不明", "権利落ちまで(見込み)": nx if nx < 999 else "不明",
                     "注意": "・".join(warn)})
    t = pd.DataFrame(rows)
    if len(t):
        t = t.assign(_o=t["判定"].map({"買いシグナル": 0, "見送り": 1, "下げ止まり待ち": 2})).sort_values(["_o", "RSI"]).drop(columns="_o")
    return t, must, trig


def pattern_now(P, names: dict, style: str) -> str:
    t, must, trig = pattern_table(P, names, style)
    head = (f"## {PATTERN_NAMES[style]} — {P.cal[-1].date()} 引け時点\n\n条件: " + " / ".join(must + ([trig] if trig else [])) + "\n\n"
            "買いシグナルは翌営業日の寄付きで買う。損切りは終値ベース、40営業日で期限、決算5営業日前に手仕舞い。"
            "決算日・権利落ち日は去年の日付からの見込みなので、会社の発表で確かめる。\n\n")
    return head + (t.to_markdown(index=False) if len(t) else "（該当なし）")


def fund_fail_reasons(fund: pd.DataFrame, rules: Rules) -> pd.Series:
    """このシステムのファンダで落ちた理由（合格なら空）."""
    d = fund.set_index("コード")
    out = {}
    for c, r in d.iterrows():
        why = []
        if r.get("テーマ除外"):
            why.append("テーマ・赤字・PER40倍超")
        if not (r["ROE%"] >= rules.roe_min):
            why.append(f"ROE{r['ROE%']:.1f}%")
        if not r["営業増益"]:
            why.append("営業利益が3年前未満")
        if r["配当性向%"] == r["配当性向%"] and r["配当性向%"] > rules.payout_max:
            why.append(f"配当性向{r['配当性向%']:.0f}%")
        if not r.get("金融", False):
            if not (r["自己資本比率%"] >= rules.equity_ratio_min):
                why.append(f"自己資本比率{r['自己資本比率%']:.1f}%")
            if not (r.get("営業利益率%", 99) >= rules.op_margin_min):
                why.append(f"営業利益率{r.get('営業利益率%', float('nan')):.1f}%")
            if not r["営業CF全期プラス"]:
                why.append("営業CFにマイナスの期")
            if not (r["Fスコア"] >= rules.piotroski_min):
                why.append(f"Fスコア{r['Fスコア']:.0f}")
        out[c] = "・".join(why)
    return pd.Series(out)


def watch_status(P, fund: pd.DataFrame, names: dict, rules: Rules) -> str:
    """外部スクリーニングのPASS銘柄が、このシステムでどう見えるか（コアで買える水準か・スイングの条件の近さ）."""
    import dataclasses as dc
    from .config import SWING_OFFICIAL
    from .watchlist import load_watch
    watch = load_watch()
    if not watch:
        return ""
    why = fund_fail_reasons(fund, rules)
    f = P.f
    streak = B.div_streak(P, False)
    r = dc.replace(rules, **SWING_OFFICIAL)
    dipc = B.swing_conditions(P, B.pattern_rules(r, "dip"))
    rows = []
    for c, lab in watch.items():
        if lab != "PASS":
            continue
        row = {"コード": c, "銘柄": names.get(c, ""), "このシステム": "対象外(データなし)"}
        if c in P.codes:
            y, ya = f["yield"][c].ffill().iat[-1], f["yield_avg5"][c].ffill().iat[-1]
            cl, s200 = f["Close"][c].ffill().iat[-1], f["sma200"][c].ffill().iat[-1]
            met = sum(bool(v[c].fillna(False).iat[-1]) for v in dipc.values())
            ok = bool(P.fund_ok.get(c, False))
            row.update({"このシステム": "合格" if ok else "不合格", "落ちた理由": why.get(c, ""),
                        "利回り%(普通配当・実績)": round(y, 2), "過去5年平均%": round(ya, 2) if ya == ya else None,
                        "コアで買える水準": "○" if (ok and y >= ya and 3 <= y <= 5 and streak[c].iat[-1] >= 5) else "",
                        "200日線乖離%": round((cl / s200 - 1) * 100, 1), "RSI": round(f["rsi"][c].ffill().iat[-1], 1),
                        "押し目買いの条件": f"{met}/{len(dipc)}"})
        rows.append(row)
    t = pd.DataFrame(rows)
    t = t.assign(_o=t["このシステム"].map({"合格": 0, "不合格": 1}).fillna(2)).sort_values(["_o", "コアで買える水準"], ascending=[True, False]).drop(columns="_o")
    n_ok = (t["このシステム"] == "合格").sum()
    head = (f"## 外部スクリーニングのPASS銘柄（{len(t)}銘柄）をこのシステムで見ると — {P.cal[-1].date()}\n\n"
            f"このシステムのファンダでも合格: {n_ok}銘柄。両方で合格した銘柄をコア（長期保有）の第一候補にする。"
            "「コアで買える水準」= 利回り3〜5%・5年減配なし・利回りが自分の過去5年平均以上（＝いつもより安い）。\n\n")
    return head + t.to_markdown(index=False)


def main_screen():
    base = Rules()
    u, prices, earn, fund, listing = load(base)
    P = B.build_panel(prices, earn, fund, base)
    project_live(P, prices, earn)
    from .watchlist import load_watch
    _WATCH.update(load_watch())
    OUT.mkdir(parents=True, exist_ok=True)
    names = dict(zip(listing["コード"], listing["銘柄"]))
    txt = (sector_flow_now(P) + "\n\n" + "\n\n".join(pattern_now(P, names, st) for st in ("dip", "kenri", "rotation"))
           + "\n\n" + watch_status(P, fund, names, base) + "\n\n" + screen_now(P, fund, names, base))
    (OUT / "screen_now.md").write_text(txt, encoding="utf-8")
    print(txt)
