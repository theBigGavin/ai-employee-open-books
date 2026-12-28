#!/usr/bin/env python3
"""Recompute the 2026-11 snapshot from data/token-stats-2026-11.json (zero external deps).
Numbers in snapshots/2026-11.md are month-sums of the profile x month matrix."""
import json, collections
d = json.load(open("data/token-stats-2026-11.json"))
by = collections.defaultdict(lambda: [0, 0])
for r in d["matrix"]:
    by[r["month"]][0] += r["tokens"]; by[r["month"]][1] += r["sessions"]
for m in sorted(by):
    print(f"{m}: {by[m][0]:,} tokens / {by[m][1]:,} sessions")
print("cost_usd:", d["cost_usd"], "| revenue_cny:", d["revenue_cny"])
