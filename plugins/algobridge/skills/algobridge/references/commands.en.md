# AlgoBridge local tools

[简体中文](commands.md)

The scripts use the Python 3.9+ standard library. The Windows examples use PowerShell. Run the commands from the project workspace. Point `$ab` at `bridge.py` in the selected skill and use `-B` to avoid bytecode caches. `bridge.py` sends no materials externally on its own. See also [solver settings](settings.en.md) and [independent solvers](arena.en.md). `arena.py solve --run` starts the previewed number of online Codex sessions.

```powershell
# Run from the plugin repository root. For an installation, use the folder of the loaded SKILL.md.
$skillDir = (Resolve-Path './plugins/algobridge/skills/algobridge').Path
# In the standalone skill development tree, use (Resolve-Path './skills/algobridge').Path
$ab = Join-Path $skillDir 'scripts/bridge.py'
# Switch to a private workspace before creating a case.
python -X utf8 -B $ab --help
```

On first use or after changing scripts, run `python -X utf8 -B (Join-Path (Split-Path $ab) 'selftest.py')`. The built-in Python examples check package boundaries, imports, timeouts, counterexamples and comparison decisions in a temporary directory. See [experiments](experiments.en.md) for frozen cases, holdout acceptance, multi-solution summaries and repeated baselines.

Use `history.py` in the same directory to retain hypotheses, failure reasons and trade-offs across rounds. The [append-only private journal](history.en.md) verifies report and attachment hashes and records baseline shifts between the first and second halves of a controlled comparison.

When parameter changes are insufficient and Codex needs to write a new implementation each round, use [source experiments with evolve.py](source.en.md). It applies and restores a single target file within a new project copy and reuses the measurement, cost analysis, journal and reporting workflows.

## Independent optimization review

When selecting problems and before stopping optimization, assess each candidate with `arena.py brief`. Use one source of local measurements per candidate and repeat `--signal` as needed. The last two commands below are alternatives.

```powershell
$arena = Join-Path $skillDir 'scripts/arena.py'
python -X utf8 -B $arena brief --history cases/order/history.jsonl --signal hotspot
python -X utf8 -B $arena brief --gains-pct 18 6 3 --signal repeated-work --signal unproven-limit
```

| Signal | Evidence |
|---|---|
| `hotspot`, `scaling` | Substantial time remaining under representative loads or sharp growth with input size. Document workloads and measurement scope. |
| `repeated-work` | Scans, recomputation, copying or maintenance far beyond the required outputs. Separate private steps from observable constraints. |
| `unproven-limit`, `requested` | A claim of optimality lacking a relevant lower bound or an explicit user request. An asymptotic lower bound alone cannot establish minimum wall time. |
| `plateau` | Computed automatically when both latest comparable changes improved the metric by strictly less than 10% each, including flat or negative gains. |

- Supply a trusted [journal](history.en.md) for one hotspot with `--history` and optionally pin it with `--expect-head`. The reader checks the hash chain and attachments. It compares median primary gains across matching metrics, directions, invariants and workload fingerprint distributions. Only the latest occurrence of each plan counts. Verification entries are ignored. A failure, missing metric or workload change ends the streak. The main session still checks the workload, environment, inputs and candidate identity.
- Without a suitable journal, pass verified percentage gains oldest first with `--gains-pct`. The last two changes in the example improved by 6% and 3%. Never count repeated timings, retests or projections as separate changes. With no reliable measurements, supply only observed signals.
- Inspect `independent_review.triggers` and `recommended`. Any trigger calls for reviewing observable requirements. Once a computational bottleneck, independent checks and budget are established, use the normal problem workflow. This threshold only affects selection. Keep the result in private notes and out of the public package. The check starts no models and adds no batches.

## Create, check and hand off a case

Before drafting, the main session runs `arena.py brief` to review the intended audience, `solver_mode` and `next_action`. The default `expert` level assumes the reasoning skills of a Codeforces 3000+ competitor. Use `--level standard` when simplicity and reliability take priority. The level and solving mode are independent. Pass any one-off `--mode`, `--model` and `--count` for this batch. This command reads local preferences without querying the model catalog, saving settings or starting a solver. The returned `model` is a plan. The actual model behind `auto` is unknown. Follow the [solver preview](arena.en.md) after drafting.

Record the choice and rationale in `private.md`. Keep the brief out of the public statement. For repeated target selection, check whether all positions are available together for the frame or only at the time of each operation. That distinction changes which algorithms are valid. Compare total costs at the observed update/query ratio and test degradation separately on valid stress inputs.

