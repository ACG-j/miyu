"""Read local task labels and Miyu session logs. Print group totals only."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

FIELDS = ("uncached", "cache_read", "cache_write", "output")


def summarize(labels):
    days = defaultdict(set)
    totals = defaultdict(Counter)
    selected = defaultdict(dict)
    for task in labels:
        key = (task["mode"], task["length"], task["tools"])
        if (key[0] not in ("full", "preset", "manual", "auto")
                or key[1] not in ("short", "long") or key[2] not in ("one", "many")
                or type(task["passed"]) is not bool or not task["turns"]):
            raise ValueError("invalid task label")
        turns = selected[Path(task["session"]).resolve()]
        for turn in task["turns"]:
            if type(turn) is not int or turn in turns:
                raise ValueError("invalid or repeated turn")
            turns[turn] = key
        totals[key].update(tasks=1, passed=int(task["passed"]))

    models = set()
    for folder, turns in selected.items():
        started, ended = set(), set()
        for path in sorted(folder.glob("*.jsonl")):
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    event = json.loads(line)
                    turn = event.get("turn")
                    if turn not in turns:
                        continue
                    key = turns[turn]
                    count = totals[key]
                    body = event["body"]
                    kind = event["kind"]
                    if kind == "turn.started":
                        if turn in started:
                            raise ValueError("duplicate turn in log")
                        started.add(turn)
                        days[key].add(event["at"][:10])
                    elif kind == "turn.ended":
                        ended.add(turn)
                        count["incomplete_turns"] += body["reason"] != "completed"
                    elif kind == "model.called":
                        models.add((body["endpoint"], body["model"]))
                        count["requests"] += 1
                        count["failed_requests"] += body["result"] != "ok"
                        usage = body.get("usage")
                        if usage:
                            count.update({field: usage[field] for field in FIELDS})
                        else:
                            count["missing_usage"] += 1
                        cost = body.get("cost")
                        if cost and cost["currency"] == "USD":
                            count["known_usd"] += cost["amount"]
                        else:
                            count["missing_usd"] += 1
                    elif kind == "message.assistant":
                        queries = [t for t in body.get("tool_targets", {}).values()
                                   if t["kind"] == "describe"]
                        count["query_rounds"] += bool(queries)
                        count["queries"] += len(queries)
                        count["batches"] += sum(len(t["names"]) > 1 for t in queries)
                        count["skill_search"] += sum(b["type"] == "tool_call"
                            and b["name"] == "skill_search" for b in body["blocks"])
                    elif kind == "tool.result":
                        count["tool_errors"] += body["status"] != "ok"
        if started != set(turns) or ended != started:
            raise ValueError("missing or unfinished turn")
    if len(models) != 1:
        raise ValueError("use one endpoint and model per comparison")
    for (mode, length, tools), count in sorted(totals.items()):
        passed = count["passed"]
        usable = passed and not count["missing_usd"] and not count["missing_usage"]
        yield dict(mode=mode, length=length, tools=tools, days=len(days[mode, length, tools]),
                   **count, known_tokens=sum(count[field] for field in FIELDS),
                   usd_per_success=count["known_usd"] / passed if usable else None)


if __name__ == "__main__":
    for result in summarize(json.loads(Path(sys.argv[1]).read_text())):
        print(json.dumps(result))
