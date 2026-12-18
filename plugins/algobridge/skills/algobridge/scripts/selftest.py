"""Exercise the local CLI end to end with private, disposable inputs."""
import json
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

CLI = Path(__file__).with_name("bridge.py").resolve()


def smoke(folder, counts=None):
    # Windows TEMP may use an 8.3 alias. Match the canonical paths used by the CLI
    # before passing the same workspace to the in-process journal checks.
    folder = folder.resolve(strict=True)
    env = dict(os.environ, TMP=str(folder), TEMP=str(folder), TMPDIR=str(folder),
               PYTHONDONTWRITEBYTECODE="1", CODEX_HOME=str(folder / "codex-home"))
    def call(*args, expect=None, tool=CLI):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", tool, *args],
                           cwd=folder, env=env, capture_output=True,
                           timeout=90 if Path(tool).name == "arena.py" else 30)
        if p.stderr:
            raise RuntimeError(p.stderr.decode("utf-8", "replace")[:500])
        data = json.loads(p.stdout)
        if expect is None:
            assert p.returncode == 0, data
        else:
            assert p.returncode != 0 and expect in data.get("error", ""), data
        assert not list(folder.glob("algobridge-*")), "temporary run directory not removed"
        if counts is not None:
            counts[Path(tool).name] += 1
            if expect is not None:
                counts["expected_rejections"] += 1
        return data

    case = folder / "01 example"
    call("new", case)
    notes = (case / "private.md").read_text(encoding="utf-8")
    assert "Codeforces 3000+" in notes
    call("new", case, expect="FileExistsError")
    call("pack", case, "--out", "public.zip", expect="template")
    statement = case / "statement.md"
    template = statement.read_text(encoding="utf-8")
    assert "[[AB_OPTIMIZATION_GOAL]]" in template and "Codeforces" not in template
    public = "# Batch scores: sum 1 through n\n## Sample 1\n```text\n5\n```\n```text\n15\n```\n"
    statement.write_text(public + "[[AB_OPTIMIZATION_GOAL]]", encoding="utf-8")
    call("pack", case, "--out", "public.zip", expect="template")
    for path in ["res://scene/game.gd", "file:///tmp/key", "C:/data/scores.csv"]:
        statement.write_text(public + path, encoding="utf-8")
        call("pack", case, "--out", "public.zip", expect="possible local path")
    statement.write_text(public, encoding="utf-8")
    (case / "private.md").write_text(notes + "\nPRIVATE_SENTINEL", encoding="utf-8")
    (case / "oracle.py").write_text("""
def random_case(seed): return str(seed%90 + 10)+'\\n'
def oracle(data): return sum(range(1,int(data)+1))
def edge_cases(): return ['0\\n',('1\\n',1)]
def stress_case(): return '1000000000\\n',500000000500000000
""", encoding="utf-8")
    assert call("verify", case, "--rounds", "3")["passed"]["edges"] == 2
    handoff = call("pack", case, "--out", "public.zip")
    with zipfile.ZipFile(folder / "public.zip") as z:
        assert set(z.namelist()) == {"statement.md", "solve.md"}
        assert all(b"PRIVATE_SENTINEL" not in z.read(n) for n in z.namelist())
        assert all(b"Codeforces" not in z.read(n) for n in z.namelist())
    with zipfile.ZipFile(folder / "returned.zip", "x") as z:
        z.writestr("nested/reply.md", "Text\n```python\nn=int(input())\nprint(n*(n+1)//2)\n```\n")
        z.writestr("nested/not-extracted.py", "raise Exception()")
    source = ["returned.zip", "--member", "nested/reply.md", "--block", "1"]
    info = call("inspect", *source)
    pin = ["--statement-sha256", handoff["statement_sha256"]]
    statement.write_text(public + "Changed constraints", encoding="utf-8")
    stale = call("verify", case, *source, *pin, "--checker", "absent.py", expect="pinned handoff")
    assert stale["statement_sha256"] != handoff["statement_sha256"] and "candidate" not in stale
    statement.write_text(public, encoding="utf-8")
    call("verify", case, *source, "--sha256", "0"*64, expect="differs")
    result = call("verify", case, *source, *pin, "--sha256", info["sha256"], "--rounds", "3", "--large")
    assert result["status"] == "pass" and "stress" in result["large"] and result["statement_pinned"]
    assert not (folder / "nested" / "not-extracted.py").exists()
    # Private replays are opt-in and use independently captured answers.
    replay_args = ["verify", case, *source, "--sha256", info["sha256"], "--rounds", "0"]
    call(*replay_args, "--real", expect="requires real_cases")
    checker = case / "oracle.py"
    original = checker.read_text(encoding="utf-8")
    checker.write_text(original + "def real_cases(): return []\n", encoding="utf-8")
    call("verify", case, "--real", expect="requires a candidate")
    call(*replay_args, "--real", expect="no fixtures")
    checker.write_text(original + "def real_cases(): return [('7\\n', 28), ('8\\n', 36)]\n", encoding="utf-8")
    replayed = call(*replay_args, "--real")["real"]
    assert len(replayed) == 2 and replayed[0]["input_sha256"] == sha256(b"7\n").hexdigest()
    assert replayed[1]["expected_sha256"] == sha256(b"36").hexdigest()
    checker.write_text(original + "def real_cases(): return [('7\\n', 0)]\n", encoding="utf-8")
    assert "real" not in call(*replay_args)
    current = call(*replay_args, "--real", expect="wrong answer")["current"]
    assert current["label"] == "real 1" and "input" not in current
    suite_checks(call, folder, case, checker, original, source, info["sha256"])
    bad = folder / "bad.py"
    bad.write_text("n=int(input())\nprint(n*(n+1)//2 if n<10 else -1)\n", encoding="utf-8")
    result = call("verify", case, bad, "--seed", "41", "--rounds", "2", expect="wrong answer")
    assert result["current"]["label"] == "seed=41"
    assert result["current"]["first_difference"]["received"] == "-1"
    bad.write_text("import time; time.sleep(3)\n", encoding="utf-8")
    call("verify", case, bad, "--timeout", "0.2", expect="timed out")

    # The old first-20 previews alone were identical for all three failures.
    trace = " ".join(map(str, range(1, 45)))
    statement.write_text(public.replace("\n15\n", f"\n{trace}\n"), encoding="utf-8")
    mismatch = call("verify", case, expect="statement and checker disagree")["current"]
    assert mismatch["statement"][0] == "1" and mismatch["checker"] == ["15"]
    for end, position, expected, received in [
        ("999", 44, "44", "999"), ("", 44, "44", None), ("44 45", 45, None, "45")
    ]:
        bad.write_text(f"print(*range(1,44), {end!r})\n", encoding="utf-8")
        current = call("verify", case, bad, expect="wrong answer")["current"]
        assert current["expected"] == current["received"]
        diff = current["first_difference"]
        assert (diff["token_1based"], diff["expected"], diff["received"]) == (position, expected, received)
        assert diff["expected_count"] == 44 and diff["received_count"] == 43 + len(end.split())

    plan = {"invariants": ["trace.hash"], "metrics": {"ms": "lower"}}
    path = folder / "ab.json"
    old = {"trace": {"hash": "same"}, "ms": 10}
    new = {"trace": {"hash": "changed"}, "ms": 2}
    path.write_text(json.dumps(dict(plan, pairs=[[old, new]])), encoding="utf-8")
    call("compare", path, expect="differs")
    new["trace"] = old["trace"]
    path.write_text(json.dumps(dict(plan, pairs=[[old,new],[new,old]])), encoding="utf-8")
    assert call("compare", path)["metrics"]["ms"]["trend"] == "mixed_or_flat"

    # Invalid gains must fail as JSON, and finite midpoints must survive large sums.
    for before, after, trend in [(0, 1, "insufficient"), (1e308, 5e307, "consistent_gain")]:
        pair = [dict(old, ms=before), dict(new, ms=after)]
        path.write_text(json.dumps(dict(plan, pairs=[pair, pair])), encoding="utf-8")
        metric = call("compare", path)["metrics"]["ms"]
        assert metric["trend"] == trend and metric["before_median"] == before
    path.write_text(json.dumps(dict(plan, pairs=[[dict(old, ms=1e-310), new]])), encoding="utf-8")
    call("compare", path, expect="finite numeric range")

    def cmd(row):
        return [sys.executable, "-B", "-c", f"print({json.dumps(row)!r})"]
    record = folder / "pairs.json"
    path.write_text(json.dumps(dict(plan, baseline=cmd(old), candidate=cmd(dict(new, trace={})))), encoding="utf-8")
    call("compare", path, "--run", "--record", record, expect="missing field")
    assert not record.exists()
    new["unused"] = "retained for replay"
    path.write_text(json.dumps(dict(plan, baseline=cmd(old), candidate=cmd(new))), encoding="utf-8")
    call("compare", path, expect="--run")
    call("compare", path, "--record", record, expect="requires --run")
    call("compare", path, "--run", "--record", record, "--out", record, expect="different files")
    assert not record.exists()
    result = call("compare", path, "--run", "--out", "evidence.json", "--record", record)
    assert result["pairs"][1]["order"] == ["candidate", "baseline"]
    assert result["metrics"]["ms"]["median_paired_gain_pct"] == 80
    assert json.loads((folder / "evidence.json").read_text(encoding="utf-8")) == result
    call("compare", path, "--run", "--record", record, expect="new recording path")
    assert result["recording"]["sha256"] == sha256(record.read_bytes()).hexdigest()
    saved = json.loads(record.read_text(encoding="utf-8"))
    assert saved["source_plan_sha256"] == result["plan_sha256"]
    assert saved["pairs"] == [[old, new], [old, new]]
    assert not {"cwd", "baseline", "candidate"} & saved.keys()
    replay = call("compare", record)
    assert replay["pairs"] == result["pairs"] and replay["metrics"] == result["metrics"]
    call("compare", record, "--run", expect="remove recorded pairs")
    saved["orders"][0] = ["candidate", "candidate"]
    path.write_text(json.dumps(saved), encoding="utf-8")
    call("compare", path, expect="orders")
    control_checks(call, folder, cmd)
    history_checks(call, folder)
    import search_checks
    search_checks.check(folder, call)
    import source_checks
    source_checks.check(folder, call)
    import portable_checks
    portable_checks.check(folder)
    import arena_checks
    arena_checks.check(folder, call)


