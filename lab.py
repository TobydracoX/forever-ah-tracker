"""Strategy lab: replay history with many strategy families and parameter grids.

Uses the SAME execution rules as the live bots (brain.py): buys walk the real order book
(only levels within 5% of the floor, <= 10% of those units, <= 5% of a day's buying), sells list
under the depth floor and fill the NEXT snapshot from measured buying, 5% AH cut, no buying into
spikes, house rules (>= 20% cash, <= 30% per item, max 6 open, 24h cooldown per item), and a bot
may only buy an item that was already "near" its setup the snapshot before (watch-before-buy).
Every simulated bot starts with 25g. Live bots A-D are never touched.

    python lab.py            run the full grid, write data/lab/results.json + data/lab/strategies.csv

Families (entry checks; every one must pass, on top of the 3 shared checks):
  dip          unusually cheap (robust z <= Z, optionally also the snapshot before), buying >= D x normal
  drain        listings <= Q x usual, buying >= G x the day before, wall clears < W h, price <= V x 7d avg paid
  bottom       sell-through <= S two days ago and rising day over day (+ optional: listings shrinking, floor holding)
  wallbreak    the cheap wall clears in < W h, (optional) sell-through rising, price <= V x 7d avg paid
  surge        sell-through today >= K x its average of the two days before, listings <= Q x usual
  lowsupply    days of supply <= D, listings <= Q x usual, sell-through >= S
  nightowl     buy late evening/night (22:00-03:59 Halifax) at <= F x the 24h median floor; sell midday
               (11:00-17:59) once up R; held at most 2 days
  raidbasket   holder: picks a basket of raid consumables once and buys at <= V x 7d avg paid; never
               sells in the window (the event is Dec 7-9), so it is judged on value only
  random       control: random liquid item, same exits as the traders (10 seeds)
Universes (where the trader families may look): all liquid items / usage score >= 60 / raid chain only
(usage class Raid consumable or Raid supply chain, from usage.py).
"""
import csv
import itertools
import json
import os
import random
import statistics
import sys
import time
from datetime import datetime, timezone, timedelta

import brain
from brain import DAY, HOUR, CUT

START = 250_000            # 25g, same as the live bots
HALIFAX = timezone(timedelta(hours=-4))
OUT = os.path.join("data", "lab")


# ------------------------------------------------------------------ data

def prepare():
    series, times = brain.load()
    usage = json.load(open(os.path.join(OUT, "usage.json")))
    T = [t for t in times if t >= times[0] + 2 * DAY + HOUR]
    F, FL = {}, {}
    for t in T:
        feats = {}
        for k, s in series.items():
            f = brain.features(s, t)
            if f and f["sold24"] >= 20:
                feats[k] = f
        F[t] = feats
        FL[t] = {k: brain.flow(series[k], t) for k in feats}
    books = {}
    return series, T, F, FL, books, usage


def book_at(books, t):
    if t not in books:
        books[t] = brain.ladder_at(t)
    return books[t]


# ------------------------------------------------------------------ checks

def base_ok(f, fl):
    return (f["liquid"] and fl["bought0"] >= brain.MIN_SOLD24 and (fl["dos"] is None or fl["dos"] <= 3)
            and bool(fl["floor24"]) and f["price"] <= 1.15 * fl["floor24"] and (fl["z"] is None or fl["z"] <= 1.5))


