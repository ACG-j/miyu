"""Counterfactual only. Hold cache-read fraction equal across modes."""
import json
from pathlib import Path
from collections import Counter

for path in ["repository.jsonl", "chat.jsonl"]:
    rows = [json.loads(s) for s in Path(path).read_text().splitlines()]
    for length in ("short", "long", "all"):
        print(path, length)
        print("mode input output read_share USD_at_0% USD_at_90% USD_at_99%")
        for mode in ("full", "preset", "manual", "auto"):
            totals = Counter()
            for row in rows:
                if row["mode"] != mode or row["stage"] == "context":
                    continue
                if length != "all" and row["length"] != length:
                    continue
                for request in row["requests"]:
                    assert request["usage"] and request["usage"]["cache_write"] == 0
                    totals.update(request["usage"])
            inputs = totals["uncached"] + totals["cache_read"]
            output = totals["output"]
            def estimate(read):
                price = (1 - read) * .15 + read * .003
                return (inputs * price + output * .60) / 1e6
            print(mode, inputs, output, f'{totals["cache_read"]/inputs:.2%}',
                  *(f"{estimate(read):.9f}" for read in (0, .9, .99)))
