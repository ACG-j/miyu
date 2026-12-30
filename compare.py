"""针对两版真实 CLI 逐次建独立目录，断言旧现象和新结果。"""

import subprocess
import sys
import json
from pathlib import Path

print("Miyu    |    4 MCP servers (1 + 1 + 2 + 3 tools)    |    6 skill summaries")
print("A = full declarations    B = auto_lazy    |    Local scripted HTTP endpoint\n")
print(
    "Build   Protocol           Preset    Folded tools / skills    First request (bytes)    Discovered entries"
)
print("-" * 118)
for version, binary, resources in [("LL-4", *sys.argv[1:3]), ("LL-5", *sys.argv[3:5])]:
    for driver in ["openai-chat", "openai-responses"]:
        args = [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("measure.py")),
            binary,
            resources,
            "--driver",
            driver,
        ]
        lines = subprocess.check_output(args, text=True).splitlines()
        assert len(lines) == 2
        with open(f"{version}-{driver}.jsonl", "w") as log:
            for line in lines:
                print(line, file=log)
                data = json.loads(line)
                preset = data["preset"][-1].upper()
                tools, skills = data["lazy_tool_count"], data["lazy_skill_count"]
                entries = data["plugin_entries"] + (
                    ["skill_search"] if data["skill_search"] else []
                )
                active = version == "LL-5" and preset == "B"
                assert (tools, skills) == ((7, 6) if active else (0, 0))
                assert set(entries) == (
                    {"plugin_describe", "plugin_invoke", "skill_search"}
                    if active
                    else set()
                )
                print(
                    f"{version}    {driver:<19}{preset}              {tools} / {skills}                 {data['request_bytes']:>6}              {', '.join(entries) or '-'}",
                    flush=True,
                )
        print()
print(
    "All checks passed.   HTTP body size only.   Usage and cache reads are measured separately."
)
