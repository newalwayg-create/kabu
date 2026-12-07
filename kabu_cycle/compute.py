"""相場サイクルの計算。入力は終値の表だけ（取得は fetch.py）なので、合成データでも試せる。

- 局面の値動き = その局面の業種を等ウェイト、業種の中は銘柄を等ウェイト（大型株1つに引っ張られないように）
- 超過リターン = 局面の騰落率 − TOPIX(1306) の騰落率（%）
- 時計の位置 = 4局面の WINDOW 日超過リターンを各局面の向きに足し合わせたベクトル（SMOOTH 日で指数平滑）。
  過去1年の大きさの上位5%点で割って、円の中（半径1）に収める。
- 今日の動き = 場中の5分足で、前日の位置からどちらへ動いたか。
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .phases import BENCH, PHASES, tickers

WINDOW = 20      # 位置を決める期間（営業日）
TRAIL = 40       # 軌跡に描く日数
SCALE_PCT = 95   # 円の半径に当てる、過去1年の大きさの分位点
SMOOTH = 5       # 位置の指数平滑（日）。日々のぶれで軌跡がギザギザにならないように
ALPHA = 2 / (SMOOTH + 1)


def _phase_returns(ret: pd.DataFrame) -> pd.DataFrame:
    """銘柄のリターン（行=時点）→ 局面のリターン。"""
    sec = {}
    for s, ts in tickers().items():
        cols = [t for t in ts if t in ret.columns]
        if cols:
            sec[s] = ret[cols].mean(axis=1, skipna=True)
    sec = pd.DataFrame(sec)
    return pd.DataFrame({k: sec[[s for s in p["sectors"] if s in sec]].mean(axis=1, skipna=True) for k, p in PHASES.items()})


def daily_levels(close: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """日足終値 → 局面の指数（初日=1）と TOPIX の指数。"""
    close = close.sort_index().ffill(limit=3)
    ret = close.pct_change(fill_method=None)
    ph = (1 + _phase_returns(ret).fillna(0)).cumprod()
    b = close[BENCH] / close[BENCH].dropna().iloc[0]
    return ph, b


def excess(ph: pd.DataFrame, b: pd.Series, n: int) -> pd.DataFrame:
    """n 期間の超過リターン（%）。"""
    return (ph / ph.shift(n) - (b / b.shift(n)).values[:, None]) * 100


def vector(ex: pd.DataFrame) -> pd.DataFrame:
    x = sum(ex[k] * p["vec"][0] for k, p in PHASES.items())
    y = sum(ex[k] * p["vec"][1] for k, p in PHASES.items())
    return pd.DataFrame({"x": x, "y": y})


def quadrant(x: float, y: float) -> str:
    if y >= 0:
        return "gyoseki" if x >= 0 else "kinyu"
    return "gyaku_kinyu" if x >= 0 else "gyaku_gyoseki"


def _clip(x: float, y: float, r: float = 0.95) -> tuple[float, float]:
    m = math.hypot(x, y)
    return (x, y) if m <= r else (x * r / m, y * r / m)


def build(close: pd.DataFrame, intraday: pd.DataFrame | None = None) -> dict:
    """close: 日足終値（列=ティッカー、BENCH を含む）。intraday: 今日の5分足終値（なくてもよい）。

    intraday がある場合、close には今日の行が入っていてもいなくてもよい（今日の分は intraday で作り直す）。
    """
    close = close.sort_index()
    today = None
    if intraday is not None and not intraday.dropna(how="all").empty:
        intraday = intraday.sort_index().dropna(how="all")
        today = intraday.index[-1].date()
        close = close[close.index.date < today]  # 前日までの終値
    ph, b = daily_levels(close)

    # 過去の位置（日足）と、円の大きさの基準
    v = vector(excess(ph, b, WINDOW)).dropna().ewm(alpha=ALPHA, adjust=False).mean()
    scale = float(np.percentile(np.hypot(v.x, v.y).tail(250), SCALE_PCT)) or 1.0
    trail = [{"d": d.strftime("%Y-%m-%d"), "x": round(cx, 4), "y": round(cy, 4)}
             for d, (cx, cy) in ((d, _clip(r.x / scale, r.y / scale)) for d, r in v.tail(TRAIL).iterrows())]

    # 場中: 前日終値からのリターンを前日までの指数につなげる
    today_moves = []
    ex_today = None
    if today is not None:
        prev = close.ffill().iloc[-1]
        cols = [c for c in intraday.columns if c in prev.index]
        r_in = intraday[cols].ffill() / prev[cols] - 1
        ph_r = _phase_returns(r_in)
        b_r = r_in[BENCH]
        base_ph, base_b = ph.iloc[-WINDOW], b.iloc[-WINDOW]  # WINDOW 日前（今日を含めて WINDOW 期間）
        lv_ph = ph.iloc[-1] * (1 + ph_r)
        lv_b = b.iloc[-1] * (1 + b_r)
        ex_w = (lv_ph / base_ph - (lv_b / base_b).values[:, None]) * 100
        vi = vector(ex_w).dropna() * ALPHA + v.iloc[-1] * (1 - ALPHA)  # 今日の分も同じ平滑をかける
        for t, r in vi.iterrows():
            cx, cy = _clip(r.x / scale, r.y / scale)
            today_moves.append({"t": t.strftime("%H:%M"), "x": round(cx, 4), "y": round(cy, 4)})
        ex_today = ((ph_r.iloc[-1] - b_r.iloc[-1]) * 100)
        # 表の 1週・1ヶ月にも今日を入れる
        last_ph = lv_ph.iloc[-1]
        last_b = lv_b.iloc[-1]
        ph = pd.concat([ph, last_ph.to_frame(pd.Timestamp(today)).T])
        b = pd.concat([b, pd.Series([last_b], index=[pd.Timestamp(today)])])
    else:
        ex_today = excess(ph, b, 1).iloc[-1]

    ex5, ex21 = excess(ph, b, 5).iloc[-1], excess(ph, b, 21).iloc[-1]
    cur = today_moves[-1] if today_moves else trail[-1]
    prev_pos = trail[-1] if today_moves else (trail[-2] if len(trail) > 1 else trail[-1])
    now_q = quadrant(cur["x"], cur["y"])
    best = max(PHASES, key=lambda k: ex_today[k])

    asof = (f"{today} {today_moves[-1]['t']}" if today_moves else ph.index[-1].strftime("%Y-%m-%d") + " 引け")
    return {
        "asof": asof,
        "intraday": bool(today_moves),
        "window": WINDOW,
        "phases": [{"key": k, "label": p["label"], "desc": p["desc"], "color": p["color"],
                    "today": round(float(ex_today[k]), 2), "w1": round(float(ex5[k]), 2), "m1": round(float(ex21[k]), 2)}
                   for k, p in PHASES.items()],
        "now": {"phase": now_q, "x": cur["x"], "y": cur["y"]},
        "prev": {"x": prev_pos["x"], "y": prev_pos["y"]},
        "best_today": best,
        "trail": trail,
        "today_moves": today_moves,
    }
