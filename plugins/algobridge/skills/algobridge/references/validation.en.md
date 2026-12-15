# Extended testing and cross-device recomputation

[简体中文](validation.md)

## Run an extended test

To check stability over many rounds, review the skill's self-test code first. In the PowerShell example, `$s` is the skill's `scripts` directory. Use an existing output directory and a new log path. Omit `--run` for a preview.

```powershell
python -X utf8 -B "$s/soak.py" --seconds 600 --max-cycles 25 --out checks/session.jsonl --run
```

`--seconds` sets the target duration. The tool checks it after each complete cycle. `--max-cycles` caps the number of cycles. Reaching the cap before the target duration counts as failure. Keep Python assertions enabled and avoid `-O`.

Each cycle runs the full suite in a new temporary directory. It checks expected failures, applying and rolling back changes, interrupted records, budgets, application results and temporary directory cleanup. Each appended cycle is flushed to disk. After an interruption, keep the original log and choose a new path for another attempt.

Only a final line with `event=passed` confirms that the run met its target. `calls` counts commands issued through the self-test launcher. `expected_rejections` counts the subset expected to fail. The tests also spawn other processes. `parent_traced_bytes` covers Python-tracked allocations in the parent only. It cannot establish peak memory across all child processes. `handles` may be null. Watch for sustained growth. Stability over a finite run cannot rule out leaks. Avoid overlapping these tests with benchmarks that need an idle system.

## Choose the right handoff

To verify candidates, failures and source changes, use a [private handoff](source.en.md#offline-handoff). To recompute numbers on a second device, check the comparator and independently test a local Python runtime, create a compact ZIP. It excludes candidate source, raw inputs, project directories, historical commands and build artifacts. It still contains metric names, values, result summaries and AlgoBridge Python code. Review its contents and obtain authorization before sharing it.

1. Select an inline `measurements.json` from a reviewed history. Verify it against trusted hashes with `history.py check` or `handoff.py check` and inspect the data item by item. A sample configuration is `{"case-01":{"file":"evidence/measurements.json","sha256":"full SHA-256 of the original archive"}}`. Resolve files relative to the configuration and use short English IDs without sensitive information. This workflow supports inline numerical measurements only. Review records with manually supplied cost models separately.
2. Preview with `python -X utf8 -B "$s/portable.py" cases.json`. After review, add `--out replay.zip` to create a new file. The tool replaces raw invariants with consistent SHA-256 digests and checks that the numbers, costs, verdicts and rounds still agree. Save the ZIP's SHA-256 separately.
3. On the receiving device, verify the entire ZIP with a trusted tool and inspect its scripts first. Run `python -I -S -B -X utf8 replay.zip --out receiver.json` with Python 3.9 or later. The program reads the packaged measurements, recomputes the results in a temporary directory and independently calculates a range sum locally. It writes a receipt only on agreement. The output file must be new.
4. Run `python -I -S -B -X utf8 replay.zip --compare receiver.json` with the same verified ZIP. The receipt records only the OS family, interpreter and version, bitness, result hashes and verdicts. A match confirms numerical agreement for that bundle. It cannot identify a physical device. State whether another machine actually ran the check.

Recomputation uses existing measurements. To measure performance on the new device, freeze the project, tools and workload independently on that device and rerun the comparison. Keep evidence from the two environments separate.
