# AlgoBridge 本地工具

[English](commands.en.md)

脚本只用 Python 3.9+ 标准库。Windows 示例使用 PowerShell。所有命令在项目工作目录执行，`$ab` 指向这次选定的 Skill 副本。命令行使用 `-B` 避免缓存。`bridge.py` 本身不外发材料。另见[设置数量与模型](settings.md)和[独立求解](arena.md)。`arena.py solve --run` 按已预览的数量启动在线 Codex 求解。

```powershell
# 在插件源码仓库根目录运行。使用已安装的版本时，改为本次加载的 SKILL.md 所在目录。
$skillDir = (Resolve-Path './plugins/algobridge/skills/algobridge').Path
# 独立 Skill 的开发目录下可用 (Resolve-Path './skills/algobridge').Path
$ab = Join-Path $skillDir 'scripts/bridge.py'
# 随后切换到私有工作区，再创建案例。
python -X utf8 -B $ab --help
```

首次使用或修改脚本后，用 `python -X utf8 -B (Join-Path (Split-Path $ab) 'selftest.py')` 在临时目录验证题包隔离、题解导入、超时、反例和对照判定。它只运行内置的 Python 示例。冻结测例、留出验收、多解汇总与重复基线的用法见[实验说明](experiments.md)。

跨轮保留假设、失败原因和取舍时使用同目录的 `history.py`。见[只追加的私有实验历史](history.md)。它会检查报告和附件指纹，记录受控对照的前后半程基线变化。

当现成参数不足以解决瓶颈，需要 Codex 逐轮写新实现时，使用 [evolve.py 进行源码试验](source.md)。它只在新建副本内迁回和恢复一个目标文件，支持复用已有测量、成本分析、日志和报告。

## 创建、校验与交接

```powershell
python -X utf8 -B $ab new cases/order
# 填完三个文件后再执行下面的命令
python -X utf8 -B $ab verify cases/order --rounds 100
$handoff = python -X utf8 -B $ab pack cases/order --out order-public.zip | ConvertFrom-Json
$handoff
```

- `new` 创建新目录，拒绝覆盖已有目录。私有文件 `private.md` 负责记录工程证据和取舍。选择用户认可的私有工作位置，不要把敏感信息放进公开仓库。
- `statement.md` 使用从 1 连续编号的二至四级标题，例如 `## 样例 1` 或 `### Sample 2`。每节恰有两个三反引号代码块，分别给出输入、输出。样例之后不要再追加无关代码块。
- `oracle.py` 必须是本地可信代码。实现 `random_case(seed) -> str` 和 `oracle(data)`。前者返回单组输入文本，后者返回非空输出字符串、整数或扁平 token 列表或元组。按空白切分后精确比较。交互题、多解题或浮点误差题要先设计确定性校验方式或专用判题器。
- 无候选的 `verify` 对照题面样例，检查相同种子生成和模拟是否可复现。若某些样例太大，在校验器实现 `sample_answer(i, data)`，对大样例走独立推导，小样例转交 `oracle`。模拟器应主动拒绝超界输入，脚本不会限制可信校验器本身的运行时间。
- 可选 `edge_cases()` 逐个产生小输入字符串或 `(data, expected)`，自检时全部由朴素模拟复核。`stress_case()` 和 `mixed_case()` 各返回一个有独立答案的 `(data, expected)`，由 `--large` 启用。
- 可选 `real_cases()` 从本地可信数据逐个产生 `(data, expected)`，由 `--real` 启用。两类选项均可在冻结或验证候选时指定。先检查转换后的输入符合题意，预期答案从原工程记录或独立实现取得，工具不会用小规模模拟器复算。无此函数或零组数据会报错。不要把敏感输入交给未经审阅的程序。校验器需要的同目录模块在文件顶层导入，数据按 `__file__` 定位。
- `pack` 仅解析题面和样例格式，初筛本地路径、外链和部分敏感文本，不执行校验器。它只写入 `statement.md`、`solve.md`，输出路径必须全新。发给独立求解者之前人工审阅这两份文本。

## 题解检查

```powershell
$review = python -X utf8 -B $ab inspect returned.zip --member A.cpp | ConvertFrom-Json
$review.code
```

审阅完整源码和本地校验器，确认可信后再运行。以下示例假设已实现大数据生成器，且仍在交接时的 PowerShell 会话中。

```powershell
python -X utf8 -B $ab verify cases/order returned.zip --member A.cpp --sha256 $review.sha256 --statement-sha256 $handoff.statement_sha256 --rounds 500 --seed 20991 --large --trials 3 --out order-result.json
```

直接传入单个 `solution.cpp` 或 `solution.py` 时省略 `--member`。可用 `reply.md --block 2` 选择按出现顺序从 1 编号的代码块，或用 `pasted.txt --lines 25:221 --lang cpp` 指定首尾行。两种选取方式都支持 ZIP 成员。只读取指定的 UTF-8 文本，最多 4 MiB。指纹按选取后移除 BOM、CRLF 转 LF 的源码计算。检查过源码后直接使用指纹，无需用户抄录。