def suite_checks(call, folder, case, checker, original, source, code_hash):
    frozen = folder / "private-suite.json"
    freeze = ["verify", case, "--freeze", frozen, "--rounds", "2", "--seed", "87", "--holdout"]
    call(*freeze, expect="requires holdout_cases")
    checker.write_text(original + "def holdout_cases(): return ['5\\r\\n']\n", encoding="utf-8")
    call(*freeze, expect="duplicates")
    checker.write_text(original + "def holdout_cases(): return []\n", encoding="utf-8")
    call(*freeze, expect="no fixtures")
    assert not frozen.exists()
    hooks = """
from pathlib import Path
def holdout_cases(): return ['17381\\n', '20000\\n']
def real_cases(): return [(Path(__file__).with_name('number').read_text(), 28)]
"""
    checker.write_text(original + hooks, encoding="utf-8")
    fixture = case / "number"
    fixture.write_text("7\n", encoding="utf-8")
    baseline = call(*freeze, "--real", "--large", "--trials", "2")
    assert baseline["stage"] == "freeze" and baseline["holdout_count"] == 2
    assert baseline["suite_sha256"] == sha256(frozen.read_bytes()).hexdigest()
    call(*freeze, expect="new private file")
    call("verify", case, *source, "--suite", frozen, expect="reviewed candidate")
    args = ["verify", case, *source, "--suite", frozen, "--sha256", code_hash]
    call(*args, "--timeout", "2", expect="frozen settings")
    call(*args, "--seed", "1", expect="frozen settings")
    working = call(*args, "--out", "work.json")
    assert working["stage"] == "work" and "holdout_count" not in working
    assert working["seed"] == 87 and len(working["large"]["stress"]["trials_ms"]) == 2
    passed = call(*args, "--holdout", "--out", "accepted.json")
    assert passed["stage"] == "acceptance" and passed["holdout_count"] == 2
    assert passed["suite_sha256"] == working["suite_sha256"] == baseline["suite_sha256"]

    # A solution tailored to every working case must still fail the independent check.
    path = folder / "overfit.py"
    path.write_text("n=int(input())\nprint('SECRET_WRONG' if n==17381 else n*(n+1)//2)\n", encoding="utf-8")
    trial = ["verify", case, path, "--sha256", call("inspect", path)["sha256"], "--suite", frozen]
    assert call(*trial)["status"] == "pass"
    failed = call(*trial, "--holdout", "--out", "rejected.json", expect="holdout wrong answer")
    assert failed["current"] == {"label": "holdout"}
    assert "SECRET_WRONG" not in json.dumps(failed) and "first_difference" not in json.dumps(failed)
    joined = call("results", frozen, "accepted.json", "rejected.json")
    assert joined["stage"] == "acceptance" and joined["status"] == "summarized"
    assert [row["status"] for row in joined["candidates"]] == ["pass", "failed"]
    assert "large_median_ms" not in joined["candidates"][1]
    call("results", frozen, "work.json", "accepted.json", expect="cannot mix")
    call("results", frozen, "accepted.json", "accepted.json", expect="duplicate candidate")
    other = folder / "other.json"
    other.write_text(json.dumps(dict(passed, suite_sha256="0"*64)), encoding="utf-8")
    call("results", frozen, other, expect="not a candidate report")
    fixture.write_text("8\n", encoding="utf-8")
    call(*args, expect="work case differs")
    checker.write_text("raise RuntimeError('should not load')\n", encoding="utf-8")
    call(*args, expect="suite identity changed")
    checker.write_text(original, encoding="utf-8")


