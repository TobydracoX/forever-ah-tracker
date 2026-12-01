"""One-off: fill the `posted`, `wall5` and `floor` columns of data/prices*/YYYY-MM.csv from the
saved order books (data/ladders/). Safe to re-run; it only fills blanks.

    python backfill_flow.py
"""
import csv
import glob
import gzip
import json
import os

from collect import HEADER, depth_floor

depth = {}  # (ts, item) -> (new_units, units_within_5pct)
for f in sorted(glob.glob("data/ladders/*/*.json.gz")):
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    for name, v in d.get("items", {}).items():
        dp = v.get("depth", {})
        depth[(d["ts"], name)] = (dp.get("new_units"), dp.get("units_within_5pct"), depth_floor(v.get("ladder") or []))

for path in sorted(glob.glob("data/prices/*.csv") + glob.glob("data/prices-bg/*.csv")):
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    out, filled = [HEADER], 0
    for r in rows[1:]:
        r = (r + [""] * len(HEADER))[:len(HEADER)]
        posted, wall, floor = depth.get((r[0], r[1]), (None, None, None))
        if r[10] == "" and posted is not None:
            r[10] = posted
            filled += 1
        if r[11] == "" and wall is not None:
            r[11] = wall
        if r[12] == "" and floor is not None:
            r[12] = floor
        out.append(r)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(out)
    print(f"{path}: {len(out) - 1} rows, {filled} filled")
