# CLAUDE.md: WoW Forever auction house tracker

> **Claude: read this whole file before answering questions about this repo or the market,
> and before changing anything.** When you change the code, config, data layout or how a
> metric is calculated, update the relevant section here **and** add a line to the
> Changelog at the bottom in the same commit. Keep it short and accurate; this file is how
> the next chat understands the project.

## What this is
A personal price tracker for **World of Warcraft: Forever** (Blizzard's level-60 game,
launched 4 Nov 2026; first raids, Onyxia's Lair, Hyjal Summit and the Barrow Deeps, open
9 Dec 2026). Every ~30 minutes it pulls the auction house from Blizzard's API, stores
prices, supply and full order books, and publishes a dashboard.

- Repo: `TobydracoX/forever-ah-tracker` (public)
- Dashboard: https://tobydracox.github.io/forever-ah-tracker/ (GitHub Pages, `main`, root)
- Market tracked: **US · Normal (PvE) ruleset · Alliance** auction house **#111**

## Owner context
- Hunter (Beast Mastery while levelling), Alliance, US Normal. Level 52 (9 Dec). Herbalism 225 + **Alchemy 300 (9 Dec)** (dropped Skinning for
  Alchemy on 6 Dec; may add Enchanting later). Transmute: Arcanite at 275 (recipe 5g, Alchemist
  Pestlezugg, Gadgetzan). Alchemy margin scan 6 Dec 08:04Z: Arcanite transmute ~+17g/craft,
  Undeath to Water ~+5.5g, Fire to Earth ~+2.5g (all transmutes share ONE cooldown, ~2 days on Forever; Undeath to Water recipe costs 159g, so it's never worth it over Arcanite);
  Titans flask ~+4.8g; volume elixirs only ~0.2-0.5g each (Greater Fortitude, Frost Prot). Limited play time. Interested in raid
  consumables, scarce materials, and supply/volume-based trading.
- **Trading style (1 Dec):** quick flips and repeat, not holding thin items for multi-gold prices;
  plays squeezes on thin items (Black Pearl, +10g 81s) and holds raid consumables into raid week.
  Real trades and open positions are in the **Trade log** (`data/journal/trades.json`,
  `notes/trade_journal.md`): holding 19 Elixir of the Sages @ 42s 77c (sold 4 for 3g 56s on 2 Dec), 15 Elixir of the Mongoose
  @ 78s 67c (5 @ 74s + 10 @ 81s), 5 Major Mana Potion @ 1g 15s, 21 Globe of Water @ 4s 49c (6 Dec). Powerful Mojo flip closed 7 Dec: 20 @ ≈37s sold @ ≈65s, ≈ +4g 95s. Update them when the owner buys or
  sells. **Since 10 Dec the owner holds nothing and asked to stop tracking holdings** ("my execution is good"): don't list holdings in scans or ask about fills; only log a trade if they report one. Asked about TradeSkillMaster: advised skipping it for now (steep setup, edge is speed at
  the AH, limited playtime); Auctionator if anything, plus Squeeze watch to know when to log in.
  A friend also trades (Burning Charm squeeze, below).
- Prefers small, checkable steps; wants data kept forever; dashboard kept uncluttered
  (extra items tracked in the background, not shown).
- Timezone: America/Halifax (UTC−4). Talk to them in local time.

## How it runs
1. **Trigger:** cron-job.org POSTs GitHub's workflow_dispatch API at **:23 and :53** every
   hour (`https://api.github.com/repos/TobydracoX/forever-ah-tracker/actions/workflows/collect.yml/dispatches`,
   body `{"ref":"main"}`, header `Authorization: Bearer <fine-grained PAT, Actions: read+write,
   this repo only, no expiry>`). GitHub's own `schedule` in the workflow rarely fires for this
   repo (it did on 16 Dec 09:52 UTC, overlapping the cron-job.org run), so cron-job.org is the real scheduler. If runs stop with 401/403, the PAT was
   revoked or lost access and needs regenerating and pasting into cron-job.org.
2. **Workflow:** `.github/workflows/collect.yml` runs `python collect.py` (standard library
   only) with secrets `BLIZZARD_CLIENT_ID` / `BLIZZARD_CLIENT_SECRET`, then commits `data/`
   as "price-bot" with message `Prices <UTC time>`.
3. **Snapshots:** Blizzard publishes a new auction snapshot about once an hour, at about
   **:26 UTC** until 1 Dec and about **:04 UTC** since 1 Dec 13:04 UTC; it arrives ~1 hour stale. Each snapshot is stamped with
   Blizzard's `Last-Modified` time; if it was already recorded, the run saves nothing
   (so extra runs are harmless). Expect one new snapshot per hour, normally picked up by
   the :53 run.

## Blizzard API facts (Forever is undocumented; these were found by players and verified here)
- Namespaces: `dynamic-forever-us`, `static-forever-us` (also `profile-forever-us`).
- No realms; **rulesets** instead: 1 PvP, 2 Normal, 3 Roleplay, 15 RP-PvP.
- `/data/wow/ruleset/{id}/auctions/` (trailing slash required) lists the same 15 houses for
  every ruleset: five each named "Alliance Auction House", "Horde Auction House",
  "Blackwater Auction House". The API does **not** say which ruleset a house belongs to
  (every ruleset returns identical data). They come in Alliance/Horde/Blackwater triplets:
  110/113/116, **111/114/117**, 112/115/118 (empty), 119/120/121, 123/124/125.
  **US Normal Alliance = 111**: outof.games labels it so, and wowfah.com's US Normal
  Alliance prices matched house 111 exactly (26 Nov). `diag_houses.py` (Actions →
  "Compare auction houses") writes lowest prices per house to `data/house_compare.json`.
- Per house: `/auctions/{house}` (non-commodity items, response includes `ruleset`) and
  `/auctions/{house}/commodities` (stackables: herbs, potions, etc., with `unit_price`).
- Item lookup: `/data/wow/search/item?name.en_US=…` in the static namespace (paginated;
  common words need several pages). Known IDs can be pinned in `config.json` → `item_ids`.

