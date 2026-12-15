# 从假设到源码试验

[English](source.en.md)

用户要继续实际优化且可以在新副本中验证时，按本页操作。若只需评价或只需生成补丁，交付对应内容即可。已有实现之间切换优先用[参数搜索](search.md)。这里由 Codex 阅读瓶颈和上轮证据、写一份新的完整候选源码。`evolve.py` 负责冻结、对照、记录、迁入私有副本和回退。它不会自行调用模型，也不写回原项目。

## 开始前

- 只选一个可替换的 UTF-8 文本文件。确认表达的行为、输入边界、顺序、可接受开销及独立答案。修改依赖、改协议或跨文件重构要另行设计试验。
- 固定一组实际负载。准备独立于候选的检查，覆盖真实输出、反例、随机和边界。另保留工程原有的验收命令，在基线和最终迁回时运行。预先约定主指标、最小收益、资源上限、时间和试验次数。
- 在计划旁放可信基准。它以项目根目录为工作目录，标准输出最后一行给出 JSON。把输入和完整有序结果的摘要放在 `invariants`，每轮核对。候选源码指纹另记在计划里，不列为两侧相同的字段。不要让候选自行报告正确性或伪造计时。
- 审阅全部命令、基准、原项目相关文件及即将执行的候选。仅运行可信的本地程序，不下载依赖，不运行未经审阅的外部来件。临时目录无法隔离恶意代码、绝对路径写入或网络访问。用相对路径指向副本文件，别在命令里写原项目路径。

## 最小计划

下例 `src/parser.py`、`tests/test_parser.py` 和 `data.txt` 来自 `--project` 目录。`harness` 中的 `bench.py` 和 `check.py` 来自计划目录。二者都按相对路径复制进新目录，不能重名。各个命令按参数数组执行。`check` 和 `accept` 用退出码判定，非零表示失败。`command` 用于实际计时。需要高级成本模型时见[资源成本](search.md)。

```json
{
  "files": ["src/parser.py", "tests/test_parser.py", "data.txt"],
  "target": "src/parser.py",
  "harness": ["bench.py", "check.py"],
  "check": ["python", "-B", "check.py"],
  "accept": ["python", "-B", "-m", "unittest", "discover", "-s", "tests"],
  "command": ["python", "-B", "bench.py"],
  "comparison": {
    "invariants": ["input_sha256", "result_sha256"],
    "metrics": {"parse_ms": "lower", "peak_bytes": "lower"},
    "min_gain_pct": 5,
    "max_loss_pct": {"peak_bytes": 5},
    "rounds": 12,
    "control": {"primary": "parse_ms", "max_rounds": 24},
    "timeout": 10
  },
  "budget": {"max_trials": 3, "patience": 3, "max_launches": 299, "seconds": 180}
}
```

每轮只和同一初始实现对照。第一个通过的候选进入最终复测，不继续挑最高分。最大试验次数取 `max_trials` 和 `patience` 的较小值 N。最坏进程数为 `7 + (N + 1) × (1 + 3 × max_rounds)`。七次额外启动包括开始的两次检查与一次探测、复测后一次原版探测、迁回后两次检查与一次探测。时间预算累计各命令执行实验的时间，不计轮间 Codex 分析和写代码的时间。回退不受测量预算限制。

## 工具链与验收

涉及外部运行时或编译器时，命令的第一项可写成 `@名称`。在 `init` 预览和执行时都传 `--tool "名称=可执行文件路径"`，可重复传入不同工具。核对路径和 SHA-256。`trial`、`finish` 执行前会复查绑定。编译器另行调用的链接器、系统库和环境变量仍依赖本机，重要版本应纳入基准输出。普通命令名继续由系统查找。

Godot 等进程有时正常退出却没有完成目标检查。下例给出计划中可替换的字段。`expect` 要求对应命令成功退出，且标准输出最后一行与标记吻合。测试应在全部断言完成后再打印标记。

```json
{
  "check": ["@godot", "--headless", "--path", ".", "--script", "res://bench.gd", "--", "check"],
  "accept": ["@godot", "--headless", "--path", ".", "--script", "res://tests/routing.gd"],
  "expect": {"check": "PASS 1200 planner cases", "accept": "PASS 9864 routing checks"},
  "command": ["@godot", "--headless", "--path", ".", "--script", "res://bench.gd"]
}
```