```powershell
$arena = Join-Path $skillDir 'scripts/arena.py'
python -X utf8 -B $arena brief
python -X utf8 -B $ab new cases/order
# Complete the three files before running the following commands.
python -X utf8 -B $ab verify cases/order --rounds 100
$handoff = python -X utf8 -B $ab pack cases/order --out order-public.zip | ConvertFrom-Json
$handoff
```

- `new` creates a new directory and refuses to overwrite an existing one. Keep project evidence and decisions in `private.md` in a user-approved private location outside public repositories.
- Fill `[[AB_OPTIMIZATION_GOAL]]` with the correctness condition, metric and costs included. For example, “Produce every output exactly. Within the given memory limit, minimize total time over the full sequence, including initialization and all updates.” Avoid invented time thresholds, prescribed data structures, baseline details and solver levels.
- In `statement.md`, number sample headings consecutively from 1 using heading levels 2–4, such as `## Sample 1` and `### Sample 2`. Each sample section needs exactly two triple-backtick blocks, input then output. Avoid unrelated code blocks after the samples.
- Use trusted local code in `oracle.py`. Implement `random_case(seed) -> str` for the text of one input and `oracle(data)` for a nonempty output string, an integer or a flat list or tuple of tokens. Comparison splits on whitespace and checks tokens exactly. Interactive problems, multiple valid answers and floating-point tolerances require a deterministic check or a custom judge.
- Without a candidate, `verify` checks the statement samples and tests whether generation and simulation reproduce the same results for the same seed. For large samples, implement `sample_answer(i, data)` to derive their answers independently and delegate small samples to `oracle`. Reject out-of-range inputs inside the simulator. The trusted checker has no execution timeout.
- Optional `edge_cases()` yields small input strings or `(data, expected)` pairs. The self-check verifies each with the simple simulator. `stress_case()` and `mixed_case()` each return one independently derived `(data, expected)` pair. Enable them with `--large`.
- Optional `real_cases()` yields `(data, expected)` pairs from trusted local data. Use `--real` when freezing cases or verifying a candidate. Both stages also accept `--large`. Check the converted inputs against the statement and derive expected answers from project records or an independent implementation. The small simulator does not recompute real cases. A missing generator or zero cases causes an error. Keep sensitive inputs away from unreviewed programs. Import sibling modules at the top level of the checker and locate data relative to `__file__`.
- `pack` parses the statement and samples and performs a preliminary scan for local paths, external links and some sensitive text. It does not run the checker. Choose a new output path. Review both ZIP members, `statement.md` and `solve.md`, before sending them to an independent solver.

The [statement](../assets/statement.en.md.in), [private notes](../assets/private.en.md.in) and [solver brief](../assets/solve.en.md.in) have English templates for reference. `new` still copies the original templates. You can use the English statement and private notes when filling in a new case. `pack` uses the bundled `solve.md.in`.

## Inspect and verify a solution

```powershell
$review = python -X utf8 -B $ab inspect returned.zip --member A.cpp | ConvertFrom-Json
$review.code
```

Read the entire source and local checker. Execute them only after establishing trust. The next example assumes you have implemented large workload generators and are still in the PowerShell session used for handoff.

```powershell
python -X utf8 -B $ab verify cases/order returned.zip --member A.cpp --sha256 $review.sha256 --statement-sha256 $handoff.statement_sha256 --rounds 500 --seed 20991 --large --trials 3 --out order-result.json
```

For a standalone `solution.cpp` or `solution.py`, omit `--member`. Select the second fenced block with `reply.md --block 2`, counting from 1, or an inclusive line range with `pasted.txt --lines 25:221 --lang cpp`. Both selectors work on ZIP members. The tool reads only the selected UTF-8 text, up to 4 MiB. It removes the BOM and normalizes CRLF to LF before hashing the selected source. Reuse the returned hash directly after review.