## Files
| Path | What |
|---|---|
| `collect.py` | The collector. Resolves item names → IDs, picks houses, downloads listings, writes everything below. |
| `config.json` | Settings: `region`, `ruleset_id` (2), `faction`, `house_ids` ([111]), namespaces, `item_ids` (pinned IDs), `watchlist` (shown on dashboard), `background` (collected, not shown), `recipes` (craft-or-buy, currently empty), `favorites` (optional default stars), news feeds/keywords. |
| `index.html` | The whole dashboard (single file, Chart.js from jsDelivr). |
| `notes.json` | Owner's own events `{date, title, items[], link?}`; shown as chart lines. |
| `data/prices/YYYY-MM.csv` | Hourly rows for **dashboard** items. |
| `data/prices-bg/YYYY-MM.csv` | Same format, **background** items. |
| `data/ladders/YYYY-MM/<ts>.json.gz` | Full order book for **every** tracked item, one file per snapshot (never rewritten). |
| `data/ladders-dash/YYYY-MM/<ts>.json.gz` | Small copy for the dashboard: dashboard items only, price levels ≤ 3× floor. |
| `data/market/YYYY-MM/<ts>.csv.gz` | **Whole-market scan:** one row per commodity on house 111 each snapshot, plus every non-stackable item of class **Recipe** (recipes, patterns, formulas, plans, schematics; from 26 Nov 03:xx local); gear is looked up and cached but not saved: `item_id,min,median,p25,qty,listings` (copper). No order books. Started 26 Nov 2026. |
| `data/market_items.json` | Item id → `{name, class}` for every item seen on the house, gear included (the dashboard search hides Armor/Weapon) (looked up via `/data/wow/item/{id}`, cached). |
| `data/background_auto.json` | **Auto-tracked items** (owner, 1 Dec: "track all the useful metrics for every item"): `{built, rule, items: {name: [ids]}}`, rebuilt about daily by `collect.build_auto()` from the latest market scan + `data/lab/item_info.json`: traded (≥ 5 auctions, ≥ 50c) and used up / in a used-up recipe / in 5+ recipes; recipes, quest items and gear excluded. 563 items on 1 Dec. They get the full treatment (prices-bg rows with est_sold/posted/wall5/floor, ladders) under category "Auto: useful items" (in manifest `background_categories`). Newly added items get blank est_sold/posted on their first snapshot. `brain.load()` skips them, so Bots A–D, test bots 1–4 and the lab keep their universe; Squeeze watch and the dashboard use them. |
| `data/manifest.json` | What the page loads: months, categories, background_categories, ladder file list (last 31 days), market file list (last 8 days), missing names, `last_snapshot`, `updated` (last run time). |
| `data/items.json` | Name → item IDs cache. |
| `data/state.json` | Last snapshot's listing IDs/qty/time_left (for "est. sold" and new-listing counts). **Since 1 Dec it lives on the `state` branch** (one commit, force-pushed by the workflow: "Restore listing state" before collecting, "Save listing state" after), not on main: it changed completely every hour and was 13.6 MB of main's 39 MB history. Ignored on main (`.gitignore`). If it's missing, `collect.py` falls back to `manifest.json` → `last_snapshot` so a snapshot is never recorded twice (est. sold/posted for that one snapshot are skipped). |
| `data/houses.json`, `houses_raw.json`, `ruleset_raw.json`, `house_breakdown.json` | Diagnostics: house list and per-house stats of the latest snapshot. |
| `data/events.json` | Market-relevant news (Wowhead RSS, filtered). |
| `data/recipes.json` | Every profession recipe in Forever (2,495): profession, skill category, crafted item, reagents with quantities. From `recipes.py`. |
| `data/reagent_uses.json` | Item name → `{recipes, by_profession, used_in[]}`: how many recipes use it and which. 588 reagents. |
| `brain.py` | Signal scoring + paper-trading bots (standard library). `collect.py` calls `brain.run()` after each new snapshot; it replays every snapshot newer than `data/brain/state.json` → `last_ts`. `python brain.py --rebuild` wipes `data/brain/` and replays all history (do this after changing bot or signal rules, then commit `data/brain/`). `python brain.py --scan` rewrites only `data/live/setups_now.json` for the newest snapshot without trading. |
| `data/brain/summary.json` | What the dashboard's Bots section reads: each bot's value, return, closed trades, win rate, open positions; signal scorecard per market state (24h/72h right/wrong rates, average move); random-item baseline; latest 40 signals. |
| `data/brain/trades.csv` | Every bot trade: `ts,bot,side,item,qty,price,value,reason,pnl` (copper). |
| `data/brain/equity.csv` | Each bot's value every snapshot: `ts,bot,equity,cash,open`. |
| `data/brain/signals.csv` | Fully scored signals (after 72h): state, expected direction, price at signal, units listed/usual, bought/posted 24h, price and result at 24h and 72h. Open signals live in `state.json`. |
| `data/live/` | **Live bots** (`config.json` → `live_bots`: name, `start_gold`, `strategy`). Same files as `data/brain/` (state.json, summary.json, equity.csv, trades.csv). Created 1 Dec 2026 06:26 UTC with 25g each and no strategy. `--rebuild` never touches it; a live bot only acts on snapshots after its `created` time. Add a strategy by writing a function in `brain.py` → `LIVE_STRATEGIES` and putting its name in the bot's `strategy`. |
| `data/live/setups_now.json` | What the **Watchlist** tab reads (rewritten every snapshot): for each strategy, items where every check passes (setup) or all but one (watch), with the checklist `[label, passed, value]`, depth floor, strength; `confluence` = item → number of strategies with a full setup; `open` = latest logged setups with 24h/72h results so far. |
| `data/live/setups.csv` | Every new full setup (once per strategy + item per 24h), taken by a bot or not, with its numbers (floor, z, z_prev, listed_vs_usual, sell-through by day, wall clear hours, days of supply, price vs 7-day VWAP, bought 24h) and the price/return 24h and 72h later. Rows are written once the 72h result is in; open ones live in `state.json`. **Use this to grade setups.** |
| `data/live/watch_log.csv` | Bot watchlist events: `ts,bot,item,event (added/bought/dropped),met,total,missing`. |
| `data/live/positions.csv` | Every closed live-bot position: bot, strategy, item, entry/exit time, hold hours, units, cost, proceeds, P/L, return, exit and entry reason, plus the same entry numbers (`f_*`). For grading similar positions later. |
| `data/brain/state.json` | Bot cash/positions, previous state per item, open signals, baseline counters. |
| `usage.py` | **Item usage scores** → `data/lab/usage.json` (refreshed by `brain.py` when older than a day). For every tracked item: class (Raid consumable / Raid supply chain / Endgame crafting / Levelling or low tier / Little use), `usage_score` 0–100 (percentile), recipes, used-up (consumable) recipes, repeat-demand share, top uses. Recipes whose product is used up (potions, elixirs, flasks, oils, food, bandages, explosives, weapon stones; not armor kits, which stay on the gear) count double; product tier from its AH price (≥1g endgame, ≥20s late), or the reagent's own price when the product is gear; intermediates (dyes, bolts, parts) pass half their score down. Owner: weigh real USAGE when buying reagents/ingredients. Owner: **be careful around items used heavily to level professions** — `LEVELLING` list (from the standard 1–300 paths; the recipe data has no real skill levels): `levelling: "main"` = mostly skill-up demand (score ×0.35, class "Profession levelling"), `"mixed"` = skill-ups plus real use at 60 (Runecloth, Thorium, Dreamfoil, Kingsblood… score ×0.8, flagged). That demand comes in waves and fades as people reach 300, and levellers farm the same mats, so volume overstates lasting demand. Test bots skip "main" items (`avoid_levelling`, default on); lab has a `nolevelling` universe; Watchlist cards tag them. |
| `data/lab/item_info.json` | Written by `usage.build_info()` (with usage.json): for every non-gear item seen on the AH, `k` kind label (same as Squeeze watch), `c` item class, `m` [profession, category, reagents] if crafted, `cu` used up, `u`/`uc`/`by`/`top` recipes it's used in, `lv` levelling flag, `s` usage score. Shown as the item description under Price and supply. |
| `lab.py` | **Strategy lab**: replays history with ~1,500 strategy variants (9 families × parameter grids × 3 universes: all liquid / usage ≥ 60 / raid chain, + usage-weighted ranking, trailing stops, 20 random controls, 18 raid-basket variants) using the live bots' exact rules (order-book fills, next-hour sell fills, house rules, watch-before-buy, 25g start). Writes `data/lab/results.json` (families, universes, parameter sensitivity, top 30 by consistency across both halves, baskets, market drift, random baseline, caveats) and `data/lab/strategies.csv` (every variant). Re-run by `brain.py` about once a day; by hand: `python lab.py` (~30s). |
| `notes/trade_journal.md` | **Owner's real trades** (in game, not bots): setup, timeline, sales, profit, lessons. Also `data/journal/trades.json` (structured copy: totals, play type, speed, timeline, sales with times, hourly snapshots) → dashboard **Trade log** tab. Add new trades to both when the owner reports them. Sale times = mailbox screenshot time − (60 − minutes left). |
| `squeeze.py` | **Squeeze watch** (owner, 1 Dec) → `data/live/squeeze.json`, run by `brain.py` after every snapshot (~4s). Whole market from `data/market/` (depth floor + measured buying for tracked items), recipe/gear/quest/container classes skipped, usual auctions ≥ 10. **Lifted** = floor ≥ 2× its 24h median and p25 ≥ 1.5×, listings ≤ 1.2× before (not flooded), within 6h, pre-lift floor ≥ 1s, ≥ 20 gone/day. **Unwinding** = lifted in last 12h, now < 70% of peak but > 1.15× before. **Loaded** = cost to buy everything up to 1.75× the floor ≤ 20g (exact from the ladder, else estimated from quartiles), floor ≤ 1.05× 7-day median, ≥ 20 gone/day; sorted by past squeezes (floor ≥ 2.5× trailing 24h median with the cheap end actually taken) then lift cost. Shown in Watchlist → Squeeze watch. |
| `alerts.py` | **Holding alerts** (owner, 2 Dec): `python alerts.py` prints JSON alerts for open Trade-log positions that, at the newest snapshot, just got **lifted** (depth floor ≥ 2× its prior-24h median, not already at the snapshot before) or just crossed **2× cost** after the 5% cut. Fires only on the snapshot where it newly happens, so the hourly scheduled task ("Holding squeeze alerts", runs ~:3x past each hour after the :23 collector run) never repeats itself; it messages the owner only when the list isn't empty. `--at <snapshot ts>` replays a past snapshot (e.g. Sages lift 2026-12-02T01:04:54Z). Also **buy targets** (`data/journal/targets.json`: item, `at_or_below` copper, why): a "target" alert fires the first snapshot the depth floor drops to or below the owner's price (works for items not held). **Supply watch** (`supply_watch` in targets.json, 9 Dec): "supply_turn" alert fires the first snapshot where, over the last 6h, posted ≤ 1.1× bought, listed ≤ `max_listed` and depth floor ≥ `min_floor` (stockpiles stopped dumping). Black Lotus: ≤ 250 listed, ≥ 14g; replayed over 200 past snapshots it fired 3 times (4 Dec 00:05 and 11:04, 7 Dec 05:04 Halifax), and after the 4 Dec ones the price still fell, so it's a fact alert, not a signal. Targets set 4 Dec: Powerful Mojo ≤ 1g 20s (lowered to ≤ 33s on 6 Dec), Arthas' Tears ≤ 25s, Black Pearl ≤ 13s. |
| `backfill_flow.py` | One-off: fills `posted`/`wall5` in the price CSVs from `data/ladders/`. Safe to re-run. |
| `recipes.py` + `.github/workflows/recipes.yml` | Recipe crawler, run by hand (Actions → "Update recipe data") after patches. |

**Nothing is ever deleted.** All history stays in the CSVs and ladder files, plus git history.

### CSV columns (`data/prices*/YYYY-MM.csv`)
`ts` (Blizzard snapshot time, UTC), `item`, `min` (lowest buyout per unit, **copper**),
`median` and `p25` (quantity-weighted, copper), `qty` (units listed), `listings`,
`est_sold`, `min_gold`, `median_gold` (readable, e.g. `13g 80s`), `posted` (units in
listings new since the previous snapshot: exact, from listing IDs) and `wall5` (units listed
within 5% of the lowest price). 10,000 copper = 1 gold. `posted`/`wall5` were added 1 Dec and
backfilled from the ladder files with `backfill_flow.py` (blank before 25 Nov 22:26 UTC).
`floor` = **depth floor**: the cheapest price with at least max(5 units, 2% of all units
listed) at or below it (added + backfilled 1 Dec). All signals use it instead of the single
lowest listing.