- 旧项目可以复用已有文件。将案例目录设成项目根，附加 `--statement docs/performance/acm_sword_dispatch.md --checker tests/performance/acm_dispatch.py`。两个路径相对案例目录，候选和 `--out` 相对调用目录。已有校验器若不能处理大样例，可直接进入候选模式，此时样例按题面答案核对。
- C++ 使用 GCC 或兼容 Clang 的驱动，按 `--cxx`、环境变量 `CXX`、`g++` 顺序查找。可传完整路径或命令名，例如 `--cxx g++`。Python 使用当前解释器的隔离模式。只支持单文件程序。每个输入独立启动进程，默认编译 60 秒、单次运行 8 秒，可调 `--build-timeout` 和 `--timeout`。压力计时包含进程启动及输入输出，排除编译。
- 标准输出为 JSON，失败退出码非零。可用 `--out` 保留私有报告，不覆盖已有文件。随机反例可用 `--seed N --rounds 1` 重跑。候选失败时检查 `current` 和 `error`。不要把超时、编译失败或无效校验器当作算法反例。
- `current.first_difference.token_1based` 是第一个不同的输出项，从 1 计数。`expected` 和 `received` 各显示至多 160 字符加省略号，`null` 表示该侧已结束。`expected_count` 和 `received_count` 为两侧总项数。多次压力测试失败时同时看 `current.trial`。
- `--statement-sha256` 取自交接时 `pack` 输出的 `statement_sha256`，另一个 `sha256` 对应整个 ZIP。跨会话从私有记录读取。题面指纹不符时会在加载校验器或执行题解前停止。没有原指纹时可省略此参数并说明证据缺口。不要用新打包的指纹代替原始交接证据。
- `--real` 与 `--large` 可同时使用。通过的回放按生成顺序记入 `real` 数组，指纹分别按 UTF-8 输入原文和用单个空格连接的预期输出项计算。在私有记录保留序号到输入来源的映射。回放答错时省略输入原文，输出预览和进程诊断仍可能含私有数据。
- 临时工作目录只隔离常规产物，无法阻止网络、访问绝对路径、恶意写入或派生进程。只运行已审阅可信的校验器、源码和命令。无法确认可信时做静态分析，或在已有受限环境内执行。

## 工程 A/B 对照

完成对照后查看 `costs.metrics` 的配对差值、最差退化、超限余量和退化轮数。预计回本次数、资源预算、多轮参数搜索和 HTML 报告见[成本与搜索说明](search.md)。

对记录好的原始 JSON 使用 `python -X utf8 -B $ab compare plan.json --out result.json`。计划中每对始终按旧、新排列，文件相对计划目录，也可以直接提供对象。先后运行顺序另行记录。

```json
{
  "invariants": ["workload_sha256", "result.trace", "result.count"],
  "metrics": {"frame_ms.p95": "lower", "throughput": "higher"},
  "min_gain_pct": 1,
  "pairs": [["old-1.json", "new-1.json"], ["old-2.json", "new-2.json"]]
}
```

如需自动计时，使用可信的、本身会测量性能并在最后一行输出单个 JSON 对象的命令。用下面的计划替换上面的计划，明确加上 `--run` 才会执行。默认两轮按 AB、BA 交替。示例中的命令、输入和字段按项目调整。

```json
{
  "invariants": ["workload", "digest", "segments"],
  "metrics": {"frame_ms.mean": "lower", "frame_ms.p95": "lower"},
  "baseline": ["python", "-B", "bench.py", "--variant", "old"],
  "candidate": ["python", "-B", "bench.py", "--variant", "new"],
  "cwd": ".",
  "rounds": 4,
  "timeout": 240
}
```

命令按参数数组执行，不经 shell。默认在各自临时目录运行，指定 `cwd` 时相对计划目录。用户数据、缓存和临时目录环境变量指向一次性目录，基准程序仍须自行控制其他写入。输出的测量值必须是有限非负数。先核对每对输入和结果不变量，字段缺失或不同即失败。正百分比代表改善，零基线或只有一对时不给稳定趋势。至少两对且每对均改善并达到门槛才标记 `consistent_gain`。这只是方向一致性检查，不作显著性保证。`invariants_match` 仅表示对照结果一致。按各场景、主指标和退化项分别判断，不能用局部加速掩盖整体变慢。

### 保存并复算实测数据

```powershell
python -X utf8 -B $ab compare plan.json --run --record pairs.json --out summary.json
python -X utf8 -B $ab compare pairs.json
```

`--out` 保存报告，`--record` 仅配合 `--run` 使用，两者须指向不同的新文件。所有轮次核对通过后才写入存档。存档保留两侧最后一行的**完整 JSON 对象**，包括未列作指标的字段，以及原计划指纹、对照规则和执行顺序。不复制计划的执行命令。原始输出可能含本机路径或敏感数据，只存入私有位置。

存档中 `pairs` 默认按旧、新排列。启用 `control` 后还有第三项旧版复测。`orders` 单独记录实际先后。离线复算省略 `--run`，核对其 `plan_sha256` 与实测报告的 `recording.sha256` 一致，再比较 `pairs`、`metrics` 和已有的 `evidence`、`guards`。若调整门槛或增加不变量，另存一份并标明是事后分析。
