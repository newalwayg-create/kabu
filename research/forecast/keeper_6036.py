"""KeePer技研(6036) の深掘りモデル。単位は百万円。

四半期実績は 2026-11-16 決算説明会資料、月次は会社の月次速報（25年12月分は検索で得た要約の数字）。★は仮定。
"""
import numpy as np

Q = ["24Q1", "24Q2", "24Q3", "24Q4", "25Q1", "25Q2", "25Q3", "25Q4", "26Q1", "26Q2", "26Q3", "26Q4", "27Q1"]
S = dict(zip(Q, [4762, 5940, 4406, 5465, 5411, 6686, 5143, 5853, 5774, 7164, 5314, 7707, 6639]))
O = dict(zip(Q, [1176, 2143, 1072, 1708, 1497, 2534, 1338, 1729, 1380, 2304, 593, 2636, 1789]))
P = dict(zip(Q, [2132, 2707, 2057, 2495, 2439, 3043, 2401, 2516, 2557, 3244, 2425, 3704, 3050]))
L = dict(zip(Q, [2629, 3232, 2349, 2969, 2972, 3643, 2742, 3335, 3216, 3919, 2889, 4002, 3588]))
# 前期2Q・3Qの「特別利益を原資とした費用」（3Q決算説明資料）。これを足し戻した実力の営業益で比べる
ONE = {"26Q2": 453, "26Q3": 640}
R = {q: O[q] + ONE.get(q, 0) for q in Q}
# 26年10,11月の (ラボ, 製品) と 25年12月
OCT, NOV, DEC25 = (1265.1, 1018.8), (1261.0, 1173.3), (1749.8, 1308.1)
PLAN = dict(上期売上=14900, 上期営業益=4866, 通期売上=29380, 通期営業益=9012, 通期純益=6222, EPS=113.99)
N = 200_000


def main():
    print("== 検証: 前年同期の実力営業益 + 増収額×a + b（1つ抜きで予測）==")
    K = Q[4:]; ly = {q: f"{int(q[:2]) - 1}{q[2:]}" for q in K}
    X = np.array([[S[q] - S[ly[q]], 1] for q in K], float); Y = np.array([R[q] - R[ly[q]] for q in K], float)
    err = []
    for i, q in enumerate(K):
        m = np.arange(len(K)) != i
        c = np.linalg.lstsq(X[m], Y[m], rcond=None)[0]; pr = R[ly[q]] + X[i] @ c; err.append(pr / R[q] - 1)
        print(f"{q} 予測 {pr:,.0f} 実績 {R[q]:,} ({err[-1]:+.0%})")
    a, b = np.linalg.lstsq(X, Y, rcond=None)[0]; res = np.std(Y - X @ [a, b], ddof=2)
    print(f"増収1に対する営業益 {a:.2f}, 固定の増加 {b:.0f}/四半期, 残差 {res:.0f}, 誤差の中央値 {np.median(np.abs(err)):.0%}, 前期の実力営業益 {sum(R[q] for q in Q[8:12]):,}")

    r = np.random.default_rng(0); tri = lambda x, y, z: r.triangular(x, y, z, N)  # noqa: E731
    dl, dp = tri(-.08, .03, .18), tri(.05, .16, .28)  # ★12月の前年比（天候不順の9月 +3.8/+23.1%、11月 +6.2/+20.2% を参考）
    dec = DEC25[0] * (1 + dl) + DEC25[1] * (1 + dp); q2 = sum(OCT) + sum(NOV) + dec
    need = PLAN["上期売上"] - S["27Q1"] - sum(OCT) - sum(NOV)
    f = lambda x: " / ".join(f"{np.percentile(x, k):,.0f}" for k in (10, 50, 90))  # noqa: E731
    print(f"\n== 12月 == 計画に必要 {need:,.0f} (前年比 {need / sum(DEC25) - 1:+.1%}) | 予測 {f(dec)} (中央 {np.median(dec) / sum(DEC25) - 1:+.1%}) | 必要額に届く割合 {np.mean(dec >= need):.0%}")

    def op(q, s):
        return R[q] + a * (s - S[q]) + b + r.normal(0, res, N)
    o2 = op("26Q2", q2)
    s3 = L["26Q3"] * (1 + tri(.03, .11, .19)) + P["26Q3"] * (1 + tri(.08, .19, .30)); o3 = op("26Q3", s3)  # ★前年は新車の納車減で低い
    s4 = L["26Q4"] * (1 + tri(-.06, .05, .15)) + P["26Q4"] * (1 + tri(-.08, .05, .18)); o4 = op("26Q4", s4)  # ★前年は+32%で高い壁
    Sx, Ox = S["27Q1"] + q2 + s3 + s4, O["27Q1"] + o2 + o3 + o4
    print("2Q 売上", f(q2), "営業益", f(o2), f"(計画の逆算 売上 {PLAN['上期売上'] - S['27Q1']:,} 営業益 {PLAN['上期営業益'] - O['27Q1']:,})")
    print("3Q 売上", f(s3), "営業益", f(o3), "\n4Q 売上", f(s4), "営業益", f(o4))
    print("通期 売上", f(Sx), f"(計画 {PLAN['通期売上']:,}) 営業益", f(Ox), f"(計画 {PLAN['通期営業益']:,}) 計画以上 {np.mean(Ox >= PLAN['通期営業益']):.0%}")
    k = PLAN["EPS"] / PLAN["通期営業益"]
    e = np.median(Ox) * k; print(f"今期EPS {e:.0f}, 株価1854円のPER {1854 / e:.1f}, 計画PER {1854 / PLAN['EPS']:.1f}, 出光の取得価格1871円")

    print("\n== 5年の筋書き (31/6期。★ 店舗・製品の伸びはすべて仮定) ==")
    for n, stores, per_store, prod, m, per in (("弱気", 250, 72, .05, .27, 14), ("中立", 310, 78, .10, .31, 18), ("強気", 400, 82, .14, .34, 22)):
        # 店舗: 直営とFC。FC店の売上計上は小さいので直営換算で6割とみる
        labo = stores * .6 * per_store * 1.0 + stores * .4 * 14; pr = 13500 * (1 + prod) ** 4
        s = labo + pr; ep = s * m * k
        print(f"{n}: 店舗{stores} 売上 {s:,.0f} 営業益 {s * m:,.0f} EPS {ep:.0f} 株価(PER{per}) {ep * per:,.0f} 年率 {(ep * per / 1854) ** (1 / 4.5) - 1:+.0%}")


if __name__ == "__main__":
    main()
