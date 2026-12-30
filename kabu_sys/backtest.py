"""コア（高配当・NISA優先）＋サテライト（スイング・特定口座）の日次バックテスト.

売買のタイミング:
  - シグナルは当日終値までの情報で判定し、翌営業日の寄付きで約定（後知恵なし）
  - スイングの損切り・利確は逆指値/指値として場中に約定（窓開けは寄付き値で約定）
  - 給料日（毎月25日以降の最初の営業日）に入金し、翌営業日にコアを買い増し
口座:
  - コアは NISA 成長投資枠を優先（年240万・生涯1200万）。枠を超えた分は特定口座
  - スイングは特定口座（損益通算できるため）
  - 税金は特定口座の (売買損益 + 配当) を年末に通算して 20.315%
"""
from __future__ import annotations

import dataclasses

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import THEME_BLACKLIST, Rules
from .indicators import enrich, regular_dividends
from .portfolio import corr_filter, expected_returns, ledoit_wolf, metrics, optimize

PARK = "1489.T"  # 割安な個別株がない時のコア資金の待機先（日経高配当株50 ETF）
SYNTH_EARN = ["02-07", "05-10", "08-07", "11-07"]  # 決算日が取れない銘柄の代替（3月決算の標準的な時期）


# ------------------------------------------------------------------ 準備
@dataclass
class Panel:
    cal: pd.DatetimeIndex
    f: dict  # field -> DataFrame (cal x code)
    codes: list
    next_earn: pd.DataFrame  # 次の決算日まで何営業日か
    days_to_exdiv: pd.DataFrame  # 次の権利落ち日まで何営業日か
    cut_dates: dict  # code -> 減配が判明した日（権利落ち日）
    div_dates: dict  # code -> 配当の権利落ち日
    sector: pd.Series
    fund_ok: pd.Series
    regime_weak: pd.Series  # True なら地合い悪化
    first_date: dict        # 株価データの初日（上場日の代わり）
    sec_score: pd.DataFrame  # 33業種の資金フロースコア(0〜1)
    sec_rs20: pd.DataFrame   # 33業種の20日相対リターン（対 全銘柄平均）
    sec_inflow: pd.DataFrame
    sec_outflow: pd.DataFrame
    buzz: pd.DataFrame       # 直近120営業日に「急に話題」の動きがあった
    mkt_ret: pd.Series       # 全銘柄等ウェイトの日次リターン（ベータ計算用）


def _earn_dates(dates: list, cal: pd.DatetimeIndex) -> list:
    known = sorted(pd.Timestamp(d) for d in dates)
    years = range(cal[0].year - 1, cal[-1].year + 2)
    if not known:
        return sorted(pd.Timestamp(f"{y}-{md}") for y in years for md in SYNTH_EARN)
    out = set(known)
    first = known[0]
    seed = [d for d in known if d < first + pd.Timedelta(days=365)]
    for d in seed:  # 既知の最古の1年分を1年ずつ過去へ延ばす（日本企業の決算日は毎年ほぼ同じ）
        k = 1
        while d - pd.Timedelta(days=365 * k) >= cal[0] - pd.Timedelta(days=400):
            out.add(d - pd.Timedelta(days=365 * k))
            k += 1
    return sorted(out)


def _days_to_next(event_dates: list, cal: pd.DatetimeIndex) -> np.ndarray:
    """各営業日から見て、次のイベント（当日含む）まで何営業日か."""
    if not event_dates:
        return np.full(len(cal), 9999)
    pos = np.searchsorted(cal.values, np.array(event_dates, dtype="datetime64[ns]"))
    pos = np.unique(pos[pos < len(cal)])
    out = np.full(len(cal), 9999)
    nxt = 9999
    j = len(pos) - 1
    for i in range(len(cal) - 1, -1, -1):
        while j >= 0 and pos[j] >= i:
            nxt = pos[j]
            j -= 1
        out[i] = nxt - i if nxt != 9999 else 9999
    return out


def _cut_events(ev: pd.Series, tol: float = 0.95) -> pd.DatetimeIndex:
    """直近k回の配当合計 < その前のk回の合計×tol となった権利落ち日（k=年間の支払回数）.

    暦年で合計すると権利落ち日のずれで「減配」と誤判定しやすいため、支払い回数ベースで比べる.
    """
    if len(ev) < 2:
        return pd.DatetimeIndex([])
    out = []
    for j in range(len(ev)):
        d = ev.index[j]
        past = ev[(ev.index > d - pd.Timedelta(days=3 * 365)) & (ev.index <= d)]
        k = int(np.clip(round(len(past) / 3), 1, 4)) if d - ev.index[0] > pd.Timedelta(days=3 * 365) else \
            int(np.clip(round(len(ev[ev.index <= d]) / max(1, (d - ev.index[0]).days / 365)), 1, 4))
        if j + 1 < 2 * k:
            continue
        now, prev = ev.iloc[j - k + 1:j + 1].sum(), ev.iloc[j - 2 * k + 1:j - k + 1].sum()
        if now < prev * tol:
            out.append(d)
    return pd.DatetimeIndex(out)


