"""Render a verified private journal or a tune output directory as standalone HTML."""
import argparse
import json
import math
import re
from collections import Counter
from html import escape
from pathlib import Path
from string import Template

import ab_cost
import history
from ab_compare import field, fingerprint
from ab_runtime import digest, read_json

DECISIONS = {"keep": "保留", "discard": "淘汰", "defer": "暂缓"}
VERDICTS = {"gain": "改善", "loss": "退化", "guard_failed": "超出限制",
            "inconclusive": "未能确认", "insufficient": "观测不足"}
STAGES = {"explore": "探索", "confirm": "独立复测"}


def esc(text):
    return escape(str(text), quote=True)


def num(v, suffix="", digits=2):
    if v is None:
        return "—"
    if not math.isfinite(v):
        raise ValueError("expected finite measurement")
    rounded = f"{v:,.{digits}f}"
    if digits:
        rounded = rounded.rstrip("0").rstrip(".")
    return ("0" if rounded == "-0" else rounded) + suffix


def interval(values):
    return "—" if not values else " 至 ".join(num(x, "%") for x in values)


def chart(report, key):
    observations = [row["values"][key] for row in report["pairs"]]
    values = [p["gain_pct"] for p in observations]
    noise = [p["control_gain_pct"] for p in observations]
    if None in values or None in noise:
        return "<p>零基线，百分比不可用。</p>"
    minimum = report["min_gain_pct"]
    low = min(0, *values)
    high = max(1e-6, minimum, *values, *map(abs, noise))
    if not math.isfinite(high-low):
        return ""
    y = lambda v: 92 - 76 * ((v-low) / (high-low))
    width = 560 / len(values)
    # All rounds enter the statistics. Bound the number of marks for long histories.
    stride = max(1, math.ceil(len(values) / 100))
    parts = ['<svg viewBox="0 0 640 116" role="img" aria-label="每轮配对改善和旧版重复测量差异">']
    for v in dict.fromkeys((high, 0, low)):
        parts.append(f'<path d="M54 {y(v)}h560" stroke="#e1e8ef"/>')
    for value in (high, low):
        parts.append(f'<text x="47" y="{y(value)+4}" text-anchor="end">{num(value,"%",1)}</text>')
    for i in range(0, len(values), stride):
        x, v = 54 + width*(i+.5), values[i]
        bar = min(34, width*.66*stride)
        color = "#087c73" if v >= 0 else "#bf493d"
        title = f"第 {i+1} 轮　改善 {num(v,'%')}　基线差异 {num(abs(noise[i]),'%')}"
        parts.append(f'<g><title>{title}</title><rect x="{x-bar/2}" y="{min(y(v), y(0))}" '
                     f'width="{bar}" height="{abs(y(v)-y(0))}" rx="2" fill="{color}"/>'
                     f'<circle cx="{x}" cy="{y(abs(noise[i]))}" r="3.4" stroke="#fff" fill="#233351"/></g>')
        if i % max(stride, math.ceil(len(values)/15)) == 0:
            parts.append(f'<text x="{x}" y="111" text-anchor="middle">{i+1}</text>')
    parts.append(f'<path d="M54 {y(minimum)}h560" stroke="#ce8521" stroke-width="1.5" stroke-dasharray="5 4"/></svg>')
    note = f" · 每 {stride} 轮绘一点" if stride > 1 else ""
    return ('<div class="plot">' + "".join(parts) + '<div class="legend">▮ 配对改善　'
            '<span>● 重复基线绝对差</span>　<b>┄ 门槛 ' + num(minimum, "%") +
            '</b>　横轴为轮次' + note + '</div></div>')


def table(report, costs):
    rows = []
    for name, item in report["metrics"].items():
        d = costs["metrics"][name]
        direction = "↓" if item["direction"] == "lower" else "↑"
        cls = 'class="warn"' if (d["limit_pct"] is not None and
                                  (d["margin_pct"] is None or d["margin_pct"] < 0)) else ""
        rows.append(f'<tr {cls}><td>{esc(name)} {direction}</td>'
                    f'<td>{num(item["before_median"],"",4)}</td><td>{num(item["after_median"],"",4)}</td>'
                    f'<td>{num(d["median_delta"],"",4)}</td><td>{num(item["median_paired_gain_pct"],"%")}</td>'
                    f'<td>{num(d["worst_loss_pct"],"%")}</td><td>{num(d["limit_pct"],"%")}</td>'
                    f'<td>{esc(d["regressed_rounds"])}</td></tr>')
    return ('<details><summary>查看全部指标与成本</summary><div class="scroll"><table><thead><tr>'
            '<th>指标</th><th>基线</th><th>候选</th><th>配对差值</th><th>改善</th>'
            '<th>最差退化</th><th>允许退化</th><th>退化轮数</th></tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div><small>箭头指向更优方向。基线与候选分别取中位数。'
            '差值逐轮用候选减基线，再取中位数。</small></details>')


