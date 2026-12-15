# Resource costs, parameter search and offline reports

[简体中文](search.md)

Use `$ab` from [local tools](commands.en.md). All three entry points use the Python 3.9+ standard library. Use `compare` for a single project comparison. Use `tune.py` when you have trusted implementations or tunable parameters and the benchmark produces stable input and result hashes. It combines only listed parameters. It never writes source, sends external requests or switches project versions. Applying changes to the product requires separate user authorization.

## Interpret costs per round

After a comparison, `compare` returns `costs.metrics`. For either metric direction, `median_delta` takes the median of the per-round differences, candidate minus baseline, in the original units. A positive value means the number increased. For `median_paired_gain_pct`, a positive value means improvement. Subtracting two separate medians can give a different result from the median of paired differences.

- `regressed_rounds` counts rounds that got worse given the metric direction. `worst_loss_pct` is the largest single-round regression, or zero if none regressed. `margin_pct` subtracts that worst regression from the allowed loss. A negative margin means the limit was exceeded. Without a limit or with a zero baseline the margin is null. A zero baseline still counts as a violation when a limit is set.
- To check P95 latency, memory, throughput or backlog, have the benchmark emit those measurements. Declare them in `metrics` and add hard limits in `max_loss_pct` where needed. The script cannot infer unmeasured resources.
- To estimate when savings will cover an upfront cost, add `cost_model` to the plan. `time_ms` names a lower-is-better metric in milliseconds, typically end-to-end time. `expected_runs` estimates future uses. The costs and labor hours below are illustrative assumptions.

```json
{
  "cost_model": {
    "time_ms": "total_ms",
    "expected_runs": 1000,
    "setup_ms": 200,
    "extra_ms_per_run": 0,
    "engineering_hours": 3,
    "max_engineering_hours": 4
  }
}
```

Compute net savings per run by subtracting `extra_ms_per_run` from the median paired reduction in elapsed time. Multiply by the expected number of runs and subtract `setup_ms` for cumulative net savings. Include only costs outside the timed region to avoid double counting. For positive savings per run, divide the setup cost by per-run savings and round up to find the break-even count. Otherwise there is no break-even count. This scenario uses a typical per-run value and offers no probability guarantee for the total.

Labor can include development, review and expected maintenance. Record it separately in hours without converting it to CPU time. A labor limit requires an estimate. If cumulative net savings are nonpositive or estimated hours exceed the limit, `costs.projection.blocks` records why. The primary metric may still show `gain`, but search defers that candidate and history rejects `keep`. Without a cost model, the decision depends on measurements and regression limits alone.

## Define the search space

Suppose a trusted `bench.py` accepts an implementation name and batch size. For the same fixed workload, it must print a final JSON line containing `input_sha256`, `result` and the three numeric metrics below. Replace the example values with project acceptance criteria. Save the plan as `search.json` alongside the required files.

```json
{
  "command": ["python", "-B", "bench.py", "{method}", "{batch}"],
  "files": ["bench.py", "input.json"],
  "start": {"method": "scan", "batch": "1"},
  "space": {"method": ["scan", "index"], "batch": ["1", "4", "16"]},
  "comparison": {
    "invariants": ["input_sha256", "result"],
    "metrics": {"total_ms": "lower", "p95_ms": "lower", "peak_bytes": "lower"},
    "min_gain_pct": 5,
    "max_loss_pct": {"p95_ms": 5, "peak_bytes": 2},
    "rounds": 12,
    "control": {"primary": "total_ms", "max_rounds": 24},
    "timeout": 30
  },
  "budget": {"max_trials": 5, "patience": 3, "max_launches": 434, "seconds": 300}
}
```

