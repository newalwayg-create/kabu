import argparse

import pandas as pd

ap = argparse.ArgumentParser(prog="kabu_sys", description="月1万→3万円（税引後）運用ルールのシミュレーションと売買の振り返り")
sub = ap.add_subparsers(dest="cmd", required=True)
sub.add_parser("simulate", help="バックテスト＋計画＋将来のシミュレーション → output/kabu_sys/report.md")
sub.add_parser("screen", help="今月の候補（コア・スイング・業種の資金フロー）")
sub.add_parser("refresh", help="株価・財務データを取り直す")
b = sub.add_parser("log", help="売買を journal/trades.csv に記録")
b.add_argument("side", choices=["buy", "sell"])
b.add_argument("code")
b.add_argument("price", type=float)
b.add_argument("qty", type=float, nargs="?", default=None)
b.add_argument("--strategy", default="swing", choices=["swing", "core"])
b.add_argument("--stop", type=float)
b.add_argument("--target", type=float)
b.add_argument("--reason", default="")
b.add_argument("--rule-ok", default="yes", choices=["yes", "no"])
b.add_argument("--note", default="")
b.add_argument("--date")
r = sub.add_parser("review", help="売買の振り返り → output/kabu_sys/review_live.md")
r.add_argument("--backtest", action="store_true", help="バックテストの売買を同じ方法で分析")
sub.add_parser("lab", help="改善の仮説を前半・後半で検証 → journal/lab_registry.csv")
a = ap.parse_args()


def _panel():
    from . import backtest as B
    from .config import Rules
    from .simulate import load
    base = Rules(start="2017-07-01")
    u, prices, earn, fund, listing = load(base)
    return B.build_panel(prices, earn, fund, base)


if a.cmd == "refresh":
    from .data import get_all
    from .fundamentals import fetch_all
    from .listing import fetch_listing
    fetch_listing(refresh=True)
    u, p, e = get_all(refresh=True)
    fetch_all([c for c in u if c in p], refresh=True)
elif a.cmd == "simulate":
    from .simulate import run_all
    run_all()
    print("output/kabu_sys/report.md を出力しました")
elif a.cmd == "screen":
    from .simulate import main_screen
    main_screen()
elif a.cmd == "log":
    from .journal import log_buy, log_sell
    if a.side == "buy":
        if a.qty is None:
            raise SystemExit("買いは株数が必要: log buy CODE PRICE QTY")
        row = log_buy(a.code, a.price, a.qty, a.strategy, a.stop, a.target, a.note, a.date)
    else:
        row = log_sell(a.code, a.price, a.reason, a.rule_ok, a.note, a.date)
    print({k: v for k, v in row.items() if v == v})
elif a.cmd == "review":
    from .journal import from_backtest, load_journal
    from .lab import BASELINE, _ohlc_getter, evaluate
    from .review import enrich_trades, report
    P = _panel()
    bt = evaluate(P, {})
    if a.backtest:
        print(report(bt, "バックテストの売買の振り返り（今のスイングのルール）", "review_backtest")[:3000])
    else:
        from .journal import price_history
        live = enrich_trades(load_journal(), lambda c: price_history(c, pd.Timestamp.today()))
        print(report(live, "実際の売買の振り返り", "review_live", baseline=bt)[:3000])
elif a.cmd == "lab":
    from .lab import run_lab
    print(run_lab(_panel()).round(2).to_string())
