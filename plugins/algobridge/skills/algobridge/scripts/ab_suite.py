"""Private commitments to a local checker's test stream. No code or input in a suite."""
import json
import math
import os
import platform
import shutil
import statistics
import sys
from pathlib import Path

from ab_runtime import digest, parse_json, positive

DEFAULTS = {"seed": 20991, "rounds": 100, "trials": 1, "timeout": 8.0,
            "build_timeout": 60.0, "large": False, "real": False}
CPP_FLAGS = ["-std=c++17", "-O2", "-Wall", "-Wextra"]


def compiler_path(chosen):
    compiler = shutil.which(chosen or os.environ.get("CXX") or "g++")
    if not compiler:
        raise ValueError("set --cxx to a GCC/Clang C++17 compiler executable")
    return Path(compiler).resolve()


def identity(statement_hash, checker_hash, cxx):
    scripts = Path(__file__).parent
    return {
        "format": "algobridge-suite-v1",
        "statement_sha256": statement_hash,
        "checker_sha256": checker_hash,
        "runtime": [sys.implementation.name, platform.python_version(), sys.platform, platform.machine()],
        "python_sha256": digest(Path(sys.executable).read_bytes()),
        "cpp_flags": CPP_FLAGS,
        "compiler_sha256": digest(compiler_path(cxx).read_bytes()) if cxx else None,
        "scripts": {name: digest((scripts / name).read_bytes()) for name in
                    ("ab_verify.py", "ab_suite.py", "ab_case.py", "ab_runtime.py", "bridge.py")},
    }


def configure(args, settings):
    if settings is not None and (not isinstance(settings, dict) or settings.keys() != DEFAULTS.keys()):
        raise ValueError("invalid suite settings")
    for name, default in DEFAULTS.items():
        supplied = getattr(args, name)
        value = default if supplied is None else supplied
        if settings is not None:
            value = settings[name]
            if supplied is not None and supplied != value:
                raise ValueError(f"{name} differs from frozen settings")
        if type(value) is not type(default):
            raise ValueError(f"invalid {name} setting")
        setattr(args, name, value)
    positive(args.timeout, "timeout")
    positive(args.build_timeout, "build_timeout")
    if args.rounds < 0 or args.trials < 1:
        raise ValueError("rounds must be nonnegative and trials positive")


class Suite:
    def __init__(self, args, report):
        self.path = args.freeze
        self.saved = None
        self.inputs = set()
        self.data = None
        if not (args.freeze or args.suite):
            if args.holdout:
                raise ValueError("--holdout requires --freeze or --suite")
            configure(args, None)
            return
        if args.freeze and (args.source or args.freeze.exists() or args.freeze.is_symlink()
                            or not args.freeze.parent.is_dir()):
            raise ValueError("--freeze needs a new private file and no candidate")
        if args.suite and not (args.source and args.sha256):
            raise ValueError("--suite requires a reviewed candidate and --sha256")
        info = identity(report["statement_sha256"], report["checker_sha256"], args.cxx)
        if args.suite:
            blob = args.suite.read_bytes()
            report["suite_sha256"] = digest(blob)
            saved = parse_json(blob.decode("utf-8"))
            if not isinstance(saved, dict) or any(saved.get(key) != value for key, value in info.items()):
                raise ValueError("suite identity changed: check statement, checker, runtime, --cxx and scripts")
            if (not isinstance(saved.get("work"), list) or not saved["work"]
                    or not isinstance(saved.get("holdout"), list) or not isinstance(saved.get("settings"), dict)):
                raise ValueError("invalid suite contents")
            if args.holdout and not saved["holdout"]:
                raise ValueError("suite has no frozen holdout")
            self.saved = saved
        configure(args, self.saved["settings"] if self.saved else None)
        self.data = dict(info, settings={k: getattr(args, k) for k in DEFAULTS}, work=[], holdout=[])
        report["stage"] = "freeze" if self.path else ("acceptance" if args.holdout else "work")

    def observe(self, label, raw, want, held):
        if self.data is None:
            return
        name = "holdout" if held else "work"
        key = digest(raw.replace(b"\r\n", b"\n").removesuffix(b"\n"))
        if held and key in self.inputs:
            raise ValueError("holdout duplicates a previously used input")
        self.inputs.add(key)
        item = digest((label + ":" + digest(raw) + ":" + digest(" ".join(want).encode())).encode())
        i = len(self.data[name])
        if self.saved and (i >= len(self.saved[name]) or item != self.saved[name][i]):
            raise ValueError(f"{name} case differs from frozen suite")
        self.data[name].append(item)

    def check_count(self, name):
        if self.saved and len(self.data[name]) != len(self.saved[name]):
            raise ValueError(f"{name} count differs from frozen suite")

    def write(self, report):
        if self.path:
            blob = (json.dumps(self.data, sort_keys=True, indent=2) + "\n").encode()
            with self.path.open("xb") as f:
                f.write(blob)
            report["suite_sha256"] = digest(blob)


def results(args, report):
    """Join local evidence only. Do not infer engineering speedups or run any commands."""
    raw = args.suite.read_bytes()
    suite = parse_json(raw.decode("utf-8"))
    if not isinstance(suite, dict) or suite.get("format") != "algobridge-suite-v1":
        raise ValueError("expected a frozen suite")
    fingerprint = digest(raw)
    rows = []
    stage = None
    seen = set()
    for path in args.reports:
        blob = path.read_bytes()
        data = parse_json(blob.decode("utf-8-sig"))
        if (not isinstance(data, dict) or data.get("action") != "verify"
                or data.get("mode") != "candidate" or data.get("status") not in ("pass", "failed")
                or data.get("suite_sha256") != fingerprint
                or any(data.get(k) != suite[k] for k in ("statement_sha256", "checker_sha256"))):
            raise ValueError(f"{path} is not a candidate report for this suite")
        stage = stage or data.get("stage")
        if stage not in ("work", "acceptance") or stage != data["stage"]:
            raise ValueError("cannot mix development and acceptance reports")
        info = data["candidate"]
        if info["sha256"] in seen:
            raise ValueError("duplicate candidate fingerprint")
        seen.add(info["sha256"])
        row = {"source": info["source"], "language": info["language"], "sha256": info["sha256"],
               "report_sha256": digest(blob), "status": data["status"], "passed": data["passed"]}
        if data["status"] == "pass":
            count = sum(data["passed"].values()) + len(data.get("real", [])) + len(data["large"])
            held = len(suite["holdout"]) if stage == "acceptance" else 0
            if (count != len(suite["work"]) or data.get("holdout_count", 0) != held
                    or (stage == "acceptance" and not held)):
                raise ValueError("incomplete passing report")
            if info["language"] == "cpp" and (info["flags"] != suite["cpp_flags"]
                    or info["compiler_sha256"] != suite["compiler_sha256"]):
                raise ValueError("compiler differs from suite")
            row.update(holdout_count=held, large_median_ms={})
            for name, result in data["large"].items():
                times = result["trials_ms"]
                if (len(times) != suite["settings"]["trials"]
                        or not all(type(t) in (int, float) and math.isfinite(t) and t >= 0 for t in times)
                        or statistics.median(times) != result["median_ms"]):
                    raise ValueError("invalid trial measurements")
                row["large_median_ms"][name] = result["median_ms"]
        else:
            row.update(failed_at=data.get("current", {}).get("label"), error=data["error"])
        rows.append(row)
    report.update(suite_sha256=fingerprint, stage=stage, candidates=rows, status="summarized")
