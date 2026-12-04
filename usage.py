"""Usage score for every tracked item: what is it actually used for, and does that use repeat?

Owner's rule: when bots buy reagents and ingredients, weigh the item's real USAGE (raiding,
high-tier crafting, consumables) rather than price action alone.

    python usage.py        writes data/lab/usage.json

How it scores (from data/recipes.json and current prices):
  * A recipe's product is a CONSUMABLE when it is used up (potions, elixirs, flasks, oils, food,
    bandages, explosives, weapon stones, armor kits): buyers come back every raid/week.
  * The product's TIER comes from its price on the AH (no level data in the API):
    >= 1g endgame (1.0), >= 20s late (0.7), cheaper (0.3). When the product isn't on the commodity AH
    (gear), the reagent's own price stands in: < 5s 0.15, < 20s 0.35, < 1g 0.6, else 0.9.
  * Reagent score = sum over recipes that use the item of qty x repeat(2 if consumable else 1) x tier.
    Intermediates (Alchemy/Tailoring/... "Reagents", Engineering "Parts", dyes, bolts) pass on half
    of their own score to what goes into them (e.g. Frilled Lichen -> Cerulean Dye -> 131 recipes).
  * An item that IS a consumable worth 20s+ counts as a raid consumable itself.
Classes: Raid consumable / Raid supply chain / Endgame crafting / Profession levelling / Levelling or low tier / Little use.
Profession-levelling mats (LEVELLING list): "main" = mostly skill-up demand (score x0.35, own class);
"mixed" = skill-ups plus real use at 60 (score x0.8, keeps its class, flagged).
usage_score (0-100) = percentile of (own consumable value + reagent score) among tracked items.
"""
import csv
import glob
import gzip
import json
import os
from collections import defaultdict

CONSUMABLE = {
    "Alchemy": {"Elixirs", "Recovery Potions", "Potions", "Draughts", "Weapon Oils", "Flasks"},
    "First Aid": {"Bandages", "Curatives", "Healing Potions"},
    "Engineering": {"Explosives", "Consumable Devices", "Ammunition"},
    "Enchanting": {"Wizard Oils"},
    "Blacksmithing": {"Weapon Stones"},
}
# Armor kits are NOT used up: they stay on the gear piece until it's replaced (owner, 4 Dec), so their
# demand is once per piece (more when raid loot replaces gear), not every raid night.
INTERMEDIATE = {"Reagents", "Parts"}

