import argparse

from .simulate import main_screen, run_all

ap = argparse.ArgumentParser(prog="kabu_sys", description="月3万円（税引後）運用ルールのシミュレーション")
ap.add_argument("cmd", choices=["simulate", "screen", "refresh"])
a = ap.parse_args()
if a.cmd == "refresh":
    from .config import Rules
    from .data import get_all
    from .fundamentals import fetch_all
    u, p, e = get_all(refresh=True)
    fetch_all([c for c in u if c in p], refresh=True)
elif a.cmd == "simulate":
    run_all()
    print("output/kabu_sys/report.md を出力しました")
else:
    main_screen()
