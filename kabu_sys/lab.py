"""改善の仮説を、過去データの前半・後半の両方で検証する（偶然の当たりを採用しないための関所）.

合格条件（すべて満たしたものだけ「採用候補」）:
  1. 前半(2017-21)・後半(2022-)の両方で、期待値(R)が今のルールより高い
  2. 両方の期間で PF > 1（=プラス）
  3. 両方の期間で30回以上のトレードがある
結果は journal/lab_registry.csv に全部残す（不合格も消さない。何回試したかが分かるように）。

    python -m kabu_sys lab
"""
from __future__ import annotations

import dataclasses
import json

import pandas as pd

from . import backtest as B
from .config import SWING_OFFICIAL, ROOT, Rules
from .journal import from_backtest
from .review import diagnostics, enrich_trades, summary

REGISTRY = ROOT / "journal" / "lab_registry.csv"
SPLIT = "2022-01-01"
# 今のスイングのルール（計画で使っているもの）
BASELINE = dict(start="2017-07-01", initial_cash=5_000_000, monthly_contribution=0, core_share=0.8,
                max_beta=0.7, **SWING_OFFICIAL)
# 診断とは別に、毎回必ず試す定番の仮説
STANDING = {
    "地合い悪化時はスイングを止める": {"extra": {"block_weak": 1}},
    "業種が資金流出中の時は買わない": {"sector_flow_swing": "not_outflow"},
    "決算まで25営業日以上ある時だけ買う": {"earnings_entry_gap": 25},
    "利確を+15〜20%・最長60日にする": {"target_min_pct": 0.15, "target_max_pct": 0.20, "time_stop_days": 60},
    "買いの合図を2日続伸にする": {"extra": {"trigger": "up2"}},
}


def _ohlc_getter(P):
    cache = {}

    def get(code):
        if code not in cache:
            cache[code] = pd.DataFrame({k: P.f[k][code] for k in ("Open", "High", "Low", "Close")}).dropna()
        return cache[code]
    return get


def evaluate(P, overrides: dict) -> pd.DataFrame:
    kw = {**BASELINE, **overrides}
    if "extra" in overrides:  # 基準の extra（資金流出で早売りしない等）に足す
        kw["extra"] = {**BASELINE.get("extra", {}), **overrides["extra"]}
    res = B.run(P, dataclasses.replace(Rules(), **kw))
    t = from_backtest(res["trades"], P)
    return enrich_trades(t, _ohlc_getter(P)) if len(t) else t


def _halves(t: pd.DataFrame) -> dict:
    out = {}
    for lab, m in [("前半", t["買日"] < SPLIT), ("後半", t["買日"] >= SPLIT)]:
        s = summary(t[m])
        out.update({f"{lab} 回数": s.get("回数", 0), f"{lab} 期待値R": s.get("期待値(R)"), f"{lab} PF": s.get("PF")})
    return out


def run_lab(P) -> pd.DataFrame:
    base_t = evaluate(P, {})
    base = _halves(base_t)
    hyps = {b: c for _, b, c in diagnostics(base_t)}
    hyps.update(STANDING)
    rows = [{"日付": pd.Timestamp.today().strftime("%Y-%m-%d"), "仮説": "（今のルール）", "設定": "{}", **base, "判定": "基準"}]
    for name, ov in hyps.items():
        h = _halves(evaluate(P, ov))
        better = all((h[f"{p} 期待値R"] or -9) > (base[f"{p} 期待値R"] or -9) for p in ("前半", "後半"))
        pf_ok = all((h[f"{p} PF"] or 0) > 1 for p in ("前半", "後半"))
        n_ok = all(h[f"{p} 回数"] >= 30 for p in ("前半", "後半"))
        verdict = "採用候補" if better and pf_ok and n_ok else ("保留(回数不足)" if better and pf_ok else "不合格")
        rows.append({"日付": rows[0]["日付"], "仮説": name, "設定": json.dumps(ov, ensure_ascii=False), **h, "判定": verdict})
    df = pd.DataFrame(rows)
    REGISTRY.parent.mkdir(exist_ok=True)
    old = pd.read_csv(REGISTRY) if REGISTRY.exists() else pd.DataFrame()
    pd.concat([old, df], ignore_index=True).to_csv(REGISTRY, index=False, encoding="utf-8-sig")
    return df
