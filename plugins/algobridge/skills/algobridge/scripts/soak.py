"""Repeat the full AlgoBridge CLI regression suite in one bounded, monitored process."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gc
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
import tracemalloc

import history
import selftest
from ab_runtime import digest, read_json


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def handles():
    if os.name == "nt":
        import ctypes
        count = ctypes.c_ulong()
        dll = ctypes.windll.kernel32
        # The pseudo handle is pointer-sized, including on 64-bit Windows.
        dll.GetCurrentProcess.restype = ctypes.c_void_p
        dll.GetProcessHandleCount.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        if dll.GetProcessHandleCount(dll.GetCurrentProcess(), ctypes.byref(count)):
            return count.value
    if Path("/proc/self/fd").is_dir():
        return len(os.listdir("/proc/self/fd"))
    return None


def inventory():
    scripts = Path(__file__).resolve().parent
    paths = [*scripts.glob("*.py"), scripts.parent/"assets/report.html.in"]
    return {p.name: digest(p.read_bytes()) for p in sorted(paths)}


def cycle():
    counts = Counter()
    with tempfile.TemporaryDirectory(prefix="ab-soak-") as td:
        root = Path(td).resolve()
        selftest.smoke(root, counts)
        for level in (1, 2):
            session = root/f"private-{level}"
            state = read_json(session/"state.json")
            assert state["status"] == "restored"
            assert state["restored_sha256"] == state["original"]
            assert (session/"project/engine.py").read_bytes() == (session/"base/engine.py").read_bytes()
        rows, _ = history.read_chain(root/"journal interruption/history.jsonl", True, None)
        assert len(rows) == 3
    assert not root.exists(), "cycle workspace still exists"
    return dict(counts)


def monitor(args, output):
    def emit(**record):
        record["utc"] = now()
        output.write(history.canonical(record)+b"\n")
        output.flush()
        os.fsync(output.fileno())
        print(json.dumps(record, ensure_ascii=False), flush=True)

    baseline = inventory()
    emit(event="start", python=platform.python_version(), platform=sys.platform,
         target_seconds=args.seconds, max_cycles=args.max_cycles, files=baseline)
    tracemalloc.start()
    start = time.monotonic()
    prior = None
    total = 0
    try:
        for index in range(1, args.max_cycles+1):
            before = time.monotonic()
            counts = cycle()
            if prior is not None and counts != prior:
                raise RuntimeError("unexpected CLI call counts")
            prior = counts
            current = inventory()
            if current != baseline:
                raise RuntimeError("test inputs changed during run")
            total += sum(v for k,v in counts.items() if k.endswith(".py"))
            gc.collect()
            elapsed = time.monotonic()-start
            emit(event="cycle", cycle=index, elapsed_s=round(elapsed,3),
                 seconds=round(time.monotonic()-before,3), calls=counts, handles=handles(),
                 parent_traced_bytes=tracemalloc.get_traced_memory()[0], cleaned=True)
            if elapsed >= args.seconds:
                break
        if elapsed < args.seconds:
            raise RuntimeError("cycle cap reached before duration target")
        emit(event="passed", cycles=index, cli_calls=total, elapsed_s=round(elapsed,3))
    except BaseException as exc:
        emit(event="failed", cycle=index, elapsed_s=round(time.monotonic()-start,3),
             error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        tracemalloc.stop()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seconds", required=True, type=int, help="minimum duration, finish the current cycle")
    cli.add_argument("--max-cycles", required=True, type=int)
    cli.add_argument("--out", type=Path, required=True, help="new local JSONL log")
    cli.add_argument("--run", action="store_true")
    args = cli.parse_args()
    if not __debug__ or args.seconds <= 0 or args.max_cycles <= 0:
        cli.error("use positive limits and enable assertions")
    if not args.run:
        print(json.dumps(dict(status="preview", seconds=args.seconds, max_cycles=args.max_cycles,
                              out=str(args.out))))
        return
    with args.out.open("xb") as output:
        monitor(args, output)


if __name__ == "__main__":
    main()
