"""Independent proposals, reviewed verification, resource ranking and a recorded choice."""
import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True
from ab_case import ASSETS, pack
from ab_runtime import digest, parse_json, read_json
import ab_reassessment
import ab_settings
import history
from ab_solvers import SLOTS, dispatch, prompt, save
from ab_suite import compiler_path, identity

BRIDGE = Path(__file__).resolve().with_name("bridge.py")

AUDIENCES = {
    "expert": "按 Codeforces 3000+ 选手的推理能力构思。可期待求解者自行发现隐藏结构、组合算法并证明复杂度。",
    "standard": "以清晰、易证明和易实现为先。优先选能完整复现瓶颈的最小问题，保留所有影响正确性和成本的规则。",
}


def solver_plan(args):
    """Resolve the same one-off choices for the author, preview and dispatch."""
    config = ab_settings.effective(args.count, args.model, args.mode)
    mode = config["mode"]
    action = {"auto": "review_and_run", "confirm": "ask_user", "manual": "handoff"}[mode]
    return dict(solver_mode=mode, next_action=action, model=config["model"],
                planned=0 if mode == "manual" else config["count"])


def brief(args):
    """Read-only guidance for the problem setter. Keep it out of the public package."""
    if args.history is not None:
        review = history.check_journal(args.history, args.expect_head, args.signal)["independent_review"]
    elif args.expect_head is not None:
        raise ValueError("--expect-head requires --history")
    else:
        review = ab_reassessment.assess(args.gains_pct or [], args.signal)
    return dict(
        audience="problem_setter_only", level=args.level, assumption=AUDIENCES[args.level],
        **solver_plan(args), calls=0,
        independent_review=review,
        scope="仅为出题假设，不代表模型实测分数或题目目标难度。独立会话只能读公开文本，不能编译或运行测试。",
        questions=[
            "朴素方案在典型负载和峰值下各做多少工作？要改善哪项指标？",
            "哪些简化会抹掉瓶颈？哪些顺序、状态和输出必须保留，哪些实现细节可以放开？",
            "用什么合法负载区分解法？计入预处理、维护、查询和内存，分开记录真实规模与放大压力。"
        ])


