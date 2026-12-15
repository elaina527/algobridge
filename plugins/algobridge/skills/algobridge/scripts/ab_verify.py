"""Independent test generation and candidate verification."""
import importlib.util
import os
import statistics
import sys

from ab_case import samples, source
from ab_runtime import child_env, digest, run, workspace
from ab_suite import CPP_FLAGS, Suite, compiler_path


class HoldoutMismatch(ValueError):
    """A wrong answer, distinct from a broken fixture, timeout or program error."""


def load_oracle(path):
    # This module belongs to the local author. Never import a returned checker.
    spec = importlib.util.spec_from_file_location("_algobridge_private_checker", path)
    if not spec or not spec.loader or not path.is_file():
        raise ValueError(f"missing trusted checker {path}")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    for name in ("oracle", "random_case"):
        if not callable(getattr(module, name, None)):
            raise ValueError(f"checker must define {name}()")
    return module


def tokens(value):
    if isinstance(value, (list, tuple)):
        value = " ".join(map(str, value))
    if not isinstance(value, (str, int)):
        raise ValueError("oracle should return text, an integer or a sequence of tokens")
    result = str(value).split()
    if not result:
        raise ValueError("empty expected output")
    return result


def check_answer(current, want, got, message, keys=("expected", "received")):
    if want == got:
        return
    # A long trace can agree for thousands of tokens. Keep the old previews,
    # but also show the exact position, including a missing or extra suffix.
    pos = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b),
               min(len(want), len(got)))

    def preview(token):
        return token if len(token) <= 160 else token[:160] + "…"

    current["first_difference"] = {
        "token_1based": pos + 1,
        "expected": preview(want[pos]) if pos < len(want) else None,
        "received": preview(got[pos]) if pos < len(got) else None,
        "expected_count": len(want), "received_count": len(got),
    }
    left, right = keys
    current[left] = list(map(preview, want[:20]))
    current[right] = list(map(preview, got[:20]))
    raise ValueError(f"{message} on {current['label']} at token {pos + 1}")


def build(args, folder, report):
    code, info = source(args)
    if args.sha256 is not None and info["sha256"] != args.sha256.lower():
        raise ValueError("candidate differs from inspected source")
    report["candidate"] = info
    path = folder / ("solution." + info["language"])
    path.write_bytes(code)
    if info["language"] == "py":
        compile(code, str(path), "exec")
        info["runtime"] = sys.version.split()[0]
        return [sys.executable, "-I", "-B", "-X", "utf8", str(path)], None
    if args.suite and not args.cxx:
        raise ValueError("C++ suites must pin --cxx when freezing and verifying")
    driver = compiler_path(args.cxx)
    compiler = str(driver)
    exe = folder / ("program.exe" if os.name == "nt" else "program")
    info.update(compiler=compiler, flags=CPP_FLAGS, compiler_sha256=digest(driver.read_bytes()))
    _, _, warnings = run([compiler, *CPP_FLAGS, str(path), "-o", str(exe)],
                         folder, child_env(folder, compiler), b"", args.build_timeout, "build")
    if warnings:
        info["compiler_diagnostics"] = warnings
    return [str(exe)], compiler