def own_checks(fam, p, f, fl, t):
    qr = fl["q24"] / fl["usual_q3"] if fl["usual_q3"] and fl["q24"] is not None else None
    vw = fl["vwap7"]
    if fam == "dip":
        prior = (fl["bought1"] + fl["bought2"]) / 2
        c = [fl["z"] is not None and fl["z"] <= p["z"],
             bool(prior) and fl["bought0"] >= p["demand"] * prior]
        if p["confirm"]:
            c.append(fl["z_prev"] is not None and fl["z_prev"] <= p["z"])
        return c, -(fl["z"] or 0)
    if fam == "drain":
        return [qr is not None and qr <= p["q"],
                bool(fl["bought1"]) and fl["bought0"] >= p["grow"] * fl["bought1"],
                fl["wall_clear_h"] is not None and fl["wall_clear_h"] < p["wall"],
                bool(vw) and f["price"] <= p["v"] * vw], 1 - (qr or 1)
    if fam == "bottom":
        th = [fl["thru2"], fl["thru1"], fl["thru0"]]
        ok = None not in th
        c = [ok and th[0] <= p["s"], ok and th[0] < th[1] < th[2]]
        if p["shrink"]:
            c.append(fl["q24"] is not None and bool(fl["q_prev24"]) and fl["q24"] < fl["q_prev24"])
        if p["hold"]:
            c.append(bool(fl["floor24"]) and bool(fl["floor_prev24"]) and fl["floor24"] >= fl["floor_prev24"])
        return c, (th[2] - th[0]) if ok else 0
    if fam == "wallbreak":
        c = [fl["wall_clear_h"] is not None and fl["wall_clear_h"] < p["wall"], bool(vw) and f["price"] <= p["v"] * vw]
        if p["rising"]:
            c.append(fl["thru0"] is not None and fl["thru1"] is not None and fl["thru0"] >= fl["thru1"])
        return c, -(fl["wall_clear_h"] or 99)
    if fam == "surge":
        base = [x for x in (fl["thru1"], fl["thru2"]) if x is not None]
        avg = sum(base) / len(base) if base else None
        return [bool(avg) and fl["thru0"] is not None and fl["thru0"] >= p["k"] * avg,
                qr is not None and qr <= p["q"]], (fl["thru0"] or 0) / (avg or 1)
    if fam == "lowsupply":
        return [fl["dos"] is not None and fl["dos"] <= p["d"], qr is not None and qr <= p["q"],
                (fl["thru0"] or 0) >= p["s"]], -(fl["dos"] or 9)
    if fam == "nightowl":
        hr = datetime.fromtimestamp(t, HALIFAX).hour
        return [hr >= 22 or hr < 4, bool(fl["floor24"]) and f["price"] <= p["f"] * fl["floor24"]], -(f["price"] / (fl["floor24"] or 1))
    if fam == "confluence":
        hits = 0
        for sub, sp in (("dip", {"z": -1.5, "demand": 0.6, "confirm": False}), ("drain", {"q": 0.8, "grow": 0.9, "wall": 12, "v": 1.05}),
                        ("bottom", {"s": 0.7, "shrink": False, "hold": True}), ("lowsupply", {"d": 0.4, "q": 1.0, "s": 0.4}),
                        ("wallbreak", {"wall": 4, "rising": False, "v": 1.05}), ("surge", {"k": 1.3, "q": 1.0})):
            c, _ = own_checks(sub, sp, f, fl, t)
            hits += all(c)
        return [hits >= p["n"]], hits
    if fam == "chain":
        # buy a reagent when the consumables it goes into are being drained (demand travels down the chain)
        prods = p["_products"].get(p["_item"], [])
        strong = sum(1 for pr in prods if p["_drained"].get(pr))
        return [strong >= p["n"], bool(vw) and f["price"] <= p["v"] * vw], strong
    if fam == "random":
        return [True], 0
    raise ValueError(fam)


def in_universe(item, u, usage):
    if u == "all":
        return True
    info = usage.get(item, {})
    if u == "usage60":
        return info.get("usage_score", 0) >= 60
    if u == "raidchain":
        return info.get("class") in ("Raid consumable", "Raid supply chain")
    if u == "nolevelling":  # owner: be careful with profession-levelling mats (bursty, fading demand)
        return info.get("levelling") != "main"
    return True


# ------------------------------------------------------------------ one simulation

def exit_reason(fam, ex, p, pos, f, fl, t):
    ref = fl["ref"] or f["price"]
    ret = ref / pos["entry"] - 1
    pos["peak"] = max(pos.get("peak", pos["entry"]), ref)
    if ex.get("trail") and ret > 0.03 and ref <= pos["peak"] * (1 - ex["trail"]):
        return "Trailing stop"
    if fam == "nightowl":
        hr = datetime.fromtimestamp(t, HALIFAX).hour
        if 11 <= hr < 18 and ret >= p["r"]:
            return "Midday sale"
    tg = ex["target"]
    if tg == "vwap":
        if pos.get("vw") and ref >= pos["vw"]:
            return "Back to 7d avg paid"
    elif tg == "refill":
        if fl["usual_q3"] and fl["q24"] is not None and fl["q24"] >= fl["usual_q3"] and ret >= 0.08:
            return "Refilled +8%"
        if ret >= 0.15:
            return "Target +15%"
    elif ret >= tg:
        return "Target"
    if ret <= -ex["stop"]:
        return "Stop"
    if t - pos["t"] >= ex["hold"] * DAY:
        return "Max hold"
    return None


