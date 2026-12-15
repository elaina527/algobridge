# Changelog

[简体中文](CHANGELOG.md)

## 1.0.1 · Unreleased

- Updated the plugin manifest, installation commands, download links and CI links to use [elaina527/algobridge](https://github.com/elaina527/algobridge). Stable installs remain pinned to `v1.0.0`.

## 1.0.0 · First stable release

- Brings together independent solvers, shared verification, time and peak memory rankings, project comparisons and rollback checks. The default is two solvers. Use `$algobridge:settings` to choose 1–8 solvers and a shared model. Offline imports start no solvers.
- Includes Chinese and English guides, sample statements and reference templates. The Godot target selection walkthrough labels its simulated results. The desk scheduling demo runs locally and offline.
- Installation instructions pin the `v1.0.0` tag. Release assets include a plugin ZIP and a SHA-256 checksum. Upgrades preserve existing preferences. For older online workflows, preview again and supply both the ZIP and preview hashes.

## 0.3.0 · Development

- View or change the number of independent solvers and their shared model with `$algobridge:settings` in Codex. The default is two solvers using the isolated Codex CLI's default model. Preferences live outside the plugin cache. One-off overrides leave them unchanged.
- Run 1–8 independent solvers or import 1–8 submissions offline. Each batch records its size and, for online runs, the requested model. Existing four-solver records from 0.2.0 still work.
- Online execution now requires `--preview-sha256`. After upgrading, preview again and check the count, model, timeout and public text. Explicit models must appear in the visible catalog when saved and again before execution.

## 0.2.0 · Development

- Added four concurrent Codex CLI solvers. Preview the public statement and instructions, then authorize four temporary sessions. The coordinator records timeouts and failures separately and never retries automatically.
- Added offline import of four solutions. The main Codex session reviews the source, approves each file by hash and verifies all candidates against the same frozen cases, holdout set and large workloads.
- Benchmark distinct passing implementations one at a time in rotating order. Compare elapsed time and peak memory in separate rankings. The Markdown table and detailed JSON accompany a decision to select a candidate or defer, with reasons.
- Added two large workloads to the desk scheduling example. Offline tests cover concurrency, timeouts, duplicate sessions and source files, holdout failures, changed evidence and rounds with no eligible candidates.

## 0.1.2 · Preview

- Tests use a controlled clock to verify that processes cannot start after the time budget expires. They check both the initial budget check and the instant before launch, independent of system clock precision.
- CI keeps only the latest active run per branch. The macOS runner is pinned to macOS 15 Intel.

## 0.1.1 · Preview

- Fixed a false failure when a Windows temporary directory used an 8.3 short path. Tests and the CLI now use the same canonical path when checking that attachments stay in the journal directory. Journal and attachment checks are unchanged.
- Added the GitHub repository URL to the plugin manifest and installation instructions.

## 0.1.0 · First preview

- Install in Codex through a local plugin marketplace. Includes standalone command-line tools and a desk scheduling example.
- Turn an engineering problem into a public statement and a private checker. Review and pin Python or C++ submissions, then run frozen cases and a holdout set.
- Compare repeated baselines, estimate gain intervals and resource costs, search within a budget and confirm results independently.
- Test single-file edits in project copies, record attempts, recover interrupted journal writes and check acceptance and rollback.
- Generate offline HTML reports and compact verification bundles, and run extended self-tests. The plugin ships without external projects, raw replays or project performance data.
