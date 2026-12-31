"""サイバー関連株が短期で急騰した後に買うと、その後どうなったか（2019年〜）。

均等バスケットの20営業日上昇率・25日線乖離が大きい日を取り出し、翌日始値で買った場合の5/20/60営業日後の終値リターンを、
全ての日の平均と比べる。同じ急騰を何度も数えないよう、合図のあと20営業日は次の合図を無視した件数も出す。
注意: 銘柄は「今も上場している関連株」なので、成績は実際より良く出る（生存者バイアス）。個別株はS&P等の市場平均を引いていない。
"""
import numpy as np
import pandas as pd
import yfinance as yf

T = [c + ".T" for c in "3042 4498 4447 3692 4475 2326 4704 3040 4493 4288 4258 4398 3968 5599 3788".split()]


def main():
    d = yf.download(T + ["1306.T"], start="2018-10-01", progress=False, auto_adjust=True)
    C, O = d["Close"], d["Open"]
    days = C["1306.T"].dropna().index
    C, O = C.reindex(days), O.reindex(days)
    r = C[T].pct_change(fill_method=None)
    r = r.where(r.abs() < 0.5)
    b = (1 + r.mean(axis=1).fillna(0)).cumprod()
    m20, dev = b / b.shift(20) - 1, b / b.rolling(25).mean() - 1
    print(f"今（{days[-1].date()}）: バスケット20日 {m20.iloc[-1]:+.1%}, 25日線乖離 {dev.iloc[-1]:+.1%}, "
          f"20日上昇率の過去順位 上位{(m20.iloc[:-1] >= m20.iloc[-1]).mean():.1%}")
    oc = (C[T] / O[T] - 1).mean(axis=1)
    rows = []
    for name, sig in (("全ての日", m20.notna()), ("20日+15%以上", m20 >= .15), ("20日+20%以上", m20 >= .20), ("20日+25%以上", m20 >= .25), ("25日線乖離+10%以上", dev >= .10)):
        idx = np.flatnonzero(sig.values)
        ev, last = [], -99
        for i in idx:
            if name == "全ての日" or i - last > 20:
                ev.append(i); last = i
        row = {"合図": name, "件数": len(ev)}
        for h in (5, 20, 60):
            x = [(1 + oc.iloc[i + 1]) * b.iloc[i + h] / b.iloc[i + 1] - 1 for i in ev if i + h < len(b)]
            row |= {f"{h}日後%": round(np.mean(x) * 100, 1) if x else None, f"{h}日中央%": round(np.median(x) * 100, 1) if x else None,
                    f"{h}日勝率%": round(np.mean(np.array(x) > 0) * 100) if x else None}
        row["20日間の最大下げ平均%"] = round(np.mean([b.iloc[i + 1:i + 21].min() / b.iloc[i + 1] - 1 for i in ev if i + 21 < len(b)]) * 100, 1)
        rows.append(row)
        if name == "20日+25%以上":
            print("20日+25%以上の日:", [str(days[i].date()) for i in ev])
    pd.set_option("display.width", 250)
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
