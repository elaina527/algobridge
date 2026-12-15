"""Exercise real source substitution, post-install failure and single-file restore."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack

import history
from ab_runtime import digest, read_json
from ab_session import writer
from ab_tools import Toolchain, bind, recover_builds
from tune import Budget, write


def interrupt(here, root, action, *args, journal=""):
    """Kill a child at a deterministic boundary without running its finally blocks."""
    code = """
import os, sys
sys.path.insert(0, sys.argv.pop(1))
import evolve
mode = sys.argv.pop(1)
write = evolve.history.write_tail
def crash_append(log, tail, create):
    if mode == "middle":
        # Leave an incomplete UTF-8 character, not just an incomplete JSON field.
        end = next(i for i, c in enumerate(tail) if c >= 128) + 1
        write(log, tail[:end], create)
    elif mode == "synced":
        write(log, tail, create)
    elif mode != "before":
        raise AssertionError(mode)
    os._exit(73)
gate = evolve.Experiment.gate
def crash(self, name, directory, label, side="baseline"):
    if label == "migration check":
        os._exit(73)
    if label == "candidate check" and sys.argv[1] == "trial":
        self.budget.start(5)
        os._exit(73)
    return gate(self, name, directory, label, side)
if mode:
    evolve.history.write_tail = crash_append
else:
    evolve.Experiment.gate = crash
sys.exit(evolve.main())
"""
    with tempfile.TemporaryDirectory(dir=root.parent) as td:
        env = dict(os.environ, TMP=td, TEMP=td, TMPDIR=td)
        child = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code, here, journal,
                                action, root, *args, "--run"], env=env, capture_output=True, timeout=30)
        assert child.returncode == 73, (child.stdout, child.stderr)
    state = read_json(root/"state.json")
    assert action == "recover" or state["pending"]["operation"] == action
    return state


def journal_checks(here, folder, ev, call, root, bad):
    clone = shutil.copytree(root, folder/"journal interruption")
    log = clone/"history.jsonl"
    state = interrupt(here, clone, "trial", bad, "--sha256", digest(bad.read_bytes()),
                      "--hypothesis", "记录失败候选", journal="before")
    row = state["pending"]["journal"]
    preview = ev("recover", clone)
    assert preview["recovery"] == "complete_record" and preview["journal"]["present_bytes"] == 0
    assert not log.exists() and ev("status", clone)["head"] is None
    with history.journal_writer(log):
        ev("recover", clone, "--run", expect="active writer")
    first = ev("recover", clone, "--run")
    prefix = history.canonical(row) + b"\n"
    assert log.read_bytes() == prefix and first["head"] == row["sha256"]
    assert first["attempts"] == 1 and first["launches"] == state["launches"] == 4
    assert first["last_decision"] == "discard" and first["status"] == "ready"

    good = folder/"good.py"
    good.write_bytes(b"level = 1\n")
    state = interrupt(here, clone, "trial", good, "--sha256", digest(good.read_bytes()),
                      "--hypothesis", "验证候选", journal="middle")
    row = state["pending"]["journal"]
    partial = log.read_bytes()
    complete = prefix + history.canonical(row) + b"\n"
    assert partial.startswith(prefix) and complete.startswith(partial) and partial[-1] >= 128
    ev("recover", clone, "--run", "--expect-head", "f"*64, expect="unexpected experiment head")
    preview = ev("recover", clone, "--expect-head", first["head"])
    assert preview["journal"]["missing_bytes"] == len(complete)-len(partial)
    assert log.read_bytes() == partial
    corrupt = shutil.copytree(clone, folder/"foreign tail")
    other = corrupt/"history.jsonl"
    other.write_bytes(partial+b"unrelated")
    ev("recover", corrupt, "--run", expect="tail differs")
    assert other.read_bytes() == partial+b"unrelated"
    other.write_bytes(b" "+partial[1:])
    ev("recover", corrupt, "--run", expect="JSON")
    other.write_bytes(partial)
    (corrupt/"002/measurements.json").write_bytes(b"changed")
    ev("recover", corrupt, "--run", expect="evidence changed")
    assert other.read_bytes() == partial

    # Kill recovery itself just after syncing the missing bytes.
    interrupt(here, clone, "recover", journal="synced")
    assert log.read_bytes() == complete
    assert ev("recover", clone)["journal"]["missing_bytes"] == 0
    joined = ev("recover", clone, "--expect-head", first["head"], "--run")
    assert log.read_bytes() == complete and joined["status"] == "qualified"
    assert joined["attempts"] == 2 and joined["launches"] == state["launches"]
    assert joined["winner"] == digest(good.read_bytes()) and joined["head"] == row["sha256"]
    ev("recover", clone, "--run", expect="no interrupted")
    state = interrupt(here, clone, "finish", journal="synced")
    preview = ev("recover", clone)
    assert preview["journal"]["missing_bytes"] == 0 and preview["await_finish"]
    result = ev("recover", clone, "--run")
    assert result["status"] == "confirmed" and result["launches"] == state["launches"]
    assert not (clone/"project").exists() and "acceptance" not in result
    assert len(result["interruptions"]) == 3
    page = folder/"awaiting.html"
    call(clone, "--out", page, tool=here/"report.py")
    assert "等待副本验收" in page.read_text(encoding="utf-8")
    resumed = ev("finish", clone, "--expect-head", result["head"], "--run")
    assert resumed["head"] == result["head"] and resumed["status"] == "applied"
    assert resumed["launches"] == result["launches"] + 4
    assert ev("rollback", clone, "--run")["status"] == "restored"
    assert call("check", log, "--expect-head", result["head"], tool=here/"history.py")["count"] == 3
    archive = folder/"reconciled"
    receipt = call("export", clone, "--out", archive, tool=here/"handoff.py")
    assert receipt["replayed"] == 2 and receipt["entries"] == 3


def check(folder, call):
    here = Path(__file__).resolve().parent
    project = folder / "source fixture"
    project.mkdir()
    target = project / "engine.py"
    target.write_bytes(b"level = 0\n")
    original = digest(target.read_bytes())
    (project / "extra").write_bytes(b"independent")
    harness = folder / "run_source.py"
    harness.write_text("""import json, sys