- **Existing projects.** Point the case directory at the project root and add `--statement docs/performance/acm_sword_dispatch.md --checker tests/performance/acm_dispatch.py`. These paths are relative to the case. The candidate and `--out` are relative to the calling directory. If an older checker cannot handle large samples, candidate mode can check them against the stated outputs directly.
- **Toolchain.** C++ uses GCC or a compatible Clang driver, in order of preference `--cxx`, the `CXX` environment variable, then `g++`. Supply an absolute path or command name such as `--cxx g++`. Python uses the current interpreter in isolated mode. Only single-file programs are supported. Each input starts a separate process. Defaults are 60 seconds for compilation and 8 seconds per run. Adjust `--build-timeout` and `--timeout` respectively. Stress timings include startup and I/O and exclude compilation.
- **Diagnostics.** Standard output is JSON. Failures return a nonzero exit code. Save private reports with `--out` using a fresh path. Reproduce a random counterexample with `--seed N --rounds 1`. Check `current` and `error`. Distinguish wrong answers from timeouts, build failures and invalid checkers.
- **First difference.** `current.first_difference.token_1based` counts output tokens from 1. `expected` and `received` each show up to 160 characters plus an ellipsis. `null` means that side ended. `expected_count` and `received_count` give the total token counts. For repeated stress trials, also inspect `current.trial`.
- **Statement identity.** Pass the original `statement_sha256` from `pack` to `--statement-sha256`. The other field, `sha256`, identifies the entire ZIP. Retrieve the original digest from private records across sessions. A mismatch stops verification before loading the checker or executing the candidate. If the original digest is missing, omit the option and explain the evidence gap. Repacking cannot establish what a solver received earlier.
- **Replays.** Combine `--real` and `--large` as needed. Successful replays appear in generation order in `real`. Hashes cover the exact UTF-8 input and the expected output tokens joined with single spaces. Keep a private mapping from replay numbers to sources. A wrong answer omits the raw replay input, but output previews and process diagnostics may still contain private data.
- **Isolation.** Temporary working directories keep routine artifacts separate. They cannot prevent network access, absolute path access, malicious writes or child processes. Run only reviewed and trusted checkers, source and commands. Use static analysis or an existing restricted environment if trust is uncertain.

## Project A/B comparisons

After a comparison, inspect `costs.metrics` for paired differences, worst regression, headroom against limits and the number of regressing rounds. See [costs and search](search.en.md) for estimated break-even counts, resource budgets, multi-round parameter search and HTML reports.

For previously recorded JSON, run `python -X utf8 -B $ab compare plan.json --out result.json`. Each pair in the plan lists the old version first, then the new version. Supply file paths relative to the plan directory or inline objects. Execution order is recorded separately.

```json
{
  "invariants": ["workload_sha256", "result.trace", "result.count"],
  "metrics": {"frame_ms.p95": "lower", "throughput": "higher"},
  "min_gain_pct": 1,
  "pairs": [["old-1.json", "new-1.json"], ["old-2.json", "new-2.json"]]
}
```

For live measurement, use trusted commands that measure performance and print one JSON object on the last line. Replace the preceding plan with the following one. Commands run only with explicit `--run`. The default two rounds alternate AB and BA. Adapt the commands, inputs and fields to your project.

```json
{
  "invariants": ["workload", "digest", "segments"],
  "metrics": {"frame_ms.mean": "lower", "frame_ms.p95": "lower"},
  "baseline": ["python", "-B", "bench.py", "--variant", "old"],
  "candidate": ["python", "-B", "bench.py", "--variant", "new"],
  "cwd": ".",
  "rounds": 4,
  "timeout": 240
}
```

Commands use argument arrays without a shell. Each runs in its own temporary directory by default. A specified `cwd` is relative to the plan directory. Environment variables for user data, caches and temporary files point to disposable locations. The benchmark must control other writes. Measurements must be finite and nonnegative.

First verify the input and result invariants for every pair. Missing or unequal fields fail the check. Positive percentages indicate improvement. A zero baseline or a single pair cannot establish a stable trend. `consistent_gain` requires at least two pairs, with every pair improving and meeting the threshold. This checks direction only and offers no statistical significance guarantee. `invariants_match` means only that the selected outputs agree. Assess each scenario, primary metric and regression separately so a local speedup cannot hide an end-to-end slowdown.

### Save and recompute measurements

```powershell
python -X utf8 -B $ab compare plan.json --run --record pairs.json --out summary.json
python -X utf8 -B $ab compare pairs.json
```

`--out` saves the report. `--record` requires `--run`. Choose two distinct new paths. The archive is written only after all rounds pass consistency checks. It contains the **complete final JSON object** from each side, including fields outside the metric list, plus the original plan hash, comparison rules and execution order. It omits executable commands from the plan. Raw output may contain local paths or sensitive data. Store it privately.

Archived `pairs` normally list the old and new results. With `control`, a third entry holds another baseline measurement. `orders` records actual execution order separately. For offline recomputation, omit `--run` and compare the recomputed `plan_sha256` with `recording.sha256` in the live report. Then compare `pairs`, `metrics` and, where present, `evidence` and `guards`. Save threshold changes or additional invariants separately and mark them as post hoc analysis.
