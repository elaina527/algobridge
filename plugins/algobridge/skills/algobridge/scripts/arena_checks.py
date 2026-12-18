"""End-to-end local contest tests. Never dispatch a live model in tests or CI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import ab_settings
import ab_solvers
import arena
from ab_bench import measure, rank
from ab_runtime import digest, read_json


def fake_solvers(folder, public):
    # Wait for all four invocations. A serial dispatcher would break this barrier.
    gate = threading.Barrier(4, timeout=10)
    cwd_seen = []
    calls = []

    def fake(cmd, cwd, env, input, **kwargs):
        assert cmd[0:2] == ["fake-codex", "exec"] and cmd[-1] == "-"
        assert "--model" not in cmd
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
        rows = ab_solvers.dispatch(directory, "py", public, 10, count=4, model="auto")
        try:
            ab_solvers.dispatch(directory, "py", public, 10, count=4, model="auto")
        except FileExistsError:
            pass
        else:
            raise AssertionError("second batch started")
    assert sorted(calls) == list("ABCD") and len(set(cwd_seen)) == 4
    assert not any(p.exists() for p in cwd_seen)
    assert [r["status"] for r in rows] == ["submitted", "timeout", "solver_failed", "duplicate_thread"]


def reassessment_checks(folder, call, run):
    def check(*args):
        result = run("brief", *args)
        assert result["calls"] == 0
        return result["independent_review"]

    assert not check()["recommended"]
    for reason in ("hotspot", "scaling", "repeated-work", "unproven-limit", "requested"):
        review = check("--signal", reason, "--signal", reason)
        assert review["recommended"] and review["triggers"] == [reason]
    for gains in (("5",), ("10", "4"), ("3", "4", "10")):
        assert not check("--gains-pct", *gains)["recommended"]
    for mode, count in (("manual", 0), ("confirm", 2), ("auto", 2)):
        result = run("brief", "--mode", mode, "--signal", "repeated-work",
                     "--gains-pct", "14", "9.99", "-1")
        assert result["independent_review"]["triggers"] == ["repeated-work", "plateau"]
        assert result["calls"] == 0 and result["planned"] == count and result["solver_mode"] == mode
    run("brief", "--gains-pct", "nan", "2", expect="finite gain")
    run("brief", "--expect-head", "0"*64, expect="requires --history")

    log = folder / "private-reviews.jsonl"
    def record(name, ms, workload="same", direction="lower"):
        target, report = folder / (name + "-plan.json"), folder / (name + "-metrics.json")
        old = dict(trace=workload, ms=100)
        plan = dict(invariants=["trace"], metrics={"ms": direction}, control={"primary": "ms"},
                    rounds=8, pairs=[[old, dict(old, ms=ms), old]] * 8)
        target.write_text(json.dumps(plan), encoding="utf-8")
        call("compare", target, "--out", report)
        return call("add", log, "--hypothesis", "PRIVATE_SENTINEL", "--reason", "private notes",
                    "--decision", "defer", "--report", report, "--artifact", target,
                    tool=Path(__file__).with_name("history.py"))["head"]

    record("first", 96)
    head = record("replay", 96)
    assert check("--history", log, "--expect-head", head)["recent_gains_pct"] == [4]
    new = record("second", 93)
    run("brief", "--history", log, "--expect-head", head, expect="unexpected journal head")
    review = check("--history", log)
    assert review["journal_head"] == new and review["triggers"] == ["plateau"]
    assert review["recent_gains_pct"] == [4, 7] and "PRIVATE_SENTINEL" not in json.dumps(review)
    audited = call("check", log, "--expect-head", new, tool=Path(__file__).with_name("history.py"))
    assert audited["independent_review"] == review
    record("different", 91, workload="other")
    assert check("--history", log)["recent_gains_pct"] == [9]
    record("reverse", 102, workload="other", direction="higher")
    assert not check("--history", log)["recommended"]
    (folder / "first-plan.json").write_bytes(b"{}")
    run("brief", "--history", log, expect="evidence changed")


def mode_checks(path, run, root):
    legacy = b'{"count": 4, "model": "fixture"}'
    path.write_bytes(legacy)
    assert run("settings", "show")["settings"] == dict(count=4, model="fixture", mode="auto")
    assert path.read_bytes() == legacy
    auto = run("solve", root)
    assert auto["next_action"] == "review_and_run" and auto["planned"] == 4 and auto["calls"] == 0
    confirm = run("settings", "set", "--mode", "confirm")
    assert confirm["settings"] == dict(count=4, model="fixture", mode="confirm")
    assert run("brief")["next_action"] == "ask_user"
    pending = run("solve", root)
    assert pending["solver_mode"] == "confirm" and pending["calls"] == 0
    assert pending["preview_sha256"] != auto["preview_sha256"]
    run("solve", root, "--confirmed", expect="only valid with --run")
    assert run("settings", "set", "--count", "3")["settings"]["mode"] == "confirm"
    run("settings", "set", "--mode", "manual", "--model", "auto")
    manual = run("solve", root)
    assert manual["planned"] == 0 and not manual["prompts"] and manual["next_action"] == "handoff"
    assert run("brief")["planned"] == 0
    assert run("brief", "--mode", "confirm")["planned"] == 3
    once = run("solve", root, "--mode", "auto", "--count", "1")
    assert once["solver_mode"] == "auto" and once["planned"] == 1 and once["calls"] == 0
    assert run("settings")["settings"] == dict(mode="manual", count=3, model="auto")
    run("solve", root, "--run", "--confirmed", expect="manual mode")
    assert not (root / "answers").exists()
    run("settings", "set", "--mode", "auto")
    assert read_json(path) == dict(count=3, model="auto")
    for bad, error in [('{"count": 2, "model": "auto", "mode": "unknown"}', "mode must be"),
                       ('{"count": 2, "mode": "auto"}', "invalid AlgoBridge settings"),
                       ('{"count": 2, "model": "auto", "extra": 1}', "invalid AlgoBridge settings")]:
        path.write_text(bad, encoding="utf-8")
        run("brief", "--mode", "auto", expect=error)
        assert path.read_text(encoding="utf-8") == bad


def settings_checks(folder, plan, public, run, root):
    defaults = {"count": 2, "model": "auto", "mode": "auto"}
    initial = run("settings")
    assert not initial["saved"] and initial["settings"] == defaults
    assert initial["modes"] == ["auto", "confirm", "manual"]
    path = Path(initial["path"])
    assert path == folder / "codex-home" / "algobridge" / "settings.json"
    audience = run("brief")
    assert audience["level"] == "expert" and "Codeforces 3000+" in audience["assumption"]
    assert audience["solver_mode"] == "auto" and audience["next_action"] == "review_and_run"
    assert audience["calls"] == 0 and audience["model"] == "auto" and audience["planned"] == 2
    assert not path.exists()
    run("brief", "--model", "bad id", expect="model ID")
    run("brief", "--count", "0", expect="1..8")
    run("settings", "set", expect="needs")
    for value in ("0", "9"):
        run("settings", "set", "--count", value, expect="1..8")
    run("settings", "set", "--model", "bad id", expect="model ID")
    assert not path.exists()
    run("settings", "set", "--count", "8")
    saved = path.read_bytes()
    once = run("brief", "--level", "standard", "--model", "fixture", "--count", "1")
    assert once["level"] == "standard" and "Codeforces" not in once["assumption"]
    assert once["model"] == "fixture" and once["planned"] == 1 and once["calls"] == 0
    assert path.read_bytes() == saved and run("brief") == dict(audience, planned=8)
    assert run("solve", root)["planned"] == 8
    preview = run("solve", root, "--count", "1", "--model", "auto")
    assert preview["planned"] == 1 and preview["calls"] == 0
    assert run("settings", "show")["settings"]["count"] == 8
    mode_checks(path, run, root)
    path.write_text('{"count": true, "model": "auto"}', encoding="utf-8")
    run("solve", root, expect="1..8")
    assert run("settings", "reset")["settings"] == defaults
    pages = {None: dict(data=[dict(id="hidden", hidden=True)], nextCursor="2"),
             "2": dict(data=[dict(id="opaque", model="fixture", isDefault=True)])}

    def request(method, params):
        assert method == "model/list" and params["includeHidden"] is False
        return pages[params.get("cursor")]

    models = ab_settings.catalog(request)
    assert models == [dict(id="fixture", name="fixture", default=True)]
    reject = TestCase().assertRaisesRegex
    with reject(ValueError, "pagination"):
        ab_settings.catalog(lambda *args: pages[None])
    calls = []

    def fake(cmd, input, **kwargs):
        assert cmd[0:2] == ["fake-codex", "exec"]
        assert cmd[cmd.index("--model") + 1] == "fixture"
        assert b"Codeforces" not in input and b"problem_setter_only" not in input
        assert b"independent_review" not in input and b"unproven-limit" not in input
        assert "下界证明" in input.decode()
        slot, = [s for s, hint in ab_solvers.FOCUS.items() if hint in input.decode()]
        calls.append(slot)
        answer = json.dumps(dict(code="print(1)", explanation="test"))
        events = [dict(type="thread.started", thread_id=slot),
                  dict(type="item.completed", item=dict(type="agent_message", text=answer)),
                  dict(type="turn.completed")]
        return subprocess.CompletedProcess(cmd, 0, "\n".join(map(json.dumps, events)).encode(), b"")

    with patch.dict(os.environ, CODEX_HOME=str(folder / "codex-home")), \
            patch.object(ab_settings, "list_models", return_value=models) as catalog, \
            patch.object(ab_solvers.shutil, "which", return_value="fake-codex"), \
            patch.object(ab_solvers.subprocess, "run", side_effect=fake):
        with reject(ValueError, "unavailable"):
            ab_settings.update(count=7, model="hidden")
        assert ab_settings.effective() == defaults
        assert ab_settings.update(model="fixture") == dict(defaults, model="fixture")
        for count, mode in ((1, "auto"), (2, "auto"), (2, "confirm"), (8, "auto")):
            batch = folder / f"mock-{count}-{mode}"
            batch.mkdir()
            (batch / "plan.json").write_bytes((root / "plan.json").read_bytes())
            ab_settings.update(count=count, mode=mode)
            args = SimpleNamespace(root=batch, action="solve", run=False, seconds=10,
                                   model=None, count=None, mode=None, confirmed=False, sha256=plan["package_sha256"])
            pre = arena.collect(args, plan, public)
            assert pre["planned"] == count and pre["model"] == "fixture"
            args.run, args.preview_sha256 = True, pre["preview_sha256"]
            ab_settings.update(mode="manual")
            with reject(ValueError, "manual mode"):
                arena.collect(args, plan, public)
            ab_settings.update(mode="auto" if mode == "confirm" else "confirm")
            with reject(ValueError, "stale"):
                arena.collect(args, plan, public)
            ab_settings.update(mode=mode)
            if mode == "confirm":
                with reject(ValueError, "requires user approval"):
                    arena.collect(args, plan, public)
                args.confirmed = True
            ab_settings.update(count=3)
            with reject(ValueError, "stale"):
                arena.collect(args, plan, public)
            args.count, args.model = count, "auto"
            with reject(ValueError, "stale"):
                arena.collect(args, plan, public)
            args.model = "fixture"
            catalog.return_value = []
            with reject(ValueError, "unavailable"):
                arena.collect(args, plan, public)
            assert not calls and not (batch / "answers").exists()
            catalog.return_value = models
            if count == 1:
                # An explicit one-off override must leave the user's saved mode intact.
                ab_settings.update(mode="manual")
                args.mode = "auto"
            actual = arena.collect(args, plan, public)
            assert actual["requested_model"] == "fixture" and actual["count"] == count
            assert actual["solver_mode"] == mode and actual["mode"] == "solve"
            assert sorted(calls) == list(ab_solvers.SLOTS[:count])
            assert all(r["status"] == "submitted" for r in arena.submissions(batch, plan))
            assert ab_settings.effective()["count"] == 3
            assert ab_settings.effective()["mode"] == ("manual" if count == 1 else mode)
            calls.clear()
    assert run("settings", "reset")["settings"] == defaults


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
    assert preview["planned"] == 2 and preview["model"] == "auto"
    assert set(preview["public"]) == {"statement.md", "solve.md"}
    assert preview["public"]["statement.md"] == statement
    reassessment_checks(folder, call, run)
    assert run("solve", root) == preview and not (root / "answers").exists()
    settings_checks(folder, plan, preview["public"], run, root)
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
    run("settings", "set", "--mode", "manual")
    legacy = run("import", root, good, wrong, good, other)
    assert legacy.pop("count") == 4
    (root / "submissions.json").write_text(json.dumps(legacy), encoding="utf-8")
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
    run("import", other_root, good, good)
    run("settings", "set", "--count", "1")
    assert len(run("review", other_root)) == 2
    run("review", other_root, "--slot", "C", expect="slot unavailable")
    empty = run("judge", other_root, "--reject-all")
    assert len(empty["candidates"]) == 2
    run("decide", other_root, "--sha256", empty["ranking_sha256"], "--select", "H",
        "--reason", "missing", expect="slot unavailable")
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