def build_panel(prices: dict, earnings: dict, fund: pd.DataFrame, rules: Rules) -> Panel:
    bench = prices["1306.T"]
    cal = bench.index[bench.index >= pd.Timestamp("2011-01-01")]
    codes = [c for c in prices if c[0].isdigit() and c in set(fund["コード"])]
    if rules.use_park_etf:
        codes.append(PARK)
    fields = ["Open", "High", "Low", "Close", "Dividends", "sma25", "sma75", "sma200", "rsi", "atr",
              "obv_slope", "cmf", "mfi", "ret63", "ttm_div", "yield", "yield_avg5", "turnover", "turn_ratio", "Volume"]
    cols = {k: {} for k in fields}
    ne, ex, ad = {}, {}, {}
    for c in codes:
        e = enrich(prices[c]).reindex(cal)
        for k in fields:
            cols[k][c] = e[k]
        ne[c] = _days_to_next(_earn_dates(earnings.get(c, []), cal), cal)
        dv = prices[c]["Dividends"]
        exd = list(dv[dv > 0].index)
        ex[c] = _days_to_next(exd, cal)
        rd = regular_dividends(dv.fillna(0.0))  # 特別配当の翌年を「減配」と誤判定しないように
        ad[c] = _cut_events(rd[rd > 0])
    f = {k: pd.DataFrame(v, index=cal) for k, v in cols.items()}
    f["Close_ff"] = f["Close"].ffill()
    f["sma5"] = f["Close"].rolling(5).mean()
    f["sma10"] = f["Close"].rolling(10).mean()
    n225 = prices["^N225"]["Close"].reindex(cal).ffill()
    vol20 = np.log(n225).diff().rolling(20).std() * np.sqrt(250)
    weak = (n225 < n225.rolling(rules.regime_ma).mean()) | (vol20 > rules.regime_vol)
    fd = fund.set_index("コード")
    divd = {c: prices[c]["Dividends"][prices[c]["Dividends"] > 0].index for c in codes}
    sector = fd["業種"].reindex(codes).fillna("?").where(lambda x: x.index != PARK, "ETF")
    # ---- 33業種の資金フロー: 相対リターン(20日) と 売買代金シェアの変化(20日÷120日平均)
    ret = f["Close_ff"].pct_change(fill_method=None).clip(-0.3, 0.3)
    stocks = [c for c in codes if c != PARK]
    mkt = ret[stocks].mean(axis=1)
    sec_ret = ret[stocks].T.groupby(sector[stocks]).mean().T
    rs20 = (1 + sec_ret).rolling(20).apply(np.prod, raw=True) - (1 + mkt).rolling(20).apply(np.prod, raw=True).values[:, None]
    to = f["turnover"][stocks].T.groupby(sector[stocks]).sum().T
    share = to.div(to.sum(axis=1), axis=0)
    tchg = share / share.rolling(120).mean()
    score = (rs20.rank(axis=1, pct=True) + tchg.rank(axis=1, pct=True)) / 2
    inflow = (score >= 0.67) & (rs20 > 0)
    outflow = (score <= 0.33) & (rs20 < 0)
    # ---- 「急に話題」: 売買代金が平常の3倍＋3か月で+30% → 以後120営業日は除外
    bz = (f["turn_ratio"] >= rules.buzz_turnover_ratio) & (f["ret63"] >= rules.buzz_ret63)
    buzz = bz.astype(float).rolling(120, min_periods=1).max() > 0
    # データ初日が取得開始日付近なら「昔から上場」とみなす（上場日の代わり）
    t0 = min(v.index[0] for v in prices.values()) + pd.Timedelta(days=45)
    first = {c: (prices[c].index[0] if prices[c].index[0] > t0 else pd.Timestamp("1990-01-01")) for c in codes}
    from .data import save_cached
    save_cached("sector_flow", {"score": score, "rs20": rs20, "inflow": inflow, "outflow": outflow,
                                "sector": sector, "buzz_last": buzz.iloc[-1]})  # 売買記録の自動入力に使う
    return Panel(cal, f, codes, pd.DataFrame(ne, index=cal), pd.DataFrame(ex, index=cal), ad, divd,
                 sector, fd["ファンダ合格"].reindex(codes).fillna(False), weak.fillna(False),
                 first, score, rs20, inflow, outflow, buzz, mkt)


def by_stock(p: Panel, sec_df: pd.DataFrame) -> pd.DataFrame:
    """業種ごとの表を銘柄ごとに展開する."""
    cols = [c for c in p.codes]
    out = sec_df.reindex(columns=p.sector[cols].values)
    out.columns = cols
    return out


def div_streak(p: Panel, strict: bool) -> pd.DataFrame:
    """各日時点で「年間の普通配当が前年以上（strict なら前年超）」が何年続いているか（最大6年）.

    直近12か月の普通配当（特別配当は除く）を1年(245営業日)ずつさかのぼって比べる。
    """
    key = "_streak_gt" if strict else "_streak_ge"
    if key not in p.f:
        t = p.f["ttm_div"]
        n = pd.DataFrame(0, index=t.index, columns=t.columns)
        alive = pd.DataFrame(True, index=t.index, columns=t.columns)
        for k in range(1, 7):
            a, b = t.shift(245 * (k - 1)), t.shift(245 * k)
            step = (a > b * 1.001) if strict else (a >= b * 0.995)
            alive &= step.fillna(False) & (b > 0).fillna(False)
            n += alive.astype(int)
        p.f[key] = n
    return p.f[key]


def div_quality(p: Panel, rules: Rules) -> pd.DataFrame:
    """配当の質の条件（連続増配/減配なし・利回り上限）. 条件がなければ全部 True."""
    f = p.f
    ok = f["Close"].notna()
    if rules.div_growth_years:
        ok &= div_streak(p, rules.div_growth_strict) >= rules.div_growth_years
    if rules.yield_max:
        ok &= f["yield"] <= rules.yield_max
    return ok


def swing_conditions(p: Panel, rules: Rules) -> dict:
    """スイングの買い条件を1つずつ返す（どの条件でどれだけ減るかを見るため）."""
    f = p.f
    c, lo = f["Close"], f["Low"]
    b = rules.pullback_band
    ex = rules.extra
    touch = (((lo - f["sma25"]).abs() <= b * f["sma25"]) | ((lo - f["sma75"]).abs() <= b * f["sma75"]))
    touch = touch.astype(float).rolling(ex.get("touch_days", 3), min_periods=1).max() > 0
    ok = p.fund_ok & ~pd.Series([cc in THEME_BLACKLIST for cc in p.codes], p.codes)
    if rules.swing_style == "dip":
        return _dip_conditions(p, rules, ok)
    if rules.swing_style in ("value", "kenri", "restart", "breakout", "rsi2", "rotation", "pead", "macdrsi"):
        return _pattern_conditions(p, rules, ok)
    conds = {
        "ファンダ合格・テーマ外": pd.DataFrame(np.broadcast_to(ok.reindex(c.columns).values, c.shape), c.index, c.columns),
        "流動性(売買代金5千万円以上)": f["turnover"] >= ex.get("min_turnover", 5e7),
        "急に話題でない": ~p.buzz,
        "3か月+50%以下": f["ret63"] <= rules.theme_3m_return,
        "200日線より上": c > f["sma200"],
        "25日/75日線まで押した": touch & (c > f["sma75"] * (1 - b)),
        f"RSI {rules.rsi_low:.0f}〜{rules.rsi_high:.0f}": (f["rsi"] >= rules.rsi_low) & (f["rsi"] <= rules.rsi_high),
        "CMF>0": f["cmf"] > ex.get("cmf_min", 0.0),
        "OBV上昇": (f["obv_slope"] > 0) if not ex.get("no_obv") else c.notna(),
        "陽線": (c > f["Open"]) if not ex.get("no_up_day") else c.notna(),
    }
    if rules.sector_flow_swing == "inflow":
        conds["業種が資金流入"] = by_stock(p, p.sec_inflow).fillna(False)
    elif rules.sector_flow_swing == "not_outflow":
        conds["業種が資金流出でない"] = ~by_stock(p, p.sec_outflow).fillna(False)
    return conds


