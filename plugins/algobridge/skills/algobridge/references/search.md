# 资源成本、参数搜索和离线报告

[English](search.en.md)

沿用[本地工具](commands.md)的 `$ab`。三个入口均使用 Python 3.9+ 标准库。单次工程对照继续使用 `compare`。已有多个可信实现或可调参数、基准能输出稳定的输入和结果指纹时，可把一组候选交给 `tune.py`。它只组合列出的参数，不编写源码、不外发请求、不切换项目版本。涉及真实产品的修改仍按用户授权另行处理。

## 解读每轮成本

`compare` 完成对照后会给出 `costs.metrics`。所有方向都用“候选减基线”的逐轮差值中位数 `median_delta`，单位沿用原指标。正号表示数值增加。改善率 `median_paired_gain_pct` 则用正号表示变好。不要把两个中位数简单相减当作配对差值。

- `regressed_rounds` 是按优劣方向变差的轮数。`worst_loss_pct` 表示最差一轮的退化幅度，全部不退化时为 0。`margin_pct` 等于允许退化减去实际最差退化，负数表示超限。缺少上限或有零基线时余量为空。有上限而基线为零时沿用原来的违规判定。
- 要检查 P95、内存、吞吐或积压，基准须实际输出这些量。把它们写入 `metrics`，需要硬上限的项目再写入 `max_loss_pct`。脚本不会推测未测的资源。
- 预计需要多少次才能抵消一次性开销时，在计划中加 `cost_model`。`time_ms` 指向一个越低越好的毫秒指标，通常选完整耗时。`expected_runs` 是预估使用次数。下例的成本和人工工时均为演示假设。

```json
{
  "cost_model": {
    "time_ms": "total_ms",
    "expected_runs": 1000,
    "setup_ms": 200,
    "extra_ms_per_run": 0,
    "engineering_hours": 3,
    "max_engineering_hours": 4
  }
}
```

每次净节省等于配对耗时降幅中位数减去 `extra_ms_per_run`。累计净节省再乘以使用次数并扣除 `setup_ms`。只填计时区间外的成本，避免重复扣除。每次净节省为正时，回本次数取一次性开销除以每次净节省后向上取整。否则没有回本次数。这里是按典型单次值作的情景估计，不提供总量的概率保证。

人工投入可包含开发、评审和预计维护时间，单列小时数，不折算成 CPU 时间。提供工时上限时须填估计值。累计净节省不为正或超过工时上限时，`costs.projection.blocks` 记录原因。主指标仍可能判为 `gain`，此时搜索暂缓该候选，历史不接受 `keep`。未配置模型时只按实测结果和退化限制判断。

## 设定搜索范围

例如可信的 `bench.py` 接受实现名称和批量大小。它必须对同一固定负载输出末行 JSON，包括 `input_sha256`、`result` 和下面的三个数值指标。把演示值换成工程的验收条件。将计划与所需文件放到同一目录，另存为 `search.json`。

```json
{
  "command": ["python", "-B", "bench.py", "{method}", "{batch}"],
  "files": ["bench.py", "input.json"],
  "start": {"method": "scan", "batch": "1"},
  "space": {"method": ["scan", "index"], "batch": ["1", "4", "16"]},
  "comparison": {
    "invariants": ["input_sha256", "result"],
    "metrics": {"total_ms": "lower", "p95_ms": "lower", "peak_bytes": "lower"},
    "min_gain_pct": 5,
    "max_loss_pct": {"p95_ms": 5, "peak_bytes": 2},
    "rounds": 12,
    "control": {"primary": "total_ms", "max_rounds": 24},
    "timeout": 30
  },
  "budget": {"max_trials": 5, "patience": 3, "max_launches": 434, "seconds": 300}
}
```

