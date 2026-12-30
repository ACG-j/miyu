import argparse
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

from verify import DONE, Endpoint

parser = argparse.ArgumentParser()
parser.add_argument("binary", type=lambda value: Path(value).resolve())
parser.add_argument("resources", type=lambda value: Path(value).resolve())
parser.add_argument(
    "--driver", choices=["openai-chat", "openai-responses"], default="openai-responses"
)
args = parser.parse_args()


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def files(home):
    for path in (home / "root/sessions").glob("*/*.jsonl"):
        yield from map(json.loads, path.read_text().splitlines())


def metrics(case, server, home):
    events = list(files(home))
    creating = next(
        e
        for e in reversed(events)
        if e["kind"] == "session.created" and e["body"].get("preset") == case
    )
    digest = creating["body"]["policy"][7:]
    snap = json.loads((home / "root/blobs" / digest[:2] / digest).read_text())
    first, req_bytes = server.records[0]
    names = [
        (item["function"] if "function" in item else item)["name"]
        for item in first["tools"]
    ]
    counters = dict(
        preset=case,
        tools=len(names),
        tools_bytes=len(compact(first["tools"])),
        request_bytes=req_bytes,
        plugin_entries=[n for n in names if n.startswith("plugin_")],
        skill_search="skill_search" in names,
        lazy_tool_count=len(snap.get("lazy", {}).get("names", [])),
        lazy_skill_count=len(snap.get("skill_search", {}).get("items", [])),
        declared_skill_count=(snap.get("skills") or "").count("\n"),
        skill_block_bytes=len((snap.get("skills") or "").encode()),
        auto_candidates=sum("lazy_group" in t for t in snap.get("tools", [])),
    )
    print(json.dumps(counters, ensure_ascii=False), flush=True)
    return counters


with (
    tempfile.TemporaryDirectory(prefix="ll5-") as tmp,
    ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server,
):
    root = Path(tmp)
    home = root / "data"
    resources = args.resources
    (root / "empty").mkdir()
    env = dict(
        HOME=str(root / "home"),
        PATH=os.environ["PATH"],
        LANG="C.UTF-8",
        MIYU_HOME=str(home),
        XDG_CACHE_HOME=str(root / "cache"),
        XDG_CONFIG_HOME=str(root / "config"),
        XDG_DATA_HOME=str(root / "share"),
        MIYU_DISTRO_PACKAGES=str(root / "empty"),
        MIYU_RESOURCES=str(resources),
        MIYU_CORE_BIN=str(args.binary),
        HTTP_PROXY="http://127.0.0.1:9",
        HTTPS_PROXY="http://127.0.0.1:9",
        ALL_PROXY="http://127.0.0.1:9",
        NO_PROXY="127.0.0.1,localhost",
    )
    (root / "home").mkdir()
    server.driver = args.driver
    server.calls = []
    server.records = []
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def cli(*words):
        p = subprocess.run(
            [str(args.binary), *words],
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
        )
        if p.returncode:
            raise RuntimeError(
                f"Miyu {words[0]} failed ({p.returncode})\n{p.stderr}\n{p.stdout}"
            )
        return p.stdout

    try:
        cli("core", "start")
        cli("core", "stop")
        servers = ""
        flags = ""
        for i, count in enumerate([1, 1, 2, 3]):
            command = [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("fixture.py").resolve()),
                str(count),
            ]
            servers += f"[mcp.sample{i}]\ncommand = {json.dumps(command)}\n"
            flags += f"mcp-sample{i} = true\n"
        for i in range(6):
            name = f"sample-{i}"
            folder = home / "root/skills" / name
            folder.mkdir(parents=True)
            desc = (
                "Organize sample records and list the identifiers in chronological order. "
                * 4
            )
            (folder / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: {desc}\n---\nReturn the sample total."
            )
            flags += f"skill-{name} = true\n"
        (home / "etc/config.toml").write_text(f"""
[providers.ll-test]
driver = "{server.driver}"
base_url = "http://127.0.0.1:{server.server_port}"
local = true

[providers.ll-test.models.demo]
window = 100000

{servers}
""")
        (home / "root/presets").mkdir(parents=True, exist_ok=True)
        for case, auto in (("ll-a", "false"), ("ll-b", "true")):
            (home / f"root/presets/{case}.toml").write_text(
                f'[preset]\nname="{case}"\nunlisted="off"\nauto_lazy={auto}\n[software]\nbase-read=true\n[features]\n{flags}'
            )
        cli("core", "start")
        until = time.monotonic() + 12
        while not all(
            (home / f"var/cache/mcp/sample{i}.json").exists() for i in range(4)
        ):
            if time.monotonic() > until:
                raise RuntimeError("Missing MCP registration")
            time.sleep(0.05)
        for case in ("ll-a", "ll-b"):
            server.records.clear()
            assert DONE in cli(
                "ask",
                "--permission",
                "read-only",
                "--no-persona",
                "--no-memory",
                "--preset",
                case,
                "--model",
                "ll-test/demo",
                "Reply with the check marker.",
            )
            report = metrics(case, server, home)
            if case == "ll-a":
                assert report["declared_skill_count"] == 6
                assert report["lazy_tool_count"] == report["lazy_skill_count"] == 0
            else:
                assert report["auto_candidates"] == 7
    finally:
        cli("core", "stop")
        server.shutdown()
