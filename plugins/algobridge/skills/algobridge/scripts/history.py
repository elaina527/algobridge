"""Append private decisions to a local, hash-linked experiment journal."""
import argparse
from contextlib import contextmanager, nullcontext
from io import BytesIO
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from types import SimpleNamespace

import ab_reassessment
from ab_compare import compare
from ab_lock import exclusive
from ab_runtime import digest, parse_json, read_json
from ab_suite import results


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def attachment(files, fingerprint, name):
    for path, value in files.items():
        if value == fingerprint:
            return path
    raise ValueError(f"attach the matching {name} with --artifact")


def confirm_run(report, files):
    """Recompute the recorded verdict, ignoring all paths and commands in the report."""
    recording = report.get("recording")
    key = recording["sha256"] if recording else report["plan_sha256"]
    path = attachment(files, key, "inline measurement archive")
    archive = read_json(path)
    if recording and archive.get("source_plan_sha256") != report["plan_sha256"]:
        raise ValueError("recording belongs to another plan")
    if not archive.get("pairs") or any(not isinstance(side, dict)
                                     for row in archive["pairs"] for side in row):
        raise ValueError("archive must contain inline measurements")
    replay = {}
    compare(SimpleNamespace(plan=path, run=False, record=None), replay)
    if ("costs" in report or "cost_model" in archive) and canonical(replay["costs"]) != canonical(report.get("costs")):
        raise ValueError("archive does not reproduce costs")
    for field in ("invariant_fields", "min_gain_pct", "pairs", "metrics", "evidence", "guards", "status"):
        if canonical(replay.get(field)) != canonical(report.get(field)):
            raise ValueError(f"archive does not reproduce {field}")


def summary(path, files, keep):
    data = read_json(path)
    action, status = data["action"], data["status"]
    info = {"action": action, "status": status}
    if action == "verify" and status in ("pass", "failed"):
        info.update(stage=data.get("stage"), suite_sha256=data.get("suite_sha256"),
                    candidate_sha256=data.get("candidate", {}).get("sha256"))
        if status == "failed":
            info["failed_at"] = data.get("current", {}).get("label")
        if keep:
            if status != "pass" or info["stage"] != "acceptance":
                raise ValueError("keep needs passing candidate acceptance")
            suite = attachment(files, info["suite_sha256"], "frozen suite")
            results(SimpleNamespace(suite=suite, reports=[path]), {})
        return info
    if action != "compare" or status not in ("failed", "invariants_match"):
        raise ValueError("expected a verify or compare report")
    evidence = data.get("evidence", {})
    info.update(plan_sha256=data.get("plan_sha256"), verdict=evidence.get("verdict"),
                violations=len(data.get("guards", {}).get("violations", [])))
    if keep and (status != "invariants_match" or info["verdict"] != "gain" or info["violations"]):
        raise ValueError("keep needs controlled gain with no violations")
    if keep and data.get("costs", {}).get("projection", {}).get("blocks"):
        raise ValueError("keep conflicts with cost projection")
    if status == "failed":
        if "mismatch" in data:
            info["mismatch"] = {k: data["mismatch"][k] for k in ("pair", "side", "field")}
        return info
    if keep or "recording" in data:
        confirm_run(data, files)
    rows = data["pairs"]
    info["rounds"] = len(rows)
    if evidence:
        key = evidence["primary"]
        info.update(primary=key, median_gain_pct=data["metrics"][key]["median_paired_gain_pct"])
        # Compare early and late baseline levels, separately from within-round A/C noise.
        half = len(rows) // 2
        if half:
            def level(block):
                return median(row["values"][key][side] for row in block for side in ("before", "control"))
            first, last = level(rows[:half]), level(rows[-half:])
            info["baseline_shift_pct"] = 100 * (last - first) / first if first else None
    return info


def local(log, path):
    resolved = path.resolve(strict=True)
    if log.parent not in resolved.parents or not resolved.is_file() or resolved in (log, lock_for(log), guard_for(log)):
        raise ValueError(f"expected an evidence file inside the journal directory: {path}")
    return resolved


def lock_for(log):
    return log.with_name(log.name + ".lock")


def guard_for(log):
    return log.with_name(log.name + ".guard")


def plan_link(folder, row):
    """Resolve only pinned attachments. An offline report points at its archive first."""
    paths = {item["sha256"]: item["path"] for item in row["artifacts"]}
    key = row["summary"].get("plan_sha256")
    if key in paths:
        obj = read_json(folder / paths[key])
        if "pairs" in obj:
            key = obj.get("source_plan_sha256")
            obj = read_json(folder / paths[key]) if key in paths else {}
        if key in paths and "pairs" not in obj and "baseline" in obj and "candidate" in obj:
            return {"seq": row["seq"], "status": "matched", "path": paths[key], "sha256": key}
    return {"seq": row["seq"], "status": "unavailable", "lookup_sha256": key}


def checked_rows(log, stream, check_files):
    entries, head = [], None
    for number, line in enumerate(stream, 1):
        if not line.endswith(b"\n"):
            raise ValueError(f"incomplete journal line {number}")
        row = parse_json(line.decode("utf-8"))
        signature = row.pop("sha256")
        if (row.get("version") != 1 or row["seq"] != number or row["prev_sha256"] != head
                or signature != digest(canonical(row))):
            raise ValueError(f"broken chain at line {number}")
        row["sha256"] = head = signature
        if canonical(row) + b"\n" != line:
            raise ValueError(f"noncanonical journal line {number}")
        if check_files:
            for item in [row["report"], *row["artifacts"]]:
                name = Path(item["path"])
                if name.anchor or ".." in name.parts:
                    raise ValueError(f"invalid evidence path at line {number}")
                file = local(log, log.parent / name)
                if (file.relative_to(log.parent).as_posix() != item["path"]
                        or digest(file.read_bytes()) != item["sha256"]):
                    raise ValueError(f"evidence changed at line {number}: {name}")
        entries.append(row)
    return entries, head


