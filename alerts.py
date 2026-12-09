"""Holding alerts (owner, 2 Dec 2026): tell the owner when something they hold gets squeezed.

    python alerts.py            alerts for the newest snapshot (prints JSON; empty list = nothing new)
    python alerts.py --at TS    same, as if TS (a snapshot time, e.g. 2026-12-02T01:04:54Z) were the newest

Holdings = open positions in data/journal/trades.json (the Trade log). An alert fires only on the snapshot
where something NEW happens, so an hourly check never repeats itself:
  - "lifted"  the depth floor is >= 2x its median over the previous 24h, and wasn't at the snapshot before
              (same idea as Squeeze watch "Lifted": someone bought out the cheap end)
  - "2x"      selling at the floor after the 5% cut is >= 2x the owner's average cost, and wasn't before
  - "target"  a buy target in data/journal/targets.json was hit: the depth floor dropped to or below the
              owner's price and wasn't at the snapshot before (works for items the owner doesn't hold)
  - "supply_turn"  (targets.json -> supply_watch, owner 9 Dec, Black Lotus): stockpiles stopped dumping. Over the
              last `hours` snapshots, units posted <= `ratio` x units bought, units listed <= `max_listed`, and the
              depth floor >= `min_floor`; fires the first snapshot all three hold
Each alert has the floor, listed units, bought/posted that hour, and the gold if sold at the floor.
Squeezes usually unwind within hours (Black Pearl 80s -> 22s in 20 min; Sages 1g 50s -> 97s in 5 h).
"""
import csv
import glob
import json
import os
import statistics
import sys
from datetime import datetime

DATA = "data"
CUT = 0.05


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def money(c):
    c = int(round(c))
    g, s, cc = c // 10000, c // 100 % 100, c % 100
    return (f"{g}g " if g else "") + (f"{s}s " if g or s else "") + f"{cc}c"


def main():
    at = sys.argv[sys.argv.index("--at") + 1] if "--at" in sys.argv else None
    trades = json.load(open(os.path.join(DATA, "journal", "trades.json")))["trades"]
    held = {t["item"]: t for t in trades if t.get("status") == "Open" and t.get("units")}
    try:
        targets = {x["item"]: x for x in json.load(open(os.path.join(DATA, "journal", "targets.json")))["targets"]}
    except Exception:
        targets = {}
    try:
        supply = {x["item"]: x for x in json.load(open(os.path.join(DATA, "journal", "targets.json"))).get("supply_watch", [])}
    except Exception:
        supply = {}
    rows = {n: [] for n in list(held) + list(targets) + list(supply)}
    for f in sorted(glob.glob(os.path.join(DATA, "prices", "*.csv")) + glob.glob(os.path.join(DATA, "prices-bg", "*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["item"] in rows and r.get("min"):
                    rows[r["item"]].append(r)
    alerts = []
    for name, R in rows.items():
        R.sort(key=lambda r: r["ts"])
        if at:
            R = [r for r in R if r["ts"] <= at]
        if len(R) < 8:
            continue
        fl = lambda r: int(r.get("floor") or r["min"])
        last, prev = R[-1], R[-2]
        t_last = ts(last["ts"])

        def base_at(i):  # median floor over the 24h before row i
            ti = ts(R[i]["ts"])
            w = [fl(r) for r in R[:i] if ti - 86400 <= ts(r["ts"]) < ti]
            return statistics.median(w) if len(w) >= 6 else None

        sw = supply.get(name)
        if sw:
            def turned(i):
                h = sw.get("hours", 6)
                w = R[max(0, i - h + 1): i + 1]
                if len(w) < h or any(r.get("posted") in ("", None) or r.get("est_sold") in ("", None) for r in w):
                    return False
                posted, bought = sum(int(r["posted"]) for r in w), sum(int(r["est_sold"]) for r in w)
                return (bought > 0 and posted <= sw.get("ratio", 1.1) * bought
                        and int(R[i]["qty"]) <= sw["max_listed"] and fl(R[i]) >= sw["min_floor"])
            if turned(len(R) - 1) and not turned(len(R) - 2):
                w = R[-sw.get("hours", 6):]
                alerts.append({"item": name, "kinds": ["supply_turn"], "snapshot": last["ts"], "floor": fl(last), "floor_text": money(fl(last)),
                               "listed": int(last["qty"]), "auctions": int(last["listings"]),
                               "posted_window": sum(int(r["posted"]) for r in w), "bought_window": sum(int(r["est_sold"]) for r in w),
                               "hours": sw.get("hours", 6), "why": sw.get("why")})
        tg = targets.get(name)
        if tg and fl(last) <= tg["at_or_below"] < fl(prev):
            alerts.append({"item": name, "kinds": ["target"], "snapshot": last["ts"], "floor": fl(last), "floor_text": money(fl(last)),
                           "target_text": money(tg["at_or_below"]), "why": tg.get("why"), "listed": int(last["qty"]),
                           "auctions": int(last["listings"]), "bought_hour": last.get("est_sold") or None, "posted_hour": last.get("posted") or None})
        if name not in held:
            continue
        t = held[name]
        cost = t["avg_cost"]
        b_now, b_prev = base_at(len(R) - 1), base_at(len(R) - 2)
        kinds = []
        if b_now and fl(last) >= 2 * b_now and not (b_prev and fl(prev) >= 2 * b_prev):
            kinds.append("lifted")
        if fl(last) * (1 - CUT) >= 2 * cost and not fl(prev) * (1 - CUT) >= 2 * cost:
            kinds.append("2x")
        if not kinds:
            continue
        net = fl(last) * (1 - CUT)
        alerts.append({"item": name, "kinds": kinds, "snapshot": last["ts"], "floor": fl(last), "floor_text": money(fl(last)),
                       "before_24h": int(b_now) if b_now else None, "listed": int(last["qty"]), "auctions": int(last["listings"]),
                       "bought_hour": last.get("est_sold") or None, "posted_hour": last.get("posted") or None,
                       "units_held": t["units"], "avg_cost_text": money(cost), "x_cost_after_cut": round(net / cost, 2),
                       "profit_if_sold_at_floor": money((net - cost) * t["units"])})
    print(json.dumps(alerts, indent=1))


if __name__ == "__main__":
    main()
