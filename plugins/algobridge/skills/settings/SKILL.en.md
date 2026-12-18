# AlgoBridge settings

[简体中文](SKILL.md)

Use `$algobridge:settings` to switch between automatic (default), confirm and manual solving, change the number of solvers, list available models, select a shared model or restore defaults. For mode-only changes, pass only `--mode` to preserve other preferences.

Follow the [settings guide](../algobridge/references/settings.en.md) from the same plugin. Resolve `../algobridge/scripts/arena.py` relative to this directory. Avoid mixing files from other installations.

Apply changes the user has specified. If the user simply asks to open settings, show the current values and available choices and let them choose in the conversation. Leave the main chat model unchanged. Do not start any solvers.
