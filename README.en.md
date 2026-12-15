# AlgoBridge

[简体中文](README.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

Turn a performance bottleneck into a standalone algorithm problem. Check proposed solutions against a private oracle, then measure correctness, speed and resource costs on a project copy.

This preview ships a Codex skill and Python 3.9+ standard-library tools. A GCC-compatible compiler is optional for C++17 submissions. The plugin registers no MCP server or background service. The skill instructions and detailed reference material are in Chinese.

## Four independent solutions

Version 0.2.0 is on `main`. The v0.1.2 release predates this workflow. After installation, try the following prompt in your project.

> $algobridge:algobridge Find a computational bottleneck. Show me the public problem and solver brief first. Once approved, run four independent Codex sessions, review the sources and check them against one frozen suite. Rank correct solutions by elapsed time and peak memory. Explain your choice and leave the project untouched.

Only `arena.py solve --run` starts the four online CLI sessions. It requires a signed-in Codex CLI and consumes model usage. Each session gets a separate temporary directory and the same public problem, with a different optimization focus. Independent sessions can produce similar algorithms. The local coordinator checks reviewed submissions, excludes duplicates and failures, measures accepted solutions sequentially and records a choice or abstention. To avoid model calls, ask for offline import of four existing files instead. See the [workflow](plugins/algobridge/skills/algobridge/references/arena.md) for commands.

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
