"""局面ごとの業種バスケット（東証33業種の代表銘柄、research/sector33/universe.py を使う）。

浦上邦雄『相場の四季』の考え方:
  金融相場   … 景気は底だが金利が下がる。グロース・IT・不動産など金利に敏感な株が先に上がる。
  業績相場   … 景気が良くなり利益が伸びる。素材・機械・自動車・商社など景気敏感株。
  逆金融相場 … 景気が過熱し金利が上がる。銀行・保険・資源。
  逆業績相場 … 景気が悪くなる。食品・医薬品・電力・鉄道などディフェンシブ。

時計の向き（x=金利、y=景気）: 金融=左上、業績=右上、逆金融=右下、逆業績=左下。時計回りに一巡する。
どの局面とも言いにくい業種（建設・空運・倉庫・金属製品・その他製品・水産農林）は入れない。
"""
import importlib.util
from pathlib import Path

_u = Path(__file__).resolve().parents[1] / "research" / "sector33" / "universe.py"
_spec = importlib.util.spec_from_file_location("sector33_universe", _u)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
SECTORS: dict[str, dict[str, str]] = _mod.SECTORS

BENCH = "1306.T"  # TOPIX連動ETF

R = 0.7071067811865476
PHASES = {
    "kinyu": {"label": "金融", "desc": "回復期・IT・グロース・不動産", "color": "#4d8ef0", "vec": (-R, R),
              "sectors": ["情報・通信業", "サービス業", "不動産業", "精密機器", "電気機器", "証券、商品先物取引業"]},
    "gyoseki": {"label": "業績", "desc": "好況期・素材・機械・自動車・商社", "color": "#e0763a", "vec": (R, R),
                "sectors": ["機械", "鉄鋼", "非鉄金属", "化学", "輸送用機器", "卸売業", "海運業", "ガラス・土石製品", "ゴム製品", "繊維製品", "パルプ・紙"]},
    "gyaku_kinyu": {"label": "逆金融", "desc": "後退期・金利高・銀行・保険・資源", "color": "#2fae8a", "vec": (R, -R),
                    "sectors": ["銀行業", "保険業", "その他金融業", "鉱業", "石油・石炭製品"]},
    "gyaku_gyoseki": {"label": "逆業績", "desc": "不況期・食品・医薬品・電力・鉄道", "color": "#9aa0a6", "vec": (-R, -R),
                      "sectors": ["食料品", "医薬品", "電気・ガス業", "陸運業", "小売業"]},
}


def tickers() -> dict[str, list[str]]:
    """業種 → Yahoo ティッカー（局面に入っている業種だけ）。"""
    used = {s for p in PHASES.values() for s in p["sectors"]}
    missing = used - set(SECTORS)
    if missing:
        raise KeyError(f"universe.py にない業種: {missing}")
    return {s: [c + ".T" for c in SECTORS[s]] for s in used}
