"""Local process and evidence utilities shared by the AlgoBridge commands."""
import json
import math
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path


def digest(data):
    return sha256(data).hexdigest()


def read_json(path):
    return parse_json(path.read_text(encoding="utf-8-sig"))


def parse_json(text):
    def invalid(v):
        raise ValueError(f"invalid JSON number {v}")

    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError(f"duplicate JSON field {k}")
            result[k] = v
        return result

    return json.loads(text, parse_constant=invalid, object_pairs_hook=unique)


def positive(value, key):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{key} must be positive and finite")
    return value


@contextmanager
def workspace():
    tmp = tempfile.TemporaryDirectory(prefix="algobridge-")
    root = Path(tmp.name)
    try:
        yield root
    finally:
        tmp.cleanup()
        if root.exists():
            raise RuntimeError(f"temporary directory still exists: {root}")


def child_env(folder, compiler=None):
    env = os.environ.copy()
    for key in ("TMP", "TEMP", "TMPDIR", "APPDATA", "LOCALAPPDATA",
                "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HOME"):
        target = folder / key
        target.mkdir(exist_ok=True)
        env[key] = str(target)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    if compiler:
        env["PATH"] = str(Path(compiler).parent) + os.pathsep + env.get("PATH", "")
    return env


def run(argv, cwd, env, data, timeout, label, limit=8 << 20):
    """Run reviewed code. A private directory and a timeout are not a sandbox."""
    positive(timeout, "timeout")
    with tempfile.TemporaryFile(dir=env["TMP"]) as inp, \
            tempfile.TemporaryFile(dir=env["TMP"]) as out, \
            tempfile.TemporaryFile(dir=env["TMP"]) as err:
        inp.write(data)
        inp.seek(0)
        started = time.perf_counter()
        try:
            proc = subprocess.run(argv, cwd=cwd, env=env, stdin=inp,
                                  stdout=out, stderr=err, timeout=timeout, shell=False)
        except subprocess.TimeoutExpired:
            raise ValueError(f"{label} timed out after {timeout}s") from None
        elapsed = (time.perf_counter() - started) * 1000
        err.seek(0)
        out.seek(0)
        diagnostic = err.read(1600).decode("utf-8", "replace").strip()
        if proc.returncode:
            tail = diagnostic or out.read(512).decode("utf-8", "replace")
            raise ValueError(f"{label} exit={proc.returncode} {tail}")
        output = out.read(limit + 1)
        if len(output) > limit:
            raise ValueError(f"{label} output exceeds {limit} bytes")
        return output, elapsed, diagnostic
