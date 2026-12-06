"""Signal scoring and paper-trading bots. Standard library only.

collect.py calls run() after each new snapshot. It replays every snapshot it hasn't
processed yet, so it also catches up after missed runs.

    python brain.py            process new snapshots
    python brain.py --rebuild  wipe data/brain and replay all history from the start

What it does for every snapshot:
  1. Labels each liquid item with the dashboard's market state (Squeeze, Sellers backing
     off, Undercut race, Sellers chasing price, Steady), using the same rules as index.html.
  2. When an item ENTERS one of the four named states, logs a prediction (Squeeze and
     Sellers backing off predict price up; Undercut race and Sellers chasing price predict
     price down) and scores it 24h and 72h later.
  3. Runs a few paper-trading bots with fake gold against the real snapshot prices.

Holdings are valued at the median lowest buyout of the last 3 hours (so one buyout spike
doesn't swing a bot's value). All money is in copper. Bots pay the 5% auction house cut on every sale, buy at the
lowest buyout plus 2% slippage, can buy at most 10% of the units listed, and can sell at
most a quarter of the units bought in that hour (at least 1), so thin items sell slowly.
"""
import bisect
import csv
import glob
import json
import os
import random
import shutil
import statistics
import sys
from datetime import datetime, timezone

DATA = "data"
OUT = os.path.join(DATA, "brain")
LIVE = os.path.join(DATA, "live")   # live bots: never wiped by --rebuild, only trade on snapshots after they were created
HOUR, DAY = 3600, 86400
START_CASH = 1_000_000          # 100g per bot
POSITION = 200_000              # 20g per trade
MAX_OPEN = 6
CUT = 0.05
SLIP = 1.02
MIN_PRICE = 1000                # 10s: ignore copper junk
MIN_SOLD24 = 50
MOVE = 0.02                     # a prediction needs a >2% move to count as a hit

STATES_UP = {"Squeeze", "Sellers backing off"}
STATES_DOWN = {"Undercut race", "Sellers chasing price"}

BOTS = [
    {"name": "Squeeze rider", "desc": "Buys when an item enters a Squeeze (units listed down 10%+, price holding). Sells at +15%, at -10%, if an undercut race starts, or after 3 days."},
    {"name": "Drain & refill", "desc": "Buys when buyers take at least as much as sellers post over 24h and listings are 20%+ below their usual level, without paying over 5% above the 7-day typical price. Sells once listings refill and it is up 8%, at -10%, or after 3 days."},
    {"name": "Dip buyer", "desc": "Buys when the price is 15%+ under its 7-day typical price while buying is still normal. Sells back at the typical price, at -12%, or after 3 days."},
    {"name": "Raid prep", "desc": "Buys a fixed basket of raid consumables early, then sells it in the days before the event (config.json bot_events)."},
    {"name": "Coin flip", "desc": "Control group: buys a random liquid item about twice a day and sells it 2 days later. The other bots need to beat this to show skill."},
]


