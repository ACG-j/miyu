"""运行真实的 Miyu 核心，用本地模型端点检查工具声明、调用及回放。"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from model import stream

ROOT = Path(__file__).resolve().parent
WORKTREE = Path.cwd()
PREFIX = "mcp__stats__"
TARGET = PREFIX + "summarize"
DESCRIBE = "plugin_describe"
INVOKE = "plugin_invoke"
DRIVERS = {
    "openai-chat": "chat/completions",
    "openai-responses": "responses",
    "anthropic": "messages",
}
ARGS = {"values": [1, 2, 6], "percentiles": [50, 75]}
DISCOVERY = (DESCRIBE, {"name": TARGET})
CALL = (INVOKE, {"name": TARGET, "arguments_json": '{ "percentiles": [50,75], "values": [1, 2,6] }'})
EXPECTED = {"count": 3, "mean": 3.0, "percentiles": [2.0, 4.0]}
DONE = "stats-core-check-complete"
WORDS = {"items": ["你好", "hi", "你好", "Hi", "Hi"], "limit": 2}
RANKED = [{"item": "你好", "count": 2}, {"item": "Hi", "count": 2}]
FREQUENCY = PREFIX + "frequency"
MODES = {
    "full": [(TARGET, ARGS)],
    "describe-invoke": [DISCOVERY, CALL],
    "direct": [CALL],
    "frequency": [(INVOKE, {"name": FREQUENCY, "arguments_json": json.dumps(WORDS, ensure_ascii=False)})],
    "retry": [(INVOKE, {"name": TARGET, "arguments_json": "{}"}), CALL],
    "disabled": [DISCOVERY, CALL, (TARGET, ARGS)],
}


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if not self.path.endswith("/" + DRIVERS[self.server.driver]):
            self.send_error(404)
            return
        length = int(self.headers["Content-Length"])
        data = json.loads(self.rfile.read(length))
        calls = self.server.calls
        if data.get("tools"):
            index = len(self.server.records)
            self.server.records.append((data, length))
        else:
            index = len(calls)
        lines = []
        for event in stream(self.server.driver, index, calls, DONE):
            if "type" in event:
                lines.append("event: " + event["type"])
            lines.extend(["data: " + json.dumps(event), ""])
        if self.server.driver == "openai-chat":
            lines.extend(["data: [DONE]", ""])
        body = ("\n".join(lines) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def only_text(value):
    if isinstance(value, list):
        return "".join(block["text"] for block in value)
    assert isinstance(value, str), value
    return value


def replay(driver, request):
    if driver == "openai-chat":
        calls = [
            (call["id"], call["function"]["name"], call["function"]["arguments"])
            for message in request["messages"]
            for call in message.get("tool_calls", [])
        ]
        replies = [
            (message["tool_call_id"], only_text(message["content"]), None)
            for message in request["messages"]
            if message["role"] == "tool"
        ]
    elif driver == "openai-responses":
        calls = [
            (item["call_id"], item["name"], item["arguments"])
            for item in request["input"]
            if item.get("type") == "function_call"
        ]
        replies = [
            (item["call_id"], only_text(item["output"]), None)
            for item in request["input"]
            if item.get("type") == "function_call_output"
        ]
    else:
        blocks = [
            block
            for message in request["messages"]
            for block in message["content"]
            if isinstance(block, dict)
        ]
        calls = [
            (block["id"], block["name"], block["input"])
            for block in blocks
            if block["type"] == "tool_use"
        ]
        replies = [
            (block["tool_use_id"], only_text(block["content"]), block.get("is_error", False))
            for block in blocks
            if block["type"] == "tool_result"
        ]
    return calls, replies


def check(server, mode, count, mcp_calls, expect_baseline):
    history = [data for data, _ in server.records]
    assert history, "no model request with tools reached the fixture"
    first = history[0]["tools"]
    wire = [json.dumps(data["tools"], ensure_ascii=False, separators=(",", ":")).encode()
            for data in history]
    assert all(item == wire[0] for item in wire), "tools changed across requests"
    entries = [item.get("function", item) for item in first]
    stats = [entry for entry in entries if entry["name"].startswith(PREFIX)]
    gates = [entry for entry in entries if entry["name"] in {DESCRIBE, INVOKE}]

    if expect_baseline and mode != "full":
        assert not gates and len(stats) == count - (mode == "disabled"), (
            "expected legacy full declarations and no mediation tools", len(stats), gates,
        )
        assert (TARGET in {entry["name"] for entry in stats}) == (mode != "disabled")
        assert not mcp_calls, ("legacy runtime unexpectedly called MCP", mcp_calls)
        return "XFAIL | opt-in still exposes raw MCP tools and lacks plugin entry points"
    folded = mode != "full" and count == 40
    if not folded:
        assert len(stats) == count - (mode == "disabled") and not gates, (len(stats), gates)
        if mode != "disabled":
            target = next(entry for entry in stats if entry["name"] == TARGET)
            assert "percentiles" in target.get("parameters", target.get("input_schema"))["properties"]
        else:
            assert TARGET not in {entry["name"] for entry in stats}
    else:
        assert not stats and {entry["name"] for entry in gates} == {DESCRIBE, INVOKE}, (
            "expected only the two mediation tools", [entry["name"] for entry in entries],
        )
        for entry in gates:
            schema = entry.get("parameters", entry.get("input_schema"))
            fields = {"names"} if entry["name"] == DESCRIBE else {"name", "arguments_json"}
            assert set(schema["required"]) == set(schema["properties"]) == fields, schema
            assert schema["additionalProperties"] is False, schema
            if "names" in fields:
                assert schema["properties"]["names"] == {"type":"array","items":{"type":"string"},"minItems":1,"maxItems":8}
            else:
                assert all(schema["properties"][field]["type"] == "string" for field in fields), schema
        assert b"percentiles" not in wire[0], "hidden schema leaked into tools"
        catalog = next(entry["description"] for entry in gates if entry["name"] == DESCRIBE)
        actual = [line.split()[0] for line in catalog.splitlines()[1:]]
        expected = {PREFIX + name + (f"_{i}" if i else "") for i in range(count // 2)
                    for name in ("frequency", "summarize")}
        if mode == "disabled":
            expected.remove(TARGET)
        assert actual == sorted(expected), ("wrong catalog", actual, sorted(expected))

    assert len(history) == len(server.calls) + 1, ("unexpected model request count", len(history))
    for n, request in enumerate(history):
        calls, replies = replay(server.driver, request)
        expected_calls = [(f"call_{i}", name, params)
                          for i, (name, params) in enumerate(server.calls[:n])]
        if server.driver != "anthropic":
            expected_calls = [(cid, name, json.dumps(params)) for cid, name, params in expected_calls]
        assert calls == expected_calls, ("call replay differs", calls, expected_calls)
        assert [reply[0] for reply in replies] == [call[0] for call in expected_calls], replies
    if mode == "disabled":
        for _, body, error in replies:
            assert body and not any(word in body for word in ('"percentiles"', '"mean"')), body
            assert error in (None, True), replies
        assert not mcp_calls, ("disabled target reached MCP", mcp_calls)
    else:
        if mode == "describe-invoke" and folded:
            described = json.loads(replies[0][1])
            source = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))["summarize"]
            assert described == {
                "name": TARGET,
                "description": source["description"],
                "parameters": source["inputSchema"],
            }, described
        if mode == "retry":
            schema = json.loads(replies[0][1])
            assert schema["required"] == ["values"] and replies[0][2] in (None, True), replies
        assert json.loads(replies[-1][1]) == (RANKED if mode == "frequency" else EXPECTED), replies
        assert replies[-1][2] in (None, False), replies
        assert [(call["name"], call["arguments"]) for call in mcp_calls] == [
            ("frequency", WORDS) if mode == "frequency" else ("summarize", ARGS)
        ], mcp_calls

    wanted = {entry["name"] for entry in stats + gates}
    subset = [entry for entry in first if entry.get("function", entry)["name"] in wanted]
    plugin_bytes = len(json.dumps(subset, ensure_ascii=False, separators=(",", ":")).encode())
    body_bytes = sum(length for _, length in server.records)
    projection = "folded" if folded else "full"
    return (f"OK | {projection} | requests {len(history)} | plugin declaration bytes {plugin_bytes}"
            f" | total POST body bytes {body_bytes}")


def verify(home, server, args, mode, count):
    server.records = []
    server.calls = MODES[mode]
    # The production size threshold keeps small opt-in catalogs on the full wire format.
    # Baseline mode still tries the new entry points if its preset parser accepts the table.
    if count == 2 and mode in {"describe-invoke", "direct"} and not args.expect_baseline:
        server.calls = MODES["full"]
    if count == 2 and mode == "frequency":
        server.calls = [(FREQUENCY, WORDS)]
    call_log = home / "calls.jsonl"
    env = {key: value for key, value in os.environ.items() if not key.startswith("MIYU_")}
    distro = home.parent / "empty"
    distro.mkdir()
    home.mkdir()
    env.update(MIYU_HOME=str(home), MIYU_RESOURCES=str(args.resources),
               MIYU_DISTRO_PACKAGES=str(distro))

    def miyu(*words):
        done = subprocess.run([str(args.binary), *words], cwd=home, env=env,
                              capture_output=True, text=True, timeout=35, check=False)
        if done.returncode:
            raise RuntimeError(f"{words}: {done.returncode}\n{done.stderr}{done.stdout}")
        return done.stdout

    try:
        miyu("core", "start")
        miyu("core", "stop")
        command = json.dumps([sys.executable, "-B", str(ROOT / "fixture.py"),
                              str(count), str(call_log)], ensure_ascii=False)
        driver = server.driver
        (home / "etc" / "config.toml").write_text(
            f"[mcp.stats]\ncommand = {command}\n"
            f'\n[providers.test-{driver}]\ndriver = "{driver}"\n'
            f'base_url = "http://{server.server_address[0]}:{server.server_port}"\nlocal = true\n'
            f'\n[providers.test-{driver}.models.demo]\nwindow = 100000\n', encoding="utf-8"
        )
        preset = (
            '[preset]\nname = "Stats acceptance"\nunlisted = "off"\n'
            "\n[features]\nmcp-stats = true\n"
        )
        if mode != "full":
            preset += "\n[lazy]\nmcp-stats = true\n"
        if mode == "disabled":
            preset += f"\n[tools]\n{TARGET} = false\n"
        path = home / "root" / "presets" / "stats-check.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(preset, encoding="utf-8")
        miyu("core", "start")
        deadline = time.monotonic() + 12
        while not (home / "var/cache/mcp/stats.json").is_file():
            if time.monotonic() > deadline:
                raise TimeoutError("MCP fixture did not register")
            time.sleep(0.03)
        try:
            answer = miyu("ask", "--no-persona", "--no-memory", "--timeout", "20s",
                          "--preset", "stats-check", "--permission", "read-only",
                          "--model", f"test-{driver}/demo", "Use the stats tools.")
        except RuntimeError as error:
            if (args.expect_baseline and mode != "full" and "invalid preset file" in str(error)
                    and not server.records and not call_log.exists()):
                return "XFAIL | runtime rejects the opt-in preset before calling the model"
            raise
        assert DONE in answer, answer
        mcp_calls = ([json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()]
                     if call_log.is_file() else [])
        return check(server, mode, count, mcp_calls, args.expect_baseline)
    finally:
        miyu("core", "stop")


def main():
    if not __debug__:
        sys.exit("Run without -O to keep assertions active.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=WORKTREE / "target/debug/miyu")
    parser.add_argument("--resources", type=Path, default=WORKTREE / "resources")
    parser.add_argument("--driver", choices=DRIVERS, action="append")
    parser.add_argument("--count", type=int, choices=(2, 40), action="append")
    parser.add_argument("--mode", choices=MODES, action="append")
    parser.add_argument("--expect-baseline", action="store_true",
                        help="require full declarations and missing plugin tools in opt-in cases")
    args = parser.parse_args()
    args.binary = args.binary.resolve(strict=True)
    args.resources = args.resources.resolve(strict=True)
    with args.binary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    print(f"binary {args.binary.name} sha256 {digest}", flush=True)
    failures = []
    for driver in args.driver or DRIVERS:
        with ThreadingHTTPServer(("localhost", 0), Endpoint) as server:
            server.driver = driver
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                for count in args.count or (2, 40):
                    for mode in args.mode or MODES:
                        if mode == "retry" and count == 2:
                            continue
                        label = f"{driver} {count} {mode}"
                        try:
                            with tempfile.TemporaryDirectory(prefix="miyu-ll1-") as folder:
                                result = verify(Path(folder) / "data", server, args, mode, count)
                            print(label, result, flush=True)
                        except (AssertionError, ValueError, KeyError, OSError, RuntimeError,
                                subprocess.SubprocessError) as error:
                            failures.append(label)
                            print(label, "FAIL |", repr(error), flush=True)
            finally:
                server.shutdown()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
