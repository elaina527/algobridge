# 参与开发

[English](CONTRIBUTING.en.md)

在含 `.agents`、`plugins` 和 `tools` 的仓库根目录工作。主要实现位于 [Skill](plugins/algobridge/skills/algobridge/SKILL.md)，插件入口是 [plugin.json](plugins/algobridge/plugin.json)。工具仅使用 Python 标准库。请保持 Python 3.9 兼容，并将源码保存为无 BOM 的 UTF-8 和 LF。

## 变更与验证

先用合成数据写出最小复现。涉及验证逻辑时，覆盖一个正确输入和至少一个应被拒绝的输入。改动判定方法时明确列出适用条件和版本兼容性。环境或验证程序变更后重新冻结测例。

```sh
python -X utf8 -B tools/release.py
python -X utf8 -B tools/demo.py
python -X utf8 -B plugins/algobridge/skills/algobridge/scripts/selftest.py
```

完整自测会创建临时工作区并执行子进程。保留 Python 断言。回归检查包括题包边界、错误答案、超时、重复基线、预算、复测、证据变更、恢复、回退和离线复算。

安装了 Codex CLI 时，额外检查插件注册、加载路径、安装内容与卸载，并对实际安装副本运行自测。

```sh
python -X utf8 -B tools/plugin_smoke.py --full
```

该检查使用独立的临时配置。部分 CLI 版本会提示临时目录下无法创建 PATH 别名。测试通过绝对路径启动 CLI。检查不会调用模型。CI 仅运行无需 Codex 的步骤。

## 构建候选包

1. 新增文件时更新 [发行工具](tools/release.py)中的清单。检查 Git 暂存内容，确保没有附带工程副本、个人信息、第三方受限材料或任何凭据。
2. 更新插件版本和 [更新记录](CHANGELOG.md)。运行 `python -X utf8 -B tools/release.py --out dist`。输出为带单层 `algobridge/` 根目录的源代码 ZIP 和相应的 `.sha256`。已有同名文件内容不一致时换用新目录。
3. 在另一个空目录解压 ZIP，检查隐藏的 [市场条目](.agents/plugins/marketplace.json)。从解压目录重新执行验证和安装测试。无输出目录参数的 `release.py` 会在内存里重建 ZIP 并打印摘要，应该与原记录一致。
4. 提交变更时写明复现步骤、实测环境与限制。区分已测平台、仅有 CI 配置的平台，以及对具体项目尚待复测的性能结论。发布由维护者单独执行。

[安全与隐私](SECURITY.md) · [MIT 许可证](LICENSE)
