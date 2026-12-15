"""Time only accepted submissions. Collect direct-child peak resident memory per launch."""
from contextlib import ExitStack
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

from ab_runtime import child_env, digest, workspace
from ab_verify import build, load_oracle, tokens


def windows_peak(proc):
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in "peak working a b c d e f".split()]

    data = Counters()
    data.cb = ctypes.sizeof(data)
    query = ctypes.WinDLL("psapi").GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    if query(int(proc._handle), ctypes.byref(data), data.cb):
        return data.peak or None


def finish(proc, deadline):
    if sys.platform in ("linux", "darwin") and hasattr(os, "wait4"):
        while True:
            pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                proc.returncode = os.waitstatus_to_exitcode(status)
                end = time.perf_counter()
                return end, (usage.ru_maxrss * (1024 if sys.platform == "linux" else 1) or None)
            left = deadline - time.perf_counter()
            if left <= 0:
                raise TimeoutError("benchmark timed out")
            time.sleep(min(0.0005, left))
    proc.wait(timeout=max(0, deadline - time.perf_counter()))
    end = time.perf_counter()
    try:
        return end, windows_peak(proc) if os.name == "nt" else None
    except (AttributeError, OSError):
        return end, None


def measure(command, compiler, data, expected, timeout):
    with workspace() as wd, tempfile.TemporaryFile(dir=wd) as inp, tempfile.TemporaryFile(dir=wd) as out:
        inp.write(data)
        inp.seek(0)
        env = child_env(wd, compiler)
        start = time.perf_counter()
        with subprocess.Popen(command, cwd=wd, env=env, stdin=inp, stdout=out,
                              stderr=subprocess.DEVNULL) as proc:
            try:
                end, peak = finish(proc, start + timeout)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    proc.wait()
            if end - start > timeout:
                raise TimeoutError("benchmark timed out")
            if proc.returncode:
                raise ValueError(f"benchmark exit {proc.returncode}")
        out.seek(0)
        output = out.read((8 << 20) + 1)
        if len(output) > 8 << 20 or output.decode().split() != expected:
            raise ValueError("benchmark answer changed")
        return {"ms": round((end - start) * 1000, 4), "peak_bytes": peak}


def workloads(plan, suite):
    oracle = load_oracle(Path(plan["case"]) / "oracle.py")
    cases = {}
    pins = []
    for name in ("stress", "mixed"):
        generate = getattr(oracle, name + "_case", None)
        if generate:
            data, answer = generate()
            raw, want = data.encode(), tokens(answer)
            # Same commitment as Suite.observe. Large cases form the end of the working set.
            pins.append(digest((name + ":" + digest(raw) + ":" + digest(" ".join(want).encode())).encode()))
            cases[name] = (raw, want)
    if not cases or suite["work"][-len(pins):] != pins:
        raise ValueError("large workload or reference answer changed")
    return cases


def benchmark(root, plan, suite, rows):
    cases = workloads(plan, suite)
    settings = suite["settings"]
    commands = {}
    with ExitStack() as stack:
        for slot, row in rows.items():
            if row["status"] != "pass":
                continue
            args = SimpleNamespace(source=root / "answers" / (slot + "." + plan["language"]),
                                   sha256=row["sha256"], cxx=plan["cxx"], suite=True,
                                   member=None, block=None, lines=None, lang=None,
                                   build_timeout=settings["build_timeout"])
            info = {}
            try:
                cmd = build(args, stack.enter_context(workspace()), info)
                if info["candidate"].get("compiler_sha256") != suite["compiler_sha256"]:
                    raise ValueError("compiler changed")
                commands[slot] = cmd
                row["measurements"] = {k: [] for k in cases}
            except (ValueError, OSError, SyntaxError) as exc:
                row.update(status="measurement_failed", error=str(exc)[:240])
        slots = list(commands)
        if not slots:
            return
        # First pass warms filesystem caches. Run sequentially and rotate the starting slot.
        for trial in range(-1, plan["trials"]):
            for i, (name, case) in enumerate(cases.items()):
                start = (trial + i) % len(slots)
                for slot in slots[start:] + slots[:start]:
                    row = rows[slot]
                    if row["status"] != "pass":
                        continue
                    try:
                        sample = measure(*commands[slot], *case, settings["timeout"])
                        if trial >= 0:
                            row["measurements"][name].append(sample)
                    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                        row.update(status="measurement_failed", error=str(exc)[:240])
    for row in rows.values():
        if row["status"] != "pass":
            continue
        medians = {}
        peaks = []
        for key, samples in row["measurements"].items():
            if len(samples) != plan["trials"]:
                raise ValueError("incomplete benchmark")
            medians[key] = statistics.median(s["ms"] for s in samples)
            peaks.extend(s["peak_bytes"] for s in samples)
        row.update(median_ms=medians, time_ms=round(sum(medians.values()), 4),
                   peak_bytes=max(peaks) if all(peaks) else None)


def rank(rows):
    passed = [s for s, row in rows.items() if row["status"] == "pass"]
    times = sorted(passed, key=lambda s: rows[s]["time_ms"])
    has_memory = bool(passed) and all(rows[s]["peak_bytes"] is not None for s in passed)
    memory = sorted(passed, key=lambda s: rows[s]["peak_bytes"]) if has_memory else []
    for metric, order in (("time", times), ("memory", memory)):
        field = "time_ms" if metric == "time" else "peak_bytes"
        for slot in order:
            rows[slot][metric + "_rank"] = 1 + sum(rows[s][field] < rows[slot][field] for s in order)

    def dominates(x, y):
        return (x["time_ms"] <= y["time_ms"] and x["peak_bytes"] <= y["peak_bytes"]
                and (x["time_ms"] < y["time_ms"] or x["peak_bytes"] < y["peak_bytes"]))

    frontier = [s for s in times if not any(dominates(rows[t], rows[s]) for t in times)] if has_memory else []
    return dict(status="awaiting_decision" if times else "no_eligible_candidate",
                verified=[s for s, r in rows.items() if r.get("holdout")], time_order=times,
                memory_order=memory, pareto=frontier, memory_available=has_memory, applied=False)
