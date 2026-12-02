"""Squeeze watch (owner, 1 Dec 2026): flag thin items that are set up for a squeeze, and items that just got squeezed.

Learned from the owner's Black Pearl trade and the Burning Charm squeeze the same night: a thin item sitting
cheap gets its cheap end bought out by one player, the floor jumps 3-7x, a few buyers pay up for a short window,
then sellers flood back and undercut it down. Hourly snapshots can't see the minutes-long squeeze itself, but
they can see (a) the setup before it and (b) the snapshot right after a book was lifted.

    python squeeze.py     writes data/live/squeeze.json (also run by brain.py after every snapshot)

States (per item, whole auction house):
  Lifted     latest floor >= 2x its 24h median AND the 25th-percentile price also >= 1.5x (so a single
             1-unit listing can't trigger it). The sell window is open now; it usually closes within hours.
  Unwinding  was Lifted in the last 12h, floor now below 70% of that peak: sellers are back, don't chase.
  Loaded     thin + cheap + real buying: buying out the cheap end costs little (<= 20g), the floor is at or
             under its 7-day median, and people actually buy it (>= 20 units a day). Ranked by how often it
             squeezed in the last 7 days, then by how cheap the book is to lift.
Not price predictions: these describe the order book. A loaded book needs a buyer to show up.
"""
import csv
import glob
import gzip
import json
import os
import statistics
from datetime import datetime, timezone, timedelta

DATA = "data"
DAY = 86400
LIFT_MULT = 1.75        # "cheap end" = units listed up to 1.75x the floor
MAX_LIFT_GOLD = 20      # a book is "thin" if buying the whole cheap end costs at most this
MIN_FLOOR = 200         # 2s: below this a squeeze isn't worth the time
MIN_DAILY = 20          # units gone per day (bought or pulled) for "real buying"
MIN_LISTINGS = 10       # usual number of auctions: below this the book is always "thin" and every move is noise
SKIP_CLASSES = {"Recipe", "Quest", "Armor", "Weapon", "Key", "Container", "Quiver", "Projectile"}


def kind_of(name, cls, usage):
    """Short label for what an item is (owner: show if it's a quest item, scroll, levelling mat...)."""
    v = usage.get(name) or {}
    n = name.lower()
    if v.get("levelling") == "main":
        return "Levelling mat"
    if n.startswith("scroll of"):
        return "Scroll"
    if cls == "Quest" or "page " in n or n.startswith("waylaid crate"):
        return "Quest / collectible"
    lab = {"Raid consumable": "Raid consumable", "Raid supply chain": "Raid ingredient", "Levelling or low tier": "Low-tier crafting"}.get(v.get("class"))
    if v.get("class") == "Endgame crafting":
        lab = "High-end crafting" if v.get("raw", 0) >= 30 else "Gear crafting"
    if lab:
        return lab + (" · partly levelling" if v.get("levelling") == "mixed" else "")
    if any(w in n for w in ("potion", "elixir", "flask")):
        return "Potion / elixir"
    if cls == "Consumable":
        return "Food / drink" if any(w in n for w in ("meat", "steak", "fish", "bread", "cheese", "water", "rum", "ale", "wine", "brandy", "juice", "milk", "stew", "sausage", "filet", "chili", "jerky", "pie", "soup", "smoothie", "tea", "bourbon", "dumpling", "surprise", "ribs")) else "Consumable"
    if cls == "Trade Goods":
        return "Crafting mat"
    if any(w in n for w in ("raw ", "meat", "egg", "flesh")):
        return "Cooking mat"
    return cls or "Other"


def ts_of(path):
    return datetime.strptime(os.path.basename(path)[:20], "%Y-%m-%dT%H-%M-%SZ").replace(tzinfo=timezone.utc).timestamp()


