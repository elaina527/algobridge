"""Pin explicitly supplied executables and build reviewed source in disposable directories."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile

from ab_runtime import child_env, positive, run, workspace

PROGRAM = "program.exe" if os.name == "nt" else "program"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_tools(spec):
    expect = spec.get("expect", {})
    if (not isinstance(expect, dict) or set(expect) - {"check", "accept"} or
            not all(isinstance(x, str) and x and x == x.strip() and len(x.splitlines()) == 1
                    for x in expect.values())):
        raise ValueError("expect maps check or accept to a required final line")
    programs = [spec[name][0] for name in ("check", "accept", "command")]
    if "build" in spec:
        build = spec["build"]
        if not isinstance(build, dict) or set(build) - {"argv", "timeout"}:
            raise ValueError("build needs argv and optional timeout")
        positive(build.get("timeout", 60), "build timeout")
        cmd = build.get("argv")
        if (not isinstance(cmd, list) or not cmd or not all(isinstance(a, str) and a for a in cmd)
                or cmd[1:].count("{output}") != 1 or not cmd[0].startswith("@")
                or cmd[0] == "@artifact" or programs[2] != "@artifact"):
            raise ValueError("build needs @tool, one {output} argument and @artifact measurement")
        programs.append(cmd[0])
    elif "@artifact" in programs:
        raise ValueError("@artifact requires a build step")
    names = {name[1:] for name in programs if name.startswith("@") and name != "@artifact"}
    if any(not re.fullmatch(r"[a-zA-Z][a-zA-Z_0-9]*", name) for name in names):
        raise ValueError("invalid @tool name")
    return names


def bind(spec, bindings):
    names = validate_tools(spec)
    result = {}
    for item in bindings:
        name, _, choice = item.partition("=")
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z_0-9]*", name) or not choice or name in result:
            raise ValueError("supply unique --tool name=executable bindings")
        found = shutil.which(choice)
        if found is None:
            raise ValueError(f"cannot find tool {name}")
        path = Path(found).resolve(strict=True)
        result[name] = {"path": str(path), "sha256": sha(path)}
    if set(result) != names:
        raise ValueError(f"required --tool names: {sorted(names)}")
    return result


def recover_builds(registered, execute):
    """Only remove intact, completed outputs. Never recursively remove a stale workspace."""
    root = Path(tempfile.gettempdir()).resolve()
    results = {}
    for name, expected in registered.items():
        results[name] = "preserved"
        if not re.fullmatch(r"algobridge-[a-z0-9_]+", name):
            continue
        directory = root / name
        path = directory / PROGRAM
        try:
            if path.is_symlink() or path.resolve() != path:
                continue
            if not path.exists():
                results[name] = "absent"
                continue
            if not path.is_file() or sha(path) != expected:
                continue
            if not execute:
                results[name] = "removable"
                continue
            path.unlink()
            results[name] = "removed"
            directory.rmdir()  # Only when empty. Never touch unrelated contents.
        except (OSError, RuntimeError):
            continue
    return results


class Toolchain:
    def __init__(self, spec, tools, stack, remember=None):
        self.spec = spec
        self.tools = tools
        self.stack = stack
        self.remember = remember
        self.artifacts = {}
        self.records = {}

    def verify(self):
        if set(self.tools) != validate_tools(self.spec):
            raise ValueError("tool bindings differ from plan")
        for name, info in self.tools.items():
            if sha(Path(info["path"])) != info["sha256"]:
                raise ValueError(f"tool changed: {name}")

    def argv(self, key, side):
        cmd = self.spec[key]
        if cmd[0] == "@artifact":
            if sha(self.artifacts[side]) != self.records[side]["sha256"]:
                raise ValueError(f"{side} build artifact changed")
            return [str(self.artifacts[side]), *cmd[1:]]
        if cmd[0].startswith("@"):
            return [self.tools[cmd[0][1:]]["path"], *cmd[1:]]
        return cmd

    def build(self, directory, side, budget):
        build = self.spec.get("build")
        if not build:
            return
        name, *args = build["argv"]
        driver = self.tools[name[1:]]["path"]
        dest = self.stack.enter_context(workspace()) / PROGRAM
        argv = [driver] + [str(dest) if a == "{output}" else a for a in args]
        with workspace() as temp:
            _, ms, _ = run(argv, directory, child_env(temp, driver), b"",
                           budget.start(build.get("timeout", 60)), f"{side} build")
        if not dest.is_file() or dest.is_symlink() or not dest.stat().st_size:
            raise ValueError(f"{side} build produced no usable executable")
        self.records[side] = {"sha256": sha(dest), "ms": ms, "compiler": name}
        self.artifacts[side] = dest
        if self.remember:
            self.remember(dest.parent.name, self.records[side]["sha256"])
