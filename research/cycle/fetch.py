"""33業種の代表銘柄と TOPIX(1306)・国内債券(2510)・米10年金利の日足（2015年〜）。終値と売買代金。"""
import sys
from pathlib import Path

import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from kabu_cycle.phases import SECTORS  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "data" / "research" / "cycle"
EXTRA = ["1306.T", "2510.T", "^TNX", "1321.T"]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    tick = [c + ".T" for s in SECTORS.values() for c in s] + EXTRA
    raw = yf.download(tick, start="2015-01-01", auto_adjust=True, progress=False, threads=True)
    raw.to_pickle(OUT / "raw.pkl")
    c = raw["Close"]
    print(c.shape, c.index[0], c.index[-1], "missing:", [t for t in tick if c[t].dropna().empty])
    print("first dates:", c.apply(lambda s: s.first_valid_index()).sort_values().tail(8).to_dict())