def write(path, data):
    with path.open("xb") as f:
        f.write((json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def bridge(*args):
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", BRIDGE, *args],
                          capture_output=True)
    if not proc.stdout:
        raise RuntimeError("verifier did not produce a report")
    result = parse_json(proc.stdout.decode())
    if proc.returncode and result.get("status") != "failed":
        raise RuntimeError("verifier stopped unexpectedly")
    return result


def prepare(args):
    case, root = args.case.resolve(strict=True), args.out
    if args.lang == "py" and args.cxx:
        raise ValueError("--cxx only applies to C++")
    if args.rounds < 1 or not 3 <= args.trials <= 100:
        raise ValueError("use positive rounds and 3..100 benchmark trials")
    cxx = str(compiler_path(args.cxx)) if args.lang == "cpp" else None
    root.mkdir()
    package = pack(case / "statement.md", root / "public.zip")
    report = bridge("verify", case, "--freeze", root / "suite.json", "--large", "--holdout",
                    "--rounds", str(args.rounds), "--timeout", str(args.timeout),
                    "--statement-sha256", package["statement_sha256"],
                    *(["--real"] if args.real else []), *(["--cxx", cxx] if cxx else []))
    if report.get("status") != "pass":
        raise ValueError(report.get("error", "freeze failed"))
    plan = dict(format="algobridge-arena-v1", case=str(case), language=args.lang, cxx=cxx,
                package_sha256=package["sha256"], suite_sha256=report["suite_sha256"],
                statement_sha256=report["statement_sha256"], trials=args.trials)
    write(root / "plan.json", plan)
    return dict(plan, status="prepared", holdout=report["holdout_count"],
                workloads=list(report["large"]), network=False)


def load_plan(root):
    plan = read_json(root / "plan.json")
    if plan["format"] != "algobridge-arena-v1" or plan["language"] not in ("cpp", "py"):
        raise ValueError("unknown arena or language")
    case = Path(plan["case"])
    raw = (root / "suite.json").read_bytes()
    if digest(raw) != plan["suite_sha256"]:
        raise ValueError("suite changed")
    suite = parse_json(raw.decode())
    text = (case / "statement.md").read_text(encoding="utf-8-sig")
    expected = identity(digest(text.encode()), digest((case / "oracle.py").read_bytes()), plan["cxx"])
    if (any(suite.get(k) != v for k, v in expected.items()) or not suite["holdout"]
            or plan["statement_sha256"] != expected["statement_sha256"]
            or not suite["settings"]["large"] or not 3 <= plan["trials"] <= 100):
        raise ValueError("frozen environment, statement or checker changed")
    blob = (root / "public.zip").read_bytes()
    if digest(blob) != plan["package_sha256"]:
        raise ValueError("public ZIP changed")
    public = {"statement.md": text, "solve.md": (ASSETS / "solve.md.in").read_bytes().decode()}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if sorted(z.namelist()) != sorted(public) or any(z.read(k) != v.encode() for k, v in public.items()):
            raise ValueError("public ZIP must contain exactly the pinned statement and solver brief")
    return plan, suite, public


def collect(args, plan, public):
    directory = args.root / "answers"
    metadata = {}
    if args.action == "solve":
        if not 1 <= args.seconds <= 3600:
            raise ValueError("use 1..3600 seconds")
        settings = solver_plan(args)
        count, mode = settings["planned"], settings["solver_mode"]
        preview = dict(**settings, package_sha256=plan["package_sha256"],
                       language=plan["language"], timeout_s=args.seconds,
                       prompts={s: digest(prompt(s, plan["language"], public).encode())
                                for s in SLOTS[:count]})
        pin = digest(json.dumps(preview, sort_keys=True).encode())
        if not args.run:
            if args.confirmed:
                raise ValueError("--confirmed is only valid with --run")
            return dict(status="preview", calls=0, public=public, preview_sha256=pin, **preview)
        if mode == "manual":
            raise ValueError("manual mode disables online solving, hand off public.zip or import sources")
        if args.sha256 != plan["package_sha256"]:
            raise ValueError("supply the reviewed ZIP --sha256")
        if args.preview_sha256 != pin:
            raise ValueError("missing or stale --preview-sha256, preview the mode, count and model again")
        if mode == "confirm" and not args.confirmed:
            raise ValueError("confirm mode requires user approval of this preview before --run --confirmed")
        ab_settings.require_available(settings["model"])
        rows = dispatch(directory, plan["language"], public, args.seconds, count=count, model=settings["model"])
        metadata.update(requested_model=settings["model"], solver_mode=mode, preview_sha256=pin)
    else:
        if not 1 <= len(args.sources) <= len(SLOTS) or any(
                p.suffix != "." + plan["language"] for p in args.sources):
            raise ValueError("provide 1..8 single-file sources of the frozen language in A..H order")
        directory.mkdir()
        rows = [save(directory, slot, plan["language"],
                     {"code": p.read_text(encoding="utf-8-sig"), "explanation": "Local import"})
                for slot, p in zip(SLOTS, args.sources)]
    result = dict(status="awaiting_review", mode=args.action, count=len(rows), slots=rows, **metadata,
                  plan_sha256=digest((args.root / "plan.json").read_bytes()))
    write(args.root / "submissions.json", result)
    return result


def submissions(root, plan):
    record = read_json(root / "submissions.json")
    # The 0.2.0 format had no count and always contained exactly four slots.
    count = record.get("count", 4)
    if (type(count) is not int or not 1 <= count <= len(SLOTS)
            or record["plan_sha256"] != digest((root / "plan.json").read_bytes())
            or [r["slot"] for r in record["slots"]] != list(SLOTS[:count])
            or any(r.get("requested_model") != record.get("requested_model") for r in record["slots"])):
        raise ValueError("plan or roster changed")
    entries = []
    for row in record["slots"]:
        if row["status"] == "submitted":
            file = root / "answers" / (row["slot"] + "." + plan["language"])
            note = file.with_suffix(".md")
            if file.resolve() != file or note.resolve() != note:
                raise ValueError("unexpected submission path")
            code, explanation = file.read_bytes(), note.read_bytes()
            if digest(code) != row["sha256"] or digest(explanation) != row["explanation_sha256"]:
                raise ValueError("submission changed after collection")
            row.update(source=str(file), code=code.decode(), explanation=explanation.decode())
        entries.append(row)
    return entries


def scorecard(report):
    labels = {"pass": "通过", "failed": "验解失败", "duplicate": "重复源码",
              "timeout": "求解超时", "solver_failed": "求解失败", "not_approved": "未获准运行",
              "duplicate_thread": "会话重复", "measurement_failed": "测量失败"}
    lines = [f"# 算法对比（{len(report['candidates'])} 份）", "",
             "| 方案 | 验收 | 各负载中位数之和 (ms) | 耗时名次 | 峰值 (MiB) | 内存名次 |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for slot, item in report["candidates"].items():
        state = labels[item["status"]]
        if "duplicate_of" in item:
            state += " " + item["duplicate_of"]
        ms = f"{item['time_ms']:.3f}" if "time_ms" in item else "—"
        mem = f"{item['peak_bytes'] / (1 << 20):.2f}" if item.get("peak_bytes") else "—"
        lines.append(f"| {slot} | {state} | {ms} | {item.get('time_rank', '—')} | {mem} | "
                     f"{item.get('memory_rank', '—')} |")
    if report["pareto"]:
        lines.extend(["", "没有其他方案在耗时和内存上同时占优的候选为 " + "、".join(report["pareto"]) + "。"])
    elif report["time_order"]:
        lines.extend(["", "峰值数据不完整，本轮不排内存名次。"])
    else:
        lines.extend(["", "没有可供选择的候选，保留原实现。"])
    lines.extend(["", f"每组负载预热一次，随后按轮换顺序测量 {report['trials']} 次。"
                  "时间含启动和输入输出，内存按直接子进程统计。结果仅适用于本轮输入。",
                  "选择理由记录在决策文件 decision.json 中。工具不会迁入项目。", ""])
    return "\n".join(lines)


def judge(args, plan, suite, entries):
    from ab_bench import benchmark, rank
    root = args.root
    approvals = {}
    available = {r["slot"]: r["sha256"] for r in entries if r["status"] == "submitted"}
    for pin in args.reviewed:
        slot, _, key = pin.partition("=")
        if slot in approvals or available.get(slot) != key:
            raise ValueError("expected a unique reviewed SLOT=sha256 for an unchanged submission")
        approvals[slot] = key
    if available and not approvals and not args.reject_all:
        raise ValueError("review the source before --reviewed A=sha256 ... or --reject-all")
    # This function runs once in the judge CLI process, separate from the authenticated solver.
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TMP", "TEMP", "TMPDIR",
               "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "PROCESSOR_IDENTIFIER",
               "COMSPEC", "LANG", "LC_ALL", "SYSTEMDRIVE", "LD_LIBRARY_PATH", "SDKROOT"}
    for name in list(os.environ):
        if name.upper() not in allowed:
            del os.environ[name]
    results = root / "reports"
    results.mkdir()
    rows, seen, reports = {}, {}, []
    for entry in entries:
        s = entry["slot"]
        row = rows[s] = {k: v for k, v in entry.items() if k not in ("code", "source", "explanation")}
        if s not in available:
            continue
        key = row["sha256"]
        if s not in approvals:
            row["status"] = "not_approved"
            continue
        if key in seen:
            row.update(status="duplicate", duplicate_of=seen[key])
            continue
        seen[key] = s
        path = results / (s + ".json")
        res = bridge("verify", plan["case"], entry["source"], "--sha256", key,
                     "--statement-sha256", plan["statement_sha256"], "--holdout",
                     "--suite", root / "suite.json", "--out", path,
                     *(["--cxx", plan["cxx"]] if plan["cxx"] else []))
        if (res.get("suite_sha256") != plan["suite_sha256"] or res.get("stage") != "acceptance"
                or res.get("candidate", {}).get("sha256") != key or read_json(path) != res):
            raise ValueError("incomplete verification, check frozen inputs and reviewed files")
        reports.append(path)
        row.update(status=res["status"], passed=res["passed"], report_sha256=digest(path.read_bytes()))
        if res["status"] == "pass":
            row["holdout"] = res["holdout_count"]
        else:
            row.update(error=res["error"][:320], failed_at=res.get("current", {}).get("label"))
    if reports:
        summary = bridge("results", root / "suite.json", *reports)
        if summary["status"] != "summarized" or summary["suite_sha256"] != plan["suite_sha256"]:
            raise ValueError("cannot reconcile verdicts")
        write(results / "verified.json", summary)
    load_plan(root)
    submissions(root, plan)
    if any(r["status"] == "pass" for r in rows.values()):
        benchmark(root, plan, suite, rows)
    report = dict(format="algobridge-ranking-v1", suite_sha256=plan["suite_sha256"],
                  submissions_sha256=digest((root / "submissions.json").read_bytes()),
                  trials=plan["trials"], language=plan["language"], candidates=rows, **rank(rows))
    write(root / "ranking.json", report)
    with (root / "ranking.md").open("xb") as out:
        out.write(scorecard(report).encode())
    report["ranking_sha256"] = digest((root / "ranking.json").read_bytes())
    return report


def decide(args, plan, entries):
    root = args.root
    raw = (root / "ranking.json").read_bytes()
    if args.sha256 != digest(raw):
        raise ValueError("ranking changed after review")
    ranking = parse_json(raw.decode())
    if (ranking["suite_sha256"] != plan["suite_sha256"]
            or ranking["submissions_sha256"] != digest((root / "submissions.json").read_bytes())):
        raise ValueError("ranking from another arena")
    by_slot = {e["slot"]: e for e in entries}
    for slot, row in ranking["candidates"].items():
        if slot not in by_slot:
            raise ValueError("unknown candidate")
        if "report_sha256" in row:
            src = root / "reports" / (slot + ".json")
            if digest(src.read_bytes()) != row["report_sha256"]:
                raise ValueError("verification report changed")
    if args.select != "none":
        if args.select not in ranking["candidates"]:
            raise ValueError("slot unavailable for this batch")
        row = ranking["candidates"][args.select]
        if (row["status"] != "pass" or args.select not in ranking["time_order"]
                or row["sha256"] != by_slot[args.select]["sha256"]):
            raise ValueError("only verified and measured candidates are eligible")
    if not args.reason.strip():
        raise ValueError("supply the decision rationale")
    result = dict(selected=args.select, reason=args.reason, ranking_sha256=digest(raw),
                  source_sha256=by_slot.get(args.select, {}).get("sha256"), applied=False)
    write(root / "decision.json", result)
    return result


def solver_options(parser):
    parser.add_argument("--mode", choices=ab_settings.MODES, help="override the solver workflow for this batch")
    parser.add_argument("--count", type=int, help="override solver count for this batch (1..8)")
    parser.add_argument("--model", help="override Codex model for this batch, or auto")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    ab_settings.options(subs)
    p = subs.add_parser("brief", help="show private guidance before drafting a problem, without starting Codex")
    p.add_argument("--level", choices=AUDIENCES, default="expert", help="assumed audience for this case")
    ab_reassessment.options(p)
    solver_options(p)
    p = subs.add_parser("prepare", help="pin a reviewed local case and create a public ZIP")
    p.add_argument("case", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--lang", choices=("py", "cpp"), default="cpp")
    p.add_argument("--cxx")
    p.add_argument("--rounds", type=int, default=40)
    p.add_argument("--trials", type=int, default=5)
    p.add_argument("--timeout", type=float, default=8.0)
    p.add_argument("--real", action="store_true")
    for name in ("solve", "import", "review", "judge", "decide"):
        p = subs.add_parser(name)
        p.add_argument("root", type=Path)
        if name == "solve":
            solver_options(p)
            p.add_argument("--run", action="store_true", help="execute the reviewed preview")
            p.add_argument("--confirmed", action="store_true", help="user approved this preview in confirm mode")
            p.add_argument("--preview-sha256", help="reviewed preview digest, required with --run")
            p.add_argument("--seconds", type=int, default=300)
            p.add_argument("--sha256", help="reviewed public ZIP digest")
        elif name == "import":
            p.add_argument("sources", nargs="+", type=Path)
        elif name == "review":
            p.add_argument("--slot", choices=list(SLOTS))
        elif name == "judge":
            group = p.add_mutually_exclusive_group()
            group.add_argument("--reviewed", nargs="+", default=[])
            group.add_argument("--reject-all", action="store_true")
        elif name == "decide":
            p.add_argument("--sha256", required=True, help="reviewed ranking_sha256 from judge")
            p.add_argument("--select", required=True, choices=[*SLOTS, "none"])
            p.add_argument("--reason", required=True)
    args = cli.parse_args()
    if args.action == "settings":
        return ab_settings.handle(args)
    if args.action == "brief":
        return brief(args)
    if args.action == "prepare":
        return prepare(args)
    args.root = args.root.resolve(strict=True)
    plan, suite, public = load_plan(args.root)
    if args.action in ("solve", "import"):
        return collect(args, plan, public)
    entries = submissions(args.root, plan)
    if args.action == "review":
        if args.slot and not any(r["slot"] == args.slot for r in entries):
            raise ValueError("slot unavailable for this batch")
        return [r for r in entries if not args.slot or r["slot"] == args.slot]
    if args.action == "judge":
        return judge(args, plan, suite, entries)
    return decide(args, plan, entries)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2, allow_nan=False))
    except Exception as error:
        print(json.dumps(dict(status="failed", error=f"{type(error).__name__}: {error}"), ensure_ascii=False))
        sys.exit(1)
