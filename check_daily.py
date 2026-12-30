"""Run the offline counter on one sandboxed CLI session and check rejection paths."""
import json
import sys
import threading
from catalog_check import prepared
from daily import summarize
from verify import CALL, DONE, FREQUENCY, TARGET, Endpoint, ThreadingHTTPServer

with ThreadingHTTPServer(("localhost", 0), Endpoint) as server:
    server.driver = "openai-chat"
    server.records = []
    server.calls = [("plugin_describe", {"names": [TARGET, FREQUENCY]}), CALL]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    config = f'[providers.test]\ndriver="openai-chat"\nbase_url="http://{server.server_address[0]}:{server.server_port}"\nlocal=true\n[providers.test.models.demo]\nwindow=100000\n'
    try:
        with prepared(sys.argv[1], sys.argv[2], 2, True, config) as (home, cli, ask):
            assert DONE in ask("test/demo", "Check both tools and summarize.")
            path, = (home / "root/sessions").glob("*/*.jsonl")
            events = [json.loads(line) for line in path.read_text().splitlines()]
            turns = [e["turn"] for e in events if e["kind"] == "turn.started"]
            task = dict(session=str(path.parent), turns=turns, mode="auto",
                        length="short", tools="many", passed=True)
            result, = summarize([task])
            assert result["requests"] == len(server.records) == 3
            assert result["queries"] == result["batches"] == result["query_rounds"] == 1
            assert result["passed"] == result["days"] == 1 and result["tool_errors"] == 0
            assert result["known_tokens"] == sum(sum(e["body"]["usage"][key] for key in ("uncached","cache_read","cache_write","output"))
                for e in events if e["kind"] == "model.called" and "usage" in e["body"])
            for bad in [[task, task], [dict(task, turns=[-1])]]:
                try:
                    list(summarize(bad))
                except ValueError:
                    continue
                raise AssertionError("accepted a repeated or missing turn")
            print(json.dumps(result))
    finally:
        server.shutdown()