### Ladder files (`.json.gz`)
`{"ts", "items": {name: {"ladder": [[unit_price_copper, qty, listings], ...] (sorted by price),
"depth": {units_within_5pct, units_within_10pct, gold_to_lift_10pct, avg_listing_size,
price_levels, new_listings, new_units, units_by_time_left}}}}`.
Dashboard copies use `{"l": [...], "above": [qty, listings]}`. Recording started
**25 Nov 2026, 22:26 UTC** (prices started 17:26 UTC the same day).

## Metric definitions
- **Est. sold:** units in listings that disappeared since the previous snapshot while they
  had `LONG` or `VERY_LONG` time left, plus partial stack decreases. Cancellations look the
  same, so it's rough.
- **Supply 1d / 3d / 7d:** average units listed over the last 24h vs the average over the
  24h ending 1, 3 or 7 days earlier (% change). Not a per-day average.
- **Change 1d:** same as Supply 1d in units.
- **Price 1d / 3d:** same comparison on the lowest buyout.
- **Market state** (3d if available, else 1d): Squeeze = supply ≤ −10% and price ≥ −3%;
  Sellers backing off = supply ≤ −10% and price falling; Undercut race = supply ≥ +10%
  and price ≤ −3%; Sellers chasing price = supply ≥ +10% otherwise; else Steady.
- **Signals in the items table:** Cheap vs last 7 days (lowest ≤ 0.9 × 7-day median of
  lows), Pricey (≥ 1.15×), Supply falling 3+ days (daily medians), Holding high 3 days,
  Cheaper to craft (materials < 0.85 × product).
- z-scores (dashboard and bots) floor the spread (MAD) at 2% of the median so a price that barely moves can't produce absurd readings.
- **Supply and demand stats (dashboard tiles + Volume columns, all over the last 24h):**
  Bought/h = est. sold ÷ hours; Posted/h = `posted` ÷ hours (estimated from the change in
  units listed + est. sold where `posted` is blank); **Net flow** = bought − posted (the
  chart shows it rolling over 24h; above 0 = pile being drained; it is usually negative
  because unsold listings expire and cancel-and-repost counts as both bought and posted);
  **Sell-through** = bought ÷ posted; **Days of supply** = units listed ÷ bought per day;
  **Wall clears in** = `wall5` ÷ bought per hour; **Avg price paid (VWAP)** = Σ(hourly
  lowest price × units bought that hour) ÷ units bought; **vs normal range (z-score)** =
  (lowest now − 7-day mean of lows) ÷ 7-day standard deviation (needs ≥24 snapshots).
