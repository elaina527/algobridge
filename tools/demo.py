"""Run a trusted, synthetic example. Use only the bundled solution and oracle."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/algobridge/skills/algobridge"


def demo(skill=SKILL):
    example = ROOT / "examples/overlap"
    bridge = skill / "scripts/bridge.py"
    with tempfile.TemporaryDirectory(prefix="overlap test ") as tmp:
        folder = Path(tmp)

        def call(*args):
            result = subprocess.run([sys.executable, "-X", "utf8", "-B", bridge, *args],
                                    cwd=folder, capture_output=True, timeout=90)
            if result.returncode:
                raise RuntimeError((result.stderr or result.stdout).decode("utf-8", "replace"))
            return json.loads(result.stdout)

        case = folder / "工位"
        call("new", case)
        for name in ("statement.md", "oracle.py"):
            (case / name).write_bytes((example / name).read_bytes())
        frozen = call("verify", case, "--freeze", "suite.json", "--rounds", "24",
                      "--seed", "173", "--holdout")
        package = call("pack", case, "--out", "problem.zip")
        with zipfile.ZipFile(folder / "problem.zip") as archive:
            expected = {"statement.md": (example / "statement.md").read_text(encoding="utf-8").encode(),
                        "solve.md": (skill / "assets/solve.md.in").read_bytes()}
            if sorted(archive.namelist()) != sorted(expected) or any(
                    archive.read(k) != v for k, v in expected.items()):
                raise ValueError("unexpected public handoff contents")
        solution = example / "solution.py"
        review = call("inspect", solution)
        result = call("verify", case, solution, "--sha256", review["sha256"],
                      "--statement-sha256", package["statement_sha256"], "--suite", "suite.json",
                      "--holdout")
        if (result["status"] != "pass" or result["stage"] != "acceptance"
                or result["suite_sha256"] != frozen["suite_sha256"]
                or result["passed"] != {"samples": 2, "edges": 3, "random": 24}
                or result["holdout_count"] != 3):
            raise ValueError("unexpected acceptance result")
        print(json.dumps(dict(status="pass", public=package["members"],
                              **result["passed"], holdout=result["holdout_count"])), flush=True)


if __name__ == "__main__":
    demo()
