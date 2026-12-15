# Configure solvers in a Codex conversation

[简体中文](settings.md)

These preferences control only independent AlgoBridge solver sessions. They leave the main Codex session, global configuration, projects and existing experiments unchanged. Editing settings sends no problem text, starts no solver and grants no permission to run a batch.

## View and change settings

Set `$arena` to the absolute path of `../scripts/arena.py` relative to this document. Run the commands in the user's workspace with Python 3.9 or later. The examples use PowerShell.

```powershell
python -X utf8 -B $arena settings show
python -X utf8 -B $arena settings models
```

- **View current settings.** Run only `show`. The defaults are `count=2` and `model=auto`. Display these as “2 independent solvers, using the Codex CLI default model.” A response of `saved=false` means the built-in defaults are in effect.
- **Open settings.** Run both commands. Show the current values first, then offer 1–8 solvers and one shared model. Prefer the host's interactive picker, with common counts and free text. List all visible names and IDs. Include “Use the Codex CLI default” and “Keep current settings.” If the picker has limited space, accept a number or the full ID. Ask in plain text if a picker is unavailable. Do not write changes when the user only views the settings, cancels or has yet to choose.
- **Change specific fields.** Save the fields the user named. Resolve a model name to a unique `id` from the current `models` response. Clarify ambiguous names. If the catalog request fails, the user can still set the count or choose `auto`. Reject unavailable models without switching or retrying on the user's behalf.
- **Restore defaults.** Use `reset`. After any write, check the returned values and summarize the count, model and when they take effect. Changing only the model preserves the count and vice versa.

Choose one command below. Set `$id` to the visible model ID selected by the user.

```powershell
python -X utf8 -B $arena settings set --count 3
python -X utf8 -B $arena settings set --model $id
python -X utf8 -B $arena settings set --count 2 --model auto
python -X utf8 -B $arena settings reset
```

## Scope and precedence

- Projects under the same Codex home share `$CODEX_HOME/algobridge/settings.json`. With `CODEX_HOME` unset, the path is `~/.codex/algobridge/settings.json`. The file stores only the count and model, outside the plugin cache. If the file is damaged, report the problem and reset only on request.
- In `auto` mode, the isolated `codex exec --ignore-user-config` process selects its default without a `--model` argument. That model may differ from the main chat model. For an explicit choice, AlgoBridge queries the CLI's `model/list` before saving and again before launch. Every solver receives the same `--model`. Visibility in the catalog does not guarantee quota or successful execution.
- For a one-off request, pass identical `--count` or `--model` overrides to preview and execution in the [solver workflow](arena.en.md). Overrides take precedence without changing saved preferences. Past batches retain their recorded values. Offline imports use the number of source files supplied.
