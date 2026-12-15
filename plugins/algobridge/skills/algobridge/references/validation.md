# 连续验证与跨设备复算

[English](validation.en.md)

## 连续运行

用户需要检查多轮稳定性时，先审阅本 Skill 自测代码。以下命令以 PowerShell 为例，`$s` 是本 Skill 的 `scripts` 目录。输出目录需存在，日志使用新路径。省略 `--run` 只预览。

```powershell
python -X utf8 -B "$s/soak.py" --seconds 600 --max-cycles 25 --out checks/session.jsonl --run
```

`--seconds` 是目标持续时间，在完整轮结束后判断。`--max-cycles` 限制轮数，提前达到上限会报告失败。不要用 `-O` 禁用断言。每轮在新临时目录内运行完整自测，检查预期失败、迁入和回退、中断记录、预算、应用结果和临时目录清理。每轮追加数据后落盘。中断后保留原日志，另用新路径重试。

只有最后一行 `event=passed` 才表示达标。`calls` 统计通过自测调用器运行的命令，`expected_rejections` 为其中预期被拒的子集。测试还会派生其他进程。`parent_traced_bytes` 只统计父进程由 Python 追踪的分配，无法代表所有子进程峰值。`handles` 可能为空。关注持续增长趋势，有限时长内稳定也不能排除泄漏。避免与需要安静环境的正式性能对照并行。

## 两类交接

需要核对候选、失败记录和源码变动时使用[私有交接](source.md#离线交接)。需要在另一台设备复算数值、检查比较器和独立验证本地 Python 时，可以生成精简 ZIP。不包含候选源码、原始输入、工程目录、历史命令或编译产物。仍包含指标名、数值、结果摘要及算法桥的 Python 代码，分享前检查内容，未获授权不发送。

1. 从已经检查过的历史中选择内联 `measurements.json`。先用 `history.py check` 或 `handoff.py check` 核对可信指纹。逐项审阅数据。配置文件形如 `{"case-01":{"file":"evidence/measurements.json","sha256":"原存档的完整 SHA-256"}}`。文件相对配置路径，使用简短、无敏感信息的英文标识。只支持内联数值测量，含人工成本模型的记录需另行审阅。
2. 运行 `python -X utf8 -B "$s/portable.py" cases.json` 预览。核对后增加 `--out replay.zip` 写入新文件。工具将原始不变量改为统一的 SHA-256，检查所有数值、成本、判定和轮次是否保持一致。将 ZIP 的 SHA-256 单独留存。
3. 在接收设备先用可信工具核对整个 ZIP 指纹，审阅包内脚本。运行 `python -I -S -B -X utf8 replay.zip --out receiver.json`。Python 3.9 或更高版本即可。程序只读取包中测量，在临时目录复算，再用本机独立计算区间和，结果一致才生成回执。目标文件不能已存在。
4. 用同一份已核对的 ZIP 执行 `python -I -S -B -X utf8 replay.zip --compare receiver.json`。回执只记录系统类型、解释器及版本、位数、结果指纹和判定。核对相同包的数值一致性，不凭回执判定物理设备身份。明确是否在另一台机器上实际运行过。

复算不代表在新设备重新测了性能。测量性能需在目标机独立冻结项目、工具和负载，重做对照，两个环境的数据分开保存。
