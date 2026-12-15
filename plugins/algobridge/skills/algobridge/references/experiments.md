# 多解验收与小幅性能改善

[English](experiments.en.md)

沿用[本地工具](commands.md)中的 `$ab`。简单的单解验算和已有双边对照可以继续使用原命令。

## 冻结测例并留出独立验收集

先确定题面、校验器、真实回放及资源预算。把容易反复调试的反例放入 `edge_cases()`。另在本地可信校验器中实现 `holdout_cases()`，用不同的构造或未用过的轨迹生成一组确定性小输入，逐个返回字符串或 `(data, expected)`。冻结时用 `oracle` 复核。只换种子容易遗漏同一类边界，应检查两组的覆盖差异。

```powershell
python -X utf8 -B $ab verify cases/order --freeze private-suite.json --holdout --seed 20991 --rounds 500 --large --trials 3
```

- 只在计划要用真实回放或大数据时分别加 `--real` 或 `--large`。冻结时会调用对应生成器并记录答案指纹，大数据和真实答案由本地作者独立核实。C++ 候选需在冻结和每次验解时显式指定同一个 `--cxx`。清单中的路径不会充当命令。
- 保存冻结报告中的 `suite_sha256`，将清单、校验器和验解报告留在私有目录。清单只保存测试配置、关键程序和逐例指纹。输入按 UTF-8 原文计算，预期输出按单空格连接的 token 计算。去重另将 CRLF 转 LF 并去掉末尾一个换行。留出集不得为空、重复或复用开发输入。语义等价和覆盖范围仍需人工复核。
- `--suite` 读取原设置，冲突的命令行设置会报错。启动前核对题面、校验器、验解脚本、Python 版本及可执行文件、平台和可选编译驱动。每组数据先核对生成顺序、输入及答案指纹，再传给题解。清单无法固定机器负载、所有依赖、系统库和编译器后端。换环境或改规则时另冻一份，重验所有候选。

先用 `inspect` 逐份审阅。确认可信后，使用审阅结果的源码指纹。示例中的 `$one` 和 `$two` 为两份已检查的 Python 源码的 `inspect` 结果对象。

```powershell
python -X utf8 -B $ab verify cases/order a.py --sha256 $one.sha256 --suite private-suite.json --out a-work.json
python -X utf8 -B $ab verify cases/order b.py --sha256 $two.sha256 --suite private-suite.json --out b-work.json
python -X utf8 -B $ab results private-suite.json a-work.json b-work.json
```

开发阶段只运行工作集。选定参加最终验收的全部源码后，再分别加 `--holdout` 复跑，另存新报告。不要看完一份的验收结果再调整另一份候选。

```powershell
python -X utf8 -B $ab verify cases/order a.py --sha256 $one.sha256 --suite private-suite.json --holdout --out a-final.json
python -X utf8 -B $ab verify cases/order b.py --sha256 $two.sha256 --suite private-suite.json --holdout --out b-final.json
python -X utf8 -B $ab results private-suite.json a-final.json b-final.json --out final-summary.json
```

`results` 只读本地可信报告，拒绝混用清单、混用阶段或重复源码。`summarized` 表示汇总完成，逐份看 `candidates[].status`。保留失败记录，仅对通过者列出大数据进程耗时中位数。批次顺序和启动开销会影响计时，工程选型另做交替对照。记录每轮假设、报告指纹和取舍，保留旧报告。

留出验收失败时隐藏输入、输出、编号及程序诊断。`wrong answer` 才表示答案不同，`verification error` 需先排查运行和夹具。要调试失败用例时将其转入工作集，重新设计独立留出集。脚本不会禁止重复验收，指纹也不能防止有人同时修改清单和报告。只在本地运行可信代码，留出数据仍会作为标准输入传给候选。

## 重复基线对照

普通 `compare` 只检查每对的一致性和变化方向。需要量化本地计时波动时，在既有实时计划中增加以下字段。主指标和限制项都要在 `metrics` 中声明。数字仅为示例。

```json
{
  "rounds": 12,
  "control": {"primary": "total_ms", "max_rounds": 24},
  "min_gain_pct": 5,
  "max_loss_pct": {"peak_bytes": 2, "p95_ms": 3}
}
```

1. 审阅测量命令，固定输入和输出不变量，按需在基准内预热。每轮 A 和 C 都执行原版命令，B 执行候选。六轮内轮换所有排列，各侧在每个位置出现两次。三侧不变量都要一致。上例最多启动 72 个进程，单次超时按原计划。优先选完整六轮的倍数。
2. `rounds` 是首个判定点。主指标明确改善或退化时结束，证据不足时一次性补到 `max_rounds`。后者默认等于前者。基线或复测为零时百分比不可用，停止并标为 `insufficient`。没有 `control` 不会多跑基线。存档的 `pairs` 每轮固定为 `[A,B,C]`，`orders` 记录实际顺序。离线复算不追加命令。
3. 每轮沿用原配对改善率，越低越好取 `100 × (A-B) / A`，越高越好反向。噪声取 `100 × |A-C| / A`。分别对这两个量的中位数计算区间，每轮只算一个观测。不能把同进程内的多帧或多次重复当成多轮。
4. `evidence.looks` 保留各次判断。只有改善区间下界高于噪声上界且达到最低收益时判 `gain`。改善区间上界低于负噪声上界时判 `loss`。其余判 `inconclusive`，轮数不足以构造区间时判 `insufficient`。两者都不能当作没有差异。
5. `max_loss_pct` 可独立使用，按每轮 A/B 核对允许的退化上限，超过上限或零基线记入 `guards.violations`。任一违规都会把主指标的 `gain` 改为 `evidence.verdict = guard_failed`。`status = invariants_match` 和进程成功退出只说明完成对照。不能仅凭这个字段采纳变更。

**区间方法**　`median_sign_v1` 使用[中位数符号检验区间](https://www.stat.umn.edu/geyer/f07/5601/examp/sign.html)。假设各轮独立、同分布，在排序后的 n 个观测中取第 k 至第 n−k+1 个值。选最大的 k，使公平硬币 n 次正面次数小于 k 的概率乘 2 不超过 `0.05 / (2 × 计划判定次数)`。同时为改善和噪声以及预定的最多两次查看分配误差预算。只有一次判定至少需要 7 轮，两次判定至少需要 8 轮。无需随机重采样。观察到系统漂移、后台竞争或场景变化时应分开复测。95% 的目标覆盖范围只涉及预先选定的主指标，未覆盖反复换指标、跨候选挑选最佳结果或持续窥视数据。

实测存档和复算方法见[命令说明](commands.md#保存并复算实测数据)。