def projection(data, phase):
    a = data["assumptions"]
    count = data["break_even_runs"]
    payback = f'{esc(count)} 次抵消开销' if count is not None else '无法抵消开销'
    hours = (f'另估人工 {num(a["engineering_hours"]," h")}，'
             f'预算 {num(a.get("max_engineering_hours")," h")}。'
             if "engineering_hours" in a else "未计入人工工时。")
    net = data["net_ms"]
    label = "净增加" if net < 0 else "净节省"
    warning = "　成本条件未通过" if data["blocks"] else ""
    caption = {"探索": "探索估算 · 仅作筛选", "独立复测": "复测估算 · 选型依据"}.get(phase, "情景估算")
    return (f'<div class="estimate"><strong>{caption}</strong>　一次性 {num(a.get("setup_ms",0))} ms'
            f' · 每次额外 {num(a.get("extra_ms_per_run",0))} ms · {payback} · '
            f'{esc(a["expected_runs"])} 次{label} <strong>{num(abs(net))} ms{warning}</strong>'
            f'<br><small>按 {esc(a["time_ms"])} 的配对差值估算。{hours}</small></div>')


def measurements(data, phase):
    costs = data.get("costs") or ab_cost.analyze(data, None)
    evidence = data.get("evidence")
    body = ""
    if evidence:
        key = evidence["primary"]
        metric = data["metrics"][key]
        change = metric["median_paired_gain_pct"]
        look = evidence["looks"][-1]
        label = "negative" if change is not None and change < 0 else ""
        body = (f'<section><div class="key {label}"><small>{esc(key)}　·　{len(data["pairs"])} 轮</small>'
                f'<strong>{num(change,"%",2)}</strong>配对改善中位数 · {VERDICTS[evidence["verdict"]]}'
                f'<p>中位数　{num(metric["before_median"],"",3)} → {num(metric["after_median"],"",3)}<br>'
                f'改善区间　{interval(look.get("gain_interval_pct"))}<br>'
                f'噪声区间　{interval(look.get("noise_interval_pct"))}</p></div>'
                f'{chart(data, key)}</section>')
    if "projection" in costs:
        body += projection(costs["projection"], phase)
    return body + table(data, costs)


def digests(folder, entry, data):
    """Show only hashes from declared invariants, never raw benchmark values."""
    key = data.get("recording", {}).get("sha256", data["plan_sha256"])
    src = next((folder / f["path"] for f in entry["artifacts"] if f["sha256"] == key), None)
    groups = list(dict.fromkeys(p["invariant_sha256"] for p in data["pairs"]))
    values = {"不变量组合": groups}
    if src is not None:
        archive = read_json(src)
        pairs = archive.get("pairs", [])
        if pairs and all(isinstance(side, dict) for pair in pairs for side in pair):
            if len(pairs) != len(data["pairs"]):
                raise ValueError("invariant archive length mismatch")
            for pair, result in zip(pairs, data["pairs"]):
                if not pair or any(fingerprint(side, data["invariant_fields"]) != result["invariant_sha256"]
                                   for side in pair):
                    raise ValueError("invariant fingerprints differ from journal")
            if len(groups) == 1:
                for name in data["invariant_fields"]:
                    obj = field(pairs[0][0], name)
                    items = obj.items() if isinstance(obj, dict) else [("", obj)]
                    for k, value in items:
                        label = f"{name}.{k}" if k else name
                        if (label.lower().endswith("sha256") and isinstance(value, str)
                                and re.fullmatch("[0-9a-fA-F]{64}", value)):
                            values[label] = [value]
                    if isinstance(obj, (list, dict)):
                        values[f"{name}（规范 JSON）"] = [digest(history.canonical(obj))]
    lines = "".join(f"<tr><td>{esc(label)}</td><td><code>{esc(value)}</code></td></tr>"
                    for label, hashes in values.items() for value in hashes)
    return (f'<details><summary>核对输入与结果指纹 · {len(groups)} 组</summary>'
            f'<div class="scroll"><table>{lines}</table></div>'
            '<small>SHA-256。多组输入仅列各组组合指纹。未展示原始输入和输出。</small></details>')


