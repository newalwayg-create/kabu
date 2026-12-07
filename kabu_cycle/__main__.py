import argparse
import json
from pathlib import Path

ap = argparse.ArgumentParser(prog="kabu_cycle", description="相場サイクル時計のデータ → app/cycle.json")
ap.add_argument("--out", default="app/cycle.json")
ap.add_argument("--no-intraday", action="store_true", help="日足だけで作る（前日引けの位置）")
a = ap.parse_args()

from .compute import build
from .fetch import daily, intraday

d = daily()
i = None if a.no_intraday else intraday()
res = build(d, i)
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
Path(a.out).write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
lab = {k: p["label"] for k, p in [(x["key"], x) for x in res["phases"]]}
print(res["asof"], "いま:", lab[res["now"]["phase"]], "今日最強:", lab[res["best_today"]])
for p in res["phases"]:
    print(f"  {p['label']:<4} 今日 {p['today']:+.2f}%  1週 {p['w1']:+.2f}%  1ヶ月 {p['m1']:+.2f}%")
