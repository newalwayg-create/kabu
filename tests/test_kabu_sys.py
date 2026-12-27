"""kabu_sys の計算部分のテスト（ネット不要）."""
import numpy as np
import pandas as pd

from kabu_sys import backtest as B
from kabu_sys.data import clean
from kabu_sys.indicators import cmf, rsi
from kabu_sys.portfolio import ledoit_wolf, metrics, optimize


def _rets(n=300, k=5, seed=0):
    rng = np.random.default_rng(seed)
    common = rng.normal(0, 0.01, n)
    return pd.DataFrame({f"S{i}": common * (0.5 + 0.2 * i) + rng.normal(0, 0.01, n) for i in range(k)})


def test_ledoit_wolf_is_psd_and_shrinks():
    r = _rets()
    cov = ledoit_wolf(r)
    assert np.all(np.linalg.eigvalsh(cov.values) > 0)
    assert np.allclose(np.diag(cov), r.var(ddof=0), rtol=1e-6)


def test_optimize_respects_caps_and_metrics():
    r = _rets(k=8)
    cov = ledoit_wolf(r)
    mu = pd.Series(np.linspace(0.02, 0.12, 8), r.columns)
    sec = pd.Series(["A", "A", "A", "B", "B", "C", "C", "D"], r.columns)
    w = optimize(mu, cov, sec, 0.005, 0.25, 0.40, 1.1)
    assert abs(w.sum() - 1) < 1e-6 and w.max() <= 0.25 + 1e-4
    assert w.groupby(sec).sum().max() <= 0.40 + 1e-4
    m = metrics(w, mu, cov, 0.005)
    assert m["分散比率"] >= 1.0 and 1 <= m["実効銘柄数"] <= 8


def test_indicators_ranges():
    rng = np.random.default_rng(1)
    c = pd.Series(100 + rng.normal(0, 1, 200).cumsum())
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e5})
    x = rsi(c).dropna()
    assert ((x >= 0) & (x <= 100)).all()
    y = cmf(df).dropna()
    assert ((y >= -1) & (y <= 1)).all()


def test_cut_events_payment_based():
    idx = pd.to_datetime(["2018-03-28", "2018-09-27", "2019-03-27", "2019-09-26", "2020-03-30", "2020-09-29"])
    ev = pd.Series([10, 10, 11, 11, 8, 8], idx, dtype=float)
    cuts = B._cut_events(ev)
    assert pd.Timestamp("2020-09-29") in cuts and pd.Timestamp("2019-09-26") not in cuts


def test_clean_removes_spike_and_unadjusted_split():
    idx = pd.bdate_range("2020-01-01", periods=10)
    c = [100, 101, 10, 10.1, 102, 103, 1030, 1031, 1032, 1033]
    df = pd.DataFrame({k: c for k in ["Open", "High", "Low", "Close"]}, idx, dtype=float)
    df["Volume"], df["Dividends"] = 1.0, 0.0
    out = clean(df)
    assert out["Close"].iloc[0] == 1030  # 段差より前を捨てる
    assert (out["Close"].pct_change().abs().dropna() < 0.5).all()


def test_days_to_next():
    cal = pd.bdate_range("2021-01-01", periods=10)
    d = B._days_to_next([cal[3], cal[7]], cal)
    assert list(d[:5]) == [3, 2, 1, 0, 3]


def test_optimize_beta_cap():
    r = _rets(k=6)
    cov = ledoit_wolf(r)
    mu = pd.Series(np.linspace(0.12, 0.02, 6), r.columns)  # 高ベータ銘柄ほど期待リターンが高い
    betas = pd.Series(np.linspace(1.4, 0.4, 6), r.columns)
    sec = pd.Series(list("ABCDEF"), r.columns)
    w_free = optimize(mu, cov, sec, 0.0, 0.5, 0.5, 1.0)
    w_cap = optimize(mu, cov, sec, 0.0, 0.5, 0.5, 1.0, betas=betas, max_beta=0.7)
    assert (w_cap * betas).sum() <= 0.7 + 1e-3
    assert (w_cap * betas).sum() < (w_free * betas).sum()


def test_schedule_first_months_and_bonus():
    from kabu_sys.simulate import schedule
    s = schedule(4, 100_000, 50_000, bonus=100_000, months=14)
    assert s[:4] == [100_000, 100_000, 200_000, 100_000]  # 6月(m=2)はボーナス
    assert s[4] == 50_000 and s[8] == 150_000 and s[12] == 50_000


def test_review_r_multiple_and_mae_mfe():
    from kabu_sys.review import enrich_trades, summary
    idx = pd.bdate_range("2024-01-01", periods=30)
    px = pd.DataFrame({"Open": 100.0, "High": 100.0, "Low": 100.0, "Close": 100.0}, idx)
    px.loc[idx[3], "Low"] = 96.0   # 保有中に -4（-0.8R）
    px.loc[idx[5], "High"] = 112.0  # 保有中に +12（+2.4R）
    t = pd.DataFrame([{"id": 1, "コード": "X", "買日": idx[1], "買値": 100.0, "損切り": 95.0,
                       "売日": idx[8], "売値": 110.0, "売却理由": "利確", "ルール通り": "yes"}])
    e = enrich_trades(t, lambda c: px)
    assert abs(e["R"].iloc[0] - 2.0) < 1e-9
    assert abs(e["MAE_R"].iloc[0] + 0.8) < 1e-9 and abs(e["MFE_R"].iloc[0] - 2.4) < 1e-9
    s = summary(e)
    assert s["回数"] == 1 and s["勝率%"] == 100


def test_div_streak():
    import types
    from kabu_sys.backtest import div_streak
    idx = pd.bdate_range("2015-01-01", periods=245 * 7)
    vals = np.repeat([10, 12, 12, 14, 16, 18, 20], 245).astype(float)
    p = types.SimpleNamespace(f={"ttm_div": pd.DataFrame({"A": vals}, index=idx)})
    ge, gt = div_streak(p, False).iloc[-1, 0], div_streak(p, True).iloc[-1, 0]
    assert ge == 6 and gt == 4  # 据え置き(12→12)があるので「毎年増配」は4年
