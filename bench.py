"""Real-model experiments. Output includes only numeric measurements and controlled labels."""

import json
import math
import os
import re
import sys
from pathlib import Path

from distributions import catalog, targets

# In each turn, verify a fresh real operation against a closed-form answer.
series = [
    (
        "norm_cdf",
        "standard normal cumulative probability at x=1.25",
        0.5 * (1 + math.erf(1.25 / math.sqrt(2))),
    ),
    (
        "expon_ppf",
        "exponential quantile at probability 0.9 and scale 3",
        3 * math.log(10),
    ),
    (
        "beta_pdf",
        "beta distribution probability density with a=2, b=3 at x=0.31",
        12 * 0.31 * 0.69**2,
    ),
    (
        "cauchy_cdf",
        "standard Cauchy cumulative probability at x=0.42",
        0.5 + math.atan(0.42) / math.pi,
    ),
    (
        "arcsine_ppf",
        "arcsine distribution quantile at probability 0.27",
        math.sin(0.27 * math.pi / 2) ** 2,
    ),
    (
        "norm_pdf",
        "standard normal probability density at x=0.74",
        math.exp(-(0.74**2) / 2) / math.sqrt(2 * math.pi),
    ),
    (
        "expon_cdf",
        "exponential distribution cumulative probability at x=2.4 and scale 3",
        1 - math.exp(-0.8),
    ),
    (
        "cauchy_ppf",
        "standard Cauchy quantile at probability 0.73",
        math.tan(math.pi * 0.23),
    ),
]
from catalog_check import prepared
from live import config, credentials, model

native = os.environ.get("NATIVE") == "1"
if native:
    config += "native_tool_search = true\n"


def run(count, mode, length, attempt, label):
    keep = [k for k, _, _ in series] if length == "series" else targets
    prefix = '[preset]\nname="Statistics"\nunlisted="off"\n'
    if mode == "auto":
        prefix += "auto_lazy=true\n"
    prefix += "[features]\nmcp-stats=true\n[limits]\nunattended_steps=7\n"
    if mode == "preset":
        prefix += "[tools]\n" + "".join(
            f"mcp__stats__{k}=false\n" for k in catalog(count, label) if k not in keep
        )
    command = [
        sys.executable,
        "-B",
        str(Path(__file__).with_name("distributions.py").resolve()),
        str(count),
        label,
    ]
    with prepared(sys.argv[1], sys.argv[2], config, credentials, prefix, command) as (
        home,
        cli,
        ask,
    ):

        def events():
            return [
                json.loads(line)
                for p in (home / "root/sessions").glob("*/*.jsonl")
                for line in p.read_text().splitlines()
            ]

        def received():
            p = home / "observed.jsonl"
            return (
                [json.loads(x) for x in p.read_text().splitlines()]
                if p.exists()
                else []
            )

        def turn(stage, prompt, expected):
            before, seen = len(events()), len(received())
            error = False
            try:
                answer = (
                    ask("synthetic/" + model, prompt)
                    if before == 0
                    else cli("ask", "-c", "--timeout", "80s", prompt)
                )
            except (RuntimeError, TimeoutError):
                answer = ""
                error = True
            rows = events()[before:]
            calls = [e["body"] for e in rows if e["kind"] == "model.called"]
            got = received()[seen:]
            numbers = [float(x) for x in re.findall(r"\d*\.\d+", answer)]
            ok = (
                "READY" in answer and not got
                if not expected
                else all(
                    any(
                        name == k and v is not None and abs(v - ref) < 1e-6
                        for name, v in got
                    )
                    and any(abs(n - ref) < 1e-5 for n in numbers)
                    for k, ref in expected.items()
                )
            )
            tools = [
                b["name"]
                for e in rows
                if e["kind"] == "message.assistant"
                for b in e["body"]["blocks"]
                if b["type"] == "tool_call"
            ]
            raw = sum(
                (b.get("private") or {}).get("data", {}).get("kind")
                == "tool_search_call"
                for e in rows
                if e["kind"] == "message.assistant"
                for b in e["body"]["blocks"]
                if b["type"] == "tool_call" and b["name"] == "plugin_search"
            )
            record = dict(
                native_items=raw,
                model=model,
                native=native,
                count=count,
                mode=mode,
                length=length,
                attempt=attempt,
                stage=stage,
                passed=ok,
                cli_error=error,
                received=[n for n, v in got],
                searches=tools.count("plugin_search"),
                invokes=tools.count("plugin_invoke"),
                statuses=[
                    e["body"]["status"] for e in rows if e["kind"] == "tool.result"
                ],
                requests=[
                    dict(
                        result=b.get("result"),
                        usage=b.get("usage"),
                        usd=(b.get("cost") or {}).get("amount"),
                    )
                    for b in calls
                ],
            )
            print(json.dumps(record), flush=True)
            if os.getenv("DEBUG"):
                print(str(answer)[:300], tools, got, file=sys.stderr)
            return bool(answer)

        if length == "series":
            history = "".join(
                f"job {i}: suite-{i % 37} build {i % 101} elapsed {i * 17 % 900}s outcome {['passed', 'skipped', 'failed'][i % 3]}\n"
                for i in range(1500)
            )
            for i, (key, problem, answer) in enumerate(series):
                context = (
                    (label + " CI history for context only.\n" + history + "\n")
                    if not i
                    else ""
                )
                question = (
                    "Use the statistics tools to compute the "
                    + problem
                    + ". Use default location and scale unless specified. Return only the number to six decimal places."
                )
                if not turn(f"turn-{i + 1}", context + question, {key: answer}):
                    break
            return
        if length == "long":
            history = "".join(
                f"job {i}: suite-{i % 37} build {i % 101} elapsed {i * 17 % 900}s outcome {['passed', 'skipped', 'failed'][i % 3]}\n"
                for i in range(1500)
            )
            if not turn(
                "setup",
                label
                + " Save the following CI background. Reply READY only.\n"
                + history,
                {},
            ):
                return
        prompt = (
            label
            + " Use the statistics tools to compute both the standard normal cumulative probability at x=1.25 and the exponential distribution quantile at probability 0.9 with scale 3 and location 0. Return only both numbers to six decimal places."
        )
        if not turn(
            "pair",
            prompt,
            dict(
                norm_cdf=0.5 * (1 + math.erf(1.25 / math.sqrt(2))),
                expon_ppf=3 * math.log(10),
            ),
        ):
            return
        turn(
            "reuse",
            "Use the statistics tools again to compute the standard normal cumulative probability at x=0.68. Return only the number to six decimal places.",
            dict(norm_cdf=0.5 * (1 + math.erf(0.68 / math.sqrt(2)))),
        )


if __name__ == "__main__":
    for count in map(int, sys.argv[3].split(",")):
        for length in sys.argv[4].split(","):
            for i, mode in enumerate(sys.argv[5].split(",")):
                for attempt in range(int(sys.argv[6])):
                    run(
                        count,
                        mode,
                        length,
                        attempt,
                        sys.argv[7] + f"-{count}-{length}-{i}",
                    )
