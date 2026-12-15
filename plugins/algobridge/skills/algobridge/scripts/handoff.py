"""Export or verify a private, offline source experiment. Never run the recorded commands."""
import argparse
import json
from pathlib import Path
import re
import tempfile

import history
import report
from ab_runtime import digest, read_json


def inspect(root, expected_head=None, expected_sha=None, compact=False):
    log = root / "history.jsonl"
    state = root / "state.json"
    if log.resolve() != log or state.resolve() != state:
        raise ValueError("unexpected session path")
    key = digest(state.read_bytes())
    if expected_sha and key != expected_sha:
        raise ValueError("unexpected state SHA-256")
    rows, head = history.read_chain(log, True, expected_head)
    names = {"state.json", "history.jsonl"}
    replayed = 0
    for row in rows:
        path = row["report"]["path"]
        if not re.fullmatch(r"([0-9]{3,}|confirm)/report\.json", path):
            raise ValueError("expected a source experiment report")
        prefix = path.split("/")[0] + "/"
        required = {"baseline.json", "manifest.json", prefix+"candidate", prefix+"plan.json"}
        if prefix != "confirm/":
            required.add(prefix+"change.diff")
        data = read_json(root/path)
        if data["action"] != "compare" or data["phase"] != ("confirm" if prefix == "confirm/" else "trial"):
            raise ValueError("unexpected source trial")
        if "recording" in data:
            required.add(prefix+"measurements.json")
            replayed += 1
        files = {root/item["path"]: item["sha256"] for item in row["artifacts"]}
        if {item["path"] for item in row["artifacts"]} != required:
            raise ValueError("unexpected set of source attachments")
        summary = history.summary(root/path, files, row["decision"] == "keep")
        if history.canonical(summary) != history.canonical(row["summary"]):
            raise ValueError("journal summary differs from replay")
        names.update(required)
        names.add(path)
    report.source_header(root, rows)
    if key != digest(state.read_bytes()):
        raise ValueError("session changed during verification")
    if compact:
        paths = {root/name for name in names}
        paths |= {path.parent for path in paths if path.parent != root}
        if any(p.is_symlink() or p.resolve() != p or p not in paths for p in root.rglob("*")):
            raise ValueError("unexpected file in compact handoff")
    return {"status": "checked", "head": head, "state_sha256": key, "entries": len(rows),
            "replayed": replayed, "files": len(names)}, names


def export(root, dest, expected_head):
    if dest.exists() or dest.is_symlink() or root in dest.resolve().parents:
        raise ValueError("choose a new output directory outside the session")
    info, names = inspect(root, expected_head)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        stage = Path(td).resolve() / "evidence"
        for name in sorted(names):
            copy = stage/name
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes((root/name).read_bytes())
        inspect(stage, info["head"], info["state_sha256"], compact=True)
        stage.rename(dest)
    return dict(info, status="exported", folder=str(dest))


def compare_inputs(root, project, plan):
    """Compare only explicitly supplied local inputs, without following recorded tool paths."""
    manifest = read_json(root/"manifest.json")
    spec = manifest["plan"]
    changes = []
    if plan and history.canonical(read_json(plan)) != history.canonical(spec):
        changes.append({"source": "plan", "path": plan.name})
    for group, folder in (("files", project), ("harness", plan.resolve().parent if plan else None)):
        if folder is None:
            continue
        base = folder.resolve(strict=True)
        if not base.is_dir():
            raise ValueError("expected a directory for input comparison")
        for item in spec[group]:
            name = Path(item)
            if name.anchor or ".." in name.parts or name == Path("."):
                raise ValueError("invalid source input path")
            path = (base / name).resolve()
            if base not in path.parents:
                raise ValueError("input outside requested directory")
            expected = manifest["files"][name.as_posix()]
            actual = digest(path.read_bytes()) if path.is_file() else None
            if expected != actual:
                changes.append({"source": group, "path": item, "expected": expected, "actual": actual})
    return changes


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    save = commands.add_parser("export", help="copy only verified evidence to a new local directory")
    save.add_argument("--out", required=True, type=Path)
    check = commands.add_parser("check", help="verify a compact copy and replay all complete measurements")
    check.add_argument("--expect-sha256", help="state SHA-256 saved separately at export")
    check.add_argument("--project", type=Path, help="also compare current project files to the snapshot")
    check.add_argument("--plan", type=Path, help="also compare a local plan and its harness files")
    for command in (save, check):
        command.add_argument("folder", type=Path)
        command.add_argument("--expect-head")
    args = cli.parse_args()
    try:
        root = args.folder.resolve(strict=True)
        if args.action == "export":
            result = export(root, args.out.absolute(), args.expect_head)
        else:
            result, _ = inspect(root, args.expect_head, args.expect_sha256, compact=True)
            if args.project or args.plan:
                result["changes"] = compare_inputs(root, args.project, args.plan)
                if result["changes"]:
                    result.update(status="input_drift", error="archive verified but current inputs differ")
    except Exception as exc:
        result = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, ensure_ascii=False))
    return int("error" in result)


if __name__ == "__main__":
    raise SystemExit(main())
