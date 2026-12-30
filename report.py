"""Recompute costs. Input and output counts are disjoint. Reasoning is part of output."""

import json
from collections import Counter
from pathlib import Path


def load(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines()]


def report(rows):
    calls = [q for row in rows for q in row["requests"]]
    totals = Counter()
    for q in calls:
        if q["usage"] is None:
            continue
        u = q["usage"]
        totals.update(u)
        if rows[0]["model"] == "deepseek-flash":
            assert not u["cache_write"]
            assert (
                abs(
                    (
                        u["uncached"] * 0.15
                        + u["cache_read"] * 0.003
                        + u["output"] * 0.60
                    )
                    / 1e6
                    - q["usd"]
                )
                < 1e-10
            )
    tasks = [r for r in rows if r["stage"] != "setup"]
    passed = sum(r["passed"] for r in tasks)
    costs = sum(q["usd"] or 0 for q in calls)
    counts = [totals[k] for k in ["uncached", "cache_read", "cache_write", "output"]]
    print(
        f"{passed}/{len(tasks)}",
        len(calls),
        sum(r["searches"] for r in rows),
        sum(r["invokes"] for r in rows),
        sum(s != "ok" for r in rows for s in r["statuses"]),
        sum(c["result"] != "ok" for c in calls),
        sum(c["usage"] is None for c in calls),
        *counts,
        sum(counts),
        f"{costs:.9f}",
        f"{costs / passed:.9f}" if passed else "-",
    )


for source in ["first.jsonl", "confirm.jsonl", "series.jsonl", "responses.jsonl"]:
    data = load(source)
    print(source)
    print(
        "count mode split success/tasks requests searches invokes tool_errors request_errors missing_usage uncached read write output total USD USD_per_success"
    )
    for n in [100, 300]:
        for mode in ["full", "preset", "auto"]:
            g = [r for r in data if r["count"] == n and r["mode"] == mode]
            if not g:
                continue
            for label, rows in [
                ("all", g),
                ("first", [r for r in g if not r["attempt"]]),
                ("repeated", [r for r in g if r["attempt"]]),
                ("short", [r for r in g if r["length"] == "short"]),
                ("long", [r for r in g if r["length"] == "long"]),
                ("setup", [r for r in g if r["stage"] == "setup"]),
                ("pair", [r for r in g if r["stage"] == "pair"]),
                ("reuse", [r for r in g if r["stage"] == "reuse"]),
            ]:
                if rows:
                    print(n, mode, label, end=" ")
                    report(rows)
    print(
        "First request in each independent session, grouped by measured cached input share"
    )
    print("count mode length attempt uncached cached cached_share bucket")
    for r in data:
        if (
            r["stage"]
            != {"long": "setup", "series": "turn-1", "short": "pair"}[r["length"]]
        ):
            continue
        u = r["requests"][0]["usage"]
        share = u["cache_read"] / (u["cache_read"] + u["uncached"] + u["cache_write"])
        print(
            r["count"],
            r["mode"],
            r["length"],
            r["attempt"],
            u["uncached"],
            u["cache_read"],
            f"{share:.2%}",
            "cold" if share == 0 else "hot" if share >= 0.9 else "mixed",
        )

print("Confirmatory sessions including setup, USD")
print("count length attempt mode calls cost")
data = load("confirm.jsonl")
for n in [100, 300]:
    for length in ["short", "long"]:
        for attempt in [0, 1]:
            for mode in ["full", "preset", "auto"]:
                rows = [
                    r
                    for r in data
                    if (r["count"], r["length"], r["attempt"], r["mode"])
                    == (n, length, attempt, mode)
                ]
                calls = [q for r in rows for q in r["requests"]]
                cost = sum(q["usd"] for q in calls)
                print(n, length, attempt, mode, len(calls), f"{cost:.9f}")
