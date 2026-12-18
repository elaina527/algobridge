"""Private problem selection for independent optimization reviews. Never dispatch solvers."""
import math
from collections import Counter
from fractions import Fraction
from pathlib import Path

from ab_runtime import read_json

SIGNALS = ("hotspot", "scaling", "repeated-work", "unproven-limit", "requested")
MIN_ATTEMPTS = 2
THRESHOLD_PCT = 10


def options(parser):
    parser.add_argument("--signal", action="append", choices=SIGNALS, default=[],
                        help="observed reason to reconsider the algorithm (repeatable)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--gains-pct", nargs="+", type=float,
                        help="primary gains for comparable changes, oldest first, in percent")
    source.add_argument("--history", type=Path, help="trusted private journal for one bottleneck")
    parser.add_argument("--expect-head", help="pin the last entry of --history")


def recent_attempts(log, rows, plans):
    """Use verified journal rows and their resolved plans, never individual timing samples."""
    keys = {p["seq"]: p.get("sha256") or p.get("lookup_sha256") for p in plans}
    gains, seen, workload = [], set(), None
    for row in reversed(rows):
        if row["summary"]["action"] != "compare":
            continue
        data = read_json(log.parent / row["report"]["path"])
        primary = data.get("evidence", {}).get("primary")
        if data.get("status") != "invariants_match" or not primary or not data.get("pairs"):
            break
        metric = data["metrics"][primary]
        gain = metric["median_paired_gain_pct"]
        if gain is None:
            break
        # A new workload or metric starts a new streak. Repeats of one plan count once.
        counts = Counter(pair.get("invariant_sha256") for pair in data["pairs"])
        if None in counts:
            break
        mix = {key: Fraction(n, len(data["pairs"])) for key, n in counts.items()}
        current = (primary, metric["direction"], data["invariant_fields"], mix)
        if workload is not None and current != workload:
            break
        workload = current
        plan = keys[row["seq"]] or data["plan_sha256"]
        if plan in seen:
            continue
        seen.add(plan)
        gains.append(gain)
        if len(gains) == MIN_ATTEMPTS:
            break
    return gains[::-1]


def assess(gains, signals=(), head=None):
    if any(type(g) not in (int, float) or not math.isfinite(g) for g in gains):
        raise ValueError("expected finite gain percentages")
    recent = gains[-MIN_ATTEMPTS:]
    triggers = list(dict.fromkeys(signals))
    if len(recent) == MIN_ATTEMPTS and all(g < THRESHOLD_PCT for g in recent):
        triggers.append("plateau")
    return dict(
        recommended=bool(triggers), triggers=triggers, recent_gains_pct=recent, journal_head=head,
        threshold_pct=THRESHOLD_PCT, min_attempts=MIN_ATTEMPTS,
        check="选题或停止优化前，检查剩余热点、连续小收益、规模增长、重复工作和缺乏下界证明的极限判断。",
        guidance="只保留可观察的输入、操作、输出及真实约束。原算法、优化历史、失败路线和极限判断留在本地。"
                 "用同一批独立求解和私有对照验证，未找到更快方案不能证明最优。")
