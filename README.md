# AlgoBridge · 算法桥

[English](README.en.md) · [安装](#安装到-codex) · [使用示例](#在自己的工程里用) · [安全边界](SECURITY.md) · [更新记录](CHANGELOG.md)

把工程里的性能瓶颈抽成一道能独立求解的算法题。先用私有数据验证解法，再回到工程副本，检查真实负载下的收益和代价。

**0.1.2 预览版**　一个 Codex 插件，内含一项 Skill 和一组 Python 命令行工具。脚本只依赖 Python 3.9+ 标准库。验证 C++17 题解时另需兼容 GCC 的编译器。插件不注册 MCP 服务、后台任务或网络接口。

## 先试一个小问题

一个排班程序要计算同时占用的最大工位数。任务在结束时立即释放工位。两个任务首尾相接时，排序算法能否正确复用工位？

下载并解压发行包，或使用 Git 克隆源码。

```sh
git clone https://github.com/Ljc2003/algobridge.git
cd algobridge
```

在含本文件的目录运行以下命令，无需先安装 Codex。

```sh
python -X utf8 -B tools/demo.py
```

```json
{"status": "pass", "public": ["statement.md", "solve.md"], "samples": 2, "edges": 3, "random": 24, "holdout": 3}
```

示例在临时目录里建题、冻结测例、打包、读取题解并锁定源码指纹。它核对交付文件的内容，用[小规模枚举](examples/overlap/oracle.py)对拍[扫描线解法](examples/overlap/solution.py)，完成后清理临时目录。为方便学习，[题面](examples/overlap/statement.md)和所有合成数据均在仓库内可见。真实验收要另留求解者没看过的数据。

## 安装到 Codex

需要支持 `codex plugin` 的 Codex CLI。先检查来源和代码，保留解压后的整个目录，包括隐藏的 `.agents`。从仓库根目录注册[本地插件市场](https://developers.openai.com/codex/plugins/build)并安装。

```sh
codex plugin marketplace add .
codex plugin add algobridge@algobridge-community
codex plugin list --marketplace algobridge-community --json
```

确认输出中 `installed` 列表下的 `enabled` 为 `true`。在目标工程新开一个 Codex 会话，选择 `algobridge:algobridge`。如果还装有独立版 `algobridge`，用带前缀的全名选择插件版。更新或重装时需要保留本地市场来源目录。

只想试装时，可在仓库根目录运行 `python -X utf8 -B tools/plugin_smoke.py`。它使用临时的 `CODEX_HOME` 和工作目录，从安装缓存运行示例，随后卸载并检查清理结果。

### 卸载

```sh
codex plugin remove algobridge@algobridge-community
codex plugin marketplace remove algobridge-community
```

## 在自己的工程里用

在项目中选择插件后，可以按阶段提出请求。

| 阶段 | 可以直接给 Codex 的请求 |
| --- | --- |
| 找瓶颈 | 先看调度器的采样和输入规模，估算减少排序最多能省多少时间。只分析，先不改代码。 |
| 出题 | 把调度问题抽成一道 ACM 题，写清同一时刻的处理顺序。把回放、对照实现和验收条件留在私有目录，只交付题包。 |
| 验解 | 先检查这两份源码，确认可信后在同一组冻结输入上验证。记录首个差异，定稿后再用留出集。 |
| 工程验收 | 在副本中试用胜出的算法。先核对每次分配结果，再比较原版、重复基线和候选的 P95 耗时与峰值内存。证据不足时保留原版。 |

**公开边界**　`pack` 仅打包 `statement.md` 和 `solve.md`。分享前仍须人工审阅文字。项目路径、私有校验器、原始回放、候选源码和实验历史应保存在仓库之外。内置脚本不会主动上传材料。使用模型时，按宿主的数据处理规则选择可以提供的内容。

**执行边界**　校验器、候选程序和基准命令都可能执行本机代码。运行前审阅。对来源不可信的代码，先使用隔离的测试环境。临时目录、哈希和超时控制都无法阻止恶意程序访问本机资源。

## 工具索引

| 目标 | 入口 |
| --- | --- |
| 创建题目、检查源码、验解与对照 | [bridge.py 命令](plugins/algobridge/skills/algobridge/references/commands.md) |
| 固定测例、留出验收、比较多解、评估测量波动 | [实验设计](plugins/algobridge/skills/algobridge/references/experiments.md) |
| 在预算内搜索参数、估算成本和生成离线 HTML | [搜索与报告](plugins/algobridge/skills/algobridge/references/search.md) |
| 在副本试验源码、恢复中断与回退 | [源码试验](plugins/algobridge/skills/algobridge/references/source.md) |
| 复核失败记录、附件和结果指纹 | [历史记录](plugins/algobridge/skills/algobridge/references/history.md) |
| 连续自测、导出精简复算包 | [验证与交接](plugins/algobridge/skills/algobridge/references/validation.md) |

## 验证范围

本地安装与加载测试使用 Windows、Python 3.9.12 和 3.12.0、Codex CLI `0.178.0-alpha.5`。[自动化测试](https://github.com/Ljc2003/algobridge/actions/workflows/test.yml)在 Windows、Linux 和 macOS 上检查发行包、合成示例和脚本回归，具体结果以对应提交为准。对具体项目的收益需要在目标环境重测。

[参与开发与构建](CONTRIBUTING.md) · [MIT 许可证](LICENSE)