def _dip_conditions(p: Panel, rules: Rules, ok: pd.Series) -> dict:
    """高配当株の深い押し目（長期は上昇中・高値から下げて長期線付近・売られすぎ・下げ止まり）."""
    f = p.f
    c, s200 = f["Close"], f["sma200"]
    rsi_low5 = f["rsi"].rolling(5, min_periods=1).min()
    conds = {
        "ファンダ合格・テーマ外": pd.DataFrame(np.broadcast_to(ok.reindex(c.columns).values, c.shape), c.index, c.columns),
        f"売買代金{rules.dip_min_turnover / 1e4:.0f}万円以上": f["turnover"] >= rules.dip_min_turnover,
        "急に話題でない": ~p.buzz,
        f"配当利回り{rules.dip_yield_min:.0f}%以上": f["yield"] >= rules.dip_yield_min,
        "200日線が半年前より上": s200 > s200.shift(rules.dip_trend_days),
        f"60日高値から{rules.dip_drop_min:.0%}以上下げた": c <= f["High"].rolling(60).max() * (1 - rules.dip_drop_min),
        f"200日線の−{rules.dip_long_band:.0%}以内": c >= s200 * (1 - rules.dip_long_band),
        f"直近5日にRSI{rules.dip_rsi_max:.0f}以下": rsi_low5 <= rules.dip_rsi_max,
    }
    if rules.div_growth_years or rules.yield_max:
        conds["配当の質(減配なし・利回り上限)"] = div_quality(p, rules)
    ex = rules.extra
    if ex.get("dryup"):
        v = f["Volume"]
        conds["売り枯れ(5日出来高が60日平均の8割以下)"] = v.rolling(5).mean() <= v.rolling(60).mean() * 0.8
    if ex.get("macd_up"):
        conds["MACDヒストグラムが2日続けて改善"] = _macd_hist_up(c)
    if rules.dip_turn_up:
        conds.update(_trigger(f, ex.get("trigger", "up")))
    if rules.sector_flow_swing == "inflow":
        conds["業種が資金流入"] = by_stock(p, p.sec_inflow).fillna(False)
    elif rules.sector_flow_swing == "not_outflow":
        conds["業種が資金流出でない"] = ~by_stock(p, p.sec_outflow).fillna(False)
    return conds


def _macd(c: pd.DataFrame):
    m = c.ewm(span=12, adjust=False, min_periods=26).mean() - c.ewm(span=26, adjust=False, min_periods=26).mean()
    return m, m - m.ewm(span=9, adjust=False).mean()


def _macd_hist_up(c: pd.DataFrame) -> pd.DataFrame:
    _, h = _macd(c)
    return (h > h.shift()) & (h.shift() > h.shift(2))


def _trigger(f: dict, kind: str) -> dict:
    """買う日の「下げ止まり」の合図."""
    c, o, h, lo = f["Close"], f["Open"], f["High"], f["Low"]
    if kind == "up":
        return {"前日より高く引けた": c > c.shift()}
    if kind == "hammer":  # 下ヒゲ: 安値から値幅の半分以上戻して引けた
        return {"下ヒゲ(安値から値幅の半分以上戻した)": (np.minimum(o, c) - lo) >= 0.5 * (h - lo).where(h > lo)}
    if kind == "ma5":
        s5 = c.rolling(5).mean()
        return {"5日線を上抜けた": (c > s5) & (c.shift() <= s5.shift())}
    if kind == "up2":
        return {"2日続けて前日より高く引けた": (c > c.shift()) & (c.shift() > c.shift(2))}
    if kind == "outside":  # 前日の高値を上抜けて引けた
        return {"前日の高値を上抜けて引けた": c > h.shift()}
    return {}


def _base_quality(p: Panel, rules: Rules, ok: pd.Series) -> dict:
    f = p.f
    c = f["Close"]
    conds = {
        "ファンダ合格・テーマ外": pd.DataFrame(np.broadcast_to(ok.reindex(c.columns).values, c.shape), c.index, c.columns),
        f"売買代金{rules.dip_min_turnover / 1e4:.0f}万円以上": f["turnover"] >= rules.dip_min_turnover,
        "急に話題でない": ~p.buzz,
        f"配当利回り{rules.dip_yield_min:.0f}%以上": f["yield"] >= rules.dip_yield_min,
    }
    if rules.div_growth_years or rules.yield_max:
        conds["配当の質(減配なし・利回り上限)"] = div_quality(p, rules)
    return conds


