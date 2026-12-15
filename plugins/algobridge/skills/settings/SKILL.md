---
name: settings
description: 在 Codex 对话中打开算法桥设置，查看或更改 AlgoBridge 独立求解 AI 的默认数量、共用模型和可选模型，或恢复默认值。只用于算法桥偏好，不处理 Codex 全局设置。
---

# 算法桥设置

[English](SKILL.en.md)

按本文件所在目录定位同一插件中的[设置操作](../algobridge/references/settings.md)并照做。脚本是 `../algobridge/scripts/arena.py`。不要调用独立安装的其他副本。

直接处理用户已指定的更改。仅说“打开设置”时展示当前值和可选项，让用户在对话中选择。只操作偏好，不启动求解，不改动主对话的模型。
