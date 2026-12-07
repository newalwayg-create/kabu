"""相場サイクル・33業種の資金フロー: 合成データで、測った感応度・流入判定・注目業種・データ補正が正しく動くか。"""
import numpy as np
import pandas as pd

from kabu_cycle.clean import clean_close
from kabu_cycle.compute import build
from kabu_cycle.fetch import all_tickers
from kabu_cycle.phases import BENCH, RATE, SECTORS, tickers

DAYS = 900


def _panel(seed=0, boost=None, boost_days=5, mom=None):
    """市場・金利の2つの要因で動く合成株価。銀行は金利上昇に強く、不動産は弱い。食料品はβが低い。"""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=DAYS)
    m = rng.normal(0.0003, 0.01, DAYS)
    rate = rng.normal(0, 0.003, DAYS)           # 金利上昇ショック（+なら債券ETFは下がる）
    expo = {"銀行業": (1.0, 2.0), "不動産業": (1.0, -2.0), "食料品": (0.4, 0.0), "機械": (1.6, 0.0)}
    cols = all_tickers()
    r = np.zeros((DAYS, len(cols)))
    sec_of = {t: s for s, ts in tickers().items() for t in ts}
    for j, c in enumerate(cols):
        if c == BENCH:
            r[:, j] = m
        elif c == RATE:
            r[:, j] = -rate
        else:
            bm, br = expo.get(sec_of[c], (1.0, 0.0))
            r[:, j] = bm * m + br * rate + rng.normal(0, 0.006, DAYS)
            if mom and sec_of[c] == mom:
                r[-260:-21, j] += 0.002                 # 12-1ヶ月で強い業種
            if boost and sec_of[c] == boost:
                r[-boost_days:, j] += 0.02              # 直近で急に買われた業種
    close = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=idx, columns=cols)
    vol = pd.DataFrame(1000.0, index=idx, columns=cols)
    if boost:
        for t in tickers()[boost]:
            vol.iloc[-boost_days:, vol.columns.get_loc(t)] = 3000.0
    return close, vol


def test_sensitivities_and_structure():
    close, vol = _panel(mom="海運業")
    res = build(close, vol)
    by = {s["name"]: s for s in res["sectors"]}
    assert len(by) == len(SECTORS) == 33
    assert by["銀行業"]["x"] == max(s["x"] for s in res["sectors"])      # 金利上昇に最も強い
    assert by["不動産業"]["x"] == min(s["x"] for s in res["sectors"])
    assert by["食料品"]["y"] < 0 < by["機械"]["y"]                       # ディフェンシブ／景気敏感
    assert by["銀行業"]["phase"] in ("gyoseki", "gyaku_kinyu") and by["不動産業"]["phase"] in ("kinyu", "gyaku_gyoseki")
    assert res["picks"][0] == "海運業" and len(res["picks"]) == 5
    assert sorted(sum((p["sectors"] for p in res["phases"]), [])) == sorted(SECTORS)
    assert not res["intraday"] and len(res["trail"]) == 40
    assert all(abs(p["x"]) <= 1 and abs(p["y"]) <= 1 for p in res["trail"])
    for s in res["sectors"]:
        assert set(s["flow"]) == {"d", "w", "m"} and s["stocks"]


def test_flow_detects_inflow_with_volume():
    close, vol = _panel(boost="医薬品")
    res = build(close, vol)
    by = {s["name"]: s for s in res["sectors"]}
    f = by["医薬品"]["flow"]["w"]
    assert f["state"] == "流入（代金増）" and f["vol"] > 2
    assert max(res["sectors"], key=lambda s: s["flow"]["w"]["ex"])["name"] == "医薬品"


def test_intraday_starts_from_zero_move_point():
    close, vol = _panel()
    day = close.index[-1] + pd.offsets.BDay(1)
    times = pd.date_range(day + pd.Timedelta(hours=9), periods=10, freq="5min")
    last = close.iloc[-1]
    up = set(tickers()["食料品"]) | set(tickers()["医薬品"])
    intra = pd.DataFrame([[last[c] * (1 + 0.003 * (i + 1) * (c in up)) for c in close.columns] for i in range(10)],
                         index=times, columns=close.columns)
    ivol = pd.DataFrame(10.0, index=times, columns=close.columns)
    res = build(close, vol, intra, ivol)
    assert res["intraday"] and len(res["today_moves"]) == 10
    by = {s["name"]: s for s in res["sectors"]}
    assert by["食料品"]["flow"]["d"]["ex"] > 2.5                        # +3% − TOPIX(0%)
    # 動きゼロなら基準点に重なる。ディフェンシブが上がったので下へ動く
    assert res["today_moves"][-1]["y"] < res["prev"]["y"]


def test_clean_removes_unit_glitch():
    idx = pd.bdate_range("2026-03-20", periods=12)
    s = pd.Series([376.0, 375, 376, 375, 376, 37.6, 37.5, 380, 381, 379, 380, 381], index=idx)
    c = clean_close(s.to_frame("1306.T"))["1306.T"]
    assert c.min() > 300
