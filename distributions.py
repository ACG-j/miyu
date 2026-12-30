"""Read-only MCP adapter over distinct SciPy distribution functions."""

import json
import math
import sys
from pathlib import Path

from scipy import stats

ops = {
    "cdf": ("x", "Cumulative probability at or below x"),
    "ppf": ("q", "Quantile at cumulative probability q"),
    "pdf": ("x", "Probability density at x"),
}
targets = ["norm_cdf", "expon_ppf"]


def catalog(count, label):
    distributions = {"norm": stats.norm, "expon": stats.expon}
    for key, dist in sorted(vars(stats).items()):
        if isinstance(dist, stats.rv_continuous) and key == dist.name:
            distributions[key] = dist
    out = {}
    for key, dist in distributions.items():
        shapes = [] if not dist.shapes else dist.shapes.split(", ")
        for op, (arg, desc) in ops.items():
            name = f"{key}_{op}"
            properties = {
                k: {"type": "number", "description": "Shape parameter " + k}
                for k in shapes
            }
            properties[arg] = {"type": "number"}
            if arg == "q":
                properties[arg].update(exclusiveMinimum=0, exclusiveMaximum=1)
            properties.update(
                loc={"type": "number", "default": 0},
                scale={"type": "number", "exclusiveMinimum": 0, "default": 1},
            )
            title = dist.__doc__.splitlines()[0].strip()
            spec = dict(
                name=name,
                description=f"{desc}. {title}",
                inputSchema=dict(
                    type="object",
                    properties=properties,
                    required=[arg] + shapes,
                    additionalProperties=False,
                ),
                annotations=dict(readOnlyHint=True, openWorldHint=False),
            )
            out[name] = (spec, getattr(dist, op), arg, shapes)
            if len(out) == count:
                assert (
                    len({(f.__self__.name, f.__name__) for _, f, _, _ in out.values()})
                    == count
                )
                for first in {min(out), min(targets)}:
                    if first in out:
                        out[first][0]["description"] = (
                            label + " " + out[first][0]["description"]
                        )
                return out
    raise ValueError("Not enough distributions")


def invoke(item, kw):
    spec, fn, arg, shapes = item
    if (
        not isinstance(kw, dict)
        or not kw.keys() <= spec["inputSchema"]["properties"].keys()
    ):
        raise ValueError("Unexpected arguments")
    if not all(
        type(v) in (float, int) and math.isfinite(v) and abs(v) < 10000
        for v in kw.values()
    ):
        raise ValueError("Expected bounded numbers")
    value = float(
        fn(
            kw[arg],
            *(kw[k] for k in shapes),
            loc=kw.get("loc", 0),
            scale=kw.get("scale", 1),
        )
    )
    if not math.isfinite(value):
        raise ValueError("Invalid arguments")
    return value


if __name__ == "__main__":
    tools = catalog(int(sys.argv[1]), sys.argv[2])
    for line in sys.stdin:
        req = json.loads(line)
        if "id" not in req:
            continue
        res = {"jsonrpc": "2.0", "id": req["id"]}
        method = req["method"]
        if method == "initialize":
            res["result"] = dict(
                protocolVersion="2025-11-25",
                capabilities=dict(tools={}),
                serverInfo=dict(name="stats", version="1.0"),
            )
        elif method == "tools/list":
            res["result"] = {"tools": [s for s, *_ in tools.values()]}
        elif method == "tools/call":
            p = req["params"]
            try:
                value = invoke(tools[p["name"]], p["arguments"])
                text, failed = str(value), False
            except (ValueError, ArithmeticError, TypeError, KeyError):
                value, text, failed = None, "Invalid arguments", True
            with Path(sys.argv[3]).open("a") as f:
                print(json.dumps([p["name"], value]), file=f)
            res["result"] = dict(content=[dict(type="text", text=text)], isError=failed)
        else:
            res["error"] = dict(code=-32601, message="Unknown method")
        print(json.dumps(res), flush=True)
        if method == "tools/list":
            Path(sys.argv[3]).with_name("ready").touch()