def control_checks(call, folder, cmd):
    path = folder / "controlled.json"
    plan = {"invariants": ["hash"], "metrics": {"ms": "lower", "mb": "lower"},
            "min_gain_pct": 5, "rounds": 8, "control": {"primary": "ms", "max_rounds": 10}}
    old = {"hash": "same", "ms": 100, "mb": 50}
    fast = dict(old, ms=80, mb=52)

    def check(b, c, expected, **changes):
        data = dict(plan, pairs=[[old, b, c]] * 8)
        data.update(changes)
        path.write_text(json.dumps(data), encoding="utf-8")
        result = call("compare", path)
        assert result["evidence"]["verdict"] == expected, result
        return result

    check(fast, old, "gain")
    check(fast, old, "loss", metrics={"ms": "higher"})
    check(fast, dict(old, ms=125), "inconclusive")
    check(fast, old, "guard_failed", max_loss_pct={"mb": 3})
    check(fast, old, "gain", max_loss_pct={"mb": 4})
    check(fast, dict(old, ms=0), "insufficient")
    check(fast, old, "insufficient", rounds=2, pairs=[[old, fast, old]] * 2)
    path.write_text(json.dumps(dict(plan, pairs=[[old, fast, dict(old, hash="drift")]] * 8)), encoding="utf-8")
    assert call("compare", path, expect="differs")["mismatch"]["side"] == "control"
    path.write_text(json.dumps(dict(plan, rounds=11)), encoding="utf-8")
    call("compare", path, "--run", expect="max_rounds")

    for b, count, verdict in [(fast, 8, "gain"), (old, 10, "inconclusive")]:
        path.write_text(json.dumps(dict(plan, baseline=cmd(old), candidate=cmd(b))), encoding="utf-8")
        saved = folder / f"triples-{count}.json"
        live = call("compare", path, "--run", "--record", saved)
        assert len(live["pairs"]) == count and live["evidence"]["verdict"] == verdict
        assert len({tuple(p["order"]) for p in live["pairs"][:6]}) == 6
        assert json.loads(saved.read_bytes())["pairs"] == [[old, b, old]] * count
        replay = call("compare", saved)
        for key in ("pairs", "metrics", "evidence"):
            assert replay[key] == live[key]


