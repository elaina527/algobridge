"""Validate the public tree and optionally build a reproducible source ZIP."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "plugins/algobridge"
SKILL = PLUGIN + "/skills/algobridge"
MARKET = ".agents/plugins/marketplace.json"
SKILL_FILES = {
    "SKILL.md", "SKILL.en.md", "agents/openai.yaml",
    *("assets/" + f + ".in" for f in ("oracle.py", "private.md", "report.html",
                                       "solve.md", "statement.md")),
    *("assets/" + f + ".en.md.in" for f in ("private", "solve", "statement")),
    *("references/" + f + suffix for f in ("arena", "commands", "experiments", "history",
                                           "search", "settings", "source", "validation")
      for suffix in (".md", ".en.md")),
    *("scripts/" + f + ".py" for f in """
        ab_bench ab_case ab_compare ab_cost ab_lock ab_runtime ab_session ab_solvers ab_stats ab_suite ab_tools
        ab_reassessment ab_settings arena arena_checks
        ab_verify bridge evolve handoff history offline_verify portable portable_checks
        report search_checks selftest soak source_checks tune
    """.split()),
}
FILES = {
    ".gitattributes", ".gitignore", ".github/workflows/test.yml", MARKET,
    "README.md", "README.en.md", "CHANGELOG.md", "CHANGELOG.en.md", "LICENSE",
    "CONTRIBUTING.md", "CONTRIBUTING.en.md", "SECURITY.md", "SECURITY.en.md",
    "examples/overlap/oracle.py", "examples/overlap/solution.py", "examples/overlap/statement.md",
    "examples/overlap/statement.en.md",
    "tools/demo.py", "tools/plugin_smoke.py", "tools/release.py", PLUGIN + "/plugin.json",
    PLUGIN + "/LICENSE",
    PLUGIN + "/skills/settings/SKILL.md", PLUGIN + "/skills/settings/SKILL.en.md",
    PLUGIN + "/skills/settings/agents/openai.yaml",
    *(SKILL + "/" + f for f in SKILL_FILES),
}


def validate():
    actual = {p.relative_to(ROOT).as_posix() for top in ROOT.iterdir()
              if top.name not in (".git", "dist", ".venv")
              for p in ([top] if not top.is_dir() else top.rglob("*"))
              if not (p.is_dir() or ("__pycache__" in p.parts and p.suffix == ".pyc"))}
    if actual != FILES:
        raise ValueError(f"unexpected: {sorted(actual - FILES)}, missing: {sorted(FILES - actual)}")
    files = {}
    for name in sorted(FILES):
        file = ROOT / name
        if file.resolve() != file or not file.is_file():
            raise ValueError(f"expected a regular file: {name}")
        data = file.read_bytes()
        text = data.decode("utf-8")
        if "\x00" in text or "\r" in text or text.startswith("\ufeff"):
            raise ValueError(f"expected UTF-8 without BOM, LF only: {name}")
        if re.search(r"(?i)(?:[a-z]:[\\/]users[\\/]|/(?:users|home)/[^/\s]+/|"
                     r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[a-z0-9_-]{24,})", text):
            raise ValueError(f"review possible private material in {name}")
        if name.endswith((".py", ".py.in")):
            compile(text, name, "exec")
        if name.endswith(".md"):
            for link in re.findall(r"\]\(([^()\n]+)\)", text):
                dest = link.split("#")[0]
                if dest and not dest.startswith("https://"):
                    target = (file.parent / dest).resolve().relative_to(ROOT).as_posix()
                    if target not in FILES:
                        raise ValueError(f"unbundled link in {name}: {link}")
        files[name] = data
    manifest = json.loads(files[PLUGIN + "/plugin.json"])
    version = manifest["version"]
    marketplace = json.loads(files[MARKET])
    plugin, = marketplace["plugins"]
    if (manifest["name"] != "algobridge" or manifest["license"] != "MIT"
            or not re.fullmatch(r"\d+\.\d+\.\d+", version)
            or marketplace["name"] != "algobridge-community" or plugin["name"] != manifest["name"]
            or plugin["source"] != {"source": "local", "path": "./" + PLUGIN}
            or not files[SKILL + "/SKILL.md"].startswith(b"---\nname: algobridge\n")
            or not files[PLUGIN + "/skills/settings/SKILL.md"].startswith(b"---\nname: settings\n")
            or not files["LICENSE"].startswith(b"MIT License\n")
            or files["LICENSE"] != files[PLUGIN + "/LICENSE"]
            or ("## " + version + " ").encode() not in files["CHANGELOG.md"]):
        raise ValueError("inconsistent plugin metadata")
    return version, files


def build(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in sorted(files.items()):
            # Fixed date, permissions and uncompressed storage, independent of zlib.
            info = zipfile.ZipInfo("algobridge/" + name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(out) as archive:
        if archive.testzip() or archive.namelist() != ["algobridge/" + n for n in sorted(files)]:
            raise ValueError("archive check failed")
    return out.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write ZIP and SHA-256 to this directory")
    args = parser.parse_args()
    version, files = validate()
    data = build(files)
    digest = hashlib.sha256(data).hexdigest()
    print(f"AlgoBridge {version} | {len(files)} files | SHA-256 {digest}")
    if args.out:
        args.out.mkdir(exist_ok=True, parents=True)
        path = args.out / f"algobridge-{version}.zip"
        for dest, blob in [(path, data), (path.with_suffix(".zip.sha256"),
                                          f"{digest}  {path.name}\n".encode())]:
            if dest.exists():
                if dest.read_bytes() != blob:
                    raise FileExistsError(f"choose a new output directory: {dest}")
            else:
                with dest.open("xb") as f:
                    f.write(blob)
        print(path.resolve())


if __name__ == "__main__":
    main()
