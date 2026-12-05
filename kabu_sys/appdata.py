"""スマホアプリ（PWA）用のデータと、プッシュ通知の文面を作る.

    python -m kabu_sys app        # → app/data.json（画面のデータ）と app/notify.json（通知の文面）

毎日1回、引け後に実行する（GitHub Actions）。判定は終値ベース、売買は翌営業日の寄付き。
"""
from __future__ import annotations

import dataclasses
import json
import math

import numpy as np
import pandas as pd

from . import backtest as B
from .config import ROOT, SWING_OFFICIAL, Rules

APP = ROOT / "app"
STYLES = {"dip": "①押し目買い", "kenri": "②権利取り前", "rotation": "③ローテーション"}


def _num(x, nd=1):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


def _series(P, code: str, n: int = 160) -> dict:
    f = P.f
    c = f["Close"][code].ffill().iloc[-n:]
    s200 = f["sma200"][code].ffill().iloc[-n:]
    s25 = f["sma25"][code].ffill().iloc[-n:]
    return {"d": [d.strftime("%m/%d") for d in c.index], "c": [_num(v) for v in c],
            "s200": [_num(v) for v in s200], "s25": [_num(v) for v in s25]}


def _holdings(P, names: dict, rules: Rules) -> list[dict]:
    """journal の未決済の買い → 今日の売り判定."""
    from .journal import load_journal
    j = load_journal()
    if j.empty:
        return []
    op = j[j["売日"].isna()]
    f, last = P.f, P.cal[-1]
    out = []
    for _, r in op.iterrows():
        code = str(r["コード"])
        style = str(r.get("型") or "") if str(r.get("型")) != "nan" else ""
        strat = str(r.get("戦略") or "swing")
        h = {"id": int(r["id"]), "code": code, "name": r.get("銘柄") or names.get(code, ""), "strategy": strat,
             "style": STYLES.get(style, style), "paper": str(r.get("練習")) == "yes",
             "buy_date": pd.Timestamp(r["買日"]).strftime("%Y-%m-%d"), "buy": _num(r["買値"]), "qty": _num(r["株数"], 3),
             "stop": _num(r.get("損切り")), "target": _num(r.get("目標")), "sell": None, "reasons": []}
        if code not in P.codes:
            h["note"] = "データなし（判定できない）"
            out.append(h)
            continue
        c = float(f["Close"][code].ffill().iat[-1])
        held = int(np.busday_count(pd.Timestamp(r["買日"]).date(), last.date()))
        ne, nx = int(P.next_earn[code].iat[-1]), int(P.days_to_exdiv[code].iat[-1])
        h.update({"close": _num(c), "pl_pct": _num((c / h["buy"] - 1) * 100, 2) if h["buy"] else None,
                  "held_days": held, "earn_days": ne if ne < 999 else None, "exdiv_days": nx if nx < 999 else None,
                  "chart": _series(P, code)})
        why = []
        if strat == "swing":
            pr = B.pattern_rules(dataclasses.replace(rules, **SWING_OFFICIAL), style or "dip")
            if h["stop"] is not None and c <= h["stop"]:
                why.append("損切り" if c < (h["buy"] or 0) else "利益確保")
            elif h["target"] is not None and c >= h["target"]:
                why.append("利確")
            if ne <= pr.earnings_exit_gap:
                why.append("決算前")
            if pr.extra.get("exit_before_exdiv") and nx <= pr.extra["exit_before_exdiv"]:
                why.append("権利落ち2日前")
            if held >= pr.time_stop_days:
                why.append(f"期限（{pr.time_stop_days}営業日）")
            if style == "rotation" and bool(P.sec_outflow[P.sector[code]].iat[-1]):
                why.append("業種が資金流出に転じた")
        else:  # コア（長期保有）
            y, ya = f["yield"][code].ffill().iat[-1], f["yield_avg5"][code].ffill().iat[-1]
            cuts = P.cut_dates.get(code, pd.DatetimeIndex([]))
            if len(cuts) and (cuts > last - pd.Timedelta(days=40)).any():
                why.append("減配")
            elif ya == ya and y < ya * rules.sell_yield_ratio:
                why.append("割高（利回りが過去平均の65%未満）")
        if why:
            h["sell"] = "明日の寄付きで売り"
            h["reasons"] = why
        out.append(h)
    return out


