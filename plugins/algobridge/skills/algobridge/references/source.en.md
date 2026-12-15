# From a hypothesis to a source experiment

[简体中文](source.md)

Follow this workflow when the user wants to continue optimizing and a fresh project copy is available for validation. If they ask only for an assessment or a patch, deliver that item. Prefer [parameter search](search.en.md) when switching between existing implementations.

Codex reviews the bottleneck and evidence from the last round, then writes a complete candidate source file. `evolve.py` freezes inputs, compares versions, records evidence, applies a change to a private copy and rolls it back. It never calls a model or writes back to the original project.

## Before you start

- Choose one replaceable UTF-8 text file. Establish the required behavior, input boundaries, ordering, acceptable overhead and an independent source of expected answers. Design separate experiments for dependency changes, protocol changes and multi-file refactors.
- Fix a representative workload. Prepare a candidate-independent check covering real outputs, counterexamples, random inputs and boundary cases. Retain the project's existing acceptance command for the baseline and final integration. Agree on the primary metric, minimum gain, resource limits, time and trial count in advance.
- Place a trusted benchmark next to the plan. It runs from the project root and prints a JSON object on the last line of standard output. Include digests of the input and the full ordered result in `invariants`. Check them every round. Record the candidate source hash separately in the plan because it differs between versions. Keep correctness checks and timing under the benchmark's control.
- Review every command, the benchmark, the relevant original project files and the candidate before execution. Use trusted local programs. Avoid downloading dependencies or running unreviewed external submissions. Temporary directories cannot isolate malicious code, writes to absolute paths or network access. Refer to files in the copy using relative paths. Keep original project paths out of the commands.

## Minimal plan

In this example, `src/parser.py`, `tests/test_parser.py` and `data.txt` come from the `--project` directory. The `harness` files `bench.py` and `check.py` come from the plan directory. Both sets are copied to a new directory with relative paths intact. Avoid name collisions. Each command runs as an argument array. `check` and `accept` use exit status, with nonzero indicating failure. `command` supplies the timed benchmark. See [resource costs](search.en.md) for cost modeling.

```json
{
  "files": ["src/parser.py", "tests/test_parser.py", "data.txt"],
  "target": "src/parser.py",
  "harness": ["bench.py", "check.py"],
  "check": ["python", "-B", "check.py"],
  "accept": ["python", "-B", "-m", "unittest", "discover", "-s", "tests"],
  "command": ["python", "-B", "bench.py"],
  "comparison": {
    "invariants": ["input_sha256", "result_sha256"],
    "metrics": {"parse_ms": "lower", "peak_bytes": "lower"},
    "min_gain_pct": 5,
    "max_loss_pct": {"peak_bytes": 5},
    "rounds": 12,
    "control": {"primary": "parse_ms", "max_rounds": 24},
    "timeout": 10
  },
  "budget": {"max_trials": 3, "patience": 3, "max_launches": 299, "seconds": 180}
}
```

Every round compares against the same initial implementation. The first qualifying candidate proceeds to final confirmation, ending exploration. Let N be the smaller of `max_trials` and `patience`. The worst-case process count is `7 + (N + 1) × (1 + 3 × max_rounds)`. The seven extra launches cover two initial checks and one probe, one original baseline probe after confirmation, and two checks and one probe after integration. The time budget accumulates experiment execution time across commands. It excludes Codex analysis and coding between rounds. Rollback remains available when the measurement budget is exhausted.

## Toolchains and acceptance

To bind an external runtime or compiler, use `@name` as the first command argument. Pass `--tool "name=path-to-executable"` to both the preview and execution of `init`. Repeat for different tools. Verify each path and SHA-256. `trial` and `finish` check these bindings again before execution. Linkers invoked by the compiler, system libraries and environment variables still depend on the machine. Include important versions in the benchmark output. Ordinary command names use system lookup.

Processes such as Godot can exit successfully without completing the intended checks. The following plan fields illustrate how to require a completion marker. With `expect`, the command must exit successfully and the last line of standard output must match the marker. Print it only after all assertions have completed.

```json
{
  "check": ["@godot", "--headless", "--path", ".", "--script", "res://bench.gd", "--", "check"],
  "accept": ["@godot", "--headless", "--path", ".", "--script", "res://tests/routing.gd"],
  "expect": {"check": "PASS 1200 planner cases", "accept": "PASS 9864 routing checks"},
  "command": ["@godot", "--headless", "--path", ".", "--script", "res://bench.gd"]
}
```

