"""End-to-end local contest tests. Never dispatch a live model in tests or CI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from unittest.mock import patch

import ab_solvers
from ab_bench import measure, rank
from ab_runtime import digest, read_json


def fake_solvers(folder, public):
    # Wait for all four invocations. A serial dispatcher would break this barrier.
    gate = threading.Barrier(4, timeout=10)
    cwd_seen = []
    calls = []

    def fake(cmd, cwd, env, input, **kwargs):
        assert cmd[0:2] == ["fake-codex", "exec"] and cmd[-1] == "-"
        assert "--ephemeral" in cmd and "--ignore-user-config" in cmd and "read-only" in cmd
        assert "SECRET_TEST" not in env and set(p.name for p in cwd.iterdir()) == {"schema.json"}
        text = input.decode()
        assert "PRIVATE_SENTINEL" not in text and str(folder) not in text
        assert json.loads(text.split("\n", 1)[1]) == public
        s, = [slot for slot, hint in ab_solvers.FOCUS.items() if hint in text]
        cwd_seen.append(cwd)
        calls.append(s)
        gate.wait()
        if s == "B":
            raise subprocess.TimeoutExpired(cmd, 1)
        response = json.dumps(dict(code="print(1)", explanation="test"))
        item = dict(type="agent_message", text=response)
        if s == "C":
            item = dict(type="command_execution")
        events = [dict(type="thread.started", thread_id="shared"),
                  dict(type="item.completed", item=item), dict(type="turn.completed")]
        return subprocess.CompletedProcess(cmd, 0, "\n".join(map(json.dumps, events)).encode(), b"")

    directory = folder / "synthetic replies"
    with patch.dict(os.environ, SECRET_TEST="PRIVATE_SENTINEL"), \
            patch.object(ab_solvers.shutil, "which", return_value="fake-codex"), \
            patch.object(ab_solvers.subprocess, "run", side_effect=fake):
        rows = ab_solvers.dispatch(directory, "py", public, 10)
        try:
            ab_solvers.dispatch(directory, "py", public, 10)
        except FileExistsError:
            pass
        else:
            raise AssertionError("second batch started")
    assert sorted(calls) == list("ABCD") and len(set(cwd_seen)) == 4
    assert not any(p.exists() for p in cwd_seen)
    assert [r["status"] for r in rows] == ["submitted", "timeout", "solver_failed", "duplicate_thread"]


def check(folder, call):
    cli = Path(__file__).resolve().with_name("arena.py")
    case = folder / "arena fixture"
    case.mkdir()
    statement = "# Double n\n## Sample 1\n```text\n1\n```\n```text\n2\n```\n"
    (case / "statement.md").write_text(statement, encoding="utf-8")
    (case / "private.md").write_text("PRIVATE_SENTINEL", encoding="utf-8")
    checker = case / "oracle.py"
    checker.write_text("""# PRIVATE_SENTINEL
def oracle(data): return int(data)*2
def random_case(seed): return str(seed+2)+'\\n'
def stress_case(): return '50000\\n',100000
def holdout_cases(): return ['79013\\n']
""", encoding="utf-8")
    root = folder / "arena results"

    def run(*args, **kwargs):
        return call(*args, tool=cli, **kwargs)

    cmd = ["prepare", case, "--rounds", "1", "--trials", "3", "--lang", "py", "--out"]
    plan = run(*cmd, root)
    preview = run("solve", root)
    assert preview["calls"] == 0 and not (root / "answers").exists()
    assert set(preview["public"]) == {"statement.md", "solve.md"}
    assert preview["public"]["statement.md"] == statement
    fake_solvers(folder, preview["public"])
    run("solve", root, "--run", "--sha256", "0" * 64, expect="reviewed ZIP")
    package = root / "public.zip"
    blob = package.read_bytes()
    package.write_bytes(blob + b"x")
    run("solve", root, expect="ZIP changed")
    package.write_bytes(blob)
    good, wrong, other = [folder / (x + ".py") for x in ("double", "wrong", "other")]
    good.write_bytes(b"print(int(input())*2)\n")
    bad = b"n=int(input())\nprint(n*2 if n!=79013 else 0)\n"
    wrong.write_bytes(bad)
    other.write_bytes(b"n=int(input())\nprint(n+n)\n")
    run("import", root, good, wrong, good, other)
    data = run("review", root)
    pins = [r["slot"] + "=" + r["sha256"] for r in data]
    assert pins[0] == "A=" + digest(good.read_bytes())
    run("judge", root, expect="review the source")
    run("judge", root, "--reviewed", "A=" + "0"*64, expect="unique reviewed")
    saved = root / "answers/B.py"
    saved.write_bytes(bad+b" ")
    run("judge", root, "--reviewed", *pins, expect="submission changed")
    saved.write_bytes(bad)
    result = run("judge", root, "--reviewed", *pins)
    rows = result["candidates"]
    assert result["suite_sha256"] == plan["suite_sha256"]
    assert set(result["time_order"]) == {"A", "D"}
    assert rows["B"]["status"] == "failed" and rows["B"]["failed_at"] == "holdout"
    assert "79013" not in json.dumps(result) and rows["C"]["duplicate_of"] == "A"
    assert (root / "ranking.md").is_file() and len(rows["D"]["measurements"]["stress"]) == 3
    if sys.platform in ("win32", "darwin", "linux"):
        assert set(result["memory_order"]) == {"A", "D"} and rows["A"]["peak_bytes"] > 0
        # Catch conversion errors between bytes and KiB on the supported platforms.
        sample = measure([sys.executable, "-I", "-c", "a=bytearray(16<<20); print(7)"],
                         None, b"", ["7"], 10)
        assert (12 << 20) <= sample["peak_bytes"] < (2 << 30), sample
    args = ["decide", root, "--reason", "fixture", "--sha256", result["ranking_sha256"]]
    run(*args, "--select", "B", expect="eligible")
    table = root / "ranking.json"
    raw = table.read_bytes()
    table.write_bytes(raw+b" ")
    run(*args, "--select", "A", expect="ranking changed")
    table.write_bytes(raw)
    receipt = run(*args, "--select", "D")
    assert not receipt["applied"] and receipt["source_sha256"] == digest(other.read_bytes())
    run(*args, "--select", "A", expect="FileExistsError")
    other_root = folder / "empty contest"
    run(*cmd, other_root)
    run("import", other_root, good, good, good, good)
    empty = run("judge", other_root, "--reject-all")
    assert not empty["time_order"] and empty["status"] == "no_eligible_candidate"
    run("decide", other_root, "--sha256", empty["ranking_sha256"], "--select", "none",
        "--reason", "no trusted submissions")
    assert read_json(other_root / "decision.json")["source_sha256"] is None
    tied = {s: dict(status="pass", time_ms=1, peak_bytes=v) for s, v in zip("ABC", [1, 1, 2])}
    assert rank(tied)["pareto"] == ["A", "B"] and tied["B"]["memory_rank"] == 1
    unknown = {"A": dict(status="pass", time_ms=2, peak_bytes=None)}
    assert rank(unknown)["memory_order"] == []
    try:
        measure([sys.executable, "-I", "-c", "import time; time.sleep(2)"], None, b"", [], 0.1)
    except (TimeoutError, subprocess.TimeoutExpired):
        pass
    else:
        raise AssertionError("timeout was ignored")
