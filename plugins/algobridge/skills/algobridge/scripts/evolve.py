"""A resumable, single-file Codex experiment in a new private project copy."""
import argparse
from contextlib import ExitStack
import difflib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

import history
from ab_compare import compare, fingerprint, run_side
from ab_runtime import child_env, digest, parse_json, read_json, run, workspace
from ab_tools import Toolchain, bind, recover_builds, validate_tools
from ab_session import SessionBudget, writer
from tune import decide, sources, validate_limits, write


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def content(path):
    raw = path.read_bytes()
    if not raw.strip() or b"\0" in raw:
        raise ValueError("expected a nonempty UTF-8 source")
    raw.decode("utf-8-sig")
    return raw


def source_decision(report):
    if report.get("build_failed"):
        return "discard", "候选构建失败，未启动计时"
    if report.get("check_failed"):
        return "discard", "候选未通过工程检查，未启动计时"
    return decide(report)


def validate(spec):
    if set(spec) - {"build", "expect"} != {"files", "harness", "target", "check", "accept", "command", "comparison", "budget"}:
        raise ValueError("invalid source experiment fields")
    validate_limits(spec["comparison"], spec["budget"])
    for key in ("files", "harness", "check", "accept", "command"):
        values = spec[key]
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values):
            raise ValueError(f"{key} must be a nonempty array of strings")
    if spec["target"] not in spec["files"]:
        raise ValueError("target must be in project files")
    validate_tools(spec)
    paths = [Path(p) for p in spec["files"] + spec["harness"]]
    if (any(p.anchor or ".." in p.parts or p == Path(".") for p in paths)
            or len(set(paths)) != len(paths)):
        raise ValueError("files and harness need distinct relative paths")


def initialize(args):
    spec = read_json(args.plan)
    validate(spec)
    project = args.project.resolve(strict=True)
    if project == args.out.resolve() or project in args.out.resolve().parents:
        raise ValueError("choose an output directory outside the original project")
    origin = args.plan.resolve().parent
    files = sources(project, spec["files"])
    harness = sources(origin, spec["harness"])
    target = Path(spec["target"])
    content(project / target)
    manifest = {"plan": spec, "files": {p.as_posix(): h for p, h in {**files, **harness}.items()}}
    tools = bind(spec, args.tool)
    if tools:
        manifest["tools"] = tools
    if not args.run:
        return {"status": "preview", **manifest}
    args.out.mkdir()
    root = args.out.resolve(strict=True)
    write(root / "manifest.json", manifest)
    for relative, expected in {**files, **harness}.items():
        data = ((project if relative in files else origin) / relative).read_bytes()
        if digest(data) != expected:
            raise ValueError("input changed during initialization")
        dest = root / "base" / relative
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(data)
    state = {"status": "initializing", "manifest_sha256": digest((root / "manifest.json").read_bytes()),
             "head": None, "attempts": 0, "launches": 0, "elapsed_s": 0, "seen": [files[target]]}
    write(root / "state.json", state)
    return execute(root, args)