Use the following fields to build one standalone program. Review compiler arguments and all inputs first. Start `build.argv` with the bound compiler and pass `{output}` as a separate argument for the destination. Start `command` with `@artifact`. Check commands can also run that artifact directly.

```json
{
  "build": {"argv": ["@cxx", "-std=c++17", "-O2", "-static", "bench.cpp", "-o", "{output}"], "timeout": 45},
  "check": ["@artifact", "check"],
  "accept": ["@artifact", "holdout"],
  "expect": {"check": "PASS check", "accept": "PASS holdout"},
  "command": ["@artifact", "measure"]
}
```

Build the initial version once. Each exploratory and independent confirmation batch builds both versions, then reuses them within the batch. Repeated baselines use the original executable. After integration, rebuild from the project copy. Add `2 + 2 × (N + 1)` to the earlier maximum launch count.

Every build consumes both time and launch budget. Build duration and executable hash are recorded separately. Algorithm timing excludes compilation. A compiler rejection or failed candidate check eliminates that candidate before timing. Investigate the environment after a timeout, tool drift or missing artifact. Normal exit removes temporary executables. This workflow handles one standalone executable and does not transfer dynamic libraries or other build directories.

## Run one round at a time with Codex

Use `$ab` from [local tools](commands.en.md). These PowerShell examples use a new experiment directory outside the original project. Omit `--run` to preview.

```powershell
$ev = Join-Path (Split-Path $ab) 'evolve.py'
$run = 'cases/parser/run-01'
python -X utf8 -B $ev init cases/parser/plan.json --project path/to/project --out $run
python -X utf8 -B $ev init cases/parser/plan.json --project path/to/project --out $run --run
python -X utf8 -B $ev status $run
```

1. **State a hypothesis.** In `ready`, inspect the initial implementation in `base` and the previous report. Identify a mechanism that a counterexample or measurement could disprove. Record the expected outcome, likely regressions and limits of applicability. Start each candidate from the initial source. Write the full implementation to a new file outside the run directory. Leave benchmarks, inputs, manifests and acceptance checks unchanged.
2. **Review the diff.** Preview the unified diff and SHA-256 of the original candidate bytes. Review every change before passing `--run` and the exact digest you just inspected. Never run a subsequent submission without reviewing it. Line-ending conversions and BOM changes affect the hash here.
3. **Use the evidence.** `ready` means you may try again. Inspect `last_report` for the first difference, resource use and noise intervals. Minimize the counterexample, develop a genuinely different hypothesis and write the next candidate. Stop at qualification, budget exhaustion or the point where the evidence supports no further change. Keep seeds and thresholds fixed and never hard-code test answers. Record the latest `head` after each round. Pin a handoff point with `--expect-head`.
4. **Confirm and integrate.** In `qualified`, run `finish`. It repeats the checks, starts a fresh comparison and verifies the original baseline. Only after these pass does it create a copy in `project`, atomically replace the target file and rerun `check`, `accept` and the benchmark probe. It verifies inputs, results and file hashes. `applied` means the copy passed acceptance. `not_confirmed` means the candidate failed confirmation and should be rejected. For `stopped` or `failed`, preserve the evidence, inspect the budget or fault and avoid starting another batch without authorization.
5. **Verify rollback.** An integration error automatically restores the change. To test restoration deliberately, preview `rollback` first, execute it and verify that `restored_sha256` equals `original`. If another writer changed the target, `restore_blocked` preserves their content for inspection. Rollback covers only the target. `status` reports drift in other files. Never reset or roll back the real project as part of this workflow.

```powershell
$review = python -X utf8 -B $ev trial $run cases/parser/proposal.py | ConvertFrom-Json
$review.diff
# Read the candidate and review the full diff before continuing.
python -X utf8 -B $ev trial $run cases/parser/proposal.py --sha256 $review.sha256 --hypothesis 'Check indentation before parsing potential declarations' --run
# Run only in the qualified state.
python -X utf8 -B $ev finish $run --run
python -X utf8 -B $ev status $run
# Run to undo this change in the project copy.
python -X utf8 -B $ev rollback $run
python -X utf8 -B $ev rollback $run --run
python -X utf8 -B (Join-Path (Split-Path $ab) 'report.py') $run --out cases/parser/report.html
```

## Handoff and failures

`manifest.json` pins the plan and input hashes. `base` is the original snapshot. `state.json` records progress and budget. `history.jsonl` links each candidate to its diff, report and recomputable measurements. A journal entry marked `keep` means the evidence passed for that round. Use the final state and acceptance of the copy for the actual decision.

