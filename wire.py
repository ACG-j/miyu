"""Real core + CLI + SciPy server, scripted provider. No credentials."""

import json
import sys
import threading
from pathlib import Path

import verify
from catalog_check import prepared
from http.server import ThreadingHTTPServer
from verify import DONE, DRIVERS, Endpoint

original = verify.stream


def clean(x):
    if isinstance(x, list):
        return [clean(i) for i in x]
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items() if k != "cache_control"}
    return x


def probe(driver, native, count, legacy=False):
    def feed(d, i, calls, text):
        if (
            native
            and d == "openai-responses"
            and i < len(calls)
            and calls[i][0] == "plugin_search"
        ):
            item = dict(
                type="tool_search_call",
                execution="client",
                status="completed",
                call_id=f"call_{i}",
                arguments=calls[i][1],
            )
            yield dict(type="response.output_item.done", output_index=0, item=item)
            yield dict(
                type="response.completed",
                response=dict(
                    status="completed", usage=dict(input_tokens=40, output_tokens=10)
                ),
            )
        else:
            yield from original(d, i, calls, text)

    verify.stream = feed
    with ThreadingHTTPServer(("localhost", 0), Endpoint) as srv:
        srv.driver, srv.records, srv.calls = driver, [], []
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        config = f'[models]\nchat="test/demo"\n[providers.test]\ndriver="{driver}"\nbase_url="http://{srv.server_address[0]}:{srv.server_port}"\nlocal=true\n[providers.test.models.demo]\nwindow=128000\nnative_tool_search={json.dumps(native)}\n'
        if legacy:
            config = config.split("native_tool_search")[0]
        preset = '[preset]\nname="Stats"\nunlisted="off"\nauto_lazy=true\n[features]\nmcp-stats=true\n[limits]\nunattended_steps=8\n'
        command = [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("distributions.py").resolve()),
            str(count),
            "wire",
        ]
        try:
            with prepared(sys.argv[1], sys.argv[2], config, None, preset, command) as (
                home,
                cli,
                ask,
            ):
                direct = native and driver != "openai-chat"
                name = "mcp__stats__norm_cdf"

                def call(x):
                    return (
                        (name, dict(x=x))
                        if direct
                        else (
                            "plugin_invoke",
                            dict(name=name, arguments_json=json.dumps(dict(x=x))),
                        )
                    )

                search = (
                    ("plugin_describe", dict(names=[name]))
                    if legacy
                    else ("plugin_search", dict(query=name))
                )
                srv.calls = [search, call(1.25)]
                assert DONE in ask("test/demo", "Compute probability.")
                assert len(srv.records) == 3
                cli("core", "stop")
                cache = home / "ready"
                before = cache.stat().st_mtime_ns
                cli("core", "start")
                import time

                until = time.monotonic() + 12
                while not cache.exists() or cache.stat().st_mtime_ns == before:
                    if time.monotonic() > until:
                        raise RuntimeError("MCP not refreshed")
                    time.sleep(0.05)
                time.sleep(0.15)
                srv.calls.extend([None, call(0.68)])
                assert DONE in cli("ask", "-c", "--timeout", "80s", "Compute again.")
                assert len(srv.records) == 5
                requests = [clean(r) for r, _ in srv.records]
                first = requests[0]
                tools = first["tools"]
                assert all(r["tools"] == tools for r in requests)
                key = "input" if driver == "openai-responses" else "messages"
                for before, after in zip(requests, requests[1:]):
                    assert after[key][: len(before[key])] == before[key], (
                        driver,
                        native,
                        len(before[key]),
                    )
                    for field in ["system", "instructions"]:
                        assert before.get(field) == after.get(field)
                if direct and driver == "openai-responses":
                    assert any(
                        t["type"] == "tool_search" and t["execution"] == "client"
                        for t in tools
                    )
                    found = [
                        x
                        for x in requests[1][key]
                        if x.get("type") == "tool_search_output"
                    ]
                    assert [t["name"] for t in found[0]["tools"]] == [name]
                elif direct:
                    assert sum(t.get("defer_loading", False) for t in tools) == count
                    assert requests[1][key][-1]["content"][0]["content"] == [
                        dict(type="tool_reference", tool_name=name)
                    ]
                else:
                    names = {t.get("function", t)["name"] for t in tools}
                    assert {
                        "plugin_describe" if legacy else "plugin_search",
                        "plugin_invoke",
                    } <= names
                    assert not any(t.get("defer_loading") for t in tools)
                got = [
                    json.loads(line)
                    for line in (home / "observed.jsonl").read_text().splitlines()
                ]
                assert len(got) == 2 and all(
                    n == "norm_cdf" and abs(y - ref) < 1e-6
                    for (n, y), ref in zip(got, [0.894350, 0.751748])
                )
                print(
                    driver,
                    "native=" + str(native),
                    "tools=" + str(len(tools)),
                    "lookup=" + search[0],
                    "first_bytes=" + str(srv.records[0][1]),
                    "prefix=OK",
                    "results=" + str([round(v, 6) for k, v in got]),
                    flush=True,
                )
        finally:
            srv.shutdown()


if len(sys.argv) > 3 and sys.argv[3] == "legacy":
    probe("openai-chat", False, 100, True)
else:
    for d in DRIVERS:
        for n in [False, True]:
            probe(d, n, 100)
