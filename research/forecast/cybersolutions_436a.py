"""サイバーソリューションズ(436A) の業績を、開示されたKPIから積み上げて予測する。

売上 = 継続売上（ARR の平均）+ 一時的な売上。費用 = 変動費（売上の約12%）+ 固定費。
実績は 2026-12-04 の決算説明資料・決算短信（IFRS、百万円）。★は開示がなく、自分で置いた仮定。
期は5月〜翌4月。1Q=5-7月。
注意: 答え合わせの営業益は、固定費+5%を結果を知った後に置いたので精度の証拠にならない（売上側だけが本当の検証）。
　　　確率は★の仮定の範囲での値。官公庁の大型案件（2億円超）は範囲に入れていない。
"""
import numpy as np

ARR = {"25": [2886, 2958, 3025, 3152], "26": [3233, 3275, 3410, 3471], "27": [3538, 3565]}
STOCK = {"25": 2969, "26": 3327, "26H1": 1621, "27H1": 1770}
SALES = {"25": 3126, "26": 3526, "26H1": 1729, "27H1": 1848}
OP = {"25": 1233, "26": 1500, "26H1": 718, "27H1": 838}
CUSTOMERS, SHARES, PLAN = 2278, 15.92, {"売上": 4000, "営業益": 1800}
VAR = 0.12  # 変動費率（ロイヤリティ・データセンター、開示）
N = 200_000


def stock(arr0, add, q):
    """期初ARRに毎四半期 add ずつ積み上がるときの q 四半期分の継続売上。"""
    return sum(arr0 + add * (i + 1) for i in range(q)) / 4


def backtest():
    print("== 過去で答え合わせ（その時点までの数字だけで予測）==")
    a = (ARR["25"][3] - ARR["25"][0]) / 3
    p = stock(ARR["25"][3], a, 4)
    print(f"26/4期 継続売上: 予測 {p:.0f} / 実績 {STOCK['26']} ({p / STOCK['26'] - 1:+.1%})")
    s = p + (SALES["25"] - STOCK["25"])
    print(f"26/4期 売上    : 予測 {s:.0f} / 実績 {SALES['26']} ({s / SALES['26'] - 1:+.1%})")
    fix = SALES["25"] * (1 - VAR) - OP["25"]
    o = s * (1 - VAR) - fix * 1.05
    print(f"26/4期 営業益  : 予測 {o:.0f} / 実績 {OP['26']} ({o / OP['26'] - 1:+.1%})  固定費+5%★")
    a = (ARR["26"][3] - ARR["25"][3]) / 4
    p = stock(ARR["26"][3], a, 2)
    print(f"27/4期上期 継続売上: 予測 {p:.0f} / 実績 {STOCK['27H1']} ({p / STOCK['27H1'] - 1:+.1%})")


def main():
    backtest()
    r = np.random.default_rng(0)
    tri = lambda lo, mid, hi: r.triangular(lo, mid, hi, N)  # noqa: E731
    print("\n顧客単価(年):", round(ARR["26"][3] / CUSTOMERS * 1000), "千円 / ARRの増え方(四半期):",
          np.diff(ARR["25"] + ARR["26"] + ARR["27"]).tolist())
    fix = {k: SALES[k] * (1 - VAR) - OP[k] for k in ("25", "26", "26H1", "27H1")}
    fix["26H2"] = fix["26"] - fix["26H1"]
    print("固定費:", {k: round(v) for k, v in fix.items()})

    P = {
        "契約の積み上がり(四半期)": tri(25, 70, 110),       # 実績は +27〜+135
        "一時的な売上(下期)": tri(60, 95, 250),            # ★前年下期91、官公庁案件しだい
        "値上げ幅": tri(.20, .25, .30),                    # 開示 20〜30%
        "値上げの実現率": tri(.5, .8, 1.0),                # ★代理店8割。値引き・取り分で目減り
        "来期に値上げが効く割合": tri(.40, .60, .85),      # ★年契約は更新時から。複数年契約は対象が遅れる
        "値上げによる解約": tri(0, .04, .12),              # ★
        "固定費の伸び(来期)": tri(.03, .08, .15),          # ★
        "下期の固定費(上期比)": tri(1.0, 1.05, 1.12),      # ★上期は賞与引当が減っていた
        "一時的な売上(来期)": tri(120, 180, 300),          # ★
    }

    def model(p, hike=True):
        q = p["契約の積み上がり(四半期)"]
        h2 = stock(ARR["27"][1], q, 2) + p["一時的な売上(下期)"]
        s27 = SALES["27H1"] + h2
        f27 = fix["27H1"] * (1 + p["下期の固定費(上期比)"])
        o27 = s27 * (1 - VAR) - f27
        base = stock(ARR["27"][1] + 2 * q, q, 4)
        cov = base * .9
        eff = p["来期に値上げが効く割合"]
        up = cov * eff * ((1 - p["値上げによる解約"]) * (1 + p["値上げ幅"] * p["値上げの実現率"]) - 1) if hike else 0
        s28 = base + up + p["一時的な売上(来期)"]
        o28 = s28 * (1 - VAR) - f27 * (1 + p["固定費の伸び(来期)"])
        eps = o28 * .68 / SHARES
        return s27, o27, s28, o28, eps

    out = model(P)
    print("\n== 予測（10%点 / 中央 / 90%点）==")
    for n, x in zip(("今期 売上", "今期 営業益", "来期 売上", "来期 営業益", "来期 EPS"), out):
        print(f"{n}: {np.percentile(x, 10):.0f} / {np.median(x):.0f} / {np.percentile(x, 90):.0f}")
    print(f"今期計画に届く確率: 売上4,000 {np.mean(out[0] >= 4000):.0%}, 営業益1,800 {np.mean(out[1] >= 1800):.0%}")
    n = model(P, hike=False)
    print(f"来期 値上げなしなら: 売上 {np.median(n[2]):.0f}, 営業益 {np.median(n[3]):.0f} → 値上げの効果 営業益 {np.median(out[3] - n[3]):+.0f}")
    for px in (1500, 1640):
        print(f"株価{px}円の来期PER: {px / np.percentile(out[4], 90):.1f} / {px / np.median(out[4]):.1f} / {px / np.percentile(out[4], 10):.1f}")
    print("計画に必要な下期売上:", PLAN["売上"] - SALES["27H1"], "/ 継続売上だけの見込み:", round(stock(ARR["27"][1], 70, 2)))

    print("\n== 来期の営業益を一番動かすもの（他は中央値、10%点→90%点）==")
    med = {k: np.median(v) for k, v in P.items()}
    t = [(k, model({**med, k: np.percentile(v, 10)})[3], model({**med, k: np.percentile(v, 90)})[3]) for k, v in P.items()]
    for k, lo, hi in sorted(t, key=lambda z: -abs(z[2] - z[1])):
        print(f"{k}: {lo:.0f} → {hi:.0f}  (幅 {abs(hi - lo):.0f})")


if __name__ == "__main__":
    main()