# Owner: be careful around items used heavily to LEVEL professions. That demand is bursty (a wave of
# players hits a skill range at once) and fades as people reach 300, and levellers farm the same mats,
# so it isn't durable raid demand and its volume can fool the signals. The recipe data has no usable
# skill levels (every recipe reads 1-75), so this list comes from the standard 1-300 levelling paths.
LEVELLING = {
    "Blacksmithing": ["Rough Stone", "Copper Bar", "Coarse Stone", "Bronze Bar", "Silver Bar", "Heavy Stone", "Iron Bar", "Black Pearl",
                      "Green Dye", "Steel Bar", "Gold Bar", "Mithril Bar", "Solid Stone", "Truesilver Bar", "Thorium Bar", "Dense Stone"],
    "Engineering": ["Copper Bar", "Rough Stone", "Linen Cloth", "Coarse Stone", "Bronze Bar", "Wool Cloth", "Heavy Stone",
                    "Iron Bar", "Silk Cloth", "Mithril Bar", "Solid Stone", "Mageweave Cloth", "Thorium Bar", "Runecloth", "Dense Stone",
                    "Copper Tube", "Handful of Copper Bolts", "Bronze Tube", "Whirring Bronze Gizmo", "Mithril Tube", "Thorium Widget"],
    "Tailoring": ["Linen Cloth", "Bolt of Linen Cloth", "Wool Cloth", "Bolt of Woolen Cloth", "Silk Cloth", "Bolt of Silk Cloth",
                  "Mageweave Cloth", "Bolt of Mageweave", "Runecloth", "Bolt of Runecloth", "Coarse Thread", "Fine Thread",
                  "Silken Thread", "Heavy Silken Thread", "Rune Thread", "Gray Dye", "Red Dye", "Bleach", "Light Leather", "Black Pearl"],
    "Leatherworking": ["Light Leather", "Light Hide", "Cured Light Hide", "Salt", "Medium Leather", "Medium Hide", "Cured Medium Hide",
                       "Heavy Leather", "Heavy Hide", "Cured Heavy Hide", "Thick Leather", "Thick Hide", "Cured Thick Hide",
                       "Rugged Leather", "Rugged Hide", "Cured Rugged Hide", "Coarse Thread", "Fine Thread", "Silken Thread", "Rune Thread", "Gray Dye"],
    "Alchemy": ["Peacebloom", "Silverleaf", "Empty Vial", "Briarthorn", "Bruiseweed", "Mageroyal", "Leaded Vial", "Liferoot",
                "Kingsblood", "Goldthorn", "Khadgar's Whisker", "Sungrass", "Wild Steelbloom", "Stranglekelp", "Crystal Vial",
                "Dreamfoil", "Golden Sansam", "Blindweed", "Swiftthistle", "Earthroot", "Shadow Oil"],
    "Enchanting": ["Strange Dust", "Lesser Magic Essence", "Greater Magic Essence", "Soul Dust", "Lesser Astral Essence",
                   "Greater Astral Essence", "Vision Dust", "Lesser Mystic Essence", "Greater Mystic Essence", "Dream Dust",
                   "Lesser Nether Essence", "Greater Nether Essence", "Illusion Dust", "Small Glimmering Shard", "Large Glimmering Shard",
                   "Small Glowing Shard", "Large Glowing Shard", "Small Radiant Shard", "Large Radiant Shard"],
    "Cooking": ["Mild Spices", "Soothing Spices", "Hot Spices", "Small Egg", "Raptor Egg", "Giant Egg", "Stringy Wolf Meat",
                "Boar Ribs", "Mystery Meat", "Big Bear Meat", "Raptor Flesh", "Tender Wolf Meat", "Chunk of Boar Meat", "Lean Wolf Flank"],
    "First Aid": ["Linen Cloth", "Wool Cloth", "Silk Cloth", "Mageweave Cloth", "Runecloth"],
}
# levelling mats that ALSO have real use at 60 (raids, bags, endgame enchants/potions): flagged "mixed", not "main"
ENDGAME_TOO = {"Runecloth", "Bolt of Runecloth", "Thorium Bar", "Dense Stone", "Illusion Dust", "Large Brilliant Shard",
               "Dreamfoil", "Golden Sansam", "Rugged Leather", "Truesilver Bar", "Kingsblood", "Goldthorn", "Khadgar's Whisker",
               "Crystal Vial", "Mithril Bar", "Thick Leather", "Large Radiant Shard", "Hot Spices", "Soothing Spices"}
LEVELLING_PROFS = {}
for _prof, _items in LEVELLING.items():
    for _it in _items:
        LEVELLING_PROFS.setdefault(_it, []).append(_prof)
SKIP = {"SEASON OF DISCOVERY"}


def is_consumable(r):
    if r["profession"] == "Cooking":
        return r["category"] not in SKIP
    return r["category"] in CONSUMABLE.get(r["profession"], set())


def latest_prices():
    price = {}
    for f in sorted(glob.glob("data/prices/*.csv") + glob.glob("data/prices-bg/*.csv")):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                if r.get("min"):
                    price[r["item"]] = int(r["min"])
    names = json.load(open("data/market_items.json")) if os.path.exists("data/market_items.json") else {}
    names = names.get("items", names)
    files = sorted(glob.glob("data/market/*/*.csv.gz"))
    if files:
        with gzip.open(files[-1], "rt") as fh:
            for row in csv.reader(fh):
                if not row or not row[0].isdigit():
                    continue
                nm = (names.get(row[0]) or {}).get("name")
                if nm and row[1] and nm not in price:
                    price[nm] = int(row[1])
    return price


