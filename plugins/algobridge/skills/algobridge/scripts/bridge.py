#!/usr/bin/env python3
"""Local AlgoBridge CLI. Python 3.9+, standard library only."""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from ab_case import pack, scaffold, source
from ab_compare import compare
from ab_suite import results
from ab_verify import verify


def select(parser, required=True):
    parser.add_argument("source", type=Path, **({} if required else {"nargs": "?"}),
                        help="reviewed source file, text or ZIP")
    parser.add_argument("--member", help="exact ZIP member name, never extracted")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--block", type=int, help="Markdown code block, starting at 1")
    group.add_argument("--lines", help="inclusive FIRST:LAST line numbers")
    parser.add_argument("--lang", choices=["cpp", "py"], help="language override")


def options():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    new = subs.add_parser("new", help="create a new private case folder")
    new.add_argument("case", type=Path)
    bundle = subs.add_parser("pack", help="package only the public statement and solver brief")
    bundle.add_argument("case", type=Path)
    bundle.add_argument("--statement", type=Path, default=Path("statement.md"))
    bundle.add_argument("--out", required=True, type=Path, help="new ZIP path")
    review = subs.add_parser("inspect", help="print source text and fingerprint without executing it")
    select(review)
    test = subs.add_parser("verify", help="check a local oracle or verify a reviewed candidate")
    test.add_argument("case", type=Path)
    select(test, required=False)
    test.add_argument("--statement", type=Path, default=Path("statement.md"))
    test.add_argument("--checker", type=Path, default=Path("oracle.py"))
    test.add_argument("--statement-sha256", help="pin the statement to statement_sha256 from pack")
    test.add_argument("--sha256", help="pin normalized source to the inspected digest")
    test.add_argument("--cxx", help="compiler executable, defaults to CXX or g++")
    test.add_argument("--build-timeout", type=float, help="compiler timeout, default 60s")
    test.add_argument("--timeout", type=float, help="seconds per candidate process, default 8")
    test.add_argument("--seed", type=int, help="first seed, default 20991")
    test.add_argument("--rounds", type=int, help="number of consecutive random seeds, default 100")
    test.add_argument("--real", action="store_true", default=None, help="replay private fixtures from real_cases()")
    test.add_argument("--large", action="store_true", default=None, help="include available stress and mixed cases")
    test.add_argument("--trials", type=int, help="processes per large case, default 1")
    suite = test.add_mutually_exclusive_group()
    suite.add_argument("--freeze", type=Path, help="write a new private suite of test fingerprints without a candidate")
    suite.add_argument("--suite", type=Path, help="verify a reviewed candidate against a frozen local suite")
    test.add_argument("--holdout", action="store_true", help="include holdout_cases() for freezing or final acceptance")
    bench = subs.add_parser("compare", help="check recorded pairs or run a reviewed local plan")
    bench.add_argument("plan", type=Path)
    bench.add_argument("--run", action="store_true", help="run reviewed commands, repeating baseline for controlled plans")
    bench.add_argument("--record", type=Path, help="with --run, save raw result pairs for offline comparison")
    summary = subs.add_parser("results", help="summarize same-stage candidate reports without running code")
    summary.add_argument("suite", type=Path, help="original frozen suite")
    summary.add_argument("reports", type=Path, nargs="+", help="local verify --out reports")
    for parser in (test, bench, summary):
        parser.add_argument("--out", type=Path, help="optional new JSON report, including on failure")
    return cli.parse_args()


def main():
    args = options()
    report = {"action": args.action}
    dest = args.out if args.action in ("verify", "compare", "results") else None
    try:
        extra = getattr(args, "record", None) or getattr(args, "freeze", None)
        if dest and extra and dest.resolve() == extra.resolve():
            dest = None
            raise ValueError("--out and --record/--freeze must be different files")
        if dest and (dest.exists() or not dest.parent.is_dir()):
            raise ValueError(f"choose a new report path in an existing folder: {dest}")
        if args.action == "new":
            report.update(scaffold(args.case))
        elif args.action == "pack":
            report.update(pack(args.case / args.statement, args.out))
        elif args.action == "inspect":
            code, info = source(args)
            report.update(info, code=code.decode("utf-8"))
        elif args.action == "verify":
            verify(args, report)
        elif args.action == "compare":
            compare(args, report)
        elif args.action == "results":
            results(args, report)
    except Exception as err:
        report.update(status="failed", error=f"{type(err).__name__}: {err}")
    message = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
    if dest and not dest.exists() and dest.parent.is_dir():
        with dest.open("x", encoding="utf-8") as stream:
            stream.write(message + "\n")
    print(message)
    return int(report.get("status") == "failed")


if __name__ == "__main__":
    sys.exit(main())
