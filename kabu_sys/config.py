"""運用ルールのパラメータ（すべてここで変更できる）.

前提: 新卒1年目・日本株のみ・NISA併用・税引後で月3万円（年36万円）が目標。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output" / "kabu_sys"

# ---------------------------------------------------------------- 銘柄ユニバース
# scripts/dividend_screen.py の大型株リスト + 流動性を下げてよい前提で中型の配当株を追加
EXTRA_UNIVERSE = {
    "1949": "住友電設", "1959": "九電工", "1983": "東芝プラントシステム", "2296": "伊藤ハム米久HD",
    "2875": "東洋水産", "3002": "グンゼ", "3076": "あいHD", "4008": "住友精化", "4206": "アイカ工業",
    "4521": "科研製薬", "5076": "インフロニアHD", "5444": "大和工業", "5463": "丸一鋼管",
    "6247": "日阪製作所", "6363": "酉島製作所", "7180": "九州FG", "7414": "小野建", "7989": "立川ブラインド",
    "8070": "東京産業", "8098": "稲畑産業", "8381": "山陰合同銀行", "8425": "みずほリース",
    "8584": "ジャックス", "8818": "京阪神ビルディング", "9142": "JR九州", "9301": "三菱倉庫",
    "9303": "住友倉庫", "9364": "上組", "9381": "エーアイテイー", "9882": "イエローハット",
}

# テーマ株として明示的に除外（scripts/flow_analysis.py の「グロース/景気敏感」テーマ群）
THEME_BLACKLIST = set(
    "8035 6857 6920 7735 6146 6723 4062 6526 "   # 半導体
    "5803 5802 5801 "                              # AI電線・データセンター
    "4704 3692 4493 2326 4417 4475 3040 "          # サイバーセキュリティ
    "7011 7012 7013 "                              # 防衛・重工
    "9984".split()                                 # 投資会社（AI テーマ連動）
)

# 自己資本比率・営業CFの基準が当てはまらない業種（銀行・保険・証券・リース・信販）
FINANCIAL_CODES = set(
    "7180 8306 8316 8411 8381 8331 8354 8424 8425 8566 8584 8591 8593 8601 8604 "
    "8630 8725 8750 8766 6178".split()
)

BENCHMARKS = {"1306.T": "TOPIX連動ETF", "1489.T": "日経高配当株50ETF", "^N225": "日経平均"}


@dataclass
class Rules:
    # ---- 資金・口座
    start: str = "2016-01-01"            # バックテスト開始
    monthly_contribution: float = 50_000  # 毎月の入金（給料日に入金）
    bonus_contribution: float = 0         # 6月・12月の追加入金
    initial_cash: float = 0
    core_share: float = 0.60              # 入金のうちコア（高配当）に回す割合
    nisa_growth_annual: float = 2_400_000  # 成長投資枠（年）
    nisa_growth_lifetime: float = 12_000_000
    tax: float = 0.20315
    slippage: float = 0.001               # 片道（手数料は0円の証券会社を想定）
    target_monthly_net: float = 30_000    # 税引後の目標（月）

    # ---- ファンダ（現在値で判定。バックテストでは後知恵バイアスあり）
    roe_min: float = 8.0
    equity_ratio_min: float = 40.0
    payout_max: float = 60.0
    piotroski_min: int = 6
    per_max_theme: float = 40.0

    # ---- コア（高配当）
    yield_min: float = 3.0                # 実績利回り（直近12か月配当 / 株価）
    yield_hist_years: int = 5             # 「その銘柄にとっての割安」を測る期間
    buy_yield_ratio: float = 1.0          # 利回り ≥ 過去5年平均×これ で買い
    sell_yield_ratio: float = 0.65        # 利回り < 過去5年平均×これ で割高売却
    no_cut_years: int = 5                 # 直近5暦年で減配なし
    cut_tolerance: float = 0.95           # TTM配当が前年同期の95%未満で「減配」とみなす

    # ---- スイング
    max_swing_positions: int = 4
    risk_per_trade: float = 0.01          # 1回の損失上限 = 総資産の1%
    stop_atr: float = 2.0
    stop_max_pct: float = 0.05
    target_atr: float = 3.0
    target_min_pct: float = 0.08
    target_max_pct: float = 0.12
    time_stop_days: int = 30
    rsi_low: float = 30.0
    rsi_high: float = 45.0
    pullback_band: float = 0.02           # 25日線/75日線から±2%以内まで下げた
    earnings_entry_gap: int = 15          # 次の決算まで15営業日以上ないと買わない
    earnings_exit_gap: int = 5            # 決算の5営業日前に手仕舞い
    exdiv_block_days: int = 5             # 権利落ち日の直前5営業日は新規買いしない
    lot: int = 100                        # 逆指値を使うため単元株（100株）で売買
    theme_3m_return: float = 0.50         # 3か月で+50%超はテーマ化とみなし除外

    # ---- ポートフォリオ（両方とも総資産に対する比率）
    max_weight: float = 0.15
    max_sector: float = 0.25
    max_pair_corr: float = 0.70
    min_div_ratio: float = 1.25           # 分散比率の下限（最適化の制約）
    cov_lookback: int = 250
    rf: float = 0.005                     # 無リスク金利（年）

    # ---- リスク管理
    monthly_loss_limit: float = 0.02      # 月初比-2%でその月は新規スイング停止
    dd_halt: float = 0.10                 # 高値から-10%でスイングを20営業日停止
    dd_halt_days: int = 20
    regime_ma: int = 200                  # 地合い: 日経平均が200日線割れ → スイング枠半分
    regime_vol: float = 0.30              # 日経平均の20日実現ボラ>30% → スイング枠半分

    extra: dict = field(default_factory=dict)
