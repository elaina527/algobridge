"""Budgeted local coordinate search over explicitly reviewed benchmark arguments."""
import argparse
import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import history
from ab_compare import compare, fingerprint, run_side, settings
from ab_runtime import digest, parse_json, positive


def write(path, obj):
    data = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(data)


def validate(spec):
    if set(spec) != {"command", "files", "space", "start", "comparison", "budget"}:
        raise ValueError("specify command, files, space, start, comparison and budget only")
    space, start, argv = spec["space"], spec["start"], spec["command"]
    if not isinstance(space, dict) or not space or not isinstance(start, dict) or set(space) != set(start):
        raise ValueError("space and start must have the same nonempty set of parameters")
    if not isinstance(argv, list) or not argv or not all(isinstance(v, str) and v for v in argv):
        raise ValueError("command must be a nonempty argv array")
    for key, values in space.items():
        if (not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", key) or not isinstance(values, list)
                or not all(isinstance(v, str) and v for v in values)
                or len(values) != len(set(values)) or start[key] not in values
                or "{" + key + "}" not in argv[1:]):
            raise ValueError(f"invalid dimension or missing standalone argument: {key}")
    for i, arg in enumerate(argv):
        if ("{" in arg or "}" in arg) and (not i or arg not in {"{" + k + "}" for k in space}):
            raise ValueError("parameters must replace whole arguments after the executable")
    if all(len(values) == 1 for values in space.values()):
        raise ValueError("space needs at least one alternative to the starting configuration")
    if not isinstance(spec["files"], list) or not spec["files"]:
        raise ValueError("list the files needed by the benchmark")
    validate_limits(spec["comparison"], spec["budget"])


def validate_limits(policy, budget):
    allowed = {"metrics", "invariants", "min_gain_pct", "max_loss_pct", "control",
               "rounds", "timeout", "cost_model"}
    if set(policy) - allowed or "control" not in policy:
        raise ValueError("use a controlled comparison, without embedded commands or pairs")
    settings(policy)
    positive(policy.get("timeout", 180), "timeout")
    if set(budget) != {"max_trials", "patience", "max_launches", "seconds"}:
        raise ValueError("budget needs max_trials, patience, max_launches and seconds")
    for key, value in budget.items():
        positive(value, key)
        if key != "seconds" and type(value) != int:
            raise ValueError(f"{key} must be an integer")


def sources(folder, names):
    files = {}
    for name in names:
        path = Path(name)
        if path.anchor or ".." in path.parts or path in files or path == Path("."):
            raise ValueError(f"invalid or repeated benchmark path: {name}")
        src = (folder / path).resolve(strict=True)
        if folder not in src.parents or not src.is_file():
            raise ValueError(f"benchmark file outside the plan directory: {name}")
        files[path] = digest(src.read_bytes())
    return files


def command(spec, point):
    args = {"{" + key + "}": value for key, value in point.items()}
    return [args.get(arg, arg) for arg in spec["command"]]


def neighbors(space, current, visited):
    for key, options in space.items():
        for value in options:
            point = dict(current, **{key: value})
            if tuple(point[k] for k in space) not in visited:
                yield key, point


class Budget:
    def __init__(self, limits, files):
        self.limits, self.files = limits, files
        self.started = time.monotonic()
        self.deadline = self.started + limits["seconds"]
        self.launches = 0

    def prepare(self, folder, temp):
        # Even the baseline gets a fresh copy. A benchmark cannot leave local state
        # for the next contender. Trusted code only, no OS sandbox is implied.
        dest = temp / "work"
        for path, expected in self.files.items():
            blob = (folder / path).read_bytes()
            if digest(blob) != expected:
                raise ValueError(f"benchmark file changed: {path}")
            target = dest / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(blob)
        return dest

    def exhausted(self):
        if time.monotonic() >= self.deadline:
            return "time_budget"
        if self.launches >= self.limits["max_launches"]:
            return "launch_budget"
        return None

    def start(self, timeout):
        reason = self.exhausted()
        if reason:
            raise TimeoutError(reason)
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("time_budget")
        self.launches += 1
        return min(timeout, remaining)


def decide(report):
    if report["status"] == "failed":
        mismatch = report.get("mismatch", {})
        if mismatch.get("side") == "candidate":
            return "discard", "候选不变量不符，字段为 " + mismatch["field"]
        return "defer", "对照未完成，停止搜索并检查基线或运行预算"
    verdict = report["evidence"]["verdict"]
    if report.get("guards", {}).get("violations"):
        return "discard", "至少一轮资源退化超限"
    if verdict == "loss":
        return "discard", "主指标显著退化"
    if verdict != "gain":
        return "defer", "改善未越过预设门槛与噪声区间，或观测不足"
    if report["costs"].get("projection", {}).get("blocks"):
        return "defer", "实测改善，但预计净节省或人工预算未达要求"
    return "keep", "主指标通过重复基线检验，成本检查通过"


