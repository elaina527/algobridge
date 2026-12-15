# Contributing to AlgoBridge

[简体中文](CONTRIBUTING.md)

Work from the repository root containing `.agents`, `plugins` and `tools`. Start with the [skill guide](plugins/algobridge/skills/algobridge/SKILL.en.md) and [plugin manifest](plugins/algobridge/plugin.json). The tools depend only on the Python standard library. Keep them compatible with Python 3.9. Save source files as UTF-8 without a BOM, with LF line endings.

## Making and testing changes

Reproduce the issue with a minimal synthetic example first. For verification changes, cover a valid input and at least one input that must be rejected. When changing decision rules, describe their assumptions and version compatibility. Freeze a new test suite after changes to the environment or verifier.

```sh
python -X utf8 -B tools/release.py
python -X utf8 -B tools/demo.py
python -X utf8 -B plugins/algobridge/skills/algobridge/scripts/selftest.py
```

The full self-test creates a temporary workspace and starts child processes. Leave Python assertions enabled. Regression tests cover package contents, wrong answers, timeouts, repeated baselines, budgets, confirmation runs, changed evidence, recovery, rollback and offline recomputation.

If Codex CLI is installed, also check plugin registration, the resolved skill paths, the installed files and the regression suite in the installed copy.

```sh
python -X utf8 -B tools/plugin_smoke.py --full
```

This test uses isolated, temporary configuration. Some CLI versions warn that they cannot create a PATH alias in the temporary directory. The test launches the CLI by absolute path. It requests no model turns. CI runs the steps that work without Codex.

## Building a release candidate

1. When adding files, update the allowlist in the [release tool](tools/release.py). Review staged changes for project copies, personal information, restricted third-party materials and credentials.
2. Update the plugin version and [changelog](CHANGELOG.en.md). Run `python -X utf8 -B tools/release.py --out dist`. The command writes a source ZIP with a single `algobridge/` root and a matching `.sha256` file. Choose a different output directory if a file of the same name already has different contents.
3. Extract the archive into a new, empty directory and confirm that it includes the hidden [marketplace entry](.agents/plugins/marketplace.json). Repeat verification and installation tests there. Running `release.py` without an output directory rebuilds the ZIP in memory. Compare the printed digest with the original.
4. Include reproduction steps, tested environments and limitations in the change description. Distinguish platforms tested locally from those configured in CI and from performance claims that still require a project-specific rerun. Maintainers handle publication separately.

[Security and privacy](SECURITY.en.md) · [MIT license](LICENSE)
