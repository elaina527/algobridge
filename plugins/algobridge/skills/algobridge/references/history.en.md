# Append-only private experiment history

[简体中文](history.md)

Use a journal to compare rounds or hand off work in progress. Each entry links to a local `verify --out` or `compare --out` report and records the hypothesis, decision, rationale and SHA-256 hashes of related files. The script reads existing evidence and appends entries. It never runs solutions, starts measurements or rolls back code. Use `$ab` from [local tools](commands.en.md). For a simple one-off check, `private.md` is sufficient.

## Record a round

Keep each round's separate reports and attachments in the journal directory or its subdirectories. Supply paths relative to the working directory. The journal stores paths relative to its own directory. To track source, plans or traces, preserve a copy from that round and pin each with `--artifact`. Use fresh filenames next round. Avoid attaching working files that will change later.

The example assumes a [frozen acceptance suite](experiments.en.md) with its report, plus the archive and report from a repeated-baseline `compare --run --record` run. Substitute your own hypotheses, data and reasons.

```powershell
$hist = Join-Path (Split-Path $ab) 'history.py'
$log = 'cases/order/history.jsonl'
python -X utf8 -B $hist add $log --hypothesis 'Accounting by active interval handles reentrancy' --decision keep --reason 'Independent holdout passed. Retain the approach.' --report cases/order/accepted.json --artifact cases/order/suite.json
python -X utf8 -B $hist add $log --hypothesis 'Interval accounting reduces replay overhead' --decision keep --reason 'Gain exceeds the threshold and all regression limits hold.' --report cases/order/measured.json --artifact cases/order/triples.json --artifact cases/order/plan.json
```

| Decision | When to use it |
|---|---|
| `keep` for a solution | Retain the solution for further consideration. It must pass `acceptance`. Attach the same frozen manifest and check completeness with `results`. |
| `keep` for a project comparison | The primary verdict must be `gain` with no regression violations. Any [cost model](search.en.md) must pass. Attach the complete matching inline measurement archive. The script recomputes the comparison offline and checks every round, cost, metric, verdict and limit. Integration and release remain separate project decisions. |
| `discard` | Record the reason, counterexample or rollback scope. Distinguish wrong answers from fixture changes and execution failures. |
| `defer` | Record the missing evidence or unresolved trade-off. You can save a two-way comparison even though it cannot establish a controlled gain. |

If a live report contains `recording`, all three decisions require the corresponding archive. For offline `compare` reports, attach the original inline archive. Include that round's original measurement plan with another `--artifact` so reviewers can check commands and implementation. The script locates attachments by hash and ignores filenames supplied by a report. A failure report without a recording can be logged directly. Additional attachments pin only file contents. Manually verify that the solution, project implementation and plan correspond.

## Hand off and review

```powershell
python -X utf8 -B $hist show $log
$checked = python -X utf8 -B $hist check $log | ConvertFrom-Json
if ($LASTEXITCODE -eq 0) { $checked.head; $checked.plans; $checked.independent_review }
```

`check` also returns an [independent optimization review recommendation](commands.en.md#independent-optimization-review). When `independent_review.triggers` includes `plateau`, confirm that both changes target the same hotspot, workload and objective. Consider the remaining cost before preparing a new problem. The recommendation leaves verdicts intact and starts no solvers. The journal alone cannot establish optimality.

- **Journal integrity.** `show` validates format, sequence and the hash chain, so history remains readable if attachments go missing. `check` also verifies the bytes of every report and attachment. `add` takes an exclusive OS lock on a matching `.guard` file, validates the history and appends one line. Existing entries remain intact. Process exit releases the lock and leaves the empty `.guard` file in place. A legacy `.lock` still blocks writes.
- **Interrupted writes.** For source experiments, `evolve.py` stages the full entry before writing. Follow [interruption recovery](source.en.md#interruption-recovery) to verify and complete it. A standalone `history.py add` or parameter search has no such staged record. For a partial entry, first establish that no writer remains, preserve the evidence and restore a trusted copy. Never edit or truncate the journal directly.
- **Plan matching.** Inspect `plans` in the `check` response. Live reports match by plan hash. Offline reports match the archive first, then use its `source_plan_sha256` to locate a plan in the same entry. `matched` identifies the plan file. Still check the source version and arguments. `unavailable` indicates a missing plan or provenance. Keep any reproducible numbers, but avoid attributing them to a specific implementation. Deleting or modifying an existing attachment fails the entire check.
- **Continuity.** Save the final `head` in a separate handoff record. Pass `--expect-head <saved-value>` to the next `check`, `show` or `add` to detect deleted complete trailing entries or another writer's subsequent changes. Update the saved value only after a successful append. A hash chain cannot establish authorship or protect against simultaneous tampering with every copy.
- **Drift.** For a controlled comparison, `baseline_shift_pct` takes the median of all primary A and C readings in each half of the run. Compute `100 × (second − first) / first`. Skip the middle round for an odd count. A zero first median yields null. Positive values indicate an increase in the metric. This drift diagnostic is separate from the `gain` verdict. Group by workload first.
- **Privacy.** Use trusted local files. Automated summaries omit raw inputs, commands and full errors. Written hypotheses, reasons and filenames can still reveal project details. Keep the journal and all attachments private.
