# AlgoBridge settings

[简体中文](SKILL.md)

Use `$algobridge:settings` in a Codex conversation to view the default number of independent solvers, list available models, change the shared solver model or restore the defaults. This entry point manages only AlgoBridge preferences.

Follow the [settings guide](../algobridge/references/settings.en.md) from the same plugin. Resolve `../algobridge/scripts/arena.py` relative to this directory. Avoid mixing files from other installations.

Apply changes the user has specified. If the user simply asks to open settings, show the current values and available choices and let them choose in the conversation. Leave the main chat model unchanged. Do not start any solvers.