def _pattern_conditions(p: Panel, rules: Rules, ok: pd.Series) -> dict:
    """高配当の別パターン.

    value  : 割安反発 — 利回りが自分の過去5年平均よりかなり高い（歴史的に安い）＋売られすぎ＋下げ止まり
    kenri  : 権利取り前 — 権利落ちの20〜40営業日前に買い、権利落ちの直前に売る（配当狙いの買いが入る前に先回り）
    restart: 再上昇 — 上昇トレンドで25日線を割る押しの後、MACDが上向きに戻って25日線を回復
    """
    f, ex = p.f, rules.extra
    c, s25, s200 = f["Close"], f["sma25"], f["sma200"]
    conds = _base_quality(p, rules, ok)
    st = rules.swing_style
    if st == "value":
        conds[f"利回りが過去5年平均の{ex.get('cheap', 1.15):.2f}倍以上"] = f["yield"] >= f["yield_avg5"] * ex.get("cheap", 1.15)
        conds[f"直近5日にRSI{rules.dip_rsi_max:.0f}以下"] = f["rsi"].rolling(5, min_periods=1).min() <= rules.dip_rsi_max
        if ex.get("not_falling", 1):
            conds["200日線が3か月前の−3%以内（下落が急でない）"] = s200 >= s200.shift(60) * 0.97
    elif st == "kenri":
        lo_, hi_ = ex.get("kenri_from", 20), ex.get("kenri_to", 40)
        d = p.days_to_exdiv
        conds[f"権利落ちまで{lo_}〜{hi_}営業日"] = (d >= lo_) & (d <= hi_)
        if ex.get("kenri_trend", 1):
            conds["75日線より上"] = c > f["sma75"]
    elif st == "restart":
        conds["200日線より上・200日線が上向き"] = (c > s200) & (s200 > s200.shift(20))
        conds["直近10日に25日線を割った"] = (c < s25).astype(float).rolling(10, min_periods=1).max() > 0
        _, h = _macd(c)
        conds["MACDヒストグラムがプラスに転じた"] = (h > 0) & (h.shift() <= 0)
        conds["25日線を回復"] = c > s25
    elif st == "breakout":
        h, lo, v = f["High"], f["Low"], f["Volume"]
        conds["200日線より上・200日線が上向き"] = (c > s200) & (s200 > s200.shift(20))
        conds["1年来の高値を終値で更新"] = c > h.rolling(250).max().shift(1)
        rng = h.rolling(60).max().shift(1) / lo.rolling(60).min().shift(1) - 1
        conds[f"直前3か月の値幅{ex.get('base_range', 0.20):.0%}以内（もみ合い）"] = rng <= ex.get("base_range", 0.20)
        conds["出来高が20日平均の1.5倍以上"] = v >= v.rolling(20).mean().shift(1) * 1.5
        conds["3か月+50%以下"] = f["ret63"] <= rules.theme_3m_return
    elif st == "rsi2":
        from .indicators import rsi as _rsi
        conds["200日線より上"] = c > s200
        conds[f"RSI(2)が{ex.get('rsi2_max', 10)}以下"] = _rsi(c, 2) <= ex.get("rsi2_max", 10)
        conds["5日線より下"] = c < f["sma5"]
    elif st == "rotation":
        inflow = by_stock(p, p.sec_inflow).fillna(False)
        was = inflow.shift(10).fillna(False)
        conds["業種が最近10日以内に資金流入へ転じた"] = inflow & ~was
        sec_ret = by_stock(p, p.sec_rs20)
        r20 = c / c.shift(20) - 1
        conds["業種の中で強い（20日騰落が業種平均以上）"] = (r20 - p.mkt_ret.rolling(20).sum().values[:, None]) >= sec_ret
        conds["25日線>75日線・25日線より上"] = (c > s25) & (s25 > f["sma75"])
    elif st == "macdrsi":  # RSIとMACDの組み合わせ: 上昇トレンドで、MACDが0より下でゴールデンクロス＋RSIが50を上抜け
        m, h = _macd(c)
        gc = ((h > 0) & (h.shift() <= 0) & (m < 0)).astype(float).rolling(5, min_periods=1).max() > 0
        r = f["rsi"]
        conds["200日線より上・200日線が上向き"] = (c > s200) & (s200 > s200.shift(20))
        conds["直近5日にMACDが0より下でゴールデンクロス"] = gc
        conds["RSIが50を上抜け"] = (r > 50) & (r.shift() <= 50)
    elif st == "pead":
        ne = p.next_earn
        z = (ne == 0)
        pos = pd.DataFrame(np.where(z.values, np.arange(len(ne))[:, None], np.nan), ne.index, ne.columns).ffill()
        since = np.arange(len(ne))[:, None] - pos
        v = f["Volume"]
        conds["決算発表から1〜3営業日"] = (since >= 1) & (since <= 3)
        conds[f"決算後2日で+{ex.get('pead_jump', 0.05):.0%}以上"] = c / c.shift(2) - 1 >= ex.get("pead_jump", 0.05)
        conds["出来高が20日平均の2倍以上（直近3日）"] = (v / v.rolling(20).mean().shift(3)).rolling(3).max() >= 2
        conds["75日線より上"] = c > f["sma75"]
        conds["3か月+50%以下"] = f["ret63"] <= rules.theme_3m_return
    trig = ex.get("trigger", "up" if st in ("value", "kenri") else None)
    if trig:
        conds.update(_trigger(f, trig))
    return conds


# 組み合わせ（swing_style="dip+kenri"）の時、各パターンに上書きする設定
# 型ごとの設定（Rules の項目はそのまま、それ以外は extra に入る）。売りの判定もこの設定で行う
PATTERN_OVERRIDES = {
    "kenri": {"kenri_from": 30, "kenri_to": 50, "exit_before_exdiv": 2},
    # 高値ブレイク: 伸びる間は持つ（+1ATRで建値に、以後は高値−3ATR）。最長60日
    "breakout": {"trail": True, "trail_atr": 3.0, "stop_atr": 2.0, "stop_max_pct": 0.08,
                 "target_min_pct": 0.5, "target_max_pct": 0.5, "time_stop_days": 60},
    # RSI(2): 5日線を回復したら売る。最長10日
    "rsi2": {"exit_above_sma5": 1, "time_stop_days": 10, "target_min_pct": 0.10, "target_max_pct": 0.10},
    # セクターローテーション: その業種が資金流出に転じたら売る
    "rotation": {"sector_flow_exit": True},
    # 決算後の上昇: 伸びる間は持つ。次の決算の前に手仕舞い（共通ルール）
    "pead": {"trail": True, "trail_atr": 3.0, "target_min_pct": 0.5, "target_max_pct": 0.5, "time_stop_days": 50},
}
_RULE_FIELDS = set(Rules.__dataclass_fields__)


def swing_signals(p: Panel, rules: Rules) -> pd.DataFrame:
    sig = None
    for v in swing_conditions(p, rules).values():
        v = v.fillna(False) if hasattr(v, "fillna") else v
        sig = v.copy() if sig is None else (sig & v.values)
    return sig


def pattern_rules(rules: Rules, style: str) -> Rules:
    ov = PATTERN_OVERRIDES.get(style, {})
    if "+" not in rules.swing_style and rules.extra.get("no_pattern_overrides"):
        ov = {}
    kw = {k: v for k, v in ov.items() if k in _RULE_FIELDS}
    ex = {**rules.extra, **{k: v for k, v in ov.items() if k not in _RULE_FIELDS}}
    return dataclasses.replace(rules, **kw, swing_style=style, extra=ex)


def swing_signal_styles(p: Panel, rules: Rules) -> pd.DataFrame:
    """各日・各銘柄で、どのパターンの買いシグナルか（なければ空文字）. 先に書いたパターンが優先."""
    out = None
    for st in rules.swing_style.split("+"):
        sg = swing_signals(p, pattern_rules(rules, st))
        lab = pd.DataFrame(np.where(sg.values, st, ""), sg.index, sg.columns)
        out = lab if out is None else out.where(out != "", lab)
    return out


# ------------------------------------------------------------------ 本体
@dataclass
class Holding:
    nisa_sh: float = 0.0
    nisa_cost: float = 0.0
    tax_sh: float = 0.0
    tax_cost: float = 0.0

    @property
    def shares(self):
        return self.nisa_sh + self.tax_sh


@dataclass
class Swing:
    code: str
    shares: float
    entry: float
    stop: float
    target: float
    entry_i: int
    atr: float = 0.0
    high: float = 0.0
    armed: bool = False  # trail_after_target で目標に届いた
    armed_i: int = -1  # 目標に届いた日
    style: str = ""


@dataclass
class State:
    core_cash: float = 0.0
    swing_cash: float = 0.0
    core: dict = field(default_factory=dict)
    swings: dict = field(default_factory=dict)
    nisa_used_year: float = 0.0
    nisa_book: float = 0.0  # 生涯枠の使用額（売却で翌年復活）
    nisa_freed: float = 0.0
    tax_gain_year: float = 0.0  # 特定口座の年間 売買損益+配当（税引前）
    contributed: float = 0.0
    withdrawn: float = 0.0
    taxes: float = 0.0


