"""Entrypoint for a portable replay ZIP. It does not run any benchmark commands."""
import argparse
import json
from pathlib import Path
import platform
import sys
import tempfile
from types import SimpleNamespace
import zipfile

from ab_compare import compare
from ab_runtime import digest, parse_json, read_json


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",",":"), ensure_ascii=False, allow_nan=False).encode()


def summarize(result):
    fields = {k:result.get(k) for k in ("status", "metrics", "min_gain_pct", "guards", "evidence", "costs")}
    fields["observations"] = [dict(values=p["values"], order=p["order"]) for p in result["pairs"]]
    primary = result.get("evidence", {}).get("primary")
    return {"rounds":len(result["pairs"]), "verdict": result.get("evidence",{}).get("verdict","paired_only"),
            "primary":primary, "result_sha256":digest(canonical(fields))}


def replay(plan):
    if not plan.get("pairs") or not all(isinstance(side,dict) for p in plan["pairs"] for side in p):
        raise ValueError("only inline recordings can be replayed")
    with tempfile.TemporaryDirectory(prefix="ab-replay-") as tmp:
        path = Path(tmp)/"measurements.json"
        path.write_bytes(canonical(plan))
        result = {}
        compare(SimpleNamespace(plan=path, run=False, record=None), result)
        return summarize(result)


def local_probe():
    # Recompute a deterministic independent answer on the receiving runtime.
    # Check every interval including empty ones and negative, large totals.
    inputs = [((i*7919 + 29) % 997 - 498)*1000000 for i in range(128)]
    prefix = [0]
    for x in inputs:
        prefix.append(prefix[-1]+x)
    answers = []
    for l in range(len(prefix)):
        for r in range(l,len(prefix)):
            answer = prefix[r]-prefix[l]
            if answer != sum(inputs[l:r]):
                raise ValueError("local range-sum probe disagrees")
            answers.append(answer)
    return {"intervals":len(answers), "answer_sha256":digest(canonical(answers))}


def verify(bundle, expected=None, receipt=None):
    key = digest(bundle.read_bytes())
    if expected and key != expected:
        raise ValueError("unexpected bundle SHA-256")
    with zipfile.ZipFile(bundle) as z:
        manifest = parse_json(z.read("manifest.json").decode())
        if manifest["version"] != 1 or not manifest["cases"]:
            raise ValueError("invalid manifest")
        entries = manifest["files"]
        if len(set(z.namelist())) != len(z.namelist()) or set(z.namelist()) != {*entries,"manifest.json"}:
            raise ValueError("bundle file set differs")
        for path, sha in entries.items():
            if digest(z.read(path)) != sha:
                raise ValueError(f"modified file: {path}")
        results = {}
        for name, goal in manifest["cases"].items():
            actual = replay(parse_json(z.read("data/"+name+".json").decode()))
            if canonical(actual) != canonical(goal):
                raise ValueError(f"replay differs: {name}")
            results[name] = actual
    probe = local_probe()
    if probe != manifest["probe"]:
        raise ValueError("probe output differs")
    record = {"version":1, "bundle_sha256":key, "status":"pass", "cases":results, "probe":probe,
              "environment":{"system": sys.platform, "implementation": sys.implementation.name,
                             "python":platform.python_version(), "bits":64 if sys.maxsize > 2**32 else 32}}
    if receipt:
        other = read_json(receipt)
        if any(canonical(other[k]) != canonical(record[k]) for k in record if k != "environment"):
            raise ValueError("receipt differs from verified bundle results")
        print("Matching receipt from", json.dumps(other["environment"], ensure_ascii=True))
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new local result receipt")
    parser.add_argument("--compare", type=Path, help="check another receipt for the same bundle")
    parser.add_argument("--expect-sha256", help="digest saved outside the ZIP")
    args = parser.parse_args()
    try:
        if sys.version_info < (3,9):
            raise ValueError("Python 3.9+ required")
        record = verify(Path(sys.argv[0]).resolve(strict=True), args.expect_sha256, args.compare)
        if args.out:
            with args.out.open("x", encoding="utf-8", newline="\n") as dest:
                json.dump(record,dest,ensure_ascii=True,indent=2)
                dest.write("\n")
        print("PASS",len(record["cases"]),"replays,",record["probe"]["intervals"],"local intervals,",
              "bundle",record["bundle_sha256"])
        return 0
    except Exception as exc:
        print("FAIL",type(exc).__name__,str(exc),file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