Verify the [append-only journal](history.en.md). Read `measurements.json` offline with `bridge.py compare`. A source experiment's `plan.json` requires the matching candidate to be loaded separately, so it cannot be replayed directly with `compare --run`.

### Interruption recovery

If `status` shows `pending`, first verify that the original invocation and all its child processes have exited. Leave the persistent lock files `.evolve.guard` and `history.jsonl.guard` in place. The OS releases the locks on process exit. Preview recovery before acting. If you saved the last committed hash separately, pin it with `--expect-head`. Omit it before the first entry exists.

```powershell
python -X utf8 -B $ev status $run
python -X utf8 -B $ev recover $run
python -X utf8 -B $ev recover $run --run
python -X utf8 -B $ev status $run
```

- **`complete_record`.** The report and staged entry are complete. `head` is the last committed hash before interruption. `journal.head` is the expected hash after recovery. Check `present_bytes` and `missing_bytes`. Execution revalidates the previous journal, attachments, original plan and decision and recomputes the full measurements. It appends only the missing suffix when the trailing bytes exactly match the start of the staged entry. If the entry is already complete, recovery synchronizes state only. Preview again after a further interruption. The trial counts once.
- **`await_finish`.** This status or `await_finish: true` in a preview means the confirmation passed and the copy has yet to be created. Once recovery returns `confirmed`, check the updated `head`, preview `finish` and continue with `finish $run --run --expect-head $head`. Baseline recheck, integration and acceptance still need to run. Compiled projects rebuild the original executable, consuming one additional launch and the associated time. Recovery itself runs no project code.
- **`skip_trial`.** Retain the incomplete directory, count the attempt and remember the candidate hash. If budget remains, try a new candidate under the next number. Each launch reserves one invocation and its timeout before starting. Normal completion charges actual time. Forced termination conservatively charges the reserved duration.
- **`restore`.** This handles only the target in the copy. Restore the original if the candidate is still present. Verify the hash if the original is already there. Refuse to overwrite third-party changes. Restoration remains possible after budget exhaustion. See `interruptions` in `state.json` for the recovery record. Incomplete acceptance cannot count as a pass.
- **`stop`.** This covers interrupted initialization, confirmation without a verifiable entry or preparation that left a partial copy. Preserve the workspace for inspection if you find a legacy `.evolve.lock` or `history.jsonl.lock`, a damaged attachment or unverifiable trailing bytes. Do not rewrite the journal, resume blindly or use partial output as a baseline.
- **`build_cleanup`.** This lists registered build artifacts under the current system temporary directory. An executable marked `removable` in the preview may be cleaned up after rechecking its path and hash. `removed` indicates deletion, `preserved` indicates retention for inspection and `absent` indicates no file at that path. Cleanup removes only matching programs and their empty directories. Check unregistered files left by interruptions, other temporary directories and manual edits separately.

## Offline handoff

Keep the full copy local. With at least one journal entry and no pending work, export to a fresh directory outside the session. Use the last verified journal head for `$head`. On the receiving side, set `$stateHash` to the export's `state_sha256`, saved separately from the handoff directory.

```powershell
$handoff = Join-Path (Split-Path $ab) 'handoff.py'
python -X utf8 -B $handoff export $run --out cases/parser/evidence --expect-head $head
python -X utf8 -B $handoff check cases/parser/evidence --expect-sha256 $stateHash
python -X utf8 -B (Join-Path (Split-Path $ab) 'report.py') cases/parser/evidence --out cases/parser/review.html --expect-head $head
```

`check` verifies state, journal chain, attachments and the original plan. It recomputes each completed measurement without running the original project, toolchain or candidates. `entries` includes failed rounds. `replayed` counts only measurement archives. Keep HTML outside the compact directory because extra files cause verification to fail. The archive excludes `base`, `project` and build artifacts. It cannot be used to resume or roll back in place. Hashes check consistency but cannot prove origin. Candidates, diffs, absolute paths, diagnostics and results remain private.

Before applying a conclusion to a current version, add `--project path/to/project` to `check` to compare original project inputs. Add `--plan cases/parser/plan.json` to compare the plan and neighboring benchmark files. These comparisons are read-only and limited to the locations you specify. `input_drift` with a nonzero exit code means the archive passed verification but inputs listed under `changes` have changed or disappeared. Create a fresh snapshot for the new version. Keep previous timings attributed to the version actually measured.
