# Configure solvers in a Codex conversation

[简体中文](settings.md)

These preferences control future independent AlgoBridge solver sessions. They leave the main Codex session, global configuration, projects and existing experiments unchanged. Editing settings sends no problem text and starts no solvers.

| Mode | Example request | Behavior during optimization |
|---|---|---|
| `auto` (default) | Solve automatically | The main session reviews public text and usage, starts solvers, reviews code, verifies and ranks solutions. This consumes model usage. |
| `confirm` | Ask before sending each batch | Show the problem, model and counts, then ask for approval before sending. |
| `manual` | I will find solvers myself | Hand off the ZIP and import sources offline with zero online calls. |

`--mode auto` controls the workflow. `--model auto` selects the CLI default model. Changing only the mode needs no model catalog query.

## View and change settings

Set `$arena` to the absolute path of `../scripts/arena.py` relative to this document. Run the commands in the user's workspace with Python 3.9 or later. The examples use PowerShell.

```powershell
python -X utf8 -B $arena settings show
python -X utf8 -B $arena settings models
```

- **View current settings.** Run only `show`. Display the defaults as “Automatic mode, 2 independent solvers per problem, using the Codex CLI default model.” In manual mode distinguish the saved count from the zero online calls. A response of `saved=false` means the built-in defaults are in effect.
- **Open settings.** Run both commands. Show the current values, then offer automatic, confirm and manual modes, 1–8 solvers and a shared model. Prefer the host's interactive picker. List visible names and IDs. Include “Use the Codex CLI default” and “Keep current settings.” If space is limited, accept a number or the full ID. Ask in plain text if a picker is unavailable. Do not write changes when the user only views settings, cancels or has yet to choose.
- **Change specific fields.** Save only the fields the user named. Resolve a model name to a unique `id` from the current `models` response. Clarify ambiguous names. If the catalog request fails, the user can still change the mode, set the count or choose the CLI default. Reject unavailable models without switching or retrying on the user's behalf.
- **Restore defaults.** Use `reset` to restore all three fields. After any write, check the returned values and summarize the mode, count, model and when they take effect.

Choose one command below. Set `$id` to the visible model ID selected by the user.

```powershell
python -X utf8 -B $arena settings set --mode auto
python -X utf8 -B $arena settings set --mode confirm
python -X utf8 -B $arena settings set --mode manual
python -X utf8 -B $arena settings set --count 3
python -X utf8 -B $arena settings set --model $id
python -X utf8 -B $arena settings set --count 2 --model auto
python -X utf8 -B $arena settings reset
```

## Scope and precedence

- Projects under the same Codex home share `$CODEX_HOME/algobridge/settings.json`. With `CODEX_HOME` unset, the path is `~/.codex/algobridge/settings.json`. Legacy count/model files select automatic mode without a write. Saving automatic mode omits the `mode` key. Confirm and manual modes store it explicitly. Switch back to automatic before downgrading to a release that reads only two fields. If the file is damaged, report the problem and reset only on request.
- In `auto` mode, the isolated `codex exec --ignore-user-config` process selects its default without a `--model` argument. That model may differ from the main chat model. For an explicit choice, AlgoBridge queries the CLI's `model/list` before saving and again before launch. Every solver receives the same `--model`. Visibility in the catalog does not guarantee quota or successful execution.
- For a one-off request, pass identical `--mode`, `--count` or `--model` overrides to `brief`, preview and execution in the [solver workflow](arena.en.md). Overrides take precedence without changing saved preferences. Past batches retain their recorded values. Offline imports use the number of source files supplied.