def _candidates(P, names: dict, sim) -> dict:
    out = {}
    for st, lab in STYLES.items():
        t, must, trig = sim.pattern_table(P, names, st)
        rows = []
        for _, r in t.iterrows():
            rows.append({"code": r["コード"], "name": r["銘柄"], "ext": r["外部判定"], "state": r["判定"],
                         "close": _num(r["終値"]), "yield": _num(r["利回り%"], 2), "rsi": _num(r["RSI"]),
                         "stop": _num(r["損切り目安"], 0), "target": _num(r["目標目安"], 0),
                         "earn_days": r["決算まで(見込み)"] if r["決算まで(見込み)"] != "不明" else None,
                         "exdiv_days": r["権利落ちまで(見込み)"] if r["権利落ちまで(見込み)"] != "不明" else None,
                         "warn": r["注意"], "chart": _series(P, r["コード"])})
        out[st] = {"label": lab, "conditions": must + ([trig] if trig else []), "rows": rows}
    return out


def _review() -> dict:
    from .journal import load_journal
    j = load_journal()
    if j.empty:
        return {"closed": 0}
    cl = j[j["売日"].notna()].copy()
    if cl.empty:
        return {"closed": 0, "open": int(j["売日"].isna().sum())}
    cl["ret"] = cl["売値"] / cl["買値"] - 1
    cl["pl"] = (cl["売値"] - cl["買値"]) * cl["株数"]
    m = pd.Timestamp.today().to_period("M")
    month = cl[pd.to_datetime(cl["売日"]).dt.to_period("M") == m]
    return {"closed": int(len(cl)), "open": int(j["売日"].isna().sum()), "win_rate": _num((cl["ret"] > 0).mean() * 100),
            "avg_ret": _num(cl["ret"].mean() * 100, 2), "total_pl": _num(cl["pl"].sum(), 0),
            "month_pl": _num(month["pl"].sum(), 0), "rule_breaks": int((cl.get("ルール通り", "yes") == "no").sum()),
            "paper_closed": int((cl.get("練習", "no") == "yes").sum())}


def build(write: bool = True) -> dict:
    from . import simulate as S
    from .watchlist import load_watch
    rules = Rules()
    u, prices, earn, fund, listing = S.load(rules)
    P = B.build_panel(prices, earn, fund, rules)
    S.project_live(P, prices, earn)
    S._WATCH.update(load_watch())
    names = dict(zip(listing["コード"], listing["銘柄"]))
    hold = _holdings(P, names, rules)
    cands = _candidates(P, names, S)
    weak = bool(P.regime_weak.iat[-1])
    n_swing = sum(1 for h in hold if h["strategy"] == "swing" and not h["paper"])
    cap = rules.max_swing_positions // (2 if weak else 1)
    flow = pd.DataFrame({"score": P.sec_score.iloc[-1], "rs20": P.sec_rs20.iloc[-1] * 100,
                         "in": P.sec_inflow.iloc[-1], "out": P.sec_outflow.iloc[-1]}).sort_values("score", ascending=False)
    data = {
        "asof": P.cal[-1].strftime("%Y-%m-%d"), "generated": pd.Timestamp.now(tz="Asia/Tokyo").strftime("%Y-%m-%d %H:%M"),
        "status": {"market_weak": weak, "swing_open": n_swing, "swing_cap": cap,
                   "message": ("地合いが悪いので同時保有は2銘柄まで" if weak else "通常（同時保有は4銘柄まで）")},
        "holdings": hold, "candidates": cands, "review": _review(),
        "sectors": [{"name": k, "score": _num(v["score"], 2), "rs20": _num(v["rs20"], 1),
                     "state": "流入" if v["in"] else ("流出" if v["out"] else "中立")} for k, v in flow.iterrows()],
        "rules": {"risk_per_trade": rules.risk_per_trade, "max_weight": rules.max_weight},
    }
    sells = [h for h in hold if h["sell"]]
    buys = [(st, r) for st, v in cands.items() for r in v["rows"] if r["state"] == "買いシグナル"]
    lines = [f"【売り】{h['name']} {'・'.join(h['reasons'])}" + ("（練習）" if h["paper"] else "") for h in sells]
    if n_swing < cap:
        lines += [f"【買い{STYLES[st][0]}】{r['name']} {r['close']:.0f}円 損切り{r['stop']:.0f} 目標{r['target']:.0f}" for st, r in buys]
    elif buys:
        lines.append(f"買いシグナル{len(buys)}件（同時保有の上限なので見送り）")
    notify = {"title": f"売り{len(sells)}・買い{len(buys)}（{data['asof']} 引け）", "body": "\n".join(lines[:8]),
              "send": bool(lines)}
    if write:
        APP.mkdir(exist_ok=True)
        (APP / "data.json").write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        (APP / "notify.json").write_text(json.dumps(notify, ensure_ascii=False), encoding="utf-8")
    return data