def run(p: Panel, rules: Rules, withdraw: bool = False, end: str | None = None) -> dict:
    f = p.f
    cal = p.cal
    sty = swing_signal_styles(p, rules)
    sig = sty != ""
    _prc = {}

    def _pr(style):
        style = style or rules.swing_style
        if style not in _prc:
            _prc[style] = pattern_rules(rules, style) if style in PATTERN_OVERRIDES or "+" in rules.swing_style else rules
        return _prc[style]
    O, H, L, C, CF = f["Open"], f["High"], f["Low"], f["Close"], f["Close_ff"]
    rets = CF.pct_change(fill_method=None)
    i0 = int(cal.searchsorted(pd.Timestamp(rules.start)))
    i1 = len(cal) if end is None else int(cal.searchsorted(pd.Timestamp(end)))
    s = State(core_cash=rules.initial_cash * rules.core_share,
              swing_cash=rules.initial_cash * (1 - rules.core_share))
    s.contributed = rules.initial_cash
    pending_core = bool(rules.initial_cash)
    pending_swing_entries: list = []
    pending_exits: set = set()
    pending_exits_reason: dict = {}
    withdraw_flag = None
    months_paid = 0
    month_flag = None
    month_start_eq = rules.initial_cash
    peak = rules.initial_cash
    halt_until = -1
    block_month = None
    log_daily, log_trades, log_rebal, log_month = [], [], [], []
    skips: dict = {}  # シグナルが出たのに買わなかった理由（件数）

    def skip(why, n=1):
        skips[why] = skips.get(why, 0) + n
    inc = {"div_nisa": 0.0, "div_tax": 0.0, "gain_nisa": 0.0, "gain_tax": 0.0}

    def px(code, i):
        v = CF.iat[i, CF.columns.get_loc(code)]
        return float(v) if v == v else 0.0

    def equity(i):
        v = s.core_cash + s.swing_cash
        v += sum(h.shares * px(c, i) for c, h in s.core.items())
        v += sum(w.shares * px(w.code, i) for w in s.swings.values())
        return v

    def no_cut(code, i) -> bool:
        """5年以上配当・直近5年減配なし・直近400日に配当あり.

        上場5年未満（データ初日が5年以内）の銘柄は「上場来ずっと減配なし・配当2年以上」で可.
        """
        d = cal[i]
        dd = p.div_dates[code]
        past = dd[dd <= d]
        if len(past) == 0 or past[-1] < d - pd.Timedelta(days=400):
            return False
        listed = (d - p.first_date[code]).days / 365
        need = rules.no_cut_years if listed >= rules.no_cut_years + 0.5 else listed - 1
        if need < rules.min_div_years_new - 1e-9 or past[0] > d - pd.Timedelta(days=365 * need):
            return False
        cuts = p.cut_dates[code]
        return not ((cuts <= d) & (cuts > d - pd.Timedelta(days=365 * max(need, 1)))).any()

    dq = div_quality(p, rules) if (rules.div_growth_years or rules.yield_max) else None

    def core_eligible(i) -> list:
        y, ya, r63 = f["yield"].iloc[i], f["yield_avg5"].iloc[i], f["ret63"].iloc[i]
        ok = p.fund_ok & (y >= rules.yield_min) & (y >= ya * rules.buy_yield_ratio) & (r63 <= rules.theme_3m_return)
        ok &= ~p.buzz.iloc[i].reindex(ok.index).fillna(False)
        if rules.div_growth_years or rules.yield_max:
            ok &= dq.iloc[i].reindex(ok.index).fillna(False)
        if rules.sector_flow_core:  # 資金流出が続いている業種は、流出が止まるまで待つ
            out_sec = p.sec_outflow.iloc[i]
            ok &= ~p.sector.reindex(ok.index).map(out_sec).fillna(False).astype(bool)
        out = [c for c in ok[ok].index if c not in THEME_BLACKLIST and no_cut(c, i)]
        return sorted(out, key=lambda c: -(y[c] / ya[c]))  # 自分の過去平均よりどれだけ割安か

    def buy_core(code, amount, price, i):
        nonlocal pending_core
        if amount <= 0 or price <= 0:
            return
        price *= 1 + rules.slippage
        h = s.core.setdefault(code, Holding())
        room = max(0.0, min(rules.nisa_growth_annual - s.nisa_used_year,
                            rules.nisa_growth_lifetime - s.nisa_book))
        a_n = min(amount, room)
        if a_n > 0:
            h.nisa_sh += a_n / price
            h.nisa_cost += a_n
            s.nisa_used_year += a_n
            s.nisa_book += a_n
        a_t = amount - a_n
        if a_t > 0:
            h.tax_sh += a_t / price
            h.tax_cost += a_t
        s.core_cash -= amount
        log_trades.append({"日付": cal[i], "区分": "待機ETF買" if code == PARK else "コア買", "コード": code, "金額": round(amount),
                           "NISA": round(a_n), "価格": round(price, 1)})

    def sell_core(code, price, i, why, value=None):
        """value を指定すると一部売却（NISA分から先に売る: 値上がり益が非課税で、生涯枠も翌年復活）."""
        h = s.core[code]
        price *= 1 - rules.slippage
        want = h.shares if value is None else min(h.shares, value / price)
        sn = min(h.nisa_sh, want)
        st = want - sn
        cn = h.nisa_cost * (sn / h.nisa_sh) if h.nisa_sh else 0.0
        ct = h.tax_cost * (st / h.tax_sh) if h.tax_sh else 0.0
        g_n, g_t = sn * price - cn, st * price - ct
        h.nisa_sh -= sn
        h.nisa_cost -= cn
        h.tax_sh -= st
        h.tax_cost -= ct
        if h.shares * price < 1000:
            s.core.pop(code)
        s.core_cash += want * price
        s.nisa_freed += cn  # 翌年に生涯枠が復活
        s.tax_gain_year += g_t
        inc["gain_nisa"] += g_n
        inc["gain_tax"] += g_t
        if code != PARK:
            log_trades.append({"日付": cal[i], "区分": f"コア売({why})", "コード": code,
                               "金額": round(want * price), "損益": round(g_n + g_t), "価格": round(price, 1)})

    def close_swing(code, price, i, why):
        w = s.swings.pop(code)
        price *= 1 - rules.slippage
        g = (price - w.entry) * w.shares
        s.swing_cash += price * w.shares
        s.tax_gain_year += g
        inc["gain_tax"] += g
        log_trades.append({"日付": cal[i], "区分": f"スイング売({why})", "コード": code, "株数": w.shares,
                           "金額": round(price * w.shares), "損益": round(g), "損益%": round((price / w.entry - 1) * 100, 2),
                           "保有日数": i - w.entry_i, "価格": round(price, 1)})

    def rebalance_core(i):
        held = [c for c in s.core if c != PARK]
        cands = core_eligible(i)
        new = [c for c in cands if c not in held][:15]
        win = rets.iloc[max(0, i - rules.cov_lookback):i]
        win = win[[c for c in held + new if c in win]].dropna(axis=1, thresh=int(len(win) * 0.8)).fillna(0)
        new = corr_filter([c for c in new if c in win], [h for h in held if h in win], win, rules.max_pair_corr)
        names = [c for c in held if c in win] + new
        ni = i + 1 if i + 1 < len(cal) else i
        o = O.iloc[ni]

        def opx(c):
            return float(o[c]) if o[c] == o[c] else px(c, i)

        tot_eq = equity(i)
        core_val = s.core_cash + sum(h.shares * px(c, i) for c, h in s.core.items())
        if names and core_val > 0:
            win = win[names]
            cov = ledoit_wolf(win)
            mu = expected_returns(win, f["yield"].iloc[i][names])
            scale = tot_eq / core_val  # 上限は総資産に対する比率なのでコア内の比率に換算
            mk = p.mkt_ret.iloc[max(0, i - rules.cov_lookback):i]
            betas = win.apply(lambda col: np.cov(col, mk)[0, 1] / mk.var())
            w = optimize(mu, cov, p.sector[names], rules.rf, min(1.0, rules.max_weight * scale),
                         min(1.0, rules.max_sector * scale), rules.min_div_ratio,
                         betas=betas, max_beta=rules.max_beta)
            # 上限超過分の削減（値上がりで膨らんだ銘柄・業種）
            for c in held:
                v = s.core[c].shares * px(c, i)
                if v > (rules.max_weight + 0.05) * tot_eq:
                    sell_core(c, opx(c), ni, "上限超過", v - rules.max_weight * tot_eq)
            secv = pd.Series({c: s.core[c].shares * px(c, i) for c in s.core if c != PARK}, dtype=float)
            for sec, v in secv.groupby(p.sector.reindex(secv.index)).sum().items():
                if v > (rules.max_sector + 0.05) * tot_eq:
                    top = secv[p.sector.reindex(secv.index) == sec].idxmax()
                    sell_core(top, opx(top), ni, "業種上限", v - rules.max_sector * tot_eq)
            cheap = set(cands)
            deficits = {c: w[c] * core_val - (s.core[c].shares * px(c, i) if c in s.core else 0) for c in names}
            deficits = {c: d for c, d in deficits.items() if d > 0 and c in cheap}
            tot = sum(deficits.values())
            park_val = s.core[PARK].shares * px(PARK, i) if PARK in s.core else 0.0
            if tot > s.core_cash and park_val > 0:  # 待機ETFを売って割安株の購入資金に回す
                sell_core(PARK, opx(PARK), ni, "待機解除", min(park_val, tot - s.core_cash))
            budget = s.core_cash
            for c, d in sorted(deficits.items(), key=lambda kv: -kv[1]):
                amt = min(d, budget * d / tot)
                if amt >= 3000:
                    buy_core(c, amt, opx(c), ni)
        # 余った資金は高配当ETFで待機（設定でオンの時だけ。既定は現金で待つ）
        if rules.use_park_etf and s.core_cash >= 10000 and opx(PARK) > 0:
            buy_core(PARK, s.core_cash, opx(PARK), ni)
        # 毎回の評価: 総ポートフォリオ（コア+スイング）
        allw = {c: h.shares * px(c, i) for c, h in s.core.items()}
        for w_ in s.swings.values():
            allw[w_.code] = allw.get(w_.code, 0) + w_.shares * px(w_.code, i)
        allw = pd.Series(allw)
        allw = allw[allw > 0]
        if len(allw):
            win2 = rets.iloc[max(0, i - rules.cov_lookback):i][allw.index].fillna(0)
            m = metrics(allw, expected_returns(win2, f["yield"].iloc[i][allw.index]), ledoit_wolf(win2), rules.rf)
            mk2 = p.mkt_ret.iloc[max(0, i - rules.cov_lookback):i]
            pr = (win2 * (allw / allw.sum())).sum(axis=1)
            m["ベータ"] = float(np.cov(pr, mk2)[0, 1] / mk2.var())
            m["現金比率%"] = (s.core_cash + s.swing_cash) / equity(i) * 100
            sec = p.sector.reindex(allw.index)
            m.update({"日付": cal[i], "銘柄数": len(allw), "コア候補数": len(cands),
                      "最大業種比率%": float(allw.groupby(sec).sum().max() / equity(i) * 100),
                      "最大銘柄比率%": float(allw.max() / equity(i) * 100)})
            log_rebal.append(m)

    for i in range(i0, i1):
        d = cal[i]
        # ---- 年替わり: 税金精算と NISA 年間枠リセット
        if i > i0 and cal[i - 1].year != d.year:
            t = max(0.0, s.tax_gain_year) * rules.tax
            s.taxes += t
            from_sw = min(t, max(0.0, s.swing_cash))  # スイングの現金から、足りなければコアの現金から払う
            s.swing_cash -= from_sw
            s.core_cash -= t - from_sw
            s.tax_gain_year = 0.0
            s.nisa_used_year = 0.0
            s.nisa_book -= s.nisa_freed
            s.nisa_freed = 0.0
        # ---- 寄付き: 前日に決めた売買
        for code in list(pending_exits):
            if code in s.core and O[code].iat[i] == O[code].iat[i]:
                sell_core(code, float(O[code].iat[i]), i, pending_exits_reason.get(code, ""))
            pending_exits.discard(code)
        for code, stop_d, tgt_pct, style in pending_swing_entries:
            o = O[code].iat[i]
            if o != o or code in s.swings:
                continue
            eq_now = equity(i - 1)
            o_f = float(o) * (1 + rules.slippage)
            lot = 1 if rules.s_kabu else rules.lot
            sh = math.floor(rules.risk_per_trade * eq_now / stop_d / lot) * lot
            sh = min(sh, math.floor(rules.max_weight * eq_now / o_f / lot) * lot)
            sh = min(sh, math.floor(s.swing_cash / o_f / lot) * lot)
            if sh < lot:
                skip("資金不足（スイング用の現金が足りない）")
                continue
            s.swing_cash -= sh * o_f
            s.swings[code] = Swing(code, sh, o_f, o_f - stop_d, o_f * (1 + tgt_pct), i,
                                   atr=stop_d / _pr(style).stop_atr, high=o_f, style=style)
            log_trades.append({"日付": d, "区分": "スイング買", "型": style, "コード": code, "株数": sh,
                               "金額": round(sh * o_f), "価格": round(o_f, 1),
                               "損切り": round(o_f - stop_d, 1), "目標": round(o_f * (1 + tgt_pct), 1)})
        pending_swing_entries = []
        # ---- 場中: 逆指値（損切り）と指値（利確）。S株は逆指値が使えないので引け後に判定
        for code, w in list(s.swings.items()) if not rules.s_kabu else []:
            o, h, l_ = O[code].iat[i], H[code].iat[i], L[code].iat[i]
            if o != o:
                continue
            if o <= w.stop:
                close_swing(code, float(o), i, "損切り(窓)")
            elif l_ <= w.stop:
                close_swing(code, w.stop, i, "損切り")
            elif o >= w.target:
                close_swing(code, float(o), i, "利確(窓)")
            elif h >= w.target:
                close_swing(code, w.target, i, "利確")
        # ---- 配当（権利落ち日に計上。実際の入金は約3か月後だが簡略化）
        dv = f["Dividends"].iloc[i]
        for code, h in s.core.items():
            v = dv.get(code, 0.0)
            if v == v and v > 0:
                s.core_cash += h.nisa_sh * v + h.tax_sh * v
                s.tax_gain_year += h.tax_sh * v
                inc["div_nisa"] += h.nisa_sh * v
                inc["div_tax"] += h.tax_sh * v
        for code, w in s.swings.items():
            v = dv.get(code, 0.0)
            if v == v and v > 0:
                s.swing_cash += w.shares * v
                s.tax_gain_year += w.shares * v
                inc["div_tax"] += w.shares * v
        # ---- 入金（給料日 = 25日以降の最初の営業日）
        ym = (d.year, d.month)
        if d.day >= 25 and month_flag != ym:
            month_flag = ym
            base_amt = rules.contrib_first_amount if months_paid < rules.contrib_first_months else rules.monthly_contribution
            months_paid += 1
            amt = base_amt + (rules.bonus_contribution if d.month in (6, 12) else 0)
            if rules.flex_swing and months_paid <= rules.extra.get("swing_only_months", 0):
                # スイング先行: 最初のNか月はコアに回さず、全額スイング資金として持ち続ける
                s.swing_cash += amt
            elif rules.flex_swing:
                # 状況で決める: 前月の待機資金でスイングに使われなかった分はコアへ回し、今月分は全額スイング待機
                s.core_cash += max(0.0, s.swing_cash)
                s.swing_cash = min(0.0, s.swing_cash) + amt
            else:
                s.core_cash += amt * rules.core_share
                s.swing_cash += amt * (1 - rules.core_share)
            s.contributed += amt
            pending_core = True
        eq = equity(i)
        # ---- 月初: リスク管理の基準値
        if i == i0 or cal[i - 1].month != d.month:
            month_start_eq = eq
            block_month = None
            # 月次の所得集計（税引後）
            log_month.append({"月": d.to_period("M"), **{k: v for k, v in inc.items()}})
            for k in inc:
                inc[k] = 0.0
        peak = max(peak, eq)
        if eq <= month_start_eq * (1 - rules.monthly_loss_limit) and month_start_eq > 0:
            block_month = ym
        if peak > 0 and eq <= peak * (1 - rules.dd_halt) and halt_until < i:
            halt_until = i + rules.dd_halt_days
        # ---- 引け後: スイングの手仕舞い判定（決算前・期限・資金流出）
        for code, w in list(s.swings.items()):
            pr = _pr(w.style)
            ne = p.next_earn[code].iat[i]
            c_ = C[code].iat[i]
            if c_ != c_:
                continue
            why = None
            if pr.trail:
                w.high = max(w.high, float(c_))
                if w.high >= w.entry + w.atr:
                    w.stop = max(w.stop, w.entry, w.high - pr.trail_atr * w.atr)
            tat = pr.extra.get("trail_after_target")  # 目標に届いたら売らずに、そこから高値−k×ATRで追いかける（検証用）
            if tat and (w.armed or c_ >= w.target):
                if not w.armed:
                    w.armed_i = i
                w.armed = True
                w.high = max(w.high, float(c_))
                lock = w.entry * (1 + pr.extra.get("lock_pct", 0.02))
                if tat > 0:
                    w.stop = max(w.stop, lock, w.high - tat * w.atr)
                else:  # tat < 0: 5日線を終値で割ったら売る（最低でも lock は守る）
                    w.stop = max(w.stop, lock)
                    if c_ < f[pr.extra.get("trail_ma", "sma5")][code].iat[i]:
                        w.stop = max(w.stop, float(c_))
            hat = pr.extra.get("hold_after_target")  # 目標に届いてから何日で売るか（検証用）
            if pr.s_kabu and c_ <= w.stop:
                why = "損切り" if c_ < w.entry else "利益確保"
            elif pr.s_kabu and not pr.trail and not tat and c_ >= w.target:
                why = "利確"
            elif hat and w.armed and i - w.armed_i >= hat:
                why = "利確"
            elif ne <= pr.earnings_exit_gap:
                why = "決算前"
            elif (ebx := pr.extra.get("exit_before_exdiv")) and p.days_to_exdiv[code].iat[i] <= ebx:
                why = "権利落ち前"
            elif pr.extra.get("exit_above_sma5") and c_ > f["sma5"][code].iat[i] and i > w.entry_i:
                why = "5日線回復"
            elif i - w.entry_i >= pr.time_stop_days:
                why = "期限"
            elif not pr.extra.get("no_flow_exit") and f["obv_slope"][code].iat[i] < 0 and f["cmf"][code].iat[i] < -0.05 and c_ > w.entry:
                why = "資金流出"
            elif pr.sector_flow_exit and p.sec_outflow[p.sector[code]].iat[i]:
                why = "業種資金流出"
            if why and i + 1 < len(cal):
                o_next = O[code].iat[i + 1]
                if o_next == o_next:
                    # 翌寄付きで売るのと同値なので、ここで翌日の寄付き約定として処理
                    close_swing(code, float(o_next), i + 1, why)
        # ---- 引け後: コアの売り判定（減配・割高）
        for code in [c for c in s.core if c != PARK]:
            y, ya = f["yield"][code].iat[i], f["yield_avg5"][code].iat[i]
            if not no_cut(code, i):
                pending_exits.add(code)
                pending_exits_reason[code] = "減配"
            elif y == y and ya == ya and y < ya * rules.sell_yield_ratio:
                pending_exits.add(code)
                pending_exits_reason[code] = "割高"
        # ---- 引け後: コアの買い増し（入金のあった日）
        if pending_core:
            rebalance_core(i)
            pending_core = False
        # ---- 引け後: スイングの新規エントリー判定
        cap = rules.max_swing_positions // (2 if p.regime_weak.iat[i] else 1)
        if rules.extra.get("block_weak") and p.regime_weak.iat[i]:
            cap = 0
        today = sig.iloc[i]
        raw = [c for c in today[today].index if c not in s.swings]
        if raw and i + 1 < len(cal):
            if len(s.swings) >= cap:
                skip("同時保有の上限（地合い悪化で半分を含む）", len(raw))
                raw = []
            elif block_month == ym:
                skip("月間損失制限（月初比−2%）", len(raw))
                raw = []
            elif i < halt_until:
                skip("下落停止（高値から−10%）", len(raw))
                raw = []
        if raw:
            c1 = [c for c in raw if p.next_earn[c].iat[i] >= rules.earnings_entry_gap]
            skip("決算が近い（15営業日以内）", len(raw) - len(c1))
            cands = [c for c in c1 if p.days_to_exdiv[c].iat[i] > rules.exdiv_block_days]
            skip("権利落ち日の直前", len(c1) - len(cands))
            cands.sort(key=lambda c: -(p.sec_score[p.sector[c]].iat[i] + f["cmf"][c].iat[i]))
            held = list(s.swings) + list(s.core)
            win = rets.iloc[max(0, i - 120):i].fillna(0)
            n0 = len(cands)
            cands = corr_filter(cands, held, win, rules.max_pair_corr)
            skip("保有銘柄との相関が高い", n0 - len(cands))
            # 業種上限
            secval = {}
            for c, h in s.core.items():
                secval[p.sector[c]] = secval.get(p.sector[c], 0) + h.shares * px(c, i)
            for w in s.swings.values():
                secval[p.sector[w.code]] = secval.get(p.sector[w.code], 0) + w.shares * px(w.code, i)
            room = cap - len(s.swings)
            skip("同じ日に複数シグナル（枠を超えた分）", max(0, len(cands) - room))
            for c in cands[:room]:
                if secval.get(p.sector[c], 0) > rules.max_sector * eq:
                    skip("業種上限（1業種25%）")
                    continue
                cl, a = float(C[c].iat[i]), float(f["atr"][c].iat[i])
                pr = _pr(sty[c].iat[i])
                stop_d = min(pr.stop_atr * a, pr.stop_max_pct * cl)
                tgt = float(np.clip(pr.target_atr * a / cl, pr.target_min_pct, pr.target_max_pct))
                pending_swing_entries.append((c, stop_d, tgt, sty[c].iat[i]))
        # ---- お小遣いモード: 過去12か月の税引後所得が月3万を超えていれば引き出す
        if withdraw and d.day >= 25 and withdraw_flag != ym and len(log_month) >= 13:
            withdraw_flag = ym
            net12 = _net_income(log_month[-12:], rules.tax)
            if net12 / 12 >= rules.target_monthly_net:
                take = min(rules.target_monthly_net, s.swing_cash + s.core_cash)
                from_sw = min(take, s.swing_cash)
                s.swing_cash -= from_sw
                s.core_cash -= take - from_sw
                s.withdrawn += take
        log_daily.append({"日付": d, "月": ym, "総資産": equity(i), "入金累計": s.contributed,
                          "引出累計": s.withdrawn, "税金累計": s.taxes, "コア": sum(h.shares * px(c, i) for c, h in s.core.items()),
                          "スイング": sum(w.shares * px(w.code, i) for w in s.swings.values()),
                          "現金": s.core_cash + s.swing_cash, "NISA生涯使用": s.nisa_book})
    log_month.append({"月": cal[i1 - 1].to_period("M") + 1, **inc})
    daily = pd.DataFrame(log_daily).set_index("日付")
    months = pd.DataFrame(log_month)
    # log_month[k] は「その月の前月分」の集計なので1か月ずらす
    months["月"] = months["月"] - 1
    months = months.iloc[1:].set_index("月")
    months["税引後所得"] = _monthly_net(months, rules.tax)
    return {"daily": daily, "trades": pd.DataFrame(log_trades), "rebal": pd.DataFrame(log_rebal),
            "months": months, "state": s, "skips": skips}


