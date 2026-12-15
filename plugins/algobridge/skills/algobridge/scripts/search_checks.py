"""Regression tests for resource projections, search decisions and offline reports."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import ab_cost
import history
import report
import tune
from ab_runtime import read_json


def check(folder, call):
    assert report.num(-0.0001, "%") == "0%" and report.num(-0.02, "%") == "-0.02%"
    folder = folder / 'search checks'
    folder.mkdir()
    tools = Path(__file__).resolve().parent
    tune_cli = tools / "tune.py"
    render_cli = tools / "report.py"
    spec = {
        "command": [sys.executable, "-B", "measure.py", "{method}", "{batch}"],
        "files": ["measure.py"],
        "space": {"method": ["scan", "bad", "fast"], "batch": ["1", "2"]},
        "start": {"method": "scan", "batch": "1"},
        "comparison": {"metrics": {"ms": "lower", "mem": "lower", "rate": "higher"},
                       "invariants": ["input", "result"], "max_loss_pct": {"mem": 5},
                       "control": {"primary": "ms"}, "min_gain_pct": 5, "rounds": 8,
                       "cost_model": {"time_ms": "ms", "setup_ms": 200, "expected_runs": 100,
                                      "extra_ms_per_run": 2, "engineering_hours": 3,
                                      "max_engineering_hours": 4}},
        "budget": {"max_trials": 3, "patience": 2, "max_launches": 110, "seconds": 60}}
    plan = folder / "search.json"
    measure = folder / "measure.py"
    measure.write_text("""import json,sys
from pathlib import Path
Path("fresh").touch(exist_ok=False)
print(json.dumps({"input": "same", "result": 1 if sys.argv[-2]=="bad" else 2,
                  "ms": 100, "mem": 100, "rate": 100}))
