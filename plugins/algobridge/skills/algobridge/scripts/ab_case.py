"""ACM statements, minimal handoffs and source-only import."""
import io
import re
import shutil
import zipfile
from pathlib import Path

from ab_runtime import digest

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FENCE = re.compile(r"(?ms)^```([^\n]*)\n(.*?)^```[ \t]*$")
HEADER = re.compile(r"(?im)^#{2,4}\s+(?:样例|Sample|Example)[ \t]*(\d+)[^\n]*$")
LANGUAGE = {"cpp": "cpp", "c++": "cpp", "c++17": "cpp", "cpp17": "cpp", "cc": "cpp",
            "cxx": "cpp", "py": "py", "python": "py", "python3": "py"}
MAX_CODE = 4 << 20


def scaffold(folder):
    folder.mkdir(parents=True, exist_ok=False)
    for name in ("statement.md", "private.md", "oracle.py"):
        shutil.copyfile(ASSETS / (name + ".in"), folder / name)
    return {"case": str(folder), "next": "Complete the model, examples and private checker before packing."}


def samples(path):
    text = path.read_text(encoding="utf-8-sig")
    if re.search(r"\[\[AB_[A-Z_]+\]\]", text):
        raise ValueError("fill in the statement template before use")
    headers = list(HEADER.finditer(text))
    if not headers:
        raise ValueError("expected sample headings such as ## 样例 1 or ## Sample 1")
    result = []
    for i, match in enumerate(headers, 1):
        stop = headers[i].start() if i < len(headers) else len(text)
        section = text[match.end():stop]
        blocks = FENCE.findall(section)
        if int(match[1]) != i or len(blocks) != 2 or not blocks[1][1].strip():
            raise ValueError(f"sample {i} needs a sequential heading and two fenced blocks (input, output)")
        result.append((blocks[0][1], blocks[1][1]))
    return text, result


def pack(statement, out):
    text, cases = samples(statement)
    # A conservative local hint, not a substitute for reading the public text.
    pattern = (r"(?i)(?:\b[a-z]:[\\/]|/(?:home|users|mnt|tmp)/|\bfile:/|"
               r"\b(?:res|user|https?)://|<!--|BEGIN [A-Z ]*PRIVATE KEY|\bsk-[A-Za-z0-9_-]{16,})")
    for line_no, line in enumerate(text.splitlines(), 1):
        if re.search(pattern, line):
            raise ValueError(f"review possible local path, URL, hidden note or key on line {line_no}")
    entries = {"statement.md": text.encode("utf-8"),
               "solve.md": (ASSETS / "solve.md.in").read_bytes()}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    blob = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        if archive.namelist() != list(entries) or any(archive.read(k) != v for k, v in entries.items()):
            raise ValueError("handoff integrity check failed")
    with out.open("xb") as stream:
        stream.write(blob)
    return {"handoff": str(out), "sha256": digest(blob), "members": list(entries),
            "samples": len(cases), "statement_sha256": digest(entries["statement.md"])}


def source(args):
    path = args.source
    name = path.name
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            if not args.member:
                names = [item.filename for item in archive.infolist() if not item.is_dir()]
                raise ValueError(f"select exactly one --member from {names[:30]!r}")
            name = args.member
            entries = [item for item in archive.infolist() if item.filename == name]
            if len(entries) != 1 or entries[0].is_dir() or entries[0].file_size > MAX_CODE:
                raise ValueError("absent, duplicate or oversized source entry")
            # Never extract paths or run helpers from the archive.
            with archive.open(entries[0]) as f:
                raw = f.read(MAX_CODE + 1)
    else:
        if args.member:
            raise ValueError("--member only applies to a ZIP")
        with path.open("rb") as f:
            raw = f.read(MAX_CODE + 1)
    if len(raw) > MAX_CODE or b"\x00" in raw:
        raise ValueError("source must be UTF-8 text up to 4 MiB")
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    ext = Path(name).suffix.lower().lstrip(".")
    if args.block is not None:
        blocks = FENCE.findall(text)
        if not 1 <= args.block <= len(blocks):
            raise ValueError(f"choose a 1-based --block among {len(blocks)} fenced blocks")
        tag, text = blocks[args.block - 1]
        ext = tag.strip().lower()
    elif args.lines:
        if not re.fullmatch(r"\d+:\d+", args.lines):
            raise ValueError("use --lines FIRST:LAST, inclusive")
        first, last = map(int, args.lines.split(":"))
        lines = text.splitlines(keepends=True)
        if not 1 <= first <= last <= len(lines):
            raise ValueError("invalid source line range")
        text = "".join(lines[first-1:last])
    lang = args.lang or LANGUAGE.get(ext)
    if not text.strip() or lang not in ("cpp", "py"):
        raise ValueError("select nonempty C++17 or Python 3 code with --block or --lines and --lang")
    code = text.encode("utf-8")
    info = {"source": name, "language": lang, "sha256": digest(code)}
    return code, info
