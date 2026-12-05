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
b.add_argument("--name", default="", help="銘柄名（アプリからの記録用）")
b.add_argument("--pattern", default="", choices=["", "dip", "kenri", "rotation", "pead"],
               help="スイングの型（dip=押し目買い / kenri=権利取り前 / rotation=ローテーション / pead=決算後の上昇・観察枠）")
b.add_argument("--paper", action="store_true", help="練習（お金を入れずに記録だけ）")
r = sub.add_parser("review", help="売買の振り返り → output/kabu_sys/review_live.md")
r.add_argument("--backtest", action="store_true", help="バックテストの売買を同じ方法で分析")
r.add_argument("--mode", default="all", choices=["all", "live", "paper"], help="本番だけ／練習だけ／両方")
w = sub.add_parser("watch", help="外部の配当株スクリーニング（Excel）を取り込む")
w.add_argument("action", choices=["import"])
w.add_argument("path")
sub.add_parser("lab", help="改善の仮説を前半・後半で検証 → journal/lab_registry.csv")
sub.add_parser("app", help="スマホアプリ用のデータと通知文 → app/data.json, app/notify.json")
sub.add_parser("update", help="株価を直近1か月分だけ取り直してキャッシュに足す（毎日の自動実行用）")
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
        row = log_buy(a.code, a.price, a.qty, a.strategy, a.stop, a.target, a.note, a.date,
                      name=a.name, pattern=a.pattern, paper=a.paper)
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
        j = load_journal()
        if a.mode != "all" and "練習" in j:
            j = j[j["練習"].fillna("no").eq("yes" if a.mode == "paper" else "no")]
        live = enrich_trades(j, lambda c: price_history(c, pd.Timestamp.today()))
        print(report(live, "実際の売買の振り返り", "review_live", baseline=bt)[:3000])
elif a.cmd == "watch":
    from .watchlist import import_xlsx
    d = import_xlsx(a.path)
    print(d["外部判定"].value_counts().to_string(), "\n→ journal/watchlist.csv")
elif a.cmd == "app":
    import json
    from .appdata import build
    build()
    print(json.load(open("app/notify.json", encoding="utf-8")))
elif a.cmd == "update":
    from .data import update_recent
    print(update_recent())
elif a.cmd == "lab":
    from .lab import run_lab
    print(run_lab(_panel()).round(2).to_string())
