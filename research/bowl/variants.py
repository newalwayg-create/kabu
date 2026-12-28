"""お椀型の底の、入り方のちがい3つを比べる（bowl.py の続き）。

A 遅め（bowl.py と同じ）: 75日線が上向きに変わって、底から8%以上戻ったところ
B 早め: 15%以上下げて底を打ち（底は5〜30営業日前）、MACDが0より下で上向きに交差したあと、株価が25日線を上抜けた日
C 週足: 1年の高値から25%以上下げて底を打ち（底は4〜26週前）、株価が13週線と26週線の上、26週線が上向きに変わった週
その後40営業日（Cは8週）の騰落を、全銘柄の平均と比べる。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bowl import SPLIT, panel, signal, thin  # noqa: E402


def stats(ev, F, mkt, h):
    f = F.shift(-h) / F - 1
    fm = (1 + mkt).rolling(h).apply(np.prod, raw=True).shift(-h) - 1
    x = f[ev].stack(); ex = x.to_numpy() - fm.reindex(x.index.get_level_values(0)).to_numpy()
    d = x.index.get_level_values(0); out = {}
    for lab, m in [("前半", d < SPLIT), ("後半", d >= SPLIT), ("全期間", np.ones(len(x), bool))]:
        e = ex[m & ~np.isnan(ex)]
        out[lab] = f"{len(e):>6}回 上乗せ{e.mean() * 100:+.2f}% 勝率{(e > 0).mean() * 100:.0f}% t{e.mean() / (e.std() / np.sqrt(len(e))):+.1f}"
    return out


def main():
    C, V, u = panel()
    liquid = V.rolling(20).mean() >= 2e7
    R = C.pct_change(fill_method=None); R = R.where(R.abs() < 0.4)
    F = (1 + R.fillna(0)).cumprod().where(C.notna()); mkt = R.mean(axis=1)

    a, _ = signal(C)
    hi = F.rolling(100).max(); lo = F.rolling(30).min(); lo_old = F.shift(5).rolling(25).min()
    e12, e26 = F.ewm(span=12).mean(), F.ewm(span=26).mean(); macd = e12 - e26; sig = macd.ewm(span=9).mean()
    cross = ((macd > sig) & (macd.shift(1) <= sig.shift(1)) & (macd < 0)).rolling(10).max().astype(bool)
    m25 = F.rolling(25).mean()
    d = F.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / 14).mean(); rsi = 100 - 100 / (1 + up / dn)
    b = (lo_old <= hi * 0.85) & (lo_old <= lo) & cross & (F > m25) & (F.shift(1) <= m25.shift(1)) & (rsi >= 45) & (rsi <= 65)

    W = F.resample("W-FRI").last(); Wl = liquid.resample("W-FRI").last()
    w13, w26 = W.rolling(13).mean(), W.rolling(26).mean()
    whi = W.rolling(52).max(); wlo = W.shift(4).rolling(22).min()
    c = (wlo <= whi * 0.75) & (W > w13) & (W > w26) & (w26 > w26.shift(2)) & (w26.shift(8) < w26.shift(12)) & Wl
    cw = thin(c.fillna(False), 13)
    Wr = W.pct_change(fill_method=None); wm = Wr.mean(axis=1)

    print("■ 40営業日後（週足は8週後）に、全銘柄の平均をどれだけ上回ったか")
    for lab, ev, FF, mm, h in [("A 遅め", thin((a & liquid).fillna(False)), F, mkt, 40), ("B 早め", thin((b & liquid).fillna(False)), F, mkt, 40), ("C 週足", cw, W, wm, 8)]:
        s = stats(ev, FF, mm, h)
        print(lab, " | ".join(f"{k}: {v}" for k, v in s.items()))
    last = C.index[-1]
    nowb = (b & liquid).iloc[-10:].any(); noww = c.iloc[-3:].any()
    for lab, now in [("B 早め（ここ10営業日）", nowb), ("C 週足（ここ3週）", noww)]:
        print(f"\n{lab} {last.date()}: {now.sum()}銘柄", "、".join(f"{u[k]}({k})" for k in now[now].index[:60]))
    for k in ["7733", "6088", "6902", "4886", "2449", "4262"]:
        hb = b[k][b[k].fillna(False)].index; hc = c[k][c[k].fillna(False)].index
        print(k, u.get(k), "早め:", hb[-1].date() if len(hb) else "なし", " 週足:", hc[-1].date() if len(hc) else "なし")


if __name__ == "__main__":
    main()
