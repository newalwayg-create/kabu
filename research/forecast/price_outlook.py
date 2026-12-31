"""利益予測 × PER で半年後・1年後の株価の幅を出す（2026-12-30 終値基準）。

営業益の予測は各社の決算短信・月次（2026-12-31 時点）を読んで置いた仮定（億円、下/中央/上）。株価の幅は過去3年の値動きの大きさ。
"""
import numpy as np
import pandas as pd
import yfinance as yf

# コード: 名前, 決算月, 今期計画の営業益, 今期予測, 来期予測, 計画EPS, 1株益の過去実績{期末年: 分割調整後}
C = {
    "2154": ("オープンアップG", 6, 177, (158, 168, 178), (160, 176, 192), 144.77, {2024: 135.5, 2025: 144.3, 2026: 138.8}),
    "6036": ("KeePer技研", 6, 90.1, (87, 91.7, 95), (92, 103, 114), 113.99, {2024: 81.0, 2025: 89.6, 2026: 101.3}),  # 今期は keeper_6036.py。26/6期は一時費用と特別利益を除く概算
    "7085": ("カーブス", 8, 87, (84, 89, 94), (88, 98, 108), 61.23, {2024: 38.7, 2025: 46.75, 2026: 53.56}),
    "9616": ("共立メンテ", 3, 260, (272, 288, 304), (285, 317, 350), 197.98, {2024: 136.6, 2025: 160.2, 2026: 205.6}),
    "9936": ("王将フード", 3, 91.2, (77, 84, 91), (80, 94, 108), 111.54, {2024: 140.2, 2025: 142.9, 2026: 140.84}),
    "2163": ("アルトナー", 1, 20.17, (20.3, 20.75, 21.2), (19.7, 21.8, 23.9), 58.84, {2024: 49.5, 2025: 59.3, 2026: 59.2}),
}


def fy(d, m):
    return d.year + (d.month > m)


def main():
    px = yf.download([c + ".T" for c in C], period="4y", auto_adjust=False, progress=False)["Close"].ffill()
    px.index = px.index.tz_localize(None)
    rows, bt = [], []
    for c, (n, m, plan, cur, nxt, eps_plan, hist) in C.items():
        p = px[c + ".T"].dropna(); k = eps_plan / plan
        e = {**hist, fy(p.index[-1], m): eps_plan}
        ps = pd.Series({d: v / e[fy(d, m)] for d, v in p.items() if fy(d, m) in e})
        now = p.iloc[-1]; per0 = now / (cur[1] * k); hmed = ps.median()
        per1 = np.sqrt(per0 * hmed)  # 今のPERと過去中央値の中間まで動くと仮定
        vol = np.log(p).diff().iloc[-735:].std() * 245 ** .5
        y = per1 * nxt[1] * k; h = np.sqrt(now * y); z = 0.6745
        rows.append([c, n, now, eps_plan, round(now / eps_plan, 1), round(cur[1] * k, 1), round(cur[1] / plan - 1, 3), round(nxt[1] * k, 1),
                     round(hmed, 1), round(per1, 1), f"{h:.0f} ({h * np.exp(-z * vol * .5 ** .5):.0f}-{h * np.exp(z * vol * .5 ** .5):.0f})",
                     f"{y:.0f} ({y * np.exp(-z * vol):.0f}-{y * np.exp(z * vol):.0f})", f"{y / now - 1:+.0%}", f"同じPERなら {per0 * nxt[1] * k:.0f}"])
        for yr in (2023, 2024, 2025):
            a, b = p[:f"{yr}-12-30"], p[:f"{yr + 1}-12-30"]
            f0, f1 = fy(a.index[-1], m), fy(b.index[-1], m)
            if f0 in e and f1 in e:
                P = ps[:f"{yr}-12-30"].median(); q = a.iloc[-1] / e[f0]
                bt.append((c, yr + 1, b.iloc[-1] / a.iloc[-1] - 1, e[f1] / e[f0] - 1, np.sqrt(q * P) * e[f1] / a.iloc[-1] - 1))
    print(pd.DataFrame(rows, columns="code 名前 株価 計画EPS 計画PER 今期予測EPS 計画比 来期EPS 過去PER中央 想定PER 半年後 1年後 変化 参考".split()).to_string(index=False))
    b = pd.DataFrame(bt, columns="code 年 実際の騰落 EPS増減 この方法の予測".split())
    print("\n== 過去の確認: 翌年の利益を正しく知っていた場合（12月末→翌12月末）==\n", b.round(2).to_string(index=False))
    r = b["実際の騰落"]
    print(f"件数 {len(b)} | 平均誤差: この方法 {(b['この方法の予測'] - r).abs().mean():.0%}, 『株価は変わらない』 {r.abs().mean():.0%}, PER一定 {(b['EPS増減'] - r).abs().mean():.0%}"
          f" | 方向の一致 {(np.sign(b['この方法の予測']) == np.sign(r)).mean():.0%}, 相関 {b['この方法の予測'].corr(r):.2f}")


if __name__ == "__main__":
    main()