需要构建单个独立程序时可用以下字段。先审阅编译参数和所有输入。`build.argv` 首项用绑定的编译器，输出位置用一个独立的 `{output}` 参数。`command` 首项为 `@artifact`。检查命令也可直接使用该产物。

```json
{
  "build": {"argv": ["@cxx", "-std=c++17", "-O2", "-static", "bench.cpp", "-o", "{output}"], "timeout": 45},
  "check": ["@artifact", "check"],
  "accept": ["@artifact", "holdout"],
  "expect": {"check": "PASS check", "accept": "PASS holdout"},
  "command": ["@artifact", "measure"]
}
```

起点构建一次。探索与独立复测每批分别构建候选和原版，批内复用，重复基线也用原版产物。迁入后再从副本构建。最大启动数在上式基础上增加 `2 + 2 × (N + 1)`。每次构建占用时间和启动预算，独立记录耗时与程序指纹，算法计时不含编译。编译器拒绝候选或候选检查未通过时，记录淘汰且不计时。超时、工具漂移或缺失产物需要检查环境。正常退出会清理临时程序。仅适用于单个独立可执行文件，不搬运动态库或其他构建目录。

## 由 Codex 逐轮执行

沿用[本地工具](commands.md)的 `$ab`。下面为 PowerShell。试验目录用尚不存在的新路径，放在原项目之外。`--run` 省略时只做预览。

```powershell
$ev = Join-Path (Split-Path $ab) 'evolve.py'
$run = 'cases/parser/run-01'
python -X utf8 -B $ev init cases/parser/plan.json --project path/to/project --out $run
python -X utf8 -B $ev init cases/parser/plan.json --project path/to/project --out $run --run
python -X utf8 -B $ev status $run
```

1. **提出假设。** `ready` 时查看 `base` 中的原始实现和上次报告，找一个可以被反例或数据否定的机制。把本轮预期、可能退化的输入和适用边界写下来。始终从初始源码出发，在运行目录以外的新文件写完整实现，不改基准、输入、清单或验收程序。
2. **审阅差异。** 预览统一差异和原始字节 SHA-256，仔细检查每一处改动。确认可信后才传 `--run` 和刚才看到的指纹。不可自动执行下一份未审阅来件。此处保留字节，换行转换或 BOM 也会改变指纹。
3. **读取结论继续。** `ready` 说明仍可试。查看 `last_report` 的首个分歧、资源或噪声区间。先缩小反例，提出真正不同的假设，再自行写下一份候选，直到通过、用完预算或确实没有有据可依的改动。不要换种子、降门槛或把测试答案硬编码进实现。每次记录末条 `head`，后续可用 `--expect-head` 锁定交接点。
4. **确认与迁回。** `qualified` 时执行 `finish`。它重新运行检查和全新的对照，再核对起始基线。通过后才在 `project` 中建立工程副本，原子替换指定文件，重新运行 `check`、`accept` 和基准探测，检查输入、结果和文件哈希。`applied` 表示副本验收成功。`not_confirmed` 表示复测没有通过，不采纳。`stopped` 或 `failed` 时保留证据，检查预算或故障，不擅自开启下一批。
5. **核对回退。** 迁回步骤异常时自动恢复本次改动。主动验证恢复时先查看 `rollback` 预览，随后执行并确认 `restored_sha256` 与 `original` 相等。若目标已被其他人修改，状态为 `restore_blocked`，保留现场，不覆盖新内容。回退只处理目标文件，其他文件的漂移会在 `status` 报告。不在真实工程执行重置或回滚。

```powershell
$review = python -X utf8 -B $ev trial $run cases/parser/proposal.py | ConvertFrom-Json
$review.diff
# 读完候选并核对完整差异后再继续
python -X utf8 -B $ev trial $run cases/parser/proposal.py --sha256 $review.sha256 --hypothesis '先判缩进再解析候选声明' --run
# 只在 qualified 时执行
python -X utf8 -B $ev finish $run --run
python -X utf8 -B $ev status $run
# 需要撤回这次副本变更时执行
python -X utf8 -B $ev rollback $run
python -X utf8 -B $ev rollback $run --run
python -X utf8 -B (Join-Path (Split-Path $ab) 'report.py') $run --out cases/parser/report.html
```

## 交接与故障

