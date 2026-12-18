# 在 Codex 对话中设置求解 AI

[English](settings.en.md)

偏好只影响算法桥后续的独立求解会话。主 Codex、全局配置、项目和已有实验保持原样。设置操作不发送题面、不调用求解模型。

| 求解模式 | 用户说法示例 | 使用算法桥优化时的行为 |
|---|---|---|
| `auto` 自动（默认） | 以后自动求解 | 主会话审阅公开题面和调用预算后自动求解、审阅、验解和排名，会消耗模型额度。 |
| `confirm` 确认 | 每次发送前问我 | 出题后主动询问，确认本批公开内容、模型和次数后再调用。 |
| `manual` 手动 | 以后只出题，我自己交给 AI | 仅交付题包，允许离线导入题解，在线调用为零。 |

`--mode auto` 控制流程，`--model auto` 控制模型选择。只切换模式时无需查询模型目录。

## 打开和修改

以本文件所在目录为基准，`$arena` 指向 `../scripts/arena.py` 的绝对路径。用 Python 3.9+ 在用户工作区执行，下面以 PowerShell 为例。

```powershell
python -X utf8 -B $arena settings show
python -X utf8 -B $arena settings models
```

- **只查当前值**时只运行 `show`。默认显示“自动模式，每题 2 个独立 AI，模型跟随 Codex CLI”。手动模式注明已保存数量、实际在线调用为零。`saved=false` 表示使用内置值。
- **打开设置**时运行两条命令，先展示当前值，再提供自动、确认、手动三选一，以及 1–8 个求解 AI 和共用模型的选择。优先用宿主的交互选择工具。列出可见模型的名称与 ID，提供“跟随 Codex CLI”和“保持不变”。选项有限时允许回复编号或完整 ID。没有交互工具时直接用文字询问。用户尚未选择、取消或仅查看时不写入。
- **明确要修改**时只保存已指定字段。模型名称按本次 `models` 返回的唯一匹配映射为 `id`，勿凭记忆猜测。若有歧义先澄清。模型目录查询失败时，仍可切换模式、修改数量或选择跟随 CLI。不可用的指定模型会被拒绝，不擅自换模型或重试。
- **恢复默认**时用 `reset` 恢复全部三项。每次写入后核对返回值，告知模式、数量、模型和下次求解生效。

下列命令按需选一，`$id` 必须取自用户选定的可见模型。

```powershell
python -X utf8 -B $arena settings set --mode auto
python -X utf8 -B $arena settings set --mode confirm
python -X utf8 -B $arena settings set --mode manual
python -X utf8 -B $arena settings set --count 3
python -X utf8 -B $arena settings set --model $id
python -X utf8 -B $arena settings set --count 2 --model auto
python -X utf8 -B $arena settings reset
```

## 生效范围

- 同一 Codex 用户目录下的项目共用 `$CODEX_HOME/algobridge/settings.json`。未指定 `CODEX_HOME` 时使用 `~/.codex/algobridge/settings.json`。旧版只有数量与模型时按自动模式读取，查看不会改写文件。保存自动模式时省略 `mode`，确认和手动模式显式保存。若要降级到只接受两个字段的旧版，先在新版切回自动模式。文件损坏时告知用户，可按要求重置，不静默覆盖。
- `auto` 让隔离的 `codex exec --ignore-user-config` 自选默认模型，不传 `--model`。它可能与主对话选中的模型不同。指定模型时，保存和实际启动前均查询 Codex CLI 的 `model/list`，每个求解会话收到同一个 `--model`。目录可见性不能保证额度或运行成功。
- 用户只说“这次”时，按[独立求解](arena.md)在 `brief`、预览和执行时传入相同的 `--mode`、`--count` 或 `--model`，不写入偏好。临时值优先于已保存值。已有批次沿用当时的记录。离线导入按文件数确定数量。
