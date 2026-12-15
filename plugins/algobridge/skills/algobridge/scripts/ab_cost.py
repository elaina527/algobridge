"""Describe resource trade-offs without converting developer hours to CPU time."""
import math
import statistics


def median(values):
    values = list(values)
    mid = statistics.median(values)
    if math.isfinite(mid):
        return mid
    values.sort()
    half = len(values) // 2
    return values[half - 1] / 2 + values[half] / 2


def finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("cost calculations require finite numbers")
    return value


def validate(model, metrics):
    if model is None:
        return
    allowed = {"time_ms", "setup_ms", "extra_ms_per_run", "expected_runs",
               "engineering_hours", "max_engineering_hours"}
    if not isinstance(model, dict) or set(model) - allowed:
        raise ValueError("unknown or invalid cost_model fields")
    for name, value in model.items():
        if name != "time_ms" and finite(value) < 0:
            raise ValueError(f"{name} cannot be negative")
    if type(model.get("expected_runs")) != int or model["expected_runs"] < 1:
        raise ValueError("cost_model needs a positive integer expected_runs")
    if metrics.get(model.get("time_ms")) != "lower":
        raise ValueError("time_ms must name a lower-is-better millisecond metric")
    if "max_engineering_hours" in model and "engineering_hours" not in model:
        raise ValueError("engineering_hours required for an engineering budget")


def project(model, saving):
    setup = model.get("setup_ms", 0)
    runs = model["expected_runs"]
    per_run = finite(saving - model.get("extra_ms_per_run", 0))
    net = finite(per_run * runs - setup)
    payback = None
    if per_run > 0:
        # Number of runs to cover setup, including exact equality.
        payback = math.ceil(finite(setup / per_run))
    blocks = []
    if net <= 0:
        blocks.append("nonpositive_net_time")
    if "max_engineering_hours" in model and model["engineering_hours"] > model["max_engineering_hours"]:
        blocks.append("engineering_over_budget")
    return {"assumptions": model, "net_ms_per_run": per_run, "net_ms": net,
            "break_even_runs": payback, "blocks": blocks}


def analyze(report, model):
    """Positive gain is good in either direction. Deltas retain native units."""
    limits = report.get("guards", {}).get("max_loss_pct", {})
    rows = {}
    for name, metric in report["metrics"].items():
        measurements = [p["values"][name] for p in report["pairs"]]
        deltas = [m["after"] - m["before"] for m in measurements]
        changes = [m["gain_pct"] for m in measurements]
        worst = None if None in changes else max(0, -min(changes))
        limit = limits.get(name)
        rows[name] = {
            "median_delta": finite(median(deltas)),
            "worst_loss_pct": worst,
            "regressed_rounds": sum((d > 0 if metric["direction"] == "lower" else d < 0)
                                    for d in deltas),
            "limit_pct": limit,
            "margin_pct": None if worst is None or limit is None else limit - worst,
        }
    result = {"metrics": rows}
    if model is not None:
        result["projection"] = project(model, -rows[model["time_ms"]]["median_delta"])
    return result