""", encoding="utf-8")
    tune.write(plan, spec)
    assert call(plan, tool=tune_cli)["status"] == "preview"
    call(plan, "--out", "unused", tool=tune_cli, expect="requires --run")
    assert not (folder / "unused").exists()
    for key, bad in (("command", ["{method}", "{batch}"]), ("files", ["../measure.py"]),
                     ("space", {"method": ["scan", "scan"], "batch": ["1"]}),
                     ("budget", dict(spec["budget"], max_trials=True))):
        invalid = folder / f"invalid-{key}.json"
        tune.write(invalid, dict(spec, **{key: bad}))
        call(invalid, tool=tune_cli, expect="Error")
    live = folder.parent / "smoke"
    brief = folder / "single.json"
    tune.write(brief, dict(spec, budget=dict(spec["budget"], patience=1)))
    state = call(brief, "--run", "--out", live.relative_to(folder.parent), tool=tune_cli)
    assert state["stop"] == "patience" and state["baseline_rechecked"] and state["launches"] == 5
    assert not (folder / "fresh").exists() and not (live / "inputs" / "fresh").exists()
    call(brief, "--run", "--out", live, tool=tune_cli, expect="FileExistsError")

    def simulate(name, flaw=None, **changes):
        config = folder / (name + ".json")
        tune.write(config, dict(spec, budget=dict(spec["budget"], **changes)))
        counter = 0

        def fake(argv, cwd, env, data, timeout, label, size):
            nonlocal counter
            counter += 1
            assert (cwd / "measure.py").read_bytes() == measure.read_bytes()
            assert 0 < timeout <= 60
            method, batch = argv[-2:]
            # Probe, 3 launches for mismatch, 24 for method, 24 for batch.
            final = counter > 52
            ms = 100 if method == "scan" else (60 if batch == "1" else 40)
            if flaw == "confirmation" and final:
                ms = 100
            if flaw == "drift" and counter > 1:
                raise ValueError("fixture unavailable")
            result = {"ms": ms, "mem": 106 if flaw == "memory" and method == "fast" else 100,
                      "rate": 110 if method == "fast" else 100,
                      "result": int(method != "bad"), "input": "new" if (
                          (flaw == "last" and counter == 77) or
                          (flaw == "baseline" and counter > 1) or
                          (flaw == "control" and label == "control pair 1")) else "same"}
            return json.dumps(result).encode(), "", 0

        dest = folder / (name + "-run")
        with patch("ab_compare.run", side_effect=fake):
            state = tune.tune(config, True, dest)
        assert counter == state["launches"] <= changes.get("max_launches", 110)
        return state, dest

    outcome, saved = simulate("success")
    assert outcome["confirmed"] and outcome["baseline_rechecked"]
    assert outcome["launches"] == 77 and outcome["selected"] == {"method": "fast", "batch": "2"}
    assert outcome["trials"][2]["base"] == {"method": "fast", "batch": "1"}
    assert outcome["trials"][-1]["base"] == spec["start"]
    history.read_chain(saved/"history.jsonl", True, outcome["head"])
    full = read_json(saved / "004/report.json")
    costs = full["costs"]
    assert costs["projection"]["break_even_runs"] == 4 and costs["projection"]["net_ms"] == 5600
    assert costs["metrics"]["rate"]["median_delta"] == 10
    assert costs["metrics"]["rate"]["regressed_rounds"] == 0
    assert costs["metrics"]["mem"]["margin_pct"] == 5
    assert call("compare", saved/"004/measurements.json")["costs"] == costs
    projected = ab_cost.project(dict(spec["comparison"]["cost_model"], max_engineering_hours=1), 1)
    assert projected["break_even_runs"] is None
    full["costs"]["projection"] = projected
    assert tune.decide(full)[0] == "defer"
    assert projected["blocks"] == ["nonpositive_net_time", "engineering_over_budget"]
    for invalid in ({"expected_runs": 0}, {"setup_ms": -1}, {"time_ms": "rate"}):
        try:
            ab_cost.validate(dict(spec["comparison"]["cost_model"], **invalid), spec["comparison"]["metrics"])
        except ValueError:
            continue
        raise AssertionError("invalid cost model accepted")

    no, _ = simulate("failed-confirmation", "confirmation")
    assert no["stop"] == "confirmation_failed" and no["selected"] == spec["start"]
    guarded, _ = simulate("guard", "memory")
    assert guarded["stop"] == "patience" and guarded["trials"][1]["decision"] == "discard"
    limited, _ = simulate("small", max_launches=30)
    assert limited["stop"] == "launch_budget" and limited["selected"] == spec["start"]
    short, _ = simulate("one", max_trials=1)
    assert short["stop"] == "trial_budget" and short["launches"] == 5
    # A real monotonic clock can return the same reading for several calls.
    # Hit the deadline both at the initial check and just before the launch.
    for name, readings in (("expired", [10.0]), ("expired-prelaunch", [10.0, 10.5])):
        with patch.object(tune, "time") as clock:
            ticks = iter(readings)
            clock.monotonic.side_effect = lambda: next(ticks, 11.0)
            expired, _ = simulate(name, seconds=1)
        assert expired["status"] == "stopped" and expired["stop"] == "time_budget"
        assert expired["launches"] == 0 and expired["elapsed_s"] == 1
    for problem in ("baseline", "last", "drift", "control"):
        changed, _ = simulate(problem, problem)
        assert changed["status"] == "failed" and changed["selected"] == spec["start"]

    path = folder / "summary.html"
    result = call(saved, "--out", path, "--title", "<script>bad()</script>", tool=render_cli)
    page = path.read_text(encoding="utf-8")
    assert result["head"] == outcome["head"] and result["entries"] == 4
    assert "<script>" not in page and "&lt;script&gt;" in page and "default-src 'none'" in page
    assert "5,600 ms" in page and "确认候选" in page and "候选不变量不符" in page
    assert "复测估算 · 选型依据" in page and "探索估算 · 仅作筛选" in page
    assert full["pairs"][0]["invariant_sha256"] in page
    call(saved, "--out", path, tool=render_cli, expect="FileExistsError")
    call(saved, "--out", "absent.html", "--expect-head", "f"*64,
         tool=render_cli, expect="unexpected journal head")
    edited = read_json(saved / "summary.json")
    edited["selected"] = spec["start"]
    (saved/"summary.json").write_text(json.dumps(edited), encoding="utf-8")
    call(saved, "--out", "absent.html", tool=render_cli, expect="selection conflicts")
    (saved / "004/measurements.json").write_bytes(b"{}")
    call(saved / "history.jsonl", "--out", "absent.html", tool=render_cli, expect="evidence changed")
    assert not (folder/"absent.html").exists()