def card(folder, row, phase):
    data = read_json(folder / row["report"]["path"])
    decision = row["decision"]
    stamp = esc(row["utc"][:10])
    main = ""
    if data["action"] == "verify":
        info = [f'题解校验 · {esc(data.get("stage",""))}', "通过" if data["status"] == "pass" else "未通过"]
        if data["status"] == "pass":
            total = sum(data["passed"].values()) + len(data.get("large", {})) + len(data.get("real", []))
            info.append(f'工作集 {total} 例　留出 {esc(data.get("holdout_count",0))} 例')
    else:
        linked = history.plan_link(folder, row)["status"] == "matched"
        info = [phase or "工程对照", "原计划已匹配" if linked else "原计划未核实"]
        if data["status"] == "invariants_match":
            main = measurements(data, phase) + digests(folder, row, data)
            violations = len(data.get("guards", {}).get("violations", []))
            if violations:
                info.append(f'{violations} 处退化超限')
            shift = row["summary"].get("baseline_shift_pct")
            if shift is not None:
                info.append("前后半程基线变化 " + num(shift, "%"))
        else:
            info.append("对照失败，未采信耗时")
        if data.get("builds"):
            items = []
            for side, label in (("baseline", "原版"), ("candidate", "候选")):
                build = data["builds"].get(side)
                if build:
                    items.append(f'<p>{label}　{num(build["ms"], " ms")}　'
                                 f'<code>{esc(build["sha256"])}</code></p>')
            main += '<details><summary>构建耗时与产物 SHA-256（单列）</summary>' + "".join(items) + "</details>"
    return (f'<article><div class="meta"><b class="{decision}">{DECISIONS[decision]}</b>'
            f'<span>#{row["seq"]:02d}　{"　·　".join(info)}</span><time>{stamp}</time></div>'
            f'<h2>{esc(row["hypothesis"])}</h2><p>{esc(row["reason"])}</p>{main}</article>')


def search_header(folder, rows):
    from tune import command
    state, spec = read_json(folder / "summary.json"), read_json(folder / "search.json")
    trials = state["trials"]
    if len(trials) != len(rows) or state["head"] != rows[-1]["sha256"]:
        raise ValueError("search summary differs from journal")
    phases = {}
    incumbent = spec["start"]
    confirmed = False
    for row, item in zip(rows, trials):
        plan = history.plan_link(folder, row)
        if (plan["status"] != "matched" or row["sha256"] != item["head"]
                or row["report"]["path"] != item["report"] or row["decision"] != item["decision"]):
            raise ValueError("search trial differs from journal")
        config = read_json(folder / plan["path"])
        confirm = item["phase"] == "confirm"
        if (item["base"] != (spec["start"] if confirm else incumbent)
                or (confirm and (item is not trials[-1] or item["candidate"] != incumbent))
                or command(spec, item["base"]) != config["baseline"]
                or command(spec, item["candidate"]) != config["candidate"]):
            raise ValueError("search trial differs from plan")
        if item["decision"] == "keep":
            incumbent = item["candidate"]
            confirmed = confirm
        phases[row["seq"]] = STAGES[item["phase"]]
    approved = confirmed and state["baseline_rechecked"] and state["status"] == "completed"
    if approved != state["confirmed"] or state["selected"] != (incumbent if approved else spec["start"]):
        raise ValueError("selection conflicts with trial history")
    label = "确认候选" if approved else "沿用起点"
    args = " · ".join(f"{esc(k)} = {esc(v)}" for k, v in state["selected"].items())
    probe = "起始基线已复核" if state["baseline_rechecked"] else "基线复核未完成"
    status = f'{label}　{args}　 /　 {probe}'
    detail = f'{len(rows)} 次对照　 ·　 {esc(state["launches"])} 次进程启动　 ·　 {num(state["elapsed_s"])} 秒'
    return phases, status, detail


