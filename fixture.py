"""标准的本地只读 MCP 测试服务，始终公开完整契约。"""

import json
import sys
from pathlib import Path

import frequency
import summarize

CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
OPERATIONS = {"frequency": frequency.run, "summarize": summarize.run}


def serve(count, log):
    tools = {}
    for i in range(count // len(CATALOG)):
        for name, spec in CATALOG.items():
            alias = name if i == 0 else f"{name}_{i}"
            tools[alias] = {
                "name": alias,
                "title": "Summarize observations" if name == "summarize" else "Count repeated labels",
                **spec,
                "annotations": {"readOnlyHint": True, "openWorldHint": False},
            }

    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method = request["method"]
        response = {"jsonrpc": "2.0", "id": request["id"]}
        if method == "initialize":
            response["result"] = {
                "protocolVersion": "2025-11-25",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "stats", "version": "1.0"},
            }
        elif method == "tools/list":
            response["result"] = {"tools": list(tools.values())}
        elif method == "tools/call":
            params = request["params"]
            with log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(params, ensure_ascii=False) + "\n")
            name, args = params["name"], params["arguments"]
            try:
                if name not in tools:
                    raise ValueError("Unknown tool.")
                result = OPERATIONS[name.split("_")[0]](**args)
                body, failed = json.dumps(result, ensure_ascii=False), False
            except (TypeError, ValueError, ArithmeticError) as error:
                body, failed = str(error), True
            response["result"] = {"content": [{"type": "text", "text": body}], "isError": failed}
        else:
            response["error"] = {"code": -32601, "message": "Method not found"}
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    log = Path(sys.argv[2])
    def record(tag):
        with log.with_name("process.txt").open("a", encoding="utf-8") as f:
            print(tag, file=f)
    record("start")
    try:
        serve(int(sys.argv[1]), log)
    finally:
        record("stop")