1. **Fix the inputs.** List only trusted files under the plan directory in `files`. Relative paths are preserved. Review all commands, arguments and dependencies. Parameter names may contain letters, digits and underscores and cannot begin with a digit. Each placeholder occupies an entire argument. Keep the executable fixed. Supply distinct, nonempty strings for each set of choices, including the initial value. List algorithm choices and other switches explicitly. Never derive future commands from benchmark output.
2. **Select metrics.** The `comparison` section uses [repeated baselines](experiments.en.md#repeated-baselines) and can include the preceding `cost_model`. Keep inputs, expected results, thresholds and assumptions fixed across trials. Use separate plans for different setup costs or workloads.
3. **Budget the search.** `max_trials` counts exploratory candidates. One final confirmation is allowed separately. `patience` limits consecutive trials without a retained change. `max_launches` and `seconds` cover both original baseline probes, exploration and confirmation. The worst-case launch count is `2 + 3 × max_rounds × (max_trials + 1)`. Each process gets the smaller of its own timeout and the remaining budget. Copying, cleanup and reporting may extend total wall time slightly.
4. **Preview and execute.** Without `--run` the script validates the plan and displays the starting point, ranges, budget and input hashes. Review before executing. Every launch copies the listed files into a fresh temporary workspace and redirects cache and related environment variables there. The process uses the installed interpreter and system libraries. Temporary directories cannot contain malicious programs or hard-coded absolute paths. Use local benchmarks that leave external state unchanged.

```powershell
$tune = Join-Path (Split-Path $ab) 'tune.py'
$hist = Join-Path (Split-Path $ab) 'history.py'
$report = Join-Path (Split-Path $ab) 'report.py'
python -X utf8 -B $tune cases/order/search.json
python -X utf8 -B $tune cases/order/search.json --run --out cases/order/attempt-01
python -X utf8 -B $hist check cases/order/attempt-01/history.jsonl
```

## Decisions and fallback

- The initial probe pins the original baseline's input and result hashes. Starting from the current retained configuration, vary one parameter at a time in `space` order. Skip combinations already explored. Continue immediately from each retained improvement. Stop when there are no new neighbors, patience runs out or the trial cap is reached. This local search may miss gains requiring simultaneous changes.
- Discard a candidate if its results differ, it violates a regression limit or the primary verdict is a loss. Defer it if evidence is insufficient or cost assumptions fail. Retain a step only on `gain` with every guard satisfied. Abort the search if the original baseline hashes change, repeated baselines disagree or a command fails.
- If a candidate wins, take fresh measurements directly against the starting configuration. This avoids reporting only the best exploratory result. Run the starting configuration again at the end to check invariants. If confirmation fails, the budget runs out or the baseline check fails, `selected` stays at the starting configuration. Independent confirmation uses the same workload. Test additional acceptance scenarios separately.
- Check `selected`, `confirmed`, `baseline_rechecked`, `stop` and `launches` in `summary.json`. Recommend a candidate only when `confirmed = true`. A `completed` search may have no recommendation. Execution interruptions and insufficient total budget return nonzero exit codes. A failed first probe may leave no journal. Check the terminal and summary first.
- A new directory holds each round's report, recomputable inline measurements, generated plan and input copies. `history.jsonl` pins the evidence. Save `head` in a separate handoff document. To recover a decision, verify the attachments and head hash before reading the summary. Rerun in a fresh directory. Check external dependencies, scenario coverage and rollback procedures before integration.

## Offline HTML

```powershell
python -X utf8 -B $report cases/order/attempt-01 --out cases/order/search.html --title 'Directory traversal parameter search'
python -X utf8 -B $report cases/order/history.jsonl --out cases/order/decisions.html --title 'Candidate decisions'
```

Pass a search directory to display the final selection, budget consumption and trial order. Base the decision on final confirmation. Exploratory break-even estimates help screen candidates. Pass a [private journal](history.en.md) directly to combine solution verification, failures and project measurements in one report.

Both inputs accept `--expect-head`. The tool checks the hash chain and attachments before creating a new file. Open the report offline and expand a comparison to inspect costs and hashes. For an inline archive with one invariant set throughout, the report also checks each side's combined hash and lists SHA-256 digests of the input and result objects. Keep plans, reports and written reasons private. Leave the HTML out of the public problem package.
