"""向 Miyu 登记少量只读工具。"""

import json
import sys

properties = {
    f"field_{i}": dict(
        type="string",
        description=f"Optional reference label for column {i} in the export.",
    )
    for i in range(10)
}
tools = [
    dict(
        name=f"format_{n}",
        description=f"Format a report in style {n}.",
        inputSchema=dict(type="object", properties=properties),
        annotations=dict(readOnlyHint=True, openWorldHint=False),
    )
    for n in range(int(sys.argv[1]))
]
for line in sys.stdin:
    req = json.loads(line)
    if "id" not in req:
        continue
    response = {"jsonrpc": "2.0", "id": req["id"]}
    if req["method"] == "initialize":
        response["result"] = dict(
            protocolVersion="2025-11-25",
            capabilities=dict(tools={}),
            serverInfo=dict(name="sample", version="1.0"),
        )
    elif req["method"] == "tools/list":
        response["result"] = dict(tools=tools)
    else:
        response["error"] = dict(code=-32601, message="Unknown method")
    print(json.dumps(response), flush=True)