from engine import level
if sys.argv[1] == "measure":
    print(json.dumps({"answer": 1, "ms": 10 if level else 30}))
elif sys.argv[1] == "check":
    if level != -2:
        print("PASS")
    if level == -2:
        sys.exit(0)
    sys.exit(int(level < 0))
elif sys.argv[1] == "accept":
    sys.exit(17 if level == 2 else 0)
""", encoding="utf-8")
    cmd = ["@py", "-B", "run_source.py"]
    spec = {"command": cmd+["measure"], "check": cmd+["check"], "accept": cmd+["accept"],
            "expect": {"check": "PASS"},
            "target": "engine.py", "files": ["engine.py", "extra"], "harness": ["run_source.py"],
            "comparison": {"metrics": {"ms": "lower"}, "invariants": ["answer"],
                           "control": {"primary": "ms"}, "rounds": 7, "min_gain_pct": 10},
            "budget": {"max_trials": 2, "patience": 2, "seconds": 90, "max_launches": 60}}
    plan = folder / "source.json"
    write(plan, spec)
    proposal = folder / "new engine.py"

    def ev(*args, expect=None):
        return call(*args, tool=here/"evolve.py", expect=expect)

    ev("init", plan, "--project", project, "--out", project/"run", expect="outside the original")
    # A tiny driver checks staging and pinning even when no C++ compiler is installed.
    builder = ["@py", "-B", "-c", "import pathlib,sys;pathlib.Path(sys.argv[1]).write_bytes(b'fixture')",
               "{output}"]
    compiled = dict(spec, command=["@artifact", "measure"], build={"argv": builder})
    budget = Budget(spec["budget"], {})
    builds = {}
    with ExitStack() as stack:
        tools = Toolchain(compiled, bind(compiled, ["py="+sys.executable]), stack, builds.__setitem__)
        tools.verify()
        tools.build(project, "candidate", budget)
        path = Path(tools.argv("command", "candidate")[0])
        assert path.read_bytes() == b"fixture" and budget.launches == 1
        assert tools.records["candidate"]["sha256"] == digest(b"fixture")
        assert recover_builds(builds, False)[path.parent.name] == "removable" and path.exists()
        path.write_bytes(b"changed")
        assert recover_builds(builds, True)[path.parent.name] == "preserved" and path.exists()
        try:
            tools.argv("command", "candidate")
        except ValueError as exc:
            assert "artifact changed" in str(exc)
        else:
            raise AssertionError("changed artifact accepted")
        path.write_bytes(b"fixture")
        other = path.with_name("manual")
        other.write_bytes(b"keep")
        assert recover_builds(builds, True)[path.parent.name] == "removed"
        assert not path.exists() and other.read_bytes() == b"keep"
        tools.tools["py"]["sha256"] = "f"*64
        try:
            tools.verify()
        except ValueError as exc:
            assert "tool changed" in str(exc)
        else:
            raise AssertionError("changed executable accepted")
    assert not path.exists()

    for level in (1, 2):
        root = folder / f"private-{level}"
        init = ["init", plan, "--project", project, "--out", root.name if level == 1 else root]
        ev(*init, expect="required --tool")
        init.extend(["--tool", "py="+sys.executable])
        assert ev(*init)["status"] == "preview" and not root.exists()
        assert ev(*init, "--run")["launches"] == 3
        trial = ["trial", root, proposal]
        proposal.write_bytes(f"level = {-level}\n".encode())
        preview = ev(*trial)
        assert f"level = {-level}" in preview["diff"] and not (root/"001").exists()
        args = [*trial, "--hypothesis", "Candidate", "--run", "--sha256"]
        ev(*args, "f"*64, expect="reviewed raw")
        if level == 1:
            journal_checks(here, folder, ev, call, root, proposal)
            clone = shutil.copytree(root, folder/"trial interrupted")
            state = interrupt(here, clone, "trial", proposal, "--sha256", preview["sha256"],
                              "--hypothesis", "incomplete")
            assert state["launches"] == 4 and state["elapsed_s"] >= 5
            assert ev("recover", clone)["recovery"] == "skip_trial"
            with writer(clone):
                ev("recover", clone, "--run", expect="active writer")
            recovered = ev("recover", clone, "--run")
            assert recovered["attempts"] == 1 and recovered["launches"] == 4
            ev("trial", clone, proposal, expect="already tried")
            proposal.write_bytes(b"level = -3\n")
            result = ev("trial", clone, proposal, "--run", "--sha256", digest(proposal.read_bytes()),
                        "--hypothesis", "new attempt")
            assert result["status"] == "stopped" and result["last_report"] == "002/report.json"
            proposal.write_bytes(b"level = -1\n")
        bad = ev(*args, preview["sha256"])
        assert bad["last_decision"] == "discard" and bad["launches"] == 4
        if level == 2:
            assert "missing expected completion" in read_json(root/bad["last_report"])["error"]
        ev(*trial, expect="already tried")
        proposal.write_bytes(f"level = {level}\n".encode())
        key = ev(*trial)["sha256"]
        ev(*args, key, "--expect-head", "f"*64, expect="unexpected experiment head")
        passed = ev(*args, key, "--expect-head", bad["head"])
        assert passed["status"] == "qualified" and not (root/"project").exists()
        call("compare", root/"002/plan.json", "--run", expect="source trials require")
        ev(*trial, expect="cannot trial")
        assert ev("finish", root)["winner"] == key and not (root/"project").exists()
        if level == 1:
            clone = shutil.copytree(root, folder/"finish interrupted")
            state = interrupt(here, clone, "finish")
            dest = clone/"project/engine.py"
            assert state["status"] == "applying" and digest(dest.read_bytes()) == key
            ev("finish", clone, "--run", expect="interrupted experiment")
            assert ev("recover", clone)["recovery"] == "restore"
            call(clone, "--out", folder/"incomplete.html", tool=here/"report.py", expect="interrupted")
            dest.write_bytes(b"changed after interruption")
            ev("recover", clone, "--run", expect="refusing to overwrite")
            assert dest.read_bytes() == b"changed after interruption"
            dest.write_bytes(proposal.read_bytes())
            recovered = ev("recover", clone, "--run", "--expect-head", state["head"])
            assert recovered["launches"] == state["launches"] and recovered["status"] == "restored"
            assert digest(dest.read_bytes()) == original and "acceptance" not in recovered
            assert ev("status", clone)["interruptions"][0]["operation"] == "finish"
            ev("recover", clone, "--run", expect="no interrupted")
        result = ev("finish", root, "--run", "--expect-head", passed["head"],
                    expect="migration accept exit=17" if level == 2 else None)
        work = root/"project"
        changed = work/"engine.py"
        if level == 1:
            assert result["status"] == "applied" and changed.read_bytes() == proposal.read_bytes()
            assert ev("status", root)["baseline_rechecked"]
            changed.write_bytes(b"manual")
            ev("rollback", root, "--run", expect="refusing to overwrite")
            assert changed.read_bytes() == b"manual"
            changed.write_bytes(proposal.read_bytes())
            (work/"extra").write_bytes(b"keep this edit")
            result = ev("rollback", root, "--run")
            assert (work/"extra").read_bytes() == b"keep this edit"
        assert result["status"] == "restored" and result["restored_sha256"] == original
        assert digest(changed.read_bytes()) == original == digest(target.read_bytes())
        assert not (root/".evolve.lock").exists()
        page = folder / f"source-{level}.html"
        call(root, "--out", page, "--expect-head", result["head"], tool=here/"report.py")
        assert ("验收通过后回退" if level == 1 else "迁回未完成，已回退") in page.read_text(encoding="utf-8")
        assert call("check", root/"history.jsonl", tool=here/"history.py")["count"] == 3
        if level == 1:
            handoff = here/"handoff.py"
            archive = folder/"private evidence"
            receipt = call("export", root, "--out", archive, "--expect-head", result["head"], tool=handoff)
            assert receipt["replayed"] == 2 and not (archive/"base").exists() and not (archive/"project").exists()
            call("export", root, "--out", archive, tool=handoff, expect="new output directory")
            verify = ["check", archive, "--expect-sha256", receipt["state_sha256"]]
            assert call(*verify, tool=handoff)["head"] == result["head"]
            local = [*verify, "--project", project, "--plan", plan]
            assert not call(*local, tool=handoff)["changes"]
            (project/"extra").write_bytes(b"new version")
            drift = call(*local, tool=handoff, expect="inputs differ")
            assert drift["status"] == "input_drift" and drift["changes"][0]["path"] == "extra"
            (project/"extra").write_bytes(b"independent")
            extra = archive/"extra"
            extra.write_bytes(b"not pinned")
            call(*verify, tool=handoff, expect="unexpected file")
            extra.unlink()
            with (archive/"state.json").open("ab") as stream:
                stream.write(b" ")
            call(*verify, tool=handoff, expect="unexpected state")
        (root/"002/candidate").write_bytes(b"changed")
        ev("status", root, expect="evidence changed")
