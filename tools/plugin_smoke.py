"""Install from this checkout into a disposable Codex home, then test the installed copy."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from demo import ROOT, demo

MARKETPLACE = "algobridge-community"
PLUGIN_ID = "algobridge@" + MARKETPLACE
QUALIFIED = "algobridge:algobridge"


def list_skills(codex, cwd, env):
    # Ask the local host which copy it would use. No model turn or sign-in.
    with subprocess.Popen([codex, "app-server"], env=env, cwd=cwd, encoding="utf-8",
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(45, proc.kill)
        timer.start()

        def send(message):
            print(json.dumps(message), file=proc.stdin, flush=True)
            if "id" in message:
                for line in proc.stdout:
                    result = json.loads(line)
                    if result.get("id") == message["id"]:
                        if "error" in result:
                            raise RuntimeError(result["error"])
                        return result["result"]
                raise RuntimeError("app-server stopped before replying")

        try:
            client = dict(name="algobridge-test", title="AlgoBridge", version="1.0.0")
            send(dict(id=1, method="initialize", params=dict(clientInfo=client)))
            send(dict(method="initialized"))
            reply = send(dict(id=2, method="skills/list",
                              params=dict(cwds=[str(cwd)], forceReload=True)))
            entry, = reply["data"]
            if entry["errors"]:
                raise RuntimeError(entry["errors"])
            return [s for s in entry["skills"] if s.get("pluginId") == PLUGIN_ID]
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            timer.cancel()


def smoke(full):
    codex = shutil.which("codex")
    if not codex:
        raise SystemExit("Install Codex CLI with plugin and app-server support first.")
    with tempfile.TemporaryDirectory(prefix="ab host ") as temp:
        base = Path(temp).resolve()
        home, cwd = base / "codex-home", base / "consumer"
        home.mkdir()
        cwd.mkdir()
        env = dict(os.environ, HOME=str(base), USERPROFILE=str(base), CODEX_HOME=str(home),
                   APPDATA=str(base), LOCALAPPDATA=str(base), XDG_CONFIG_HOME=str(base),
                   XDG_CACHE_HOME=str(base), XDG_DATA_HOME=str(base))
        for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "PYTHONPATH"):
            env.pop(key, None)

        def plugin(*args):
            result = subprocess.run([codex, "plugin", *args, "--json"], env=env, cwd=cwd,
                                    capture_output=True, timeout=60)
            if result.returncode:
                raise RuntimeError((result.stderr or result.stdout).decode("utf-8", "replace"))
            return json.loads(result.stdout)

        version = subprocess.run([codex, "--version"], cwd=cwd, env=env, check=True,
                                 capture_output=True, timeout=30)
        print(version.stdout.decode().strip())
        added = plugin("marketplace", "add", str(ROOT))
        if added["marketplaceName"] != MARKETPLACE or added["alreadyAdded"]:
            raise RuntimeError("expected a fresh local marketplace")
        result = plugin("add", PLUGIN_ID)
        installed = Path(result["installedPath"]).resolve()
        installed.relative_to(home / "plugins/cache")
        declared = json.loads((ROOT / "plugins/algobridge/plugin.json").read_bytes())
        if result["version"] != declared["version"] or result["pluginId"] != PLUGIN_ID:
            raise RuntimeError("wrong plugin identity")
        listing, = plugin("list", "--marketplace", MARKETPLACE)["installed"]
        if not listing["enabled"] or listing["pluginId"] != PLUGIN_ID:
            raise RuntimeError("plugin disabled or missing")
        items = list_skills(codex, cwd, env)
        skill = installed / "skills/algobridge"
        expected = {QUALIFIED: skill / "SKILL.md",
                    "algobridge:settings": installed / "skills/settings/SKILL.md"}
        if len(items) != 2 or {item["name"]: Path(item["path"]).resolve()
                               for item in items if item["enabled"]} != expected:
            raise RuntimeError("unexpected skill resolution")

        def settings(*args):
            proc = subprocess.run([sys.executable, "-X", "utf8", "-B", skill / "scripts/arena.py",
                                   "settings", *args], cwd=cwd, env=env, check=True,
                                  capture_output=True, timeout=20)
            return json.loads(proc.stdout)

        initial = settings()
        if initial["saved"] or initial["settings"]["mode"] != "auto":
            raise RuntimeError("unexpected initial settings")
        if settings("set", "--count", "3", "--mode", "confirm")["calls"] != 0:
            raise RuntimeError("settings started a solver")
        saved = settings("show")
        if (saved["settings"] != dict(count=3, model="auto", mode="confirm")
                or Path(saved["path"]) != home / "algobridge/settings.json"):
            raise RuntimeError("unexpected settings path or values")
        if (settings("set", "--mode", "manual")["settings"]["mode"] != "manual"
                or settings("reset")["settings"] != initial["settings"]):
            raise RuntimeError("solver mode switch or reset failed")
        source = ROOT / "plugins/algobridge"
        for src in source.rglob("*"):
            if src.is_file() and "__pycache__" not in src.parts:
                if (installed / src.relative_to(source)).read_bytes() != src.read_bytes():
                    raise RuntimeError(f"installed file differs: {src.name}")
        print(f"Loaded {QUALIFIED} v{result['version']} from isolated cache", flush=True)
        demo(skill)
        if full:
            subprocess.run([sys.executable, "-X", "utf8", "-B", skill / "scripts/selftest.py"],
                           check=True, cwd=cwd, env=env, timeout=600)
        plugin("remove", PLUGIN_ID)
        if (installed.exists() or plugin("list", "--marketplace", MARKETPLACE)["installed"]
                or list_skills(codex, cwd, env)):
            raise RuntimeError("plugin still loaded after removal")
        plugin("marketplace", "remove", MARKETPLACE)
        if not Path(saved["path"]).exists():
            raise RuntimeError("settings removed with the plugin cache")
    print("Plugin removal and isolated home cleanup passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="run the installed regression suite too")
    smoke(parser.parse_args().full)
