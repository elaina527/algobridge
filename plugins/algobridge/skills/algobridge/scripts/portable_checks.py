"""Exercise ZIP checks from an isolated interpreter and reject edited numbers and receipts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from ab_runtime import digest, read_json
import portable


def check(folder):
    directory = folder/"portable checks"
    directory.mkdir()
    measurement = read_json(folder/"triples-8.json")
    for pair in measurement["pairs"]:
        for side in pair:
            side["hash"] = "PRIVATE_OUTCOME_SENTINEL"
            side["unused"] = "PRIVATE_DIAGNOSTIC_SENTINEL"
    src = directory/"recording.json"
    src.write_text(json.dumps(measurement),encoding="utf-8")
    spec = directory/"cases.json"
    spec.write_text(json.dumps({"sample":{"file":src.name,"sha256":digest(src.read_bytes())}}),encoding="utf-8")
    data = portable.build(spec)
    assert data == portable.build(spec)
    assert b"PRIVATE_OUTCOME_SENTINEL" not in data and b"PRIVATE_DIAGNOSTIC_SENTINEL" not in data
    bundle = directory/"portable.zip"
    bundle.write_bytes(data)

    def invoke(path, *args, reject=False):
        p = subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",path,*args],
                           cwd=directory,env=dict(os.environ,PATH=""),capture_output=True,timeout=30)
        if reject:
            assert p.returncode and b"FAIL" in p.stderr, (p.stdout,p.stderr)
        else:
            assert not p.returncode and b"PASS" in p.stdout, (p.stdout,p.stderr)

    reply = directory/"result.json"
    invoke(bundle,"--expect-sha256",digest(data),"--out",reply)
    invoke(bundle,"--compare",reply)
    invoke(bundle,"--out",reply,reject=True)
    invoke(bundle,"--expect-sha256","f"*64,reject=True)
    item = read_json(reply)
    assert item["cases"]["sample"]["verdict"] == "gain" and item["probe"]["intervals"] == 8385
    item["cases"]["sample"]["verdict"] = "loss"
    reply.write_text(json.dumps(item),encoding="utf-8")
    invoke(bundle,"--compare",reply,reject=True)
    other = directory/"edited.zip"
    with zipfile.ZipFile(bundle) as z, zipfile.ZipFile(other,"x") as dest:
        for name in z.namelist():
            blob = z.read(name)
            if name == "data/sample.json":
                blob += b" "
            dest.writestr(name,blob)
    invoke(other,reject=True)
    src.write_bytes(b"changed")
    try:
        portable.build(spec)
    except ValueError as exc:
        assert "SHA-256" in str(exc)
    else:
        raise AssertionError("edited measurement accepted")
