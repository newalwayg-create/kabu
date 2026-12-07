"""Yahoo の株価データの誤りを取り除く。

実際にあった誤り: 1306(TOPIX ETF) が 2026-03-30〜31 だけ 1/10、1321 が 2026-10-05〜06 だけ 1/100、
2015-07 に段差。こうした値が1つ入ると、超過リターンや円の大きさが丸ごと狂う。
"""
import numpy as np
import pandas as pd

ETF_MAX = 0.13   # 指数ETFの1日の動きとしてありえない幅（2024-08-05 の TOPIX でも -12%）


def clean_close(close: pd.DataFrame) -> pd.DataFrame:
    """前後11日の中央値から 0.6倍〜1.67倍 を外れる値（一時的な桁ずれ）を消して前の値で埋める。"""
    c = close.where(close > 0)
    med = c.rolling(11, center=True, min_periods=3).median()
    ratio = c / med
    c = c.where((ratio > 0.6) & (ratio < 1.67))
    return c.ffill(limit=5)


def returns(close: pd.DataFrame, etfs=()) -> pd.DataFrame:
    r = clean_close(close).pct_change(fill_method=None)
    for e in etfs:
        if e in r:
            r.loc[r[e].abs() > ETF_MAX, e] = np.nan  # 段差（分割の調整漏れ）は0扱い
    return r