`manifest.json` 固定计划和输入指纹，`base` 是原始快照，`state.json` 保存进度与预算。`history.jsonl` 关联每份候选、差异、报告和可复算的测量存档。日志中的 `keep` 只表示该轮证据通过，最终以副本验收和状态为准。验证采用[只追加的历史](history.md)。可用 `bridge.py compare` 离线读取 `measurements.json`。源码试验的 `plan.json` 需要额外装入对应候选，不能直接用 `compare --run` 重跑。

### 中断恢复

`status` 有 `pending` 时，先确认原调用和它启动的子进程已经退出。`.evolve.guard` 和 `history.jsonl.guard` 是常驻锁文件，系统在调用者退出时释放锁，勿手动删除。先预览处置。有独立保存的上次提交指纹时，用 `--expect-head` 锁定该值。没有首条记录时省略此参数。

```powershell
python -X utf8 -B $ev status $run
python -X utf8 -B $ev recover $run
python -X utf8 -B $ev recover $run --run
python -X utf8 -B $ev status $run
```

- `complete_record` 表示已有完整报告和待写入记录。`head` 是中断前已提交的末条指纹，`journal.head` 是补写后的预期指纹。先核实 `present_bytes` 和 `missing_bytes`。执行时再次验证旧日志、附件、原计划和决策，复算完整测量。仅在尾部字节与已登记记录的开头完全一致时补齐缺失后缀。若已写完整，只同步状态。再次中断可以重新预览。试验计数只结算一次。
- `await_finish` 或预览中的 `await_finish: true` 表示复测已通过且尚未创建副本。恢复得到 `confirmed` 后，检查更新后的 `head`，执行 `finish` 预览，再以 `finish $run --run --expect-head $head` 继续。仍要复查起始基线、迁入和重新验收。编译型项目会重建原版程序，占用一次额外启动和相应时间。恢复本身不执行项目代码。
- `skip_trial` 保留未完成目录，计一次尝试，记住候选指纹。若预算充足，在下一编号试新候选。每次启动前先登记次数和本次超时上限，正常完成后结算实际时间。被强制结束时保守扣除已登记的时间。
- `restore` 只处理副本的目标文件。它仍是本次候选时恢复原版，已经是原版时复核指纹。存在第三方改动时拒绝覆盖。即使预算用完也可以恢复。恢复记录留在 `state.json` 的 `interruptions`，未完成验收不能算通过。
- `stop` 用于中断的初始化、没有可核实记录的复测或已经遗留部分副本的准备阶段。遇到旧版 `.evolve.lock`、`history.jsonl.lock`、附件损坏或日志尾部出现无法核实的字节，保留现场核查。不要重写日志、直接续跑或把半成品当作基线。
- `build_cleanup` 列出当前系统临时目录下登记过的构建产物。预览标为 `removable` 的程序经路径和指纹复查后可清理。`removed` 表示已移除，`preserved` 表示保留待核查，`absent` 表示当前路径下未找到。仅移除匹配的程序和相应空目录。中断时尚未登记的文件、其他临时目录和人工改动要另行核对。

## 离线交接

完整副本只保存在本地。至少有一条日志且无未完成操作时，可以导出到会话外的新目录。下例 `$head` 取自上次核对的日志末条，接收端的 `$stateHash` 取自导出返回的 `state_sha256`，需在交接目录之外保存。

```powershell
$handoff = Join-Path (Split-Path $ab) 'handoff.py'
python -X utf8 -B $handoff export $run --out cases/parser/evidence --expect-head $head
python -X utf8 -B $handoff check cases/parser/evidence --expect-sha256 $stateHash
python -X utf8 -B (Join-Path (Split-Path $ab) 'report.py') cases/parser/evidence --out cases/parser/review.html --expect-head $head
```

`check` 复核状态、日志链、附件和原计划，逐份复算已完成的测量。`entries` 包含失败轮，`replayed` 只统计测量存档。无需启动原项目、工具链或候选。把 HTML 放在精简目录外，多余文件会使校验失败。存档不含 `base`、`project` 或编译产物，不能原地续跑或回退。哈希用于检查一致性，不能证明来源。候选、差异、绝对路径、诊断和结果仍属私有资料。

准备将结果用于当前版本时，给 `check` 加 `--project path/to/project` 比较原项目输入。加 `--plan cases/parser/plan.json` 比较计划内容和计划旁的基准文件。只对显式指定的位置做只读比较。`input_drift` 和非零退出码表示存档已通过复核，但 `changes` 列出的输入有变化或缺失。按新版本另建快照，不把旧计时当成新版本实测。