class Experiment:
    def __init__(self, root, args, stack):
        self.root = root
        self.log = root / "history.jsonl"
        self.state = state = read_json(root / "state.json")
        raw = (root / "manifest.json").read_bytes()
        if digest(raw) != state["manifest_sha256"]:
            raise ValueError("manifest changed")
        manifest = parse_json(raw.decode())
        self.spec = spec = manifest["plan"]
        validate(spec)
        self.tools = Toolchain(spec, manifest.get("tools", {}), stack, self.remember_build)
        self.files = {Path(p): h for p, h in manifest["files"].items()}
        if set(self.files) != set(map(Path, spec["files"] + spec["harness"])):
            raise ValueError("manifest file set changed")
        self.target = Path(spec["target"])
        self.original = self.files[self.target]
        self.base = root / "base"
        self.project = root / "project"
        self.policy = spec["comparison"]
        self.limit = spec["budget"]
        self.timeout = self.policy.get("timeout", 180)
        self.budget = SessionBudget(self.limit, self.files, state, self.save)
        if args.action != "rollback":
            if getattr(args, "expect_head", None) and state["head"] != args.expect_head:
                raise ValueError("unexpected experiment head")
            if "journal" in state.get("pending", {}):
                self.journal_preview = self.check_record()
            elif state["head"]:
                rows, _ = history.read_chain(self.log, True, state["head"])
                if state["status"] == "confirmed":
                    self.check_source_row(rows[-1], False)
                    if rows[-1]["decision"] != "keep":
                        raise ValueError("no accepted confirmation in journal")
            elif self.log.exists() or state["status"] == "confirmed":
                raise ValueError("uncommitted history")
            self.verify_tree(self.base, self.original)

    def save(self):
        atomic(self.root / "state.json", history.canonical(self.state) + b"\n")

    def prepare_record(self, row):
        if row["prev_sha256"] != self.state["head"]:
            raise ValueError("unexpected journal predecessor")
        # Persist the exact canonical record before the first append byte.
        self.state["pending"]["journal"] = row
        self.budget.checkpoint()

    def check_record(self):
        state = self.state
        pending = state["pending"]
        row = pending["journal"]
        trial = pending["operation"] == "trial"
        if (pending["head"] != state["head"] or
                (pending["operation"], state["status"]) not in (("trial", "ready"), ("finish", "qualified"))):
            raise ValueError("unexpected interrupted journal stage")
        preview = history.reconcile(self.log, row, state["head"])
        self.check_source_row(row, trial)
        return preview

    def check_source_row(self, row, trial):
        state = self.state
        folder = f"{state['attempts']+1:03d}" if trial else "confirm"
        key = state["pending"]["sha256"] if trial else state["winner"]
        files = {item["path"]: item["sha256"] for item in row["artifacts"]}
        link = history.plan_link(self.root, row)
        if (row["report"]["path"] != folder + "/report.json" or
                files.get(folder + "/candidate") != key or
                files.get("manifest.json") != state["manifest_sha256"] or
                link.get("path") != folder + "/plan.json"):
            raise ValueError("prepared record differs from session")
        report = read_json(self.root/row["report"]["path"])
        plan = read_json(self.root/link["path"])
        meta = {"target": self.target.as_posix(), "before": self.original, "after": key}
        cmd = self.spec["command"]
        if (plan != dict(self.policy, baseline=cmd, candidate=cmd, cwd="../base", source_trial=meta) or
                report["phase"] != ("trial" if trial else "confirm") or
                source_decision(report) != (row["decision"], row["reason"]) or
                (trial and row["hypothesis"] != state["pending"]["hypothesis"].strip())):
            raise ValueError("prepared decision differs from source trial")

    def record_result(self, row):
        self.state.update(head=row["sha256"], last_decision=row["decision"], reason=row["reason"],
                          last_report=row["report"]["path"])
        self.state["pending"].pop("journal")

    def build_baseline(self):
        if "build" in self.spec:
            with workspace() as temp:
                prepared = self.budget.prepare(self.base, temp)
                self.tools.build(prepared, "baseline", self.budget)
                self.verify_tree(prepared, self.original)

    def remember_build(self, name, key):
        self.state["pending"].setdefault("builds", {})[name] = key
        self.budget.checkpoint()

    def verify_tree(self, folder, expected):
        if folder.resolve() != folder:
            raise ValueError("unexpected project location")
        for name, pinned in self.files.items():
            path = folder / name
            if (path.resolve() != path or digest(path.read_bytes()) !=
                    (expected if name == self.target else pinned)):
                raise ValueError(f"unexpected edit in {name}")

    def gate(self, name, directory, label, side="baseline"):
        with workspace() as temp:
            output, _, _ = run(self.tools.argv(name, side), directory, child_env(temp), b"",
                               self.budget.start(self.timeout), label)
        marker = self.spec.get("expect", {}).get(name)
        if marker:
            lines = output.decode("utf-8-sig").strip().splitlines()
            if not lines or lines[-1] != marker:
                raise ValueError(f"{label} missing expected completion line")
        return digest(output)

    def probe(self, folder):
        row = run_side(self.tools.argv("command", "baseline"), folder, self.timeout,
                       "source baseline", self.budget)
        return fingerprint(row, self.policy["invariants"])

    def begin(self):
        with workspace() as temp:
            folder = self.budget.prepare(self.base, temp)
            self.tools.build(folder, "baseline", self.budget)
            checks = {key: self.gate(key, folder, key) for key in ("check", "accept")}
            self.verify_tree(folder, self.original)
        expected = self.probe(self.base)
        write(self.root / "baseline.json", {"checks": checks, "invariant_sha256": expected,
                                            "builds": self.tools.records})
        self.state.update(status="ready", expected=expected, original=self.original)

    def preview(self, candidate):
        data = content(candidate)
        key = digest(data)
        if key in self.state["seen"]:
            raise ValueError("candidate already tried or identical to baseline")
        before = content(self.base / self.target)
        label = self.target.as_posix()
        patch = "".join(difflib.unified_diff(before.decode().splitlines(True),
                                            data.decode().splitlines(True), "a/"+label, "b/"+label))
        return data, key, patch

    def trial(self, data, hypothesis, phase, patch=None):
        """Keep every comparison tied to the same start and reject wrong outputs first."""
        state = self.state
        folder = self.root / (f"{state['attempts']+1:03d}" if phase == "trial" else "confirm")
        folder.mkdir()
        candidate = folder / "candidate"
        candidate.write_bytes(data)
        key = digest(data)
        meta = {"target": self.target.as_posix(), "before": self.original, "after": key}
        cmd = self.spec["command"]
        plan = dict(self.policy, baseline=cmd, candidate=cmd, cwd="../base", source_trial=meta)
        target, record = folder / "plan.json", folder / "measurements.json"
        write(target, plan)
        report = {"action": "compare", "plan_sha256": digest(target.read_bytes()), "phase": phase}
        failure = None
        try:
            with workspace() as temp:
                prepared = self.budget.prepare(self.base, temp)
                (prepared / self.target).write_bytes(data)
                self.tools.build(prepared, "candidate", self.budget)
                report["check_stdout_sha256"] = self.gate("check", prepared, "candidate check", "candidate")
                self.verify_tree(prepared, key)
            self.build_baseline()
            compare(SimpleNamespace(plan=target, run=True, record=record, budget=self.budget, tools=self.tools,
                                    expected=state["expected"], overlay=(self.target, data)), report)
        except Exception as exc:
            report.update(status="failed", error=f"{type(exc).__name__}: {exc}")
            if str(exc).startswith("candidate build exit="):
                report["build_failed"] = True
            elif str(exc).startswith(("candidate check exit=", "candidate check missing expected")):
                report["check_failed"] = True
            elif report.get("mismatch", {}).get("side") != "candidate":
                failure = exc
        if self.tools.records:
            report["builds"] = self.tools.records
        decision, reason = source_decision(report)
        path = folder / "report.json"
        write(path, report)
        artifacts = [target, candidate, self.root / "manifest.json", self.root / "baseline.json"]
        if patch is not None:
            diff = folder / "change.diff"
            diff.write_bytes(patch.encode())
            artifacts.append(diff)
        if "recording" in report:
            artifacts.append(record)
        entry = history.append(self.log, SimpleNamespace(
            hypothesis=hypothesis, decision=decision, reason=reason, report=path,
            artifact=artifacts, expect_head=state["head"]), prepare=self.prepare_record)
        self.record_result(entry["entry"])
        if failure:
            raise failure
        return decision == "keep"

    def propose(self, data, key, patch, hypothesis):
        passed = self.trial(data, hypothesis, "trial", patch)
        self.count_attempt(key, passed)

    def count_attempt(self, key, passed):
        state = self.state
        state["seen"].append(key)
        state["attempts"] += 1
        if passed:
            state.update(status="qualified", winner=key, winner_dir=f"{state['attempts']:03d}")
        elif state["attempts"] >= min(self.limit["patience"], self.limit["max_trials"]):
            state.update(status="stopped", reason="连续未通过或达到尝试次数上限")
        elif self.budget.exhausted():
            state.update(status="stopped", reason=self.budget.exhausted())

    def restore(self):
        """Only undo our own single-file change. No Git reset or directory replacement."""
        path = self.project / self.target
        if self.project.resolve() != self.project or path.resolve() != path:
            raise ValueError("refusing to restore through a link")
        data = (self.base / self.target).read_bytes()
        if digest(data) != self.original:
            raise ValueError("original backup changed")
        current = digest(path.read_bytes())
        if current == self.state["winner"]:
            atomic(path, data)
        elif current != self.original:
            raise ValueError("target edited since promotion, refusing to overwrite")
        if digest(path.read_bytes()) != self.original:
            raise ValueError("restore verification failed")
        self.state.pop("error", None)
        self.state.update(status="restored", restored_sha256=self.original)

    def finish(self):
        state = self.state
        candidate = self.root / state["winner_dir"] / "candidate"
        data = candidate.read_bytes()
        if digest(data) != state["winner"]:
            raise ValueError("selected source changed")
        if state["status"] == "confirmed":
            if self.project.exists() or self.project.is_symlink():
                raise ValueError("unexpected project before resuming migration")
            # Recreate the disposable baseline artifact, never trust a stale binary.
            self.build_baseline()
            if "baseline" in self.tools.records:
                state["resume_build"] = self.tools.records["baseline"]
        elif not self.trial(data, "对选中的源码重新测量，确认相对起始实现的收益", "confirm"):
            state["status"] = "not_confirmed"
            return
        state["status"] = "confirmed"
        if self.probe(self.base) != state["expected"]:
            raise ValueError("starting baseline drifted")
        self.project.mkdir()
        for name in self.files:
            dest = self.project / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((self.base / name).read_bytes())
        self.verify_tree(self.project, self.original)
        state.update(status="applying", baseline_rechecked=True)
        self.budget.checkpoint()
        committed = False
        try:
            atomic(self.project / self.target, data)
            self.verify_tree(self.project, state["winner"])
            self.tools.build(self.project, "migration", self.budget)
            checks = {key: self.gate(key, self.project, "migration " + key, "migration")
                      for key in ("check", "accept")}
            with workspace() as temp:
                raw, _, _ = run(self.tools.argv("command", "migration"), self.project, child_env(temp), b"",
                                self.budget.start(self.timeout), "migration probe")
            last = parse_json(raw.strip().splitlines()[-1].decode("utf-8-sig"))
            if fingerprint(last, self.policy["invariants"]) != state["expected"]:
                raise ValueError("migrated project result differs")
            self.verify_tree(self.project, state["winner"])
            if time.monotonic() > self.budget.deadline:
                raise TimeoutError("time_budget")
            state.update(status="applied", acceptance=checks, applied_sha256=state["winner"])
            if "migration" in self.tools.records:
                state["migration_build"] = self.tools.records["migration"]
            committed = True
        finally:
            if not committed:
                self.restore()

    def recover(self, run_operation):
        state = self.state
        pending = state.get("pending")
        if not pending:
            raise ValueError("no interrupted operation")
        if history.lock_for(self.log).exists():
            raise ValueError("journal lock present, review interrupted append before recovery")
        action = pending["operation"]
        builds = pending.get("builds", {})
        row = pending.get("journal")
        restore = state["status"] in ("applying", "restore_blocked") or action == "rollback"
        can_resume = (action == "finish" and not self.project.exists() and not self.project.is_symlink()
                      and (state["status"] == "confirmed" or (row and row["decision"] == "keep")))
        recovery = ("complete_record" if row else "restore" if restore else "skip_trial" if action == "trial"
                    else "await_finish" if can_resume else "stop")
        if not run_operation:
            return {"status": "preview", "interrupted": action, "head": state["head"],
                    "recovery": recovery, "await_finish": bool(can_resume),
                    "journal": self.journal_preview if row else None,
                    "build_cleanup": recover_builds(builds, False),
                    "launches": state["launches"], "elapsed_s": state["elapsed_s"]}
        if row:
            pending["journal_recovery"] = history.reconcile(self.log, row, state["head"], execute=True)
            self.record_result(row)
            if action == "trial":
                self.count_attempt(pending["sha256"], row["decision"] == "keep")
                if row["summary"]["status"] == "failed" and row["decision"] == "defer":
                    state["status"] = "stopped"
            elif row["decision"] != "keep":
                state["status"] = "not_confirmed"
            else:
                state["status"] = "confirmed" if can_resume else "stopped"
        elif restore:
            self.restore()
        elif action == "trial" and state["status"] == "ready":
            self.count_attempt(pending["sha256"], False)
        elif not can_resume:
            state["status"] = "stopped"
        if builds:
            pending["build_cleanup"] = recover_builds(builds, True)
        state.setdefault("interruptions", []).append(state.pop("pending"))
        self.save()
        return state

    def step(self, args):
        state = self.state
        if args.action == "status":
            if state["status"] in ("applied", "restored"):
                self.verify_tree(self.project, state["winner"] if state["status"] == "applied" else self.original)
            return state
        if args.action == "recover":
            return self.recover(args.run)
        if state.get("pending") and args.action != "rollback":
            raise ValueError("interrupted experiment, inspect recover before continuing")
        allowed = {"init": ("initializing",), "trial": ("ready",), "finish": ("qualified", "confirmed"),
                   "rollback": ("applied", "applying", "restore_blocked")}
        if state["status"] not in allowed[args.action]:
            raise ValueError(f"cannot {args.action} while {state['status']}")
        if args.action == "trial":
            data, key, patch = self.preview(args.candidate)
            if not args.run:
                return {"status": "preview", "sha256": key, "diff": patch}
            if key != args.sha256 or not args.hypothesis or not args.hypothesis.strip():
                raise ValueError("provide reviewed raw --sha256 and nonempty --hypothesis")
        if not args.run:
            return {"status": "preview", "operation": args.action, "target": self.target.as_posix(),
                    "winner": state["winner"], "original": self.original}
        if args.action != "rollback":
            self.tools.verify()
        state["pending"] = {"operation": args.action, "head": state["head"]}
        if args.action == "trial":
            state["pending"].update(sha256=key, hypothesis=args.hypothesis)
        self.budget.checkpoint()
        try:
            if args.action == "init":
                self.begin()
            elif args.action == "trial":
                self.propose(data, key, patch, args.hypothesis)
            elif args.action == "finish":
                self.finish()
            else:
                self.restore()
        except BaseException as exc:
            if "journal" in state["pending"]:
                # A failed write may have reached disk in part or in full.
                raise
            if state["status"] != "restored":
                state["status"] = ("restore_blocked" if args.action == "rollback" or
                                   state["status"] == "applying" else "failed")
            state["error"] = f"{type(exc).__name__}: {exc}"
            if not isinstance(exc, Exception):
                raise
        finally:
            if "journal" not in state["pending"]:
                state.pop("pending")
                self.budget.checkpoint()
        return state