1. **固定输入。** `files` 只列计划目录内的可信文件，相对路径保留。逐个审阅命令、参数和依赖。参数名用字母、数字或下划线，首字符不能是数字。每个占位符单独占一个参数，命令首项固定。每组候选写成互不重复的非空字符串，必须包含起始值。把算法选择和其他开关显式列出，不从基准输出读取后续命令。
2. **指定指标。** `comparison` 使用[重复基线对照](experiments.md#重复基线对照)，可加上面的 `cost_model`。所有试验沿用同一输入、结果、验收门槛和假设。若候选的前置成本不同，分开制定计划。不同的负载也应分开。
3. **预算。** `max_trials` 只计探索候选，另允许一次最终复测。`patience` 限制连续未保留的探索次数。`max_launches` 和 `seconds` 覆盖两次原始基线检查、探索及最终复测。最坏启动次数为 `2 + 3 × max_rounds × (max_trials + 1)`。超时取单进程上限和剩余时间中较小的值。文件复制、清理、写报告等开销可能让总墙钟时间略超预算。
4. **预览与执行。** 不加 `--run` 只校验计划并显示起点、范围、预算和输入指纹。确认内容可信后才执行。每次启动重新复制列出的文件到临时工作目录，缓存等环境变量也指向临时目录。依赖预装的解释器和系统库。临时目录无法限制恶意程序或写死的绝对路径。只用不修改外部状态的本地基准。

```powershell
$tune = Join-Path (Split-Path $ab) 'tune.py'
$hist = Join-Path (Split-Path $ab) 'history.py'
$report = Join-Path (Split-Path $ab) 'report.py'
python -X utf8 -B $tune cases/order/search.json
python -X utf8 -B $tune cases/order/search.json --run --out cases/order/attempt-01
python -X utf8 -B $hist check cases/order/attempt-01/history.jsonl
```

## 如何决策和回退

- 首次探测固定原始基线的输入和结果指纹。按 `space` 的书写顺序，从当前保留配置出发，每次只改一个参数，不重测已经探索的组合。通过后立即从新配置继续。没有新邻居、连续无改善或探索次数到顶时结束探索。这是局部搜索，可能错过需要同时改变多项的组合。
- 候选结果不同、退化超限或主指标判定退化时淘汰。证据不足或经济假设不满足时暂缓。仅当主指标 `gain` 且全部限制通过时才保留该探索步骤。原始基线指纹变化、重复基线不一致或程序报错时终止搜索。
- 有胜出候选时另起一组全新测量，直接与起始版本对照，避免只报告探索时的最佳值。最后再次运行起点核对不变量。最终复测失败、预算耗尽或基线核对失败时 `selected` 沿用起点。独立复测仍用同一负载，不能替代新的验收场景。
- 查看 `summary.json` 中的 `selected`、`confirmed`、`baseline_rechecked`、`stop` 和 `launches`。只有 `confirmed = true` 才推荐该候选。`completed` 也可能意味着没有可推荐的候选。执行中断或总预算不足会返回非零退出码。首次探测就失败时可能没有日志，先看终端和摘要。
- 每轮报告、能复算的内联存档、生成的原计划与输入副本保存在新目录。`history.jsonl` 固定各轮证据。保存 `head` 到独立的交接文档。需要恢复结论时核对附件与头指纹后读取摘要。重跑请用新目录。迁回产品之前复查外部依赖、场景覆盖和撤销方法。

## 离线 HTML

```powershell
python -X utf8 -B $report cases/order/attempt-01 --out cases/order/search.html --title '目录遍历参数搜索'
python -X utf8 -B $report cases/order/history.jsonl --out cases/order/decisions.html --title '方案取舍'
```

传入搜索目录可展示最终选择、预算消耗和探索顺序。选型看最终复测，探索阶段的回本估计仅用于筛选。直接传[私有历史](history.md)可混合展示验解、失败记录和工程测量。两个入口都支持 `--expect-head`。先检查哈希链及附件，再生成新文件。页面离线可读，展开每次对照查看成本和指纹。附有内联存档且全程只有一组不变量时，还会核对各侧的组合指纹并列出输入与结果对象的 SHA-256。原计划、报告及手写原因按私有资料管理，HTML 不进公开题包。
