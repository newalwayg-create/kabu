"""保有銘柄の ファンダメンタル(50点) + テクニカル(50点) = 100点 採点.

採点はすべて機械的なルール（区間で線形補間）で行い、主観は入れない。

ファンダメンタル 50点
  A 割安性 10   : PER(実績TTM) 5 / PBR 5
  B 収益性 10   : ROE 6 / 営業利益率 4（金融は純利益率）
  C 成長性 10   : 売上CAGR(3期) 4 / 純利益CAGR(3期) 4 / 直近四半期 純利益YoY 2
  D 財務健全性 10: 一般) 自己資本比率 4 / ネットキャッシュ÷時価総額 3 / 利益安定性 3
                   金融) 自己資本比率(業態別基準) 5 / 利益安定性 5
  E 株主還元 10 : 配当利回り 5 / 配当性向 2 / 減配なし・増配 3

テクニカル 50点
  F トレンド 15  : 終値>25日線 3 / >75日線 3 / >200日線 3 / 25>75>200 の並び 3 / 75日線の傾き 3
  G モメンタム 12: 3か月騰落 4 / 6か月騰落 4 / 対TOPIX 6か月 相対 4
  H RSI(14) 8    : 50-65 を最高点、過熱(>70)・売られすぎ(<30)は減点
  I MACD 7       : MACD>シグナル 3 / MACD>0 2 / ヒストグラム拡大(5日前比) 2
  J 位置・出来高 8: 52週レンジ位置 4 / 20日の上昇日出来高比率 4

    python scripts/holdings_score.py
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

OUT = Path(__file__).resolve().parents[1] / "output"

HOLDINGS = {  # code: (name, 取得単価)
    "6454": ("マックス", 1785.0),
    "7466": ("SPK", 1354.0),
    "6371": ("椿本チエイン", 2555.0),
    "9433": ("KDDI", 2740.0),
    "8601": ("大和証券G", 1762.0),
    "4471": ("三洋化成", 1435.0),
    "8766": ("東京海上", 595.0),
    "8804": ("東京建物", 3463.0),
    "9757": ("船井総研HD", 1203.0),
}
FIN = {"8601": "securities", "8766": "insurance"}
BENCH = "1306.T"  # TOPIX連動ETF
# yfinance の財務データが壊れている銘柄の手当て（出典を明記）
#  東京海上: 2026/3期からIFRS移行。四半期データに一過性の大幅赤字(2026/1-3)があり、TTMが実態を表さない。
#            2027/3期 会社予想 当期利益 8,300億円、中間期 純利益 +7.9%（2027/3期 中間決算短信）を使う。
OVERRIDES = {"8766": {"ni_ttm": 8300e8, "q_yoy": 7.9}}


def lin(x, x0, x1, pts):
    """x0 で 0点、x1 で満点 pts（x0>x1 なら逆向き）の線形補間."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return np.nan
    f = (x - x0) / (x1 - x0)
    return float(np.clip(f, 0, 1) * pts)


def _get(fn):
    for _ in range(3):
        try:
            df = fn()
            return df if df is not None and not df.empty else None
        except Exception:
            time.sleep(2)
    return None


def _row(df, *names):
    if df is None:
        return pd.Series(dtype=float)
    for n in names:
        if n in df.index:
            s = df.loc[n].dropna()
            s.index = pd.to_datetime(s.index)
            return s.sort_index().astype(float)
    return pd.Series(dtype=float)


def cagr(s: pd.Series, n=3):
    s = s.dropna()
    if len(s) < 2:
        return np.nan
    s = s.iloc[-(n + 1):]
    a, b = s.iloc[0], s.iloc[-1]
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    if a <= 0 or b <= 0 or yrs <= 0:
        return np.nan
    return ((b / a) ** (1 / yrs) - 1) * 100