def execute(root, args):
    with ExitStack() as stack:
        if getattr(args, "run", False):
            stack.enter_context(writer(root))
        return Experiment(root, args, stack).step(args)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="snapshot reviewed inputs and check the original")
    init.add_argument("plan", type=Path)
    init.add_argument("--project", required=True, type=Path)
    init.add_argument("--out", required=True, type=Path)
    init.add_argument("--tool", action="append", default=[], metavar="NAME=PATH",
                      help="resolve and pin an executable used as @NAME in the plan")
    trial = sub.add_parser("trial", help="review or measure one Codex-written source")
    trial.add_argument("session", type=Path)
    trial.add_argument("candidate", type=Path, metavar="CANDIDATE")
    trial.add_argument("--sha256")
    trial.add_argument("--hypothesis")
    finish = sub.add_parser("finish", help="confirm and migrate only into the private project copy")
    restore = sub.add_parser("rollback", help="restore only the promoted file in the private copy")
    status = sub.add_parser("status", help="verify inputs, history and state without executing code")
    recover = sub.add_parser("recover", help="reconcile a journal entry, retire an attempt or restore the private copy")
    for parser in (finish, restore, status, recover):
        parser.add_argument("session", type=Path)
    for parser in (init, trial, finish, restore, recover):
        parser.add_argument("--run", action="store_true", help="actually perform this reviewed operation")
    for parser in (trial, finish, status, recover):
        parser.add_argument("--expect-head")
    args = cli.parse_args()
    try:
        result = initialize(args) if args.action == "init" else execute(args.session.resolve(), args)
    except Exception as err:
        result = {"status": "failed", "error": f"{type(err).__name__}: {err}"}
    print(json.dumps(result, allow_nan=False, ensure_ascii=False, indent=2))
    return int("error" in result or result["status"] in ("failed", "restore_blocked"))


if __name__ == "__main__":
    sys.exit(main())
