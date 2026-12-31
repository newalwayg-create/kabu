"""アルトナー(2163) の業績を 技術者数×稼働率×時間単価×労働時間 から予測する。

実績は 2026-12-10 の第3四半期決算補足資料（単体、百万円）。1Q=2〜4月。★は開示がなく自分で置いた仮定。
"""
import numpy as np

#        期末技術者数, 稼働率%, 単価円/h, 時間/月, 売上, 売上原価, 販管費
A = {"26Q1": (1359, 98.5, 4626, 163, 2847, 1728, 600), "26Q2": (1345, 97.3, 4723, 170, 3028, 1787, 660),
     "26Q3": (1325, 97.8, 4737, 162, 3024, 1947, 650), "26Q4": (1315, 98.6, 4763, 160, 3053, 1947, 679),
     "27Q1": (1438, 98.3, 4808, 167, 3162, 1878, 668), "27Q2": (1431, 96.9, 4895, 169, 3241, 1895, 745),
     "27Q3": (1394, 97.4, 4871, 157, 3107, 1962, 684)}
CONS9 = dict(売上=10508 - 9511, 営業益=1662 - 1675)  # 子会社＋のれん（9か月）
PLAN = dict(売上=14021, 営業益=2017); NI_PER_OP = 1248 / 2017; SHARES = 1248 / 58.84; DIV = 43
N = 200_000


def raw(h, u, p, t):
    return h * u / 100 * p * t * 3 / 1e6


def main():
    k = {q: v[4] / raw(*v[:4]) for q, v in A.items()}
    c = {q: v[5] / v[0] / 3 * 1000 for q, v in A.items()}
    print("実績売上 ÷ 掛け算の値:", {q: round(x, 3) for q, x in k.items()})
    print("1人あたり原価(千円/月):", {q: round(x) for q, x in c.items()})
    print("== 答え合わせ: 前期の同じ四半期の比率だけで今期を予測（人数・単価・時間は実績を使用）==")
    e = []
    for i in (1, 2, 3):
        a = A[f"27Q{i}"]; p = raw(*a[:4]) * k[f"26Q{i}"]; e.append(p)
        print(f"{i}Q 売上 予測 {p:.0f} / 実績 {a[4]} ({p / a[4] - 1:+.1%})")
    s = sum(A[f"27Q{i}"][4] for i in (1, 2, 3)); print(f"9か月計 予測 {sum(e):.0f} / 実績 {s} ({sum(e) / s - 1:+.1%})")

    r = np.random.default_rng(0); tri = lambda a, b, d: r.triangular(a, b, d, N)  # noqa: E731
    adj = np.mean([A[f"27Q{i}"][4] / e[i - 1] for i in (1, 2, 3)])
    # 4Q
    h4, u4, p4 = tri(1365, 1384, 1400), tri(97, 98, 98.8), tri(4860, 4900, 4950)
    t4 = tri(155, 158, 161)
    s4 = raw(h4, u4, p4, t4) * k["26Q4"] * adj
    cg = np.mean([c[f"27Q{i}"] / c[f"26Q{i}"] for i in (1, 2, 3)])
    print(f"1人あたり原価の前年比 {cg - 1:+.1%}, 単価の前年比 {np.mean([A[f'27Q{i}'][2] / A[f'26Q{i}'][2] for i in (1, 2, 3)]) - 1:+.1%}")
    o4 = s4 - h4 * 3 * c["26Q4"] * cg / 1000 - 679 * tri(1.04, 1.08, 1.14)
    sub_s, sub_o = CONS9["売上"] / 3, CONS9["営業益"] / 3
    S27, O27 = 10508 + s4 + sub_s, 1662 + o4 + sub_o
    # 来期
    P = {"新卒の入社(4月)": tri(120, 150, 180), "期中の純減(四半期)": tri(-32, -20, -8), "単価の伸び": tri(.015, .030, .045),
         "人件費(1人)の伸び": tri(.015, .030, .045), "労働時間の変化": tri(-.02, -.005, .01), "稼働率の変化(pt)": tri(-1.5, 0, .7),
         "販管費の伸び": tri(.04, .08, .12), "子会社の利益": tri(-40, 0, 60)}

    def nxt(P, h0=None):
        h0 = np.median(h4) if h0 is None else h0
        S = O = 0
        base = dict(A); base["27Q4"] = (np.median(h4), 98, 4900, 158, np.median(s4), np.median(h4) * 3 * c["26Q4"] * cg / 1000, 679 * 1.08)
        for i in range(1, 5):
            b = base[f"27Q{i}"]
            h = h0 + P["新卒の入社(4月)"] + P["期中の純減(四半期)"] * i
            s = b[4] * h / b[0] * (1 + P["単価の伸び"]) * (1 + P["労働時間の変化"]) * (b[1] + P["稼働率の変化(pt)"]) / b[1]
            S = S + s; O = O + s - b[5] / b[0] * h * (1 + P["人件費(1人)の伸び"]) - b[6] * (1 + P["販管費の伸び"])
        return S + 1295 * 1.03, O + P["子会社の利益"]

    S28, O28 = nxt(P, h4)
    f = lambda x: " / ".join(f"{np.percentile(x, q):,.0f}" for q in (10, 50, 90))  # noqa: E731
    print("\n== 連結の予測（10% / 中央 / 90%）==")
    print("今期 売上", f(S27), "(計画", PLAN["売上"], ") 営業益", f(O27), "(計画", PLAN["営業益"], f") 営業益が計画以上の割合 {np.mean(O27 >= PLAN['営業益']):.0%}")
    print("来期 売上", f(S28), " 営業益", f(O28))
    E = O28 * NI_PER_OP / SHARES
    print("来期 EPS " + " / ".join(f"{np.percentile(E, q):.1f}" for q in (10, 50, 90)), "| 今期EPS 予測中央", round(np.median(O27) * NI_PER_OP / SHARES, 1))
    print("配当43円を続けたときの来期の配当性向", " / ".join(f"{DIV / np.percentile(E, q):.0%}" for q in (90, 50, 10)), f"| 株価990円の来期PER {990 / np.median(E):.1f}")
    print("\n== 来期の営業益を動かすもの ==")
    med = {a: np.median(v) for a, v in P.items()}
    t = [(a, nxt({**med, a: np.percentile(v, 10)})[1], nxt({**med, a: np.percentile(v, 90)})[1]) for a, v in P.items()]
    for a, lo, hi in sorted(t, key=lambda z: -abs(z[2] - z[1])):
        print(f"{a}: {lo:,.0f} → {hi:,.0f}")


if __name__ == "__main__":
    main()