def ts(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def money(c):
    c = int(round(c))
    neg = c < 0
    c = abs(c)
    g, s, cc = c // 10000, (c // 100) % 100, c % 100
    out = (f"{g}g " if g else "") + (f"{s}s " if s or g else "") + (f"{cc}c" if not g else "")
    return ("-" if neg else "") + out.strip()


class Series:
    def __init__(self, rows):
        rows.sort()
        self.t = [r[0] for r in rows]
        self.p = [r[1] for r in rows]
        self.q = [r[2] for r in rows]
        self.s = [r[3] for r in rows]
        self.n = [r[4] for r in rows]
        self.low = [r[5] for r in rows]      # lowest buyout (what a seller has to undercut)
        self.posted = [r[6] for r in rows]   # exact new units posted (None when not recorded)
        self.wall = [r[7] for r in rows]     # units within 5% of the lowest price

    def rng(self, a, b):
        """Indexes of rows with a < t <= b."""
        return range(bisect.bisect_right(self.t, a), bisect.bisect_right(self.t, b))

    def at(self, t):
        i = bisect.bisect_right(self.t, t) - 1
        return i if i >= 0 and t - self.t[i] < 30 * 60 else None

    def last(self, t):
        i = bisect.bisect_right(self.t, t) - 1
        return i if i >= 0 else None

    def avg(self, a, b, arr):
        v = [arr[k] for k in self.rng(a, b) if arr[k] is not None]
        return sum(v) / len(v) if v else None

    def med(self, a, b, arr):
        v = [arr[k] for k in self.rng(a, b) if arr[k] is not None]
        return statistics.median(v) if v else None


def load():
    # Owner: don't change the bots. Auto-tracked items (data/background_auto.json, added 1 Dec for fuller
    # metrics on the dashboard and Squeeze watch) stay out of the bots' and lab's universe.
    try:
        auto = set(json.load(open(os.path.join(DATA, "background_auto.json"))).get("items", {}))
    except Exception:
        auto = set()
    by = {}
    for f in sorted(glob.glob(os.path.join(DATA, "prices", "*.csv")) + glob.glob(os.path.join(DATA, "prices-bg", "*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["item"] in auto:
                    continue
                try:
                    t = ts(r["ts"])
                except Exception:
                    continue
                # price = depth floor (cheapest price with >= 5 units / 2% of units behind it) when
                # recorded, else the lowest buyout: one odd cheap listing can't fake a move.
                fl = r.get("floor") or r.get("min")
                p = int(fl) if fl else None
                num = lambda k: int(r[k]) if r.get(k) not in (None, "") else None
                by.setdefault(r["item"], {})[t] = (p, int(r.get("qty") or 0), int(r.get("est_sold") or 0), int(r.get("listings") or 0),
                                                   num("min"), num("posted"), num("wall5"))
    series = {k: Series([(t,) + v for t, v in d.items()]) for k, d in by.items()}
    times = sorted({t for s in series.values() for t in s.t})
    return series, times


def features(s, t):
    """Market state and supply/demand numbers for one item at snapshot t, or None."""
    i = s.at(t)
    if i is None or s.p[i] is None or s.t[0] > t - 2 * DAY + HOUR:
        return None
    q24 = s.avg(t - DAY, t, s.q)
    ch = lambda d, arr: (lambda cur, old: cur / old - 1 if cur is not None and old else None)(s.avg(t - DAY, t, arr), s.avg(t - (d + 1) * DAY, t - d * DAY, arr))
    v1, v3, p1, p3 = ch(1, s.q), ch(3, s.q), ch(1, s.p), ch(3, s.p)
    sv = v3 if v3 is not None else v1
    pv = p3 if p3 is not None else p1
    state = "Steady"
    if sv is not None and pv is not None:
        if sv <= -0.10 and pv >= -0.03:
            state = "Squeeze"
        elif sv <= -0.10:
            state = "Sellers backing off"
        elif sv >= 0.10 and pv <= -0.03:
            state = "Undercut race"
        elif sv >= 0.10:
            state = "Sellers chasing price"
    idx = list(s.rng(t - DAY, t))
    sold24 = sum(s.s[k] for k in idx)
    posted24 = sum(max(s.q[k] - s.q[k - 1] + s.s[k], 0) for k in idx if k > 0)
    usual_q = s.med(t - 4 * DAY, t - DAY, s.q)
    old_sold = [s.s[k] for k in s.rng(t - 4 * DAY, t - DAY)]
    sold_day_before = sum(old_sold) / (len(old_sold) / 24) if old_sold else None
    usual_n = s.med(t - 4 * DAY, t - DAY, s.n)
    return {"i": i, "price": s.p[i], "qty": s.q[i], "sold_hr": s.s[i], "state": state,
            "q24": q24, "usual_q": usual_q, "sold24": sold24, "posted24": posted24,
            "sold_day_before": sold_day_before, "p7": s.med(t - 7 * DAY, t, s.p),
            "liquid": s.p[i] >= MIN_PRICE and sold24 >= MIN_SOLD24 and (usual_n or s.n[i]) >= 5}


def ref_price(s, t):
    """Median lowest price over the 3 hours ending at t (smooths single-snapshot blips)."""
    return s.med(t - 3 * HOUR, t, s.p)


# ---------------- bots ----------------

def new_bot(b):
    return {"name": b["name"], "cash": START_CASH, "pos": {}, "realized": 0, "wins": 0, "losses": 0,
            "trades": 0, "cool": {}, "done_events": []}


def value_of(bot, series, t):
    v = bot["cash"]
    for item, p in bot["pos"].items():
        s = series.get(item)
        price = (ref_price(s, t) if s else None) or p["cost"] / max(p["qty"], 1)
        v += p["qty"] * price * (1 - CUT)
    return v


def buy(bot, item, f, t, reason, log, budget=POSITION, max_open=MAX_OPEN):
    if item in bot["pos"] or len(bot["pos"]) >= max_open:
        return
    price = f["price"] * SLIP
    qty = int(min(budget, bot["cash"]) // price)
    qty = min(qty, max(int(f["qty"] * 0.10), 0))
    if qty < 1:
        return
    cost = int(qty * price)
    bot["cash"] -= cost
    bot["pos"][item] = {"qty": qty, "cost": cost, "t": t, "entry": int(price), "reason": reason, "selling": False}
    log.append([iso(t), bot["name"], "buy", item, qty, int(price), cost, reason, ""])


def sell(bot, item, f, t, reason, log, force=False):
    p = bot["pos"][item]
    p["selling"] = True
    p.setdefault("exit_reason", reason)
    cap = p["qty"] if force else max(1, int(f["sold_hr"] * 0.25))
    qty = min(p["qty"], cap)
    proceeds = int(qty * f["price"] * (1 - CUT))
    cost_part = int(p["cost"] * qty / p["qty"])
    pnl = proceeds - cost_part
    bot["cash"] += proceeds
    bot["realized"] += pnl
    p["qty"] -= qty
    p["cost"] -= cost_part
    log.append([iso(t), bot["name"], "sell", item, qty, f["price"], proceeds, p["exit_reason"], pnl])
    if p["qty"] <= 0:
        total = p.get("pnl_acc", 0) + pnl
        bot["trades"] += 1
        bot["wins" if total > 0 else "losses"] += 1
        bot["cool"][item] = t
        del bot["pos"][item]
    else:
        p["pnl_acc"] = p.get("pnl_acc", 0) + pnl


def manage_exits(bot, feats, t, log, rule):
    for item in list(bot["pos"]):
        p = bot["pos"][item]
        f = feats.get(item)
        if f is None:
            continue
        if p["selling"]:
            sell(bot, item, f, t, p.get("exit_reason", ""), log)
            continue
        why = rule(p, f, t)
        if why:
            sell(bot, item, f, t, why, log)


def cooled(bot, item, t):
    return t - bot["cool"].get(item, 0) >= DAY


def step_bots(bots, feats, entered, series, t, events, log):
    liquid = {k: f for k, f in feats.items() if f["liquid"]}

    # Squeeze rider
    b = bots["Squeeze rider"]
    def r1(p, f, t):
        ret = f["price"] / p["entry"] - 1
        if ret >= 0.15: return "Target +15%"
        if ret <= -0.10: return "Stop -10%"
        if f["state"] == "Undercut race": return "Undercut race started"
        if t - p["t"] >= 3 * DAY: return "Held 3 days"
    manage_exits(b, feats, t, log, r1)
    for item, st in entered.items():
        if st == "Squeeze" and item in liquid and cooled(b, item, t):
            buy(b, item, liquid[item], t, "Entered Squeeze", log)

    # Drain & refill
    b = bots["Drain & refill"]
    def r2(p, f, t):
        ret = f["price"] / p["entry"] - 1
        if f["usual_q"] and f["qty"] >= f["usual_q"] and ret >= 0.08: return "Refilled, +8%"
        if ret <= -0.10: return "Stop -10%"
        if t - p["t"] >= 3 * DAY: return "Held 3 days"
    manage_exits(b, feats, t, log, r2)
    for item, f in sorted(liquid.items(), key=lambda kv: -(kv[1]["sold24"] / max(kv[1]["posted24"], 1))):
        if (f["posted24"] > 0 and f["sold24"] >= f["posted24"] and f["usual_q"] and f["q24"] is not None
                and f["q24"] <= 0.8 * f["usual_q"] and f["p7"] and f["price"] <= 1.05 * f["p7"] and cooled(b, item, t)):
            buy(b, item, f, t, "Buyers >= sellers, listings 20%+ under usual", log)

    # Dip buyer
    b = bots["Dip buyer"]
    def r3(p, f, t):
        ret = f["price"] / p["entry"] - 1
        if f["price"] >= p.get("target", 1 << 60): return "Back to typical price"
        if ret <= -0.12: return "Stop -12%"
        if t - p["t"] >= 3 * DAY: return "Held 3 days"
    manage_exits(b, feats, t, log, r3)
    for item, f in sorted(liquid.items(), key=lambda kv: kv[1]["price"] / (kv[1]["p7"] or 1)):
        if (f["p7"] and f["price"] <= 0.85 * f["p7"] and f["sold_day_before"]
                and f["sold24"] >= 0.8 * f["sold_day_before"] and cooled(b, item, t)):
            buy(b, item, f, t, "15%+ under 7-day typical price", log)
            if item in b["pos"]:
                b["pos"][item]["target"] = int(f["p7"])

    # Raid prep (event basket)
    b = bots["Raid prep"]
    for ev in events:
        name = ev["name"]
        buy_from, sell_from, sell_until = ts(ev["buy_from"]), ts(ev["sell_from"]), ts(ev["sell_until"])
        tag = "buy:" + name
        if tag not in b["done_events"] and buy_from <= t < sell_from:
            basket = [n for n in ev["basket"] if n in feats]
            if len(basket) >= max(1, len(ev["basket"]) // 2):
                per = int(b["cash"] * 0.9 / len(basket))
                for n in basket:
                    buy(b, n, feats[n], t, "Raid prep basket: " + name, log, budget=per, max_open=99)
                b["done_events"].append(tag)
        if sell_from <= t:
            for item in list(b["pos"]):
                if item in ev["basket"] and item in feats:
                    sell(b, item, feats[item], t, "Selling into " + name, log, force=t >= sell_until)

    # Coin flip (control)
    b = bots["Coin flip"]
    manage_exits(b, feats, t, log, lambda p, f, t: "Held 2 days" if t - p["t"] >= 2 * DAY else None)
    rng = random.Random(t)
    if liquid and rng.random() < 2 / 24:
        item = rng.choice(sorted(liquid))
        if cooled(b, item, t):
            buy(b, item, liquid[item], t, "Random pick", log)


# ---------------- live bots ----------------
# Live bots follow the owner's liquidity rules (CLAUDE.md -> "Bot liquidity rules"):
#   buys walk that snapshot's real order book (data/ladders), at most 10% of the units within 5%
#   of the floor and at most 5% of the units bought per day; sells go at the current lowest buyout
#   minus 1c, at most a quarter of the units buyers took that hour (zero buyers = zero fills).
# House rules: traders keep >= 20% cash, <= 30% of their value in one item, and every position has a
# max hold; the holder (raid prep) spreads over a basket and must be out by its sell-by date.
LIVE_BUY_SHARE = 0.10      # of units within 5% of the floor
LIVE_DAILY_SHARE = 0.05    # of units bought per day
LIVE_SELL_SHARE = 0.25     # of units bought that hour
TRADER_MAX_ITEM = 0.30
TRADER_MIN_CASH = 0.20


def ladder_at(t):
    d = datetime.fromtimestamp(t, timezone.utc)
    path = os.path.join(DATA, "ladders", d.strftime("%Y-%m"), d.strftime("%Y-%m-%dT%H-%M-%SZ") + ".json.gz")
    if not os.path.exists(path):
        return {}
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh).get("items", {})


def posted_at(s, k):
    if k <= 0:
        return 0
    if s.posted[k] is not None:
        return s.posted[k]
    return max(s.q[k] - s.q[k - 1] + s.s[k], 0)


def flow(s, t):
    """Supply/demand numbers used by the live strategies."""
    out = {}
    for d in (0, 1, 2):  # day windows: 0 = last 24h, 1 = the 24h before, ...
        idx = list(s.rng(t - (d + 1) * DAY, t - d * DAY))
        b = sum(s.s[k] for k in idx)
        p = sum(posted_at(s, k) for k in idx)
        out[f"thru{d}"] = b / p if p else None
        out[f"bought{d}"] = b
    idx7 = list(s.rng(t - 7 * DAY, t))
    pv = sum((s.low[k] or 0) * s.s[k] for k in idx7 if s.low[k])
    sv = sum(s.s[k] for k in idx7 if s.low[k])
    out["vwap7"] = pv / sv if sv else None

    def z_at(tt):
        vals = [s.p[k] for k in s.rng(tt - 7 * DAY, tt) if s.p[k] is not None]
        last3 = [s.p[k] for k in s.rng(tt - 3 * HOUR, tt) if s.p[k] is not None]
        if len(vals) < 24 or not last3:
            return None
        md = statistics.median(vals)
        # MAD floored at 2% of the median: a price that barely moves can't turn a 3% wiggle into "-30 sigma"
        mad = max(statistics.median(abs(v - md) for v in vals), 0.02 * md)
        return (statistics.median(last3) - md) / (1.4826 * mad) if mad else None
    out["z"], out["z_prev"] = z_at(t), z_at(t - HOUR)
    i = s.at(t)
    bought_h = out["bought0"] / 24
    out["wall_clear_h"] = s.wall[i] / bought_h if i is not None and s.wall[i] is not None and bought_h > 0 else None
    out["dos"] = s.q[i] / out["bought0"] if i is not None and out["bought0"] else None
    out["floor24"] = s.med(t - DAY, t, s.p)
    out["ref"] = s.med(t - 3 * HOUR, t, s.p)   # 3h median floor: exits and asks use this, not one snapshot
    out["floor_prev24"] = s.med(t - 2 * DAY, t - DAY, s.p)
    out["q24"] = s.avg(t - DAY, t, s.q)
    out["q_prev24"] = s.avg(t - 2 * DAY, t - DAY, s.q)
    out["low"] = s.low[i] if i is not None else None
    out["usual_q3"] = s.med(t - 4 * DAY, t - DAY, s.q)
    return out


def live_value(bot, series, t):
    return value_of(bot, series, t)


def live_buy(bot, item, f, fl, book, t, reason, log, budget):
    """Buy up to `budget` copper of `item`, walking the real order book."""
    if item in bot["pos"] or not book or budget <= 0:
        return 0
    levels = book.get("ladder") or []
    if not levels:
        return 0
    lo = levels[0][0]
    near = sum(q for p, q, _ in levels if p <= lo * 1.05)
    cap_units = int(min(near * LIVE_BUY_SHARE, fl["bought0"] * LIVE_DAILY_SHARE))
    units = cost = 0
    for p, q, _ in levels:
        if p > lo * 1.05:  # never chase up the book: only the levels within 5% of the floor
            break
        take = min(q, cap_units - units)
        if take <= 0:
            break
        afford = int((min(budget, bot["cash"]) - cost) // p)
        take = min(take, afford)
        if take <= 0:
            break
        units += take
        cost += take * p
    if units < 1:
        return 0
    bot["cash"] -= cost
    bot["pos"][item] = {"qty": units, "cost": cost, "t": t, "entry": int(cost / units), "reason": reason, "selling": False, "start_qty": units}
    log.append([iso(t), bot["name"], "buy", item, units, int(cost / units), cost, reason, ""])
    return cost


def live_add(bot, item, f, fl, book, t, reason, log, budget):
    """Add to an existing holding (raid prep builds its basket over several hours)."""
    if item not in bot["pos"]:
        return live_buy(bot, item, f, fl, book, t, reason, log, budget)
    p = bot["pos"][item]
    tmp = {"name": bot["name"], "cash": bot["cash"], "pos": {}}
    spent = live_buy(tmp, item, f, fl, book, t, reason, log, budget)
    if spent:
        q = tmp["pos"][item]["qty"]
        bot["cash"] = tmp["cash"]
        p["qty"] += q
        p["cost"] += spent
        p["start_qty"] = p.get("start_qty", 0) + q
        p["entry"] = int(p["cost"] / p["qty"])
    return spent


def live_sell(bot, item, f, fl, t, reason, log, max_units=None, share=LIVE_SELL_SHARE):
    """Sell like a real auction: list 1c under the depth floor, fill during the NEXT hour.

    A new (or undercut) listing never fills in the hour it is posted, so a one-snapshot price
    spike can't be sold into. If our ask is still at or under the cheapest listing an hour later,
    up to a quarter of what buyers took that hour fills at our ask; if someone undercut us, we
    re-list 1c under them and wait again.
    """
    p = bot["pos"][item]
    p["selling"] = True
    p.setdefault("exit_reason", reason)
    # list 1c under the depth floor (the main pile), not under a lone odd listing: buyers take the
    # odd cheap units first, so undercutting them would just give gold away
    low = max(f["price"], int(0.97 * fl["ref"])) if fl.get("ref") else f["price"]
    ask = p.get("ask")
    if ask is None or ask > low:
        p["ask"] = max(1, low - 1)
        return 0
    price = ask
    cap = int(f["sold_hr"] * share)
    if max_units is not None:
        cap = min(cap, max_units)
    qty = min(p["qty"], cap)
    if qty < 1:
        return 0
    proceeds = int(qty * price * (1 - CUT))
    cost_part = int(p["cost"] * qty / p["qty"])
    pnl = proceeds - cost_part
    bot["cash"] += proceeds
    bot["realized"] += pnl
    p["qty"] -= qty
    p["cost"] -= cost_part
    p["pnl_acc"] = p.get("pnl_acc", 0) + pnl
    p["sold_units"] = p.get("sold_units", 0) + qty
    p["proceeds"] = p.get("proceeds", 0) + proceeds
    log.append([iso(t), bot["name"], "sell", item, qty, price, proceeds, p["exit_reason"], pnl])
    if p["qty"] <= 0:
        bot["trades"] += 1
        bot["wins" if p["pnl_acc"] > 0 else "losses"] += 1
        bot["cool"][item] = t
        bot.setdefault("closed_log", []).append({
            "bot": bot["name"], "strategy": p.get("strategy", bot.get("strategy")), "item": item,
            "entry_ts": iso(p["t"]), "exit_ts": iso(t), "hold_h": round((t - p["t"]) / HOUR, 1),
            "units": p["sold_units"], "cost": p["proceeds"] - p["pnl_acc"], "proceeds": p["proceeds"], "pnl": p["pnl_acc"],
            "ret": round(p["pnl_acc"] / max(p["proceeds"] - p["pnl_acc"], 1), 4), "exit_reason": p["exit_reason"],
            "entry_reason": p["reason"], **{"f_" + k: v for k, v in (p.get("setup") or {}).items()}})
        del bot["pos"][item]
    return qty


def trader_budget(bot, value):
    """Gold a trader may put into one new position under the house rules."""
    locked = value - bot["cash"]
    free = bot["cash"] - TRADER_MIN_CASH * value
    return max(0, min(free, TRADER_MAX_ITEM * value, value - locked))


def trader_exits(bot, feats, flows, t, log, rule):
    for item in list(bot["pos"]):
        p, f, fl = bot["pos"][item], feats.get(item), flows.get(item)
        if f is None or fl is None:
            continue
        if p["selling"]:
            live_sell(bot, item, f, fl, t, p.get("exit_reason", ""), log)
            continue
        why = rule(p, f, fl, t)
        if why:
            live_sell(bot, item, f, fl, t, why, log)


def checks_for(strategy, item, f, fl, ev):
    """The checklist for one strategy: [(label, passed, value shown)]. A setup = every check passes."""
    pct = lambda v: "–" if v is None else f"{v * 100:.0f}%"
    gm = lambda c: money(c) if c else "–"
    num = lambda v, fmt: "–" if v is None else fmt.format(v)
    qr = fl["q24"] / fl["usual_q3"] if fl["usual_q3"] and fl["q24"] is not None else None
    spike_ok = bool(fl["floor24"]) and f["price"] <= 1.15 * fl["floor24"] and (fl["z"] is None or fl["z"] <= 1.5)
    under_vwap = bool(fl["vwap7"]) and f["price"] <= fl["vwap7"]
    vtxt = f"{gm(f['price'])} vs {gm(fl['vwap7'])}"
    base = [
        ("Liquid: 10s+, 50+ bought a day, 5+ listings", bool(f["liquid"] and fl["bought0"] >= MIN_SOLD24), f"{fl['bought0']:,} bought/24h"),
        ("Not piled up: 3 days of supply or less", fl["dos"] is None or fl["dos"] <= 3, num(fl["dos"], "{:.1f} days")),
        ("Not spiking: floor within 15% of its 24h median, z at most +1.5", spike_ok, num(fl["z"], "z {:+.1f}")),
    ]
    if strategy == "drain_refill":
        own = [("Listings 20%+ under usual", qr is not None and qr <= 0.8, pct(qr)),
               ("Buying at least as strong as the day before", bool(fl["bought1"]) and fl["bought0"] >= fl["bought1"], f"{fl['bought0']:,} vs {fl['bought1']:,}"),
               ("Cheap wall clears in under 6h", fl["wall_clear_h"] is not None and fl["wall_clear_h"] < 6, num(fl["wall_clear_h"], "{:.1f} h")),
               ("Price at or under the 7-day average paid", under_vwap, vtxt)]
    elif strategy == "dip_buyer":
        prior = (fl["bought1"] + fl["bought2"]) / 2
        own = [("Unusually cheap now (z -2 or lower)", fl["z"] is not None and fl["z"] <= -2, num(fl["z"], "z {:+.1f}")),
               ("Still unusually cheap an hour later", fl["z_prev"] is not None and fl["z_prev"] <= -2, num(fl["z_prev"], "z {:+.1f}")),
               ("Buying at 80%+ of normal (not a demand collapse)", bool(prior) and fl["bought0"] >= 0.8 * prior, pct(fl["bought0"] / prior if prior else None))]
    elif strategy == "bottom_catcher":
        th = [fl["thru2"], fl["thru1"], fl["thru0"]]
        okth = None not in th
        own = [("Was an undercut race: sell-through 60% or less two days ago", okth and th[0] <= 0.6, pct(th[0])),
               ("Sell-through rising two days in a row", okth and th[0] < th[1] < th[2], " > ".join(pct(x) for x in th)),
               ("Listings shrinking vs the day before", fl["q24"] is not None and bool(fl["q_prev24"]) and fl["q24"] < fl["q_prev24"],
                "–" if fl["q24"] is None or not fl["q_prev24"] else pct(fl["q24"] / fl["q_prev24"] - 1)),
               ("Price stopped falling: floor at or above the day before", bool(fl["floor24"]) and bool(fl["floor_prev24"]) and fl["floor24"] >= fl["floor_prev24"],
                f"{gm(fl['floor24'])} vs {gm(fl['floor_prev24'])}")]
    elif strategy == "raid_prep":
        own = [("On the raid consumables list", item in ev.get("candidates", []), ""),
               ("Sellers not piling up: listings at most 5% over usual", qr is not None and qr <= 1.05, pct(qr)),
               ("Sell-through 30%+", (fl["thru0"] or 0) >= 0.3, pct(fl["thru0"])),
               ("Price at or under the 7-day average paid", under_vwap, vtxt)]
    else:
        own = []
    return base + own


def strength_of(strategy, fl):
    """How strong a full setup is, for ranking (bigger = stronger)."""
    if strategy == "drain_refill":
        return 1 - (fl["q24"] / fl["usual_q3"]) if fl["usual_q3"] and fl["q24"] is not None else 0
    if strategy == "dip_buyer":
        return -(fl["z"] or 0)
    if strategy == "bottom_catcher":
        return (fl["thru0"] or 0) - (fl["thru2"] or 0)
    return fl["thru0"] or 0


def setup_features(f, fl):
    """Numbers saved with every setup and position, so similar setups can be graded later."""
    r = lambda v, d=3: None if v is None else round(v, d)
    return {"floor": f["price"], "z": r(fl["z"], 2), "z_prev": r(fl["z_prev"], 2),
            "listed_vs_usual": r(fl["q24"] / fl["usual_q3"]) if fl["usual_q3"] and fl["q24"] is not None else None,
            "thru0": r(fl["thru0"]), "thru1": r(fl["thru1"]), "thru2": r(fl["thru2"]),
            "wall_clear_h": r(fl["wall_clear_h"], 1), "days_supply": r(fl["dos"], 2),
            "price_vs_vwap7": r(f["price"] / fl["vwap7"]) if fl["vwap7"] else None, "bought24": fl["bought0"]}


SETUP_STRATEGIES = ["raid_prep", "drain_refill", "dip_buyer", "bottom_catcher"]


def scan_setups(feats, flows, cfg):
    ev = cfg.get("live_raid_prep", {})
    out = {}
    for strat in SETUP_STRATEGIES:
        res = {}
        for item, fl in flows.items():
            if strat == "raid_prep" and item not in ev.get("candidates", []):
                continue
            ch = checks_for(strat, item, feats[item], fl, ev)
            met = sum(1 for _, ok, _ in ch if ok)
            res[item] = {"checks": ch, "met": met, "total": len(ch), "full": met == len(ch), "strength": strength_of(strat, fl)}
        out[strat] = res
    return out


def update_watch(bot, strat, setups, t, events, cfg):
    """Each bot keeps its own watchlist. An item goes on it when it is within one check of a setup
    (raid prep: its basket candidates), and comes off after 6 snapshots in a row more than one check
    away. A bot only buys items that were already on its watchlist BEFORE this snapshot."""
    w = bot.setdefault("watch", {})
    res = setups.get(strat, {})
    basket = set(bot.get("basket") or []) if strat == "raid_prep" else None
    # an item is "interesting" when the 3 shared checks (liquid, not piled up, not spiking) pass and
    # at most one of the strategy's own checks fails; only the 15 closest are added at a time
    def is_near(v):
        return all(c[1] for c in v["checks"][:3]) and v["met"] >= v["total"] - 1
    ranked = sorted((item for item, v in res.items() if is_near(v)), key=lambda i: (-res[i]["met"], -res[i]["strength"]))
    room = max(0, 15 - len(w))
    addable = set([i for i in ranked if i not in w][:room])
    for item, v in res.items():
        near = is_near(v)
        if basket is not None:
            near = near or item in basket
        missing = [c[0] for c in v["checks"] if not c[1]]
        if item in w:
            e = w[item]
            e.update({"met": v["met"], "total": v["total"], "missing": missing, "last": t, "ready": v["full"]})
            e["best"] = max(e.get("best", 0), v["met"])
            e["away"] = 0 if near else e.get("away", 0) + 1
            if e["away"] >= 6 and item not in bot["pos"]:
                events.append([iso(t), bot["name"], item, "dropped", v["met"], v["total"], "; ".join(missing)])
                del w[item]
        elif near and (item in addable or (basket is not None and item in basket)):
            w[item] = {"since": t, "met": v["met"], "total": v["total"], "best": v["met"], "missing": missing, "last": t, "ready": v["full"], "away": 0}
            events.append([iso(t), bot["name"], item, "added", v["met"], v["total"], "; ".join(missing)])
    for item in list(w):  # items that left the scan entirely (no data this hour)
        if item not in res and item not in bot["pos"] and t - w[item]["last"] >= 6 * HOUR:
            events.append([iso(t), bot["name"], item, "dropped", w[item]["met"], w[item]["total"], "no data"])
            del w[item]


def watched_before(bot, item, t):
    e = bot.get("watch", {}).get(item)
    return e is not None and e["since"] < t


def take_best(bot, strat, setups, feats, flows, books, t, log, value, reason):
    """Only full setups, strongest first, within the house rules (cash reserve, per-item cap, max open).
    No limit on how many per snapshot, but no setup = no trade: a bot never has to spend."""
    cands = sorted(((-v["strength"], item) for item, v in setups[strat].items()
                    if v["full"] and watched_before(bot, item, t) and item not in bot["pos"] and t - bot["cool"].get(item, 0) >= DAY and books.get(item)),)
    for _, item in cands:
        if len(bot["pos"]) >= MAX_OPEN:
            return
        spent = live_buy(bot, item, feats[item], flows[item], books.get(item), t, reason, log, trader_budget(bot, value()))
        if spent:
            bot["pos"][item]["setup"] = setup_features(feats[item], flows[item])
            bot["pos"][item]["strategy"] = strat


def strat_drain_refill(bot, feats, flows, books, setups, t, log, value):
    def exit_rule(p, f, fl, t):
        ret = (fl["ref"] or f["price"]) / p["entry"] - 1
        if fl["usual_q3"] and fl["q24"] is not None and fl["q24"] >= fl["usual_q3"] and ret >= 0.08: return "Listings refilled, +8%"
        if ret >= 0.15: return "Target +15%"
        if ret <= -0.10: return "Stop -10%"
        if t - p["t"] >= 3 * DAY: return "Held 3 days"
    trader_exits(bot, feats, flows, t, log, exit_rule)
    take_best(bot, "drain_refill", setups, feats, flows, books, t, log, value, "Drain & refill setup: every check passed")


def strat_dip_buyer(bot, feats, flows, books, setups, t, log, value):
    def exit_rule(p, f, fl, t):
        ret = (fl["ref"] or f["price"]) / p["entry"] - 1
        if (fl["ref"] or f["price"]) >= p.get("target", 1 << 60): return "Back to 7-day avg price paid"
        if ret <= -0.12: return "Stop -12%"
        if t - p["t"] >= 3 * DAY: return "Held 3 days"
    trader_exits(bot, feats, flows, t, log, exit_rule)
    before = set(bot["pos"])
    take_best(bot, "dip_buyer", setups, feats, flows, books, t, log, value, "Dip setup: every check passed")
    for item in set(bot["pos"]) - before:
        if flows[item]["vwap7"]:
            bot["pos"][item]["target"] = int(flows[item]["vwap7"])


def strat_bottom_catcher(bot, feats, flows, books, setups, t, log, value):
    def exit_rule(p, f, fl, t):
        ret = (fl["ref"] or f["price"]) / p["entry"] - 1
        if ret >= 0.10: return "Target +10%"
        if ret <= -0.10: return "Stop -10%"
        if t - p["t"] >= 4 * DAY: return "Held 4 days"
    trader_exits(bot, feats, flows, t, log, exit_rule)
    take_best(bot, "bottom_catcher", setups, feats, flows, books, t, log, value, "Bottom setup: every check passed")


def strat_raid_prep(bot, feats, flows, books, setups, t, log, value, ev):
    buy_until, sell_from, sell_until = ts(ev["buy_until"]), ts(ev["sell_from"]), ts(ev["sell_until"])
    rp = setups["raid_prep"]
    if t < buy_until:
        if not bot.get("basket"):
            # basket = candidates passing every check except the price one (price only times the buys)
            picks = [(-v["strength"], item) for item, v in rp.items() if all(ok for _, ok, _ in v["checks"][:-1])]
            if len(picks) >= 3:
                bot["basket"] = [i for _, i in sorted(picks)[:ev.get("basket_size", 6)]]
                bot["alloc"] = int(value() * ev.get("invest", 0.85) / len(bot["basket"]))
                log.append([iso(t), bot["name"], "plan", "", 0, 0, 0, "Basket: " + ", ".join(bot["basket"]), ""])
        for item in bot.get("basket", []):
            v = rp.get(item)
            if not v or not v["checks"][-1][1] or not books.get(item) or not watched_before(bot, item, t):  # only buy at or under the 7-day average paid
                continue
            have = bot["pos"].get(item, {}).get("cost", 0)
            new = item not in bot["pos"]
            live_add(bot, item, feats[item], flows[item], books.get(item), t, "Raid prep basket (at or under 7-day avg paid)", log, bot["alloc"] - have)
            if new and item in bot["pos"]:
                bot["pos"][item]["setup"] = setup_features(feats[item], flows[item])
                bot["pos"][item]["strategy"] = "raid_prep"
        return
    if t >= sell_from:
        days_in = int((t - sell_from) // DAY) + 1
        for item in list(bot["pos"]):
            f, fl = feats.get(item), flows.get(item)
            if not f or not fl:
                continue
            p = bot["pos"][item]
            start = p.get("start_qty", p["qty"])
            allowed_left = 0 if t >= sell_until else max(0, start - int(start * min(days_in, 3) / 3))
            if p["qty"] > allowed_left:
                live_sell(bot, item, f, fl, t, "Selling into " + ev["name"], log, max_units=p["qty"] - allowed_left,
                          share=0.5 if t >= sell_until else LIVE_SELL_SHARE)


def run_live_strategy(bot, cfg, feats, flows, books, setups, series, t, log):
    name = bot.get("strategy")
    if name not in SETUP_STRATEGIES:
        return
    value = lambda: value_of(bot, series, t)
    if name == "raid_prep":
        strat_raid_prep(bot, feats, flows, books, setups, t, log, value, cfg["live_raid_prep"])
    else:
        {"drain_refill": strat_drain_refill, "dip_buyer": strat_dip_buyer, "bottom_catcher": strat_bottom_catcher}[name](
            bot, feats, flows, books, setups, t, log, value)


LIVE_STRATEGIES = {}
STRATEGY_LABELS = {"raid_prep": "Raid prep holder", "drain_refill": "Drain & refill", "dip_buyer": "Dip buyer", "bottom_catcher": "Bottom catcher"}



_SQUEEZE = {}


def squeeze_now(t):
    """Squeeze watch for this snapshot (computed once per snapshot)."""
    if _SQUEEZE.get("t") != t:
        try:
            import squeeze
            _SQUEEZE.update(t=t, data=squeeze.build() or {})
        except Exception as e:
            print("squeeze watch failed:", e)
            _SQUEEZE.update(t=t, data={})
    return _SQUEEZE["data"]


def run_squeeze_bot(bot, spec, feats, flows, books, series, t, log):
    """Test 5 (owner, 1 Dec): play squeezes the way an hourly trader could. Buy thin, cheap books that
    squeezed before (Squeeze watch "Loaded" with past squeezes, order book on file), after watching them
    one snapshot; sell as soon as Squeeze watch says the book was lifted, or the price doubled, or it is
    unwinding; else stop / time limit. Same liquidity rules: buys walk the ladder, sells fill the next
    hour capped by measured buying, so it can't catch a 20-minute spike, only what's left an hour later."""
    p, ex = spec["params"], spec["exit"]
    sq = squeeze_now(t)
    lifted = {x["item"] for x in sq.get("lifted", [])}
    unwinding = {x["item"] for x in sq.get("unwinding", [])}
    for item in list(bot["pos"]):
        pos = bot["pos"][item]
        f, fl = feats.get(item), flows.get(item)
        if f is None or fl is None:
            continue
        if pos["selling"]:
            live_sell(bot, item, f, fl, t, pos.get("exit_reason", ""), log)
            continue
        now = f["price"]
        ref = fl["ref"] or now
        why = None
        if item in lifted:
            why = "Squeeze: book lifted"
        elif now >= p.get("double", 2.0) * pos["entry"]:
            why = f"Squeeze: price {now / pos['entry']:.1f}x entry"
        elif item in unwinding and now > pos["entry"]:
            why = "Squeeze unwinding"
        elif ref <= (1 - ex.get("stop", 0.15)) * pos["entry"]:
            why = f"Stop -{int(ex.get('stop', 0.15) * 100)}%"
        elif t - pos["t"] >= ex.get("hold", 7) * DAY:
            why = f"Held {ex.get('hold', 7)} days"
        if why:
            live_sell(bot, item, f, fl, t, why, log)
    loaded = [x for x in sq.get("loaded", []) if x["squeezes7"] >= p.get("min_squeezes", 1) and x["lift_exact"]
              and x["item"] in feats and x["item"] in flows]
    near = {x["item"] for x in loaded}
    prev = set(bot.get("near", []))
    for x in loaded:  # already sorted: most past squeezes first, then cheapest to lift
        item = x["item"]
        if len(bot["pos"]) >= MAX_OPEN:
            break
        if item in bot["pos"] or t - bot["cool"].get(item, 0) < DAY or item not in prev or not books.get(item):
            continue
        budget = min(trader_budget(bot, value_of(bot, series, t)), p.get("max_gold", 5) * 10000)
        if live_buy(bot, item, feats[item], flows[item], books[item], t,
                    f"Loaded: squeezed {x['squeezes7']}x in 7d, {x['lift_gold']}g lifts the cheap end", log, budget):
            bot["pos"][item]["strategy"] = spec["name"]
            bot["pos"][item]["setup"] = setup_features(feats[item], flows[item])
    bot["near"] = sorted(near)


def run_test_bot(bot, spec, feats, flows, books, series, t, log, usage):
    """Test bots run a strategy from the lab (lab.py) with the same rules the lab simulated:
    shared checks, watch-before-buy (item was near its setup the snapshot before), house rules."""
    if spec["family"] == "squeeze":
        return run_squeeze_bot(bot, spec, feats, flows, books, series, t, log)
    import lab
    fam, p, ex = spec["family"], dict(spec["params"]), spec["exit"]
    for item in list(bot["pos"]):
        pos = bot["pos"][item]
        f, fl = feats.get(item), flows.get(item)
        if f is None or fl is None:
            continue
        why = pos.get("exit_reason") if pos["selling"] else lab.exit_reason(fam, ex, p, pos, f, fl, t)
        if why:
            live_sell(bot, item, f, fl, t, why, log)
    if fam == "chain":
        p["_drained"] = {}
        p["_products"] = {k: [x for x in v.get("top_uses", []) if x] for k, v in usage.items()}
    near, cands = set(), []
    for item, f in feats.items():
        fl = flows.get(item)
        if fl is None or not lab.in_universe(item, spec.get("universe", "all"), usage) or not lab.base_ok(f, fl):
            continue
        # owner: be careful with items mostly bought to level professions (bursty demand that fades)
        if spec.get("avoid_levelling", True) and usage.get(item, {}).get("levelling") == "main":
            continue
        p["_item"] = item
        checks, strength = lab.own_checks(fam, p, f, fl, t)
        met = sum(checks)
        if met >= len(checks) - 1:
            near.add(item)
        if met == len(checks):
            if spec.get("usage_tilt"):
                strength = (abs(strength) + 0.01) * (0.5 + usage.get(item, {}).get("usage_score", 0) / 100)
            cands.append((strength, item))
    prev = set(bot.get("near", []))
    for _, item in sorted(cands, reverse=True):
        if len(bot["pos"]) >= MAX_OPEN:
            break
        if item in bot["pos"] or t - bot["cool"].get(item, 0) < DAY or item not in prev or not books.get(item):
            continue
        if live_buy(bot, item, feats[item], flows[item], books.get(item), t, spec.get("label", fam) + " setup", log,
                    trader_budget(bot, value_of(bot, series, t))):
            bot["pos"][item]["strategy"] = spec["name"]
            bot["pos"][item]["setup"] = setup_features(feats[item], flows[item])
    bot["near"] = sorted(near)


def load_usage():
    path = os.path.join(DATA, "lab", "usage.json")
    try:
        if not os.path.exists(path) or time_now() - os.path.getmtime(path) > DAY:
            import usage as usage_mod
            u = usage_mod.build()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                json.dump(u, fh, indent=1, sort_keys=True)
            try:
                usage_mod.build_info(u)  # 'what is this item' facts for the Price and supply chart
            except Exception as e:
                print("item info failed:", e)
            return u
        return json.load(open(path))
    except Exception as e:
        print("usage scores unavailable:", e)
        return {}


def time_now():
    import time as _t
    return _t.time()


def live_load(cfg, last_ts):
    path = os.path.join(LIVE, "state.json")
    ls = json.load(open(path)) if os.path.exists(path) else {"created": last_ts, "bots": {}}
    ls.setdefault("last_ts", ls["created"])
    for b in cfg.get("live_bots", []):
        if b["name"] not in ls["bots"]:
            nb = new_bot(b)
            nb["cash"] = int(b.get("start_gold", 25) * 10000)
            nb["start"] = nb["cash"]
            nb["created"] = last_ts
            ls["bots"][b["name"]] = nb
        ls["bots"][b["name"]]["strategy"] = b.get("strategy")
    tb = ls.setdefault("test_bots", {})
    for spec in cfg.get("test_bots", []):
        if spec["name"] not in tb:
            nb = new_bot(spec)
            nb["cash"] = nb["start"] = int(spec.get("start_gold", 25) * 10000)
            nb["created"] = last_ts
            tb[spec["name"]] = nb
        tb[spec["name"]]["spec"] = spec
    return ls


def live_step(ls, feats, entered, series, t, log, equity, cfg):
    if t <= ls.get("last_ts", 0):
        return  # already traded on this snapshot (e.g. during a --rebuild of the backtest)
    books = ladder_at(t)
    flows = {k: flow(series[k], t) for k in feats}
    setups = scan_setups(feats, flows, cfg)
    n0 = len(log)
    for name, b in ls["bots"].items():
        if t <= b.get("created", 0):
            continue
        run_live_strategy(b, cfg, feats, flows, books, setups, series, t, log)
        if b.get("strategy") in SETUP_STRATEGIES:
            update_watch(b, b["strategy"], setups, t, ls.setdefault("watch_events", []), cfg)
        equity.append([iso(t), name, int(value_of(b, series, t)), int(b["cash"]), len(b["pos"])])
    usage = load_usage()
    for name, b in ls.get("test_bots", {}).items():
        if t <= b.get("created", 0):
            continue
        run_test_bot(b, b["spec"], feats, flows, books, series, t, log, usage)
        equity.append([iso(t), name, int(value_of(b, series, t)), int(b["cash"]), len(b["pos"])])
    bought_now = {(r[1], r[3]) for r in log[n0:] if r[2] == "buy" and r[1] in ls["bots"]}
    for bname, item in bought_now:
        w = ls["bots"][bname].get("watch", {}).get(item)
        ls.setdefault("watch_events", []).append([iso(t), bname, item, "bought", w["met"] if w else "", w["total"] if w else "", ""])
    strat_bot = {b.get("strategy"): n for n, b in ls["bots"].items()}
    # log every NEW full setup (once per strategy + item per 24h), taken or not, to grade setups later
    last = ls.setdefault("setup_last", {})
    for strat, res in setups.items():
        for item, v in res.items():
            key = strat + "|" + item
            if v["full"] and t - last.get(key, 0) >= DAY:
                last[key] = t
                ls.setdefault("open_setups", []).append({"t": t, "strategy": strat, "item": item, "strength": round(v["strength"], 3),
                    "taken": (strat_bot.get(strat), item) in bought_now, "p0": int(ref_price(series[item], t) or feats[item]["price"]),
                    **setup_features(feats[item], flows[item])})
    still = []
    for sg in ls.get("open_setups", []):
        for h in (24, 72):
            if sg.get(f"p{h}") is None and t >= sg["t"] + h * HOUR:
                p = ref_price(series[sg["item"]], sg["t"] + h * HOUR) if sg["item"] in series else None
                if p:
                    sg[f"p{h}"] = int(p)
                    sg[f"r{h}"] = round(p / sg["p0"] - 1, 4)
        if sg.get("p72") is not None or t >= sg["t"] + 80 * HOUR:
            ls.setdefault("done_setups", []).append(sg)
        else:
            still.append(sg)
    ls["open_setups"] = still
    ls["last_setups"] = {strat: {item: {"met": v["met"], "total": v["total"], "full": v["full"], "strength": round(v["strength"], 3),
                                        "checks": v["checks"], "floor": feats[item]["price"]}
                                 for item, v in res.items() if v["met"] >= v["total"] - 1}
                         for strat, res in setups.items()}
    ls["last_setups_t"] = t
    ls["last_ts"] = t


def excursion(s, t0, t1, entry):
    """Best and worst depth floor seen at hourly snapshots while a position was held (reporting only;
    a squeeze between two snapshots isn't seen). MFE/MAE as % of entry."""
    if s is None or not entry:
        return {}
    idx = [i for i in s.rng(t0 - 1, t1) if s.p[i]]
    if not idx:
        return {}
    hi = max(idx, key=lambda i: s.p[i])
    lo = min(idx, key=lambda i: s.p[i])
    return {"peak": s.p[hi], "peak_ts": iso(s.t[hi]), "trough": s.p[lo], "trough_ts": iso(s.t[lo]),
            "mfe": round(s.p[hi] / entry - 1, 4), "mae": round(s.p[lo] / entry - 1, 4)}


def live_save(ls, series, t, trades, equity):
    os.makedirs(LIVE, exist_ok=True)
    append_csv(os.path.join(LIVE, "trades.csv"), ["ts", "bot", "side", "item", "qty", "price", "value", "reason", "pnl"], trades)
    append_csv(os.path.join(LIVE, "equity.csv"), ["ts", "bot", "equity", "cash", "open"], equity)
    feat_keys = ["floor", "z", "z_prev", "listed_vs_usual", "thru0", "thru1", "thru2", "wall_clear_h", "days_supply", "price_vs_vwap7", "bought24"]
    done = ls.pop("done_setups", [])
    append_csv(os.path.join(LIVE, "setups.csv"), ["ts", "strategy", "item", "strength", "taken", "p0"] + feat_keys + ["p24", "ret24", "p72", "ret72"],
               [[iso(d["t"]), d["strategy"], d["item"], d["strength"], int(d["taken"]), d["p0"]] + [d.get(k) for k in feat_keys]
                + [d.get("p24"), d.get("r24"), d.get("p72"), d.get("r72")] for d in done])
    closed = [r for b in list(ls["bots"].values()) + list(ls.get("test_bots", {}).values()) for r in b.pop("closed_log", [])]
    pos_keys = ["bot", "strategy", "item", "entry_ts", "exit_ts", "hold_h", "units", "cost", "proceeds", "pnl", "ret", "exit_reason", "entry_reason"]
    append_csv(os.path.join(LIVE, "positions.csv"), pos_keys + ["f_" + k for k in feat_keys], [[r.get(k) for k in pos_keys + ["f_" + k for k in feat_keys]] for r in closed])
    # what the Setups tab reads: setups (every check passed) and near misses (one check short), per strategy
    now = []
    for strat, res in (ls.get("last_setups") or {}).items():
        for item, v in res.items():
            now.append({"strategy": strat, "label": STRATEGY_LABELS.get(strat, strat), "item": item, **v,
                         "checks": [[c[0], bool(c[1]), c[2]] for c in v["checks"]]})
    append_csv(os.path.join(LIVE, "watch_log.csv"), ["ts", "bot", "item", "event", "met", "total", "missing"], ls.pop("watch_events", []))
    bot_watch = {}
    for name, b in ls["bots"].items():
        rows = []
        for item, e in (b.get("watch") or {}).items():
            status = "Holding" if item in b["pos"] else "Ready" if e.get("ready") else "Watching"
            rows.append({"item": item, "since": iso(e["since"]), "met": e["met"], "total": e["total"], "best": e.get("best"),
                         "missing": e.get("missing", []), "status": status})
        rows.sort(key=lambda r: ({"Ready": 0, "Holding": 1, "Watching": 2}[r["status"]], -(r["met"] / max(r["total"], 1))))
        bot_watch[name] = {"strategy": b.get("strategy"), "label": STRATEGY_LABELS.get(b.get("strategy") or "", ""), "items": rows}
    conf = {}
    for e in now:
        if e["full"]:
            conf[e["item"]] = conf.get(e["item"], 0) + 1
    with open(os.path.join(LIVE, "setups_now.json"), "w") as fh:
        json.dump({"updated": iso(ls["last_setups_t"]) if ls.get("last_setups_t") else None, "setups": now, "confluence": conf, "bot_watch": bot_watch,
                   "open": [{**{k: v for k, v in o.items() if k != "t"}, "ts": iso(o["t"])} for o in sorted(ls.get("open_setups", []), key=lambda o: -o["t"])[:60]]},
                  fh, indent=1)
    slim = {k: v for k, v in ls.items() if k not in ("last_setups",)}
    with open(os.path.join(LIVE, "state.json"), "w") as fh:
        json.dump(slim, fh, separators=(",", ":"))
    bots = []
    for name, b in ls["bots"].items():
        eq = value_of(b, series, t) if t > b.get("created", 0) else b["cash"]
        closed = b["wins"] + b["losses"]
        bots.append({"name": name, "strategy": b.get("strategy"), "strategy_label": STRATEGY_LABELS.get(b.get("strategy") or "", "No strategy yet"),
                     "basket": b.get("basket"), "locked": int(eq - b["cash"]), "start": b["start"], "since": iso(b["created"]) if b.get("created") else None,
                     "equity": int(eq), "cash": int(b["cash"]), "ret": round(eq / b["start"] - 1, 4), "realized": int(b["realized"]),
                     "closed": closed, "win_rate": round(b["wins"] / closed, 3) if closed else None,
                     "positions": [{"item": k, "qty": p["qty"], "entry": p["entry"], "now": int(ref_price(series[k], t) or p["entry"]) if k in series else p["entry"],
                                    "since": iso(p["t"]), "reason": p["reason"], "selling": p["selling"], "ask": p.get("ask") if p["selling"] else None,
                                    **excursion(series.get(k), p["t"], t, p["entry"])} for k, p in b["pos"].items()]})
    tests = []
    for name, b in ls.get("test_bots", {}).items():
        eq = value_of(b, series, t) if t > b.get("created", 0) else b["cash"]
        closed = b["wins"] + b["losses"]
        tests.append({"name": name, "label": b["spec"].get("label"), "family": b["spec"]["family"], "params": b["spec"]["params"],
                      "exit": b["spec"]["exit"], "universe": b["spec"].get("universe"), "start": b["start"], "since": iso(b["created"]),
                      "equity": int(eq), "cash": int(b["cash"]), "locked": int(eq - b["cash"]), "ret": round(eq / b["start"] - 1, 4),
                      "closed": closed, "win_rate": round(b["wins"] / closed, 3) if closed else None, "watching": len(b.get("near", [])), "watch_items": sorted(b.get("near", [])), "usage_tilt": bool(b["spec"].get("usage_tilt")),
                      "positions": [{"item": k, "qty": p["qty"], "entry": p["entry"], "now": int(ref_price(series[k], t) or p["entry"]) if k in series else p["entry"],
                                     "since": iso(p["t"]), "reason": p["reason"], "selling": p["selling"], "ask": p.get("ask") if p["selling"] else None,
                                    **excursion(series.get(k), p["t"], t, p["entry"])} for k, p in b["pos"].items()]})
    # closed positions with how they could have gone: best/worst hourly floor while held (MFE/MAE),
    # what selling at that best floor would have paid (after the cut, ignoring liquidity), share captured
    closed_pos = []
    path = os.path.join(LIVE, "positions.csv")
    if os.path.exists(path):
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    units, cost, pnl = int(r["units"]), int(float(r["cost"])), int(float(r["pnl"]))
                    t0 = datetime.fromisoformat(r["entry_ts"].replace("Z", "+00:00")).timestamp()
                    t1 = datetime.fromisoformat(r["exit_ts"].replace("Z", "+00:00")).timestamp()
                except (ValueError, KeyError):
                    continue
                entry = cost / units if units else 0
                ex = excursion(series.get(r["item"]), t0, t1, entry)
                best = int(units * ex["peak"] * (1 - CUT) - cost) if ex else None
                closed_pos.append({k: r.get(k) for k in ("bot", "strategy", "item", "entry_ts", "exit_ts", "hold_h", "exit_reason", "entry_reason")}
                                  | {"units": units, "cost": cost, "proceeds": int(float(r["proceeds"])), "pnl": pnl, "ret": float(r["ret"] or 0),
                                     "entry": int(entry), **ex, "best_pnl": best, "captured": round(pnl / best, 3) if best and best > 0 else None})
    with open(os.path.join(LIVE, "summary.json"), "w") as fh:
        json.dump({"updated": iso(t), "created": iso(ls["created"]) if ls["created"] else None, "bots": bots, "test_bots": tests,
                   "closed_positions": closed_pos}, fh, indent=1)


# ---------------- signals ----------------

def score_signals(open_sigs, series, t, done_rows):
    still = []
    for sg in open_sigs:
        s = series.get(sg["item"])
        for h in (24, 72):
            k = f"p{h}"
            if sg.get(k) is None and t >= sg["t"] + h * HOUR and s:
                p = ref_price(s, sg["t"] + h * HOUR)
                if p:
                    sg[k] = int(p)
                    ret = p / sg["p0"] - 1
                    sg[f"r{h}"] = round(ret, 4)
                    good = ret > MOVE if sg["expect"] == "up" else ret < -MOVE
                    bad = ret < -MOVE if sg["expect"] == "up" else ret > MOVE
                    sg[f"res{h}"] = "hit" if good else "miss" if bad else "flat"
        if sg.get("p72") is not None or t >= sg["t"] + 80 * HOUR:
            done_rows.append(sg)
        else:
            still.append(sg)
    return still


def baseline_sample(series, feats, t, base):
    """Once a day, record every liquid item's price so we can measure what random items do."""
    if t % DAY >= HOUR:
        return
    for item, f in feats.items():
        if f["liquid"]:
            base.append({"t": t, "item": item, "p0": int(ref_price(series[item], t) or f["price"])})


def score_baseline(base, series, t, agg):
    still = []
    for b in base:
        if t >= b["t"] + 24 * HOUR:
            if b["item"] not in series:  # item left the brain universe (e.g. now auto-tracked)
                continue
            p = ref_price(series[b["item"]], b["t"] + 24 * HOUR)
            if p:
                r = p / b["p0"] - 1
                agg["n"] += 1
                agg["up"] += r > MOVE
                agg["down"] += r < -MOVE
                agg["sum"] += r
        else:
            still.append(b)
    return still


# ---------------- run ----------------

def append_csv(path, header, rows):
    if not rows and os.path.exists(path):
        return
    new = not os.path.exists(path)
    with open(path, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(header)
        w.writerows(rows)


def run(rebuild=False):
    if rebuild and os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT, exist_ok=True)
    cfg = json.load(open("config.json"))
    events = cfg.get("bot_events", [])
    state_path = os.path.join(OUT, "state.json")
    st = json.load(open(state_path)) if os.path.exists(state_path) else {}
    st.setdefault("last_ts", 0)
    st.setdefault("prev_state", {})
    st.setdefault("confirmed", {})
    st.setdefault("open_signals", [])
    st.setdefault("last_signal", {})
    st.setdefault("baseline_open", [])
    st.setdefault("baseline", {"n": 0, "up": 0, "down": 0, "sum": 0.0})
    st.setdefault("bots", {})
    for b in BOTS:
        st["bots"].setdefault(b["name"], new_bot(b))

    series, times = load()
    # live bots start from the newest snapshot already known when they are first created
    ls = live_load(cfg, max(times) if times else 0)
    todo = [t for t in times if t > st["last_ts"]]
    if not todo:
        live_save(ls, series, max(times) if times else 0, [], [])
        print("brain: nothing new")
        return
    trades, equity, sig_rows, done_sigs = [], [], [], []
    live_trades, live_equity = [], []
    for t in todo:
        feats = {}
        for item, s in series.items():
            f = features(s, t)
            if f:
                feats[item] = f
        entered = {}
        for item, f in feats.items():
            # a state only counts once it shows in two snapshots in a row (filters one-hour blips)
            prev = st["prev_state"].get(item)
            conf = st["confirmed"].get(item)
            st["prev_state"][item] = f["state"]
            if f["state"] != prev or f["state"] == conf:
                continue
            st["confirmed"][item] = f["state"]
            if f["state"] != "Steady" and conf is not None:
                entered[item] = f["state"]
                key = item + "|" + f["state"]
                if f["liquid"] and t - st["last_signal"].get(key, 0) >= DAY:
                    st["last_signal"][key] = t
                    p0 = ref_price(series[item], t) or f["price"]
                    st["open_signals"].append({"t": t, "item": item, "state": f["state"],
                                               "expect": "up" if f["state"] in STATES_UP else "down",
                                               "p0": int(p0), "qty": f["qty"], "usual_q": int(f["usual_q"] or 0),
                                               "sold24": f["sold24"], "posted24": f["posted24"]})
        st["open_signals"] = score_signals(st["open_signals"], series, t, done_sigs)
        baseline_sample(series, feats, t, st["baseline_open"])
        st["baseline_open"] = score_baseline(st["baseline_open"], series, t, st["baseline"])
        step_bots(st["bots"], feats, entered, series, t, events, trades)
        live_step(ls, feats, entered, series, t, live_trades, live_equity, cfg)
        for name, b in st["bots"].items():
            equity.append([iso(t), name, int(value_of(b, series, t)), int(b["cash"]), len(b["pos"])])
        st["last_ts"] = t

    for sg in done_sigs:
        sig_rows.append([iso(sg["t"]), sg["item"], sg["state"], sg["expect"], sg["p0"], sg["qty"], sg["usual_q"],
                         sg["sold24"], sg["posted24"], sg.get("p24", ""), sg.get("r24", ""), sg.get("res24", ""),
                         sg.get("p72", ""), sg.get("r72", ""), sg.get("res72", "")])
    append_csv(os.path.join(OUT, "signals.csv"),
               ["ts", "item", "state", "expect", "p0", "qty", "usual_qty", "sold24", "posted24",
                "p24", "ret24", "res24", "p72", "ret72", "res72"], sig_rows)
    append_csv(os.path.join(OUT, "trades.csv"), ["ts", "bot", "side", "item", "qty", "price", "value", "reason", "pnl"], trades)
    append_csv(os.path.join(OUT, "equity.csv"), ["ts", "bot", "equity", "cash", "open"], equity)
    st["last_signal"] = {k: v for k, v in st["last_signal"].items() if v > st["last_ts"] - 2 * DAY}
    for b in st["bots"].values():
        b["cool"] = {k: v for k, v in b["cool"].items() if v > st["last_ts"] - 2 * DAY}
    with open(state_path, "w") as fh:
        json.dump(st, fh, separators=(",", ":"))
    write_summary(st, series)
    live_save(ls, series, st["last_ts"], live_trades, live_equity)
    # squeeze watch (owner, 1 Dec): thin books set up for a squeeze, and books just lifted
    try:
        import squeeze
        squeeze.main()
    except Exception as e:
        print("squeeze step failed:", e)
    # re-run the strategy lab about once a day (~30s) so its results keep up with new history
    try:
        res = os.path.join(DATA, "lab", "results.json")
        if not os.path.exists(res) or time_now() - os.path.getmtime(res) > DAY:
            import lab
            lab.main()
    except Exception as e:
        print("lab step failed:", e)
    print(f"brain: processed {len(todo)} snapshots, {len(trades)} trades, {len(done_sigs)} signals fully scored")


def write_summary(st, series):
    # signal stats from every scored + open signal
    rows = []
    path = os.path.join(OUT, "signals.csv")
    if os.path.exists(path):
        with open(path, newline="") as fh:
            rows = list(csv.DictReader(fh))
    allsig = [{"state": r["state"], "expect": r["expect"], "res24": r["res24"], "r24": float(r["ret24"]) if r["ret24"] else None,
               "res72": r["res72"], "r72": float(r["ret72"]) if r["ret72"] else None} for r in rows]
    allsig += [{"state": s["state"], "expect": s["expect"], "res24": s.get("res24", ""), "r24": s.get("r24"),
                "res72": s.get("res72", ""), "r72": s.get("r72")} for s in st["open_signals"]]
    a = st["baseline"]
    n = a["n"]
    base = {"n": n, "up": round(a["up"] / n, 3) if n else None, "down": round(a["down"] / n, 3) if n else None,
            "avg": round(a["sum"] / n, 4) if n else None}
    stats = []
    for state in ["Squeeze", "Sellers backing off", "Undercut race", "Sellers chasing price"]:
        ss = [s for s in allsig if s["state"] == state]
        row = {"state": state, "expect": "up" if state in STATES_UP else "down", "signals": len(ss)}
        for h in (24, 72):
            sc = [s for s in ss if s[f"res{h}"]]
            hits = sum(1 for s in sc if s[f"res{h}"] == "hit")
            misses = sum(1 for s in sc if s[f"res{h}"] == "miss")
            rets = [s[f"r{h}"] for s in sc if s[f"r{h}"] is not None]
            row[f"scored{h}"] = len(sc)
            row[f"hit{h}"] = round(hits / len(sc), 3) if sc else None
            row[f"miss{h}"] = round(misses / len(sc), 3) if sc else None
            row[f"avg{h}"] = round(sum(rets) / len(rets), 4) if rets else None
        stats.append(row)
    recent = sorted(st["open_signals"], key=lambda s: -s["t"])[:40]
    recent = [{"ts": iso(s["t"]), "item": s["item"], "state": s["state"], "expect": s["expect"], "p0": s["p0"],
               "qty": s["qty"], "usual_q": s["usual_q"], "r24": s.get("r24"), "res24": s.get("res24", "")} for s in recent]
    t = st["last_ts"]
    bots = []
    for b in BOTS:
        bb = st["bots"][b["name"]]
        eq = value_of(bb, series, t)
        pos = []
        for item, p in bb["pos"].items():
            s = series.get(item)
            cur = int((ref_price(s, t) if s else None) or p["entry"])
            pos.append({"item": item, "qty": p["qty"], "entry": p["entry"], "now": cur, "since": iso(p["t"]),
                        "ret": round(cur * (1 - CUT) / p["entry"] - 1, 4), "reason": p["reason"], "selling": p["selling"]})
        closed = bb["wins"] + bb["losses"]
        bots.append({"name": b["name"], "desc": b["desc"], "equity": int(eq), "cash": int(bb["cash"]),
                     "ret": round(eq / START_CASH - 1, 4), "realized": int(bb["realized"]), "closed": closed,
                     "win_rate": round(bb["wins"] / closed, 3) if closed else None, "positions": pos})
    summary = {"updated": iso(t), "start_cash": START_CASH, "cut": CUT, "move": MOVE,
               "bots": bots, "signals": stats, "baseline": base, "recent_signals": recent}
    with open(os.path.join(OUT, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=1)


def scan_only():
    """Refresh data/live/setups_now.json for the newest snapshot without trading (python brain.py --scan)."""
    cfg = json.load(open("config.json"))
    series, times = load()
    t = max(times)
    feats = {k: f for k, s in series.items() if (f := features(s, t))}
    flows = {k: flow(series[k], t) for k in feats}
    setups = scan_setups(feats, flows, cfg)
    ls = live_load(cfg, t)
    ls["last_setups"] = {strat: {item: {"met": v["met"], "total": v["total"], "full": v["full"], "strength": round(v["strength"], 3),
                                        "checks": v["checks"], "floor": feats[item]["price"]}
                                 for item, v in res.items() if v["met"] >= v["total"] - 1}
                         for strat, res in setups.items()}
    ls["last_setups_t"] = t
    for b in ls["bots"].values():
        if b.get("strategy") in SETUP_STRATEGIES:
            update_watch(b, b["strategy"], setups, t, ls.setdefault("watch_events", []), cfg)
    usage = load_usage()
    for b in ls.get("test_bots", {}).values():  # seed what each test bot is watching (no order books = no trades)
        if not b["pos"]:
            run_test_bot(b, b["spec"], feats, flows, {}, series, t, [], usage)
    live_save(ls, series, ls.get("last_ts", t), [], [])
    print("brain: setups and bot watchlists refreshed for", iso(t))


if __name__ == "__main__":
    if "--scan" in sys.argv:
        scan_only()
    else:
        run(rebuild="--rebuild" in sys.argv)
