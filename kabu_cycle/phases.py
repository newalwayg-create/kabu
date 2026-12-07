"""相場サイクルの4つの型と、使う銘柄。

業種を4つに手で割り振るのはやめた（research/cycle/results.md: 証券・非鉄は金利上昇に強く、化学は金利低下に強いなど、
通説の割り当てと実際の値動きが合わない業種があった）。代わりに、33業種それぞれの
  横軸 = 金利感応度（国内債券ETF 2510 が下がる＝金利が上がる週に、TOPIXより強いか）
  縦軸 = 景気感応度（TOPIXへのβ。景気敏感は高く、ディフェンシブは低い）
を直近3年の週次データで測り、その位置で4つの型に分ける。

軸は水準ではなく「変化の向き」。浦上邦雄『相場の四季』では
  金融相場   = 不況下の株高。金利が下がり、景気の先行きに期待して株が上がる → 金利低下に強い × 景気敏感（左上）
  業績相場   = 好況下の株高。景気が良くなり、金利もゆっくり上がる       → 金利上昇に強い × 景気敏感（右上）
  逆金融相場 = 好況下の株安。引き締めで金利が上がる                       → 金利上昇に強い × ディフェンシブ（右下）
  逆業績相場 = 不況下の株安。景気と業績が悪くなり、金利は下がり始める     → 金利低下に強い × ディフェンシブ（左下）
"""
import importlib.util
from pathlib import Path

_u = Path(__file__).resolve().parents[1] / "research" / "sector33" / "universe.py"
_spec = importlib.util.spec_from_file_location("sector33_universe", _u)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
SECTORS: dict[str, dict[str, str]] = _mod.SECTORS  # 東証33業種 → {コード: 名前}

BENCH = "1306.T"  # TOPIX連動ETF
RATE = "2510.T"   # 国内債券ETF（NOMURA-BPI総合）。下がる＝金利上昇
ETFS = (BENCH, RATE)

PHASES = {
    "kinyu": {"label": "金融", "desc": "金利低下×景気期待", "color": "#4d8ef0"},
    "gyoseki": {"label": "業績", "desc": "金利上昇×景気期待", "color": "#e0763a"},
    "gyaku_kinyu": {"label": "逆金融", "desc": "金利上昇×景気不安", "color": "#2fae8a"},
    "gyaku_gyoseki": {"label": "逆業績", "desc": "金利低下×景気不安", "color": "#9aa0a6"},
}


def quadrant(x: float, y: float) -> str:
    if y >= 0:
        return "gyoseki" if x >= 0 else "kinyu"
    return "gyaku_kinyu" if x >= 0 else "gyaku_gyoseki"


def tickers() -> dict[str, list[str]]:
    return {s: [c + ".T" for c in cs] for s, cs in SECTORS.items()}
