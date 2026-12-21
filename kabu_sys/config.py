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
# 高配当の深い押し目スイング（検証で前半・後半とも最も良かった設定。python -m kabu_sys screen で今日の候補を出す）
DIP_PRESET = dict(swing_style="dip", sector_flow_swing="off", div_growth_years=5, yield_max=5.0,
                  stop_atr=2.5, stop_max_pct=0.08, target_atr=4.0, target_min_pct=0.10, target_max_pct=0.15,
                  time_stop_days=40, extra={"no_flow_exit": 1})
# 正式なスイング: ①高配当の押し目買い ＋ ②権利取り前の先回り ＋ ③セクターローテーション（①→②→③の順に優先）
SWING_OFFICIAL = {**DIP_PRESET, "swing_style": "dip+kenri+rotation"}

THEME_BLACKLIST = set(
    "8035 6857 6920 7735 6146 6723 4062 6526 "   # 半導体
    "5803 5802 5801 "                              # AI電線・データセンター
    "4704 3692 4493 2326 4417 4475 3040 "          # サイバーセキュリティ
    "7011 7012 7013 "                              # 防衛・重工
    "9984".split()                                 # 投資会社（AI テーマ連動）
)

# テーマ判定から外したい銘柄（特色の冒頭に「半導体」等があっても本業は別、と判断したもの）
THEME_WHITELIST: set = set()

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
    roe_min: float = 5.0                 # 2026-12-21 に8%→5%（lab 合格。journal/rule_changes.md）
    op_margin_min: float = 5.0          # 営業利益率5%以上（金融は除く。データがない銘柄も不合格）
    equity_ratio_min: float = 50.0       # 自己資本比率50%以上（金融は除く）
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

    # ---- 追加（第2版）
    use_park_etf: bool = False            # ETFは持たない（割安株がない間は現金で待つ）
    s_kabu: bool = True                   # S株（単元未満株）で売買。逆指値は使えないので終値で判定→翌寄付きで約定
    trail: bool = False                   # トレーリングストップ（+1ATRで建値に、以後は高値−2ATR）
    trail_atr: float = 2.0
    sector_flow_swing: str = "inflow"     # スイング: off / not_outflow / inflow（33業種の資金流入業種だけ）
    sector_flow_core: bool = True         # コア: 資金流出中の業種は流出が止まるまで買わない
    sector_flow_exit: bool = False        # スイング: 業種が資金流出に転じたら手仕舞い
    buzz_turnover_ratio: float = 3.0      # 「急に話題」: 売買代金(20日)が過去120日平均の3倍
    buzz_ret63: float = 0.30              #   かつ 3か月で+30%以上 → 以後120営業日は除外
    min_div_years_new: float = 2.0        # 上場5年未満は「上場来無減配・2年以上配当」で可（全保連など）
    contrib_first_months: int = 0         # 最初のNか月だけ入金額を変える（例: 4か月は10万円）
    contrib_first_amount: float = 0
    max_beta: float | None = None         # コアのベータ上限（下落を浅くする試算用）
    stages: tuple = (10_000, 20_000, 30_000)  # 月1万→2万→3万の段階目標
    flex_swing: bool = False              # 入金は全額スイング待機 → 次の給料日まで使われなかった分はコアへ
    # ---- スイングの型（第3版）
    swing_style: str = "trend"            # trend: 上昇中の浅い押し目 / dip: 高配当株の深い押し目（洋シヤター・TYK型）
    dip_yield_min: float = 3.0            # dip: 配当利回り3%以上
    dip_drop_min: float = 0.08            # dip: 直近60日の高値から8%以上下げた
    dip_long_band: float = 0.08           # dip: 200日線の−8%以内（長期線まで押したが、割り込みすぎていない）
    dip_rsi_max: float = 40.0             # dip: 直近5日に RSI 40以下（売られすぎ）
    dip_trend_days: int = 120             # dip: 200日線が半年前より上（長期は上昇中）
    dip_min_turnover: float = 1e7         # dip: 売買代金1千万円以上（S株の少額なら十分）
    dip_turn_up: bool = True              # dip: 前日より高く引けた（下げ止まりを待つ）
    # ---- 配当の質（別のスクリーニングの条件をそのまま使えるように）
    div_growth_years: int = 0             # 直近N年、年間の普通配当が毎年 前年以上（0なら使わない）
    div_growth_strict: bool = False       # True: 毎年増配（据え置き不可） / False: 減配なし（据え置き可）
    yield_max: float | None = None        # 利回りの上限（例 5.0。高すぎる利回りは減配の前ぶれのことがある）

    extra: dict = field(default_factory=dict)
