# AlgoBridge

[简体中文](README.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

Turn a performance bottleneck into a standalone algorithm problem. Check proposed solutions against a private oracle, then measure correctness, speed and resource costs on a project copy.

This preview ships two Codex skills and Python 3.9+ standard-library tools. A GCC-compatible compiler is optional for C++17 submissions. The plugin registers no MCP server or background service. The skill instructions and detailed reference material are in Chinese.

## Independent solutions

Version 0.3.0 is on `main`. The v0.1.2 release predates this workflow. After installation, try the following prompt in your project.

> $algobridge:algobridge Find a computational bottleneck. Show me the public problem and solver brief first. Once approved, run independent Codex sessions using my AlgoBridge defaults, review the sources and check them against one frozen suite. Rank correct solutions by elapsed time and peak memory. Explain your choice and leave the project untouched.

Only `arena.py solve --run` starts the online CLI sessions. It requires a signed-in Codex CLI and consumes model usage. Each session gets a separate temporary directory and the same public problem, with a different optimization focus. Independent sessions can produce similar algorithms. The local coordinator checks reviewed submissions, excludes duplicates and failures, measures accepted solutions sequentially and records a choice or abstention. To avoid model calls, ask for offline import of 1–8 existing files. See the [workflow](plugins/algobridge/skills/algobridge/references/arena.md) for commands.

## Configure solvers in Codex

Open a new chat and use `$algobridge:settings Show my settings and available models`. Choose 1–8 independent solvers and a shared model ID from the current CLI list. Defaults are **2 solvers** and **auto**. Auto lets the isolated CLI pick its default, which may differ from the main chat model.

- `$algobridge:settings Use 3 solvers by default` saves just the count.
- `$algobridge:settings Reset to defaults` restores both fields.
- `$algobridge:algobridge Preview this problem with just 1 solver this time` keeps your saved preferences.

Settings persist across projects and upgrades in `$CODEX_HOME/algobridge/settings.json` (normally `~/.codex/algobridge/settings.json`). They leave global Codex configuration unchanged. Saving or previewing settings starts no solver. Live runs require both the reviewed ZIP and preview hashes. See the [settings guide](plugins/algobridge/skills/algobridge/references/settings.md).

## Try the example

Clone the current source tree.

```sh
git clone https://github.com/Ljc2003/algobridge.git
cd algobridge
```

From the repository root, run the following command. Codex is optional for this demo.

```sh
python -X utf8 -B tools/demo.py
```

The [scheduling example](examples/overlap/statement.md) asks how many desks are needed when a desk can be reused at the exact time a task ends. The demo freezes test inputs, checks that the solver ZIP contains only the statement and instructions, then verifies a sweep-line solution against a small independent oracle. Expect 2 samples, 3 edge cases, 24 generated inputs and 3 holdout cases. All example fixtures are public. Keep real holdout cases private.

## Install locally

Use a Codex CLI with plugin support. Review the checkout and retain its hidden `.agents` directory. Run these commands from the directory containing this README.

```sh
codex plugin marketplace add .
codex plugin add algobridge@algobridge-community
codex plugin list --marketplace algobridge-community --json
```

Check that the installed plugin is enabled. Keep the checkout as the local marketplace source. Start a fresh Codex session in your project and select `algobridge:algobridge`. Try this prompt.

> Review the scheduling hotspot. Turn it into a standalone problem with explicit rules for simultaneous events. Keep traces, the oracle and the acceptance criteria private. Show me the solver package contents before sharing anything.

To try a disposable install, run `python -X utf8 -B tools/plugin_smoke.py --full`. It checks local discovery, runs the example and self-tests from a temporary Codex cache, removes the plugin and checks discovery again. It does not request a model turn.

## Uninstall

```sh
codex plugin remove algobridge@algobridge-community
codex plugin marketplace remove algobridge-community
```

## Limits

Review generated text before sharing. Keep project data and experiment artifacts outside this repository. Checkers, submissions, build tools and benchmarks run local code. Use a separate sandbox for untrusted material. Temporary directories and checksums provide no security isolation.

Local testing used Windows, Python 3.9.12 and 3.12.0, and Codex CLI `0.178.0-alpha.5`. Performance evidence is specific to the measured workload and machine. Repeat measurements on the deployment target.
