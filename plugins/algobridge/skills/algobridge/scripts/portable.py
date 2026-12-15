"""Prepare a self-contained offline replay ZIP from reviewed, pinned numeric measurements."""
import argparse
from io import BytesIO
from pathlib import Path
import re
import tempfile
import zipfile

from ab_compare import field, fingerprint
from ab_runtime import digest, parse_json, read_json
from offline_verify import canonical, local_probe, replay, verify

HERE = Path(__file__).resolve().parent
CODE = ("ab_compare.py", "ab_stats.py", "ab_runtime.py", "ab_cost.py")
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")


def sanitize(source):
    # Only export numeric indicators, canonical workload fingerprints and comparison rules.
    if "cost_model" in source:
        raise ValueError("review cost assumptions separately, no automatic export")
    if not all(NAME.fullmatch(k) for k in source["metrics"]):
        raise ValueError("review metric names before sharing")
    target = {"metrics":source["metrics"], "invariants":["outcome_sha256"], "pairs":[]}
    if "control" in source:
        ctrl = source["control"]
        target.update(rounds=source["rounds"], control={"primary":ctrl["primary"],
                      "max_rounds":ctrl.get("max_rounds",source["rounds"])})
    for key in ("orders", "min_gain_pct", "max_loss_pct"):
        if key in source:
            target[key] = source[key]
    for pair in source["pairs"]:
        values = []
        for row in pair:
            if not isinstance(row,dict):
                raise ValueError("external measurement references are not permitted")
            clean = {key:field(row,key) for key in source["metrics"]}
            if "outcome_sha256" in clean or any(type(v) not in (float,int) for v in clean.values()):
                raise ValueError("invalid metric")
            clean["outcome_sha256"] = fingerprint(row, source["invariants"])
            values.append(clean)
        target["pairs"].append(values)
    if replay(source) != replay(target):
        raise ValueError("sanitizing changed a verdict or measurement")
    return target


def build(config):
    selected = read_json(config)
    if not selected:
        raise ValueError("select at least one recording")
    files = {name:(HERE/name).read_bytes() for name in CODE}
    files["__main__.py"] = (HERE/"offline_verify.py").read_bytes()
    expected = {}
    for name, spec in sorted(selected.items()):
        if not NAME.fullmatch(name):
            raise ValueError("use a short case identifier")
        raw = (config.parent/spec["file"]).read_bytes()
        if digest(raw) != spec["sha256"]:
            raise ValueError(f"unexpected measurement SHA-256: {name}")
        plan = sanitize(parse_json(raw.decode("utf-8-sig")))
        expected[name] = replay(plan)
        files[f"data/{name}.json"] = canonical(plan)
    manifest = {"version":1, "cases":expected, "probe":local_probe(),
                "files":{name:digest(blob) for name,blob in files.items()}}
    files["manifest.json"] = canonical(manifest)
    buf = BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        for name, blob in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2020,1,1,0,0,0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, blob, compress_type=zipfile.ZIP_STORED)
    return buf.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--out", type=Path, help="write a new ZIP, omit to preview")
    args = parser.parse_args()
    data = build(args.config)
    with tempfile.TemporaryDirectory(prefix="ab-preflight-") as td:
        path = Path(td)/"replay.zip"
        path.write_bytes(data)
        info = verify(path)
    print("cases",len(info["cases"]),"bytes",len(data),"SHA-256",info["bundle_sha256"])
    if args.out:
        with args.out.open("xb") as out:
            out.write(data)


if __name__ == "__main__":
    main()