def verify(args, report):
    statement = args.case / args.statement
    checker = (args.case / args.checker).resolve()
    text, public = samples(statement)
    report["statement_sha256"] = digest(text.encode())
    if args.statement_sha256 is not None:
        if report["statement_sha256"] != args.statement_sha256.lower():
            raise ValueError("statement differs from the pinned handoff")
        report["statement_pinned"] = True
    report["checker_sha256"] = digest(checker.read_bytes())
    suite = Suite(args, report)
    module = load_oracle(checker)
    report.update(mode="candidate" if args.source else "checker",
                  seed=args.seed, random_requested=args.rounds, timeout_s=args.timeout,
                  passed={"samples": 0, "edges": 0, "random": 0}, large={})
    if not args.source and any((args.member, args.block is not None, args.lines, args.lang, args.sha256)):
        raise ValueError("source selection needs a candidate")
    if args.real and not (args.source or args.freeze):
        raise ValueError("--real requires a candidate")
    if args.real and not callable(getattr(module, "real_cases", None)):
        raise ValueError("--real requires real_cases() in the trusted checker")
    if args.holdout and not callable(getattr(module, "holdout_cases", None)):
        raise ValueError("--holdout requires holdout_cases() in the trusted checker")
    with workspace() as folder:
        cmd, compiler = build(args, folder, report) if args.source else (None, None)

        def case(label, data, expected, repeat=1, index=None, private=False, held=False, large=False):
            report["current"] = {"label": label}
            if not isinstance(data, str):
                raise ValueError(f"{label} input must be str")
            raw = data.encode("utf-8")
            report["current"]["input_sha256"] = digest(raw)
            want = tokens(expected)
            suite.observe(label, raw, want, held)
            timings = []
            if cmd:
                for trial in range(1, repeat + 1):
                    if repeat > 1:
                        report["current"]["trial"] = trial
                    # Fresh working data, including for repeat measurements.
                    with workspace() as wd:
                        output, ms, _ = run(cmd, wd, child_env(wd, compiler), raw, args.timeout, label)
                    got = output.decode("utf-8").split()
                    if got != want:
                        if held:
                            raise HoldoutMismatch()
                        if not private and len(raw) <= 2048:
                            report["current"]["input"] = data
                        check_answer(report["current"], want, got, "wrong answer")
                    timings.append(round(ms, 4))
            elif index is not None:
                sample_answer = getattr(module, "sample_answer", None)
                actual = sample_answer(index, data) if sample_answer else module.oracle(data)
                check_answer(report["current"], want, tokens(actual), "statement and checker disagree",
                             ("statement", "checker"))
            elif not (large or private):
                check_answer(report["current"], want, tokens(module.oracle(data)),
                             "unstable oracle or inconsistent edge answer")
            if private:
                report["real"].append({"input_sha256": report["current"]["input_sha256"],
                                       "expected_sha256": digest(" ".join(want).encode())})
            report.pop("current")
            return timings

        for i, (data, expected) in enumerate(public, 1):
            case(f"sample {i}", data, expected, index=i)
            report["passed"]["samples"] += 1
        if hasattr(module, "edge_cases"):
            for i, entry in enumerate(module.edge_cases(), 1):
                data, expected = (entry, module.oracle(entry)) if isinstance(entry, str) else entry
                case(f"edge {i}", data, expected)
                report["passed"]["edges"] += 1
        for seed in range(args.seed, args.seed + args.rounds):
            label = f"seed={seed}"
            report["current"] = {"label": label}
            data = module.random_case(seed)
            if data != module.random_case(seed):
                raise ValueError(f"non-reproducible {label}")
            case(label, data, module.oracle(data))
            report["passed"]["random"] += 1
        if args.real:
            report["real"] = []
            for i, entry in enumerate(module.real_cases(), 1):
                if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                    raise ValueError("real_cases() must yield (data, expected) pairs")
                data, expected = entry
                case(f"real {i}", data, expected, private=True)
            if not report["real"]:
                raise ValueError("real_cases() yielded no fixtures")
        if args.large:
            if not (cmd or args.freeze):
                raise ValueError("--large requires a solution independent of the large-case answers")
            for kind in ("stress", "mixed"):
                generator = getattr(module, kind + "_case", None)
                if not generator:
                    continue
                data, expected = generator()
                times = case(kind, data, expected, repeat=args.trials, large=True)
                report["large"][kind] = {"input_sha256": digest(data.encode()),
                                         "trials_ms": times,
                                         "median_ms": statistics.median(times) if times else None}
            if not report["large"]:
                raise ValueError("no stress_case() or mixed_case() found")
        suite.check_count("work")
        if args.holdout:
            count = 0
            try:
                for count, entry in enumerate(module.holdout_cases(), 1):
                    data, expected = (entry, module.oracle(entry)) if isinstance(entry, str) else entry
                    case(f"holdout {count}", data, expected, held=True)
            except Exception as exc:
                # Never print input, outputs, program diagnostics or the failing case number.
                report["current"] = {"label": "holdout"}
                if args.freeze:
                    raise
                reason = "wrong answer" if isinstance(exc, HoldoutMismatch) else "verification error"
                raise ValueError(f"holdout {reason} (details withheld)") from None
            if not count:
                raise ValueError("holdout_cases() yielded no fixtures")
            suite.check_count("holdout")
            report["holdout_count"] = count
    suite.write(report)
    report["status"] = "pass"
