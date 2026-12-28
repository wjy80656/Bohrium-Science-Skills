# Bohrium Science Skills | 科研工作流工具集

## 文献检索 · Literature retrieval

六个独立工具按研究问题选择使用。每个目录均含 Agent 指令、可运行的 Python 脚本、输入示例和方法说明。所有示例在本地运行，只使用 Python 标准库。

| 工具 | 任务 | 核心方法 |
|---|---|---|
| [Screen Ledger](01-literature-retrieval/01-screen-ledger/) | 文献筛选与智能排序 | 证据判定、名次区间与独立排序对照 |
| [Index Weave](01-literature-retrieval/02-index-weave/) | 多数据库联合检索 | 响应页解析、标识冲突隔离与字段补全 |
| [Window Watch](01-literature-retrieval/03-window-watch/) | 最新文献发现与追踪 | 时间窗、批次断点与提醒优先级 |
| [Recall Map](01-literature-retrieval/04-recall-map/) | 检索覆盖率与遗漏分析 | 固定参考集、补检收益与逐轮移除对照 |
| [Evidence Grid](01-literature-retrieval/05-evidence-grid/) | 文献研究质量评价 | 证据定位、复核分歧与等级敏感性 |
| [Claim Atlas](01-literature-retrieval/06-claim-atlas/) | 专利与技术文献检索 | 号码核验、单项要素矩阵与优先权对照 |

Each directory is a standalone skill. Open its method notes and run the example from the skill directory.

## 快速上手

在仓库根目录执行。Python 3.9+，Windows 可使用 `python` 代替 `python3`。将示例输出保存在工作目录，避免改动工具本身。

```sh
python3 -B -m unittest discover -s tests
cd 01-literature-retrieval/04-recall-map
python3 -B recall.py example.json report.json
```

示例中，新增命中只在参考 ID 首次出现时计入。运行后可对照 `baseline`、`final` 和 `matrix`，从总体覆盖率回到每条记录、每次查询的实际变化。

## 如何选工具

- **已有候选清单**：先用 Index Weave 消除重复导出，再用 Screen Ledger 做相关性判断与排序。
- **已有独立参考集**：用 Recall Map 判断查询漏项，再按 Window Watch 区分新入库、版本更新与重发。
- **需要解释证据**：用 Evidence Grid 逐项核对研究结论；涉及专利号、权利要求与关联技术文献时，使用 Claim Atlas。

每个目录独立运行。跨工具复用时，显式映射论文、原始记录、作品与版本 ID，并保留各自的判断范围。