- **False-positive guards (1 Dec, owner's request):** (1) signals use the depth floor, not
  the lowest buyout, so a lone cheap or odd listing can't fake a move; (2) Big movers hides
  moves seen in only one snapshot ("Hide 1-hour blips", on by default; "Held" column = hours
  in a row) and items that usually have < 5 listings ("Include thin markets", off by
  default); (3) a listings drop is labelled Bought out / Sold out only if est. sold over the
  last 6h explains ≥ half of it, otherwise "Pulled or expired"; (4) the z-score uses median
  and MAD of the 7-day depth floor vs the median of the last 3 snapshots; (5) Cheap/Pricey
  flags and Volume price columns use the depth floor (flags: median of last 3 vs 7-day
  median); (6) `brain.py`: prices = depth floor, a market state must show in two snapshots
  in a row before it counts as a signal, liquid items need ≥ 5 usual listings; (7)
  `collect.py` skips a snapshot whose watched listings are < 50% of the previous one (likely
  an incomplete Blizzard file) and logs it.
- **Order book walls:** a price band holding ≥ 3× the median band and ≥ 15% of that hour's
  units (Bought view: ≥ 4× and ≥ 30%).

## Dashboard sections (index.html)
Layout (Dec 1): sticky header with **tabs** (Market, Trading, Inventory, Playbook, News,
Watchlist (views: Watchlist, Squeeze watch), Trade log, Bots) and a **theme picker** (system, Light, Beige, Sage, Dark, Midnight; localStorage
`ah-theme`, set on `<html data-theme>`). Each tab shows one view at a time, chosen from a **View**
dropdown (plus "Show all on this page"); views are defined in `VIEWS` in index.html and
a card can appear in several (Market → Big movers shows Big movers with the Price and
supply chart and the **Volume profile** card below it (owner, 1 Dec: volume profile instead of the order book there; the Order book heatmap is its own view); Trading → Price and supply / Craft or buy); the URL hash is `#page/view` and the
last page/view is remembered (`ah-page`, `ah-views`). Cards carry `data-page`; clicking an
item row anywhere opens Market → Price and supply. Fold buttons are hidden. Each tab has a
decorative accent color (`--pa`/`--pa2` on `<html data-page>`: Market blue/teal, Trading
orange/amber, Inventory teal, Playbook purple, News amber, Bots pink): page banner, card top
border, tab underline, selected buttons, tiles, table headers. Big movers "What happened"
labels are colored pills. Chart series
colors stay on the validated sets (`--s1..--s4`, light and dark); themes only change
surfaces, text, borders and accents. Theme changes call `redrawAll()` to rebuild charts.

**Watchlist** tab (URL `#watchlist`, card `setups`, `data/live/setups_now.json`): one card per bot with its own watchlist (Ready / Holding / Watching, checks passed bar, hours watched, missing checks), clicking an item (in a bot card, or "chart" in the table) opens a **quick chart** popup (lowest buyout, depth floor, 7-day avg paid line, units listed + units bought bars, key tiles, 24h/3d/7d/All, Open full chart); then a stats strip (buy setups, watch, confluence),
table of setups and watch items per strategy (status, checks passed, how many strategies
agree, depth floor, which checks are missing, which bot holds it); click a row for the full
checklist with values; filters by strategy, setups/watch, search; plus watchlist activity (started watching, bought, stopped
watching) and the log of recent setups with whether a bot took them and the 24h/72h result.

**Bots** tab: **Bots to follow** view first (owner, 9 Dec; `drawFollow()`, card `follow`): pick bots (chips, saved in localStorage `ah-follow-mode` = picks/top3 and `ah-follow-picks`; default picks Bot B, Bot C, Test 2, Test 3) or 'Top 3 by return'; summary table, **Where they agree** (items held / bought in 48h / watched by 2+ of the shown bots), and per bot: holding, last 6 buys, watching (A–D from `setups_now.json` → `bot_watch` with checks met and what's missing; test bots from `watch_items`). Items open the quick chart. Then **Live trading** (default): stats strip, one colored card per
live bot (balance, P/L, strategy, cash vs locked, win rate, sparkline of balance), holdings
table, raid basket line, live trades table, from `data/live/`. **Test bots (lab strategies)** view: Test 1–4 cards, stats, holdings and trades (moved out of Live trading, 1 Dec; Live trading shows Bots A–D only). **Bot detail** (click any bot card, main or test): headline numbers, how it trades (entry checklist, exits, house rules; `STRAT_INFO` / `testInfo()` in index.html mirror brain.py `checks_for`/exit rules and lab.py `own_checks` — update both together), balance chart with buy/sell markers, open positions, watching now, closed positions (positions.csv), every trade; item names open the quick chart. **Strategy lab (simulations)** view: caveats, drift/random baseline, family table (click to filter), usage-universe comparison, top 30 most consistent strategies, per-setting sensitivity for a chosen family, raid baskets, searchable item usage scores (from `data/lab/`). **Backtest on past data** (hidden behind the View dropdown, `data/brain/`): five paper-trading bots, each started with
100g on 25 Nov (history replayed): Squeeze rider, Drain & refill, Dip buyer, Raid prep
(basket + dates in `config.json` → `bot_events`), Coin flip (random control). Rules: buy at
lowest buyout + 2%, at most 10% of units listed, 20g per trade, max 6 open; sell at the
lowest buyout minus the 5% cut, at most a quarter of that hour's est. sold (min 1); value =
cash + holdings at the 3-hour median lowest buyout after the cut; stops/targets compare
price to entry price. The section shows bot cards (click for holdings and last 15 trades),
a value-over-time chart, and the **signal scorecard**: each time a liquid item (≥10s,
≥50 est. sold/24h) ENTERS a market state (max once per item+state per 24h) it's a
prediction (Squeeze / Sellers backing off → up; Undercut race / Sellers chasing price →
down), scored at 24h and 72h against the 3-hour median price: right if it moved >2% the
predicted way, wrong if >2% the other way, else flat. Baseline: every liquid item sampled
daily at 00 UTC, so "vs random" = hit rate minus the base rate of that direction.

Health warning at the top (shown if the last run is > 2h old, or the newest Blizzard
snapshot is > 3h old). **Big movers** (first card): every dashboard and background item
(optionally the whole market) whose latest-snapshot price or units listed differs from
its median over the last 24h/3d/7d by at least N%; filters for scope, metric (price /
price or listed / units listed), direction, period, min %, min usual price (default 10s),
min usual listed (default 10), search; sortable; "What happened" label (Bought out =
price up + listings down, Dumped = price down + listings up, Price jump/drop, Flooding,
Drying up, Sold out); top 20 with Show all; row click opens the chart. Item picker (★ Favorites group first, then searched items, then
categories) with ☆ favorite and a **search box over every tracked item**: dashboard,
background (loads `prices-bg`) and whole-market items (loads the last 8 days of
`data/market` files; prices and supply only, no order book, no est. sold); tiles in two rows, **Price** (lowest, median now/24h/7d, avg price paid 24h,
vs normal range) and **Supply and demand** (units listed, bought/h, posted/h, net flow 24h,
sell-through, days of supply, wall clears in), price chart with event lines, supply chart,
rolling 24h net flow chart, **Order book** heatmap
(Listed/Bought, 24h/3d/7d, walls in orange, floor line, dashed purple **ceiling** line = price with 80% of all units listed at or below it, "Listed now" depth bars),
**All items** table (category chips, ★ Favorites, sortable), **Volume** table (also bought/h, posted/h, net flow, sell-through, days of supply, wall
clears, avg paid 24h, vs normal; group,
shrinking/growing, period, min %, min listed, search, include background items),
**Inventory** (owner logs buys, **harvested** items (auto-priced at the current lowest buyout, i.e. opportunity cost) and sells: running average cost, holdings, value at current lowest buyout after an adjustable AH cut (default 5%), open and realized profit; Edit on a holding adds a "Set holding / avg cost" (`adjust`) entry that overrides quantity and average cost from that time on; Edit on any transaction changes it in place; stored in localStorage key `ah-inventory`, with Export/Import JSON), **Playbook** (the owner's rules below, written out, plus how to read the supply and demand numbers and the false-positive guards), Craft or buy, Events. Every section has a Minimize/Expand button (plus Collapse all / Expand all at the top); which sections are folded is remembered in localStorage. Category colors: herb tiers share one purple hue; green/red are
reserved for price up/down. Favorites live in the browser's localStorage.

## Answering questions about items (owner's standard)

**No price signals (owner's rule, Nov 30).** Don't tell the owner a price is "up X%" or
"down X%" as if that were the reason to act, and don't make calls like "it already ran
up, don't chase" or "it's rising, buy". Price changes are context only, never the
recommendation. Base every buy/sell/hold/farm recommendation on **supply and demand
mechanics** plus **upcoming events**:
- **Demand = the measured numbers first.** Lead with them, from the tracker:
  - units listed now, and the usual level;
  - units bought per hour and per day (est. sold, noting it includes cancels);
  - **days of supply** = units listed ÷ units bought per day (how long the current pile
    lasts at today's pace);
  - **refill speed**: new units posted per hour, and how fast listings recover after a
    buyout.
  Only after those, add why buyers buy it (recipes, used up each raid or not, who buys).
- **Supply:** where it comes from (herb/skill level, zone, drop rate, cooldowns), how
  many people can produce it, and how fast listings refill after a buyout.
- **Balance:** listings vs units sold per day; walls at the lowest price; whether
  supply is building ahead of demand or being drained.
- **Events:** raid openings and resets (first raids Dec 9, 2026), new patches and
  content, holidays and weekends. Say how each event shifts demand or supply, and time
  sell/buy windows around it.
Then give a concrete price recommendation (a price to buy at or under, or to list at)
justified by those mechanics.
**Be decisive (owner, 4 Dec):** "you're decent at spotting items, but you hesitate so much on the buy
signals… I should have bought the things" (missed Powerful Mojo at ~1g 9s; it hit 1g 69s within ~2h).
When asked about a buy, lead with a clear call: **Buy / Buy small / Wait / Skip**, with a size in gold and
an entry price, then the risks in one or two lines. Still mechanics-based (no "it's going up" calls), but
don't bury the answer under caveats.
**Scans = tables, no calls (owner, 4 Dec 11:21):** "dont tell me signals unless i ask.. make a table with the
items you think i should look at, i will look, if i like it ill ask your opinion." For "anything stand out /
scan the market" questions: give a table of items to look at with the facts (price, usual, listed vs usual,
bought/posted, what it's used for) and no Buy/Skip calls. Give the decisive call only when the owner asks
about a specific item. Alerts report facts only, no call.
When the owner asks about an item, cover these, using this repo's data first:
1. **What it is and where it comes from** (herb/ore/drop/crafted; zone or level range; gatherer skill).
2. **How many recipes use it** and in which professions, from `data/reagent_uses.json`
   (and *indirect* uses: e.g. Frilled Lichen → Cerulean Dye, which is in 131 recipes).
3. **Tier: leveling, mid, late or endgame?** Judge by the level of what it makes.
4. **Repeat customers?** Is what it makes used up (potions, elixirs, food, oils, enchants =
   recurring demand) or bought once (gear, bags, profession leveling = demand that fades)?
5. **Current market** from the CSVs: lowest/median price, units listed, listings, trend and
   Market state; compare to similar items.
6. **Verdict for the owner**: sell now, hold, bank for Alchemy, or farm more, with the reason.

**Demand themes: always walk the whole supply chain.** When the owner asks about a theme
(fire resistance, raid prep, a new dungeon, a holiday), list every input behind it, not
just the ones they can farm or craft, with the current price and usual price for each,
and flag any that are cheap right now. (Lesson, Nov 26: asked about fire resistance, we
covered Fire Protection potions and Dreamfoil but missed Heart of Fire, which sat at
70–80s overnight and jumped to 3g the next morning.) Also check the Big movers section
before answering any "what's happening in the market" question.

## Owner's trading logic (use it when analysing)
- **Volume leads price.** Supply shrinking for days while price holds or rises → demand
  exceeds supply → likely impulse up. Supply growing while price falls → undercut race
  to the bottom. Bottoms show when rising supply turns down and price stops falling.
- **Drain and refill:** a pile gets bought out, reappears higher, drains again; repeated,
  that preceded Black Lotus going ~50g → 350g in Classic.
- **Look at weeks, not days.** 1d is noise (one whale or one bad buyer), 3d a hint, 7d+ the
  signal. Always ask *why* volume is changing.
- **Bubble warning:** in a bubble, volume shrinks because everyone's buying; when it pops,
  volume spikes and price drops. Clues: price far above cost to craft/farm, growth faster
  than real use, a few huge listings (high avg listing size), parabolic chart.
- **Weekly/daily rhythm (EU materials index, 11–25 Nov):** strong daily cycle, about ±6%
  (cheapest late evening when farmers list, priciest around midday); weekends ~3% cheaper
  for materials, Monday priciest. Two weeks only: unconfirmed for US and for single items.
- **Thin-item squeezes and undercut cascades (owner's live trade, Black Pearl, 1 Dec 2026):**
  owner bought pearls ~11s (30 Nov night), lifted the cheap end on 1 Dec ~16:05 Halifax so the
  floor sat at 65–80s, laddered small stacks and sold several at ~80s. Then the cascade, all
  within ~15 min: 80.69 → 80.60 → 80.30 → 61.94 (16:22) → 49 (16:23) → 22 (16:27, ~20 min from the top). Owner kept 4 units (avg 11s) as a weekend lottery after selling most at ~80s. Owner's count from the in-game AH: 2–4 sellers in the cascade (the API has no seller names, so this can't be measured here). Then at ~16:28 someone bought everything under 60s again: floor 61s (1 unit), rest 80s+ — a second squeeze minutes after the cascade (buyers treating 22–60s as cheap vs the 80s listings). 17:04 snapshot: floor 35.5s, 610 listed (5× pre-squeeze) in 225 auctions / 43 levels, 353 posted that hour, 0 bought — sellers piling in after the squeeze. 17:32 (owner, in game): floor 18s with a thick band of supply 18–20s — about 1.5h from 80s back to ~1.5× the pre-squeeze floor. Owner's read:
  - It's a squeeze, not demand: one or a few players with a similar avg cost play the same
    item; no real buying underneath (normal buying is at 11–13s).
  - **Buyers read the order book, not history:** they buy what *looks* cheap vs the listings
    above it (e.g. 49s under 60–80s) and try to resell higher, so mid-cascade units still sell.
  - Aggressive undercuts invite deeper undercuts; small steps (≈1–2s) slow the race. Whoever
    sells into the real buyers first wins; holders get greedy and the price retraces.
  - Owner's goal: quick profit and repeat (got ~7× on the first units), not holding thin items
    for multi-gold prices.
  - **Burning Charm, same night (owner's friend, bought ≈3s, didn't sell):** Mon 30 Nov floor
    ≈3–3.5s with ~1,000 listed; squeeze Tue 00:26–02:26 Halifax (listed 1,236 → 337 with 15
    auctions at 01:26, floor 9.4s → 15.5s peak at 02:26); sellers reloaded to 1,085 listed by
    03:26; floor held ≈12s until ~10:00, then bled to 8–9s by 15:00–16:00 (913 listed). A much
    slower unwind than pearls (≈14 h vs 20 min) — the selling window above 4× cost was ~8 h,
    mostly overnight.
  - **Who runs squeezes (1 Dec discussion):** mostly a few players doing a deliberate "market
    reset" (buy out the cheap end of a thin book, relist high, sell to whoever needs it before
    undercutters arrive; TSM makes it easy). Evidence: the pearl book at 15:04 cost only ~15g to
    clear, and the same thin items squeeze repeatedly (Black Pearl 3× in 7 days). Some are natural
    (a crafter needing 30–40 Red Dragonscale clears the book). Holders who lose anchor on the
    peak; the price that matters is the pre-squeeze level where real buyers buy.
  - **Perfect Deviate Scale (1 Dec, 18:00–18:54):** someone bought the book down (126 listed at 17:04 → 42 at
    18:04 → zero ~18:20); owner bought ~6 at ~11–15s, then listed half in the squeezer's range: zero buyers.
    Only 2 leatherworking recipes use it, so nobody needs it at a premium. Lesson: a squeeze needs real
    buyers underneath (pearls had ~1,000/day); the scanner's 'gone per day' for untracked items wasn't
    real demand. Owner aiming to exit at break-even.
  - **Red Dragonscale (4 Dec, owner's ladder):** owner cleared the whole book (40 @ avg 16s 65c), listed a
    ladder 23s 78c / 30s 5c / 35s 25c ×2 / 50s (37) and kept 3. Others undercut at 20s and listings rebuilt
    to 123, then in the hour to 15:04 Halifax 102 were bought: the whole book including every ladder step
    cleared (floor 95s after). ≈ +5g 66s. Lesson: on lumpy crafter demand, a ladder of small steps above
    the market fills all at once when the big order comes; being undercut below it didn't matter.
  - To learn: how far and how fast cascades go, and where they stop (back to the pre-squeeze
    floor?). Hourly snapshots can't see a 15-minute cascade; read the ladders before/after
    (number of sellers near the floor, posted units) and compare with the owner's notes.

## Market notes from conversations (1 Dec 2026, numbers from the 16:04 Halifax snapshot)
- **Raid consumable crowding** (listed now vs 7-day median; gone ÷ posted 24h, comparison only):
  least crowded Elixir of the Sages (1.1×, 0.67), Arcane Elixir (0.7×, 0.64), Major Mana (0.7×,
  0.59), Superior Mana (0.7×, 0.59), Mighty Rage / Major Spellblasting (0.1–0.2×, thin); middle
  Mongoose (0.9×, 0.44), Major Healing (1.0×, 0.55); piling up Elixir of Brute Force (2.2×, 0.09),
  Greater Nature Protection (2.7×, 0.09), Limited Invulnerability (3.6×), Greater Agility (3.2×),
  Greater Intellect (3.7×), Gift of Arthas (2.9×), Smoked Desert Dumplings (6.6×). Bag stockpiles
  are invisible until listed: watch posting jump Dec 5–7. Owner's thesis: niche consumables are
  stockpiled less than mana/healing.
- **Raid use per player:** Major Mana most per player (2-min cooldown, healers/casters, several
  per boss); Mongoose widest buyer base (1h, 2–4 per raid night: hunters, rogues, warriors,
  ferals; ~1,850 gone/day); Sages fewest (some casters/healers; ~340/day). Sages sellers look like
  a handful of alchemists posting small stacks at round prices in bursts (recipe believed to be a
  world drop); Mongoose has bigger stacks over 25 price levels.
- **Item utilities discussed:** Dark Iron Bar = best utility (28 recipes: Sulfuron Hammer, Dark Iron
  fire-resistance plate, Fiery Chain, Flame Reflector, bombs; Black Forge only) but only ~6 auctions,
  few sellers; Black Vitriol = Philosopher's/Alchemist's Stone only (one-time); Shadow Oil = mostly
  levelling, raid use only via Greater Shadow Protection; Red Dragonscale = endgame leatherworking,
  30–40 per craft, lumpy demand; Black Pearl = mostly levelling gear + Runed Truesilver Rod;
  Mightfish Steak = stamina raid food, sellers posting ~3× what's bought, supply elastic (fishing).

## Market rhythm (analysis 16 Dec, 25 Nov – 15 Dec, Halifax time; dashboard https://claude.ai/artifact/BuqwDBQbtyiaJg7p7GxBQM, scripts in `analysis/market_rhythm/`)
- **Daily cycle (strong, 20 days):** buying is quietest 6–10am (~0.63× the day's average at 8am, below average on 0 of 20 days) and
  busiest 8pm–3am (1.37× at 8pm). Sellers post most 10pm–1am. Prices are lowest ~1–4am (≈ −2% vs the day) and highest
  ~1–9pm (≈ +1%): a ~3.4% swing, below the 5% AH cut, so timing alone pays only for items with a bigger cycle.
- **Items with a reliable cycle (≥ 75% of days, beats the cut):** Essence of Undeath (cheap 12–4am, dear 4–8pm, ~28%),
  Wizard Oil, Superior Mana, Major Healing, Major Mana (cheap mornings, dear 8pm–12am), Dark Rune, Enchanted Thorium Bar.
  Rule of thumb: buy raid potions in the morning, sell them in the evening.
- **Weekdays (weak, 2 samples each):** Wed/Thu busiest, Mon quietest.
- **Economy:** price index of 197 always-tracked items flat ~100 until 9 Dec (peak 102.6), then −11.5% to ~91 by 15 Dec.
  Herbs 116 and potions 118 (vs 100 on 26 Nov) held up; elemental mats 65, food 57, enchanting 79, leather 83. Gold
  changing hands (est., includes cancels) rose from ~216k to ~646k/day on raid day, ~490k now; value listed ~66k → ~170k
  (supply overhang). Potions, elixirs and flasks went from 17% to 26% of gold spent in raid week. Resistance potions
  (frost, arcane, nature) roughly tripled in units bought.

## Lessons learned (owner's trading playbook, kept up to date)
What the real trades taught us, so the same reasoning gets applied next time:
1. **A squeeze needs real buyers underneath.** Black Pearl worked (~1,000 bought/day, many crafters);
   Perfect Deviate Scale didn't (2 recipes, zero buyers after the lift). Check measured bought/day and
   recipe count before playing a lift; "gone per day" on untracked items includes cancels.
2. **Cheap to clear + repeated squeezes = the setup.** Thin books that cost ≤ ~15–20g to lift and have
   squeezed before (Black Pearl 3× in a week, Globe of Water 3×) are where squeezers act again.
3. **Sell into the lift, in pieces, fast.** Cascades are quick (pearls: 80s → 22s in ~20 min; Burning
   Charm unwound over ~14h). Holders who anchor on the peak give it back. When a holding gets lifted, sell
   part right away (owner on a missed ~2.5× potion spike: "should have sold the rip").
4. **Buyers read the order book, not history:** mid-cascade units still sell if they look cheap vs the
   listings above. Small undercuts (1–2s) slow the race; big undercuts invite bigger ones.
5. **Ladders catch lumpy crafter demand.** Red Dragonscale: the whole ladder cleared at once when a big
   order came; being undercut below it didn't matter. Steps ~25–30% apart, most units mid-ladder,
   small lottery on top, keep a reserve.
6. **After a squeeze, sellers flood and price can overshoot below the pre-squeeze level.** Powerful
   Mojo: ~1g 9s (4 Dec morning) → 1g 69s → 37–45s on 6 Dec with 1,032 listed (1.7× usual) and 410
   posted in one hour. Buy the flood in stages, and only add when posted/h falls back to bought/h.
   **Worked:** owner bought 20 @ ≈37s and sold @ ≈65s the next morning (+≈4g 95s).
7. **Don't overbuy thin items.** "I bought way too much" (Deviate Scale): size to what the market
   buys per day, not to what's listed.
8. **Be decisive when the mechanics line up** (missed Mojo at 1g 9s on 4 Dec). Hesitating cost more than
   a small position would have risked.
9. **Raid consumables: crowding matters.** Niche ones (Sages) were stockpiled less and squeezed;
   widely held ones (Mongoose: 1,223 listed on 6 Dec vs cost 78s) sit near cost into raid week.
10. **Profession-levelling mats are wave demand:** it fades as people hit 300 and levellers farm the
    same mats. Weigh real endgame use.
11. **Owner prefers not to buy on weekends** (prices feel a touch higher, more competition); bargains
    showed up Sunday afternoon anyway (Mojo flood), so scan, but expect fewer.
12. **Patch risk (9 Dec):** Blizzard cut reagent amounts on 150+ recipes in one hotfix (Globe of Water, pearls, Heart of Fire,
    elementals, dyes…). Thin-book squeeze plays and long holds in gear-crafting mats can lose their demand overnight.
13. **Data sanity first:** when an item's numbers look wrong (Elixir of Nature Power, Fire Charm
    history, AH "bugged"), check the tracker and the pipeline (e.g. the 5–6 Dec brain crash) before trusting a signal.

## Market notes from conversations (4–9 Dec 2026)
- **Other economy hotfixes to remember:** 10 Nov AH deposit 1c (was 1s), so relisting/undercut churn is nearly free;
  quests 48+ give gold (more gold entering). 1 Dec: Stamina = 15 HP/pt and food, bandages and healing potions heal ~25%
  more; level 50+ dungeon mobs hit 10% harder (more consumable use). 8–9 Dec: Craftsman's Writs pay more (Journeyman
  175 rep / up to 1g, Expert 225 rep / up to 2g 50s, Expert needs level 20) and are more common than Waylaid Crates;
  stocking cloth (Wool/Silk/Mageweave/Runecloth) and Golden Power Cores now gives the intended higher-tier crate.
- **9 Dec hotfix: 150+ recipes got cheaper to craft** (Wowhead, "Massive Crafting Cost Nerfs"; mostly merchant-favor BoP
  recipes per commenters). Reagent amounts cut: Mooncloth 12→4 (Bottomless Reagent Bag), Thorium/Heavy Thorium/Mithril
  bars, **Globe of Water** (many recipes, e.g. 12→6), **Black Pearl**, Golden Pearl (to 1–2), Gold Bar, **Heart of Fire**,
  Elemental Water/Air/Earth, Sulfuric Acid, dyes (Cerulean, Magenta, **Viridian**), Large Radiant Shard (to 1–2), Essence
  of Earth 4→2, Nexus/Fel Crystal 4→2, Illusion Dust. Removed from some recipes: Essence of Air, Legionite Bar, Enchanted
  Thorium Bar. Not touched: Black Lotus, Arcanite Bar, Arcane Crystal, Black Dragonscale, Powerful Mojo, Dark Iron Bar.
  Lesson: **patch risk on reagents is real** — a hotfix can halve a reagent's demand overnight; check Wowhead/hotfix notes
  before long holds in crafting mats, and prefer reagents consumed by raid consumables (flasks/potions) over gear mats.
- **Black Lotus (9 Dec, raids open today):** ~7g 60s (28 Nov) → 15g 50s (4 Dec) → flat ~14g since 6 Dec. Buying rose from
  ~550/day (late Nov) to ~1,250/day; posting runs ~2× buying. 8 Dec ~9am Halifax someone bought it down to 242 listed, floor
  hit 19g for one snapshot, sellers posted ~300/h and listings reached 1,072 by mid-afternoon; floor back to 14g within ~6h.
  Owner's thesis: herbalists stockpiled with no buyers and are cashing out in raid week; once bags are empty, posting falls to
  the farm rate and supply shrinks. Watched by the supply-turn alert.
- **Owner's listings not yet confirmed sold** (log when reported): Elixir of the Sages 3 @ 1g 66s 99c and
  4 @ 1g 75s 25c, Major Mana Potion 3 @ 2g 15s 21c (Auctionator, ~5 Dec), plus a ladder for the 15
  Mongoose. Still owed by owner: how many Sages sold earlier and at what price; whether the last 3 Red
  Dragonscale sold; the real average of the first 25 Red Dragonscale (logged as ≈16s, estimated).
- **Laddering logic (explained 4 Dec):** steps ~25–30% apart, small stacks; most units in the middle
  steps (where real buyers pay), a small lottery stack at the top, keep a reserve to relist after the
  first fills. Undercuts below the ladder don't matter when a big crafter order clears the book.
- **Powerful Mojo plan (6 Dec):** owner holds 10 @ 36s 99c. Staged adds: 10 more ≤ 33s (alert set), another
  10 ≤ 28s only once posted/h drops back to about bought/h. Mojo is a troll drop, so supply is elastic.
- **Globe of Water (6 Dec):** 21 @ 4s 49c as a squeeze lottery (28 recipes, ~1,670 gone/day, 3 squeezes
  in 7 days). Plan: ladder above the market and wait.
- **Alchemy levelling costs (5 Dec ladder walks):** Alchemy 1–300 ≈ 28.6g mats (30–35g all-in); vials from
  vendors, not the AH. Also priced: Blacksmithing ≈ 93g to 245, Enchanting ≈ 83g plus rods (Arcanite Bar 32.8g).
  Black Lotus ≈ 13.7g (5 Dec).
- **Sungrass (6 Dec):** don't buy herbs to craft Greater Fortitude (~53s margin, 466 listed); pick it while
  questing in Hinterlands/Feralas and craft for skill-ups. Sell raw herbs when they spike instead.
- **Food lesson (5 Dec):** recommend food by the owner's level (level ~47), never by sorting on price
  (recommending Roasted Boar Meat was wrong).

## Bot liquidity rules (owner's requirement, 1 Dec 2026)
Every simulated bot trade must be one the real market could fill, even though no real
auctions happen. Apply these to every bot (live and backtest) when strategies are built:
- **Buys walk the real order book.** Use that snapshot's ladder (`data/ladders/`): fill
  level by level at the listed prices, never more units than are listed, and at most ~10%
  of the units within 5% of the floor. Fill price = weighted average of the levels taken,
  not "lowest + 2%". Items without a ladder (whole-market scan only): don't trade them.
- **Sells are capped by measured buying.** Per hour, sell at most ~25% of that hour's
  est. sold units, only at or under the current lowest buyout (undercut by 1c), never
  more than the market actually took. Zero buyers that hour = zero fills.
- **Entry filter: only buy what can be sold back.** Position size ≤ ~5% of the item's
  units bought per day (so the exit takes about a day at the sell cap); skip items with
  fewer than ~50 bought/day or where days of supply (listed ÷ bought per day) is very
  high (sellers already piled up).
- Costs: 5% auction cut on every sale (deposit fees ignored for now).
Implemented for the live bots (`brain.py` → live section): buys only take ladder levels within
5% of the floor; sells list 1c under the cheapest listing and fill during the NEXT snapshot
(if undercut, re-list and wait), so a one-snapshot spike can't be sold into; no buying when
the depth floor is > 15% over its 24h median or z > +1.5 (never buy right after a buyout);
days of supply must be ≤ 3. The backtest (`data/brain/`) still uses the older simple fill.

## Live bots (started 1 Dec 2026; strategies in `brain.py`, settings in `config.json`)
**Bot watchlists (owner: bots must track items before buying):** each bot keeps
`bot["watch"]` in `data/live/state.json`. An item is added when the 3 shared checks pass and at
most one of the strategy's own checks fails (raid prep: its basket), at most 15 on the list,
closest first; it is dropped after 6 snapshots in a row further away (never while held). **A bot
only buys items that were on its watchlist before the current snapshot.** Added / bought /
dropped events go to `data/live/watch_log.csv`.
Owner's rule: **bots never have to buy.** Each strategy is a checklist (`checks_for` in
`brain.py`); a bot buys only items where every check passes, strongest first (no per-hour limit; owner:
"no need to cap how much they can spend per hour"), within the house rules, and otherwise
sits on its gold. Exits and sell asks use the 3-hour
median depth floor (a one-hour dump can't trigger a stop), asks are never below 97% of it.
Setups are logged (`setups.csv`) and closed positions too (`positions.csv`) so similar setups can
be graded by numbers later (owner: "for now just log; grade later").
All start with 25g, **no salary** for the first test (through raid week) so profit is pure
trading; the owner may add a salary later (same for all bots, shown separately). Trader house
rules: keep ≥ 20% cash, ≤ 30% of value in one item, max 6 open, 24h cooldown per item.
- **Bot A, Raid prep holder** (`raid_prep`, `live_raid_prep` in config): at its first snapshot
  picks up to 6 of the `candidates` (raid consumables) where listings (24h avg) ≤ 1.05× usual
  (sellers not piling up) and sell-through ≥ 30%, ranked by sell-through; invests 85% split
  evenly, buying each hour at or under the 7-day average price paid until Dec 7 00:00
  Halifax; sells a third of each holding per day Dec 7, 8, 9; after Dec 10 00:00 sells the
  rest at up to half of each hour's buying. Owner said: raid prep only, no flip portion.
- **Bot B, Drain & refill** (`drain_refill`): buy when listings (24h avg) ≤ 80% of usual, units
  bought last 24h ≥ the 24h before, the cheap wall clears in < 6h, and floor ≤ 7-day average
  paid. Exit: listings back to usual and +8%, or +15%, −10%, 3 days.
- **Bot C, Dip buyer** (`dip_buyer`): buy when the robust z-score is ≤ −2 in two snapshots in
  a row and buying is ≥ 80% of the prior two days' average. Exit: back to the 7-day average
  paid (at entry), −12%, 3 days.
- **Bot D, Bottom catcher** (`bottom_catcher`): buy when sell-through was ≤ 60% two days ago
  and has risen day over day since, listings (24h avg) are below the day before, and the
  median floor is ≥ the day before. Exit: +10%, −10%, 4 days.
Dry run on 28 Nov – 1 Dec (not real results): A +37% (unsold), B +40%, C +3%, D −1%.

**Test bots** (config `test_bots`, state `ls["test_bots"]`, run by `run_test_bot` with `lab.py`'s
checks/exits; same liquidity + house rules + watch-before-buy; 25g each; created 1 Dec 07:26 UTC;
shown in Bots → "Test bots (lab strategies)" view; Bots A–D untouched):
Test 1 Wall breaker (raid chain: wall clears < 4h, sell-through rising, price ≤ 7d avg paid;
+10% / −8% / 2d), Test 2 Low supply (raid chain: days of supply ≤ 0.15, listings ≤ usual,
sell-through ≥ 40%; +10/−10/3d), Test 3 Confluence (raid chain: ≥ 3 of 6 lab families agree;
+15% or trailing −6%, −12%, 4d), Test 4 Dip usage-weighted (z ≤ −1.5 twice, buying ≥ 80% of
normal, ranked by dip × usage; +10/−12/3d).
**Test 5 Squeeze player** (owner, 1 Dec; `run_squeeze_bot`, created 1 Dec 21:04 UTC): buys Squeeze watch
"Loaded" items that squeezed ≥ 1× in 7 days and have an order book (≤ 5g each, watched one snapshot first,
levelling mats allowed); sells when Squeeze watch says the book was lifted, price ≥ 2× entry, or it's
unwinding above entry; else −15% stop or 7 days. Same liquidity rules, so it only gets what's left an hour
after a squeeze. **MFE/MAE (all live bots, reporting only):** summary.json open positions carry
peak/trough hourly depth floor while held (`excursion()`); `closed_positions` adds peak, MFE, MAE,
best_pnl (all units at the peak after the cut, ignoring liquidity) and captured = pnl ÷ best_pnl. Shown in
the bot detail view. Doesn't change any bot's decisions.

**Lab findings (1 Dec, 86 snapshots 27 Nov 14:26 – 1 Dec 03:26 Halifax; market drift +8.7%,
random buying +0.7% median, +6.1% top-10% cutoff):** median return by family: dip +42%,
confluence +39%, low supply +27%, sell-through surge +21%, wall breaker +18%, drain +17%,
night owl +2%, bottom catcher +1%, supply chain +0.6%. Universe medians: raid chain +20%,
all +18%, usage ≥ 60 +16%. Most consistent: wall breaker in the raid chain (+66–73%, both
halves positive). Treat as hypotheses: tiny window, rising market.

## What the bots/scorecard showed so far (replay 25 Nov – 1 Dec, early!)
Dip buyer +48%, Drain & refill +40%, Raid prep +19% (unsold basket), Coin flip −12%,
Squeeze rider −57%. Labels vs random at 24h: Sellers backing off +7 pts, Sellers chasing
price +10 pts, Squeeze 0, Undercut race −10 pts (prices kept rising). The whole market
rose ~7%/day on average in raid prep, which flatters "price up" calls. Re-check weekly.

## Known gaps / ideas not built yet
- Gear (armor/weapons) isn't tracked (owner said ignore for now). The market scan covers commodities only.
- Blackwater (neutral) and Horde houses aren't recorded; discussed as a cross-faction arbitrage idea.
- Day × hour heatmap and pattern detection (needs ~4+ weeks of data).
- Drain-and-refill detector from ladders; depth indicators on the dashboard.
- 9 background names not found in Forever's item data (see `manifest.json` →
  `background_missing`); probably removed or renamed.

## Working on this repo
- Test changes before pushing: run `collect.py` against fake API responses, and render
  `index.html` with sample data (Chrome headless) before committing.
- Commit straight to `main` (Pages and the workflow use it). Pull/rebase first: the bot
  commits every ~30 min.
- Don't commit secrets. The Blizzard keys live only in repo secrets; the PAT only in
  cron-job.org.
- To check health: `gh run list -R TobydracoX/forever-ah-tracker -w "Collect auction prices"`
  (runs every :23/:53 with event `workflow_dispatch`), and the newest `ts` in the CSV.

## Changelog
- 2026-11-25: Tracker created (collector, workflow, dashboard). US Normal, Alliance.
- 2026-11-25: Fixed item lookup (pagination); added gold columns to CSVs; 24h/7d medians.
- 2026-11-25: Locked to house #111 after finding four rulesets' Alliance houses mixed; cleared mixed rows.
- 2026-11-25: Added herbalism groups and category colors.
- 2026-11-25: GitHub schedule never fired; cron-job.org now triggers at :23/:53.
- 2026-11-25: Tightened news filter; chart lines only for notes and item-tagged news.
- 2026-11-25: Favorites (stars, pinned section, filter).
- 2026-11-25: Full order-book ladders + depth recorded every snapshot.
- 2026-11-25: Background list (~178 endgame consumables, reagents, materials, recipes) → `data/prices-bg/`.
- 2026-11-25: Order book heatmap with walls, floor and "Listed now" bars.
- 2026-11-25: Volume table (avg listed, 1d/3d/7d supply change, price change, market state, filters).
- 2026-11-25: Added this CLAUDE.md.
- 2026-11-26: Minimize/Expand buttons on every dashboard section, Collapse all / Expand all, remembered per browser.
- 2026-11-26: Market scan now includes every recipe-type item; background name fixed: Major Troll's Blood Potion → Major Troll's Blood Elixir (Forever renamed several potions to elixirs).
- 2026-11-26: Inventory editing: holdings (set quantity/avg cost) and transactions.
- 2026-11-26: House comparison check; found houses don't report their ruleset (triplets noted above).
- 2026-11-26: Inventory "Harvested" type, priced at the current lowest buyout; tile for total harvested value.
- 2026-11-26: Recipe crawler: `data/recipes.json` (2,495 recipes) and `data/reagent_uses.json`; added the item-question standard.
- 2026-11-26: Inventory section (average-cost tracking, P/L, export/import) and Playbook section.
- 2026-11-26: Whole-market scan of every commodity (`data/market/`, names in `market_items.json`); search box for any tracked item; favorites at the top of the item picker; health warning banner. PAT has no expiry.
- 2026-11-26: Transmute group (Arcanite Bar, Arcane Crystal, Legionite Bar, Fel Crystal, Heavy Thorium Bar) on the dashboard; Arcanite and Legionite transmute recipes; Transmute monitor section; market-item history now merges into existing history instead of being skipped.
- 2026-11-26: Big movers section (price/listing anomaly scanner with filters) at the top of the dashboard; supply-chain rule for demand-theme questions; fixed a race where two sections loading background data at once could see it empty.
- 2026-11-30: Owner rule: no up/down price signals; recommendations must come from supply/demand mechanics and upcoming events.
- 2026-11-30: Demand means measured numbers first: listed, bought per hour/day, days of supply, refill speed.
- 2026-12-01: Dashboard redesign (sticky header with nav, Market/Trading/You/News groups, cleaner cards/tables/controls). `brain.py`: signal scorecard + five paper-trading bots in `data/brain/`, run after every snapshot; new Bots and signal accuracy section; `config.json` → `bot_events`.
- 2026-12-01: Tabbed layout with a View dropdown per tab (one section at a time), color themes (Beige, Sage, Midnight, Light, Dark, system), Bots moved to its own tab as a placeholder.
- 2026-12-01: Removed the Transmute monitor section (config `recipes` and the Transmute watchlist group stay). Price and supply chart now sits under Big movers and is the first view in Trading.
- 2026-12-01: Four blank live bots (Bot A–D, 25g each, no strategy) in `data/live/`, shown in Bots → Live trading; backtest moved to its own hidden view. Color layer: per-tab accent colors, banner page headers, colored cards/tiles/pills.
- 2026-12-01: Bot liquidity rules (order-book fills, sells capped by measured buying, entry filter). Strategies/salary still being brainstormed, not recorded as decided.
- 2026-12-01: Supply and demand stats: price CSVs gain `posted` (exact new units) and `wall5`, backfilled; dashboard tiles and Volume columns for bought/h, posted/h, net flow, sell-through, days of supply, wall clears in, VWAP, z-score; rolling 24h net flow chart.
- 2026-12-01: False-positive guards: `floor` (depth floor) column, backfilled; Big movers blip/thin filters, Held column, Pulled-or-expired label; robust z-score; floor-based flags and price changes; brain uses floor + 2-snapshot confirmation + ≥5 listings (backtest rebuilt); incomplete-snapshot guard in the collector.
- 2026-12-01: Playbook: added the supply and demand numbers (bought/posted, sell-through, net flow, days of supply, wall clear time, VWAP, z-score) and how blips are filtered.
- 2026-12-01: Order book heatmap: ceiling line (80% of units at or below); heatmap added under Big movers + price chart in Market → Big movers.
- 2026-12-01: Live bots start trading: A raid prep holder, B drain & refill, C dip buyer, D bottom catcher; order-book fills, next-hour sell fills, no buying into spikes; no salary for now.
- 2026-12-01: Setups tab (setups + watchlist, checklists, confluence, setup log); bots never have to buy: checklist-based, max one new position per snapshot; setups.csv and positions.csv logged for grading; exits/asks on 3h median floor; z-score MAD floor.
- 2026-12-01: Removed the one-buy-per-snapshot cap (owner); bots still only buy full setups and never have to spend.
- 2026-12-01: Setups tab renamed **Watchlist**; `brain.py --scan` refreshes the watchlist without trading.
- 2026-12-01: Each live bot keeps its own watchlist and only buys items it was already watching; Watchlist tab shows each bot's list and activity (`watch_log.csv`).
- 2026-12-01: Quick chart popup from the Watchlist.
- 2026-12-01: Item usage scores (`usage.py`), strategy lab (`lab.py`, ~1,500 simulations, daily re-run), four test bots running lab strategies live (A–D untouched); Bots → Strategy lab view and Test bot cards.
- 2026-12-01: Profession-levelling flag in usage scores (owner: be careful with levelling mats); test bots skip mostly-levelling items, lab `nolevelling` universe, Watchlist tags. Bots A–D unchanged.
- 2026-12-01: Test bots moved to their own Bots view; clicking a bot opens a detail view (strategy, balance with trade markers, positions, watchlist, closed positions, every trade). summary.json test bots gain `watch_items`, `usage_tilt`.
- 2026-12-01: Owner's trading logic: Black Pearl squeeze / undercut cascade notes (live trade).
- 2026-12-01: Trade journal `notes/trade_journal.md` (not on the dashboard): Black Pearl squeeze, +11g 50s 73c on 20 pearls.
- 2026-12-01: Trade log tab (owner's real trades: result, play type, speed, price chart with sales, timeline, sales, lessons) from `data/journal/trades.json`. Black Pearl profit corrected to ≈10g 81s 69c (mail amounts are before the 5% cut).
- 2026-12-01: Trade log: dashboard over all trades (P/L, W/L, win rate, return on gold, avg return, profit factor, best/worst, avg hold, cumulative profit chart, by-play table), trade picker dropdown + play filter, each trade expandable (details built on open).
- 2026-12-01: Notes: Burning Charm overnight squeeze (friend's trade) vs Black Pearl unwind speed.
- 2026-12-01: Watchlist shows what each item is used for (owner): 'Used for' column + tags on bot cards (Raid consumable / Raid ingredient / High-end crafting (raw usage ≥ 30) / Gear crafting / Low-tier crafting / Levelling mat / Partly levelling / Little use), with recipe count, used-up products, main uses and levelling note in the tooltip and the expanded row. Black Pearl → levelling mat, Shadow Oil → partly levelling.
- 2026-12-01: Trade log: open positions (`status: "Open"`, avg_cost, units, play) shown in a 'Holding now' table marked at the live depth floor (break-even = cost ÷ 0.95, flow numbers); totals count closed trades only. Logged holds: Elixir of the Sages 42s 77c, Elixir of the Mongoose 74s, Major Mana Potion 1g 15s (units not given).
- 2026-12-01: Quick chart: volume profile (owner: 'like FRVP') — units bought at each price over the chosen range (each hour's bought units placed at the previous snapshot's depth floor; 20 bins between the 2nd–98th percentile), POC, 70% value area, floor now and the owner's cost if held (from the Trade log).
- 2026-12-01: Trade log Holding now: 'In for' column (gold in = `gold_in` if given, else units × avg cost; units estimated from gold_in when only that is known) and total in for.
- 2026-12-01: Trade log top: portfolio tiles (invested now, value at floor, if sold now after cut, unrealized, realized, total P/L); open positions keep a `buys` list and avg_cost is recomputed from it; the tab refetches trades.json each time it's opened.
- 2026-12-01: Squeeze watch (`squeeze.py`, `data/live/squeeze.json`, Watchlist → Squeeze watch view): lifted now / unwinding / loaded across the whole market.
- 2026-12-01: Squeeze watch: Loaded list first, Total supply column (units listed / auctions).
- 2026-12-01: Squeeze watch shows what each item is (`kind` in squeeze.json: raid consumable/ingredient, high-end/gear/low-tier crafting, levelling mat, scroll, quest/collectible, potion, food, consumable, crafting mat). CLAUDE.md caught up: owner context (level 40, trading style, positions, TSM advice), snapshot time now ~:04 UTC, tab list, squeeze notes, market notes from the 1 Dec conversation.
- 2026-12-01: Squeeze watch skips scrolls (owner: volume too low).
- 2026-12-01: Test 5 Squeeze player (buys Loaded books with past squeezes, sells when lifted/doubled/unwinding); MFE/MAE + 'if sold at peak' + captured % for every live bot's positions (reporting only, A–D decisions unchanged).
- 2026-12-01: Price and supply: item description line (what it is, what makes it, what it's used in, levelling note) from `data/lab/item_info.json`; Volume profile card (follows the chart's item and range) replaces the order book under Big movers and sits under Price and supply in Market and Trading.
- 2026-12-01: Squeeze watch Loaded now requires real uses (used up itself, in a used-up recipe, or in 5+ recipes) because 'gone per day' for untracked items counts cancels/reposts (owner got stuck in Perfect Deviate Scale: 2 recipes, no buyers after the lift). '≈' marks unmeasured gone-per-day.
- 2026-12-01: Auto-tracking of every useful item (`data/background_auto.json`, 563 items) with full metrics; listing state moved to the `state` branch (workflow restore/save steps), main stops committing `data/state.json`; brain/lab universe unchanged.
- 2026-12-02: Squeeze watch also skips Waylaid Crate quest/collectible items.
- 2026-12-02: Fix: auto-tracked items (e.g. Burning Charm) showed only a few hours of history after moving to prices-bg; the dashboard now merges their older whole-market history (`loadBgItem`), and dedupes rows per snapshot when background loads after a market merge.
- 2026-12-02: Fix: whole-market history rows on the dashboard now keep their auction count (were 0, which skewed listings history and thin-market checks).
- 2026-12-02: Holding alerts (`alerts.py`) + hourly scheduled task that messages the owner when something they hold gets lifted or doubles (owner missed the Sages squeeze at 9pm).
- 2026-12-02: Trade log: open positions can carry partial `sells` (units, amount before cut, net, profit) and `realized`; units drop, realized counts in the top tiles. Owner sold 4 Sages for 3g 56s.
- 2026-12-04: Armor kits no longer count as used-up consumables in usage scores / item info (owner: they're permanent on the gear piece, demand is once per piece).
- 2026-12-04: Owner rule: give a clear Buy / Buy small / Wait / Skip call with size and entry price; keep caveats short.
- 2026-12-04: Buy-target alerts (`data/journal/targets.json`) in `alerts.py` and the hourly alert task.
- 2026-12-04: Owner rule: market scans are tables of items to look at, no buy/sell calls unless asked; alerts are facts only.
- 2026-12-06: Owner profile: level ~47, dropped Skinning for Alchemy; logged alchemy margin scan.
- 2026-12-06: Owner confirmed transmutes share one ~2-day cooldown; Undeath to Water recipe is 159g.
- 2026-12-06: Fix: `brain.run()` crashed every snapshot from 5 Dec 00:23Z (KeyError: Dragonbreath Chili, a baseline item that left the brain universe), so bots, test bots, Watchlist setups and Squeeze watch froze ~42h. `score_baseline` now skips items no longer in the series; caught up locally.
- 2026-12-06: Owner bought 21 Globe of Water @ 4s 49c and 10 Powerful Mojo @ 36s 99c (Trade log, open); Mojo buy target lowered to 33s.

- 2026-12-06: Added 'Market notes 4–6 Dec' (pending listings, laddering logic, Mojo/Globe plans, profession cost scans, Sungrass, food lesson).
- 2026-12-06: Added 'Lessons learned' section (owner: keep the logic and what we learn, not just trades).
- 2026-12-07: Mojo flip closed (20 @ ≈37s → ≈65s, ≈ +4g 95s); lesson 6 confirmed.
- 2026-12-09: Supply-turn alert in `alerts.py` (`supply_watch` in targets.json), Black Lotus watched; hourly alert task prompt updated. Black Lotus notes.
- 2026-12-09: Bots → 'Bots to follow' view (holdings, last buys, watchlists and overlap for chosen bots or the top 3 by return); simpleTable accepts DOM cells.
- 2026-12-09: Notes: 9 Dec crafting-cost hotfix (reagents cut) and lesson 12 (patch risk).
- 2026-12-09: Re-ran the recipe crawler after the crafting-cost hotfix: Blizzard's API still shows the old reagent amounts (only 4 unrelated recipes changed), so hotfixed amounts come from Wowhead, not data/recipes.json. Hotfix mind map and table for the owner on a Whiteboard (https://claude.ai/artifact/3LoRs9vfBq6NaGkEhVHNJd).
- 2026-12-09: Owner hit Alchemy 300. Margin check 15:23 Halifax: Arcanite transmute ≈ +15g, Legionite ≈ +16g (thin, 33 listed), Major Mender's ≈ +3.8g (17 listed), flasks only +1–2g with Lotus at 14g, most potions < 20s; raw herbs (Ghost Mushroom 73s, Arthas' Tears 59s, Gromsblood 59s, Dreamfoil 53s) usually beat crafting. Advice: transmute every cooldown, push Herbalism to 300 in Felwood.
- 2026-12-10: Owner sold everything (Sages, Mongoose, Major Mana 'in good profit'; also Red Dragonscale/Globe leftovers) and asked to stop tracking holdings; open trades marked 'Closed (not tracked)', excluded from totals. Holding alerts now have nothing to watch; buy targets and the Black Lotus supply watch stay.
- 2026-12-16: Fix: one collector run failed (16 Dec 09:53 UTC) because GitHub's own schedule fired 21s before the cron-job.org run; both recorded the same snapshot and the second hit a rebase conflict on data/manifest.json. Nothing was lost. "Save data" now aborts the rebase and exits cleanly when another run pushed first.
- 2026-12-16: Market-rhythm analysis (time of day, weekday, economy index, what sells, daily price cycles) as a dashboard; scripts saved in `analysis/market_rhythm/` (read the price CSVs in place; run load.py → a1 → a2/a3b/a4/a5 → export from the repo root with /tmp/econ as scratch).