def fundamentals(code: str, px: pd.DataFrame) -> dict:
    t = yf.Ticker(f"{code}.T")
    inc, bs = _get(lambda: t.income_stmt), _get(lambda: t.balance_sheet)
    qinc = _get(lambda: t.quarterly_income_stmt)
    info = {}
    try:
        info = t.info or {}
    except Exception:
        pass
    close = float(px["Close"].iloc[-1])

    rev = _row(inc, "Total Revenue", "Operating Revenue")
    oi = _row(inc, "Operating Income", "Total Operating Income As Reported")
    ni = _row(inc, "Net Income Common Stockholders", "Net Income")
    eq = _row(bs, "Stockholders Equity", "Common Stock Equity")
    ta = _row(bs, "Total Assets")
    cash = _row(bs, "Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")
    debt = _row(bs, "Total Debt")
    sh = _row(bs, "Ordinary Shares Number", "Share Issued")

    # TTM 純利益（四半期4本そろえば）
    qni = _row(qinc, "Net Income Common Stockholders", "Net Income")
    ni_ttm = float(qni.iloc[-4:].sum()) if len(qni) >= 4 else (float(ni.iloc[-1]) if len(ni) else np.nan)
    ov = OVERRIDES.get(code, {})
    ni_ttm = ov.get("ni_ttm", ni_ttm)
    shares = float(sh.iloc[-1]) if len(sh) else np.nan
    # 株式分割の取りこぼしを避けるため、時価総額は yfinance の値を優先し株数を逆算
    mcap = info.get("marketCap") or (close * shares)
    shares = mcap / close
    eps_ttm = ni_ttm / shares
    bps = float(eq.iloc[-1]) / shares if len(eq) else np.nan
    per = close / eps_ttm if eps_ttm > 0 else np.nan
    pbr = close / bps if bps and bps > 0 else np.nan

    roe = ni_ttm / ((eq.iloc[-1] + eq.iloc[-2]) / 2) * 100 if len(eq) >= 2 else np.nan
    fin = code in FIN
    if fin:
        margin = ni.iloc[-1] / rev.iloc[-1] * 100 if len(rev) and len(ni) else np.nan
    else:
        margin = oi.iloc[-1] / rev.iloc[-1] * 100 if len(rev) and len(oi) else np.nan
    rev_g, ni_g = cagr(rev), cagr(ni)
    q_yoy = np.nan
    if len(qni) >= 5 and qni.iloc[-5] > 0:
        q_yoy = (qni.iloc[-1] / qni.iloc[-5] - 1) * 100
    q_yoy = ov.get("q_yoy", q_yoy)
    eqr = float(eq.iloc[-1] / ta.iloc[-1] * 100) if len(eq) and len(ta) else np.nan
    netcash = (float(cash.iloc[-1]) - float(debt.iloc[-1] if len(debt) else 0)) / mcap * 100 if len(cash) else np.nan
    # 利益安定性: 直近最大5期の純利益の変動係数（赤字期があれば大幅減点）
    n5 = ni.iloc[-5:]
    stab_cv = float(n5.std() / n5.mean()) if len(n5) >= 3 and n5.mean() > 0 else np.nan
    loss_years = int((n5 <= 0).sum())

    # 配当
    try:
        dv = t.dividends
        dv.index = dv.index.tz_localize(None)
    except Exception:
        dv = pd.Series(dtype=float)
    # 分割と同日の配当が分割前の金額のまま残るケースを補正（例: 三洋化成 2026/9 100円→分割4:1で25円）
    try:
        sp = t.splits
        sp.index = sp.index.tz_localize(None)
        for d, ratio in sp.items():
            if ratio > 1 and d in dv.index:
                prev = dv[dv.index < d].iloc[-2:]
                if len(prev) and dv[d] > 2.5 * prev.median():
                    dv[d] = dv[d] / ratio
    except Exception:
        pass
    asof = px.index[-1]
    ttm_div = float(dv[dv.index > asof - pd.Timedelta(days=365)].sum()) if len(dv) else 0.0
    # 分割調整: yfinance の配当は分割調整済み。年次合計で減配チェック（直近完了5年）
    # 決算期（4月-翌3月）単位で集計（3月末権利の配当は前年度扱い）
    fy_now = (asof - pd.DateOffset(months=3)).year
    yr = dv.groupby((dv.index - pd.DateOffset(months=3)).year).sum() if len(dv) else pd.Series(dtype=float)
    yr = yr[(yr.index < fy_now) & (yr.index >= fy_now - 6)]
    cut = bool((yr.diff().dropna() < -1e-6).any()) if len(yr) >= 2 else True
    div_growth = cagr(pd.Series(yr.values, index=pd.to_datetime([f"{y}-12-31" for y in yr.index])), n=5) if len(yr) >= 2 else np.nan
    yld = ttm_div / close * 100
    payout = ttm_div / eps_ttm * 100 if eps_ttm > 0 else np.nan

    m = dict(PER=per, PBR=pbr, ROE=roe, 利益率=margin, 売上CAGR=rev_g, 純利益CAGR=ni_g, 四半期純利益YoY=q_yoy,
             自己資本比率=eqr, ネットキャッシュ比=netcash, 利益CV=stab_cv, 赤字期=loss_years,
             配当利回り=yld, 配当性向=payout, 減配=cut, 配当CAGR=div_growth, 時価総額億=mcap / 1e8)

    s = {}
    s["A_PER"] = lin(per, 30, 10, 5) if not np.isnan(per) else 0.0
    s["A_PBR"] = lin(pbr, 4.0, 0.8, 5)
    s["B_ROE"] = lin(roe, 3, 15, 6)
    s["B_利益率"] = lin(margin, 2, 15, 4)
    s["C_売上"] = lin(rev_g, -2, 10, 4)
    s["C_純利益"] = lin(ni_g, -5, 15, 4)
    s["C_直近Q"] = lin(q_yoy, -10, 15, 2)
    stab = lin(stab_cv, 0.6, 0.1, 1) if not np.isnan(stab_cv) else 0.0
    stab = stab * (0 if loss_years else 1)
    if fin:
        lo, hi = (3, 8) if FIN[code] == "securities" else (5, 15)
        s["D_自己資本"] = lin(eqr, lo, hi, 5)
        s["D_安定性"] = stab * 5
    else:
        s["D_自己資本"] = lin(eqr, 20, 60, 4)
        s["D_ネットC"] = lin(netcash, -50, 30, 3)
        s["D_安定性"] = stab * 3
    s["E_利回り"] = lin(yld, 1.0, 4.0, 5)
    if np.isnan(payout) or payout > 100 or payout < 10:
        s["E_性向"] = 0.0
    elif 30 <= payout <= 60:
        s["E_性向"] = 2.0
    elif payout < 30:
        s["E_性向"] = lin(payout, 10, 30, 2)
    else:
        s["E_性向"] = lin(payout, 100, 60, 2)
    s["E_減配なし"] = (0.0 if cut else 2.0) + (lin(div_growth, 0, 10, 1) if not np.isnan(div_growth) else 0.0)
    s = {k: (0.0 if np.isnan(v) else round(v, 2)) for k, v in s.items()}
    return {"metrics": m, "scores": s}


