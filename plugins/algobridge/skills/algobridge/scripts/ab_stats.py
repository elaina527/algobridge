"""Optional repeated-baseline measurements. One observation per complete round."""
from math import isfinite
from statistics import median


# A and C always use the very same argv. Each side gets each position twice per block.
ORDERS = ("ABC", "BCA", "CAB", "CBA", "ACB", "BAC")
TAGS = {"A": "baseline", "B": "candidate", "C": "control"}


def schedule(index, controlled):
    if controlled:
        return [TAGS[x] for x in ORDERS[index % len(ORDERS)]]
    return ["baseline", "candidate"][::1 if index % 2 == 0 else -1]


def checkpoints(plan, metrics):
    if "control" not in plan:
        return ()
    config = plan["control"]
    if (not isinstance(config, dict) or set(config) - {"primary", "max_rounds"}
            or not isinstance(config.get("primary"), str) or config["primary"] not in metrics):
        raise ValueError("control requires a primary metric and optional max_rounds")
    first = plan.get("rounds")
    last = config.get("max_rounds", first)
    if type(first) != int or type(last) != int or not 1 <= first <= last:
        raise ValueError("control needs integer rounds and max_rounds >= rounds")
    return (first, last) if last > first else (first,)


def interval(values, looks):
    """Central distribution-free interval for a median, or None when even min/max is too narrow."""
    n = len(values)
    # P(outside [X_(k), X_(n-k+1)]) <= 2 * sum_{j<k} C(n,j)/2^n.
    # Split the .05 error budget over gain and absolute A/A variation at all planned looks.
    cutoff = (1 << n) // (40 * 2 * looks)
    mass, term, k = 0, 1, 0
    while mass + term <= cutoff:
        mass += term
        term = term * (n - k) // (k + 1)
        k += 1
    if not k:
        return None
    ordered = sorted(values)
    return [ordered[k-1], ordered[-k]]


def assess(rows, key, minimum, looks):
    values = [row["values"][key] for row in rows]
    result = {"rounds": len(values), "verdict": "insufficient"}
    if any(v["before"] == 0 or v["control"] == 0 for v in values):
        return dict(result, reason="zero_reference")
    gains = [v["gain_pct"] for v in values]
    gaps = [abs(v["control_gain_pct"]) for v in values]
    noise = interval(gaps, looks)
    gain = interval(gains, looks)
    middle = median(gaps)
    if not isfinite(middle):
        raise ValueError("control difference exceeds finite numeric range")
    result.update(gain_interval_pct=gain, noise_interval_pct=noise, median_abs_aa_pct=middle)
    if gain is None:
        return dict(result, reason="too_few_rounds")
    # Require clearance of BOTH the requested gain and the upper noise bound.
    if gain[0] > noise[1] and gain[0] >= minimum:
        return dict(result, verdict="gain")
    if gain[1] < -noise[1]:
        return dict(result, verdict="loss")
    return dict(result, verdict="inconclusive", reason="noise_or_minimum")
