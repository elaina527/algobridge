# 在 Codex 对话中设置求解 AI

[English](settings.en.md)

只处理算法桥的独立求解会话。主 Codex、全局配置、项目和已有实验保持原样。设置操作不发送题面、不调用求解模型，也不代表授权求解。

## 打开和修改

以本文件所在目录为基准，`$arena` 指向 `../scripts/arena.py` 的绝对路径。用 Python 3.9+ 在用户工作区执行，下面以 PowerShell 为例。

```powershell
python -X utf8 -B $arena settings show
python -X utf8 -B $arena settings models
```

- **只查当前值**时只运行 `show`。默认 `count=2`、`model=auto`。展示为“2 个独立 AI，模型跟随 Codex CLI”。`saved=false` 表示使用内置值。
- **打开设置**时运行两条命令，在对话中先展示当前值，再让用户选择 1–8 个求解 AI 和一个共用模型。优先用宿主的交互选择工具，可提供常用数量和自由输入。列出所有可见模型的名称与 ID，提供“跟随 Codex CLI”和“保持不变”。选项有限时允许回复编号或完整 ID。没有交互工具时直接用文字询问。用户尚未选择、取消或仅查看时不写入。
- **明确要修改**时直接保存已指定字段。模型名称按本次 `models` 返回的唯一匹配映射为 `id`，勿凭记忆猜测。若有歧义先澄清。模型目录查询失败时，仍可设置数量或 `auto`。不可用的指定模型会被拒绝，不擅自换模型或重试。
- **恢复默认**时用 `reset`。写入后核对返回值，简短告知数量、模型和下次求解生效。只更改模型时保留数量，只更改数量时保留模型。

下列命令按需选一，`$id` 必须取自用户选定的可见模型。

```powershell
python -X utf8 -B $arena settings set --count 3
python -X utf8 -B $arena settings set --model $id
python -X utf8 -B $arena settings set --count 2 --model auto
python -X utf8 -B $arena settings reset
```

## 生效范围

- 同一 Codex 用户目录下的项目共用 `$CODEX_HOME/algobridge/settings.json`。未指定 `CODEX_HOME` 时使用 `~/.codex/algobridge/settings.json`。文件仅含数量与模型，独立于插件缓存。文件损坏时告知用户，可按要求重置，不静默覆盖。
- `auto` 让隔离的 `codex exec --ignore-user-config` 自选默认模型，不传 `--model`。它可能与主对话选中的模型不同。指定模型时，保存和实际启动前均查询 Codex CLI 的 `model/list`，每个求解会话收到同一个 `--model`。目录可见性不能保证额度或运行成功。
- 用户只说“这次”时，按[独立求解](arena.md)在预览和执行时传入相同的 `--count` 或 `--model`，不写入偏好。临时值优先于已保存值。已有批次沿用当时的数量和模型记录。离线导入按文件数确定数量。