def _net_income(rows: list, tax: float) -> float:
    m = pd.DataFrame(rows)
    taxable = m["div_tax"].sum() + m["gain_tax"].sum()
    return m["div_nisa"].sum() + m["gain_nisa"].sum() + (taxable * (1 - tax) if taxable > 0 else taxable)


def _monthly_net(m: pd.DataFrame, tax: float) -> pd.Series:
    taxable = m["div_tax"] + m["gain_tax"]
    return m["div_nisa"] + m["gain_nisa"] + np.where(taxable > 0, taxable * (1 - tax), taxable)


# ------------------------------------------------------------------ ベンチマーク
def benchmark(prices: dict, ticker: str, rules: Rules, cal: pd.DatetimeIndex) -> pd.Series:
    """同じ入金スケジュールで ETF を毎月買うだけの場合（NISA優先・分配金再投資）."""
    df = prices[ticker].reindex(cal)
    o, c, dv = df["Open"], df["Close"].ffill(), df["Dividends"].fillna(0)
    i0 = int(cal.searchsorted(pd.Timestamp(rules.start)))
    cash, sh_n, sh_t, used_y, book = rules.initial_cash, 0.0, 0.0, 0.0, 0.0
    flag, out = None, {}
    for i in range(i0, len(cal)):
        d = cal[i]
        if i > i0 and cal[i - 1].year != d.year:
            used_y = 0.0
        if dv.iat[i] > 0:
            cash += sh_n * dv.iat[i] + sh_t * dv.iat[i] * (1 - rules.tax)
        if d.day >= 25 and flag != (d.year, d.month):
            flag = (d.year, d.month)
            cash += rules.monthly_contribution + (rules.bonus_contribution if d.month in (6, 12) else 0)
        if cash > 1000 and o.iat[i] == o.iat[i]:
            pr = o.iat[i] * (1 + rules.slippage)
            room = max(0.0, min(rules.nisa_growth_annual - used_y, rules.nisa_growth_lifetime - book))
            a_n = min(cash, room)
            sh_n += a_n / pr
            sh_t += (cash - a_n) / pr
            used_y += a_n
            book += a_n
            cash = 0.0
        out[d] = cash + (sh_n + sh_t) * (c.iat[i] if c.iat[i] == c.iat[i] else 0)
    return pd.Series(out)


def stats(daily_equity: pd.Series, flows: pd.Series, rf: float) -> dict:
    """入出金を除いた時間加重リターンで評価."""
    eq = daily_equity
    fl = flows.reindex(eq.index).fillna(0)
    prev = eq.shift()
    r = ((eq - fl) / prev - 1).where(prev > 0).dropna()
    r = r[np.isfinite(r)]
    m = (1 + r).resample("ME").prod() - 1
    nav = (1 + r).cumprod()
    yrs = len(r) / 245
    cagr = nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    vol = r.std() * np.sqrt(245)
    dd = (nav / nav.cummax() - 1).min()
    return {"年率リターン%": cagr * 100, "年率ボラ%": vol * 100,
            "シャープ": (cagr - rf) / vol if vol > 0 else np.nan,
            "最大下落%": dd * 100, "月次勝率%": (m > 0).mean() * 100, "月次リターン": m}