def tier(price):
    if price is None:
        return 0.5
    return 1.0 if price >= 10000 else 0.7 if price >= 2000 else 0.3


def build():
    recs = json.load(open("data/recipes.json"))
    recs = recs if isinstance(recs, list) else list(recs.values())
    recs = [r for r in recs if r["category"] not in SKIP and not r["profession"].startswith("Test")]
    price = latest_prices()
    product = {}
    for r in recs:
        product.setdefault(r["crafted"], r)
    # direct reagent score
    direct = defaultdict(float)
    detail = defaultdict(lambda: {"recipes": 0, "consumable_recipes": 0, "endgame_consumable_recipes": 0, "weight_consumable": 0.0, "weight_gear": 0.0, "top": []})
    for r in recs:
        cons = is_consumable(r)
        known = price.get(r["crafted"])
        for g in r["reagents"]:
            # product price unknown (gear isn't on the commodity AH): fall back on what the reagent itself
            # is worth, so cheap levelling leathers/cloths don't count as endgame just for being in many recipes
            if known is not None:
                tw = tier(known)
            else:
                rp = price.get(g["name"])
                tw = 0.5 if rp is None else 0.15 if rp < 500 else 0.35 if rp < 2000 else 0.6 if rp < 10000 else 0.9
            w = g["qty"] * (2 if cons else 1) * tw
            direct[g["name"]] += w
            d = detail[g["name"]]
            d["recipes"] += 1
            d["consumable_recipes"] += cons
            d["endgame_consumable_recipes"] += cons and known is not None and tier(known) >= 0.7
            d["weight_consumable" if cons else "weight_gear"] += w
            d["top"].append((w, r["crafted"]))
    # one level of indirection through intermediates (dyes, bolts, parts, ...)
    total = defaultdict(float, direct)
    for r in recs:
        if r["category"] in INTERMEDIATE or r["crafted"] in direct:
            passed = 0.5 * direct.get(r["crafted"], 0) / max(len(r["reagents"]), 1)
            for g in r["reagents"]:
                total[g["name"]] += passed
                if passed:
                    detail[g["name"]]["weight_consumable"] += passed * (detail[r["crafted"]]["weight_consumable"] / max(direct.get(r["crafted"], 1e-9), 1e-9))
                    detail[g["name"]]["weight_gear"] += passed * (detail[r["crafted"]]["weight_gear"] / max(direct.get(r["crafted"], 1e-9), 1e-9))
    tracked = set(price)
    cfg = json.load(open("config.json"))
    for grp in list(cfg.get("watchlist", {}).values()) + list(cfg.get("background", {}).values()):
        tracked |= set(grp)
    out = {}
    raw = {}
    for name in tracked:
        own = 0.0
        pr = product.get(name)
        own_cons = bool(pr and is_consumable(pr))
        if own_cons and (price.get(name) or 0) >= 2000:
            own = 6.0 * tier(price.get(name))  # a raid consumable is its own steady demand
        raw[name] = own + total.get(name, 0.0)
        lev = None
        if name in LEVELLING_PROFS:
            lev = "mixed" if (name in ENDGAME_TOO or own_cons) else "main"
            # main: most of the demand is skill-ups, so the recipe count overstates lasting demand
            raw[name] *= 0.8 if lev == "mixed" else 0.35
        d = detail.get(name, {"recipes": 0, "consumable_recipes": 0, "endgame_consumable_recipes": 0, "weight_consumable": 0.0, "weight_gear": 0.0, "top": []})
        wc, wg = d["weight_consumable"], d["weight_gear"]
        if own_cons and (price.get(name) or 0) >= 2000:
            cls = "Raid consumable"
        elif lev == "main":
            cls = "Profession levelling"
        elif raw[name] >= 3 and wc >= wg and d["endgame_consumable_recipes"] > 0:
            cls = "Raid supply chain"
        elif raw[name] >= 3 and wg > wc:
            cls = "Endgame crafting"
        elif raw[name] > 0.5:
            cls = "Levelling or low tier"
        else:
            cls = "Little use"
        out[name] = {"class": cls, "raw": round(raw[name], 2), "recipes": d["recipes"], "consumable_recipes": d["consumable_recipes"],
                     "endgame_consumable_recipes": d["endgame_consumable_recipes"],
                     "repeat_share": round(wc / (wc + wg), 2) if wc + wg else (1.0 if own_cons else 0.0),
                     "top_uses": [n for _, n in sorted(d["top"], reverse=True)[:5]], "consumable_itself": own_cons,
                     "levelling": lev, "levelling_profs": LEVELLING_PROFS.get(name, [])}
    ranked = sorted(raw.values())
    for name, v in out.items():
        below = sum(1 for x in ranked if x < raw[name])
        v["usage_score"] = round(100 * below / max(len(ranked) - 1, 1))
    return out


