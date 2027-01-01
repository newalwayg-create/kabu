"""四半期EPS（発表日・実績・予想、Yahoo Finance）と株価を2004年から取得して data/research/q/ に保存する。"""
import time
from pathlib import Path

import pandas as pd
import yfinance as yf

from fetch_universe import UNIVERSE

D = Path(__file__).resolve().parents[1] / "data" / "research" / "q"


def main():
    D.mkdir(parents=True, exist_ok=True)
    tick = [c + ".T" for c in UNIVERSE]
    # Close は分割調整のみ（配当は未調整）
    px = yf.download(tick + ["^N225"], start="2004-01-01", auto_adjust=False, progress=False, threads=True)["Close"]
    px.to_pickle(D / "close.pkl")
    earn, ann, ng = [], {}, []
    for t in tick:
        tk = yf.Ticker(t)
        for k in range(3):
            try:
                e = tk.get_earnings_dates(limit=100)
                e = e.reset_index()
                e.columns = ["ts", "est", "eps", "sur"][: len(e.columns)]
                e["ts"] = pd.to_datetime(e["ts"], utc=True).dt.tz_convert("Asia/Tokyo")
                e["ticker"] = t
                earn.append(e)
                break
            except Exception as ex:
                err = ex
                time.sleep(2)
        else:
            ng.append((t, str(err)[:60]))
        try:
            i = tk.income_stmt
            row = next(r for r in ("Diluted EPS", "Basic EPS") if r in i.index and i.loc[r].notna().any())
            ann[t] = i.loc[row]
        except Exception:
            pass
    pd.concat(earn).to_pickle(D / "eps.pkl")
    pd.DataFrame(ann).T.to_pickle(D / "annual_eps.pkl")
    print("取得", len(earn), "社 失敗", ng, "年次EPS", len(ann))


if __name__ == "__main__":
    main()
