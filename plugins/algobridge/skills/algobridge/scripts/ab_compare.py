"""Pair workload fingerprints before comparing measurements."""
import json
import math
import ab_cost
from ab_cost import median

from ab_runtime import child_env, digest, parse_json, read_json, run, workspace
from ab_stats import assess, checkpoints, schedule


def gain_pct(old, new, direction):
    if not old:
        return None
    diff = old - new if direction == "lower" else new - old
    gain = 100 * diff / old
    if not math.isfinite(gain):
        gain = diff / old * 100
    if not math.isfinite(gain):
        raise ValueError("percentage change exceeds finite numeric range")
    return gain


def field(row, path):
    for part in path.split("."):
        if not isinstance(row, dict) or part not in row:
            raise ValueError(f"missing field {path!r}")
        row = row[part]
    if row is None:
        raise ValueError(f"null field {path!r}")
    return row


def result(directory, value):
    data = read_json(directory / value) if isinstance(value, str) else value
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object or a path to one")
    return data


def run_side(cmd, directory, timeout, label, budget=None, overlay=None):
    with workspace() as temp:
        env = child_env(temp)
        if budget:
            directory = budget.prepare(directory, temp)
            if overlay:
                target, data = overlay
                (directory / target).write_bytes(data)
            timeout = budget.start(timeout)
        raw, _, _ = run(cmd, directory or temp, env, b"", timeout, label, 64 << 20)
        if not raw.strip():
            raise ValueError(f"{label} produced no JSON")
        row = parse_json(raw.strip().splitlines()[-1].decode("utf-8-sig"))
        if not isinstance(row, dict):
            raise ValueError(f"{label} needs a final JSON object")
        return row


def live(plan, directory, checks, budget=None, overlay=None):
    count = checks[-1] if checks else plan.get("rounds", 2)
    if type(count) != int or count < 1:
        raise ValueError("rounds must be a positive integer")
    for tag in ("baseline", "candidate"):
        cmd = plan.get(tag)
        if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
            raise ValueError(f"{tag} needs an argv array")
    cwd = (directory / plan["cwd"]).resolve() if "cwd" in plan else None
    for index in range(count):
        order = schedule(index, bool(checks))
        rows = {}
        for tag in order:
            cmd = plan["baseline" if tag == "control" else tag]
            rows[tag] = run_side(cmd, cwd, plan.get("timeout", 180), f"{tag} pair {index+1}",
                                 budget, overlay if tag == "candidate" else None)
        yield rows["baseline"], rows["candidate"], rows.get("control"), order


def archived(plan, directory, checks):
    pairs = plan.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("supply recorded pairs or explicitly select --run for a trusted plan")
    orders = plan.get("orders")
    if checks and len(pairs) not in checks:
        raise ValueError("recorded control rounds must match a planned checkpoint")
    tags = schedule(0, bool(checks))
    if "orders" in plan and (
            not isinstance(orders, list) or len(orders) != len(pairs) or
            any(not isinstance(order, list) or len(order) != len(tags) or
                not all(tag in order for tag in tags) for order in orders)):
        raise ValueError("orders must contain each measured side once per round")
    for i, pair in enumerate(pairs):
        if not isinstance(pair, list) or len(pair) != len(tags):
            raise ValueError(f"each recorded round must contain {tags}")
        a, b = (result(directory, item) for item in pair[:2])
        c = result(directory, pair[2]) if checks else None
        yield a, b, c, orders[i] if orders else "recorded"


def settings(plan):
    if not isinstance(plan, dict):
        raise ValueError("the plan must be a JSON object")
    invariants, metrics = plan.get("invariants"), plan.get("metrics")
    if (not isinstance(invariants, list) or not invariants
            or not all(isinstance(k, str) and k for k in invariants)):
        raise ValueError("list at least one workload or outcome invariant")
    if not isinstance(metrics, dict) or not metrics or any(
            not key or v not in ("lower", "higher") for key, v in metrics.items()):
        raise ValueError("map each metric to lower or higher")
    minimum = plan.get("min_gain_pct", 0)
    if type(minimum) not in (int, float) or not math.isfinite(minimum) or minimum < 0:
        raise ValueError("min_gain_pct must be finite and nonnegative")
    checks = checkpoints(plan, metrics)
    limits = plan.get("max_loss_pct", {})
    if not isinstance(limits, dict) or any(
            k not in metrics or type(v) not in (int, float) or not math.isfinite(v) or v < 0
            for k, v in limits.items()):
        raise ValueError("max_loss_pct must map existing metrics to finite nonnegative limits")
    ab_cost.validate(plan.get("cost_model"), metrics)
    return invariants, metrics, minimum, checks, limits


def fingerprint(row, keys):
    values = [field(row, k) for k in keys]
    return digest(json.dumps(values, sort_keys=True, allow_nan=False, ensure_ascii=False).encode())


