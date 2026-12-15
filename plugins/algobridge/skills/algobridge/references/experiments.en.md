# Comparing solutions and measuring small gains

[简体中文](experiments.md)

Use `$ab` as defined in [local tools](commands.en.md). For a single solution or a simple two-way comparison, you can keep using the basic commands.

## Freeze a suite and reserve a holdout set

Settle the problem statement, checker, real replays and resource budget first. Put counterexamples you expect to revisit in `edge_cases()`. In the trusted local checker, implement `holdout_cases()` separately. Generate deterministic small inputs using different constructions or unused traces. Yield each as a string or `(data, expected)` pair. Freezing checks these against `oracle`. Changing only the random seed may miss the same boundaries, so compare coverage across the two sets.

```powershell
python -X utf8 -B $ab verify cases/order --freeze private-suite.json --holdout --seed 20991 --rounds 500 --large --trials 3
```

- Add `--real` for private replays and `--large` for large inputs only when the plan calls for them. Freezing invokes the relevant generators and records answer hashes. The local author must validate large and real answers independently. For C++ candidates, explicitly supply the same `--cxx` when freezing and verifying. Paths stored in the manifest are never executed as commands.
- Save `suite_sha256` from the freeze report. Keep the manifest, checker and verification reports private. The manifest records the test configuration and hashes for key programs and individual cases. Hash inputs as their original UTF-8 text and expected outputs as tokens joined with single spaces. Duplicate detection also converts CRLF to LF and removes one trailing newline. The holdout must be nonempty, contain no duplicates and share no inputs with the development set. Manually check for semantic overlap and missing coverage.
- `--suite` restores the original settings and rejects conflicting options. Before launch, the tool checks the statement, checker, verification scripts, Python version and executable, platform and optional compiler driver. For each case, it verifies generation order and the input and answer hashes before starting the solution. The manifest cannot pin system load, every dependency, system library or compiler backend. Freeze a fresh suite and reverify all candidates after changing the environment or rules.

Review each source with `inspect`. Use the resulting source hashes once you trust the files. In the example, `$one` and `$two` hold the inspection results for two reviewed Python solutions.

```powershell
python -X utf8 -B $ab verify cases/order a.py --sha256 $one.sha256 --suite private-suite.json --out a-work.json
python -X utf8 -B $ab verify cases/order b.py --sha256 $two.sha256 --suite private-suite.json --out b-work.json
python -X utf8 -B $ab results private-suite.json a-work.json b-work.json
```

Use only the development set during iteration. Finalize **all** candidates before running each again with `--holdout` and saving new reports. Avoid adjusting one candidate after seeing another candidate's acceptance results.

```powershell
python -X utf8 -B $ab verify cases/order a.py --sha256 $one.sha256 --suite private-suite.json --holdout --out a-final.json
python -X utf8 -B $ab verify cases/order b.py --sha256 $two.sha256 --suite private-suite.json --holdout --out b-final.json
python -X utf8 -B $ab results private-suite.json a-final.json b-final.json --out final-summary.json
```

`results` reads trusted local reports and rejects mixed manifests, mixed stages and duplicate sources. `summarized` means aggregation finished. Check `candidates[].status` individually. Retain failures. Only passing solutions receive median large-workload process timings. Batch order and startup overhead affect these timings. Use an alternating project comparison before choosing an implementation. Keep prior reports and record each round's hypothesis, report hashes and decision.

Holdout failures hide the input, output, case number and process diagnostics. `wrong answer` indicates an output difference. For `verification error`, check execution and fixtures first. Move a failed case into development if you need to debug it, then design a fresh independent holdout. The script permits repeated acceptance runs. Hashes cannot protect against simultaneous edits to the manifest and reports. Run trusted code locally because candidates still receive holdout inputs through standard input.

## Repeated baselines

Basic `compare` checks consistency and direction within each pair. To estimate local timing noise, add the following fields to an existing live plan. Declare the primary metric and every regression guard in `metrics`. Values below are illustrative.

```json
{
  "rounds": 12,
  "control": {"primary": "total_ms", "max_rounds": 24},
  "min_gain_pct": 5,
  "max_loss_pct": {"peak_bytes": 2, "p95_ms": 3}
}
```

1. **Plan each round.** Review the measurement commands, fix input and output invariants and warm up within the benchmark as needed. A and C run the original command. B runs the candidate. Over six rounds, all six orders occur, so each side appears twice in each position. Invariants must agree across all three. The example launches at most 72 processes with the plan's existing per-process timeout. Prefer multiples of six rounds.
2. **Set the stopping rule.** `rounds` is the first decision point. Stop on a clear gain or loss. If evidence is inconclusive, extend once to `max_rounds`, which defaults to `rounds`. A zero baseline or baseline repeat makes percentages undefined and stops the comparison as `insufficient`. The extra baseline runs only with `control`. Archived `pairs` always store `[A,B,C]`. `orders` records the actual order. Offline recomputation starts no new commands.
3. **Measure gain and noise.** For lower-is-better metrics, paired gain is `100 × (A-B) / A`. Reverse the sign for higher-is-better metrics. Noise is `100 × |A-C| / A`. Calculate separate intervals for the medians. Each round contributes a single observation, even if the process measures many frames or repeats.
4. **Interpret the intervals.** `evidence.looks` retains each decision. A `gain` requires the lower gain bound to exceed the upper noise bound and meet the minimum improvement. A `loss` requires the upper gain bound to fall below the negative of the upper noise bound. Overlap yields `inconclusive`. Too few rounds for an interval yields `insufficient`. Neither establishes equality.
5. **Check regression limits.** `max_loss_pct` also works independently. Each round checks A against B. A loss above the limit or a zero baseline appears in `guards.violations`. Any violation changes a primary `gain` to `evidence.verdict = guard_failed`. An exit code of zero and `status = invariants_match` establish only that the comparison completed with matching invariants. Inspect the verdict before adopting a change.

**Interval method**

`median_sign_v1` uses a [sign-test interval for the median](https://www.stat.umn.edu/geyer/f07/5601/examp/sign.html). Assume independent, identically distributed rounds. Sort the n observations and take the values at positions k and n−k+1, counting from 1. Choose the largest k such that twice the probability of fewer than k heads in n fair coin tosses is at most `0.05 / (2 × planned looks)`. This allocates the error budget across gain, noise and at most two planned decisions. One decision requires at least seven rounds. Two require at least eight. No random resampling is needed.

Retest separately if the system drifts, background workloads compete for resources or the scenario changes. The 95% target coverage applies only to the preselected primary metric. It does not cover switching metrics, choosing the best of many candidates or repeatedly inspecting the data outside the planned decisions.

See [saving and recomputing measurements](commands.en.md#save-and-recompute-measurements) for the archive workflow.