def read_chain(log, check_files, expected, create=False):
    entries, head = [], None
    if not create or log.exists():
        with log.open("rb") as stream:
            entries, head = checked_rows(log, stream, check_files)
        if not entries:
            raise ValueError("empty journal")
    if expected is not None and head != expected:
        raise ValueError("unexpected journal head")
    return entries, head


@contextmanager
def journal_writer(log):
    if log.resolve() != log or log.is_symlink():
        raise ValueError("unexpected journal path")
    with exclusive(guard_for(log)):
        if lock_for(log).exists():
            raise FileExistsError("legacy journal lock present, review before continuing")
        yield


def write_tail(log, tail, create):
    with log.open("xb" if create else "ab") as stream:
        if stream.write(tail) != len(tail):
            raise OSError("short journal write")
        stream.flush()
        os.fsync(stream.fileno())


def reconcile(log, row, previous, execute=False):
    """Complete only the exact prepared line, after validating every earlier byte and attachment."""
    with journal_writer(log) if execute else nullcontext():
        if log.resolve() != log or log.is_symlink():
            raise ValueError("unexpected journal path")
        if previous != row["prev_sha256"] or type(row["seq"]) != int or row["seq"] < 1:
            raise ValueError("prepared journal predecessor differs")
        exists = log.exists()
        raw = log.read_bytes() if exists else b""
        n = row["seq"] - 1
        if n > len(raw):
            raise ValueError("missing earlier journal rows")
        parts = raw.split(b"\n", n)
        if len(parts) != n + 1:
            raise ValueError("missing earlier journal rows")
        line = canonical(row) + b"\n"
        tail = parts[-1]
        if not line.startswith(tail):
            raise ValueError("journal tail differs from prepared record")
        prefix = raw[:len(raw)-len(tail)]
        checked_rows(log, BytesIO(prefix + line), True)
        files = {log.parent / ref["path"]: ref["sha256"] for ref in row["artifacts"]}
        computed = summary(log.parent / row["report"]["path"], files, row["decision"] == "keep")
        if canonical(computed) != canonical(row["summary"]):
            raise ValueError("prepared summary differs from replay")
        missing = line[len(tail):]
        if execute and missing:
            write_tail(log, missing, not exists)
        return {"head": row["sha256"], "present_bytes": len(tail), "missing_bytes": len(missing)}


def append(log, args, prepare=None):
    with journal_writer(log):
        prior, head = read_chain(log, True, args.expect_head, create=True)
        report = local(log, args.report)
        paths = [report] + [local(log, path) for path in args.artifact]
        if len(paths) != len(set(paths)):
            raise ValueError("duplicate evidence path")
        files = {path: digest(path.read_bytes()) for path in paths}
        refs = [{"path": path.relative_to(log.parent).as_posix(), "sha256": files[path]} for path in paths]
        if not (args.hypothesis.strip() and args.reason.strip()):
            raise ValueError("supply a hypothesis and reason")
        row = {"version": 1, "seq": len(prior)+1, "prev_sha256": head,
               "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "hypothesis": args.hypothesis.strip(), "decision": args.decision,
               "reason": args.reason.strip(), "report": refs[0], "artifacts": refs[1:],
               "summary": summary(report, files, args.decision == "keep")}
        row["sha256"] = digest(canonical(row))
        if prepare is not None:
            prepare(row)
        write_tail(log, canonical(row) + b"\n", not prior)
        return {"status": "appended", "count": row["seq"], "head": row["sha256"], "entry": row}


def check_journal(log, expected, signals=()):
    """Verify the journal before considering any private optimization evidence."""
    if log.is_symlink():
        raise ValueError("journal must not be a symlink")
    log = log.resolve(strict=True)
    entries, head = read_chain(log, True, expected)
    plans = [plan_link(log.parent, row) for row in entries if row["summary"]["action"] == "compare"]
    gains = ab_reassessment.recent_attempts(log, entries, plans)
    return dict(status="checked", count=len(entries), head=head, plans=plans,
                independent_review=ab_reassessment.assess(gains, signals, head))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="append a decision about one local report")
    add.add_argument("--hypothesis", required=True)
    add.add_argument("--decision", choices=("keep", "discard", "defer"), required=True)
    add.add_argument("--reason", required=True)
    add.add_argument("--report", type=Path, required=True, help="verify or compare --out file")
    add.add_argument("--artifact", type=Path, action="append", default=[], help="pin another file (repeatable)")
    show = commands.add_parser("show", help="validate chain only and read decisions")
    check = commands.add_parser("check", help="validate chain and every evidence file")
    for parser in (add, show, check):
        parser.add_argument("log", type=Path)
        parser.add_argument("--expect-head", help="require this last entry SHA-256")
    args = cli.parse_args()
    try:
        if args.log.is_symlink():
            raise ValueError("journal must not be a symlink")
        log = args.log.absolute().resolve()
        if args.command == "add":
            result = append(log, args)
        elif args.command == "check":
            result = check_journal(log, args.expect_head)
        else:
            entries, head = read_chain(log, False, args.expect_head)
            result = {"status": "read", "count": len(entries), "head": head, "entries": entries}
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
        return 0
    except Exception as err:
        print(json.dumps({"status": "failed", "error": f"{type(err).__name__}: {err}"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
