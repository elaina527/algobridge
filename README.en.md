# AlgoBridge

[简体中文](README.md) · [Install](#install-locally) · [Godot walkthrough](#godot-target-selection) · [Offline demo](#try-the-example) · [Documentation](#documentation) · [Security](SECURITY.en.md) · [Contributing](CONTRIBUTING.en.md) · [Changelog](CHANGELOG.en.md) · [MIT](LICENSE)

Turn a performance bottleneck into a standalone algorithm problem. Check proposed solutions against a private oracle, then measure correctness, speed and resource costs on a project copy.

**[Stable release v1.0.0](https://github.com/elaina527/algobridge/releases/tag/v1.0.0)** · [Download the plugin](https://github.com/elaina527/algobridge/releases/download/v1.0.0/algobridge-1.0.0.zip) · [SHA-256 checksum](https://github.com/elaina527/algobridge/releases/download/v1.0.0/algobridge-1.0.0.zip.sha256)

AlgoBridge ships two Codex skills and Python 3.9+ standard-library tools. Verifying C++17 submissions requires a GCC-compatible compiler. The plugin registers no MCP server or background service. Both skills and all reference guides have [English documentation](#documentation). The installed skill entry points and default generated templates remain in Chinese.

## Independent solutions

In development version 1.3.0, try `$algobridge:algobridge Optimize this bottleneck`. Solving is automatic by default. You can [switch modes in chat](#choose-a-solving-mode) or request an [independent optimization review](#independent-optimization-review).

For [stable release v1.0.0](#install-locally), open a new Codex chat in your project and try the following prompt.

> $algobridge:algobridge Find a computational bottleneck. Show me the public problem and solver brief first. Once approved, run independent Codex sessions using my AlgoBridge defaults, review the sources and check them against one frozen suite. Rank correct solutions by elapsed time and peak memory. Explain your choice and leave the project untouched.

Only `arena.py solve --run` starts the online CLI sessions. It requires a signed-in Codex CLI and consumes model usage. Each session gets a separate temporary directory and the same public problem, with a different optimization focus. Independent sessions can produce similar algorithms. The local coordinator checks reviewed submissions, excludes duplicates and failures, measures accepted solutions sequentially and records a choice or abstention. To avoid model calls, ask for offline import of 1–8 existing files. See the [workflow](plugins/algobridge/skills/algobridge/references/arena.en.md) for commands.

## Independent optimization review

**Development version 1.3.0** reconsiders code the main session wrote, tuned or ruled out when selecting problems and before stopping optimization. You can also request a review directly.

> $algobridge:algobridge Independently review hotspots previously thought to be optimal. Rebuild the problem from the real inputs and required results, use the current mode and compare with the original implementation.

Suppose global subscribers must receive events in registration order. Asking for a faster loop that inserts a subscriber into every topic already dictates an algorithm. Instead, specify the observable behavior of registration, cancellation, dispatch and callbacks. Measure time and memory over complete operation sequences to see whether work moved from registration into dispatch.

The main session checks remaining hotspots, scaling, repeated work and unsupported claims of optimality. Two consecutive comparable changes with gains below 10% each also trigger review. The threshold only affects problem selection. Original implementations, failed approaches and triggers stay private. Reviews use the current mode and budget without starting an extra batch. See [review signals and private journals](plugins/algobridge/skills/algobridge/references/commands.en.md#independent-optimization-review).

## Choose a solving mode

**Automatic solving is the default from development version 1.2.0 onward**, including upgrades from count/model-only settings. Online solving consumes model usage. At the default of two calls per problem, three problems use six calls. Stable v1.0.0 does not include the mode switch.

| In a Codex chat | Behavior on subsequent optimization requests |
|---|---|
| `$algobridge:settings Switch to automatic mode` | The main session checks the sanitized text and budget, starts solvers, reviews, verifies and ranks solutions. |
| `$algobridge:settings Switch to confirm mode` | Show the public texts, model and call count and ask for approval before sending each batch. |
| `$algobridge:settings Switch to manual mode` | Deliver the ZIP for separate solving and import answers offline. |

The mode persists across chats. “Only prepare a package this time,” “wait for my approval” and “solve automatically this time” apply to one request. Previews, settings changes and verification of existing submissions start no solvers. Automatic solving never implies permission to edit the original project.

## Configure solvers in Codex

Open a new chat and use `$algobridge:settings Show my settings and available models`. Choose 1–8 independent solvers and a shared model ID from the current CLI list. Defaults are **2 solvers** and **auto**. Auto lets the isolated CLI pick its default, which may differ from the main chat model.

- `$algobridge:settings Use 3 solvers by default` saves just the count.
- `$algobridge:settings Reset to defaults` restores all defaults, including automatic mode in 1.2.0.
- `$algobridge:algobridge Preview this problem with just 1 solver this time` keeps your saved preferences.

Settings persist across projects and upgrades in `$CODEX_HOME/algobridge/settings.json` (normally `~/.codex/algobridge/settings.json`). They leave global Codex configuration unchanged. Saving or previewing settings starts no solver. Live runs require both the reviewed ZIP and preview hashes. See the [settings guide](plugins/algobridge/skills/algobridge/references/settings.en.md).

## Who will solve the problem?

Since development version 1.1.0, AlgoBridge assumes an expert solver by default, using a Codeforces 3000+ competitor as a reference. The main session checks whether a simplified problem would hide useful structure. This assumption assigns no rating to the selected model or difficulty target to the problem. Independent solvers can only read the public text and cannot compile or test their code.

Consider a frame with 2,000 enemies and 300 queries. Scanning 2,000 points answers a single nearest-neighbor query. Repeating that scan costs 600,000 distance checks per frame. If queries share one snapshot, the statement should let the solver exploit that fact. If enemies move between queries, preserve the update order and count maintenance costs. Compare the actual cost of the whole frame.

The main session reads a [private brief](plugins/algobridge/skills/algobridge/references/commands.en.md#create-check-and-hand-off-a-case) before drafting. To prioritize simplicity, say `$algobridge:algobridge Use standard mode for this problem and preserve the real workload and edge cases`. The level guides the formulation for this case only. Solver model, call count and public instructions stay unchanged.

## Godot target selection

Suppose a Godot game starts dropping frames with 2,000 enemies on screen. Each unit that attacks automatically scans all enemies for the nearest one in range. These three prompts show how to test whether that scan is the bottleneck. For a runnable offline check, skip to the [scheduling demo](#try-the-example).

**1. Measure before turning the code into a problem**

Start a Codex chat in the Godot project. The two-solver limit applies to this batch only. Your [saved defaults](#configure-solvers-in-codex) stay intact.

```text
$algobridge:algobridge My game drops frames with 2,000 enemies on screen. I suspect target selection.
Check the profiler data, the number of queries per frame and their cost. If data is missing, show me how to collect it.
If this is a bottleneck, write a standalone problem preserving the distance, tie-breaking and target removal rules.
Prepare a private oracle, random tests, a holdout set and large workloads. Keep the project code and replays local.
Use 2 solvers this time. Show me the public problem, solver brief, model and call count. Wait for my approval.
```

**2. Check the rules and approve the run**

Suppose the game includes the radius boundary and breaks ties by lowest ID. A unit at `(0, 0)` has range `5`. Enemy 7 is at `(3, 4)` and enemy 4 is at `(-3, 4)`. Both are exactly 5 units away, so the answer is **4**. If the problem accepts either enemy, fix it before proceeding. A solution could otherwise pass every test and still change gameplay.

Once you have checked the rules, reviewed the public text and accepted the model usage, reply with the following.

```text
I approve sending the previewed problem and brief. Use at most 2 solver calls with no automatic retries.
Review the code first. Use the same frozen tests for both solutions. Rank only distinct implementations that pass.
Use the original scan as a local baseline. Compare time and peak memory and explain your choice. Leave the project untouched.
```

```mermaid
flowchart LR
    P["Codex writes the problem"] --> U["You approve the public text"]
    U --> A["Solver A"]
    U --> B["Solver B"]
    A --> J["Codex reviews and verifies"]
    B --> J
    J --> R["Rank and decide"]
```

**Reading the results**

The table uses simulated data. The algorithms are examples, and independent sessions may converge on the same solution.

| Implementation | Tests | Time on the same workload | Peak memory |
| --- | --- | ---: | ---: |
| Original scan (local baseline) | All passed | 18.6 ms | 12 MB |
| A · Spatial grid | All passed | 2.3 ms | 16 MB |
| B · Quadtree | All passed | 3.8 ms | 24 MB |

In this example, A uses **87.6% less time** than the original scan and **4 MB more** peak memory. If the memory budget allows, try A first. The game's frame time also includes grid updates as enemies move, rendering and other logic. Check `ranking.md` for actual candidate rankings and `decision.json` for the rationale.

**3. Validate the change in the game**

```text
Try A in a project copy. Replay the same gameplay trace and compare target IDs frame by frame.
Include moving enemies, removals and ties. Stop at the first mismatch and report it.
If the IDs match, include grid updates and compare P95 frame time and peak memory over repeated runs of both versions.
Keep the original if the evidence is inconclusive. Show me the report before merging anything.
```

## Try the example

Extract the plugin ZIP and enter its `algobridge` directory, or clone the same release with Git.

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/elaina527/algobridge.git
cd algobridge
```

From the repository root, run the following command. Codex is optional for this demo.

```sh
python -X utf8 -B tools/demo.py
```

The scheduling example ([English](examples/overlap/statement.en.md) · [Chinese](examples/overlap/statement.md)) asks how many desks are needed when a desk can be reused at the exact time a task ends. The demo freezes test inputs, checks that the solver ZIP contains only the statement and instructions, then verifies a [sweep-line solution](examples/overlap/solution.py) against a [small independent oracle](examples/overlap/oracle.py). The demo uses the original Chinese statement. Both versions have the same constraints and sample data. Expect 2 samples, 3 edge cases, 24 generated inputs and 3 holdout cases. All example fixtures are public. Keep real holdout cases private.

## Install locally

Use a Codex CLI with plugin support. The commands below install the tagged release from GitHub. If you already registered an older version, [remove the plugin and marketplace](#uninstall) before installing. Your solver count and model preferences persist across upgrades.

```sh
codex plugin marketplace add https://github.com/elaina527/algobridge.git --ref v1.0.0
codex plugin add algobridge@algobridge-community
codex plugin list --marketplace algobridge-community --json
```

For a local installation, verify the plugin ZIP against the SHA-256 checksum. Extract it and enter the directory containing `.agents`, `plugins` and `tools`. Replace the first command with `codex plugin marketplace add .` and keep the entire directory, including the hidden `.agents` folder. Choose one installation source.

Check the `installed` list for `enabled: true` and version `1.0.0`. Start a fresh Codex session in your project and choose `algobridge:algobridge` or `algobridge:settings`. Use the qualified name to distinguish the plugin from a standalone `algobridge` skill. Try this prompt.

> Review the scheduling hotspot. Turn it into a standalone problem with explicit rules for simultaneous events. Keep traces, the oracle and the acceptance criteria private. Show me the solver package contents before sharing anything.

To try a disposable install, run `python -X utf8 -B tools/plugin_smoke.py --full`. It checks local discovery, runs the example and self-tests from a temporary Codex cache, removes the plugin and checks discovery again. It does not request a model turn.

## Uninstall

```sh
codex plugin remove algobridge@algobridge-community
codex plugin marketplace remove algobridge-community
```

## Using AlgoBridge in your project

| Stage | Example request |
| --- | --- |
| Find a bottleneck | Review the scheduler profile and input sizes. Estimate how much time we could save by sorting less. Leave the code unchanged for now. |
| Write the problem | Turn the scheduler into a programming problem. Specify the order of simultaneous events. Keep replays, reference code and acceptance criteria private. Deliver just the solver ZIP. |
| Verify solutions | Review these two sources first. Run trusted submissions against the same frozen inputs. Report the first mismatch and reserve the holdout for the final versions. |
| Validate in the project | Try the winner on a copy. Check every assignment, then compare P95 time and peak memory across the original, repeated baseline and candidate. Keep the original if the evidence is inconclusive. |

`pack` includes only `statement.md` and `solve.md`. Review both before sharing. Only live solver runs send the public problem and instructions through Codex CLI. Previews, offline imports and local tests start no solvers.

## Documentation

Start with the [main skill](plugins/algobridge/skills/algobridge/SKILL.en.md) or the [settings skill](plugins/algobridge/skills/settings/SKILL.en.md).

| Task | English guide |
| --- | --- |
| Choose a mode, solver count and model, override once or reset | [Settings](plugins/algobridge/skills/algobridge/references/settings.en.md) |
| Collect solutions, review them, rank results and record a decision | [Independent solvers](plugins/algobridge/skills/algobridge/references/arena.en.md) |
| Create cases, inspect source, verify and compare | [Local commands](plugins/algobridge/skills/algobridge/references/commands.en.md) |
| Freeze cases, reserve a holdout and estimate measurement noise | [Experiments](plugins/algobridge/skills/algobridge/references/experiments.en.md) |
| Search within a budget, estimate costs and generate HTML | [Parameter search and reports](plugins/algobridge/skills/algobridge/references/search.en.md) |
| Test source in a copy, recover interrupted work and roll back | [Source experiments](plugins/algobridge/skills/algobridge/references/source.en.md) |
| Review failures, reports and attachment hashes | [Experiment history](plugins/algobridge/skills/algobridge/references/history.en.md) |
| Run extended tests and recompute results on another device | [Validation and handoff](plugins/algobridge/skills/algobridge/references/validation.en.md) |

**English templates for reference** · [Problem statement](plugins/algobridge/skills/algobridge/assets/statement.en.md.in) · [Solver instructions](plugins/algobridge/skills/algobridge/assets/solve.en.md.in) · [Private notes](plugins/algobridge/skills/algobridge/assets/private.en.md.in)

## Limits

Review generated text before sharing. Keep project data and experiment artifacts outside this repository. Checkers, submissions, build tools and benchmarks run local code. Use a separate sandbox for untrusted material. Temporary directories and checksums provide no security isolation.

Local testing used Windows, Python 3.9.12 and 3.12.0, and Codex CLI `0.178.0-alpha.5`. [CI](https://github.com/elaina527/algobridge/actions/workflows/test.yml) checks the source archive, synthetic demo and regression suite on Windows, Linux and macOS. See the run for each commit. Performance evidence is specific to the measured workload and machine. Repeat measurements on the deployment target.
