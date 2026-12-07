"""相場サイクル・33業種の資金フロー・注目業種の計算。入力は終値と出来高の表だけ（取得は fetch.py）。

考え方と根拠は research/cycle/results.md と README の kabu_cycle の節。要点:
- 業種の値動き = 代表銘柄の等ウェイト。超過リターン = 業種 − TOPIX(1306)
- 業種の時計上の位置 = 直近3年の週次で測った（金利感応度, 景気感応度）。手で割り振らない
- 時計の針 = 33業種の20日超過リターンを各業種の位置で重み付けして足したもの（5日の指数平滑）
- 資金の流出入 = 超過リターンが自分のふだんの振れ幅の何倍か（z）＋売買代金がふだんの何倍か。
  価格と売買代金からの推定で、実際の資金の出入りを数えたものではない。翌週・翌月の予測力もない（results.md 4）
- 注目業種 = 12-1ヶ月の業種モメンタム上位（Moskowitz & Grinblatt 1999）。日本のこのデータでは
  上位5業種が年 +10%（対TOPIX、t=2.9）だが、上位−下位の差は t=1.5 で弱い。売買の合図ではない
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .clean import ETF_MAX, clean_close
from .phases import BENCH, ETFS, PHASES, RATE, SECTORS, quadrant, tickers

WINDOW = 20       # 針の位置を決める期間（営業日）
TRAIL = 40        # 軌跡に描く日数
SCALE_PCT = 95    # 円の半径に当てる、過去1年の大きさの分位点
SMOOTH = 5        # 針の指数平滑（日）
ALPHA = 2 / (SMOOTH + 1)
BETA_WEEKS = 156  # 感応度を測る期間（週）
Z_FLOW = 1.0      # 流入・流出とみなす、超過リターンの大きさ（ふだんの振れ幅の何倍か）
VOL_UP = 1.2      # 売買代金が「増えている」とみなす倍率
SESSION_MIN = 330  # 東証の取引時間（9:00-11:30, 12:30-15:30）
PERIODS = {"d": 1, "w": 5, "m": 21}
TO_BASE = {"d": 20, "w": 60, "m": 126}  # 売買代金を比べる過去の期間

EVIDENCE = {  # research/cycle/results.md（2015-2026、33業種161銘柄）
    "clockwise": "針は5日ごとに見ると時計回りがやや多い（57%、2021〜）。ただし1つの型にいるのは中央値6日で、数年単位の「季節」ではなく数週間の揺れ",
    "momentum": "12-1ヶ月の業種モメンタム上位5業種: 対TOPIX 年+10.0%（t=2.9）、上位−下位 年+7.5%（t=1.5）",
    "flow": "1日・1週・1ヶ月の相対騰落や売買代金の急増は、翌週・翌月の相対騰落を当てない（|t|<2.1、むしろ少し逆向き）",
}


# ---------- 部品 ----------
def _clip(x: float, y: float, r: float = 0.95) -> tuple[float, float]:
    m = math.hypot(x, y)
    return (x, y) if m <= r else (x * r / m, y * r / m)


def _returns(close: pd.DataFrame) -> pd.DataFrame:
    r = close.pct_change(fill_method=None)
    for e in ETFS:
        if e in r:
            r.loc[r[e].abs() > ETF_MAX, e] = np.nan
    return r


def sector_returns(r: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({s: r[[t for t in ts if t in r]].mean(axis=1, skipna=True) for s, ts in tickers().items()})


def _wk(x):
    return (1 + x.fillna(0)).resample("W-FRI").prod() - 1


def sensitivities(sec_r: pd.DataFrame, mkt: pd.Series, rate: pd.Series, weeks: int = BETA_WEEKS) -> pd.DataFrame:
    """業種ごとの 景気感応度（TOPIXへのβ）と 金利感応度（債券ETFの逆向きへのβ、TOPIXを除いて）。"""
    W, m, b = _wk(sec_r).tail(weeks), _wk(mkt).tail(weeks), _wk(rate).tail(weeks)
    rows = {}
    for s in sec_r:
        y = (W[s] - m).values
        X = np.column_stack([np.ones(len(m)), m.values, -b.values])
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        rows[s] = {"beta_m": 1 + coef[1], "beta_r": coef[2]}
    d = pd.DataFrame(rows).T
    for k, a in (("x", "beta_r"), ("y", "beta_m")):
        z = (d[a] - d[a].mean()) / (d[a].std() or 1)
        d[k] = z / (z.abs().max() or 1)
    return d


def _vec(e: pd.DataFrame, co: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in e.columns if c in co.index]
    return pd.DataFrame({"x": e[cols] @ co.loc[cols, "x"] / len(cols), "y": e[cols] @ co.loc[cols, "y"] / len(cols)})


def _flow_state(z: float, vr: float | None) -> str:
    if z >= Z_FLOW:
        return "流入" + ("（代金増）" if vr and vr >= VOL_UP else "")
    if z <= -Z_FLOW:
        return "流出" + ("（代金増）" if vr and vr >= VOL_UP else "")
    return ""


def _session_fraction(t: pd.Timestamp) -> float:
    m = (t.hour - 9) * 60 + t.minute + 5  # 5分足の終わりまで
    if m > 150:
        m = max(150, m - 60)  # 昼休み
    return min(1.0, max(5, m) / SESSION_MIN)


def _r(v, d=2):
    return None if v is None or (isinstance(v, float) and not math.isfinite(v)) else round(float(v), d)


# ---------- 本体 ----------
def build(close: pd.DataFrame, volume: pd.DataFrame | None = None,
          intraday: pd.DataFrame | None = None, intraday_volume: pd.DataFrame | None = None) -> dict:
    """close/volume: 日足（列=ティッカー、BENCH と RATE を含む）。intraday*: 今日の5分足（なくてもよい）。"""
    close = close.sort_index()
    volume = (volume if volume is not None else close * 0 + 1).reindex(index=close.index, columns=close.columns)
    today, frac = None, 1.0
    if intraday is not None and not intraday.dropna(how="all").empty:
        intraday = intraday.sort_index().dropna(how="all")
        today = intraday.index[-1].date()
        keep = close.index.date < today
        close, volume = close[keep], volume[keep]
        frac = _session_fraction(intraday.index[-1])
    cc = clean_close(close)

    # 今日の行を足す（場中の最新値）。桁ずれは前日比 0.6〜1.67倍 の外なら捨てる
    r_in = None
    if today is not None:
        prev = cc.ffill().iloc[-1]
        cols = [c for c in intraday.columns if c in prev.index]
        ratio = intraday[cols].ffill() / prev[cols]
        ratio = ratio.where((ratio > 0.6) & (ratio < 1.67))
        r_in = ratio - 1
        for e in ETFS:
            if e in r_in:
                r_in.loc[r_in[e].abs() > ETF_MAX, e] = np.nan
        last = prev.copy()
        last[cols] = prev[cols] * (1 + r_in.iloc[-1].fillna(0))
        cc = pd.concat([cc, last.to_frame(pd.Timestamp(today)).T])
        if intraday_volume is not None:
            iv = intraday_volume.reindex(columns=cols).fillna(0).sum()
            vrow = pd.Series(np.nan, index=volume.columns)
            vrow[cols] = iv / frac  # 1日分に引き延ばした推定
            volume = pd.concat([volume, vrow.to_frame(pd.Timestamp(today)).T])
        else:
            volume = pd.concat([volume, volume.iloc[[-1]].set_axis([pd.Timestamp(today)])])

    r = _returns(cc)
    sec = sector_returns(r)
    mkt = r[BENCH]
    ex = sec.sub(mkt, axis=0)
    lv = (1 + ex.fillna(0)).cumprod()
    nd = len(lv) - (1 if today is not None else 0)  # 前日までの行数

    # 業種の位置（前日までのデータで測る）
    co = sensitivities(sec.iloc[:nd], mkt.iloc[:nd], r[RATE].iloc[:nd])

    # 針（日足、前日まで）
    e20 = lv.iloc[:nd] / lv.iloc[:nd].shift(WINDOW) - 1
    v = _vec(e20 * 100, co).dropna().ewm(alpha=ALPHA, adjust=False).mean()
    scale = float(np.percentile(np.hypot(v.x, v.y).tail(250), SCALE_PCT)) or 1.0
    trail = [{"d": d.strftime("%Y-%m-%d"), "x": round(a, 4), "y": round(b, 4)}
             for d, (a, b) in ((d, _clip(q.x / scale, q.y / scale)) for d, q in v.tail(TRAIL).iterrows())]

    # 場中の針
    moves, start = [], None
    if r_in is not None:
        sec_in = sector_returns(r_in).sub(r_in[BENCH], axis=0)  # 前日終値からの業種の超過（累積）
        base, l0 = lv.iloc[nd - WINDOW], lv.iloc[nd - 1]
        e_in = (l0 * (1 + sec_in.fillna(0))) / base - 1
        vi = _vec(e_in * 100, co) * ALPHA + v.iloc[-1] * (1 - ALPHA)
        # 基準点 = 今日の値動きがゼロ（前日終値のまま）だった場合の位置。20日の窓が1日ずれる分と平滑の分はここに入る
        b0 = _vec(((l0 / base - 1) * 100).to_frame().T, co).iloc[0] * ALPHA + v.iloc[-1] * (1 - ALPHA)
        start = dict(zip(("x", "y"), (round(c, 4) for c in _clip(b0.x / scale, b0.y / scale))))
        for t, q in vi.dropna().iterrows():
            a, b = _clip(q.x / scale, q.y / scale)
            moves.append({"t": t.strftime("%H:%M"), "x": round(a, 4), "y": round(b, 4)})

    cur = moves[-1] if moves else trail[-1]
    prev_pos = start if moves else (trail[-2] if len(trail) > 1 else trail[-1])

    # n日の超過リターン（今日を含む）
    exn = {k: (lv.iloc[-1] / lv.iloc[-1 - n] - 1) * 100 for k, n in PERIODS.items()}
    sd = ex.iloc[-250:].std() * 100  # 業種ごとの1日のふだんの振れ幅
    # 売買代金（業種合計）
    to = (cc * volume.reindex_like(cc)).reindex(columns=[t for ts in tickers().values() for t in ts])
    sec_to = pd.DataFrame({s: to[[t for t in ts if t in to]].sum(axis=1, min_count=1) for s, ts in tickers().items()})
    tor = {}
    for k, n in PERIODS.items():
        recent = sec_to.iloc[-n:].mean()
        past = sec_to.iloc[-n - TO_BASE[k]:-n].mean()
        tor[k] = recent / past
    mom = (lv.iloc[-22] / lv.iloc[-253] - 1) * 100 if len(lv) > 253 else pd.Series(np.nan, index=lv.columns)
    mom_rank = mom.rank(ascending=False)

    # 銘柄ごと（代表銘柄）
    px = cc
    sr = {k: (px.iloc[-1] / px.iloc[-1 - n] - 1) * 100 - (px[BENCH].iloc[-1] / px[BENCH].iloc[-1 - n] - 1) * 100
          for k, n in PERIODS.items()}

    sectors = []
    for s in SECTORS:
        q = quadrant(co.at[s, "x"], co.at[s, "y"])
        row = {"name": s, "phase": q, "x": _r(co.at[s, "x"], 3), "y": _r(co.at[s, "y"], 3),
               "beta_m": _r(co.at[s, "beta_m"]), "beta_r": _r(co.at[s, "beta_r"]),
               "mom": _r(mom[s], 1), "mom_rank": None if pd.isna(mom_rank[s]) else int(mom_rank[s]), "flow": {}}
        for k, n in PERIODS.items():
            z = exn[k][s] / (sd[s] * math.sqrt(n)) if sd[s] > 0 else 0.0
            vr = tor[k][s]
            row["flow"][k] = {"ex": _r(exn[k][s]), "z": _r(z, 1), "vol": _r(vr), "state": _flow_state(z, vr if pd.notna(vr) else None)}
        row["stocks"] = [{"code": c, "name": nm, "close": _r(px[c + ".T"].iloc[-1], 1),
                          **{k: _r(sr[k].get(c + ".T")) for k in PERIODS}}
                         for c, nm in SECTORS[s].items() if c + ".T" in px]
        sectors.append(row)

    # 4つの型ごとの成績
    groups = {k: [s["name"] for s in sectors if s["phase"] == k] for k in PHASES}
    phases = []
    for k, p in PHASES.items():
        g = groups[k]
        f = (lambda key: _r(float(np.mean([exn[key][s] for s in g]))) if g else None)
        phases.append({"key": k, **p, "sectors": g, "today": f("d"), "w1": f("w"), "m1": f("m")})
    best = max((p for p in phases if p["today"] is not None), key=lambda p: p["today"])["key"]

    picks = [s["name"] for s in sorted(sectors, key=lambda s: s["mom_rank"] or 99)[:5] if s["mom_rank"]]
    topix = {k: _r((px[BENCH].iloc[-1] / px[BENCH].iloc[-1 - n] - 1) * 100) for k, n in PERIODS.items()}
    asof = f"{today} {moves[-1]['t']}" if moves else cc.index[-1].strftime("%Y-%m-%d") + " 引け"
    return {
        "asof": asof, "intraday": bool(moves), "window": WINDOW, "topix": topix,
        "phases": phases, "now": {"phase": quadrant(cur["x"], cur["y"]), "x": cur["x"], "y": cur["y"]},
        "prev": {"x": prev_pos["x"], "y": prev_pos["y"]}, "best_today": best,
        "trail": trail, "today_moves": moves, "sectors": sectors, "picks": picks, "evidence": EVIDENCE,
        "params": {"z_flow": Z_FLOW, "vol_up": VOL_UP, "beta_weeks": BETA_WEEKS},
    }
