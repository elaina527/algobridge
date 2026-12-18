# AlgoBridge · 算法桥

[English](README.en.md) · [安装](#安装到-codex) · [Godot 索敌案例](#godot-索敌案例) · [离线示例](#先试一个小问题) · [工程用法](#在自己的工程里用) · [安全边界](SECURITY.md) · [更新记录](CHANGELOG.md)

把工程里的性能瓶颈抽成一道能独立求解的算法题。先用私有数据验证解法，再回到工程副本，检查真实负载下的收益和代价。

**[v1.0.0 正式版](https://github.com/elaina527/algobridge/releases/tag/v1.0.0)** · [下载插件包](https://github.com/elaina527/algobridge/releases/download/v1.0.0/algobridge-1.0.0.zip) · [SHA-256 校验文件](https://github.com/elaina527/algobridge/releases/download/v1.0.0/algobridge-1.0.0.zip.sha256)

脚本使用 Python 3.9+ 标准库。验证 C++17 题解另需兼容 GCC 的编译器。在线求解需要已登录的 Codex CLI，使用模型额度。插件不注册 MCP 服务或后台任务。

## 装好后，直接这样说

使用 1.3.0 开发版时，直接说 `$algobridge:algobridge 用算法桥优化这个瓶颈`，默认会自动求解。可在对话中[切换求解模式](#选择求解模式)或要求[独立优化复审](#独立优化复审)。

按[安装步骤](#安装到-codex)安装 v1.0.0 正式版时，在目标工程新开一个 Codex 对话，粘贴下面的请求。

```text
$algobridge:algobridge 帮我找出这个项目最值得优化的计算热点。
如果适合算法优化，先让我看准备发给求解者的公开题面和要求。
我确认后，按算法桥设置启动独立 Codex 会话求解。审阅源码，统一验解，
列出正确性、耗时和峰值内存排名，说明你会选谁以及原因。先别改原工程。
```

1. **主 Codex 出题。** 它保留项目映射、校验器和留出数据。你只需检查公开文字是否可以发送。
2. **独立求解。** 默认启动 2 个独立的临时 Codex CLI 会话。无需手动开窗口。每路一次，不自动重试。不同会话可能采用相同算法。
3. **主 Codex 验解和选择。** 只有经审阅、通过全部验收的不同源码才参与性能排名。查看 `ranking.md` 的对比表、`ranking.json` 的原始计量和 `decision.json` 的选择理由。证据不足时可全部暂缓。

已有 1–8 份源码时，可以直接说「请离线导入这些题解，使用相同测例验解并排名，不启动额外模型」。若想自己找独立 AI，先让主 Codex 生成题包，在无法访问原工程的新会话中只发送审阅过的 ZIP，再把源码带回原会话。详见[独立求解与决策](plugins/algobridge/skills/algobridge/references/arena.md)。

## 独立优化复审

**1.3.0 开发版**在选题和准备停止优化前，会重新检查主会话写过、改过或曾排除的模块。也可以直接说下面这句话。

```text
$algobridge:algobridge 独立复审之前认为已到极限的热点。
从真实输入和必须保持的结果重新出题，按当前模式求解，再和原实现对照。
```

例如，全局订阅者要按登记顺序收到事件。如果题面写成“优化向每个主题插入订阅者的循环”，就已经替求解者选定了算法。复审时只规定订阅、撤销、派发和回调期间的可见行为，再比较完整操作序列的时间与内存，检查省下的注册成本是否转移到了派发阶段。

主会话会检查剩余热点、规模增长、重复工作和缺少证明的极限判断。最近两次可比改动各改善不足 10% 也会触发复审。这个阈值只用于选题。原实现、失败记录和复审原因留在本地，沿用当前模式和每题预算，不自动追加一批求解。详见[复审依据和私有日志](plugins/algobridge/skills/algobridge/references/commands.md#独立优化复审)。

## 选择求解模式

**自 1.2.0 开发版起默认自动求解**，包括从旧版升级且只保存过数量和模型的用户。在线求解消耗模型额度，默认每题 2 次，3 道题合计 6 次。上方 v1.0.0 正式版尚无模式切换。

| 对话中输入 | 后续使用算法桥优化时 |
|---|---|
| `$algobridge:settings 切换到自动模式` | 主会话核对脱敏题面和预算，自动发题、审阅、验解并排名。 |
| `$algobridge:settings 切换到确认模式` | 出题后主动展示公开内容、模型和次数，等你确认本批后再发题。 |
| `$algobridge:settings 切换到手动模式` | 交付题包，由你自行找 AI 求解，可离线导入题解。 |

模式会跨会话保存。单次说“这次只出题”“这次等我确认再发”或“这次自动求解”，长期偏好保持原样。只预览、修改设置或验解已有源码不会启动求解会话。自动模式不会自行改动原工程。

## 在 Codex 里设置数量和模型

在对话中输入 `$algobridge:settings 打开设置`，查看当前值和 Codex CLI 返回的可选模型，再告诉它你的选择。也可以直接说下面任意一句。

```text
$algobridge:settings 查看当前设置
$algobridge:settings 以后默认启动 3 个 AI
$algobridge:settings 列出我能用的模型，让我选一个
$algobridge:settings 模型改为跟随 Codex CLI
$algobridge:settings 恢复默认设置
```

- **默认值**为 2 个 AI，可选 1–8 个。所有求解会话共用同一模型。跟随 CLI 时，隔离会话自行选择默认模型，可能与当前主对话不同。可直接指定列表中的完整模型 ID。
- **只改本次**可说 `$algobridge:algobridge 这次只开 1 个 AI，先预览题面和模型，等我确认再发送`。
- **跨项目使用**时，同一 Codex 用户目录共用[设置](plugins/algobridge/skills/algobridge/references/settings.md)。升级或移除插件时保留 `$CODEX_HOME/algobridge/settings.json`。主对话模型、Codex 全局配置和历史批次保持原样。

## 给什么水平的 AI 出题

自 1.1.0 开发版起，默认按竞赛高手的能力出题，以 Codeforces 3000+ 为参照。主会话会检查简化题面时有没有丢掉可以优化的结构。这个分数只描述假想的求解者，既不评定所选模型，也不要求每道题达到某个难度。独立求解会话只能读公开文本，无法编译或试跑。

例如，假设一帧有 2,000 个敌人、300 次查询。只问一次“哪个点最近”，逐个检查 2,000 个点就能回答。放回整帧，逐次扫描要做 60 万次距离检查。如果所有查询共享同一批位置，题面应该允许利用这个条件。如果敌人在查询之间移动，题面就要保留更新顺序，把维护成本也算进去。最终比较的是整帧的实际开销。

主会话在写题前读取[私有出题提示](plugins/algobridge/skills/algobridge/references/commands.md#创建校验与交接)。想优先得到简单可靠的实现，可以说 `$algobridge:algobridge 这次用标准档出题，保留真实负载和边界条件`。档位只影响本题的建模，模型、调用次数和公开求解要求保持原样。

## Godot 索敌案例

假设一款 Godot 游戏在同屏敌人达到 2,000 个时开始掉帧。每个自动攻击单位都要找出范围内最近的敌人，逐个遍历可能很慢。下面用三轮对话演示如何验证这个猜想。想直接跑一遍验解流程，可以跳到[工位排班示例](#先试一个小问题)。

**第一轮 · 先定位瓶颈，再出题**

在 Godot 项目里新开一个 Codex 对话，粘贴下面的请求。这里用 `这次` 指定两个求解 AI，保留你平时的[默认设置](#在-codex-里设置数量和模型)。

```text
$algobridge:algobridge 同屏有 2,000 个敌人时游戏掉帧，我怀疑是自动攻击的索敌逻辑。
请先查性能采样、每帧索敌次数和实际耗时。缺少数据时告诉我怎么采集。
如果确认索敌是瓶颈，把它抽成一道 ACM 题，保留原有的距离、同距选择和目标失效规则。
准备私有校验器、随机测试、留出集和大规模负载。项目源码和真实回放留在本地。
这次用 2 个 AI。先给我看公开题面、求解要求、模型和调用次数，等我确认再发送。
```

**第二轮 · 核对规则，再授权求解**

例如，假设原游戏规定边界算在范围内，同距时选编号较小的目标。攻击者在 `(0, 0)`，半径为 `5`，敌人 7 在 `(3, 4)`，敌人 4 在 `(-3, 4)`。两者距离都是 5，应选 **4**。若题面允许任选一个，先让 Codex 修正，否则验解通过的实现也可能改变玩法。

核对规则、公开内容和模型用量后，用下面这段话授权求解。

```text
确认发送刚才预览的题面和要求。最多调用 2 次，不自动重试。
先审阅源码，再用同一组冻结测试验解。只给通过验收的不同实现排名。
请把原始遍历作为本地对照，列出耗时和峰值内存，说明选择理由。先别改原工程。
```

```mermaid
flowchart LR
    P["主 Codex 出题"] --> U["你确认公开内容"]
    U --> A["独立 AI A"]
    U --> B["独立 AI B"]
    A --> J["主 Codex 审阅与验解"]
    B --> J
    J --> R["排名与选择"]
```

**如何读结果**　下表是模拟数据。两种算法仅用于演示，独立会话也可能给出相同解法。

| 实现 | 测试结果 | 同一负载耗时 | 峰值内存 |
| --- | --- | ---: | ---: |
| 原始遍历（本地对照） | 全部通过 | 18.6 ms | 12 MB |
| AI A · 空间网格 | 全部通过 | 2.3 ms | 16 MB |
| AI B · 四叉树 | 全部通过 | 3.8 ms | 24 MB |

在这组假设数据中，A 比原始遍历少用约 **87.6%** 的时间，峰值内存多 **4 MB**。如果内存预算允许，可以先试 A。这个比例只描述题解耗时，游戏帧率还取决于移动敌人时维护网格的成本、渲染和其他逻辑。实际候选排名见 `ranking.md`，选择理由见 `decision.json`。

**第三轮 · 回到工程验证**

```text
在工程副本中试用方案 A，用同一段真实回放逐帧核对选中的目标 ID。
覆盖敌人移动、离场和同距的情况。结果有差异就停下，报告第一处差异。
结果一致后，计入网格更新成本，重复比较原版和候选版的 P95 帧耗时与峰值内存。
证据不足时保留原版。先给我看报告，不要合并。
```

## 先试一个小问题

一个排班程序要计算同时占用的最大工位数。任务在结束时立即释放工位。两个任务首尾相接时，排序算法能否正确复用工位？

解压正式版插件包并进入 `algobridge` 目录，或用 Git 克隆同一版本。

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/elaina527/algobridge.git
cd algobridge
```

在含本文件的目录运行以下命令，无需先安装 Codex。

```sh
python -X utf8 -B tools/demo.py
```

```json
{"status": "pass", "public": ["statement.md", "solve.md"], "samples": 2, "edges": 3, "random": 24, "holdout": 3}
```

示例在临时目录里建题、冻结测例、打包、读取题解并锁定源码指纹。它核对交付文件的内容，用[小规模枚举](examples/overlap/oracle.py)对拍[扫描线解法](examples/overlap/solution.py)，完成后清理临时目录。为方便学习，[中文题面](examples/overlap/statement.md)、[英文题面](examples/overlap/statement.en.md)和所有合成数据均在仓库内可见。真实验收要另留求解者没看过的数据。

## 安装到 Codex

需要支持 `codex plugin` 的 Codex CLI。以下命令从 GitHub 安装固定版本。若已注册旧版市场，先按[卸载步骤](#卸载)移除旧插件及市场，再执行安装。已有的求解数量和模型偏好会保留。

```sh
codex plugin marketplace add https://github.com/elaina527/algobridge.git --ref v1.0.0
codex plugin add algobridge@algobridge-community
codex plugin list --marketplace algobridge-community --json
```

也可使用上方的插件包。先核对 ZIP 的 SHA-256，再解压并进入包含 `.agents`、`plugins` 和 `tools` 的目录。将第一行替换为 `codex plugin marketplace add .`，保留整个解压目录和隐藏的 `.agents`。两种来源任选其一。

确认输出中 `installed` 列表下的 `enabled` 为 `true` 且版本为 `1.0.0`。在目标工程新开一个 Codex 会话，选择 `algobridge:algobridge` 或 `algobridge:settings`。如果还装有独立版 `algobridge`，用带前缀的全名选择插件版。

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

**公开边界**　`pack` 仅打包 `statement.md` 和 `solve.md`。自动模式由主会话审阅文字，需要亲自审阅后才发送时请选择确认模式。项目路径、私有校验器、原始回放、候选源码和实验历史应保存在仓库之外。`arena.py solve --run` 会调用 Codex CLI 发送公开题面与求解要求。预览、离线导入和本地测试不调用模型。

**执行边界**　校验器、候选程序和基准命令都可能执行本机代码。运行前审阅。对来源不可信的代码，先使用隔离的测试环境。临时目录、哈希和超时控制都无法阻止恶意程序访问本机资源。

## 工具索引

[主 Skill](plugins/algobridge/skills/algobridge/SKILL.md) · [设置入口](plugins/algobridge/skills/settings/SKILL.md) · [English documentation](README.en.md#documentation)

| 目标 | 入口 |
| --- | --- |
| 独立求解、源码审阅、双指标排名和主 Codex 决策 | [arena.py 独立求解](plugins/algobridge/skills/algobridge/references/arena.md) |
| 创建题目、检查源码、验解与对照 | [bridge.py 命令](plugins/algobridge/skills/algobridge/references/commands.md) |
| 固定测例、留出验收、比较多解、评估测量波动 | [实验设计](plugins/algobridge/skills/algobridge/references/experiments.md) |
| 在预算内搜索参数、估算成本和生成离线 HTML | [搜索与报告](plugins/algobridge/skills/algobridge/references/search.md) |
| 在副本试验源码、恢复中断与回退 | [源码试验](plugins/algobridge/skills/algobridge/references/source.md) |
| 复核失败记录、附件和结果指纹 | [历史记录](plugins/algobridge/skills/algobridge/references/history.md) |
| 连续自测、导出精简复算包 | [验证与交接](plugins/algobridge/skills/algobridge/references/validation.md) |

## 验证范围

本地安装与加载测试使用 Windows、Python 3.9.12 和 3.12.0、Codex CLI `0.178.0-alpha.5`。[自动化测试](https://github.com/elaina527/algobridge/actions/workflows/test.yml)在 Windows、Linux 和 macOS 上检查发行包、合成示例和脚本回归，具体结果以对应提交为准。对具体项目的收益需要在目标环境重测。

[参与开发与构建](CONTRIBUTING.md) · [MIT 许可证](LICENSE)