def source_header(folder, rows):
    """Reconcile the decisions and source hashes even in a compact offline archive."""
    state = read_json(folder / "state.json")
    if state.get("pending"):
        raise ValueError("active or interrupted source operation, check status before reporting")
    manifest = read_json(folder / "manifest.json")
    spec = manifest["plan"]
    target = Path(spec["target"]).as_posix()
    original = manifest["files"][target]
    baseline = read_json(folder / "baseline.json")
    if (state["original"] != original or state["head"] != rows[-1]["sha256"] or
            state["expected"] != baseline["invariant_sha256"] or
            digest((folder / "manifest.json").read_bytes()) != state["manifest_sha256"]):
        raise ValueError("source session differs from journal")
    phases, winner, confirmed = {}, None, False
    for row in rows:
        ref = history.plan_link(folder, row)
        if ref["status"] != "matched":
            raise ValueError("source trial plan unavailable")
        plan = read_json(folder / ref["path"])
        trial = plan["source_trial"]
        path = folder / row["report"]["path"]
        data = read_json(path)
        candidate = (path.parent / "candidate").relative_to(folder).as_posix()
        artifacts = {item["path"]: item["sha256"] for item in row["artifacts"]}
        expected_plan = dict(spec["comparison"], baseline=spec["command"], candidate=spec["command"],
                             cwd="../base", source_trial=trial)
        if plan != expected_plan or data["plan_sha256"] != ref["sha256"]:
            raise ValueError("source trial differs from frozen comparison")
        if (trial["target"] != target or trial["before"] != original or
                trial["after"] != artifacts.get(candidate) or
                artifacts.get("manifest.json") != state["manifest_sha256"]):
            raise ValueError("source trial hash mismatch")
        if data["status"] == "invariants_match":
            if any(pair["invariant_sha256"] != state["expected"] for pair in data["pairs"]):
                raise ValueError("measurement differs from initial workload")
            if "build" in spec and set(data.get("builds", {})) != {"baseline", "candidate"}:
                raise ValueError("missing source build evidence")
        confirm = data["phase"] == "confirm"
        phases[row["seq"]] = "独立复测" if confirm else "探索"
        if confirm:
            if row is not rows[-1] or winner != trial["after"]:
                raise ValueError("unexpected confirmation source")
            confirmed = row["decision"] == "keep"
        elif row["decision"] == "keep":
            winner = trial["after"]
    if state.get("winner") != winner:
        raise ValueError("source selection differs from journal")
    status = state["status"]
    if status == "confirmed" and not confirmed:
        raise ValueError("no confirmed source to migrate")
    if status in ("applied", "restored"):
        if not confirmed or not state.get("baseline_rechecked"):
            raise ValueError("no successful measurement before promotion")
        if status == "restored" and state.get("restored_sha256") != original:
            raise ValueError("restore hash mismatch")
        if status == "applied" and state.get("applied_sha256") != winner:
            raise ValueError("applied source hash mismatch")
        if state.get("applied_sha256") == winner:
            if set(state.get("acceptance", {})) != {"check", "accept"}:
                raise ValueError("missing source acceptance evidence")
            if "build" in manifest["plan"] and not state.get("migration_build"):
                raise ValueError("missing migration build evidence")
    label = {"applied": "副本验收通过", "restored": "副本已回退",
             "restore_blocked": "回退受阻，请核对现场", "applying": "迁回尚未完成",
             "ready": "等待下一份源码", "qualified": "等待独立复测",
             "confirmed": "复测已记录，等待副本验收",
             "not_confirmed": "复测未通过", "failed": "试验失败", "stopped": "已停止"}[status]
    if status == "restored":
        label = ("验收通过后回退" if state.get("applied_sha256") == winner else "迁回未完成，已回退")
    detail = f'{esc(state["attempts"])} 个候选　 ·　 {esc(state["launches"])} 次进程启动'
    if state.get("interruptions"):
        detail += f'　 ·　 {len(state["interruptions"])} 次中断'
    if state.get("migration_build"):
        detail += '　 ·　 迁入后构建 ' + num(state["migration_build"]["ms"], " ms")
    return phases, f'{esc(target)}　 /　 {label}', detail


def render(source, dest, title, expected=None):
    source = source.resolve(strict=True)
    search = source.is_dir()
    log = source / "history.jsonl" if search else source
    rows, head = history.read_chain(log, True, expected)
    if search and (source / "manifest.json").is_file():
        phases, status, detail = source_header(source, rows)
    elif search:
        phases, status, detail = search_header(source, rows)
    else:
        phases = {}
        tally = Counter(row["decision"] for row in rows)
        status = "　 /　 ".join(f"{label} {tally[key]}" for key, label in DECISIONS.items())
        detail = f"{len(rows)} 条实验记录　 ·　 按追加时间倒序"
    cards = "".join(card(log.parent, row, phases.get(row["seq"])) for row in reversed(rows))
    template = Path(__file__).resolve().parent.parent / "assets" / "report.html.in"
    html = Template(template.read_text(encoding="utf-8")).substitute(
        title=esc(title), status=status, detail=detail, cards=cards, head=head)
    with dest.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(html)
    return {"status": "rendered", "entries": len(rows), "head": head, "file": str(dest)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, help="history.jsonl, tune or evolve run directory")
    cli.add_argument("--out", type=Path, required=True, help="new private HTML file")
    cli.add_argument("--title", default="算法实验记录")
    cli.add_argument("--expect-head")
    args = cli.parse_args()
    try:
        result = render(args.source, args.out, args.title, args.expect_head)
    except Exception as err:
        result = {"status": "failed", "error": f"{type(err).__name__}: {err}"}
    print(json.dumps(result, ensure_ascii=False))
    return int(result["status"] == "failed")


if __name__ == "__main__":
    raise SystemExit(main())
