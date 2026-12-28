# Window Watch 1.0｜最新文献发现与追踪

## 好任务 · 要解决的问题

出版、入库和研究者首次看到论文是三个不同的时间点。Window Watch 只对可观察到的变化作出提醒，并让失败的数据流保留自己的进度，不阻塞其他库。

## 好作品 · 方法与使用

**本地批次。** 若只有导入批次而没有日历时间，传入 `topic` 和按顺序排列的 `snapshots`，每批为 `{id,status,items}`，每项含 `id,work,kind,revision,at`。逐批比较首次观察、重新出现、共同记录、未再观察和版本事件。上一完整批次作为差分基线，不从缺页推断删除。此模式只做增量识别。

**窗口与状态。** 把带时区的导入时间统一到 UTC。默认主窗 `[start,end)`，回看区间 `[start−lookback,start)`。以 `topic + work + kind + revision` 的 JSON 数组作为事件键，跨库复现同一事件时只形成一条提议。`work` 代表经核对的作品，`revision` 代表具体版本或通知，二者不能混用。

**独立推进。** 每个 feed 单独记录水位。失败、时间缺口或待核输入会冻结相应水位；成功流只能向前移动。`next_state` 可作为下轮 `prior`。同窗应用该状态再次运行，新提议应为零。撤稿优先于普通更新，`superseded` 记录被抑制的提醒。

### 最小调用示例

将本目录作为独立 Skill 加载，入口 [SKILL.md](SKILL.md)。也可在本目录直接运行。Python 3.9+ 标准库，Windows 可将 `python3` 换成 `python`，无需联网。输入为 UTF-8 JSON，使用独立的可写路径保存结果。

```sh
python3 -B watch.py example.json report.json
```

输入结构见 [example.json](example.json)。`feeds` 包含库、查询及状态，`events` 逐行给 `id/feed/at/work/kind/revision/imported/relevant/reason`。事件类型为 `paper/preprint/published/revision/correction/retraction`。新订阅可省略 `prior`；`paused:true` 保持进度。`decisions` 保留原事件与判断。

## 好效果 · 示例对照

4 行导入中，`a1` 和 `b1` 是同一事件，`a2` 为更正，`a3` 位于右端点。首轮提出 2 条提醒，B 流保持旧进度。将 `next_state` 作为 `prior` 再跑，提议降为 0，右边界记录留给下一窗。

## 边界与自查

这里的 `seen` 表示已处理，不表示成功投递；`delivery` 固定为未发送。提议与状态应一起保存。对待核版本先裁决再从原始 prior 重放。仅有局部导入清单时不能推断外部数据库收录时间。

检查退出状态后读回输出；修正输入后重新运行，不复用上次报告。每次调整规则保留旧版配置、输入版本、变更理由和受影响 ID。运行逻辑见 [watch.py](watch.py)，公共读写与结构自查见 [kit.py](kit.py)。


## 复算要点

随附示例的事件顺序为 a1、a2，优先阅读顺序为 a2、a1。B 批次不完整，下一次从 2026-03-31 00:00 UTC 回看，而不跳过失败区间。 详细字段与操作见 [SKILL.md](SKILL.md)。
