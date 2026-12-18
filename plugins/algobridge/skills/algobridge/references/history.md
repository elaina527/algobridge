# 只追加的私有实验历史

[English](history.en.md)

跨轮比较或需要在中途交接时使用。每条记录关联一个本地 `verify --out` 或 `compare --out` 报告，记录假设、决定、原因和相关文件的 SHA-256。脚本只读既有证据和追加日志，不执行题解、测量命令或版本回退。沿用[本地工具](commands.md)里的 `$ab`。单次简单验算可以继续记在 `private.md`。

## 保存一轮

先在日志所在目录或其子目录放好各轮独立的报告和附件。参数路径相对当前工作目录，日志中只存相对日志目录的路径。要跟踪源码、计划或轨迹变动，先保留当时的文件副本，用 `--artifact` 逐个固定。下轮使用新文件名。不要把会继续改写的工作文件作为历史附件。

下面假定已有[冻结验收](experiments.md)的清单和报告，以及一次有重复基线的 `compare --run --record` 的存档与报告。用自己的实验假设、数据与理由替换示例。

```powershell
$hist = Join-Path (Split-Path $ab) 'history.py'
$log = 'cases/order/history.jsonl'
python -X utf8 -B $hist add $log --hypothesis '按活跃区间结算能覆盖重入' --decision keep --reason '独立留出通过，保留题解思路' --report cases/order/accepted.json --artifact cases/order/suite.json
python -X utf8 -B $hist add $log --hypothesis '按区间结算降低回放开销' --decision keep --reason '超过预定阈值且没有退化超限' --report cases/order/measured.json --artifact cases/order/triples.json --artifact cases/order/plan.json
```

| 决定 | 适用条件 |
|---|---|
| `keep` 题解 | 只表示保留题解。要求 `acceptance` 通过，附上同一冻结清单，按 `results` 复核完整性。 |
| `keep` 工程对照 | 主指标须为 `gain` 且无退化超限，若有[成本模型](search.md)也要通过。附上对应的完整内联测量存档。脚本离线复算并核对每轮数据、成本、指标、判定与限制项。接入或发布另按项目要求处理。 |
| `discard` | 记录淘汰依据、反例或应撤销的范围。区分答案错误、夹具变化及运行失败。 |
| `defer` | 依据不足或权衡未定时，写明缺什么数据。双边对照仍可保存，无法直接确认受控收益。 |

实时报告含 `recording` 时，三种决定都要附上对应存档。离线 `compare` 的报告用原内联存档作为附件。另用 `--artifact` 附上当轮的原始测量计划，便于核对命令与实现。脚本按指纹找附件，不跟随报告里给出的文件名。失败报告没有录制文件时可以直接记录。其他附件只锁定字节，题解、工程实现与计划的对应关系要人工核对。

## 交接和复核

```powershell
python -X utf8 -B $hist show $log
$checked = python -X utf8 -B $hist check $log | ConvertFrom-Json
if ($LASTEXITCODE -eq 0) { $checked.head; $checked.plans; $checked.independent_review }
```

`check` 同时返回[独立优化复审](commands.md#独立优化复审)建议。若 `independent_review.triggers` 含 `plateau`，先核对最近两次改动是否针对同一热点、负载和目标，再结合剩余耗时决定是否重新出题。该建议不改变原判定、不启动求解。仅凭日志无法判断原实现是否最优。

- `show` 只验证日志格式、顺序和哈希链，附件丢失时仍可回看。`check` 另逐个复查报告与附件字节。`add` 通过同名 `.guard` 文件加系统独占锁，检查后追加一行，已有记录不改写。进程退出时系统释放锁，保留空的 `.guard` 文件。旧版遗留的 `.lock` 仍会阻止写入。
- 源码试验由 `evolve.py` 在写入前登记完整记录。中断时按[中断恢复](source.md#中断恢复)核对并补写。单独执行的 `history.py add` 和参数搜索没有这份登记。出现不完整记录时，先确认没有其他写入者，保留现场，从可信副本恢复。不要直接修改或截断日志。
- 交接时看 `check` 返回的 `plans`。实时报告按计划摘要匹配，离线报告先匹配存档，再用其中的 `source_plan_sha256` 查找同条记录里的计划。`matched` 表示计划文件对应，仍要审阅源码版本和参数。`unavailable` 表示缺少对应文件或来源，能复算的数字可以保留，此时不能据此断言运行了哪种实现。若已有附件被删改，整次检查会失败。
- 在单独的交接记录保存末条 `head`。下次在 `check`、`show` 或 `add` 加 `--expect-head <保存的值>`，能发现完整尾行被删或交接后已有他人追加。只在成功追加后更新保存值。哈希链无法证明来源，也无法防止同时篡改所有副本。
- 受控对照记录的 `baseline_shift_pct` 比较前半和后半各自全部 A、C 主指标观测的中位数。取后半减前半，除以前半，乘 100。奇数轮跳过中间轮，前半为零时返回空值。正值表示数值上升。这个量用来识别跨轮漂移，不参与 `gain` 判定。混合不同负载时应先分组。
- 仅使用本地可信文件。自动摘要不复制原始输入、命令和错误全文，手写的假设、原因及文件名仍可能包含项目细节。日志与附件均留在私有目录。
