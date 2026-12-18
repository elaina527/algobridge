---
name: settings
description: 在 Codex 对话中打开算法桥设置，切换自动、确认或手动求解模式，查看或更改默认求解 AI 数量与共用模型，列出可选模型或恢复默认值。只用于算法桥偏好，不处理 Codex 全局设置。
---

# 算法桥设置

[English](SKILL.en.md)

按本文件所在目录定位同一插件中的[设置操作](../algobridge/references/settings.md)并照做。脚本是 `../algobridge/scripts/arena.py`。不要调用独立安装的其他副本。

直接处理用户已指定的更改。仅说“打开设置”时展示当前值，让用户选择自动（默认）、确认或手动模式，以及求解数量和模型。模式切换只传 `--mode`，保留其余偏好。只操作偏好，不启动求解，不改动主对话的模型。
