"""シャープレシオと分散度の計算・最適化.

- 共分散は Ledoit-Wolf 収縮（定数相関ターゲット）で推定のブレを抑える
- 期待リターンは「過去平均を全銘柄平均へ50%縮める + 配当利回り」で過信を避ける
- 最適化: シャープレシオ最大化
      制約: 各銘柄 ≤ max_weight / 業種 ≤ max_sector / 分散比率 ≥ min_div_ratio
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize


def ledoit_wolf(returns: pd.DataFrame) -> pd.DataFrame:
    """Ledoit & Wolf (2004) 定数相関モデルへの収縮."""
    X = returns.dropna(how="any").values
    t, n = X.shape
    if n == 1:
        return pd.DataFrame(np.cov(X.T, ddof=1).reshape(1, 1), returns.columns, returns.columns)
    Xc = X - X.mean(0)
    S = Xc.T @ Xc / t
    var = np.maximum(np.diag(S), 1e-10)  # 値動きのない列（上場前など）で割り算が壊れないように
    sd = np.sqrt(var)
    corr = S / np.outer(sd, sd)
    rbar = (corr.sum() - n) / (n * (n - 1))
    F = rbar * np.outer(sd, sd)
    np.fill_diagonal(F, var)
    Y2 = Xc ** 2
    pi_mat = Y2.T @ Y2 / t - S ** 2
    pi_hat = pi_mat.sum()
    theta_ii = (Xc ** 3).T @ Xc / t - var[:, None] * S
    rho_off = 0.0
    for i in range(n):
        for j in range(n):
            if i != j:
                rho_off += rbar / 2 * (sd[j] / sd[i] * theta_ii[i, j] + sd[i] / sd[j] * theta_ii[j, i])
    rho_hat = np.diag(pi_mat).sum() + rho_off
    gamma = ((F - S) ** 2).sum()
    k = (pi_hat - rho_hat) / gamma if gamma > 0 else 0.0
    delta = float(np.clip(k / t, 0, 1))
    cov = delta * F + (1 - delta) * S
    return pd.DataFrame(cov, returns.columns, returns.columns)


def metrics(w: pd.Series, mu: pd.Series, cov: pd.DataFrame, rf: float) -> dict:
    """年率ベースの指標。w は合計1に正規化して評価する."""
    w = w[w > 0]
    if w.empty:
        return {"期待リターン%": np.nan, "ボラ%": np.nan, "シャープ": np.nan,
                "分散比率": np.nan, "実効銘柄数": 0.0, "平均相関": np.nan, "最大相関": np.nan}
    w = w / w.sum()
    c = cov.loc[w.index, w.index].values * 250
    vol = float(np.sqrt(w.values @ c @ w.values))
    er = float(w.values @ mu[w.index].values)
    sd = np.sqrt(np.maximum(np.diag(c), 1e-12))
    corr = c / np.outer(sd, sd)
    off = corr[~np.eye(len(w), dtype=bool)]
    # リスク寄与ベースの実効銘柄数（同じ値動きの銘柄を並べても増えない）
    rc = w.values * (c @ w.values) / vol ** 2 if vol > 0 else w.values
    return {
        "期待リターン%": er * 100, "ボラ%": vol * 100,
        "シャープ": (er - rf) / vol if vol > 0 else np.nan,
        "分散比率": float(w.values @ sd / vol) if vol > 0 else 1.0,
        "実効銘柄数": float(1 / np.sum(w.values ** 2)),
        "リスク実効銘柄数": float(1 / np.sum(np.clip(rc, 1e-9, None) ** 2)),
        "平均相関": float(off.mean()) if off.size else np.nan,
        "最大相関": float(off.max()) if off.size else np.nan,
    }


def expected_returns(rets: pd.DataFrame, yields: pd.Series) -> pd.Series:
    """値上がり分は全銘柄平均へ50%縮める。配当利回り（%）は確度が高いのでそのまま足す."""
    price_mu = rets.mean() * 250
    shrunk = 0.5 * price_mu + 0.5 * price_mu.mean()
    shrunk = shrunk.clip(-0.10, 0.15)
    return shrunk + yields.reindex(rets.columns).fillna(0) / 100


def optimize(mu: pd.Series, cov: pd.DataFrame, sectors: pd.Series, rf: float,
             max_w: float, max_sector: float, min_dr: float,
             betas: pd.Series | None = None, max_beta: float | None = None) -> pd.Series:
    names = list(mu.index)
    n = len(names)
    if n == 1:
        return pd.Series([1.0], names)
    C = cov.loc[names, names].values * 250
    m = mu.values
    sd = np.sqrt(np.diag(C))
    ub = max(max_w, 1.0 / n + 1e-9)

    def neg_sharpe(w):
        v = np.sqrt(w @ C @ w)
        return -(w @ m - rf) / v

    cons = [{"type": "eq", "fun": lambda w: w.sum() - 1}]
    secs = sectors.reindex(names).fillna("?")
    cap = max(max_sector, 1.0 / secs.nunique() + 1e-9)  # 業種が少ない時は実行可能な値まで緩める
    for sec in secs.unique():
        idx = (secs == sec).values
        if idx.sum() * ub > cap:
            cons.append({"type": "ineq", "fun": lambda w, idx=idx: cap - w[idx].sum()})
    # 分散比率の下限。全部均等に持っても届かない場合はその値まで緩める
    eq = np.full(n, 1 / n)
    dr_eq = (eq @ sd) / np.sqrt(eq @ C @ eq)
    dr_min = min(min_dr, dr_eq * 0.98)
    cons.append({"type": "ineq", "fun": lambda w: (w @ sd) / np.sqrt(w @ C @ w) - dr_min})
    if max_beta is not None and betas is not None:
        b = betas.reindex(names).fillna(1.0).values
        mb = max(max_beta, b.min() + 1e-6)  # どう組んでも届かない時は最小ベータまで緩める
        cons.append({"type": "ineq", "fun": lambda w: mb - w @ b})
    w0 = np.full(n, 1 / n)
    res = minimize(neg_sharpe, w0, method="SLSQP", bounds=[(0, ub)] * n, constraints=cons,
                   options={"maxiter": 300, "ftol": 1e-9})
    w = res.x if res.success else w0
    w = np.clip(w, 0, None)
    w[w < 1e-3] = 0
    return pd.Series(w / w.sum(), names)


def corr_filter(candidates: list[str], held: list[str], rets: pd.DataFrame, max_corr: float) -> list[str]:
    """保有銘柄（と先に採用した候補）との相関が max_corr を超える候補を落とす."""
    if not candidates:
        return []
    cols = [c for c in dict.fromkeys(held + candidates) if c in rets]
    corr = rets[cols].corr()
    keep, base = [], [h for h in held if h in corr]
    for c in candidates:
        if c not in corr:
            continue
        if all(corr.loc[c, b] <= max_corr for b in base):
            keep.append(c)
            base.append(c)
    return keep
