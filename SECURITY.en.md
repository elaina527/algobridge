# Security and privacy

[简体中文](SECURITY.md)

## Running code

- `inspect` reads a submission as text. `verify` imports a trusted checker and can compile or run a supplied candidate. Freezing a suite also loads the checker.
- Comparisons, tuning and source experiments can run commands from a plan. Review executables, dependencies, arguments, working directories and inputs before execution. Inspect build scripts in the project copy first.
- These programs run with your permissions. Temporary directories, isolated imports, timeouts and SHA-256 checks offer limited protection. Never run an unknown program directly. For untrusted code, use a separate environment with no credentials or network access, limited resources and no access to important files.
- Applying and rolling back source changes covers only the managed copy and target file. Other side effects of external commands may persist. Keep a separate backup before experimenting.

## What you can share

**Automatic solving is the default from 1.2.0 onward.** For AlgoBridge optimization requests the main session can send the problem after checking the sanitized text and budget, using your current Codex CLI login and usage allowance. This includes upgrades from count/model-only settings. Choose confirm mode to review each batch yourself, or manual mode to keep preparation local. Editing settings and listing models send no problem text.

`arena.py solve` previews the batch. Online execution requires `--run` with the reviewed ZIP and preview hashes and starts 1–8 solver processes. Confirm mode also requires the caller to pass `--confirmed` after user approval. The script cannot independently verify approval in chat. Manual mode blocks online execution.

Empty working directories, a read-only sandbox and tool restrictions reduce accidental access. They cannot guarantee physical isolation. For stronger separation, transfer only the public ZIP and import the source offline. Review candidates before running them. Only resume an experiment from a trusted directory.

1. Solvers usually need just the `statement.md` and `solve.md` files produced by `pack`. Read each line for sensitive business rules, user data and project details.
2. Keep real inputs, private checkers, test manifests, journals and project copies outside the public repository. HTML reports, offline receipts and compact bundles can contain sensitive metrics. Review each before sharing.
3. The plugin includes no remote service. Model requests from the host and external commands you configure have their own data flows. Keep secrets and unauthorized project material out of model prompts.

## Reporting a problem

Use the hosting platform's private vulnerability reporting channel when enabled. Otherwise, ask a maintainer for a secure contact first. Include the version, platform, impact and a minimal reproduction with sensitive data removed. Keep real problem packages, credentials, private paths and exploitation details for unresolved vulnerabilities out of public discussions.