def rsi(c: pd.Series, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def technicals(px: pd.DataFrame, bench: pd.Series) -> dict:
    c, v = px["Close"], px["Volume"]
    ma25, ma75, ma200 = (c.rolling(n).mean() for n in (25, 75, 200))
    last = c.iloc[-1]
    slope75 = (ma75.iloc[-1] / ma75.iloc[-21] - 1) * 100
    r3 = (last / c.iloc[-63] - 1) * 100
    r6 = (last / c.iloc[-126] - 1) * 100
    b = bench.reindex(c.index).ffill()
    rel6 = r6 - (b.iloc[-1] / b.iloc[-126] - 1) * 100
    rs = float(rsi(c).iloc[-1])
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    sig = macd.ewm(span=9, adjust=False).mean()
    hist = macd - sig
    w = px.iloc[-250:]
    lo, hi = w["Low"].min(), w["High"].max()
    pos = (last - lo) / (hi - lo) * 100
    d20 = c.diff().iloc[-20:]
    vv = v.iloc[-20:]
    upvol = float(vv[d20 > 0].sum() / vv[d20 != 0].sum())

    m = dict(終値=last, 乖離25=(last / ma25.iloc[-1] - 1) * 100, 乖離75=(last / ma75.iloc[-1] - 1) * 100,
             乖離200=(last / ma200.iloc[-1] - 1) * 100, 傾き75=slope75, 騰落3M=r3, 騰落6M=r6, 対TOPIX6M=rel6,
             RSI=rs, MACD=macd.iloc[-1], シグナル=sig.iloc[-1], 位置52W=pos, 上昇日出来高比=upvol * 100)

    s = {}
    s["F_>25MA"] = 3.0 if last > ma25.iloc[-1] else 0.0
    s["F_>75MA"] = 3.0 if last > ma75.iloc[-1] else 0.0
    s["F_>200MA"] = 3.0 if last > ma200.iloc[-1] else 0.0
    s["F_並び"] = 3.0 if ma25.iloc[-1] > ma75.iloc[-1] > ma200.iloc[-1] else (
        1.5 if ma25.iloc[-1] > ma75.iloc[-1] or ma75.iloc[-1] > ma200.iloc[-1] else 0.0)
    s["F_傾き"] = lin(slope75, -3, 3, 3)
    s["G_3M"] = lin(r3, -10, 15, 4)
    s["G_6M"] = lin(r6, -10, 25, 4)
    s["G_対TOPIX"] = lin(rel6, -10, 10, 4)
    if 50 <= rs <= 65:
        s["H_RSI"] = 8.0
    elif rs > 65:
        s["H_RSI"] = lin(rs, 85, 65, 8)
    else:
        s["H_RSI"] = 2 + lin(rs, 25, 50, 6) if rs >= 25 else 1.0
    s["I_MACD>Sig"] = 3.0 if macd.iloc[-1] > sig.iloc[-1] else 0.0
    s["I_MACD>0"] = 2.0 if macd.iloc[-1] > 0 else 0.0
    s["I_拡大"] = 2.0 if hist.iloc[-1] > hist.iloc[-6] else 0.0
    if pos >= 95:
        s["J_52W位置"] = 3.0
    elif pos >= 60:
        s["J_52W位置"] = 4.0
    else:
        s["J_52W位置"] = lin(pos, 0, 60, 4)
    s["J_出来高"] = lin(upvol, 0.4, 0.6, 4)
    return {"metrics": m, "scores": {k: round(v, 2) for k, v in s.items()}}


def main():
    tickers = [f"{c}.T" for c in HOLDINGS] + [BENCH]
    raw = yf.download(tickers, period="2y", auto_adjust=True, group_by="ticker", progress=False, threads=True)
    bench = raw[BENCH]["Close"].dropna()
    bench.index = bench.index.tz_localize(None) if bench.index.tz else bench.index
    rows = []
    for code, (name, cost) in HOLDINGS.items():
        px = raw[f"{code}.T"].dropna(subset=["Close"])
        px.index = px.index.tz_localize(None) if px.index.tz else px.index
        f = fundamentals(code, px)
        tcn = technicals(px, bench)
        fs = f["scores"]
        ts = tcn["scores"]
        cat = lambda d, p: round(sum(v for k, v in d.items() if k.startswith(p)), 1)  # noqa: E731
        row = {"コード": code, "銘柄": name, "取得単価": cost, "日付": str(px.index[-1].date()),
               "A割安": cat(fs, "A_"), "B収益": cat(fs, "B_"), "C成長": cat(fs, "C_"), "D財務": cat(fs, "D_"),
               "E還元": cat(fs, "E_"), "F趨勢": cat(ts, "F_"), "Gモメ": cat(ts, "G_"), "H_RSI": cat(ts, "H_"),
               "I_MACD": cat(ts, "I_"), "J位置出来高": cat(ts, "J_")}
        row["ファンダ"] = round(sum(fs.values()), 1)
        row["テクニカル"] = round(sum(ts.values()), 1)
        row["合計"] = round(row["ファンダ"] + row["テクニカル"], 1)
        row.update({f"m_{k}": v for k, v in {**f["metrics"], **tcn["metrics"]}.items()})
        row.update({f"s_{k}": v for k, v in {**fs, **ts}.items()})
        rows.append(row)
        print(code, name, row["ファンダ"], row["テクニカル"], row["合計"], flush=True)
        time.sleep(0.3)
    df = pd.DataFrame(rows).sort_values("合計", ascending=False)
    df.to_csv(OUT / "holdings_score.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 80)
    print(df[["コード", "銘柄", "A割安", "B収益", "C成長", "D財務", "E還元", "ファンダ",
              "F趨勢", "Gモメ", "H_RSI", "I_MACD", "J位置出来高", "テクニカル", "合計"]].to_string(index=False))
    mcols = [c for c in df.columns if c.startswith("m_")]
    print(df[["銘柄"] + mcols].round(2).T.to_string())


if __name__ == "__main__":
    main()