class Search:
    def __init__(self, spec, root, files):
        self.spec, self.root = spec, root
        self.policy = spec["comparison"]
        self.limits = spec["budget"]
        self.budget = Budget(self.limits, files)
        self.inputs = root / "inputs"
        self.original = spec["start"]
        self.head, self.expected = None, None
        self.trials = []
        self.state = {"status": "running", "selected": self.original, "trials": self.trials,
                      "baseline_rechecked": False, "confirmed": False}

    def probe(self):
        data = run_side(command(self.spec, self.original), self.inputs,
                        self.policy.get("timeout", 180), "original baseline", self.budget)
        return fingerprint(data, self.policy["invariants"])

    def trial(self, base, point, phase, hypothesis):
        folder = self.root / f"{len(self.trials)+1:03d}"
        folder.mkdir()
        plan = dict(self.policy, baseline=command(self.spec, base),
                    candidate=command(self.spec, point), cwd="../inputs")
        target, record = folder / "plan.json", folder / "measurements.json"
        write(target, plan)
        report = {"action": "compare"}
        try:
            compare(SimpleNamespace(plan=target, run=True, record=record, budget=self.budget,
                                    expected=self.expected), report)
        except Exception as err:
            report.update(status="failed", error=f"{type(err).__name__}: {err}")
        path = folder / "report.json"
        write(path, report)
        decision, reason = decide(report)
        artifacts = [target, self.root / "search.json", self.root / "baseline.json"]
        artifacts.extend(self.inputs / path for path in self.budget.files)
        if "recording" in report:
            artifacts.append(record)
        entry = history.append(self.root / "history.jsonl", SimpleNamespace(
            report=path, artifact=artifacts, hypothesis=hypothesis, decision=decision,
            reason=reason, expect_head=self.head))
        self.head = entry["head"]
        self.trials.append({"phase": phase, "base": base, "candidate": point,
                            "decision": decision, "reason": reason, "report": f"{folder.name}/report.json",
                            "head": self.head})
        if report["status"] == "failed" and decision != "discard":
            raise RuntimeError(report["error"])
        return decision == "keep"

    def explore(self):
        space = self.spec["space"]
        current = self.original
        visited = {tuple(current[k] for k in space)}
        misses = 0
        while True:
            if self.budget.exhausted():
                return current, self.budget.exhausted()
            if misses >= self.limits["patience"]:
                return current, "patience"
            if len(self.trials) >= self.limits["max_trials"]:
                return current, "trial_budget"
            proposal = next(neighbors(space, current, visited), None)
            if not proposal:
                return current, "neighbors_exhausted"
            key, candidate = proposal
            visited.add(tuple(candidate[k] for k in space))
            hypothesis = f"探索单项改动 {key} 从 {current[key]} 到 {candidate[key]} 能改善主指标"
            if self.trial(current, candidate, "explore", hypothesis):
                current, misses = candidate, 0
            else:
                misses += 1

    def execute(self):
        try:
            self.expected = self.probe()
            write(self.root / "baseline.json", {"invariant_sha256": self.expected,
                  "files": {p.as_posix(): h for p, h in self.budget.files.items()}})
            winner, reason = self.explore()
            self.state.update(exploration_stop=reason, provisional=winner)
            passed = False
            if winner != self.original:
                passed = self.trial(self.original, winner, "confirm", "独立复测最终候选相对起始基线的收益")
            if self.probe() != self.expected:
                raise ValueError("final baseline differs from starting workload")
            self.state["baseline_rechecked"] = True
            if time.monotonic() > self.budget.deadline:
                raise TimeoutError("time_budget")
            self.state.update(status="completed", confirmed=passed,
                              selected=winner if passed else self.original,
                              stop="confirmed" if passed else (
                                  "confirmation_failed" if winner != self.original else reason))
        except Exception as err:
            stop = self.budget.exhausted()
            self.state.update(status="stopped" if stop else "failed", stop=stop or "run_error",
                              error=f"{type(err).__name__}: {err}")
        self.state.update(head=self.head, launches=self.budget.launches,
                          elapsed_s=round(time.monotonic()-self.budget.started, 4))
        write(self.root / "summary.json", self.state)
        return self.state


def tune(path, run=False, out=None):
    raw = path.read_bytes()
    spec = parse_json(raw.decode("utf-8-sig"))
    validate(spec)
    folder = path.resolve().parent
    files = sources(folder, spec["files"])
    if not run:
        if out:
            raise ValueError("--out requires --run")
        return {"status": "preview", "sha256": digest(raw), "budget": spec["budget"],
                "baseline": command(spec, spec["start"]), "space": spec["space"],
                "files": {p.as_posix(): h for p, h in files.items()}}
    if not out or out.is_symlink():
        raise ValueError("use --out with a new private directory")
    out.mkdir()
    out = out.resolve(strict=True)
    (out / "search.json").write_bytes(raw)
    for relative, expected in files.items():
        data = (folder / relative).read_bytes()
        if digest(data) != expected:
            raise ValueError("benchmark file changed before the run")
        dest = out / "inputs" / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return Search(spec, out, files).execute()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("spec", type=Path)
    cli.add_argument("--run", action="store_true", help="execute only reviewed local commands")
    cli.add_argument("--out", type=Path, help="new private run directory")
    args = cli.parse_args()
    try:
        result = tune(args.spec, args.run, args.out)
    except Exception as err:
        result = {"status": "failed", "error": f"{type(err).__name__}: {err}"}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return int(result["status"] in ("failed", "stopped"))


if __name__ == "__main__":
    sys.exit(main())
