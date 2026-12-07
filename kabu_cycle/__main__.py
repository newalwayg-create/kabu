import argparse
import json
from pathlib import Path

ap = argparse.ArgumentParser(prog="kabu_cycle", description="相場サイクル・33業種の資金フロー・注目業種 → app/cycle.json")
ap.add_argument("--out", default="app/cycle.json")
ap.add_argument("--no-intraday", action="store_true", help="日足だけで作る（前日引けの位置）")
a = ap.parse_args()

from .compute import build
from .fetch import daily, intraday

c, v = daily()
ic, iv = (None, None) if a.no_intraday else intraday()
res = build(c, v, ic, iv)
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
Path(a.out).write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
lab = {p["key"]: p["label"] for p in res["phases"]}
print(res["asof"], "針:", lab[res["now"]["phase"]], "今日最強:", lab[res["best_today"]], "TOPIX:", res["topix"])
for p in res["phases"]:
    print(f"  {p['label']:<4} 今日 {p['today']:+.2f}%  1週 {p['w1']:+.2f}%  1ヶ月 {p['m1']:+.2f}%  {'・'.join(p['sectors'])}")
print("注目（12-1ヶ月モメンタム上位）:", res["picks"])
for s in sorted(res["sectors"], key=lambda s: -s["flow"]["w"]["ex"])[:33]:
    f = s["flow"]
    print(f"  {s['name']:<10} x{s['x']:+.2f} y{s['y']:+.2f}  日{f['d']['ex']:+.2f}({f['d']['state'] or '-'}) 週{f['w']['ex']:+.2f}({f['w']['state'] or '-'}) 月{f['m']['ex']:+.2f}({f['m']['state'] or '-'}) 代金週x{f['w']['vol']}  mom{s['mom']} #{s['mom_rank']}")