def compare(args, report):
    raw = args.plan.read_bytes()
    plan = parse_json(raw.decode("utf-8-sig"))
    directory = args.plan.resolve().parent
    invariants, metrics, minimum, checks, limits = settings(plan)
    if args.run and "pairs" in plan:
        raise ValueError("remove recorded pairs before using --run")
    overlay = getattr(args, "overlay", None)
    if args.run and ("source_trial" in plan or overlay):
        if not overlay or not getattr(args, "budget", None):
            raise ValueError("source trials require evolve.py and the reviewed candidate")
        target, data = overlay
        if (target not in args.budget.files or plan["source_trial"] != {
                "target": target.as_posix(), "before": args.budget.files[target], "after": digest(data)}):
            raise ValueError("source does not match trial plan")
    if args.record:
        if not args.run:
            raise ValueError("--record requires --run")
        if args.record.exists() or args.record.is_symlink() or not args.record.parent.is_dir():
            raise ValueError(f"choose a new recording path in an existing folder: {args.record}")
    report.update(plan_sha256=digest(raw), invariant_fields=invariants,
                  min_gain_pct=minimum, pairs=[], metrics={})
    recorded = []
    execution = plan
    if args.run and overlay and getattr(args, "tools", None):
        execution = dict(plan, baseline=args.tools.argv("command", "baseline"),
                         candidate=args.tools.argv("command", "candidate"))
    rows = (live(execution, directory, checks, getattr(args, "budget", None), overlay) if args.run
            else archived(plan, directory, checks))
    if checks:
        primary = plan["control"]["primary"]
        report["evidence"] = {"primary": primary, "method": "median_sign_v1",
                              "confidence": 0.95, "checkpoints": list(checks), "looks": []}
    if limits:
        report["guards"] = {"max_loss_pct": limits, "violations": []}
    encode = lambda v: json.dumps(v, sort_keys=True, allow_nan=False, ensure_ascii=False)
    for i, (a, b, c, order) in enumerate(rows, 1):
        row = {"order": order, "values": {}}
        report["pairs"].append(row)
        if args.record:
            recorded.append([a, b, c] if checks else [a, b])
        row["invariant_sha256"] = fingerprint(a, invariants)
        expected = getattr(args, "expected", None)
        if expected and row["invariant_sha256"] != expected:
            raise ValueError(f"pair {i}: baseline differs from starting workload")
        if expected and c is not None and fingerprint(c, invariants) != expected:
            raise ValueError(f"pair {i}: repeated baseline differs from starting workload")
        for key in invariants:
            reference = encode(field(a, key))
            for tag, data in (("candidate", b), ("control", c)):
                if data is not None and reference != encode(field(data, key)):
                    report["mismatch"] = {"pair": i, "field": key, "side": tag}
                    raise ValueError(f"pair {i}: {key} differs, do not accept performance results")
        for key, direction in metrics.items():
            old, new = field(a, key), field(b, key)
            control = field(c, key) if checks else None
            for v in ((old, new, control) if checks else (old, new)):
                if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
                    raise ValueError(f"{key} must be a finite nonnegative measurement")
            gain = gain_pct(old, new, direction)
            value = {"before": old, "after": new, "gain_pct": gain}
            if checks:
                value.update(control=control, control_gain_pct=gain_pct(old, control, direction))
            row["values"][key] = value
            if key in limits and (gain is None or gain < -limits[key]):
                report["guards"]["violations"].append({"round": i, "metric": key, "gain_pct": gain})
        if i in checks:
            look = assess(report["pairs"], primary, minimum, len(checks))
            report["evidence"]["looks"].append(look)
            if args.run and (look["verdict"] in ("gain", "loss") or look.get("reason") == "zero_reference"):
                break
    for key, direction in metrics.items():
        measurements = [pair["values"][key] for pair in report["pairs"]]
        gains = [m["gain_pct"] for m in measurements]
        trend = "mixed_or_flat"
        if None in gains or len(gains) < 2:
            trend = "insufficient"
        elif all(v > 0 and v >= minimum for v in gains):
            trend = "consistent_gain"
        elif all(v < 0 for v in gains):
            trend = "consistent_loss"
        report["metrics"][key] = {
            "direction": direction, "trend": trend,
            "before_median": median(m["before"] for m in measurements),
            "after_median": median(m["after"] for m in measurements),
            "median_paired_gain_pct": None if None in gains else median(gains),
        }
    if checks:
        evidence = report["evidence"]
        decision = evidence["looks"][-1]["verdict"]
        evidence["verdict"] = decision
        if limits and report["guards"]["violations"] and decision == "gain":
            evidence["verdict"] = "guard_failed"
    report["costs"] = ab_cost.analyze(report, plan.get("cost_model"))
    if args.record:
        # Keep only the data and comparison rules. A replay must never start a command.
        archive = {"source_plan_sha256": report["plan_sha256"], "invariants": invariants,
                   "metrics": metrics, "min_gain_pct": minimum,
                   "orders": [pair["order"] for pair in report["pairs"]], "pairs": recorded}
        if checks:
            archive.update(control=plan["control"], rounds=checks[0])
        if limits:
            archive["max_loss_pct"] = limits
        if plan.get("cost_model") is not None:
            archive["cost_model"] = plan["cost_model"]
        blob = (json.dumps(archive, allow_nan=False, ensure_ascii=False, indent=2) + "\n").encode()
        with args.record.open("xb") as stream:
            stream.write(blob)
        report["recording"] = {"path": str(args.record), "sha256": digest(blob)}
    report["status"] = "invariants_match"