def build_info(u=None):
    """Short 'what is this item' facts for every non-gear item seen on the AH (dashboard: Price and supply).
    Writes data/lab/item_info.json: kind label, item class, what makes it, what it's used in."""
    import squeeze
    u = u if u is not None else json.load(open("data/lab/usage.json"))
    names = json.load(open("data/market_items.json"))
    names = names.get("items", names)
    cls_of = {v.get("name"): v.get("class") for v in names.values() if v and v.get("name")}
    recs = json.load(open("data/recipes.json"))
    recs = recs if isinstance(recs, list) else list(recs.values())
    recs = [r for r in recs if r["category"] not in SKIP and not r["profession"].startswith("Test")]
    made, used = {}, defaultdict(list)
    for r in recs:
        made.setdefault(r["crafted"], r)
        for g in r["reagents"]:
            used[g["name"]].append(r)
    want = {n for n, c in cls_of.items() if c not in ("Armor", "Weapon")} | set(u)
    out = {}
    for n in sorted(want):
        v = u.get(n, {})
        uses = used.get(n, [])
        by = defaultdict(int)
        for r in uses:
            by[r["profession"]] += 1
        cons = [r["crafted"] for r in uses if is_consumable(r)]
        top = v.get("top_uses") or []
        top = [x for x in top if x][:5] or list(dict.fromkeys(cons + [r["crafted"] for r in uses]))[:5]
        mr = made.get(n)
        e = {"k": squeeze.kind_of(n, cls_of.get(n), u), "c": cls_of.get(n)}
        if mr:
            e["m"] = [mr["profession"], mr["category"], [[g["name"], g["qty"]] for g in mr["reagents"]]]
            e["cu"] = is_consumable(mr)
        if uses:
            e["u"] = len(uses)
            e["uc"] = len(cons)
            e["by"] = dict(by)
            e["top"] = top
        if v.get("levelling"):
            e["lv"] = [v["levelling"], v.get("levelling_profs", [])]
        if v:
            e["s"] = v.get("usage_score")
        out[n] = e
    with open("data/lab/item_info.json", "w") as fh:
        json.dump(out, fh, separators=(",", ":"))
    return out


if __name__ == "__main__":
    u = build()
    os.makedirs("data/lab", exist_ok=True)
    with open("data/lab/usage.json", "w") as fh:
        json.dump(u, fh, indent=1, sort_keys=True)
    build_info(u)
    from collections import Counter
    print(Counter(v["class"] for v in u.values()))
    for n in ["Dreamfoil", "Frilled Lichen", "Heart of Fire", "Elixir of the Mongoose", "Dark Iron Bar", "Peacebloom", "Black Lotus", "Arcanite Bar", "Mightfish Steak", "Swiftthistle"]:
        if n in u:
            print(n, u[n]["class"], u[n]["usage_score"], u[n]["raw"], u[n]["top_uses"][:3])
