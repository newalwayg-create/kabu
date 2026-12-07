"""相場サイクル: 合成データで、強い局面の向きに時計が振れるか。"""
import numpy as np
import pandas as pd

from kabu_cycle.compute import build
from kabu_cycle.fetch import all_tickers
from kabu_cycle.phases import BENCH, PHASES, tickers


def _panel(strong: str, days=300, drift=0.004, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-01-01", periods=days)
    strong_t = {t for s in PHASES[strong]["sectors"] for t in tickers()[s]}
    cols = all_tickers()
    r = rng.normal(0, 0.01, (days, len(cols)))
    r += np.array([drift if c in strong_t else 0.0 for c in cols])
    return pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=idx, columns=cols)


def test_strong_phase_wins():
    for k in PHASES:
        res = build(_panel(k))
        assert res["now"]["phase"] == k
        assert max(res["phases"], key=lambda p: p["m1"])["key"] == k
        assert not res["intraday"] and len(res["trail"]) == 40
        assert all(abs(p["x"]) <= 1 and abs(p["y"]) <= 1 for p in res["trail"])


def test_intraday_moves_from_previous_day():
    close = _panel("kinyu")
    day = close.index[-1] + pd.offsets.BDay(1)
    times = pd.date_range(day + pd.Timedelta(hours=9), periods=10, freq="5min")
    # 今日は逆業績だけが上がる
    up = {t for s in PHASES["gyaku_gyoseki"]["sectors"] for t in tickers()[s]}
    last = close.iloc[-1]
    intra = pd.DataFrame([[last[c] * (1 + 0.003 * (i + 1) * (c in up)) for c in close.columns] for i in range(10)],
                         index=times, columns=close.columns)
    res = build(close, intra)
    assert res["intraday"] and len(res["today_moves"]) == 10
    assert res["best_today"] == "gyaku_gyoseki"
    assert res["prev"] == {"x": res["trail"][-1]["x"], "y": res["trail"][-1]["y"]}
    m = res["today_moves"]
    assert m[-1]["x"] < m[0]["x"] and m[-1]["y"] < m[0]["y"]  # 左下（逆業績）へ動く
    assert BENCH in close.columns