def simulate(fam, p, ex, universe, data, seed=0, usage_tilt=False):
    series, T, F, FL, books, usage = data
    bot = brain.new_bot({"name": "lab"})
    bot["cash"] = START
    log, curve = [], []
    rng = random.Random(seed)
    prev_near = set()
    closed = []
    for t in T:
        feats, flows = F[t], FL[t]
        # exits (fills next snapshot, from measured buying)
        for item in list(bot["pos"]):
            pos = bot["pos"][item]
            f, fl = feats.get(item), flows.get(item)
            if f is None or fl is None:
                continue
            why = pos.get("exit_reason") if pos["selling"] else exit_reason(fam, ex, p, pos, f, fl, t)
            if why:
                before = bot["trades"]
                pnl_before = pos.get("pnl_acc", 0)
                brain.live_sell(bot, item, f, fl, t, why, log)
                if bot["trades"] > before:
                    cost = pos["cost0"]
                    closed.append((pos.get("pnl_acc", 0)) / max(cost, 1))
        if fam == "chain":
            drained = {}
            for k, fk in flows.items():
                qr = fk["q24"] / fk["usual_q3"] if fk["usual_q3"] and fk["q24"] is not None else None
                drained[k] = qr is not None and qr <= 0.85 and fk["bought1"] and fk["bought0"] >= fk["bought1"]
            p["_drained"] = drained
            p.setdefault("_products", {k: [x for x in v.get("top_uses", []) if x] for k, v in usage.items()})
        # entries
        near, cands = set(), []
        for item, f in feats.items():
            if not in_universe(item, universe, usage):
                continue
            fl = flows[item]
            if not base_ok(f, fl):
                continue
            if fam == "chain":
                p["_item"] = item
            checks, strength = own_checks(fam, p, f, fl, t)
            met = sum(checks)
            if met >= len(checks) - 1:
                near.add(item)
            if met == len(checks):
                if usage_tilt:
                    strength = (abs(strength) + 0.01) * (0.5 + usage.get(item, {}).get("usage_score", 0) / 100)
                cands.append((strength, item))
        if fam == "random":
            cands = [(rng.random(), i) for _, i in cands] if rng.random() < 2 / 24 else []
        cands.sort(reverse=True)
        value = lambda: brain.value_of(bot, series, t)
        book = None
        for _, item in cands:
            if len(bot["pos"]) >= brain.MAX_OPEN:
                break
            if item in bot["pos"] or t - bot["cool"].get(item, 0) < DAY:
                continue
            if fam != "random" and item not in prev_near:
                continue  # watch-before-buy
            book = book if book is not None else book_at(books, t)
            if not book.get(item):
                continue
            spent = brain.live_buy(bot, item, feats[item], flows[item], book.get(item), t, fam, log, brain.trader_budget(bot, value()))
            if spent:
                bot["pos"][item]["cost0"] = spent
                bot["pos"][item]["vw"] = flows[item]["vwap7"]
            if fam == "random":
                break
        prev_near = near
        curve.append((t, brain.value_of(bot, series, t)))
    return metrics(curve, closed, bot)


