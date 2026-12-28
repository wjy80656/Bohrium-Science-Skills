# Window Watch · 最新文献发现与追踪

出版、入库和研究者首次看到论文是三个不同的时间点。Window Watch 只对可观察到的变化作出提醒，并让失败的数据流保留自己的进度，不阻塞其他库。

[方法与示例](SUBMISSION.md) · [Agent 执行指南](SKILL.md) · [输入结构](example.json) · [Python 实现](watch.py)

## 方法原理

**本地批次。** 若只有导入批次而没有日历时间，传入 `topic` 和按顺序排列的 `snapshots`，每批为 `{id,status,items}`，每项含 `id,work,kind,revision,at`。逐批比较首次观察、重新出现、共同记录、未再观察和版本事件。上一完整批次作为差分基线，不从缺页推断删除。此模式只做增量识别。

**窗口与状态。** 把带时区的导入时间统一到 UTC。默认主窗 `[start,end)`，回看区间 `[start−lookback,start)`。以 `topic + work + kind + revision` 的 JSON 数组作为事件键，跨库复现同一事件时只形成一条提议。`work` 代表经核对的作品，`revision` 代表具体版本或通知，二者不能混用。

**独立推进。** 每个 feed 单独记录水位。失败、时间缺口或待核输入会冻结相应水位；成功流只能向前移动。`next_state` 可作为下轮 `prior`。同窗应用该状态再次运行，新提议应为零。撤稿优先于普通更新，`superseded` 记录被抑制的提醒。

## 快速复现

Python 3.9+ · 标准库 · 本地运行

```sh
python3 -B watch.py example.json report.json
```

**输出示例**　4 行导入中，`a1` 和 `b1` 是同一事件，`a2` 为更正，`a3` 位于右端点。首轮提出 2 条提醒，B 流保持旧进度。将 `next_state` 作为 `prior` 再跑，提议降为 0，右边界记录留给下一窗。

这里的 `seen` 表示已处理，不表示成功投递；`delivery` 固定为未发送。提议与状态应一起保存。对待核版本先裁决再从原始 prior 重放。仅有局部导入清单时不能推断外部数据库收录时间。
