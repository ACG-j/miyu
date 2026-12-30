"""真实 Miyu CLI + 隔离的合成技能和 MCP 目录。"""

import json
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def prepared(binary, resources, config, credentials, selection, command):
    with tempfile.TemporaryDirectory(prefix="ll2-") as tmp:
        home = Path(tmp) / "data"
        home.mkdir()
        workspace = home.parent / "workspace"
        workspace.mkdir()
        distro = home.parent / "empty"
        distro.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("MIYU_")}
        env.update(
            MIYU_HOME=str(home),
            MIYU_RESOURCES=str(Path(resources).resolve()),
            MIYU_DISTRO_PACKAGES=str(distro),
        )

        def cli(*words):
            result = subprocess.run(
                [str(Path(binary).resolve()), *words],
                cwd=workspace,
                env=env,
                capture_output=True,
                text=True,
                timeout=100,
            )
            if result.returncode:
                if credentials:
                    raise RuntimeError(
                        "CLI failure "
                        + str(result.returncode)
                        + " "
                        + str(
                            [
                                s
                                for s in [
                                    "401",
                                    "403",
                                    "429",
                                    "500",
                                    "502",
                                    "503",
                                    "timeout",
                                    "not found",
                                    "invalid",
                                    "unavailable",
                                    "permission",
                                    "forbidden",
                                    "connection",
                                    "model",
                                    "key",
                                    "quota",
                                    "balance",
                                ]
                                if s in result.stderr.lower()
                            ]
                        )
                    )
                raise RuntimeError(result.stderr)
            return result.stdout

        cli("core", "start")
        try:
            cli("core", "stop")
            if credentials:
                dest = home / "etc/private/secrets.toml"
                dest.parent.mkdir(exist_ok=True, mode=0o700)
                dest.write_text(credentials)
                dest.chmod(0o600)
            cmd = json.dumps(command + [str(home / "observed.jsonl")])
            (home / "etc/config.toml").write_text(
                config + f"\n[mcp.stats]\ncommand = {cmd}\n"
            )
            path = home / "root/presets/synthetic.toml"
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(selection)
            cli("core", "start")
            until = time.monotonic() + 12
            while not (home / "var/cache/mcp/stats.json").exists():
                if time.monotonic() > until:
                    raise RuntimeError("MCP missing")
                time.sleep(0.03)

            def ask(model, prompt):
                return cli(
                    "ask",
                    "--no-persona",
                    "--no-memory",
                    "--timeout",
                    "80s",
                    "--preset",
                    "synthetic",
                    "--permission",
                    "read-only",
                    "--model",
                    model,
                    prompt,
                )

            yield home, cli, ask
        finally:
            cli("core", "stop")