def history_checks(call, folder):
    log = folder / "history.jsonl"
    lock = folder / "history.jsonl.lock"

    def history(*args, expect=None):
        return call(*args, expect=expect, tool=CLI.with_name("history.py"))

    def add(report, decision, *options, expect=None):
        return history("add", log, "--hypothesis", "count once", "--decision", decision,
                       "--reason", "tested", "--report", report, *options, expect=expect)

    suite = ["--artifact", "private-suite.json"]
    add("accepted.json", "keep", expect="matching frozen suite")
    add("work.json", "keep", *suite, expect="acceptance")
    add("rejected.json", "keep", *suite, expect="acceptance")
    add("accepted.json", "keep", "--artifact", CLI, expect="inside")
    assert not log.exists() and not lock.exists()
    first = history("add", log.name, "--hypothesis", "count once", "--decision", "keep",
                    "--reason", "tested", "--report", "accepted.json", *suite)
    before = log.read_bytes()
    lock.touch()
    add("rejected.json", "discard", expect="FileExistsError")
    assert lock.exists()
    lock.unlink()
    add("rejected.json", "discard", "--expect-head", "0"*64, expect="unexpected journal head")
    assert log.read_bytes() == before and not lock.exists()
    rejected = json.loads((folder / "rejected.json").read_bytes())
    rejected["error"] = "PRIVATE_SENTINEL"
    bad = folder / "failed.json"
    bad.write_text(json.dumps(rejected), encoding="utf-8")
    add(bad, "discard", "--expect-head", first["head"])
    assert b"PRIVATE_SENTINEL" not in log.read_bytes() and log.read_bytes().startswith(before)
    history("check", log, "--expect-head", first["head"], expect="unexpected journal head")

    # A saved gain can only be kept when its data reproduces it.
    record = folder / "triples-8.json"
    archive = json.loads(record.read_bytes())
    report = folder / "offline.json"
    measured = call("compare", record, "--out", report)
    add(report, "keep", expect="matching inline")
    forged = folder / "forged.json"
    # Recorded paths in reports must never select files to open.
    fingerprint = sha256(record.read_bytes()).hexdigest()
    live = dict(measured, plan_sha256=archive["source_plan_sha256"],
                recording={"sha256": fingerprint, "path": "untrusted/missing.json"})
    forged.write_text(json.dumps(dict(live, plan_sha256="f"*64)), encoding="utf-8")
    add(forged, "keep", "--artifact", record, expect="another plan")
    indirect = folder / "indirect.json"
    indirect.write_text(json.dumps(dict(archive, pairs=[["absent.json"] * 3] * 8)), encoding="utf-8")
    forged.write_text(json.dumps(dict(measured, plan_sha256=sha256(indirect.read_bytes()).hexdigest())),
                      encoding="utf-8")
    add(forged, "keep", "--artifact", indirect, expect="inline measurements")
    edited = json.loads(report.read_bytes())
    edited["metrics"]["ms"]["median_paired_gain_pct"] = 99
    forged.write_text(json.dumps(edited), encoding="utf-8")
    add(forged, "keep", "--artifact", record, expect="does not reproduce")
    archive["max_loss_pct"] = {"mb": 1}
    budget = folder / "budget.json"
    budget.write_text(json.dumps(archive), encoding="utf-8")
    call("compare", budget, "--out", "over.json")
    add("over.json", "keep", "--artifact", budget, expect="controlled gain")
    call("compare", "triples-10.json", "--out", "unsure.json")
    add("unsure.json", "keep", expect="controlled gain")
    add("unsure.json", "defer", "--artifact", "triples-10.json", "--artifact", "controlled.json")
    live_path = folder / "live.json"
    live_path.write_text(json.dumps(live), encoding="utf-8")
    last = add(live_path, "keep", "--artifact", record)
    assert last["entry"]["summary"]["baseline_shift_pct"] == 0
    checked = history("check", log, "--expect-head", last["head"])
    assert checked["count"] == 4
    linked, missing = checked["plans"]
    assert linked["status"] == "matched" and linked["path"] == "controlled.json"
    assert missing["status"] == "unavailable" and missing["lookup_sha256"] == live["plan_sha256"]
    valid = log.read_bytes()
    for blob, message in [(valid[:-1], "incomplete"), (valid.replace(b"tested", b"edited"), "broken chain"),
                          (valid.split(b"\n", 1)[1], "broken chain"), (b"", "empty journal")]:
        log.write_bytes(blob)
        history("check", log, expect=message)
        add(report, "defer", expect=message)
        assert log.read_bytes() == blob
    log.write_bytes(before)
    history("check", log, "--expect-head", last["head"], expect="unexpected journal head")
    log.write_bytes(valid)
    bad.write_bytes(b"{}")
    history("check", log, expect="evidence changed")
    add(report, "discard", expect="evidence changed")
    bad.unlink()
    history("check", log, expect="FileNotFoundError")
    assert history("show", log)["entries"][-1]["sha256"] == last["head"]
    assert log.read_bytes() == valid and not lock.exists()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python -O")
    tmp = tempfile.TemporaryDirectory(prefix="ab-selftest-")
    root = Path(tmp.name)
    try:
        smoke(root)
    finally:
        tmp.cleanup()
        assert not root.exists()
    print("AlgoBridge self-test passed; private workspace removed.")