def simulate_basket(p, data):
    """Raid prep holder variant: judged on value only (its selling window, Dec 7-9, is in the future)."""
    series, T, F, FL, books, usage = data
    cands_all = json.load(open("config.json"))["live_raid_prep"]["candidates"]
    bot = brain.new_bot({"name": "basket"})
    bot["cash"] = START
    log, curve, basket, alloc = [], [], None, 0
    for t in T:
        feats, flows = F[t], FL[t]
        if basket is None:
            picks = []
            for item in cands_all:
                f, fl = feats.get(item), flows.get(item)
                if not f or not fl or not base_ok(f, fl):
                    continue
                qr = fl["q24"] / fl["usual_q3"] if fl["usual_q3"] and fl["q24"] is not None else 9
                if qr > 1.05 or (fl["thru0"] or 0) < 0.3:
                    continue
                us = usage.get(item, {}).get("usage_score", 0) / 100
                score = {"thru": fl["thru0"] or 0, "usage": us, "both": (fl["thru0"] or 0) * (0.5 + us)}[p["select"]]
                picks.append((score, item))
            if len(picks) >= 3:
                basket = [i for _, i in sorted(picks, reverse=True)[:p["size"]]]
                alloc = int(START * 0.85 / len(basket))
        if basket:
            book = None
            for item in basket:
                f, fl = feats.get(item), flows.get(item)
                if not f or not fl or not fl["vwap7"] or f["price"] > p["v"] * fl["vwap7"]:
                    continue
                book = book if book is not None else book_at(books, t)
                if book.get(item):
                    have = bot["pos"].get(item, {}).get("cost", 0)
                    brain.live_add(bot, item, f, fl, book.get(item), t, "basket", log, alloc - have)
        curve.append((t, brain.value_of(bot, series, t)))
    m = metrics(curve, [], bot)
    m["basket"] = basket
    return m