def load(days=8):
    names = json.load(open(os.path.join(DATA, "market_items.json")))
    names = names.get("items", names)
    files = sorted(glob.glob(os.path.join(DATA, "market", "*", "*.csv.gz")))
    if not files:
        return {}, None, {}
    end = ts_of(files[-1])
    series = {}
    for f in files:
        t = ts_of(f)
        if t < end - days * DAY:
            continue
        with gzip.open(f, "rt") as fh:
            for row in csv.reader(fh):
                if not row or not row[0].isdigit() or not row[1]:
                    continue
                info = names.get(row[0]) or {}
                nm = info.get("name")
                if not nm or info.get("class") in SKIP_CLASSES:
                    continue
                series.setdefault(nm, []).append((t, int(row[1]), int(row[2] or row[1]), int(row[3] or row[1]), int(row[4] or 0), int(row[5] or 0)))
    # tracked items: use the depth floor and measured buying instead of the raw lowest buyout
    flow = {}
    for f in sorted(glob.glob(os.path.join(DATA, "prices", "*.csv")) + glob.glob(os.path.join(DATA, "prices-bg", "*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                if not r.get("min"):
                    continue
                t = datetime.fromisoformat(r["ts"].replace("Z", "+00:00")).timestamp()
                if t < end - days * DAY:
                    continue
                flow.setdefault(r["item"], {})[round(t / 600)] = (int(r.get("floor") or r["min"]), float(r.get("est_sold") or 0), float(r.get("posted") or 0))
    return series, end, flow


def ladder_now(end):
    files = sorted(glob.glob(os.path.join(DATA, "ladders", "*", "*.json.gz")))
    if not files or abs(ts_of(files[-1]) - end) > 1800:
        return {}
    try:
        return json.load(gzip.open(files[-1]))["items"]
    except Exception:
        return {}


def episodes(rows, flo):
    """Past squeezes in the window: floor >= 2.5x its trailing 24h median, p25 >= 1.5x (not a 1-unit blip)."""
    out, last = [], -1e18
    for i, r in enumerate(rows):
        t = r[0]
        prev = [x for x in rows[:i] if t - DAY <= x[0] < t]
        if len(prev) < 6:
            continue
        mf = statistics.median(flo(x) for x in prev)
        mp = statistics.median(x[3] for x in prev)
        mq = statistics.median(x[4] for x in prev)
        mn = statistics.median(x[5] for x in prev)
        # a real squeeze: floor and p25 both jump AND the cheap end was taken (fewer units, or the jump is fresh)
        if mn >= MIN_LISTINGS and mf and flo(r) >= 2.5 * mf and r[3] >= 1.5 * mp and (r[4] <= 0.7 * mq or flo(rows[i - 1]) < 1.5 * mf):
            if t - last > 12 * 3600:
                out.append({"ts": iso(t), "mult": round(flo(r) / mf, 1)})
            else:
                out[-1]["mult"] = max(out[-1]["mult"], round(flo(r) / mf, 1))
            last = t
    return out


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build():
    series, end, flow = load()
    if not series:
        return None
    lad = ladder_now(end)
    names = json.load(open(os.path.join(DATA, "market_items.json")))
    names = names.get("items", names)
    cls_of = {v.get("name"): v.get("class") for v in names.values() if v}
    try:
        usage = json.load(open(os.path.join(DATA, "lab", "usage.json")))
    except Exception:
        usage = {}
    try:
        info = json.load(open(os.path.join(DATA, "lab", "item_info.json")))
    except Exception:
        info = {}
    lifted, unwinding, loaded = [], [], []
    for name, rows in series.items():
        if name.lower().startswith(("scroll of", "waylaid crate")):  # owner: scrolls trade too little; crates are quest/collectible
            continue
        rows.sort()
        if len(rows) < 30 or rows[-1][0] < end - 1800:
            continue
        fl = flow.get(name, {})
        flo = lambda r: (fl.get(round(r[0] / 600)) or (None,))[0] or r[1]
        last = rows[-1]
        f_now = flo(last)
        if f_now < MIN_FLOOR and max(flo(r) for r in rows) < MIN_FLOOR * 2:
            continue
        prev24 = [r for r in rows[:-1] if r[0] >= end - DAY]
        if len(prev24) < 6:
            continue
        med24 = statistics.median(flo(r) for r in prev24)
        p25_24 = statistics.median(r[3] for r in prev24)
        q24 = statistics.median(r[4] for r in prev24)
        n24 = statistics.median(r[5] for r in prev24)
        if n24 < MIN_LISTINGS:
            continue
        r7 = [r for r in rows if r[0] >= end - 7 * DAY]
        med7 = statistics.median(flo(r) for r in r7)
        # buying per day: measured for tracked items, else units that left the book between snapshots
        if fl:
            gone7 = sum(v[1] for k, v in fl.items() if k * 600 >= end - 7 * DAY)
            days = max(1, min(7, (end - min(k * 600 for k in fl)) / DAY))
            daily = gone7 / days
            posted24 = sum(v[2] for k, v in fl.items() if k * 600 > end - DAY)
            posted_prev = sum(v[2] for k, v in fl.items() if end - 2 * DAY < k * 600 <= end - DAY)
        else:
            gone = sum(max(0, a[4] - b[4]) for a, b in zip(r7, r7[1:]))
            daily = gone / max(1, (r7[-1][0] - r7[0][0]) / DAY)
            posted24 = posted_prev = None
        eps = episodes(rows, flo)
        base = {"item": name, "kind": kind_of(name, cls_of.get(name), usage), "floor": f_now, "median24": int(med24), "median7": int(med7), "listed": last[4], "auctions": last[5],
                "daily": round(daily), "squeezes7": len([e for e in eps if e["ts"] >= iso(end - 7 * DAY)]), "episodes": eps[-5:],
                "tracked": bool(fl)}
        if posted24 is not None:
            base["posted24"], base["posted_prev24"] = round(posted24), round(posted_prev)
        # just lifted: the sell window
        if daily >= MIN_DAILY and med24 and f_now >= 2 * med24 and last[3] >= 1.5 * p25_24:
            # how long it has been lifted: consecutive snapshots at >= 2x the pre-lift median
            k = len(rows) - 1
            while k > 0 and flo(rows[k - 1]) >= 2 * med24:
                k -= 1
            pre = [r for r in rows[:k] if rows[k][0] - DAY <= r[0]]
            pre_med = statistics.median(flo(r) for r in pre) if pre else med24
            hours = round((last[0] - rows[k][0]) / 3600)
            # fresh (<= 6h), worth something before (>= 1s), and the book wasn't flooded (that's sellers repricing, not a squeeze)
            if hours <= 6 and pre_med >= 100 and last[4] <= 1.2 * q24:
                lifted.append(dict(base, mult=round(f_now / pre_med, 1), before=int(pre_med), since=iso(rows[k][0]), hours=hours,
                                   listed_before=int(q24)))
                continue
        # unwinding: lifted in the last 12h, now well off the peak
        recent = [r for r in rows if r[0] >= end - 12 * 3600]
        peak = max(recent, key=flo)
        before = [r for r in rows if peak[0] - DAY <= r[0] < peak[0]]
        if before:
            mb = statistics.median(flo(r) for r in before)
            if daily >= MIN_DAILY and mb and flo(peak) >= 2 * mb and f_now < 0.7 * flo(peak) and f_now > 1.15 * mb:
                unwinding.append(dict(base, peak=flo(peak), peak_ts=iso(peak[0]), before=int(mb), mult=round(f_now / mb, 1)))
                continue
        # loaded: thin + cheap + real buying
        if daily < MIN_DAILY or f_now < MIN_FLOOR:
            continue
        # owner (Perfect Deviate Scale, 1 Dec): units leaving the book aren't demand when sellers cancel and
        # repost. Untracked items have no measured buying, so also require real uses: used up itself, or in
        # a used-up recipe, or in 5+ recipes. Otherwise there's nobody to sell to after a squeeze.
        ii = info.get(name, {})
        real_uses = bool(ii.get("cu")) or ii.get("uc", 0) > 0 or ii.get("u", 0) >= 5 or ii.get("c") == "Consumable"
        if not real_uses:
            continue
        L = (lad.get(name) or {}).get("ladder")
        if L:
            cheap = [(p, u, c) for p, u, c in L if p <= LIFT_MULT * f_now]
            units = sum(u for _, u, _ in cheap)
            cost = sum(p * u for p, u, _ in cheap)
            auct = sum(c for *_, c in cheap)
            exact = True
        else:  # no order book saved for this item: estimate from the price quartiles
            share = 0.75 if last[2] <= LIFT_MULT * f_now else 0.25 if last[3] <= LIFT_MULT * f_now else 0.1
            units = max(1, round(last[4] * share))
            cost = units * min(last[3], LIFT_MULT * f_now)
            auct = max(1, round(last[5] * share))
            exact = False
        if cost / 10000 > MAX_LIFT_GOLD or f_now > 1.05 * med7:
            continue
        loaded.append(dict(base, demand_measured=bool(fl), uses=ii.get("u", 0), lift_gold=round(cost / 10000, 2), lift_units=units, lift_auctions=auct, lift_to=int(LIFT_MULT * f_now),
                           lift_exact=exact, buyer_days=round(units / daily, 2) if daily else None))
    lifted.sort(key=lambda x: -x["mult"])
    unwinding.sort(key=lambda x: x["peak_ts"], reverse=True)
    loaded.sort(key=lambda x: (-x["squeezes7"], x["lift_gold"]))
    return {"updated": iso(end), "rules": {"lift_mult": LIFT_MULT, "max_lift_gold": MAX_LIFT_GOLD, "min_floor": MIN_FLOOR, "min_daily": MIN_DAILY},
            "lifted": lifted, "unwinding": unwinding, "loaded": loaded[:40]}


def main():
    out = build()
    if out is None:
        return
    os.makedirs(os.path.join(DATA, "live"), exist_ok=True)
    with open(os.path.join(DATA, "live", "squeeze.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(f"squeeze watch: {len(out['lifted'])} lifted, {len(out['unwinding'])} unwinding, {len(out['loaded'])} loaded")


if __name__ == "__main__":
    main()