def metrics(curve, closed, bot):
    vals = [v for _, v in curve]
    end = vals[-1] if vals else START
    mid = vals[len(vals) // 2] if vals else START
    peak, dd = START, 0.0
    for v in vals:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    wins = [r for r in closed if r > 0]
    losses = [r for r in closed if r <= 0]
    pf = (sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else (99.0 if wins else None)
    return {"ret": round(end / START - 1, 4), "ret_h1": round(mid / START - 1, 4), "ret_h2": round(end / mid - 1, 4),
            "max_dd": round(dd, 4), "trades": len(closed), "win_rate": round(len(wins) / len(closed), 3) if closed else None,
            "avg_trade": round(sum(closed) / len(closed), 4) if closed else None, "profit_factor": round(pf, 2) if pf is not None else None,
            "open_end": len(bot["pos"]), "cash_end_share": round(bot["cash"] / max(end, 1), 3)}


# ------------------------------------------------------------------ grid

EXITS_TRADER = [{"target": tg, "stop": st, "hold": h} for tg in (0.06, 0.10, 0.15) for st in (0.08, 0.15) for h in (2, 4)]


def grid():
    g = []
    for z, conf, dem in itertools.product((-1.5, -2.0, -2.5), (True, False), (0.6, 0.8)):
        for ex in [{"target": "vwap", "stop": st, "hold": h} for st in (0.08, 0.15) for h in (2, 4)] + [{"target": 0.10, "stop": 0.12, "hold": 3}]:
            g.append(("dip", {"z": z, "confirm": conf, "demand": dem}, ex))
    for q, gr, w, v in itertools.product((0.6, 0.7, 0.8), (0.9, 1.0, 1.2), (3, 6, 12), (1.0, 1.05)):
        for ex in ({"target": "refill", "stop": 0.10, "hold": 3}, {"target": 0.10, "stop": 0.10, "hold": 3}, {"target": 0.15, "stop": 0.12, "hold": 4}):
            g.append(("drain", {"q": q, "grow": gr, "wall": w, "v": v}, ex))
    for s, shrink, hold in itertools.product((0.5, 0.6, 0.7), (True, False), (True, False)):
        for ex in [{"target": tg, "stop": st, "hold": h} for tg in (0.08, 0.12) for st in (0.08, 0.12) for h in (3, 5)]:
            g.append(("bottom", {"s": s, "shrink": shrink, "hold": hold}, ex))
    for w, rising, v in itertools.product((1, 2, 4), (True, False), (1.0, 1.05)):
        for ex in ({"target": 0.06, "stop": 0.08, "hold": 2}, {"target": 0.10, "stop": 0.08, "hold": 2}):
            g.append(("wallbreak", {"wall": w, "rising": rising, "v": v}, ex))
    for k, q in itertools.product((1.3, 1.6, 2.0), (1.0, 0.9)):
        for ex in ({"target": 0.08, "stop": 0.10, "hold": 3}, {"target": 0.12, "stop": 0.10, "hold": 3}):
            g.append(("surge", {"k": k, "q": q}, ex))
    for d, q, s in itertools.product((0.15, 0.25, 0.4), (0.8, 1.0), (0.4, 0.6)):
        g.append(("lowsupply", {"d": d, "q": q, "s": s}, {"target": 0.10, "stop": 0.10, "hold": 3}))
    for n in (2, 3):
        for ex in ({"target": 0.10, "stop": 0.10, "hold": 3}, {"target": 0.15, "stop": 0.12, "hold": 4, "trail": 0.06}):
            g.append(("confluence", {"n": n}, ex))
    for n, v in itertools.product((1, 2), (1.0, 1.05)):
        for ex in ({"target": 0.10, "stop": 0.10, "hold": 3}, {"target": 0.15, "stop": 0.12, "hold": 5}):
            g.append(("chain", {"n": n, "v": v}, ex))
    # trailing-stop versions of the core families (let winners run, lock in gains)
    for fam, p in (("dip", {"z": -2.0, "confirm": True, "demand": 0.8}), ("dip", {"z": -1.5, "confirm": False, "demand": 0.6}),
                   ("drain", {"q": 0.8, "grow": 1.0, "wall": 6, "v": 1.0}), ("drain", {"q": 0.7, "grow": 0.9, "wall": 12, "v": 1.05}),
                   ("bottom", {"s": 0.6, "shrink": True, "hold": True}), ("bottom", {"s": 0.7, "shrink": False, "hold": True})):
        for tr, tg in itertools.product((0.04, 0.07, 0.10), (0.20, 0.30)):
            g.append((fam, dict(p), {"target": tg, "stop": 0.10, "hold": 5, "trail": tr}))
    for fx, r in itertools.product((0.97, 0.95, 0.92), (0.04, 0.07)):
        g.append(("nightowl", {"f": fx, "r": r}, {"target": 0.15, "stop": 0.10, "hold": 2}))
    return g


def label(fam, p, ex):
    ps = ", ".join(f"{k}={v}" for k, v in p.items() if not k.startswith("_"))
    tg = ex["target"]
    tg = {"vwap": "back to 7d avg", "refill": "refill+8%/15%"}[tg] if isinstance(tg, str) else f"+{int(round(tg * 100))}%"
    if ex.get("trail"):
        tg += f" or trailing -{int(round(ex['trail'] * 100))}%"
    return f"{fam} [{ps}] exit {tg}, stop -{int(ex['stop'] * 100)}%, max {ex['hold']}d"


def main():
    t0 = time.time()
    data = prepare()
    series, T, F, FL, books, usage = data
    print(f"prepared {len(T)} snapshots in {time.time() - t0:.0f}s", flush=True)
    rows = []
    g = grid()
    universes = ("all", "nolevelling", "usage60", "raidchain")
    total = len(g) * len(universes)
    n = 0
    for fam, p, ex in g:
        for u in universes:
            tilts = (False, True) if fam in ("dip", "drain") and u == "all" else (False,)
            for tilt in tilts:
                m = simulate(fam, dict(p), ex, u, data, usage_tilt=tilt)
                rows.append({"family": fam, "params": p, "exit": ex, "universe": u, "usage_tilt": tilt, "label": label(fam, p, ex), **m})
            n += 1
            if n % 200 == 0:
                print(f"  {n}/{total} ({time.time() - t0:.0f}s)", flush=True)
    rand = []
    for seed in range(20):
        for ex in ({"target": 0.10, "stop": 0.10, "hold": 3},):
            m = simulate("random", {}, ex, "all", data, seed=seed)
            rand.append(m)
            rows.append({"family": "random", "params": {"seed": seed}, "exit": ex, "universe": "all", "usage_tilt": False, "label": f"random seed {seed}", **m})
    baskets = []
    for size, sel, v in itertools.product((4, 6, 8), ("thru", "usage", "both"), (1.0, 1.03)):
        m = simulate_basket({"size": size, "select": sel, "v": v}, data)
        baskets.append({"family": "raidbasket", "params": {"size": size, "select": sel, "v": v}, "label": f"raid basket size={size} pick by {sel} buy<= {v}x avg paid", **m})
    # market drift: average change of every liquid item's 3h median floor over the window
    first, last = T[0], T[-1]
    drift = []
    for k, s in series.items():
        a, b = brain.ref_price(s, first), brain.ref_price(s, last)
        if a and b and F[first].get(k, {}).get("liquid"):
            drift.append(b / a - 1)
    rand_rets = sorted(r["ret"] for r in rand)
    r90 = rand_rets[int(0.9 * (len(rand_rets) - 1))]
    for r in rows:
        r["beats_random90"] = r["ret"] > r90
        r["robust"] = min(r["ret_h1"], r["ret_h2"]) if r["trades"] >= 4 else -1
    traders = [r for r in rows if r["family"] != "random"]
    fam_summary = {}
    for fam in sorted({r["family"] for r in traders}):
        rs = [r for r in traders if r["family"] == fam]
        fam_summary[fam] = {"variants": len(rs), "median_ret": round(statistics.median(r["ret"] for r in rs), 4),
                            "share_profitable": round(sum(r["ret"] > 0 for r in rs) / len(rs), 3),
                            "share_beats_random90": round(sum(r["beats_random90"] for r in rs) / len(rs), 3),
                            "best": max(rs, key=lambda r: (r["robust"], r["ret"]))["label"]}
    sens = {}
    for fam in fam_summary:
        rs = [r for r in traders if r["family"] == fam]
        for key in list(rs[0]["params"].keys()) + ["universe", "usage_tilt", "exit"]:
            buckets = {}
            for r in rs:
                v = json.dumps(r["exit"] if key == "exit" else r.get(key, r["params"].get(key)), sort_keys=True)
                buckets.setdefault(v, []).append(r["ret"])
            sens.setdefault(fam, {})[key] = {k: round(statistics.median(v), 4) for k, v in buckets.items()}
    uni = {}
    for u in universes:
        rs = [r for r in traders if r["universe"] == u]
        uni[u] = {"median_ret": round(statistics.median(r["ret"] for r in rs), 4), "share_profitable": round(sum(r["ret"] > 0 for r in rs) / len(rs), 3)}
    top = sorted([r for r in traders if r["trades"] >= 4], key=lambda r: (r["robust"], r["ret"]), reverse=True)[:30]
    result = {"generated": brain.iso(int(time.time())), "window": [brain.iso(first), brain.iso(last)], "snapshots": len(T),
              "simulations": len(rows) + len(baskets), "start_gold": START / 10000,
              "market_drift": {"median": round(statistics.median(drift), 4), "mean": round(sum(drift) / len(drift), 4), "items": len(drift)},
              "random": {"median": rand_rets[len(rand_rets) // 2], "p90": r90, "min": rand_rets[0], "max": rand_rets[-1]},
              "families": fam_summary, "universes": uni, "sensitivity": sens, "top": top,
              "baskets": sorted(baskets, key=lambda r: -r["ret"]),
              "caveats": ["Only ~3.5 days of tradeable history (features need 2 days of warm-up); results are noisy and can overfit.",
                          "The whole market drifted up during raid prep, which flatters every buying strategy.",
                          "Raid baskets can't be judged until their Dec 7-9 selling window; shown at current value."]}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "results.json"), "w") as fh:
        json.dump(result, fh, indent=1)
    keys = ["family", "label", "universe", "usage_tilt", "ret", "ret_h1", "ret_h2", "robust", "max_dd", "trades", "win_rate", "avg_trade", "profit_factor", "beats_random90", "open_end", "cash_end_share"]
    with open(os.path.join(OUT, "strategies.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(keys + ["params", "exit"])
        for r in sorted(rows, key=lambda r: -r["robust"]):
            w.writerow([r.get(k) for k in keys] + [json.dumps(r["params"]), json.dumps(r["exit"])])
    print(f"done: {len(rows) + len(baskets)} simulations in {time.time() - t0:.0f}s")
    print("drift", result["market_drift"], "random", result["random"])
    for fam, v in fam_summary.items():
        print(fam, v)
    print("universes", uni)
    for r in top[:12]:
        print(f"{r['ret']:+.1%} h1 {r['ret_h1']:+.1%} h2 {r['ret_h2']:+.1%} dd {r['max_dd']:.1%} n={r['trades']} win={r['win_rate']} pf={r['profit_factor']} | {r['universe']}{' tilt' if r['usage_tilt'] else ''} | {r['label']}")
    for b in result["baskets"][:5]:
        print("basket", b["ret"], b["label"], b.get("basket"))


if __name__ == "__main__":
    main()
